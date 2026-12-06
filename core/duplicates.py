"""
Logique de détection de doublons, sans interface.

  1. MD5 exact     — doublons octet-pour-octet (images + vidéos), certains.
  2. pHash visuel  — images quasi-identiques (distance de Hamming ≤ PHASH_THRESH),
                     probables seulement : jamais pré-cochées.

progress(label, i, total, name) et cancelled() sont fournis par l'interface.
"""

import hashlib
from datetime import datetime
from pathlib import Path

MEDIA_EXT = {
    '.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp', '.heic', '.heif',
    '.mp4', '.mov', '.avi', '.mkv', '.3gp', '.m4v', '.wmv',
}
IMAGE_EXT = {'.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp', '.heic', '.heif'}
# Resserré pour limiter les faux positifs (rafales, même scène, captures…).
PHASH_THRESH = 4
CHUNK = 65536


def _noop(*_):
    return False


def scan(folder):
    # Liens symboliques exclus : supprimer leur cible laisserait un lien mort.
    return sorted(p for p in Path(folder).rglob('*')
                  if p.is_file() and not p.is_symlink() and p.suffix.lower() in MEDIA_EXT)


def find_duplicates(files, progress=_noop, cancelled=_noop):
    """Retourne une liste de groupes {'kind', 'files', 'distances'}."""
    total = len(files)
    md5_map = {}
    for i, f in enumerate(files):
        if cancelled():
            return []
        progress("Passe 1/2 — Empreintes MD5…", i, total, f.name)
        if d := md5(f):
            md5_map.setdefault(d, []).append(f)

    exact = [{'kind': 'exact', 'files': g, 'distances': {}}
             for g in md5_map.values() if len(g) > 1]
    matched = {f for g in exact for f in g['files']}
    images = [f for f in files if f not in matched and f.suffix.lower() in IMAGE_EXT]
    return exact + phash_groups(images, progress, cancelled)


def md5(path):
    h = hashlib.md5()
    try:
        with open(path, 'rb') as fh:
            while chunk := fh.read(CHUNK):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def phash_groups(images, progress=_noop, cancelled=_noop):
    try:
        import imagehash
        from PIL import Image
    except ImportError:
        return []   # imagehash / Pillow absents → passe ignorée
    try:
        from pillow_heif import register_heif_opener
        register_heif_opener()
    except ImportError:
        pass

    hashes = []
    for i, f in enumerate(images):
        if cancelled():
            return []
        progress("Passe 2/2 — Empreintes perceptuelles…", i, len(images), f.name)
        try:
            with Image.open(f) as im:
                # entier 64 bits : distance via bit_count(), ~10× plus rapide
                hashes.append((f, int(str(imagehash.phash(im)), 16)))
        except Exception:
            pass

    # Groupement glouton autour d'une référence (non transitif, volontairement strict)
    used = [False] * len(hashes)
    groups = []
    for i, (f1, h1) in enumerate(hashes):
        if cancelled():
            return []
        progress("Regroupement des images similaires…", i, len(hashes), f1.name)
        if used[i]:
            continue
        used[i] = True
        group, distances = [f1], {f1: 0}
        for j in range(i + 1, len(hashes)):
            if not used[j] and (dist := (h1 ^ hashes[j][1]).bit_count()) <= PHASH_THRESH:
                group.append(hashes[j][0])
                distances[hashes[j][0]] = dist
                used[j] = True
        if len(group) > 1:
            groups.append({'kind': 'perceptual', 'files': group, 'distances': distances})
    return groups


# ─── Règles de conservation : (keeper, [à supprimer]) ─────────────────────────

def _stat(p):
    try:
        s = p.stat()
        return s.st_size, s.st_mtime
    except OSError:
        return 0, 0


def keep_best(files):
    """Plus grand, puis nom le plus court, puis plus ancien."""
    ranked = sorted(files, key=lambda p: (-_stat(p)[0], len(p.name), _stat(p)[1]))
    return ranked[0], ranked[1:]


def keep_oldest(files):
    ranked = sorted(files, key=lambda p: _stat(p)[1])
    return ranked[0], ranked[1:]


def keep_newest(files):
    ranked = sorted(files, key=lambda p: -_stat(p)[1])
    return ranked[0], ranked[1:]


def delete(paths, remove=Path.unlink, progress=_noop, cancelled=_noop):
    """Retourne (supprimés, erreurs, annulé)."""
    deleted, errors = [], 0
    for i, p in enumerate(paths):
        if cancelled():
            return deleted, errors, True
        progress("Suppression en cours…", i, len(paths), p.name)
        try:
            remove(p)
            deleted.append(p)
        except OSError:
            errors += 1
    return deleted, errors, False


# ─── Formatage ────────────────────────────────────────────────────────────────

def fsize(path):
    return _stat(path)[0]


def fmt_size(n):
    for unit in ('o', 'Ko', 'Mo', 'Go'):
        if n < 1024:
            return f"{n:.0f} {unit}"
        n /= 1024
    return f"{n:.1f} To"


def fmt_date(path):
    mtime = _stat(path)[1]
    return datetime.fromtimestamp(mtime).strftime('%Y-%m-%d %H:%M') if mtime else "—"
