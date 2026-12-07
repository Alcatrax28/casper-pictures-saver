"""Fenêtre principale : barre latérale des modules + pages empilées."""

import os
import sys
from pathlib import Path

from PySide6.QtCore import QLibraryInfo, QLocale, Qt, QTranslator
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QHBoxLayout,
                               QLabel, QListWidget, QListWidgetItem, QMainWindow,
                               QStackedWidget, QVBoxLayout, QWidget)

import updater
from version import APP_NAME, __version__

from .album_page import AlbumPage
from .backup_page import BackupPage
from .changelog_page import ChangelogPage
from .convert_page import ConvertPage
from .duplicates_page import DuplicatesPage
from .faces_page import FacesPage
from .rename_page import RenamePage
from .sort_page import SortPage
from .update_banner import UpdateBanner

# PyInstaller extrait les données dans sys._MEIPASS
_ROOT = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent.parent))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} — v{__version__}")
        self.resize(1100, 720)

        pages = [
            ("F1", "Télécharger", BackupPage()),
            ("F2", "Doublons", DuplicatesPage()),
            ("F3", "Convertir", ConvertPage()),
            ("F4", "Renommer", RenamePage()),
            ("F5", "Trier", SortPage()),
            ("F6", "Visages et animaux", FacesPage()),
            ("F7", "Albums", AlbumPage()),
        ]

        help_menu = self.menuBar().addMenu("&Aide")
        help_menu.addAction("&Changelog", self.show_changelog)

        self.nav = QListWidget()
        self.nav.setFixedWidth(210)
        self.stack = QStackedWidget()
        for i, (key, label, page) in enumerate(pages):
            self.nav.addItem(QListWidgetItem(f"{key}   {label}"))
            self.stack.addWidget(page)
            # Raccourcis F1…F7
            QShortcut(QKeySequence(key), self, activated=lambda i=i: self.nav.setCurrentRow(i))
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.setCurrentRow(0)

        logo = QLabel()
        logo.setPixmap(QIcon(str(_ROOT / 'icon.png')).pixmap(96, 96))
        logo.setAlignment(Qt.AlignCenter)
        side = QVBoxLayout()
        side.addWidget(logo)
        side.addWidget(self.nav, 1)

        self.banner = UpdateBanner()
        QShortcut(QKeySequence("F9"), self, activated=self.banner.install)
        right = QVBoxLayout()
        right.addWidget(self.banner)
        right.addWidget(self.stack, 1)

        central = QWidget()
        lay = QHBoxLayout(central)
        lay.addLayout(side)
        lay.addLayout(right, 1)
        self.setCentralWidget(central)

    def show_changelog(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Changelog")
        dlg.resize(800, 600)
        buttons = QDialogButtonBox(QDialogButtonBox.Close, rejected=dlg.reject)
        lay = QVBoxLayout(dlg)
        lay.addWidget(ChangelogPage())
        lay.addWidget(buttons)
        dlg.exec()

    def closeEvent(self, event):
        # Un QThread détruit en cours d'exécution fait avorter le processus :
        # on arrête proprement la tâche (après le fichier en cours) pour que
        # ses écritures finales — journal d'annulation du renommage — aient lieu.
        holders = [self.stack.widget(i) for i in range(self.stack.count())] + [self.banner]
        for holder in holders:
            worker = getattr(holder, 'worker', None)
            if worker is not None and worker.isRunning():
                worker.cancel()
                worker.wait()
        event.accept()


def main():
    # Qt embarqué par PySide6 ne charge pas l'intégration Plasma du système :
    # le portail XDG fournit les fenêtres de dialogue natives (KDE), en français.
    os.environ.setdefault('QT_QPA_PLATFORMTHEME', 'xdgdesktopportal')
    app = QApplication(sys.argv)
    # Boutons et textes standard de Qt (Oui/Non, Annuler…) dans la langue du système
    translator = QTranslator(app)
    if translator.load(QLocale.system(), 'qtbase', '_',
                       QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
        app.installTranslator(translator)
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(QIcon(str(_ROOT / 'icon.png')))
    win = MainWindow()
    win.show()
    win.banner.check()   # ici et pas dans MainWindow : les tests n'appellent pas GitHub
    code = app.exec()
    if win.banner.restart_requested:
        updater.restart()   # remplace le processus : ne revient pas
    return code
