"""
Logique de renommage en lot, sans interface.

  make_transform(mode, **params) → fn(path, idx) → nouveau nom ou None
  plan(files, transform)         → [(path, nouveau nom | None, conflit résolu ?)]
  apply(folder, plan)            → renomme + journal d'annulation (chaîné)
  undo(folder)                   → restaure les noms d'origine
"""

import json
import re
from datetime import datetime
from pathlib import Path

UNDO_FILE = ".f4_undo.json"
VIDEO_EXT = {'.mp4', '.mov', '.avi', '.mkv', '.3gp', '.m4v', '.wmv', '.webm', '.flv'}

MODES = [
    ("Prédéfini IMG/VID dates", "IMG/VIDAAAAmmJJHHMMSS (séparateurs optionnels) → IMG_AAAAmmJJ_HHMMSS (VID_ pour les vidéos)"),
    ("Préfixe / Suffixe",       "Ajouter du texte avant / après le nom"),
    ("Rechercher / Remplacer",  "Texte simple ou expression régulière"),
    ("Casse",                   "MAJUSCULES, minuscules, Titre, Phrase"),
    ("Numérotation",            "Ajouter un numéro séquentiel"),
    ("Extension",               "Changer ou supprimer l'extension"),
    ("Supprimer caractères",    "Début, fin, position ou motif"),
    ("Insérer texte",           "Insérer une chaîne à une position donnée"),
    ("EXIF DateTimeOriginal",   "Renommer d'après la date de prise de vue"),
]
CASES = [("MAJUSCULES", str.upper), ("minuscules", str.lower),
         ("Titre", str.title), ("Phrase", str.capitalize)]

_DATE_RE = re.compile(
    r'^(?:IMG|VID)[_-]?(\d{4})[_-]?(\d{2})[_-]?(\d{2})[_-]?(\d{2})[_-]?(\d{2})[_-]?(\d{2})(.*?)$',
    re.IGNORECASE,
)


def _noop(*_):
    return False


def list_files(folder, recursive):
    it = Path(folder).rglob('*') if recursive else Path(folder).iterdir()
    return sorted(p for p in it
                  if p.is_file() and not p.name.startswith('.') and p.name != UNDO_FILE)


# ─── Transformations ─────────────────────────────────────────────────────────

def _stem_fn(fn):
    """Adapte fn(stem) → stem en transform(path, idx) → nom."""
    return lambda path, idx: fn(path.stem) + path.suffix


def make_transform(mode, *, prefix='', suffix='', find='', replace='', regex=False,
                   case=0, num_pos=0, sep='_', start=1, width=0, count=0,
                   ext_mode=0, new_ext='', rm_mode=0, n=0, x=0, y=0, motif='',
                   text='', pos=0):
    """Lève re.error si l'expression régulière est invalide."""
    if mode == 0:
        return _predefined
    if mode == 1:
        return _stem_fn(lambda s: prefix + s + suffix)
    if mode == 2:
        if not find:
            return _stem_fn(lambda s: s)
        if regex:
            pat = re.compile(find)
            return _stem_fn(lambda s: pat.sub(replace, s))
        return _stem_fn(lambda s: s.replace(find, replace))
    if mode == 3:
        return _stem_fn(CASES[case][1])
    if mode == 4:
        w = width or len(str(start + max(count, 1) - 1))
        def numbering(path, idx):
            num = str(start + idx).zfill(w)
            stem = num + sep + path.stem if num_pos == 0 else path.stem + sep + num
            return stem + path.suffix
        return numbering
    if mode == 5:
        if ext_mode == 1:
            return lambda path, idx: path.stem
        e = new_ext if not new_ext or new_ext.startswith('.') else '.' + new_ext
        return lambda path, idx: path.stem + e
    if mode == 6:
        if rm_mode == 0:
            return _stem_fn(lambda s: s[n:])
        if rm_mode == 1:
            return _stem_fn(lambda s: s[:-n] if n > 0 else s)
        if rm_mode == 2:
            return _stem_fn(lambda s: s[:x] + s[y:])
        if not motif:
            return _stem_fn(lambda s: s)
        if regex:
            pat = re.compile(motif)
            return _stem_fn(lambda s: pat.sub('', s))
        return _stem_fn(lambda s: s.replace(motif, ''))
    if mode == 7:
        def insert(s):
            if pos == -1 or pos >= len(s):
                return s + text
            if pos <= -len(s):
                return text + s
            return s[:pos] + text + s[pos:]
        return _stem_fn(insert)
    if mode == 8:
        return _exif
    raise ValueError(mode)


def _predefined(path, idx):
    m = _DATE_RE.match(path.stem)
    if not m:
        return None
    Y, mo, D, H, Mi, S, rest = m.groups()
    prefix = "VID" if path.suffix.lower() in VIDEO_EXT else "IMG"
    return f"{prefix}_{Y}{mo}{D}_{H}{Mi}{S}{rest}{path.suffix}"


def _exif(path, idx):
    try:
        from PIL import Image
        try:
            from pillow_heif import register_heif_opener
            register_heif_opener()
        except ImportError:
            pass
        with Image.open(path) as img:
            exif = img.getexif()
        # DateTimeOriginal / DateTimeDigitized (sous-IFD Exif), sinon DateTime
        sub = exif.get_ifd(0x8769)
        val = sub.get(36867) or sub.get(36868) or exif.get(306)
        dt = datetime.strptime(str(val).strip()[:19], "%Y:%m:%d %H:%M:%S")
    except Exception:
        return None
    return dt.strftime("IMG_%Y-%m-%d_%H-%M-%S") + path.suffix


# ─── Plan (aperçu exact de ce qui sera appliqué) ─────────────────────────────

def _valid(name):
    return bool(name) and '/' not in name and name not in ('.', '..') \
        and bool(Path(name).stem) and not name.startswith('.')


def _taken(path, candidate, claimed):
    if candidate in claimed:
        return True
    target = path.parent / candidate
    # samefile : un renommage qui ne change que la casse sur un disque
    # insensible à la casse (FAT/exFAT) ne doit pas compter comme conflit.
    return target.exists() and not target.samefile(path)


def plan(files, transform, progress=_noop, cancelled=_noop):
    """Liste de (path, nouveau nom ou None si inchangé/invalide, conflit résolu ?)."""
    claimed = {}   # dossier → noms déjà attribués dans ce lot
    out = []
    for idx, path in enumerate(files):
        if cancelled():
            break
        progress("Calcul de l'aperçu…", idx, len(files), path.name)
        new = transform(path, idx)
        if new is None or new == path.name or not _valid(new):
            out.append((path, None, False))
            continue
        taken = claimed.setdefault(path.parent, set())
        stem, ext, final, k = Path(new).stem, Path(new).suffix, new, 1
        while _taken(path, final, taken):
            final = f"{stem}_{k:02d}{ext}"
            k += 1
        taken.add(final)
        out.append((path, final, final != new))
    return out


# ─── Application et annulation ───────────────────────────────────────────────

def _load_log(folder):
    try:
        return json.loads((Path(folder) / UNDO_FILE).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def _save_log(folder, log):
    path = Path(folder) / UNDO_FILE
    if log:
        path.write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding='utf-8')
    else:
        path.unlink(missing_ok=True)


def apply(folder, plan_, progress=_noop, cancelled=_noop):
    """Retourne (renommés, erreurs, annulé)."""
    folder = Path(folder)
    log = _load_log(folder)
    todo = [(p, n) for p, n, _ in plan_ if n]
    ok = errors = 0
    was_cancelled = False
    for i, (path, new_name) in enumerate(todo):
        if cancelled():
            was_cancelled = True
            break
        progress("Renommage en cours…", i, len(todo), path.name)
        new_path = path.parent / new_name
        # rename() écrase sans prévenir sous Linux : on revérifie au dernier moment
        if new_path.exists() and not new_path.samefile(path):
            errors += 1
            continue
        try:
            path.rename(new_path)
        except OSError:
            errors += 1
            continue
        ok += 1
        # Chaînage : un fichier déjà renommé garde son nom d'origine dans le journal
        original = log.pop(str(path.relative_to(folder)), path.name)
        if original != new_name:   # revenu à son nom d'origine : plus rien à annuler
            log[str(new_path.relative_to(folder))] = original
    if ok:
        _save_log(folder, log)
    return ok, errors, was_cancelled


def has_undo(folder):
    return bool(_load_log(folder))


def undo(folder, progress=_noop, cancelled=_noop):
    """Retourne (restaurés, erreurs, annulé). Garde au journal les entrées dont le nom d'origine est pris."""
    folder = Path(folder)
    log = _load_log(folder)
    ok = errors = 0
    for i, (rel_new, old_name) in enumerate(list(log.items())):
        if cancelled():
            break
        progress("Restauration des noms…", i, len(log), rel_new)
        new_path = folder / rel_new
        old_path = new_path.parent / old_name
        if not new_path.exists():
            del log[rel_new]   # fichier supprimé ou déplacé depuis : rien à restaurer
            errors += 1
            continue
        if not old_path.exists():
            try:
                new_path.rename(old_path)
                del log[rel_new]
                ok += 1
                continue
            except OSError:
                pass
        errors += 1   # nom d'origine repris par un autre fichier : on garde l'entrée
    try:
        _save_log(folder, log)
    except OSError:
        pass
    return ok, errors, bool(log) and cancelled()
