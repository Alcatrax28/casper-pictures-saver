"""Visages et albums, avec un détecteur simulé (OpenCV non requis)."""

import os
import tempfile
import unittest
import zlib
from pathlib import Path

import numpy as np

from core import albums
from core import faces as fc

rng = np.random.default_rng(0)
PEOPLE = {name: fc._unit(rng.normal(size=128)) for name in ("alice", "bob", "carol")}
PETS = {name: fc._unit(rng.normal(size=384)) for name in ("echo", "casper", "rex")}
SPECIES = {"echo": 'cat', "casper": 'cat', "rex": 'dog'}


def face_of(name, seed):
    """Empreinte d'un visage de name : la sienne, légèrement bruitée (cosinus ~0,9)."""
    noise = np.random.default_rng(seed).normal(scale=0.035, size=128)
    return fc._unit(PEOPLE[name] + noise)


def fake_detect(path):
    """Le nom du fichier dit qui est sur la photo : « alice-bob_3.jpg »."""
    stem, _, seed = path.stem.partition('_')
    return [((10 * i, 0, 50, 50), face_of(n, zlib.crc32(f'{path.name}{i}'.encode())), b'jpg')
            for i, n in enumerate(stem.split('-')) if n in PEOPLE]


def fake_animals(path):
    """Idem pour les animaux : « alice-echo_3.jpg » contient Alice et Echo."""
    out = []
    for i, n in enumerate(path.stem.partition('_')[0].split('-')):
        if n in PETS:
            noise = np.random.default_rng(zlib.crc32(f'{path.name}{i}'.encode())).normal(scale=0.02, size=384)
            out.append((SPECIES[n], (10 * i, 60, 80, 80), fc._unit(PETS[n] + noise), b'jpg'))
    return out


def group_of(conn, name):
    """Le groupe dont les visages sont ceux de name."""
    for g in fc.groups(conn):
        v = fc._vec(conn.execute("SELECT embedding FROM faces WHERE id = ?", (g[0],)).fetchone()[0])
        if v @ PEOPLE[name] > 0.8:
            return g
    raise AssertionError(f"aucun groupe pour {name}")


class FacesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.lib, self.db = root / "photos", root / "faces.db"
        self.lib.mkdir()
        for i, n in enumerate(["alice_1", "alice_2", "alice-bob_3", "bob_4", "bob_5", "carol_6"]):
            self.photo(n, i)

    def tearDown(self):
        self.tmp.cleanup()

    def photo(self, stem, k):
        p = self.lib / f"{stem}.jpg"
        p.write_bytes(stem.encode() * (k + 1))      # tailles différentes
        os.utime(p, (1_000_000 + k, 1_000_000 + k))
        return p

    def scan(self):
        return fc.scan(self.lib, self.db, detect_fn=fake_detect, animal_fn=fake_animals)

    def conn(self):
        c = fc.connect(self.db)
        self.addCleanup(c.close)
        return c

    def test_groups_separate_people(self):
        s = self.scan()
        self.assertEqual((s['photos'], s['analysed'], s['faces']), (6, 6, 7))
        sizes = sorted(len(g) for g in fc.groups(self.conn()))
        self.assertEqual(sizes, [1, 3, 3])          # carol, alice ×3, bob ×3

    def test_named_reference_recognises_new_photos(self):
        self.scan()
        c = self.conn()
        pid = fc.name_faces(c, group_of(c, "alice"), "Alice")
        self.assertEqual(c.execute("SELECT COUNT(*) FROM faces WHERE is_ref = 1").fetchone()[0], 1)

        self.photo("alice_7", 7)
        s = self.scan()
        self.assertEqual((s['analysed'], s['suggested']), (1, 1))    # seule la nouvelle est analysée
        rows = fc.faces(c, person_id=pid)
        self.assertEqual(sorted((Path(r[2]).name, r[3]) for r in rows)[-1], ("alice_7.jpg", 0))

        # « Pas cette personne » : plus jamais proposé
        new_face = next(r[0] for r in rows if r[3] == 0)
        fc.reject_faces(c, [new_face])
        self.assertEqual(fc.suggest(c), 0)

    def test_find_more_uses_every_confirmed_face(self):
        self.scan()
        c = self.conn()
        pid = fc.name_faces(c, group_of(c, "alice"), "Alice")
        c.execute("UPDATE faces SET is_ref = 0")                      # plus aucune référence
        c.commit()
        self.photo("alice_7", 7)
        self.assertEqual(self.scan()['suggested'], 0)
        self.assertEqual(fc.suggest(c, person_id=pid), 1)              # ses visages validés suffisent
        self.assertEqual(fc.suggest(c, person_id=pid), 0)

    def test_renamed_or_moved_photo_keeps_names(self):
        self.scan()
        c = self.conn()
        fid = c.execute("SELECT f.id FROM faces f JOIN photos p ON p.id = f.photo_id "
                        "WHERE p.path LIKE '%carol_6.jpg'").fetchone()[0]
        fc.name_faces(c, [fid], "Carol")
        (self.lib / "2024").mkdir()
        (self.lib / "carol_6.jpg").rename(self.lib / "2024" / "IMG_renomme.jpg")
        s = self.scan()
        self.assertEqual((s['analysed'], s['moved']), (0, 1))
        self.assertEqual([p.name for p in fc.photos_with(c, [fc._person_id(c, "Carol", 'face')])],
                         ["IMG_renomme.jpg"])

    def test_vanished_photo_hidden_but_reference_kept(self):
        self.scan()
        c = self.conn()
        fid = c.execute("SELECT f.id FROM faces f JOIN photos p ON p.id = f.photo_id "
                        "WHERE p.path LIKE '%carol_6.jpg'").fetchone()[0]
        pid = fc.name_faces(c, [fid], "Carol")
        (self.lib / "carol_6.jpg").unlink()
        self.scan()
        self.assertEqual(fc.photos_with(c, [pid]), [])                 # plus proposée en album
        self.photo("carol_8", 8)
        self.assertEqual(self.scan()['suggested'], 1)                  # la référence sert encore

    def test_album_selection_and_copy(self):
        self.scan()
        c = self.conn()
        ids = {name: fc.name_faces(c, group_of(c, name.lower()), name) for name in ("Alice", "Bob")}
        both = fc.photos_with(c, [ids["Alice"], ids["Bob"]], every=True)
        either = fc.photos_with(c, [ids["Alice"], ids["Bob"]], every=False)
        self.assertEqual([p.name for p in both], ["alice-bob_3.jpg"])
        self.assertEqual(len(either), 5)

        dest = Path(self.tmp.name) / "album"
        s = albums.copy_album(either, dest)
        self.assertEqual((s['copied'], s['identical'], s['errors']), (5, 0, []))
        self.assertTrue(all(p.exists() for p in either))               # copie, pas déplacement
        s = albums.copy_album(either, dest)
        self.assertEqual((s['copied'], s['identical']), (0, 5))        # relance : rien en double

    def test_background_category_proposes_reseen_faces(self):
        self.scan()
        c = self.conn()
        carol = group_of(c, "carol")
        bg = fc.name_faces(c, carol, "Arrière-plan")
        self.assertTrue(fc.is_category(c, bg))
        self.assertEqual(c.execute("SELECT COUNT(*) FROM faces WHERE is_ref = 1").fetchone()[0], 0)
        self.photo("carol_9", 9)                                      # même inconnue, autre photo
        self.assertEqual(self.scan()['suggested'], 1)
        self.assertEqual([r[3] for r in fc.faces(c, person_id=bg)], [0, 1])   # proposée, puis validée
        self.assertEqual([r[1] for r in fc.people(c)], ["Arrière-plan", "Secondaires"])

    def test_old_database_gets_categories(self):
        import sqlite3
        old = sqlite3.connect(self.db)
        old.executescript("CREATE TABLE people (id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL);"
                          "INSERT INTO people (name) VALUES ('Alice');")
        old.commit()
        old.close()
        self.assertEqual([(r[1], r[5]) for r in fc.people(self.conn())],
                         [("Alice", 0), ("Arrière-plan", 1), ("Secondaires", 1)])

    def test_rename_person_merges(self):
        self.scan()
        c = self.conn()
        a = fc.name_faces(c, group_of(c, "alice"), "Alice")
        b = fc.name_faces(c, group_of(c, "bob"), "Bob")
        self.assertEqual(fc.rename_person(c, b, "Alice"), a)
        self.assertEqual([row[1] for row in fc.people(c) if not row[5]], ["Alice"])

    def test_pets_named_recognised_and_kept_apart(self):
        for k, stem in enumerate(["echo_10", "echo_11", "alice-echo_12", "casper_13", "rex_14"]):
            self.photo(stem, 10 + k)
        s = self.scan()
        self.assertEqual((s['faces'], s['animals']), (8, 5))
        c = self.conn()
        self.assertEqual(sorted(len(g) for g in fc.groups(c, 'animal')), [1, 1, 3])
        echo = next(g for g in fc.groups(c, 'animal') if len(g) == 3)
        pid = fc.name_faces(c, echo, "Echo")
        self.assertEqual([r[1] for r in fc.people(c, 'animal')], ["Echo"])
        self.assertNotIn("Echo", [r[1] for r in fc.people(c)])         # pas parmi les personnes

        self.photo("echo_15", 15)
        self.assertEqual(self.scan()['suggested'], 1)                  # Echo reconnue, pas Casper
        self.assertEqual(len(fc.faces(c, person_id=pid)), 4)

        with self.assertRaises(ValueError):                            # un nom = une personne OU un animal
            fc.name_faces(c, group_of(c, "bob"), "Echo")

        names = lambda ps: sorted(p.name for p in ps)
        self.assertEqual(names(fc.photos_with(c, ['dog'])), ["rex_14.jpg"])
        self.assertEqual(len(fc.photos_with(c, ['cat'])), 5)
        alice = fc.name_faces(c, group_of(c, "alice"), "Alice")
        self.assertEqual(names(fc.photos_with(c, [alice, pid])), ["alice-echo_12.jpg"])

    def test_photos_analysed_before_animals_are_reread_once(self):
        self.photo("carol-echo_7", 7)
        self.scan()
        c = self.conn()
        carol = fc.name_faces(c, group_of(c, "carol"), "Carol")
        c.execute("DELETE FROM faces WHERE kind <> 'face'")              # base d'avant les animaux
        c.execute("UPDATE photos SET animals = 0")
        c.commit()
        s = self.scan()
        self.assertEqual((s['analysed'], s['faces'], s['animals']), (0, 0, 1))
        self.assertEqual(len(fc.faces(c, person_id=carol)), 2)         # noms intacts
        self.assertEqual(self.scan()['animals'], 0)                    # une seule fois

    def test_delete_all(self):
        self.scan()
        self.assertTrue(self.db.exists())
        fc.delete_all(self.db)
        self.assertFalse(self.db.exists())


if __name__ == '__main__':
    unittest.main()
