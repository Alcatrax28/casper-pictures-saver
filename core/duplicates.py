"""
Logique de détection de doublons, sans interface.

  1. Exact         — doublons octet-pour-octet (images + vidéos), certains :
                     taille, puis début du fichier, puis MD5 complet.
  2. pHash visuel  — images quasi-identiques (distance de Hamming ≤ PHASH_THRESH),
                     probables seulement : jamais pré-cochées.

progress(label, i, total, name) et cancelled() sont fournis par l'interface.
"""

import hashlib
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from itertools import repeat
from pathlib import Path

MEDIA_EXT = {
    '.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp', '.heic', '.heif',
    '.mp4', '.mov', '.avi', '.mkv', '.3gp', '.m4v', '.wmv',
}
IMAGE_EXT = {'.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp', '.heic', '.heif'}
# Resserré pour limiter les faux positifs (rafales, même scène, captures…).
PHASH_THRESH = 4
CHUNK = 65536              # début de fichier comparé avant tout hash complet
BIG_CHUNK = 1024 * 1024


def _noop(*_):
    return False


def scan(folder):
    # Liens symboliques exclus : supprimer leur cible laisserait un lien mort.
    return sorted(p for p in Path(folder).rglob('*')
                  if p.is_file() and not p.is_symlink() and p.suffix.lower() in MEDIA_EXT)


def find_duplicates(files, progress=_noop, cancelled=_noop):
    """
    Retourne une liste de groupes {'kind', 'files', 'distances'}.
    Doublons exacts, du test le moins coûteux au plus coûteux :
      taille (aucune lecture) → MD5 des 64 premiers Ko → MD5 complet.
    Seuls les fichiers encore candidats sont lus en entier.
    """
    by_size = {}
    for f in files:
        try:
            by_size.setdefault(f.stat().st_size, []).append(f)
        except OSError:
            pass
    same_size = [(size, g) for size, g in by_size.items() if len(g) > 1]

    n, k, heads = sum(len(g) for _, g in same_size), 0, []
    for size, g in same_size:
        by_head = {}
        for f in g:
            if cancelled():
                return []
            progress("Passe 1/2 — Doublons exacts : début des fichiers…", k, n, f.name)
            k += 1
            if d := md5(f, limit=CHUNK):
                by_head.setdefault(d, []).append(f)
        heads += [(size, h) for h in by_head.values() if len(h) > 1]

    exact = []
    # Progression en octets : une vidéo de 2 Go pèse autant que mille photos.
    total = sum(size * len(g) for size, g in heads if size > CHUNK)
    done = 0
    for size, g in heads:
        if size <= CHUNK:   # déjà lu en entier
            exact.append(g)
            continue
        by_md5 = {}
        for f in g:
            if cancelled():
                return []
            label = "Passe 1/2 — Doublons exacts : contenu complet…"

            def on_chunk(nbytes, _name=f.name):
                nonlocal done
                done += nbytes
                progress(label, done, total, _name)

            if d := md5(f, on_chunk=on_chunk, cancelled=cancelled):
                by_md5.setdefault(d, []).append(f)
        exact += [h for h in by_md5.values() if len(h) > 1]
    if cancelled():
        return []

    exact = [{'kind': 'exact', 'files': sorted(g), 'distances': {}} for g in exact]
    matched = {f for g in exact for f in g['files']}
    images = [f for f in files if f not in matched and f.suffix.lower() in IMAGE_EXT]
    return exact + phash_groups(images, progress, cancelled)


def md5(path, limit=None, on_chunk=_noop, cancelled=_noop):
    """MD5 du fichier (ou de ses limit premiers octets) ; None si illisible ou annulé."""
    h = hashlib.md5(usedforsecurity=False)
    try:
        with open(path, 'rb') as fh:
            if limit:
                h.update(fh.read(limit))
                return h.hexdigest()
            while chunk := fh.read(BIG_CHUNK):
                if cancelled():
                    return None
                h.update(chunk)
                on_chunk(len(chunk))
        return h.hexdigest()
    except OSError:
        return None


def _phash(path, Image, imagehash):
    try:
        with Image.open(path) as im:
            # JPEG : décodage directement à taille réduite (le pHash travaille
            # sur 32×32 de toute façon), plusieurs fois plus rapide.
            im.draft('L', (256, 256))
            return int(str(imagehash.phash(im)), 16)   # entier 64 bits : distance via bit_count()
    except Exception:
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
    # Décodage en parallèle : Pillow libère le GIL pendant le décodage.
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        results = pool.map(_phash, images, repeat(Image), repeat(imagehash))
        for i, (f, h) in enumerate(zip(images, results)):
            if cancelled():
                pool.shutdown(cancel_futures=True)
                return []
            progress("Passe 2/2 — Empreintes perceptuelles…", i, len(images), f.name)
            if h is not None:
                hashes.append((f, h))

    # Principe des tiroirs : deux empreintes à distance ≤ PHASH_THRESH ont au moins
    # un bloc de bits identique sur PHASH_THRESH + 1 blocs. On ne compare donc
    # que les empreintes qui partagent un bloc, au lieu de toutes les paires.
    width = -(-64 // (PHASH_THRESH + 1))
    mask = (1 << width) - 1
    buckets = {}
    for idx, (_, h) in enumerate(hashes):
        for s in range(0, 64, width):
            buckets.setdefault((s, (h >> s) & mask), []).append(idx)

    # Groupement glouton autour d'une référence (non transitif, volontairement strict)
    used = [False] * len(hashes)
    groups = []
    for i, (f1, h1) in enumerate(hashes):
        if cancelled():
            return []
        if used[i]:
            continue
        used[i] = True
        near = sorted({j for s in range(0, 64, width)
                       for j in buckets[(s, (h1 >> s) & mask)] if j > i and not used[j]})
        group, distances = [f1], {f1: 0}
        for j in near:
            if (dist := (h1 ^ hashes[j][1]).bit_count()) <= PHASH_THRESH:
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
