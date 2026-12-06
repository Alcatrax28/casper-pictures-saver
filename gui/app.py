"""Fenêtre principale : barre latérale des modules + pages empilées."""

import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QMainWindow, QStackedWidget,
                               QVBoxLayout, QWidget)

import updater
from version import APP_NAME, __version__

from .backup_page import BackupPage
from .changelog_page import ChangelogPage
from .convert_page import ConvertPage
from .duplicates_page import DuplicatesPage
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
            ("F1", "Sauvegarde Android", BackupPage()),
            ("F2", "Doublons", DuplicatesPage()),
            ("F3", "Tri par date", SortPage()),
            ("F4", "Renommage", RenamePage()),
            ("F5", "Conversion", ConvertPage()),
            ("F6", "Changelog", ChangelogPage()),
        ]

        self.nav = QListWidget()
        self.nav.setFixedWidth(210)
        self.stack = QStackedWidget()
        for i, (key, label, page) in enumerate(pages):
            self.nav.addItem(QListWidgetItem(f"{key}   {label}"))
            self.stack.addWidget(page)
            # Raccourcis F1…F6 hérités de l'interface terminal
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

    def closeEvent(self, event):
        # Un QThread détruit en cours d'exécution fait avorter le processus :
        # on arrête proprement la tâche (après le fichier en cours) pour que
        # ses écritures finales — journal d'annulation F4 — aient lieu.
        holders = [self.stack.widget(i) for i in range(self.stack.count())] + [self.banner]
        for holder in holders:
            worker = getattr(holder, 'worker', None)
            if worker is not None and worker.isRunning():
                worker.cancel()
                worker.wait()
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(QIcon(str(_ROOT / 'icon.png')))
    win = MainWindow()
    win.show()
    win.banner.check()   # ici et pas dans MainWindow : les tests n'appellent pas GitHub
    code = app.exec()
    if win.banner.restart_requested:
        updater.restart()   # remplace le processus : ne revient pas
    return code
