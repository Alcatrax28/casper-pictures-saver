"""python -m unittest discover tests"""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from core import convert as cv

JPG, PNG, WEBP, H264 = 0, 1, 2, 3


class ImageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_plan_never_collides(self):
        for n in ("a.png", "a.gif", "b.jpg", "c.jpeg"):
            Image.new('RGB', (4, 4)).save(self.d / n)
        files = cv.list_files(self.d, False, JPG)
        self.assertEqual([f.name for f in files], ["a.gif", "a.png"])   # JPEG déjà au format exclu
        self.assertEqual([d.name for _, d in cv.plan(files, JPG)], ["a.jpg", "a_1.jpg"])

    def test_metadata_kept_and_original_removed(self):
        src = self.d / "photo.png"
        img = Image.new('RGBA', (8, 8), (255, 0, 0, 128))
        exif = Image.Exif()
        exif[306] = "2021:07:14 10:20:30"
        img.save(src, exif=exif)
        os.utime(src, (1_600_000_000, 1_600_000_000))
        removed = []
        for mode in (JPG, WEBP):
            ok, failures, cancelled = cv.convert(cv.plan([src], mode), mode, keep=False,
                                                 remove=removed.append)
            self.assertEqual((ok, failures, cancelled), (1, [], False))
        for name in ("photo.jpg", "photo.webp"):
            out = self.d / name
            with Image.open(out) as im:
                self.assertEqual(im.getexif().get(306), "2021:07:14 10:20:30")
            self.assertEqual(int(out.stat().st_mtime), 1_600_000_000)
        self.assertEqual(removed, [src, src])

    def test_failure_leaves_nothing_and_keeps_original(self):
        bad = self.d / "casse.png"
        bad.write_bytes(b"pas une image")
        removed = []
        ok, failures, _ = cv.convert(cv.plan([bad], JPG), JPG, keep=False, remove=removed.append)
        self.assertEqual((ok, len(failures), removed), (0, 1, []))
        self.assertFalse((self.d / "casse.jpg").exists())


@unittest.skipUnless(shutil.which('ffmpeg'), "ffmpeg absent")
class VideoTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.src = Path(self.tmp.name) / "clip.mp4"
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=duration=20:size=640x480:rate=30',
                        '-metadata', 'creation_time=2020-05-06T07:08:09Z', '-c:v', 'mpeg4', str(self.src)],
                       check=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_progress_and_metadata(self):
        seen = []
        ok, failures, _ = cv.convert(cv.plan([self.src], H264), H264,
                                     progress=lambda label, i, total, name: seen.append((i, total)))
        self.assertEqual((ok, failures), (1, []))
        self.assertTrue(any(0 < i < total for i, total in seen), seen)   # progression intra-fichier
        out = self.src.with_name("clip_conv.mp4")
        tags = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format_tags=creation_time',
                               '-of', 'csv=p=0', str(out)], capture_output=True, text=True).stdout
        self.assertIn("2020-05-06", tags)

    def test_cancel_kills_ffmpeg_and_cleans_up(self):
        state = {'n': 0}

        def progress(*_):
            state['n'] += 1

        ok, failures, cancelled = cv.convert(cv.plan([self.src], H264), H264, progress=progress,
                                             cancelled=lambda: state['n'] >= 3)
        self.assertEqual((ok, failures, cancelled), (0, [], True))
        self.assertFalse(self.src.with_name("clip_conv.mp4").exists())
        self.assertTrue(self.src.exists())


if __name__ == '__main__':
    unittest.main()
