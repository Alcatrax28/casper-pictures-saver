"""python -m unittest discover tests"""

import os
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from core import duplicates as dup


class DuplicatesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        img = Image.radial_gradient('L').convert('RGB')
        img.save(d / 'a.jpg', quality=95)
        (d / 'sub').mkdir()
        (d / 'sub' / 'a_copie.jpg').write_bytes((d / 'a.jpg').read_bytes())
        b = Image.linear_gradient('L').convert('RGB')
        b.save(d / 'b.jpg', quality=95)
        b.save(d / 'b_reencode.jpg', quality=60)            # visuellement identique
        Image.effect_noise((256, 256), 80).convert('RGB').save(d / 'autre.jpg')
        (d / 'note.txt').write_text('ignoré')
        os.utime(d / 'sub' / 'a_copie.jpg', (1, 1))         # le plus ancien
        self.d = d

    def tearDown(self):
        self.tmp.cleanup()

    def test_detection_and_rules(self):
        files = dup.scan(self.d)
        self.assertEqual(len(files), 5)
        groups = dup.find_duplicates(files)
        kinds = sorted(g['kind'] for g in groups)
        self.assertEqual(kinds, ['exact', 'perceptual'])
        exact = next(g for g in groups if g['kind'] == 'exact')
        keeper, dels = dup.keep_best(exact['files'])
        self.assertEqual(keeper.name, 'a.jpg')                # nom le plus court
        keeper, _ = dup.keep_oldest(exact['files'])
        self.assertEqual(keeper.name, 'a_copie.jpg')

    def test_symlink_never_proposed(self):
        (self.d / 'fav').mkdir()
        (self.d / 'fav' / 'x.jpg').symlink_to(self.d / 'a.jpg')
        files = dup.scan(self.d)
        self.assertNotIn(self.d / 'fav' / 'x.jpg', files)
        self.assertEqual(len(files), 5)

    def test_cancel_and_delete(self):
        files = dup.scan(self.d)
        self.assertEqual(dup.find_duplicates(files, cancelled=lambda: True), [])
        missing = self.d / 'absent.jpg'
        deleted, errors, cancelled = dup.delete([files[0], missing])
        self.assertEqual((len(deleted), errors, cancelled), (1, 1, False))
        self.assertFalse(files[0].exists())


if __name__ == '__main__':
    unittest.main()
