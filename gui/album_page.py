"""F7 — Albums : photos où figurent les personnes choisies, copiées dans un dossier."""

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QRadioButton, QSplitter, QVBoxLayout, QWidget)

from core import albums
from core import faces as fc

from .widgets import CheckTree, ProgressPanel, Worker


class AlbumPage(QWidget):
    def __init__(self):
        super().__init__()
        self.worker = None

        self.people = CheckTree(["Personne", "Photos"])
        self.people.itemChanged.connect(self._search)
        self.every = QRadioButton("Toutes les personnes cochées sur la photo")
        self.any = QRadioButton("Au moins une")
        self.every.setChecked(True)
        self.every.toggled.connect(self._search)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.addWidget(QLabel("Personnes (nommées dans F6 Visages) :"))
        lv.addWidget(self.people, 1)
        lv.addWidget(self.every)
        lv.addWidget(self.any)

        self.photos = CheckTree(["Photo", "Dossier"])
        self.photos.itemChanged.connect(self._update_summary)
        self.photos.itemDoubleClicked.connect(
            lambda it, _c: QDesktopServices.openUrl(QUrl.fromLocalFile(str(it.data(0, Qt.UserRole)))))
        split = QSplitter()
        split.addWidget(left)
        split.addWidget(self.photos)
        split.setStretchFactor(1, 2)

        self.dest = QLineEdit(str(Path.home() / 'Images' / 'Albums'))
        browse = QPushButton("Parcourir…", clicked=self._browse)
        self.copy_btn = QPushButton("Copier dans l'album", clicked=self._copy)
        dest = QHBoxLayout()
        dest.addWidget(QLabel("Dossier de l'album :"))
        dest.addWidget(self.dest, 1)
        dest.addWidget(browse)
        dest.addWidget(self.copy_btn)

        self.progress = ProgressPanel()
        self.summary = QLabel()
        lay = QVBoxLayout(self)
        lay.addWidget(split, 1)
        lay.addWidget(self.summary)
        lay.addWidget(self.progress)
        lay.addLayout(dest)

    def showEvent(self, event):
        """Les noms ont pu changer dans F6 : liste rechargée à chaque affichage."""
        super().showEvent(event)
        if self.progress.busy:
            return
        checked = set(self.people.checked())
        conn = fc.connect()
        try:
            rows = fc.people(conn)
        finally:
            conn.close()
        self.people.blockSignals(True)
        self.people.clear()
        for pid, name, ok, todo, _, is_cat in rows:
            if is_cat:
                continue   # inconnus : pas de sens pour un album
            it = self.people.add([name, str(ok + todo)], pid)
            it.setCheckState(0, Qt.Checked if pid in checked else Qt.Unchecked)
        self.people.blockSignals(False)
        self._search()

    def _search(self):
        ids = self.people.checked()
        conn = fc.connect()
        try:
            paths = fc.photos_with(conn, ids, every=self.every.isChecked())
        finally:
            conn.close()
        self.photos.blockSignals(True)
        self.photos.clear()
        for p in paths:
            self.photos.add([p.name, str(p.parent)], p)
        self.photos.blockSignals(False)
        self._update_summary()

    def _update_summary(self, *_):
        n, total = len(self.photos.checked()), self.photos.topLevelItemCount()
        if not self.people.topLevelItemCount():
            self.summary.setText("Aucune personne nommée : commencez par F6 Visages.")
        elif not self.people.checked():
            self.summary.setText("Cochez une ou plusieurs personnes.")
        else:
            self.summary.setText(f"{n} photo(s) cochée(s) sur {total}. Les photos sont copiées : "
                                 "les originaux ne bougent pas.")
        self.copy_btn.setEnabled(n > 0 and not self.progress.busy)

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Dossier de l'album", self.dest.text())
        if d:
            self.dest.setText(d)

    def _copy(self):
        dest = Path(self.dest.text()).expanduser()
        paths = self.photos.checked()
        self.worker = Worker(albums.copy_album, paths, dest)
        self.progress.run(self.worker, lambda s: self._on_copied(s, dest),
                          disable=(self.copy_btn, self.people, self.photos),
                          on_finished=self._update_summary)

    def _on_copied(self, s, dest):
        lines = [f"{s['copied']} photo(s) copiée(s) dans {dest}."]
        if s['identical']:
            lines.append(f"{s['identical']} déjà présente(s), ignorée(s).")
        if s['cancelled']:
            lines.append("Copie interrompue.")
        if s['errors']:
            lines.append(f"{len(s['errors'])} erreur(s) :")
            lines += [f"  {p.name} : {msg}" for p, msg in s['errors'][:10]]
        box = QMessageBox.warning if s['errors'] else QMessageBox.information
        box(self, "Album", "\n".join(lines))
