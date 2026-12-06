"""F1 — Téléchargement depuis Android via KDE Connect (interface graphique)."""

from html import escape
from pathlib import Path

from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QVBoxLayout, QWidget)

from core import kdeconnect
from core import backup as bk

from .widgets import ProgressPanel, Worker


class BackupPage(QWidget):
    def __init__(self):
        super().__init__()
        self.worker = None
        self._searched = False

        # ── Appareil ──
        self.device = QComboBox()
        self.device.setMinimumWidth(260)
        self.refresh_btn = QPushButton("Actualiser", clicked=self._refresh)
        self.device_status = QLabel()
        self.device_status.setWordWrap(True)
        dev = QHBoxLayout()
        dev.addWidget(self.device)
        dev.addWidget(self.refresh_btn)
        dev.addWidget(self.device_status, 1)

        self.media = QComboBox()
        self.media.addItems([m[0] for m in bk.MEDIA_TYPES])

        # ── Dossiers ──
        self.dest, dest_row, self.dest_btn = self._folder_row(str(Path.home() / 'Images' / 'Téléphone'),
                                               "Dossier de destination sur le PC")
        self.use_compare = QCheckBox("Ignorer aussi ce qui est déjà dans :")
        self.compare, cmp_row, self.compare_btn = self._folder_row(str(Path.home() / 'Images'),
                                                                   "Dossier de comparaison")
        self.use_compare.toggled.connect(self._update_buttons)
        cmp = QHBoxLayout()
        cmp.addWidget(self.use_compare)
        cmp.addLayout(cmp_row, 1)
        hint = QLabel("La destination est toujours vérifiée : relancer la sauvegarde ne recopie "
                      "jamais un fichier déjà présent (comparaison par contenu, pas par nom).")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: palette(placeholder-text)")

        form = QFormLayout()
        form.addRow("Téléphone :", dev)
        form.addRow("Médias :", self.media)
        form.addRow("Destination :", dest_row)
        form.addRow("", cmp)
        form.addRow("", hint)

        self.start_btn = QPushButton("Lancer la sauvegarde", clicked=self._start)
        self.start_btn.setDefault(True)
        actions = QHBoxLayout()
        actions.addStretch()
        actions.addWidget(self.start_btn)

        self.progress = ProgressPanel()
        self.report = QLabel()
        self.report.setWordWrap(True)

        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addLayout(actions)
        lay.addWidget(self.progress)
        lay.addWidget(self.report)
        lay.addStretch()
        self._update_buttons()

    def _folder_row(self, value, title):
        edit = QLineEdit(value)
        btn = QPushButton("Parcourir…")

        def pick():
            if d := QFileDialog.getExistingDirectory(self, title, edit.text()):
                edit.setText(d)
        btn.clicked.connect(pick)
        row = QHBoxLayout()
        row.addWidget(edit, 1)
        row.addWidget(btn)
        return edit, row, btn

    def showEvent(self, event):
        # kdeconnect-cli n'est interrogé qu'à la première ouverture de la page
        if not self._searched:
            self._searched = True
            self._refresh()
        super().showEvent(event)

    # ── Appareils ────────────────────────────────────────────────────────────

    def _run(self, worker, on_done):
        self.worker = worker
        self.progress.run(worker, on_done,
                          disable=(self.refresh_btn, self.device, self.media, self.dest,
                                   self.dest_btn, self.use_compare, self.compare,
                                   self.compare_btn, self.start_btn),
                          on_finished=self._update_buttons)

    def _refresh(self):
        self.device_status.setText("Recherche…")
        self._run(Worker(lambda progress, cancelled: kdeconnect.list_devices()), self._on_devices)

    def _on_devices(self, devices):
        self.device.clear()
        if devices is None:
            self.device_status.setText("⚠ kdeconnect-cli est introuvable : installez KDE Connect.")
        elif not devices:
            self.device_status.setText("Aucun téléphone joignable. Ouvrez KDE Connect sur le "
                                       "téléphone, déverrouillez-le, puis « Actualiser ».")
        else:
            for d in devices:
                self.device.addItem(d['name'], d['id'])
            self.device_status.setText(f"{len(devices)} appareil(s) joignable(s).")

    def _update_buttons(self, *_):
        on = self.use_compare.isChecked() and not self.progress.busy
        self.compare.setEnabled(on)
        self.compare_btn.setEnabled(on)
        self.start_btn.setEnabled(self.device.count() > 0 and not self.progress.busy)

    # ── Sauvegarde ───────────────────────────────────────────────────────────

    def _start(self):
        dest = Path(self.dest.text()).expanduser()
        compare = Path(self.compare.text()).expanduser() if self.use_compare.isChecked() else None
        if compare is not None and not compare.is_dir():
            QMessageBox.warning(self, "Dossier introuvable", f"« {compare} » n'est pas un dossier.")
            return
        self.report.clear()
        exts = bk.MEDIA_TYPES[self.media.currentIndex()][1]
        self._run(Worker(bk.backup, self.device.currentData(), dest, compare, exts), self._on_done)

    def _on_done(self, s):
        lines = [f"<b>Sauvegarde depuis {escape(self.device.currentText())}</b> — "
                 f"source : {escape(s['source'])}",
                 f"✔ {s['copied']} fichier(s) copié(s)",
                 f"↷ {s['skipped']} déjà sauvegardé(s), ignoré(s)"]
        if s['cancelled']:
            lines.append("⚠ Annulé — le fichier en cours a été abandonné (rien de partiel n'est conservé).")
        if s['conn_lost']:
            lines.append("⚠ Connexion au téléphone perdue et non rétablie après 5 min. "
                         "Téléphone déverrouillé, KDE Connect ouvert ? Relancez : "
                         "ce qui est déjà copié sera ignoré.")
        if s['errors']:
            lines.append(f"✗ {len(s['errors'])} erreur(s) :")
            lines += [f"&nbsp;&nbsp;• {escape(name)} : {escape(err)}" for name, err in s['errors'][:10]]
            if len(s['errors']) > 10:
                lines.append(f"&nbsp;&nbsp;… et {len(s['errors']) - 10} autre(s)")
        self.report.setText("<br>".join(lines))
