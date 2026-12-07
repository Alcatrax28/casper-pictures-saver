"""python -m unittest discover tests"""

import json
import re
import tempfile
import unittest
from pathlib import Path

from core import rename as rn


class RenameTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def touch(self, *names):
        for n in names:
            (self.d / n).parent.mkdir(parents=True, exist_ok=True)
            (self.d / n).write_text(n)

    def names(self):
        return sorted(str(p.relative_to(self.d)) for p in rn.list_files(self.d, True))

    def test_predefined(self):
        t = rn.make_transform(0)
        self.assertEqual(t(Path("IMG20240102030405.jpg"), 0), "IMG_20240102_030405.jpg")
        self.assertEqual(t(Path("img-2024-01-02-03-04-05x.mp4"), 0), "VID_20240102_030405x.mp4")
        self.assertIsNone(t(Path("photo.jpg"), 0))

    def test_conflicts_per_folder_and_no_overwrite(self):
        self.touch("a/x.jpg", "a/y.jpg", "b/x.jpg", "b/z.jpg")
        files = rn.list_files(self.d, True)
        t = rn.make_transform(2, find="y", replace="x")            # a/y → a/x (pris)
        p = {str(f.relative_to(self.d)): (n, c) for f, n, c in rn.plan(files, t)}
        self.assertEqual(p["a/y.jpg"], ("x_01.jpg", True))
        t = rn.make_transform(2, find="z", replace="q")            # b/z → b/q (libre)
        p = {str(f.relative_to(self.d)): (n, c) for f, n, c in rn.plan(files, t)}
        self.assertEqual(p["b/z.jpg"], ("q.jpg", False))

    def test_numbering_idempotent(self):
        self.touch("1_a.jpg")
        files = rn.list_files(self.d, False)
        t = rn.make_transform(4, sep="_", start=1, count=1)
        t2 = lambda p, i: "1_a.jpg"                                 # nom déjà correct
        self.assertEqual(rn.plan(files, t2)[0][1], None)
        self.assertEqual(rn.plan(files, t)[0][1], "1_1_a.jpg")

    def test_invalid_names_rejected(self):
        self.touch("ab.jpg")
        files = rn.list_files(self.d, False)
        for t in (rn.make_transform(6, rm_mode=1, n=10),           # nom vide → ".jpg"
                  rn.make_transform(2, find="a", replace="x/")):   # séparateur de dossier
            self.assertIsNone(rn.plan(files, t)[0][1])
        with self.assertRaises(re.error):
            rn.make_transform(2, find="(", regex=True)

    def test_apply_and_chained_undo(self):
        self.touch("a.jpg", "sub/b.jpg")
        for mode, kw in ((1, {'prefix': 'P_'}), (3, {'case': 0})):
            files = rn.list_files(self.d, True)
            ok, err, _ = rn.apply(self.d, rn.plan(files, rn.make_transform(mode, **kw)))
            self.assertEqual((ok, err), (2, 0))
        self.assertEqual(self.names(), ["P_A.jpg", "sub/P_B.jpg"])
        ok, err, _ = rn.undo(self.d)
        self.assertEqual((ok, err), (2, 0))
        self.assertEqual(self.names(), ["a.jpg", "sub/b.jpg"])
        self.assertFalse(rn.has_undo(self.d))

    def test_undo_log_never_stuck(self):
        self.touch("a.jpg", "c.jpg")
        apply = lambda t: rn.apply(self.d, rn.plan(rn.list_files(self.d, False), t))
        apply(rn.make_transform(1, prefix="b"))                  # a→ba, c→bc
        apply(rn.make_transform(6, rm_mode=0, n=1))              # retour à a, c
        self.assertFalse(rn.has_undo(self.d))                     # rien à annuler
        apply(rn.make_transform(1, prefix="z"))                  # a→za, c→zc
        (self.d / "zc.jpg").unlink()                              # supprimé entre-temps
        ok, err, _ = rn.undo(self.d)
        self.assertEqual((ok, err), (1, 1))
        self.assertFalse(rn.has_undo(self.d))                     # entrée orpheline retirée

    def test_forged_undo_log_cannot_leave_folder(self):
        folder, outside = self.d / "photos", self.d / "dehors"
        folder.mkdir()
        outside.mkdir()
        (folder / "piege.jpg").write_text("x")
        (outside / "cible.txt").write_text("y")
        (folder / rn.UNDO_FILE).write_text(json.dumps({
            "piege.jpg": "../dehors/autostart.desktop",            # ancien nom avec chemin
            "../dehors/cible.txt": "renomme.txt",                  # fichier hors du dossier
        }), encoding='utf-8')
        ok, err, _ = rn.undo(folder)
        self.assertEqual((ok, err), (0, 2))
        self.assertEqual(sorted(p.name for p in outside.iterdir()), ["cible.txt"])
        self.assertTrue((folder / "piege.jpg").exists())
        self.assertFalse(rn.has_undo(folder))                     # faux journal effacé

    def test_apply_refuses_overwrite(self):
        self.touch("a.jpg")
        files = rn.list_files(self.d, False)
        plan = rn.plan(files, rn.make_transform(1, prefix="z"))
        self.touch("za.jpg")                                       # apparu entre aperçu et application
        self.assertEqual(rn.apply(self.d, plan)[:2], (0, 1))
        self.assertEqual((self.d / "za.jpg").read_text(), "za.jpg")


if __name__ == '__main__':
    unittest.main()
