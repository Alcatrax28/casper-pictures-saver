"""
Logique de conversion d'images (Pillow) et de vidéos (ffmpeg), sans interface.

  list_files(folder, recursive, mode) → fichiers convertibles pour ce mode
  plan(files, mode)                   → [(source, destination)] — noms exacts
  convert(plan, mode, keep, remove)   → (convertis, [(source, erreur)], annulé)

Les métadonnées sont préservées : EXIF + profil ICC pour les images,
métadonnées globales pour les vidéos, et date de modification pour tous.
"""

import shutil
import subprocess
import tempfile
from pathlib import Path

IMAGE_EXT = {'.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp', '.heic', '.heif', '.tiff', '.tif'}
VIDEO_EXT = {'.mp4', '.mov', '.avi', '.mkv', '.3gp', '.m4v', '.wmv', '.flv', '.webm'}
_JPEG = {'.jpg', '.jpeg'}

# (libellé, description, extension cible, codec)
MODES = [
    ("Images → JPG",         "JPEG qualité 95",                          '.jpg',  'img_jpg'),
    ("Images → PNG",         "PNG sans perte",                           '.png',  'img_png'),
    ("Images → WebP",        "WebP qualité 90",                          '.webp', 'img_webp'),
    ("Vidéos → MP4 (H.264)", "Compatibilité maximale",                   '.mp4',  'vid_h264'),
    ("Vidéos → MP4 (H.265)", "Meilleure compression, qualité identique", '.mp4',  'vid_h265'),
    ("Vidéos → WebM (VP9)",  "Format ouvert, compatible navigateurs",    '.webm', 'vid_vp9'),
]

_VIDEO_ARGS = {
    'vid_h264': ['-c:v', 'libx264', '-crf', '23', '-preset', 'medium', '-c:a', 'aac', '-b:a', '128k'],
    # hvc1 : sans ce tag, les lecteurs Apple refusent le H.265 en MP4
    'vid_h265': ['-c:v', 'libx265', '-crf', '28', '-preset', 'medium', '-tag:v', 'hvc1',
                 '-c:a', 'aac', '-b:a', '128k'],
    'vid_vp9':  ['-c:v', 'libvpx-vp9', '-crf', '30', '-b:v', '0', '-c:a', 'libopus', '-b:a', '128k'],
}


def _noop(*_):
    return False


def is_video(mode):
    return MODES[mode][3].startswith('vid')


def missing_tool(mode):
    """Message d'erreur si l'outil nécessaire au mode est absent, sinon None."""
    if is_video(mode):
        if not shutil.which('ffmpeg'):
            return "ffmpeg est introuvable.\nInstallez-le avec : sudo pacman -S ffmpeg"
        return None
    try:
        import PIL  # noqa: F401
    except ImportError:
        return "Pillow n'est pas installé (pip install Pillow)."
    return None


def source_ext(mode):
    """Extensions convertibles ; une image déjà au format cible est exclue."""
    dst = MODES[mode][2]
    if is_video(mode):
        return VIDEO_EXT
    return IMAGE_EXT - ({dst} | (_JPEG if dst in _JPEG else set()))


def list_files(folder, recursive, mode):
    it = Path(folder).rglob('*') if recursive else Path(folder).iterdir()
    exts = source_ext(mode)
    return sorted(p for p in it if p.is_file() and not p.name.startswith('.')
                  and p.suffix.lower() in exts)


def plan(files, mode):
    """Destination exacte de chaque fichier, sans jamais écraser un fichier existant."""
    dst_ext = MODES[mode][2]
    claimed = set()
    out = []
    for src in files:
        # Même extension (ré-encodage vidéo) : _conv pour ne pas viser la source
        stem = f"{src.stem}_conv" if src.suffix.lower() == dst_ext else src.stem
        dst, k = src.parent / f"{stem}{dst_ext}", 1
        while dst.exists() or dst in claimed:
            dst = src.parent / f"{stem}_{k}{dst_ext}"
            k += 1
        claimed.add(dst)
        out.append((src, dst))
    return out


# ─── Conversion ──────────────────────────────────────────────────────────────

def convert(plan_, mode, keep=True, remove=Path.unlink, progress=_noop, cancelled=_noop):
    """
    Retourne (convertis, [(source, message d'erreur)], annulé).
    progress reçoit une progression globale pondérée par la taille des fichiers
    (une vidéo de 2 Go pèse plus qu'une photo), qui avance aussi pendant une vidéo.
    """
    codec = MODES[mode][3]
    ok, failures = 0, []
    n = len(plan_)
    sizes = []
    for src, _ in plan_:
        try:
            sizes.append(max(1, src.stat().st_size))
        except OSError:
            sizes.append(1)
    total, done = sum(sizes), 0
    for i, ((src, dst), size) in enumerate(zip(plan_, sizes)):
        if cancelled():
            return ok, failures, True

        def step(permille, _i=i, _src=src, _done=done, _size=size):
            label = f"Conversion {_i + 1}/{n}" + (f" — {permille // 10} %" if codec.startswith('vid') else "")
            progress(label, _done + _size * permille // 1000, total, _src.name)

        done += size

        step(0)
        try:
            if dst.exists():   # apparu depuis l'aperçu : ne jamais écraser
                raise OSError(f"{dst.name} existe déjà")
            if codec.startswith('img'):
                _convert_image(src, dst, codec)
            else:
                _convert_video(src, dst, codec, step, cancelled)
            shutil.copystat(src, dst)   # date de modification (repli du tri F5)
        except Exception as e:
            dst.unlink(missing_ok=True)   # pas de fichier à moitié écrit
            if cancelled():
                return ok, failures, True
            failures.append((src, str(e) or type(e).__name__))
            continue
        ok += 1
        if not keep:
            try:
                remove(src)
            except OSError as e:
                failures.append((src, f"converti, mais original non supprimé : {e}"))
    return ok, failures, False


def _convert_image(src, dst, codec):
    from PIL import Image
    try:
        from pillow_heif import register_heif_opener
        register_heif_opener()
    except ImportError:
        pass
    with Image.open(src) as img:
        meta = {k: v for k, v in (('exif', img.info.get('exif')),
                                  ('icc_profile', img.info.get('icc_profile'))) if v}
        if codec == 'img_jpg':
            if img.mode not in ('RGB', 'L', 'CMYK'):
                img = img.convert('RGB')
            img.save(dst, 'JPEG', quality=95, subsampling=0, **meta)
        elif codec == 'img_png':
            img.save(dst, 'PNG', optimize=True, **meta)
        else:
            img.save(dst, 'WEBP', quality=90, method=6, **meta)


def _duration_us(src):
    try:
        out = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                              '-of', 'csv=p=0', str(src)],
                             capture_output=True, text=True, timeout=30).stdout
        return int(float(out.strip()) * 1_000_000)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return 0


def _convert_video(src, dst, codec, step, cancelled):
    total = _duration_us(src)
    cmd = (['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-nostats',
            '-progress', 'pipe:1', '-i', str(src), '-map_metadata', '0']
           + _VIDEO_ARGS[codec] + [str(dst)])
    # stderr dans un fichier : un tube plein (erreurs répétées par image) bloquerait ffmpeg
    errf = tempfile.TemporaryFile('w+')
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=errf, text=True)
    try:
        # ffmpeg écrit un bloc de progression ~2×/s : on en profite pour vérifier l'annulation
        for line in proc.stdout:
            if cancelled():
                proc.terminate()
                break
            if line.startswith('out_time_us=') and total:
                try:
                    step(min(999, int(line.split('=')[1]) * 1000 // total))
                except ValueError:
                    pass   # out_time_us=N/A au tout début
        proc.wait()
        errf.seek(0)
        err = errf.read()
    except BaseException:
        proc.kill()
        proc.wait()
        raise
    finally:
        proc.stdout.close()
        errf.close()
    if cancelled():
        raise InterruptedError("annulé")
    if proc.returncode != 0:
        raise RuntimeError(err.strip().splitlines()[-1] if err.strip() else f"ffmpeg code {proc.returncode}")
