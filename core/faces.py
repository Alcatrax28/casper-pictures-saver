"""
Reconnaissance de visages et d'animaux, entièrement locale, sans interface.

  YuNet (OpenCV) trouve les visages, SFace en tire une empreinte de 128 nombres :
  deux visages de la même personne ont des empreintes proches (cosinus élevé).
  YOLOX trouve les chats et les chiens, DINOv2 en tire une empreinte de 384 nombres.
  Les deux « espaces » (visages, animaux) ne se comparent jamais entre eux : une
  personne n'a que des visages, un animal nommé que des chats ou des chiens.

Une photo renommée (F4) ou déplacée (F5) est retrouvée à sa taille et sa date de
modification : ses visages, noms et références la suivent. Une photo disparue est
marquée absente, pas effacée : elle peut réapparaître ailleurs.

Base SQLite locale (jamais envoyée nulle part) :
  photos (path, size, mtime, missing, animals)     — pour ne ré-analyser que le nouveau
  faces  (photo, kind, cadre, empreinte, vignette, person_id, confirmed, ignored, is_ref)
  people (name, is_category, kind)

kind d'un cadre : 'face', 'cat' ou 'dog' ; kind d'un nom : 'face' (personne) ou
'animal'. photos.animals = 0 : photo analysée avant l'arrivée des animaux, relue
une seule fois pour eux (ses visages et leurs noms ne sont pas touchés).

Deux catégories toujours présentes, « Arrière-plan » et « Secondaires », rangent
les inconnus. Pour une personne, seules ses images de référence servent à
reconnaître les nouvelles photos ; pour une catégorie, tous ses visages validés
(ce sont des inconnus différents) : un visage déjà rangé qui réapparaît y est proposé.

État d'un visage :
  person_id NULL, confirmed 0 : inconnu, peut être proposé automatiquement
  person_id P,    confirmed 0 : proposé pour P (ressemble à une référence de P)
  person_id P,    confirmed 1 : validé par l'utilisateur
  person_id NULL, confirmed 1 : « pas cette personne » — plus jamais proposé
  ignored 1                   : masqué (pas un visage, inconnu sans intérêt)
"""

import io
import os
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

os.environ.setdefault('OPENCV_LOG_LEVEL', 'ERROR')   # avertissements internes sans intérêt
# Importé dès le chargement, pas à la première analyse : s'il manque (mise à jour
# depuis les sources), main.py le voit au démarrage et installe requirements.txt.
import cv2  # noqa: E402

DB_PATH = (Path(os.environ.get('XDG_DATA_HOME', Path.home() / '.local' / 'share'))
           / 'casper-pictures-saver' / 'faces.db')
MODELS = Path(__file__).resolve().parent.parent / 'models'
DETECTOR = MODELS / 'face_detection_yunet_2026may.onnx'
RECOGNIZER = MODELS / 'face_recognition_sface_2021dec_int8.onnx'
ANIMAL_DETECTOR = MODELS / 'object_detection_yolox_2022nov.onnx'   # l'int8 rend des zéros sous OpenCV 5.1
ANIMAL_RECOGNIZER = MODELS / 'dinov2_small_int8.onnx'

IMAGE_EXT = {'.jpg', '.jpeg', '.png', '.webp', '.heic', '.heif', '.bmp', '.tif', '.tiff'}
# Seuil SFace recommandé : 0,363. Un peu plus strict ici : on compare des milliers
# de visages entre eux, une fausse ressemblance coûte plus qu'un oubli.
MATCH = 0.40
MIN_SCORE = 0.85        # confiance minimale du détecteur
MIN_FACE = 32           # côté minimal (px, image d'analyse) : en dessous, empreinte peu fiable
THUMB = 96
CATEGORIES = ("Arrière-plan", "Secondaires")
ANIMALS = {15: 'cat', 16: 'dog'}            # classes COCO de YOLOX
SPECIES = {'cat': "Chats", 'dog': "Chiens"}
MIN_ANIMAL_SCORE = 0.45
MIN_ANIMAL = 48
MATCH_ANIMAL = 0.55     # DINOv2 : à 0,55 un groupe = un animal sur ~600 photos réelles de chats et chiens
# Condition SQL sur le cadre f selon l'espace
_SPACE = {'face': "f.kind = 'face'", 'animal': "f.kind <> 'face'"}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS photos (id INTEGER PRIMARY KEY, path TEXT UNIQUE NOT NULL,
                                   size INTEGER, mtime REAL, missing INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS photos_stat ON photos(size, mtime);
CREATE TABLE IF NOT EXISTS people (id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS faces (
    id INTEGER PRIMARY KEY,
    photo_id INTEGER NOT NULL REFERENCES photos(id) ON DELETE CASCADE,
    x INTEGER, y INTEGER, w INTEGER, h INTEGER,
    embedding BLOB NOT NULL, thumb BLOB NOT NULL,
    person_id INTEGER REFERENCES people(id) ON DELETE SET NULL,
    confirmed INTEGER NOT NULL DEFAULT 0,
    ignored INTEGER NOT NULL DEFAULT 0,
    is_ref INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS faces_person ON faces(person_id);
CREATE INDEX IF NOT EXISTS faces_photo ON faces(photo_id);
"""


def _noop(*_):
    return False


def connect(db=None):
    """Connexion à la base (créée au besoin). Une connexion par fil d'exécution."""
    db = Path(db or DB_PATH)
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db)
    conn.execute('PRAGMA foreign_keys = ON')
    conn.execute('PRAGMA journal_mode = WAL')
    conn.executescript(_SCHEMA)
    for table, col, sql in (("people", "is_category", "INTEGER NOT NULL DEFAULT 0"),
                            ("people", "kind", "TEXT NOT NULL DEFAULT 'face'"),
                            ("faces", "kind", "TEXT NOT NULL DEFAULT 'face'"),
                            ("photos", "animals", "INTEGER NOT NULL DEFAULT 0")):
        if col not in [c[1] for c in conn.execute(f"PRAGMA table_info({table})")]:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {sql}")
    for name in CATEGORIES:
        conn.execute("INSERT OR IGNORE INTO people (name) VALUES (?)", (name,))
    conn.execute(f"UPDATE people SET is_category = 1 WHERE name IN ({','.join('?' * len(CATEGORIES))})",
                 CATEGORIES)
    conn.commit()
    return conn


def delete_all(db=None):
    """Efface toutes les données de visages (fichier de base et journaux)."""
    db = Path(db or DB_PATH)
    for p in (db, db.with_name(db.name + '-wal'), db.with_name(db.name + '-shm')):
        p.unlink(missing_ok=True)


# ─── Empreintes ──────────────────────────────────────────────────────────────

def _vec(blob):
    return np.frombuffer(blob, dtype=np.float32)


def _unit(v):
    v = np.asarray(v, dtype=np.float32).ravel()
    n = np.linalg.norm(v)
    return v / n if n else v


def _matrix(blobs):
    return np.stack([_vec(b) for b in blobs])


# ─── Détection (OpenCV, chargé seulement à l'analyse) ────────────────────────

_local = threading.local()


def _models():
    """Un détecteur et un reconnaisseur par fil : les objets OpenCV ne sont pas partageables."""
    if not hasattr(_local, 'det'):
        _local.det = cv2.FaceDetectorYN.create(str(DETECTOR), '', (320, 320), MIN_SCORE, 0.3, 5000)
        _local.rec = cv2.FaceRecognizerSF.create(str(RECOGNIZER), '')
    return _local.det, _local.rec


def _animal_models():
    if not hasattr(_local, 'yolo'):
        _local.yolo = cv2.dnn.readNet(str(ANIMAL_DETECTOR))
        _local.dino = cv2.dnn.readNet(str(ANIMAL_RECOGNIZER))
    return _local.yolo, _local.dino


def _yolox_grid(size=640):
    """Position et pas de chaque case de sortie de YOLOX (8400 pour 640 px)."""
    grids, strides = [], []
    for st in (8, 16, 32):
        n = size // st
        xv, yv = np.meshgrid(np.arange(n), np.arange(n))
        grids.append(np.stack((xv, yv), 2).reshape(-1, 2))
        strides.append(np.full((n * n, 1), st))
    return np.concatenate(grids).astype(np.float32), np.concatenate(strides).astype(np.float32)


_GRID, _STRIDE = _yolox_grid()
_MEAN = np.array([0.485, 0.456, 0.406], np.float32)
_STD = np.array([0.229, 0.224, 0.225], np.float32)


def _iou(a, b):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    ix = max(0, min(ax + aw, bx + bw) - max(ax, bx))
    iy = max(0, min(ay + ah, by + bh) - max(ay, by))
    inter = ix * iy
    return inter / (aw * ah + bw * bh - inter) if inter else 0.0


def _open(path):
    """(photo redressée en RGB réduite à ~1600 px, facteur vers les pixels réels)."""
    from PIL import Image, ImageOps
    try:
        from pillow_heif import register_heif_opener
        register_heif_opener()
    except ImportError:
        pass
    with Image.open(path) as im:
        full_w = im.size[0]
        im.draft('RGB', (1600, 1600))            # JPEG : décodage directement réduit
        zoom = full_w / im.size[0]               # cadres rendus à l'échelle de la vraie photo
        return ImageOps.exif_transpose(im).convert('RGB'), zoom


def detect_animals(path):
    """[(kind 'cat' | 'dog', cadre en pixels réels, empreinte DINOv2, vignette JPEG)]."""
    yolo, dino = _animal_models()
    im, zoom = _open(path)
    rgb = np.asarray(im)
    H, W = rgb.shape[:2]
    r = min(640 / H, 640 / W)
    pad = np.full((640, 640, 3), 114, np.uint8)   # image posée en haut à gauche, comme à l'entraînement
    pad[:round(H * r), :round(W * r)] = cv2.resize(rgb, (round(W * r), round(H * r)),
                                                   interpolation=cv2.INTER_AREA)
    yolo.setInput(pad.transpose(2, 0, 1)[None].astype(np.float32))
    d = yolo.forward()[0]
    scores = d[:, 4:5] * d[:, 5:]
    cls, best = scores.argmax(1), scores.max(1)
    keep = np.isin(cls, list(ANIMALS)) & (best >= MIN_ANIMAL_SCORE)
    xy = (d[keep, :2] + _GRID[keep]) * _STRIDE[keep]
    wh = np.exp(d[keep, 2:4]) * _STRIDE[keep]
    boxes, cls, best = np.concatenate([xy - wh / 2, wh], 1) / r, cls[keep], best[keep]
    found = []
    for i in np.array(cv2.dnn.NMSBoxes(boxes.tolist(), best.tolist(), MIN_ANIMAL_SCORE, 0.5)).ravel():
        x0, y0, w, h = boxes[i]
        x0, y0 = max(0, int(x0)), max(0, int(y0))
        x1, y1 = min(W, int(x0 + w)), min(H, int(y0 + h))
        if min(x1 - x0, y1 - y0) < MIN_ANIMAL:
            continue
        crop = cv2.resize(rgb[y0:y1, x0:x1], (224, 224), interpolation=cv2.INTER_AREA)
        dino.setInput(((crop.astype(np.float32) / 255 - _MEAN) / _STD).transpose(2, 0, 1)[None])
        feat = _unit(dino.forward()[0, 0])        # jeton CLS : résumé de toute l'image
        box = tuple(int(round(v * zoom)) for v in (x0, y0, x1 - x0, y1 - y0))
        found.append((ANIMALS[int(cls[i])], box, feat, _thumb(im, x0, y0, x1 - x0, y1 - y0, 0.05)))
    return found


def detect(path):
    """
    [(cadre (x, y, w, h) dans la photo redressée, en pixels réels ; empreinte ; vignette JPEG)].
    YuNet ne voit bien que les visages de ~10 à 300 px : deux passes, l'une sur
    une grande image (visages lointains), l'autre sur une petite (gros plans).
    """
    det, rec = _models()
    im, zoom = _open(path)
    W, H = im.size
    found = []
    for side in (1280, 400):
        scale = min(1.0, side / max(W, H))
        small = im.resize((max(1, round(W * scale)), max(1, round(H * scale)))) if scale < 1 else im
        bgr = np.ascontiguousarray(np.asarray(small)[:, :, ::-1])
        det.setInputSize((bgr.shape[1], bgr.shape[0]))
        _, rows = det.detect(bgr)
        for row in rows if rows is not None else []:
            x, y, w, h = row[:4]
            if min(w, h) < MIN_FACE:
                continue
            box = tuple(int(round(v / scale * zoom)) for v in (x, y, w, h))
            if any(_iou(box, f[0]) > 0.3 for f in found):
                continue   # déjà trouvé à l'autre échelle
            feat = _unit(rec.feature(rec.alignCrop(bgr, row)))
            found.append((box, feat, _thumb(small, *(int(v) for v in (x, y, w, h)))))
    return found


def _thumb(img, x, y, w, h, margin=0.25):
    m = margin * max(w, h)
    crop = img.crop((max(0, x - m), max(0, y - m), x + w + m, y + h + m))
    crop.thumbnail((THUMB, THUMB))
    buf = io.BytesIO()
    crop.save(buf, 'JPEG', quality=85)
    return buf.getvalue()


# ─── Analyse d'un dossier ────────────────────────────────────────────────────

def list_images(folder):
    return sorted(p for p in Path(folder).rglob('*')
                  if p.suffix.lower() in IMAGE_EXT and p.is_file() and not p.is_symlink()
                  and not any(part.startswith('.') for part in p.relative_to(folder).parts))


def _relink(conn, path, st):
    """Même taille et même date qu'une photo connue qui n'est plus à sa place : c'est elle."""
    for pid, old in conn.execute("SELECT id, path FROM photos WHERE size = ? AND mtime = ?",
                                 (st.st_size, st.st_mtime)):
        if old != str(path) and not Path(old).exists():
            conn.execute("UPDATE photos SET path = ?, missing = 0 WHERE id = ?", (str(path), pid))
            return pid
    return None


def scan(folder, db=None, detect_fn=None, animal_fn=None, progress=_noop, cancelled=_noop):
    """
    Analyse les photos nouvelles ou modifiées de folder (récursif), marque absentes
    celles qui ont disparu, relit pour les animaux celles analysées avant eux, puis
    propose les nouveaux visages et animaux aux noms connus.
    Retourne {'photos', 'analysed', 'moved', 'faces', 'animals', 'suggested', 'errors', 'cancelled'}.
    """
    detect_fn = detect_fn or detect
    animal_fn = animal_fn or detect_animals
    folder = Path(folder).resolve()
    conn = connect(db)
    stats = {'photos': 0, 'analysed': 0, 'moved': 0, 'faces': 0, 'animals': 0, 'suggested': 0,
             'errors': [], 'cancelled': False}
    try:
        progress("Recherche des photos…", 0, 0, str(folder))
        files = list_images(folder)
        stats['photos'] = len(files)
        # Préfixe « dossier/ » : chr(ord('/') + 1) borne la plage des chemins dessous.
        under = (str(folder) + os.sep, str(folder) + chr(ord(os.sep) + 1))
        known = {row[0]: row[1:] for row in conn.execute(
            "SELECT path, size, mtime, id FROM photos WHERE path >= ? AND path < ?", under)}
        todo, relinked = [], set()
        for p in files:
            try:
                st = p.stat()
            except OSError:
                continue
            old = known.pop(str(p), None)
            if old and old[0] == st.st_size and old[1] == st.st_mtime:
                conn.execute("UPDATE photos SET missing = 0 WHERE id = ?", (old[2],))
            elif not old and (pid := _relink(conn, p, st)):
                relinked.add(pid)
                stats['moved'] += 1
            else:
                todo.append((p, st, None))
        conn.executemany("UPDATE photos SET missing = 1 WHERE id = ?",
                         [(v[2],) for v in known.values() if v[2] not in relinked])
        # Photos connues (en place ou retrouvées) pas encore relues pour les animaux
        todo += [(Path(path), None, pid) for pid, path in conn.execute(
            "SELECT id, path FROM photos WHERE animals = 0 AND missing = 0 AND path >= ? AND path < ?",
            under)]
        conn.commit()

        def work(item):
            p, _, pid = item
            try:
                return item, [] if pid else detect_fn(p), animal_fn(p), None
            except Exception as e:   # image illisible : on note et on continue
                return item, [], [], str(e) or type(e).__name__

        # Pillow et OpenCV libèrent le GIL : décodage et réseau de neurones en parallèle.
        with ThreadPoolExecutor(min(8, os.cpu_count() or 1)) as pool:
            for i, ((p, st, pid), found, animals, err) in enumerate(pool.map(work, todo)):
                if cancelled():
                    pool.shutdown(cancel_futures=True)
                    stats['cancelled'] = True
                    break
                progress("Recherche des visages et des animaux…", i, len(todo), p.name)
                if err:
                    stats['errors'].append((p, err))
                    continue
                if pid:
                    conn.execute("UPDATE photos SET animals = 1 WHERE id = ?", (pid,))
                else:
                    conn.execute("DELETE FROM photos WHERE path = ?", (str(p),))   # version modifiée
                    pid = conn.execute("INSERT INTO photos (path, size, mtime, animals) VALUES (?, ?, ?, 1)",
                                       (str(p), st.st_size, st.st_mtime)).lastrowid
                    stats['analysed'] += 1
                conn.executemany(
                    "INSERT INTO faces (photo_id, kind, x, y, w, h, embedding, thumb) VALUES (?,?,?,?,?,?,?,?)",
                    [(pid, 'face', *box, feat.astype(np.float32).tobytes(), thumb) for box, feat, thumb in found]
                    + [(pid, kind, *box, feat.astype(np.float32).tobytes(), thumb)
                       for kind, box, feat, thumb in animals])
                stats['faces'] += len(found)
                stats['animals'] += len(animals)
                if i % 50 == 0:
                    conn.commit()   # une coupure ne fait pas tout perdre
        conn.commit()
        stats['suggested'] = suggest(conn)
    finally:
        conn.close()
    return stats


# ─── Attribution aux personnes ───────────────────────────────────────────────

def suggest(conn, person_id=None):
    """
    Propose chaque visage inconnu (jamais écarté) à la personne ou catégorie dont
    une référence lui ressemble le plus, si la ressemblance dépasse MATCH.
    Références : images de référence des personnes, tous les visages validés des catégories.
    Avec person_id : tous les visages validés de cette personne servent de références
    (« Chercher d'autres photos » après en avoir trié quelques-uns), pour elle seule.
    Retourne le nombre de visages proposés.
    """
    updates = []
    for space, match in (('face', MATCH), ('animal', MATCH_ANIMAL)):
        if person_id is None:
            refs = conn.execute(f"SELECT f.person_id, f.embedding FROM faces f "
                                f"JOIN people p ON p.id = f.person_id WHERE {_SPACE[space]} "
                                f"AND (f.is_ref = 1 OR (p.is_category = 1 AND f.confirmed = 1))").fetchall()
        else:
            refs = conn.execute(f"SELECT f.person_id, f.embedding FROM faces f WHERE {_SPACE[space]} "
                                "AND f.person_id = ? AND f.confirmed = 1", (person_id,)).fetchall()
        if not refs:
            continue
        ref_people = np.array([r[0] for r in refs])
        R = _matrix([r[1] for r in refs])
        rows = conn.execute(f"SELECT f.id, f.embedding FROM faces f WHERE {_SPACE[space]} AND "
                            "f.person_id IS NULL AND f.confirmed = 0 AND f.ignored = 0").fetchall()
        for start in range(0, len(rows), 2000):
            chunk = rows[start:start + 2000]
            sims = _matrix([r[1] for r in chunk]) @ R.T
            best = sims.argmax(axis=1)
            for (fid, _), j, s in zip(chunk, best, sims[np.arange(len(chunk)), best]):
                if s >= match:
                    updates.append((int(ref_people[j]), fid))
    conn.executemany("UPDATE faces SET person_id = ? WHERE id = ?", updates)
    conn.commit()
    return len(updates)


def groups(conn, space='face'):
    """
    Visages (ou animaux) inconnus regroupés par ressemblance, du plus grand groupe au plus petit.
    Chaque visage rejoint le groupe dont la moyenne lui ressemble le plus (et non
    son plus proche voisin : pas d'effet de chaîne qui fusionnerait deux personnes).
    """
    rows = conn.execute(f"SELECT f.id, f.embedding FROM faces f JOIN photos ph ON ph.id = f.photo_id "
                        f"WHERE {_SPACE[space]} AND f.person_id IS NULL AND f.ignored = 0 "
                        "AND ph.missing = 0 ORDER BY f.id").fetchall()
    if not rows:
        return []
    match = MATCH if space == 'face' else MATCH_ANIMAL
    sums = np.zeros((len(rows), len(_vec(rows[0][1]))), np.float32)
    centres = np.zeros_like(sums)      # moyennes normalisées des groupes
    members, k = [], 0
    for fid, blob in rows:
        v = _vec(blob)
        if k:
            sims = centres[:k] @ v
            j = int(sims.argmax())
            if sims[j] >= match:
                members[j].append(fid)
                sums[j] += v
                centres[j] = _unit(sums[j])
                continue
        members.append([fid])
        sums[k] = centres[k] = v
        k += 1
    return sorted(members, key=len, reverse=True)


def _person_id(conn, name, space):
    """Id du nom (créé au besoin) ; refuse de mêler une personne et un animal."""
    name = name.strip()
    if not name:
        raise ValueError("Nom vide.")
    conn.execute("INSERT OR IGNORE INTO people (name, kind) VALUES (?, ?)", (name, space))
    pid, kind = conn.execute("SELECT id, kind FROM people WHERE name = ?", (name,)).fetchone()
    if kind != space:
        raise ValueError(f"« {name} » est déjà " + ("une personne." if kind == 'face' else "un animal."))
    return pid


def _space_of(conn, face_ids):
    kinds = {k for (k,) in conn.execute(
        f"SELECT DISTINCT kind FROM faces WHERE id IN ({','.join('?' * len(face_ids))})", face_ids)}
    return 'face' if kinds <= {'face'} else 'animal'


def name_faces(conn, face_ids, name):
    """
    Attribue ces visages à name (créée au besoin) et les valide. Si la personne
    n'a pas encore d'image de référence, le visage le plus typique du lot le devient.
    """
    pid = _person_id(conn, name, _space_of(conn, face_ids))
    q = ','.join('?' * len(face_ids))
    conn.execute(f"UPDATE faces SET person_id = ?, confirmed = 1, ignored = 0 WHERE id IN ({q})",
                 (pid, *face_ids))
    no_ref = not conn.execute("SELECT 1 FROM faces WHERE person_id = ? AND is_ref = 1", (pid,)).fetchone()
    if no_ref and not is_category(conn, pid):   # catégorie : tous ses visages servent déjà
        rows = conn.execute(f"SELECT id, embedding FROM faces WHERE id IN ({q})", face_ids).fetchall()
        if rows:
            M = _matrix([r[1] for r in rows])
            typical = int((M @ _unit(M.sum(axis=0))).argmax())
            conn.execute("UPDATE faces SET is_ref = 1 WHERE id = ?", (rows[typical][0],))
    conn.commit()
    return pid


def is_category(conn, person_id):
    row = conn.execute("SELECT is_category FROM people WHERE id = ?", (person_id,)).fetchone()
    return bool(row and row[0])


def reject_faces(conn, face_ids):
    """« Pas cette personne » : le visage redevient inconnu et ne sera plus proposé."""
    q = ','.join('?' * len(face_ids))
    conn.execute(f"UPDATE faces SET person_id = NULL, confirmed = 1, is_ref = 0 WHERE id IN ({q})",
                 face_ids)
    conn.commit()


def ignore_faces(conn, face_ids):
    q = ','.join('?' * len(face_ids))
    conn.execute(f"UPDATE faces SET ignored = 1, person_id = NULL, is_ref = 0 WHERE id IN ({q})",
                 face_ids)
    conn.commit()


def set_reference(conn, face_id, on=True):
    """Image de référence : sert à reconnaître la personne dans les photos ajoutées ensuite."""
    conn.execute("UPDATE faces SET is_ref = ?, confirmed = 1 WHERE id = ? AND person_id IS NOT NULL",
                 (int(on), face_id))
    conn.commit()


def rename_person(conn, person_id, new_name):
    """Renomme ; si le nom existe déjà, fusionne les deux personnes."""
    space = conn.execute("SELECT kind FROM people WHERE id = ?", (person_id,)).fetchone()[0]
    target = _person_id(conn, new_name, space)
    if target != person_id:
        conn.execute("UPDATE faces SET person_id = ? WHERE person_id = ?", (target, person_id))
        conn.execute("DELETE FROM people WHERE id = ?", (person_id,))
    conn.commit()
    return target


def delete_person(conn, person_id):
    """Oublie la personne ; ses visages redeviennent inconnus."""
    conn.execute("UPDATE faces SET person_id = NULL, confirmed = 0, is_ref = 0 WHERE person_id = ?",
                 (person_id,))
    conn.execute("DELETE FROM people WHERE id = ?", (person_id,))
    conn.commit()


# ─── Lecture pour l'interface ────────────────────────────────────────────────

def people(conn, space='face'):
    """
    [(id, nom, nb visages validés, nb proposés, vignette ou None, catégorie ?)] :
    les personnes (ou animaux, space='animal') par nom, puis les catégories.
    """
    return conn.execute("""
        SELECT p.id, p.name,
               COALESCE(SUM(f.confirmed = 1 AND ph.missing = 0), 0),
               COALESCE(SUM(f.confirmed = 0 AND ph.missing = 0), 0),
               (SELECT thumb FROM faces WHERE person_id = p.id ORDER BY is_ref DESC, confirmed DESC LIMIT 1),
               p.is_category
        FROM people p LEFT JOIN faces f ON f.person_id = p.id
        LEFT JOIN photos ph ON ph.id = f.photo_id WHERE p.kind = ?
        GROUP BY p.id ORDER BY p.is_category, p.name COLLATE NOCASE""", (space,)).fetchall()


def faces(conn, face_ids=None, person_id=None):
    """[(id, vignette, chemin de la photo, confirmé, référence)]."""
    sql = ("SELECT f.id, f.thumb, ph.path, f.confirmed, f.is_ref FROM faces f "
           "JOIN photos ph ON ph.id = f.photo_id ")
    if person_id is not None:
        return conn.execute(sql + "WHERE f.person_id = ? AND ph.missing = 0 "
                                  "ORDER BY f.is_ref DESC, f.confirmed, ph.path",   # référence, puis propositions
                            (person_id,)).fetchall()
    q = ','.join('?' * len(face_ids))
    return conn.execute(sql + f"WHERE f.id IN ({q}) ORDER BY ph.path", face_ids).fetchall()


def photo_faces(conn, path):
    """Cadres d'une photo avec le nom de la personne : [(x, y, w, h, nom ou None, confirmé)]."""
    return conn.execute("""
        SELECT f.x, f.y, f.w, f.h, p.name, f.confirmed FROM faces f
        JOIN photos ph ON ph.id = f.photo_id LEFT JOIN people p ON p.id = f.person_id
        WHERE ph.path = ? AND f.ignored = 0""", (str(path),)).fetchall()


def photos_with(conn, tags, every=True):
    """
    Chemins des photos où figurent les étiquettes choisies : toutes (every) ou au
    moins une. Étiquette : id d'une personne ou d'un animal, ou espèce 'cat' / 'dog'.
    Les propositions non validées comptent : elles s'affichent pour revue.
    """
    sets = []
    for tag in dict.fromkeys(tags):
        cond = "f.kind = ?" if isinstance(tag, str) else "f.person_id = ?"
        sets.append({r[0] for r in conn.execute(
            f"SELECT f.photo_id FROM faces f WHERE {cond} AND f.ignored = 0", (tag,))})
    if not sets:
        return []
    ids = set.intersection(*sets) if every else set.union(*sets)
    present = dict(conn.execute("SELECT id, path FROM photos WHERE missing = 0"))
    return sorted(Path(present[i]) for i in ids if i in present)
