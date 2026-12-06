"""Lecture des dates de prise de vue (EXIF, nom de fichier, métadonnées vidéo)."""

import re
import subprocess
from datetime import datetime

# AAAAMMJJ ou AAAA-MM-JJ / AAAA_MM_JJ n'importe où dans le nom (pas précédé d'un chiffre) :
# IMG_20240102…, VID-2023…, PXL_2022…, Screenshot_2021-05-06…, 20200101_123456…
_NAME_DATE = re.compile(r'(?<!\d)((?:19|20)\d{2})[-_]?(0[1-9]|1[0-2])[-_]?(0[1-9]|[12]\d|3[01])')


def _plausible(dt):
    # Les appareils sans horloge réglée écrivent 1970, 1980 ou 2000-01-01 ; on garde large mais borné.
    return dt is not None and 1990 <= dt.year <= datetime.now().year + 1


def exif_datetime(path):
    """DateTimeOriginal / DateTimeDigitized (sous-IFD Exif), sinon DateTime ; None si absent."""
    try:
        from PIL import Image
        try:
            from pillow_heif import register_heif_opener
            register_heif_opener()
        except ImportError:
            pass
        with Image.open(path) as img:
            exif = img.getexif()
        sub = exif.get_ifd(0x8769)
        val = sub.get(36867) or sub.get(36868) or exif.get(306)
        dt = datetime.strptime(str(val).strip()[:19], "%Y:%m:%d %H:%M:%S")
    except Exception:
        return None
    return dt if _plausible(dt) else None


def filename_datetime(stem):
    m = _NAME_DATE.search(stem)
    if not m:
        return None
    try:
        dt = datetime(*map(int, m.groups()))
    except ValueError:   # 20230231 par exemple
        return None
    return dt if _plausible(dt) else None


def video_datetime(path):
    """creation_time du conteneur (ffprobe) ; None si absent ou ffprobe indisponible."""
    try:
        out = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format_tags=creation_time',
                              '-of', 'csv=p=0', str(path)],
                             capture_output=True, text=True, timeout=30).stdout.strip()
        dt = datetime.fromisoformat(out.replace('Z', '+00:00'))
        if dt.tzinfo:   # creation_time est en UTC : 00 h 30 le 1er janvier à Paris = 23 h 30 la veille
            dt = dt.astimezone().replace(tzinfo=None)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    return dt if _plausible(dt) else None
