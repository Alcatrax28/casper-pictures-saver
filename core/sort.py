"""
Tri de photos et vidéos par année, sans interface.

  analyse(files)  → [(fichier, année | None, origine de la date)]
  transfer(...)   → copie / déplace vers <dest>/<année>/

Origine de la date, par ordre de priorité :
  images : EXIF → nom du fichier → date de modification
  vidéos : nom du fichier → métadonnées (creation_time) → date de modification
"""

import filecmp
import shutil
from datetime import datetime
from pathlib import Path

from .metadata import exif_datetime, filename_datetime, video_datetime

IMAGE_EXT = {'.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp', '.heic', '.heif', '.tiff', '.tif'}
VIDEO_EXT = {'.mp4', '.mov', '.avi', '.mkv', '.3gp', '.m4v', '.wmv', '.flv', '.webm'}
ERROR_DIR = "Erreur_tri"


def _noop(*_):
    return False


def list_media(src):
    """Médias du dossier source, hors Erreur_tri/ (déjà isolés lors d'un tri précédent)."""
    src = Path(src)
    return sorted(p for p in src.rglob('*')
                  if p.is_file() and p.suffix.lower() in IMAGE_EXT | VIDEO_EXT
                  and ERROR_DIR not in p.relative_to(src).parts[:-1])


def is_video(path):
    return path.suffix.lower() in VIDEO_EXT


def detect_year(path):
    """(année, origine) ou (None, motif) si aucune date exploitable."""
    if is_video(path):
        sources = [("nom du fichier", lambda: filename_datetime(path.stem)),
                   ("métadonnées vidéo", lambda: video_datetime(path))]
    else:
        sources = [("EXIF", lambda: exif_datetime(path)),
                   ("nom du fichier", lambda: filename_datetime(path.stem))]
    for label, fn in sources:
        if dt := fn():
            return dt.year, label
    try:
        return datetime.fromtimestamp(path.stat().st_mtime).year, "date de modification"
    except OSError as e:
        return None, str(e)


def analyse(files, progress=_noop, cancelled=_noop):
    out = []
    for i, f in enumerate(files):
        if cancelled():
            break
        progress("Lecture des dates…", i, len(files), f.name)
        out.append((f, *detect_year(f)))
    return out


def _target(dst_dir, src):
    """
    Destination libre dans dst_dir, ou None si un fichier identique y est déjà
    (relancer un tri ne crée donc pas de copies _1, _2…).
    """
    dst, k = dst_dir / src.name, 1
    while dst.exists():
        if dst.samefile(src) or filecmp.cmp(src, dst, shallow=False):
            return None
        dst = dst_dir / f"{src.stem}_{k}{src.suffix}"
        k += 1
    return dst


def _size(path):
    try:
        return path.stat().st_size
    except OSError:
        return 0


def transfer(items, dest_photos, dest_videos, move, src_root,
             progress=_noop, cancelled=_noop):
    """
    items : sortie de analyse(). Retourne un dict de statistiques :
      done, identical, no_date, by_year {année: [photos, vidéos]}, errors [(fichier, msg)], cancelled
    Sans date : déplacés dans <source>/Erreur_tri/ en mode déplacement,
    laissés en place en mode copie (la source n'est jamais modifiée en copie).
    """
    stats = {'done': 0, 'identical': 0, 'no_date': 0, 'by_year': {},
             'errors': [], 'cancelled': False}
    verb = "Déplacement" if move else "Copie"
    sizes = [_size(src) for src, _, _ in items]
    total, done = sum(sizes), 0   # progression en octets : les vidéos pèsent leur poids
    for (src, year, _), size in zip(items, sizes):
        if cancelled():
            stats['cancelled'] = True
            break
        progress(f"{verb} en cours…", done, total, src.name)
        done += size
        dst = None   # remis à zéro à chaque fichier : jamais la destination du précédent
        try:
            if year is None:
                stats['no_date'] += 1
                if move:
                    err_dir = Path(src_root) / ERROR_DIR
                    err_dir.mkdir(exist_ok=True)
                    if dst := _target(err_dir, src):
                        shutil.move(src, dst)
                continue
            dst_dir = Path(dest_videos if is_video(src) else dest_photos) / str(year)
            dst_dir.mkdir(parents=True, exist_ok=True)
            dst = _target(dst_dir, src)
            if dst is None:   # déjà trié : l'original reste où il est, rien n'est perdu
                stats['identical'] += 1
                continue
            if move:
                shutil.move(src, dst)
            else:
                shutil.copy2(src, dst)
        except OSError as e:
            # _target() choisit un nom libre : ce qui s'y trouve est notre copie
            # inachevée (disque plein…), à ne pas laisser passer pour une sauvegarde.
            if dst is not None and src.exists():
                dst.unlink(missing_ok=True)
            stats['errors'].append((src, str(e)))
            continue
        stats['done'] += 1
        stats['by_year'].setdefault(year, [0, 0])[is_video(src)] += 1
    return stats
