"""
Sauvegarde des photos / vidéos d'un téléphone Android via KDE Connect, sans interface.

  backup(device_id, dest, compare, exts) : monte le téléphone, trouve DCIM,
  indexe ce qui est déjà sauvegardé, copie le reste, démonte.

Un fichier est « déjà sauvegardé » si un fichier de même contenu (taille + MD5
complet) existe dans la destination ou dans le dossier de comparaison.
"""

import hashlib
import json
import os
import shutil
from pathlib import Path

from . import kdeconnect

PHOTO_EXT = {'.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp', '.heic', '.heif'}
VIDEO_EXT = {'.mp4', '.mov', '.avi', '.mkv', '.3gp', '.m4v', '.wmv'}
MEDIA_TYPES = [("Photos et vidéos", PHOTO_EXT | VIDEO_EXT),
               ("Photos uniquement", PHOTO_EXT),
               ("Vidéos uniquement", VIDEO_EXT)]

_COPY_CHUNK = 1024 * 1024      # gros blocs : limite les allers-retours SFTP
CACHE_FILE = '.f1_index_cache.json'
PART_SUFFIX = '.casper-part'


class BackupError(Exception):
    pass


def _noop(*_):
    return False


def find_source(roots):
    """DCIM/Camera, sinon DCIM, dans la première racine qui en a ; sinon la première racine."""
    for root in roots:
        for candidate in ('DCIM/Camera', 'DCIM'):
            if (root / candidate).exists():
                return root / candidate
    return roots[0]


# ─── Index de ce qui est déjà sauvegardé ─────────────────────────────────────

def file_signature(path, on_chunk=_noop):
    """
    (taille, md5 du contenu complet) ou None. Hash complet : les conteneurs
    vidéo ont des en-têtes quasi identiques, un hash partiel donnait de faux doublons.
    on_chunk(n) est appelé après chaque bloc de n octets lus.
    """
    try:
        h = hashlib.md5(usedforsecurity=False)
        with open(path, 'rb') as f:
            while chunk := f.read(_COPY_CHUNK):
                h.update(chunk)
                on_chunk(len(chunk))
        return path.stat().st_size, h.hexdigest()
    except OSError:
        return None


def _load_cache(folder):
    try:
        return json.loads((folder / CACHE_FILE).read_text(encoding='utf-8')).get('entries', {})
    except (OSError, ValueError, AttributeError):
        return {}


def _save_cache(folder, entries):
    try:
        (folder / CACHE_FILE).write_text(json.dumps({'version': 2, 'entries': entries},
                                                    ensure_ascii=False), encoding='utf-8')
    except OSError:
        pass   # cache facultatif : on re-hachera la prochaine fois


def index(folder, exts, progress=_noop, cancelled=_noop):
    """
    Signatures des médias de folder (récursif). Cache incrémental par fichier
    (taille + date de modification) : seuls les fichiers nouveaux ou modifiés
    sont re-hachés.
    """
    folder = Path(folder)
    files = []
    for root, _, names in os.walk(folder):
        for name in names:
            p = Path(root) / name
            if p.suffix.lower() in exts and not name.startswith('.'):
                try:
                    st = p.stat()
                    files.append((str(p.relative_to(folder)), st.st_size, st.st_mtime, p))
                except OSError:
                    pass
    old, new, sigs, to_hash = _load_cache(folder), {}, set(), []
    for rel, size, mtime, p in files:
        c = old.get(rel)
        if c and c.get('size') == size and c.get('mtime') == mtime:
            new[rel] = c
            sigs.add((c['size'], c['md5']))
        else:
            to_hash.append((rel, size, mtime, p))
    # Progression en octets : une vidéo de 2 Go pèse autant que mille photos.
    total, done = sum(t[1] for t in to_hash), 0
    label = f"Indexation de « {folder.name} »…"
    for rel, size, mtime, p in to_hash:
        if cancelled():
            break
        progress(label, done, total, p.name)

        def on_chunk(n, _name=p.name):
            nonlocal done
            done += n
            progress(label, done, total, _name)

        if sig := file_signature(p, on_chunk):
            sigs.add(sig)
            new[rel] = {'size': sig[0], 'mtime': mtime, 'md5': sig[1]}
    if files:
        _save_cache(folder, new)   # entrées des fichiers supprimés abandonnées
    return sigs


# ─── Transfert ───────────────────────────────────────────────────────────────

def _copy_hashing(src, tmp, cancelled, on_chunk=_noop):
    """Copie en calculant le MD5 au passage : la source (SFTP) n'est lue qu'une fois."""
    h, size = hashlib.md5(usedforsecurity=False), 0
    with open(src, 'rb') as fi, open(tmp, 'wb') as fo:
        while chunk := fi.read(_COPY_CHUNK):
            if cancelled():   # une vidéo de plusieurs Go en Wi-Fi : ne pas attendre la fin
                raise InterruptedError("annulé")
            h.update(chunk)
            fo.write(chunk)
            size += len(chunk)
            on_chunk(len(chunk))
    try:
        shutil.copystat(src, tmp)
    except OSError:
        pass
    return size, h.hexdigest()


def _free_dest(dest, name):
    p = Path(name)
    dst, k = dest / name, 1
    while dst.exists():
        dst = dest / f"{p.stem}_{k}{p.suffix}"
        k += 1
    return dst


def transfer(src, dest, existing, exts, mount=None, progress=_noop, cancelled=_noop):
    """
    Copie les médias de src (récursif) à plat dans dest, sauf ceux dont la
    signature est dans existing. Si la liaison SFTP tombe, remonte le
    téléphone et retente le fichier ; si c'est impossible, s'arrête.
    """
    src, dest = Path(src), Path(dest)
    stats = {'copied': 0, 'skipped': 0, 'errors': [], 'cancelled': False,
             'conn_lost': False, 'source': str(src)}
    for leftover in dest.glob(f".*{PART_SUFFIX}"):   # restes d'une session interrompue
        leftover.unlink(missing_ok=True)
    progress("Liste des fichiers du téléphone…", 0, 0, str(src))
    # Fichiers cachés exclus : .trashed-… / .pending-… = corbeille / écritures en cours Android
    rel_files = []
    for p in sorted(src.rglob('*')):
        if not p.name.startswith('.') and p.suffix.lower() in exts and p.is_file():
            try:
                rel_files.append((p.relative_to(src), p.stat().st_size))
            except OSError:
                rel_files.append((p.relative_to(src), 0))   # l'erreur sortira à la copie
    # Progression en octets : les vidéos ne ralentissent plus la barre.
    total, done = sum(s for _, s in rel_files), 0
    for rel, size in rel_files:
        if cancelled():
            stats['cancelled'] = True
            break
        progress("Transfert en cours…", done, total, rel.name)
        for attempt in range(2):
            tmp = dest / f".{rel.name}{PART_SUFFIX}"
            got = 0

            def on_chunk(n, _name=rel.name):
                nonlocal got
                got += n
                progress("Transfert en cours…", done + got, total, _name)

            try:
                sig = _copy_hashing(src / rel, tmp, cancelled, on_chunk)
                if sig in existing:
                    tmp.unlink()
                    stats['skipped'] += 1
                else:
                    tmp.rename(_free_dest(dest, rel.name))
                    existing.add(sig)
                    stats['copied'] += 1
                break
            except OSError as e:
                tmp.unlink(missing_ok=True)
                if cancelled():
                    stats['cancelled'] = True
                    break
                if attempt == 0 and mount is not None and not mount.is_alive():
                    progress("Connexion perdue — attente du téléphone (5 min max)…",
                             done, total, rel.name)
                    old_mp = mount.mount_point
                    if mount.remount(should_abort=cancelled):
                        if mount.mount_point != old_mp and src.is_relative_to(old_mp):
                            src = mount.mount_point / src.relative_to(old_mp)
                        continue
                    stats['conn_lost'] = True
                stats['errors'].append((rel.name, e.strerror or str(e)))
                break
        done += size
        if stats['cancelled'] or stats['conn_lost']:
            break
    return stats


def backup(device_id, dest, compare, exts, progress=_noop, cancelled=_noop):
    """Monte, indexe, transfère, démonte. Lève BackupError si le montage échoue."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    progress("Connexion au téléphone (montage SFTP)…", 0, 0, "")
    with kdeconnect.DeviceMount(device_id) as dm:
        if dm is None:
            raise BackupError("Impossible de monter le téléphone.\nVérifiez que le module "
                              "« Accès aux fichiers » est activé dans KDE Connect sur le téléphone.")
        src = find_source(dm.storage_roots())
        existing = index(dest, exts, progress, cancelled)
        if compare and Path(compare).resolve() != dest.resolve():
            existing |= index(Path(compare), exts, progress, cancelled)
        if cancelled():
            return {'copied': 0, 'skipped': 0, 'errors': [], 'cancelled': True,
                    'conn_lost': False, 'source': str(src)}
        return transfer(src, dest, existing, exts, dm, progress, cancelled)
