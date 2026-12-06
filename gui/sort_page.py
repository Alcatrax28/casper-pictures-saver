"""F5 — Tri de photos et vidéos par année (interface graphique)."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QButtonGroup, QFileDialog, QFormLayout, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QRadioButton, QVBoxLayout,
                               QWidget)

from core import sort as st

from .widgets import CheckTree, ProgressPanel, Worker

ORANGE = QBrush(QColor(210, 120, 0))


class SortPage(QWidget):
    def __init__(self):
        super().__init__()
        self.worker = None
        self.src_root = None
        self.interrupted = False

        # ── Dossiers ──
        pictures = Path.home() / 'Images'
        self.src = self._folder_row("Dossier à trier", str(pictures))
        self.dst_photos = self._folder_row("Destination des photos", "")
        self.dst_videos = self._folder_row("Destination des vidéos", "")
        form = QFormLayout()
        for label, (edit, row) in (("Source :", self.src), ("Photos → :", self.dst_photos),
                                   ("Vidéos → :", self.dst_videos)):
            form.addRow(label, row)
            edit.textChanged.connect(self._refresh_dest)

        self.copy = QRadioButton("Copier (la source n'est pas modifiée)")
        self.move = QRadioButton("Déplacer")
        self.copy.setChecked(True)
        grp = QButtonGroup(self)
        grp.addButton(self.copy)
        grp.addButton(self.move)
        self.move.toggled.connect(self._refresh_dest)
        self.scan_btn = QPushButton("Analyser", clicked=self._scan)
        self.scan_btn.setDefault(True)
        opts = QHBoxLayout()
        opts.addWidget(self.copy)
        opts.addWidget(self.move)
        opts.addStretch()
        opts.addWidget(self.scan_btn)
        form.addRow("Mode :", opts)

        self.progress = ProgressPanel()

        # ── Aperçu ──
        self.tree = CheckTree(["Fichier", "Année", "Date trouvée via", "Destination"])
        self.tree.setSortingEnabled(True)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.header().setSectionResizeMode(3, QHeaderView.Stretch)
        self.tree.itemChanged.connect(self._update_summary)

        # ── Actions ──
        self.summary = QLabel()
        self.run_btn = QPushButton("Lancer le tri", clicked=self._run)
        bottom = QHBoxLayout()
        bottom.addWidget(QPushButton("Tout cocher", clicked=lambda: self.tree.set_all(True)))
        bottom.addWidget(QPushButton("Tout décocher", clicked=lambda: self.tree.set_all(False)))
        bottom.addWidget(self.summary, 1)
        bottom.addWidget(self.run_btn)

        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(self.progress)
        lay.addWidget(self.tree, 1)
        lay.addLayout(bottom)
        self._update_summary()

    def _folder_row(self, title, value):
        edit = QLineEdit(value)
        edit.setPlaceholderText("Choisir un dossier…")
        btn = QPushButton("Parcourir…")

        def pick():
            start = edit.text() or self.src[0].text()
            if d := QFileDialog.getExistingDirectory(self, title, start):
                edit.setText(d)
        btn.clicked.connect(pick)
        row = QHBoxLayout()
        row.addWidget(edit, 1)
        row.addWidget(btn)
        return edit, row

    # ── Analyse ──────────────────────────────────────────────────────────────

    def _start(self, worker, on_done):
        self.worker = worker
        self.progress.run(worker, on_done,
                          disable=(self.scan_btn, self.run_btn, self.tree, self.copy, self.move),
                          on_finished=self._update_summary)

    def _scan(self):
        src = Path(self.src[0].text()).expanduser()
        if not src.is_dir():
            QMessageBox.warning(self, "Dossier introuvable", f"« {src} » n'est pas un dossier.")
            return
        self.src_root = src
        self.interrupted = False
        self.tree.clear()
        self._start(Worker(lambda progress, cancelled:
                           st.analyse(st.list_media(src), progress, cancelled)), self._on_analysed)

    def _on_analysed(self, items):
        self.interrupted = self.worker.is_cancelled()
        self.tree.setSortingEnabled(False)
        self.tree.blockSignals(True)
        for item in items:
            path, year, origin = item
            it = self.tree.add([str(path.relative_to(self.src_root)),
                                str(year) if year else "—", origin, ""], item)
            if origin == "date de modification":
                it.setForeground(2, ORANGE)
                it.setToolTip(2, "Ni EXIF ni date dans le nom : l'année vient de la date de "
                                 "modification, qui peut être celle d'une copie.")
        self.tree.blockSignals(False)
        self.tree.setSortingEnabled(True)
        self.tree.sortByColumn(1, Qt.AscendingOrder)
        for c in (1, 2):
            self.tree.resizeColumnToContents(c)
        self._refresh_dest()

    # ── Aperçu des destinations ──────────────────────────────────────────────

    def _refresh_dest(self, *_):
        photos, videos = self.dst_photos[0].text(), self.dst_videos[0].text()
        self.tree.blockSignals(True)
        for it in self.tree.items():
            path, year, _ = it.data(0, Qt.UserRole)
            if year is None:
                dest = f"{st.ERROR_DIR}/" if self.move.isChecked() else "laissé en place (sans date)"
            else:
                base = videos if st.is_video(path) else photos
                dest = str(Path(base) / str(year)) if base else "⚠ destination à choisir"
            it.setText(3, dest)
        self.tree.blockSignals(False)
        self._update_summary()

    def _update_summary(self, *_):
        items = self.tree.checked()
        if not self.tree.topLevelItemCount():
            self.summary.setText("Choisissez les dossiers puis « Analyser ».")
        else:
            years = {}
            for _, y, _ in items:
                years[y] = years.get(y, 0) + 1
            parts = [f"{y} : {n}" for y, n in sorted((k, v) for k, v in years.items() if k)]
            if None in years:
                parts.append(f"sans date : {years[None]}")
            text = f"{len(items)} fichier(s) — " + " · ".join(parts)
            if self.interrupted:
                text = "⚠ Analyse interrompue, liste incomplète — " + text
            self.summary.setText(text)
        self.run_btn.setEnabled(bool(items) and not self.progress.busy)

    # ── Tri ──────────────────────────────────────────────────────────────────

    def _run(self):
        items = self.tree.checked()
        photos, videos = self.dst_photos[0].text().strip(), self.dst_videos[0].text().strip()
        needs_photos = any(y and not st.is_video(p) for p, y, _ in items)
        needs_videos = any(y and st.is_video(p) for p, y, _ in items)
        if (needs_photos and not photos) or (needs_videos and not videos):
            QMessageBox.warning(self, "Destination manquante",
                                "Choisissez la destination des photos et des vidéos.")
            return
        move = self.move.isChecked()
        msg = (f"{'Déplacer' if move else 'Copier'} {len(items)} fichier(s) vers les dossiers par année ?")
        if move:
            msg += "\n\nLes fichiers quitteront le dossier source."
        if QMessageBox.question(self, "Confirmer", msg) != QMessageBox.Yes:
            return
        self._start(Worker(st.transfer, items, Path(photos or "."), Path(videos or "."),
                           move, self.src_root), self._on_done)

    def _on_done(self, s):
        verb = "déplacé(s)" if self.move.isChecked() else "copié(s)"
        lines = [f"{s['done']} fichier(s) {verb}."]
        if s['identical']:
            lines.append(f"{s['identical']} déjà présent(s) à l'identique — ignoré(s).")
        if s['no_date']:
            lines.append(f"{s['no_date']} sans date" +
                         (f" → {st.ERROR_DIR}/" if self.move.isChecked() else " — laissé(s) en place."))
        if s['cancelled']:
            lines.append("Opération annulée en cours de route.")
        if s['by_year']:
            lines.append("\nRépartition :")
            for year, (p, v) in sorted(s['by_year'].items()):
                lines.append(f"  {year} : {p} photo(s), {v} vidéo(s)")
        if s['errors']:
            lines.append(f"\n{len(s['errors'])} erreur(s) :")
            lines += [f"• {f.name} : {e}" for f, e in s['errors'][:10]]
        box = QMessageBox.warning if s['errors'] else QMessageBox.information
        box(self, "Tri terminé", "\n".join(lines))
        self.tree.clear()
        self._update_summary()
