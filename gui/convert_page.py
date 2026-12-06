"""F5 — Conversion d'images et de vidéos (interface graphique)."""

from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from core import convert as cv
from core.duplicates import fmt_size, fsize

from .duplicates_page import _trash
from .widgets import ProgressPanel, Worker

PATH = Qt.UserRole


class ConvertPage(QWidget):
    def __init__(self):
        super().__init__()
        self.worker = None
        self.busy = False
        self.root = None

        # ── Dossier ──
        self.folder = QLineEdit(str(Path.home() / 'Images'))
        self.folder.returnPressed.connect(self._load)
        self.recursive = QCheckBox("Sous-dossiers")
        self.recursive.toggled.connect(self._load)
        load = QPushButton("Charger", clicked=self._load)
        load.setDefault(True)
        top = QHBoxLayout()
        top.addWidget(QLabel("Dossier :"))
        top.addWidget(self.folder, 1)
        top.addWidget(QPushButton("Parcourir…", clicked=self._browse))
        top.addWidget(self.recursive)
        top.addWidget(load)

        # ── Mode ──
        self.mode = QComboBox()
        self.mode.addItems([m[0] for m in cv.MODES])
        self.mode.currentIndexChanged.connect(self._load)
        self.mode_desc = QLabel()
        self.mode_desc.setStyleSheet("color: palette(placeholder-text)")
        mode = QHBoxLayout()
        mode.addWidget(QLabel("Conversion :"))
        mode.addWidget(self.mode)
        mode.addWidget(self.mode_desc, 1)

        self.progress = ProgressPanel()

        # ── Fichiers ──
        self.tree = QTreeWidget()
        self.tree.setRootIsDecorated(False)
        self.tree.setHeaderLabels(["Source", "Taille", "Résultat"])
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.header().setSectionResizeMode(2, QHeaderView.Stretch)
        self.tree.itemChanged.connect(self._update_summary)

        # ── Actions ──
        self.summary = QLabel()
        self.keep = QCheckBox("Conserver les originaux")
        self.keep.setChecked(True)
        self.keep.setToolTip("Décoché : les originaux convertis avec succès vont à la corbeille.")
        self.convert_btn = QPushButton("Convertir", clicked=self._convert)
        bottom = QHBoxLayout()
        bottom.addWidget(QPushButton("Tout cocher", clicked=lambda: self._check_all(True)))
        bottom.addWidget(QPushButton("Tout décocher", clicked=lambda: self._check_all(False)))
        bottom.addWidget(self.summary, 1)
        bottom.addWidget(self.keep)
        bottom.addWidget(self.convert_btn)

        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addLayout(mode)
        lay.addWidget(self.progress)
        lay.addWidget(self.tree, 1)
        lay.addLayout(bottom)
        self._update_summary()

    # ── Chargement ───────────────────────────────────────────────────────────

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Dossier à convertir", self.folder.text())
        if d:
            self.folder.setText(d)
            self._load()

    def _load(self):
        m = self.mode.currentIndex()
        self.mode_desc.setText(cv.MODES[m][1])
        folder = Path(self.folder.text()).expanduser()
        if not folder.is_dir():
            return
        try:
            files = cv.list_files(folder, self.recursive.isChecked(), m)
        except OSError as e:
            QMessageBox.warning(self, "Dossier illisible", str(e))
            return
        self.root = folder
        self.tree.blockSignals(True)
        self.tree.clear()
        for src, dst in cv.plan(files, m):
            it = QTreeWidgetItem([str(src.relative_to(folder)), fmt_size(fsize(src)), dst.name])
            it.setData(0, PATH, src)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(0, Qt.Checked)
            it.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
            self.tree.addTopLevelItem(it)
        self.tree.resizeColumnToContents(1)
        self.tree.blockSignals(False)
        self._update_summary()

    def _items(self):
        return [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]

    def _checked(self):
        return [it.data(0, PATH) for it in self._items() if it.checkState(0) == Qt.Checked]

    def _check_all(self, state):
        self.tree.blockSignals(True)
        for it in self._items():
            it.setCheckState(0, Qt.Checked if state else Qt.Unchecked)
        self.tree.blockSignals(False)
        self._update_summary()

    def _update_summary(self, *_):
        n = len(self._checked())
        total = self.tree.topLevelItemCount()
        self.summary.setText(f"{n} / {total} fichier(s) à convertir" if self.root
                             else "Choisissez un dossier puis « Charger ».")
        self.convert_btn.setEnabled(bool(n) and not self.busy)

    # ── Conversion ───────────────────────────────────────────────────────────

    def _convert(self):
        m = self.mode.currentIndex()
        if err := cv.missing_tool(m):
            QMessageBox.warning(self, "Outil manquant", err)
            return
        files = self._checked()
        keep = self.keep.isChecked()
        msg = f"Convertir {len(files)} fichier(s) en {cv.MODES[m][0].split('→')[1].strip()} ?"
        if not keep:
            msg += "\n\nLes originaux convertis avec succès iront à la corbeille."
        if cv.is_video(m):
            msg += "\n\nLa conversion vidéo peut prendre plusieurs minutes par fichier."
        if QMessageBox.question(self, "Confirmer", msg) != QMessageBox.Yes:
            return
        # Plan recalculé au dernier moment : un fichier a pu apparaître depuis l'aperçu
        worker = Worker(cv.convert, cv.plan(files, m), m, keep=keep, remove=_trash)
        self.worker = worker
        self.busy = True
        for w in (self.tree, self.mode, self.convert_btn):
            w.setEnabled(False)
        worker.succeeded.connect(self._on_done)
        worker.failed.connect(lambda msg: QMessageBox.critical(self, "Erreur", msg))
        worker.finished.connect(self._finished)
        self.progress.start(worker)

    def _finished(self):
        self.busy = False
        self.tree.setEnabled(True)
        self.mode.setEnabled(True)
        self._update_summary()

    def _on_done(self, result):
        ok, failures, cancelled = result
        lines = [f"{ok} fichier(s) converti(s)."]
        if cancelled:
            lines.append("Opération annulée — le fichier en cours a été abandonné.")
        if failures:
            lines.append(f"\n{len(failures)} problème(s) :")
            lines += [f"• {src.name} : {err}" for src, err in failures[:15]]
            if len(failures) > 15:
                lines.append(f"… et {len(failures) - 15} autre(s)")
        box = QMessageBox.warning if failures else QMessageBox.information
        box(self, "Terminé", "\n".join(lines))
        QTimer.singleShot(0, self._load)
