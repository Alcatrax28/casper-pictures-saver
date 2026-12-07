"""Album à thème : copie (jamais de déplacement) des photos choisies dans un dossier."""

import shutil
from pathlib import Path

from .sort import _size, _target


def _noop(*_):
    return False


def copy_album(paths, dest, progress=_noop, cancelled=_noop):
    """
    Copie paths à plat dans dest. Une photo déjà présente à l'identique est
    ignorée : relancer un album ne crée pas de doublons _1.
    Retourne {'copied', 'identical', 'errors': [(chemin, message)], 'cancelled'}.
    """
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    stats = {'copied': 0, 'identical': 0, 'errors': [], 'cancelled': False}
    sizes = [_size(p) for p in paths]
    total, done = sum(sizes), 0     # progression en octets
    for src, size in zip(paths, sizes):
        if cancelled():
            stats['cancelled'] = True
            break
        progress("Copie de l'album…", done, total, src.name)
        done += size
        dst = None
        try:
            dst = _target(dest, src)
            if dst is None:
                stats['identical'] += 1
                continue
            shutil.copy2(src, dst)
            stats['copied'] += 1
        except OSError as e:
            if dst is not None:
                dst.unlink(missing_ok=True)   # pas de copie tronquée qui passerait pour bonne
            stats['errors'].append((src, e.strerror or str(e)))
    return stats
