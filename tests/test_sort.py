"""python -m unittest discover tests"""

import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from core import sort as st
from core.metadata import filename_datetime

OLD = 1_300_000_000          # mtime en 2011


class SortTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.src, self.photos, self.videos = root / "src", root / "P", root / "V"
        self.src.mkdir()
        exif = Image.Exif()
        exif[306] = "2019:03:04 05:06:07"
        Image.new('RGB', (4, 4)).save(self.src / "exif.jpg", exif=exif)   # EXIF 2019
        Image.new('RGB', (4, 4), 'red').save(self.src / "PXL_20221231_101010.png")  # nom 2022
        Image.new('RGB', (4, 4), 'blue').save(self.src / "sans_date.png")  # mtime 2011
        (self.src / "VID_20230506_070809.mp4").write_bytes(b"video")       # nom 2023
        for f in self.src.iterdir():
            os.utime(f, (OLD, OLD))

    def tearDown(self):
        self.tmp.cleanup()

    def years(self):
        return {p.name: (y, o) for p, y, o in st.analyse(st.list_media(self.src))}

    def tree(self, root):
        return sorted(str(p.relative_to(root)) for p in root.rglob('*') if p.is_file())

    def test_detection_order(self):
        self.assertEqual(self.years(), {
            "exif.jpg": (2019, "EXIF"),
            "PXL_20221231_101010.png": (2022, "nom du fichier"),
            "sans_date.png": (2011, "date de modification"),
            "VID_20230506_070809.mp4": (2023, "nom du fichier"),
        })

    def test_filename_dates(self):
        self.assertEqual(filename_datetime("IMG20240102030405").year, 2024)
        self.assertEqual(filename_datetime("Screenshot_2021-05-06-10").year, 2021)
        for bad in ("photo_123", "IMG_20230231", "tel_0612345678", "IMG_19700101"):
            self.assertIsNone(filename_datetime(bad), bad)

    def test_copy_keeps_source_and_rerun_creates_no_duplicates(self):
        before = self.tree(self.src)
        items = st.analyse(st.list_media(self.src))
        items.append((self.src / "sans_date.png", None, "test"))   # forcer un « sans date »
        s = st.transfer(items, self.photos, self.videos, False, self.src)
        self.assertEqual((s['done'], s['no_date'], s['errors']), (4, 1, []))
        self.assertEqual(self.tree(self.src), before)               # source intacte en copie
        self.assertEqual(self.tree(self.photos), ["2011/sans_date.png", "2019/exif.jpg",
                                                  "2022/PXL_20221231_101010.png"])
        self.assertEqual(self.tree(self.videos), ["2023/VID_20230506_070809.mp4"])
        self.assertEqual(int((self.photos / "2019/exif.jpg").stat().st_mtime), OLD)
        s = st.transfer(st.analyse(st.list_media(self.src)), self.photos, self.videos, False, self.src)
        self.assertEqual((s['done'], s['identical']), (0, 4))       # relancer : aucun _1

    def test_move_into_source_is_idempotent_and_keeps_homonyms(self):
        (self.src / "sub").mkdir()
        exif = Image.Exif()
        exif[306] = "2019:01:01 00:00:00"
        Image.new('RGB', (4, 4), 'green').save(self.src / "sub" / "exif.jpg", exif=exif)
        dest = self.src            # destination = source
        s = st.transfer(st.analyse(st.list_media(self.src)), dest, dest, True, self.src)
        self.assertEqual(s['done'], 5)
        self.assertIn("2019/exif_1.jpg", self.tree(self.src))     # homonyme différent conservé
        s = st.transfer(st.analyse(st.list_media(self.src)), dest, dest, True, self.src)
        self.assertEqual((s['done'], s['identical']), (0, 5))       # rien n'est renommé en _1

    def test_failed_copy_leaves_no_partial_file(self):
        def half_copy(src, dst, **_):
            Path(dst).write_bytes(Path(src).read_bytes()[:3])   # copie tronquée…
            raise OSError(28, "No space left on device")          # …puis disque plein
        items = st.analyse(st.list_media(self.src))
        with mock.patch.object(st.shutil, 'copy2', half_copy):
            s = st.transfer(items[:2], self.photos, self.videos, False, self.src)
        self.assertEqual((s['done'], len(s['errors'])), (0, 2))
        self.assertEqual(self.tree(self.photos), [])               # aucune fausse sauvegarde
        self.assertEqual(len(self.tree(self.src)), 4)              # originaux intacts

    def test_error_never_deletes_previous_destination(self):
        items = st.analyse([self.src / "exif.jpg"])
        items.append((self.src / "absent.jpg", None, "test"))       # échoue dans la branche « sans date »
        (self.photos / "2019").mkdir(parents=True)                  # le mkdir simulé ne crée rien
        with mock.patch.object(Path, 'mkdir', side_effect=[None, OSError("refusé")]):
            s = st.transfer(items, self.photos, self.videos, True, self.src)
        self.assertEqual(len(s['errors']), 1)
        self.assertEqual(self.tree(self.photos), ["2019/exif.jpg"])  # la réussite précédente reste

    def test_move_no_date_to_error_dir_which_is_then_skipped(self):
        items = [(self.src / "sans_date.png", None, "test")]
        st.transfer(items, self.photos, self.videos, True, self.src)
        self.assertTrue((self.src / st.ERROR_DIR / "sans_date.png").exists())
        self.assertNotIn(self.src / st.ERROR_DIR / "sans_date.png", st.list_media(self.src))


@unittest.skipUnless(shutil.which('ffmpeg'), "ffmpeg absent")
class VideoDateTest(unittest.TestCase):
    def test_creation_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            clip = Path(tmp) / "clip.mp4"
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=duration=1',
                            '-metadata', 'creation_time=2018-08-09T10:11:12Z', str(clip)], check=True)
            self.assertEqual(st.detect_year(clip), (2018, "métadonnées vidéo"))

    def test_new_year_video_uses_local_time(self):
        old_tz = os.environ.get('TZ')
        os.environ['TZ'] = 'Europe/Paris'
        time.tzset()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                clip = Path(tmp) / "reveillon.mp4"
                subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=duration=1',
                                '-metadata', 'creation_time=2023-12-31T23:30:00Z', str(clip)], check=True)
                self.assertEqual(st.detect_year(clip)[0], 2024)    # 00 h 30 à Paris
        finally:
            if old_tz is None:
                os.environ.pop('TZ')
            else:
                os.environ['TZ'] = old_tz
            time.tzset()


if __name__ == '__main__':
    unittest.main()
