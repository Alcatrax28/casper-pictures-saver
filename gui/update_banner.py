"""F9 — Bannière « mise à jour disponible » et installation (logique : updater.py)."""

from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout

import updater
from version import __version__

from .widgets import ProgressPanel, Worker


def _check(progress, cancelled):
    return updater.check()


def _install(mode, progress, cancelled):
    """Retourne (True, tag installé) ou (False, message) — jamais d'exception."""
    try:
        if mode == 'binary':
            def on_bytes(got, total):
                if cancelled():   # install_binary nettoie son fichier temporaire
                    raise InterruptedError("annulé")
                progress("Téléchargement…", got - 1, total,
                         f"{got / 1e6:.1f} / {total / 1e6:.1f} Mo")
            return True, updater.install_binary(on_bytes)
        progress("Mise à jour des sources (git pull)…", 0, 0, "")
        updater.install_git()
        return True, None
    except updater.UpdateError as e:
        return False, "Téléchargement annulé." if cancelled() else str(e)


class UpdateBanner(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.worker = None
        self.latest = None
        self.restart_requested = False
        self.setStyleSheet("UpdateBanner { background: #f5c518; border-radius: 4px; }"
                           "UpdateBanner QLabel { color: black; }")
        self.text = QLabel()
        self.install_btn = QPushButton("Installer  (F9)", clicked=self.install)
        row = QHBoxLayout()
        row.addWidget(self.text, 1)
        row.addWidget(self.install_btn)
        self.progress = ProgressPanel()
        lay = QVBoxLayout(self)
        lay.addLayout(row)
        lay.addWidget(self.progress)
        self.hide()

    def check(self):
        """Vérification en tâche de fond (cache 24 h, silencieuse hors ligne)."""
        self.worker = Worker(_check)
        self.worker.succeeded.connect(self._on_checked)
        self.worker.start()

    def _on_checked(self, latest):
        self.latest = latest
        if latest:
            self.text.setText(f"<b>Mise à jour disponible :</b> v{__version__} → {latest}")
            self.show()

    def install(self):
        if not self.latest or (self.worker and self.worker.isRunning()):
            return
        mode = updater.install_mode()
        if mode is None:
            QMessageBox.information(
                self, "Mise à jour",
                f"Nouvelle version disponible : {self.latest}<br><br>"
                "Mise à jour automatique impossible ici (dossier du programme non inscriptible, "
                "ou lancement hors binaire / dépôt git).<br>Téléchargez-la manuellement :<br>"
                f"<a href='{updater.RELEASES_URL}'>{updater.RELEASES_URL}</a>")
            return
        how = ("Le binaire sera téléchargé depuis GitHub et vérifié (SHA-256)" if mode == 'binary'
               else "Les sources seront mises à jour via « git pull »")
        if QMessageBox.question(self, "Installer la mise à jour",
                                f"v{__version__} → {self.latest}\n\n{how}, "
                                "puis le programme redémarrera.") != QMessageBox.Yes:
            return
        self.worker = Worker(_install, mode)
        self.progress.run(self.worker, self._on_installed, disable=(self.install_btn,))

    def _on_installed(self, result):
        ok, info = result
        if not ok:
            QMessageBox.warning(self, "Mise à jour échouée",
                                f"{info}\n\nLa version actuelle reste installée et fonctionnelle.")
            return
        QMessageBox.information(self, "Mise à jour installée",
                                f"{info or self.latest} installée.\nLe programme va redémarrer.")
        self.restart_requested = True
        self.window().close()
