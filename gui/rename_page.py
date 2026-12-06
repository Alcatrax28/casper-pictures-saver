"""F4 — Renommage en lot (interface graphique), aperçu en direct."""

import re
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QMessageBox, QPushButton, QSpinBox, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

from core import rename as rn

from .widgets import ProgressPanel, Worker

PATH = Qt.UserRole
GREY = QBrush(QColor(128, 128, 128))
ORANGE = QBrush(QColor(210, 120, 0))


class RenamePage(QWidget):
    def __init__(self):
        super().__init__()
        self.worker = None
        self.busy = False
        self.files = []
        self.plan = []
        self.root = None

        # ── Dossier ──
        self.folder = QLineEdit(str(Path.home() / 'Images'))
        browse = QPushButton("Parcourir…", clicked=self._browse)
        self.recursive = QCheckBox("Sous-dossiers")
        load = QPushButton("Charger", clicked=self._load)
        load.setDefault(True)
        self.folder.returnPressed.connect(self._load)
        top = QHBoxLayout()
        top.addWidget(QLabel("Dossier :"))
        top.addWidget(self.folder, 1)
        top.addWidget(browse)
        top.addWidget(self.recursive)
        top.addWidget(load)

        # ── Mode + paramètres ──
        self.mode = QComboBox()
        self.mode.addItems([m[0] for m in rn.MODES])
        self.mode_desc = QLabel()
        self.mode_desc.setStyleSheet("color: palette(placeholder-text)")
        self.error = QLabel()
        self.error.setStyleSheet("color: #c0392b")
        self.form = QFormLayout()
        self.w = {}
        self._row('prefix', "Préfixe", QLineEdit())
        self._row('suffix', "Suffixe (avant l'extension)", QLineEdit())
        self._row('find', "Rechercher", QLineEdit())
        self._row('replace', "Remplacer par", QLineEdit())
        self._row('case', "Casse", self._combo([c[0] for c in rn.CASES]))
        self._row('num_pos', "Position du numéro", self._combo(["Préfixe", "Suffixe"]))
        self._row('sep', "Séparateur", QLineEdit("_"))
        self._row('start', "Commencer à", self._spin(0, 999999, 1))
        self._row('width', "Largeur (0 = auto)", self._spin(0, 12, 0))
        self._row('ext_mode', "Extension", self._combo(["Changer l'extension", "Supprimer l'extension"]))
        self._row('new_ext', "Nouvelle extension", QLineEdit(".jpg"))
        self._row('rm_mode', "Supprimer", self._combo([
            "N caractères depuis le début", "N caractères depuis la fin",
            "De la position X à Y (exclu)", "Un motif"]))
        self._row('n', "N", self._spin(0, 999, 1))
        self._row('x', "X (0 = premier caractère)", self._spin(0, 999, 0))
        self._row('y', "Y", self._spin(0, 999, 1))
        self._row('motif', "Motif", QLineEdit())
        self._row('regex', "", QCheckBox("Expression régulière"))
        self._row('text', "Texte à insérer", QLineEdit())
        self._row('pos', "Position (-1 = fin)", self._spin(-999, 999, 0))
        self.mode.currentIndexChanged.connect(self._mode_changed)

        params = QVBoxLayout()
        head = QHBoxLayout()
        head.addWidget(QLabel("Mode :"))
        head.addWidget(self.mode)
        head.addWidget(self.mode_desc, 1)
        params.addLayout(head)
        params.addLayout(self.form)
        params.addWidget(self.error)

        self.progress = ProgressPanel()

        # ── Aperçu ──
        self.tree = QTreeWidget()
        self.tree.setRootIsDecorated(False)
        self.tree.setHeaderLabels(["Avant", "Après"])
        self.tree.header().setSectionResizeMode(QHeaderView.Stretch)
        self.tree.itemChanged.connect(lambda *_: self._schedule())

        # ── Actions ──
        self.summary = QLabel()
        self.undo_btn = QPushButton("Annuler le dernier renommage", clicked=self._undo)
        self.apply_btn = QPushButton("Appliquer", clicked=self._apply)
        bottom = QHBoxLayout()
        bottom.addWidget(QPushButton("Tout cocher", clicked=lambda: self._check_all(True)))
        bottom.addWidget(QPushButton("Tout décocher", clicked=lambda: self._check_all(False)))
        bottom.addWidget(self.summary, 1)
        bottom.addWidget(self.undo_btn)
        bottom.addWidget(self.apply_btn)

        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addLayout(params)
        lay.addWidget(self.progress)
        lay.addWidget(self.tree, 1)
        lay.addLayout(bottom)

        # Aperçu recalculé 250 ms après la dernière frappe
        self.timer = QTimer(self, singleShot=True, interval=250, timeout=self._refresh)
        self._mode_changed()

    # ── Construction du formulaire ───────────────────────────────────────────

    def _row(self, key, label, widget):
        self.w[key] = widget
        for sig in ('textChanged', 'valueChanged', 'currentIndexChanged', 'toggled'):
            if hasattr(widget, sig):
                getattr(widget, sig).connect(self._params_changed)
                break
        self.form.addRow(label, widget)

    @staticmethod
    def _combo(items):
        c = QComboBox()
        c.addItems(items)
        return c

    @staticmethod
    def _spin(lo, hi, val):
        s = QSpinBox()
        s.setRange(lo, hi)
        s.setValue(val)
        return s

    def _visible_rows(self):
        m = self.mode.currentIndex()
        rm = self.w['rm_mode'].currentIndex()
        return {
            1: {'prefix', 'suffix'},
            2: {'find', 'replace', 'regex'},
            3: {'case'},
            4: {'num_pos', 'sep', 'start', 'width'},
            5: {'ext_mode'} | ({'new_ext'} if self.w['ext_mode'].currentIndex() == 0 else set()),
            6: {'rm_mode'} | [{'n'}, {'n'}, {'x', 'y'}, {'motif', 'regex'}][rm],
            7: {'text', 'pos'},
        }.get(m, set())

    def _mode_changed(self):
        self.mode_desc.setText(rn.MODES[self.mode.currentIndex()][1])
        self._params_changed()

    def _params_changed(self, *_):
        visible = self._visible_rows()
        for key, widget in self.w.items():
            self.form.setRowVisible(widget, key in visible)
        self._schedule()

    def _params(self):
        p = {}
        for key, w in self.w.items():
            p[key] = (w.text() if isinstance(w, QLineEdit) else
                      w.value() if isinstance(w, QSpinBox) else
                      w.currentIndex() if isinstance(w, QComboBox) else w.isChecked())
        return p

    # ── Chargement ───────────────────────────────────────────────────────────

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Dossier à renommer", self.folder.text())
        if d:
            self.folder.setText(d)
            self._load()

    def _load(self):
        folder = Path(self.folder.text()).expanduser()
        try:
            self.files = rn.list_files(folder, self.recursive.isChecked())
        except OSError as e:
            QMessageBox.warning(self, "Dossier illisible", str(e))
            return
        self.root = folder
        self.tree.blockSignals(True)
        self.tree.clear()
        for p in self.files:
            it = QTreeWidgetItem([str(p.relative_to(folder)), ""])
            it.setData(0, PATH, p)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(0, Qt.Checked)
            self.tree.addTopLevelItem(it)
        self.tree.blockSignals(False)
        self._refresh()

    def _items(self):
        return [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]

    def _check_all(self, state):
        self.tree.blockSignals(True)
        for it in self._items():
            it.setCheckState(0, Qt.Checked if state else Qt.Unchecked)
        self.tree.blockSignals(False)
        self._refresh()

    # ── Aperçu ───────────────────────────────────────────────────────────────

    def _schedule(self):
        if not self.busy:
            self.timer.start()

    def _refresh(self):
        self.undo_btn.setEnabled(not self.busy and self.root is not None and rn.has_undo(self.root))
        checked = [it.data(0, PATH) for it in self._items() if it.checkState(0) == Qt.Checked]
        self.error.clear()
        try:
            transform = rn.make_transform(self.mode.currentIndex(), count=len(checked),
                                          **self._params())
        except re.error as e:
            self.error.setText(f"Expression régulière invalide : {e}")
            self.plan = []
            self._show_plan()
            return
        if self.mode.currentIndex() == 8 and checked:
            # Lecture EXIF : peut être long → en arrière-plan avec progression
            self._start(Worker(rn.plan, checked, transform), self._on_plan)
        else:
            self._on_plan(rn.plan(checked, transform))

    def _on_plan(self, plan):
        self.plan = plan
        self._show_plan()

    def _show_plan(self):
        by_path = {p: (new, conflict) for p, new, conflict in self.plan}
        self.tree.blockSignals(True)
        for it in self._items():
            new, conflict = by_path.get(it.data(0, PATH), (None, False))
            it.setText(1, f"{new}   (nom déjà pris → suffixe ajouté)" if conflict else (new or "—"))
            it.setForeground(1, ORANGE if conflict else GREY if not new else QBrush())
            it.setForeground(0, QBrush() if new else GREY)
        self.tree.blockSignals(False)
        n = sum(1 for _, new, _ in self.plan if new)
        self.summary.setText(f"{n} renommage(s) / {len(self.files)} fichier(s)")
        self.apply_btn.setEnabled(bool(n) and not self.busy)

    # ── Application ──────────────────────────────────────────────────────────

    def _start(self, worker, on_done):
        self.worker = worker
        self.busy = True
        for w in (self.apply_btn, self.undo_btn, self.tree, self.mode):
            w.setEnabled(False)
        worker.succeeded.connect(on_done)
        worker.failed.connect(lambda msg: QMessageBox.critical(self, "Erreur", msg))
        worker.finished.connect(self._done)
        self.progress.start(worker)

    def _done(self):
        self.busy = False
        self.tree.setEnabled(True)
        self.mode.setEnabled(True)
        self._show_plan()
        self.undo_btn.setEnabled(rn.has_undo(self.root))

    def _apply(self):
        n = sum(1 for _, new, _ in self.plan if new)
        if QMessageBox.question(self, "Confirmer", f"Renommer {n} fichier(s) ?\n\n"
                                "Annulable ensuite avec « Annuler le dernier renommage ».") \
                != QMessageBox.Yes:
            return
        self._start(Worker(rn.apply, self.root, self.plan), self._on_applied)

    def _on_applied(self, result):
        self._report(result, "renommé(s)")

    def _undo(self):
        if QMessageBox.question(self, "Annuler le renommage",
                                "Restaurer les noms d'origine de ce dossier ?") == QMessageBox.Yes:
            self._start(Worker(rn.undo, self.root), lambda r: self._report(r, "restauré(s)"))

    def _report(self, result, verb):
        ok, errors, cancelled = result
        lines = [f"{ok} fichier(s) {verb}."]
        if errors:
            lines.append(f"{errors} erreur(s) (fichier absent ou nom déjà pris).")
        if cancelled:
            lines.append("Opération annulée en cours de route.")
        QMessageBox.information(self, "Terminé", "\n".join(lines))
        QTimer.singleShot(0, self._load)   # recharge les noms à jour
