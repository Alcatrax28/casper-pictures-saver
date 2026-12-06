"""Briques partagées : tâche de fond annulable + panneau de progression animé."""

import threading

from PySide6.QtCore import QThread, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QProgressBar, QPushButton,
                               QVBoxLayout, QWidget)

_CAT = [
    " /\\_/\\ \n( ^.^ )~ ",
    " /\\_/\\ \n( -.^ )  ",
    " /\\_/\\ \n( ^.^ )~~",
    " /\\_/\\ \n( ^.- )  ",
]


class Worker(QThread):
    """Exécute fn(progress=…, cancelled=…) hors du thread graphique."""
    progressed = Signal(str, int, int, str)
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, *args, **kwargs):
        super().__init__()
        self._call = lambda: fn(*args, progress=self.progressed.emit,
                                cancelled=self._cancel.is_set, **kwargs)
        self._cancel = threading.Event()

    def cancel(self):
        self._cancel.set()

    def is_cancelled(self):
        return self._cancel.is_set()

    def run(self):
        try:
            self.succeeded.emit(self._call())
        except Exception as e:  # remonte à l'UI au lieu de tuer le thread en silence
            self.failed.emit(f"{type(e).__name__} : {e}")


class ProgressPanel(QWidget):
    """Chat animé + barre + fichier en cours + bouton Annuler (affichage de start → finish)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._frame = 0
        self._worker = None
        self.cat = QLabel()
        self.cat.setFont(QFont("monospace"))
        self.label = QLabel()
        self.label.setStyleSheet("font-weight: bold")
        self.bar = QProgressBar()
        self.file = QLabel()
        self.file.setStyleSheet("color: palette(placeholder-text)")
        self.cancel_btn = QPushButton("Annuler")
        self.cancel_btn.clicked.connect(self._on_cancel)

        top = QHBoxLayout()
        top.addWidget(self.cat)
        top.addWidget(self.label, 1)
        top.addWidget(self.cancel_btn)
        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(self.bar)
        lay.addWidget(self.file)

        self._timer = QTimer(self, interval=150, timeout=self._tick)
        self._tick()
        self.hide()

    def start(self, worker, label="Préparation…"):
        self._worker = worker
        worker.progressed.connect(self._on_progress)
        worker.finished.connect(self._finish)
        self.label.setText(label)
        self.file.clear()
        self.bar.setRange(0, 0)   # indéterminé tant qu'aucun total n'est connu
        self.cancel_btn.setEnabled(True)
        self.cancel_btn.setText("Annuler")
        self._timer.start()
        self.show()
        worker.start()

    def _on_progress(self, label, i, total, name):
        self.label.setText(label)
        self.bar.setRange(0, total)
        self.bar.setValue(i + 1)
        self.file.setText(name)

    def _on_cancel(self):
        self._worker.cancel()
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.setText("Annulation…")

    def _tick(self):
        self.cat.setText(_CAT[self._frame])
        self._frame = (self._frame + 1) % len(_CAT)

    def _finish(self):
        self._timer.stop()
        self.hide()
        self._worker = None
