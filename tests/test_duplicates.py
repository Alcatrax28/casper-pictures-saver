"""python -m unittest discover tests"""

import os
import tempfile
import unittest
import unittest.mock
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

    def test_same_start_different_end_not_exact(self):
        big = os.urandom(3 * dup.CHUNK)
        (self.d / 'v1.mp4').write_bytes(big)
        (self.d / 'v2.mp4').write_bytes(big)
        (self.d / 'v3.mp4').write_bytes(big[:-1] + b'!')      # même taille, même début
        seen = []
        groups = dup.find_duplicates(dup.scan(self.d),
                                     progress=lambda label, i, total, name: seen.append((i, total)))
        exact = [sorted(f.name for f in g['files']) for g in groups if g['kind'] == 'exact']
        self.assertIn(['v1.mp4', 'v2.mp4'], exact)
        self.assertNotIn('v3.mp4', str(exact))
        full = [(i, t) for i, t in seen if t == 9 * dup.CHUNK]   # passe complète, en octets
        self.assertEqual(full[-1], (9 * dup.CHUNK, 9 * dup.CHUNK))

    def test_bucketed_grouping_matches_brute_force(self):
        import random
        rnd = random.Random(1)
        base = [rnd.getrandbits(64) for _ in range(40)]
        hashes = base + [h ^ (1 << rnd.randrange(64)) ^ (1 << rnd.randrange(64)) for h in base]
        files = [Path(f'{i}.jpg') for i in range(len(hashes))]
        lookup = dict(zip(files, hashes))
        with unittest.mock.patch.object(dup, '_phash', lambda p, *a: lookup[p]):
            got = dup.phash_groups(files)
        # référence : comparaison de toutes les paires, même ordre glouton
        used, want = set(), []
        for i, f in enumerate(files):
            if f in used:
                continue
            used.add(f)
            g = [f] + [o for o in files[i + 1:] if o not in used
                       and (lookup[f] ^ lookup[o]).bit_count() <= dup.PHASH_THRESH]
            used.update(g)
            if len(g) > 1:
                want.append(g)
        self.assertEqual([g['files'] for g in got], want)
        self.assertGreaterEqual(len(want), 40)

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
