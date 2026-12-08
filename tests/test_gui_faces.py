"""Pages Visages (F6) et Albums (F7), avec le détecteur simulé de test_faces."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox

from core import faces as fc
from gui.album_page import AlbumPage
from gui.faces_page import DATA, FacesPage
from tests.test_faces import fake_animals, fake_detect, group_of
from tests.test_gui_update import _wait


class FacesPagesTest(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.lib = self.root / "photos"
        self.lib.mkdir()
        for k, stem in enumerate(["alice_1", "alice_2", "alice-bob_3", "bob_4"]):
            Image.new('RGB', (200 + k, 150), (40 * k, 90, 120)).save(self.lib / f"{stem}.jpg")
        for p in [mock.patch.object(fc, 'DB_PATH', self.root / "faces.db"),
                  mock.patch.object(fc, 'detect', fake_detect),
                  mock.patch.object(fc, 'detect_animals', fake_animals),
                  mock.patch.object(QMessageBox, 'information', lambda *a, **k: None)]:
            p.start()
            self.addCleanup(p.stop)

    def test_scan_name_preview_and_album(self):
        page = FacesPage()
        self.addCleanup(lambda: page.conn.close())
        page.resize(1000, 600)
        page.show()
        page.folder.setText(str(self.lib))
        page._scan()
        _wait(page.worker)
        self.assertIn("5 visage(s)", page.summary.text())
        kinds = [page.groups.item(i).data(DATA)[0] for i in range(page.groups.count())]
        self.assertEqual(kinds, ['category', 'category', 'group', 'group'])

        alice = tuple(group_of(page.conn, "alice"))
        page.groups.setCurrentRow(next(i for i in range(page.groups.count())
                                       if page.groups.item(i).data(DATA)[1] == alice))
        page.grid.item(0).setSelected(True)                            # un seul visage du groupe
        with mock.patch.object(QInputDialog, 'getItem', lambda *a, **k: ("Alice", True)):
            page._name()
        self.assertEqual(page.groups.currentItem().data(DATA)[0], 'group')   # on reste sur le tri
        self.assertEqual(page.grid.count(), 2)

        row = lambda text: next(page.groups.item(i) for i in range(page.groups.count())
                                if page.groups.item(i).text().startswith(text))
        center = lambda it: page.groups.visualItemRect(it).center()
        self.assertIs(page._drop_target(center(row("Alice"))), row("Alice"))
        self.assertIsNone(page._drop_target(center(row("Inconnu"))))   # pas de dépôt sur un inconnu
        page.grid.selectAll()
        page._assign(page._ids(), "Alice")                             # ce que fait le dépôt
        page.groups.setCurrentItem(row("Alice"))
        self.assertEqual(row("Alice").text(), "Alice  (3)")
        self.assertEqual(page.grid.item(0).text()[:1], "★")            # référence choisie

        page.grid.setCurrentRow(0)                                     # photo + cadres nommés
        self.assertFalse(page.photo.pixmap().isNull())

        # Bob en arrière-plan : la liste passe d'elle-même à l'inconnu suivant (il n'y en a plus)
        page.groups.setCurrentRow(next(i for i in range(page.groups.count())
                                       if page.groups.item(i).data(DATA)[0] == 'group'))
        page._to_category("Arrière-plan")
        self.assertTrue(page.groups.item(1).text().startswith("Arrière-plan  (2)"))

        album = AlbumPage()
        album.show()
        album.people.topLevelItem(0).setCheckState(0, Qt.Checked)
        self.assertEqual(album.photos.topLevelItemCount(), 3)
        album.dest.setText(str(self.root / "album"))
        album._copy()
        _wait(album.worker)
        self.assertEqual(len(list((self.root / "album").iterdir())), 3)
        self.assertEqual(len(list(self.lib.iterdir())), 4)             # originaux en place

    def test_animals_mode_and_album_tags(self):
        for k, stem in enumerate(["echo_5", "alice-echo_6"]):
            Image.new('RGB', (210 + k, 150), (10, 90, 120)).save(self.lib / f"{stem}.jpg")
        page = FacesPage()
        self.addCleanup(lambda: page.conn.close())
        page.show()
        page.folder.setText(str(self.lib))
        page._scan()
        _wait(page.worker)
        self.assertIn("2 animal(aux)", page.summary.text())

        page.animals_radio.setChecked(True)
        self.assertTrue(page.cat_btns[0].isHidden())
        self.assertEqual(page.reject_btn.text(), "Pas cet animal")
        self.assertEqual(page.groups.count(), 1)                       # un seul inconnu : Echo
        with mock.patch.object(QInputDialog, 'getItem', lambda *a, **k: ("Echo", True)):
            page._name()
        self.assertEqual(page.groups.currentItem().text(), "Echo  (2)")

        page.people_radio.setChecked(True)                             # Echo n'est pas une personne
        self.assertNotIn("Echo", [page.groups.item(i).text() for i in range(page.groups.count())])

        album = AlbumPage()
        album.show()
        tags = {album.people.topLevelItem(i).text(0): album.people.topLevelItem(i)
                for i in range(album.people.topLevelItemCount())}
        self.assertEqual(sorted(tags), ["Chats", "Echo"])
        tags["Chats"].setCheckState(0, Qt.Checked)
        self.assertEqual(album.photos.topLevelItemCount(), 2)


if __name__ == '__main__':
    unittest.main()
