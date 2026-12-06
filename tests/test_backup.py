"""python -m unittest discover tests — téléphone simulé par un dossier."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import backup as bk

EXTS = bk.PHOTO_EXT | bk.VIDEO_EXT


class FakeMount:
    """Montage simulé : la liaison « tombe » une fois, puis remount() la rétablit."""

    def __init__(self, root, reconnect=True):
        self.mount_point = root
        self.alive = True
        self.reconnect = reconnect
        self.remounts = 0

    def is_alive(self):
        return self.alive

    def remount(self, should_abort=None):
        self.remounts += 1
        self.alive = self.reconnect
        return self.reconnect

    def storage_roots(self):
        return [self.mount_point]

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass


class BackupTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.phone, self.dest, self.lib = root / "phone", root / "dest", root / "lib"
        cam = self.phone / "DCIM" / "Camera"
        cam.mkdir(parents=True)
        self.dest.mkdir()
        self.lib.mkdir()
        (cam / "IMG_1.jpg").write_bytes(b"photo-1")
        (cam / "IMG_2.jpg").write_bytes(b"photo-2")
        (cam / "VID_1.mp4").write_bytes(b"video-1" * 1000)
        (cam / ".trashed-IMG_3.jpg").write_bytes(b"corbeille")
        (self.lib / "deja.jpg").write_bytes(b"photo-2")       # même contenu, autre nom
        self.src = cam

    def tearDown(self):
        self.tmp.cleanup()

    def names(self):
        return sorted(p.name for p in self.dest.iterdir() if not p.name.startswith('.'))

    def test_find_source(self):
        self.assertEqual(bk.find_source([self.phone]), self.src)
        self.assertEqual(bk.find_source([self.dest]), self.dest)

    def test_skips_by_content_and_rerun_copies_nothing(self):
        existing = bk.index(self.dest, EXTS) | bk.index(self.lib, EXTS)
        s = bk.transfer(self.src, self.dest, existing, EXTS)
        self.assertEqual((s['copied'], s['skipped'], s['errors']), (2, 1, []))
        self.assertEqual(self.names(), ["IMG_1.jpg", "VID_1.mp4"])     # .trashed exclu
        # Relance SANS dossier de comparaison : la destination suffit pour ne rien recopier
        s = bk.transfer(self.src, self.dest, bk.index(self.dest, EXTS), {'.mp4'})
        self.assertEqual((s['copied'], s['skipped']), (0, 1))
        s = bk.transfer(self.src, self.dest, bk.index(self.dest, {'.jpg'}), {'.jpg'})
        self.assertEqual((s['copied'], s['skipped']), (1, 1))          # IMG_2 n'était que dans lib
        s = bk.transfer(self.src, self.dest, bk.index(self.dest, EXTS), EXTS)
        self.assertEqual((s['copied'], s['skipped']), (0, 3))
        self.assertEqual(self.names(), ["IMG_1.jpg", "IMG_2.jpg", "VID_1.mp4"])   # aucun _1

    def test_progress_counts_bytes(self):
        seen = []
        bk.transfer(self.src, self.dest, set(), EXTS,
                    progress=lambda label, i, total, name: seen.append((i, total, name)))
        steps = [(i, t, n) for i, t, n in seen if t]
        self.assertTrue(all(t == 7014 for _, t, _ in steps))           # 7 + 7 + 7000 octets
        self.assertEqual([i for i, _, _ in steps], sorted(i for i, _, _ in steps))
        self.assertEqual(steps[-1][0], 7014)
        before_video = max(i for i, _, n in steps if n != "VID_1.mp4")
        self.assertLess(before_video, 20)            # les 2 photos ne font pas 2/3 de la barre

    def test_same_name_different_content_kept(self):
        (self.dest / "IMG_1.jpg").write_bytes(b"autre photo")
        bk.transfer(self.src, self.dest, set(), {'.jpg'})
        self.assertEqual(self.names(), ["IMG_1.jpg", "IMG_1_1.jpg", "IMG_2.jpg"])

    def test_index_cache_avoids_rehash(self):
        first = bk.index(self.lib, EXTS)
        with mock.patch.object(bk, 'file_signature', side_effect=AssertionError("re-haché")):
            self.assertEqual(bk.index(self.lib, EXTS), first)        # tout vient du cache
        (self.lib / "nouveau.jpg").write_bytes(b"x")
        calls = []
        real = bk.file_signature
        with mock.patch.object(bk, 'file_signature', side_effect=lambda p, *a: calls.append(p) or real(p, *a)):
            self.assertEqual(len(bk.index(self.lib, EXTS)), 2)
        self.assertEqual([p.name for p in calls], ["nouveau.jpg"])    # seul le nouveau est haché

    def test_cancel_mid_file_leaves_nothing(self):
        n = {'checks': 0}

        def cancelled():
            n['checks'] += 1
            return n['checks'] > 3            # annule pendant la copie de la vidéo (bloc par bloc)
        with mock.patch.object(bk, '_COPY_CHUNK', 100):
            s = bk.transfer(self.src, self.dest, set(), {'.mp4'}, cancelled=cancelled)
        self.assertTrue(s['cancelled'])
        self.assertEqual(s['errors'], [])
        self.assertEqual(list(self.dest.iterdir()), [])                 # ni vidéo, ni .casper-part

    def test_leftover_part_files_cleaned(self):
        (self.dest / f".IMG_9.jpg{bk.PART_SUFFIX}").write_bytes(b"reste")
        bk.transfer(self.src, self.dest, set(), {'.jpg'})
        self.assertEqual([p.name for p in self.dest.iterdir() if p.name.startswith('.')], [])

    def test_connection_lost_then_restored_retries_file(self):
        mount = FakeMount(self.phone)
        real_open = open
        failed = []

        def flaky_open(path, mode='r', *a, **k):
            if 'IMG_2' in str(path) and 'r' in mode and not failed:
                failed.append(path)
                mount.alive = False
                raise OSError(107, "Transport endpoint is not connected")
            return real_open(path, mode, *a, **k)
        with mock.patch('builtins.open', flaky_open):
            s = bk.transfer(self.src, self.dest, set(), {'.jpg'}, mount=mount)
        self.assertEqual((mount.remounts, s['copied'], s['errors'], s['conn_lost']), (1, 2, [], False))

    def test_connection_lost_for_good_stops(self):
        mount = FakeMount(self.phone, reconnect=False)
        real_open = open

        def dead_open(path, mode='r', *a, **k):
            if 'Camera' in str(path) and 'r' in mode:
                mount.alive = False
                raise OSError(107, "Transport endpoint is not connected")
            return real_open(path, mode, *a, **k)
        with mock.patch('builtins.open', dead_open):
            s = bk.transfer(self.src, self.dest, set(), EXTS, mount=mount)
        self.assertTrue(s['conn_lost'])
        self.assertEqual(len(s['errors']), 1)                            # s'arrête au 1er fichier

    def test_backup_mount_failure_and_flow(self):
        with mock.patch.object(bk.kdeconnect, 'DeviceMount', lambda _id: mock.MagicMock(
                __enter__=lambda self: None, __exit__=lambda *a: None)):
            with self.assertRaises(bk.BackupError):
                bk.backup("id", self.dest, None, EXTS)
        with mock.patch.object(bk.kdeconnect, 'DeviceMount', lambda _id: FakeMount(self.phone)):
            s = bk.backup("id", self.dest, self.lib, EXTS)
        self.assertEqual((s['copied'], s['skipped'], s['source']), (2, 1, str(self.src)))


if __name__ == '__main__':
    unittest.main()
