"""F2 — Détection de doublons (interface graphique)."""

from pathlib import Path

from PySide6.QtCore import QFile, QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QFont, QImageReader, QPixmap
from PySide6.QtWidgets import (QCheckBox, QFileDialog, QHBoxLayout, QHeaderView,
                               QLabel, QLineEdit, QMessageBox, QPushButton,
                               QSplitter, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from core import duplicates as dup

from .widgets import ProgressPanel, Worker

PATH = Qt.UserRole


def _analyse(folder, progress, cancelled):
    progress("Collecte des fichiers médias…", 0, 0, str(folder))
    files = dup.scan(folder)
    return len(files), dup.find_duplicates(files, progress, cancelled)


def _trash(path):
    ok = QFile.moveToTrash(str(path))
    if not (ok[0] if isinstance(ok, tuple) else ok):
        raise OSError(f"corbeille indisponible pour {path}")


class DuplicatesPage(QWidget):
    def __init__(self):
        super().__init__()
        self.worker = None
        self.busy = False

        # ── Choix du dossier ──
        self.folder = QLineEdit(str(Path.home() / 'Images'))
        browse = QPushButton("Parcourir…")
        browse.clicked.connect(self._browse)
        self.scan_btn = QPushButton("Analyser")
        self.scan_btn.setDefault(True)
        self.scan_btn.clicked.connect(self._scan)
        top = QHBoxLayout()
        top.addWidget(QLabel("Dossier :"))
        top.addWidget(self.folder, 1)
        top.addWidget(browse)
        top.addWidget(self.scan_btn)

        self.progress = ProgressPanel()

        # ── Liste des groupes ──
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Fichier", "Taille", "Modifié le", "Écart", "Dossier"])
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.header().setStretchLastSection(False)
        self.tree.itemChanged.connect(self._update_summary)
        self.tree.currentItemChanged.connect(self._show_preview)
        self.tree.itemDoubleClicked.connect(self._open)

        self.preview = QLabel("Aperçu")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumWidth(260)
        split = QSplitter()
        split.addWidget(self.tree)
        split.addWidget(self.preview)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 1)

        # ── Sélection rapide ──
        sel = QHBoxLayout()
        sel.addWidget(QLabel("Cocher :"))
        for text, tip, fn in [
            ("Sélection recommandée",
             "Doublons exacts : garde le plus grand / nom le plus court / plus ancien.\n"
             "Images similaires : rien n'est coché.", self._select_recommended),
            ("Garder le plus ancien", "Dans chaque groupe, coche tout sauf le plus ancien",
             lambda: self._select_with(dup.keep_oldest)),
            ("Garder le plus récent", "Dans chaque groupe, coche tout sauf le plus récent",
             lambda: self._select_with(dup.keep_newest)),
            ("Tout décocher", "", lambda: self._select_with(None)),
        ]:
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            sel.addWidget(b)
        sel.addStretch()

        # ── Action ──
        self.summary = QLabel()
        self.trash = QCheckBox("Mettre à la corbeille plutôt que supprimer définitivement")
        self.trash.setChecked(True)
        self.delete_btn = QPushButton("Supprimer la sélection")
        self.delete_btn.clicked.connect(self._delete)
        bottom = QHBoxLayout()
        bottom.addWidget(self.summary, 1)
        bottom.addWidget(self.trash)
        bottom.addWidget(self.delete_btn)

        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(self.progress)
        lay.addWidget(split, 1)
        lay.addLayout(sel)
        lay.addLayout(bottom)
        self._set_busy(False)

    # ── Analyse ──────────────────────────────────────────────────────────────

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Dossier à analyser", self.folder.text())
        if d:
            self.folder.setText(d)

    def _set_busy(self, busy):
        self.busy = busy
        self.scan_btn.setEnabled(not busy)
        self.tree.setEnabled(not busy)
        self._update_summary()

    def _start(self, worker, on_done):
        self.worker = worker
        worker.succeeded.connect(on_done)
        worker.failed.connect(lambda msg: QMessageBox.critical(self, "Erreur", msg))
        worker.finished.connect(lambda: self._set_busy(False))
        self._set_busy(True)
        self.progress.start(worker)

    def _scan(self):
        folder = Path(self.folder.text()).expanduser()
        if not folder.is_dir():
            QMessageBox.warning(self, "Dossier introuvable", f"« {folder} » n'est pas un dossier.")
            return
        self.tree.clear()
        self.preview.setText("Aperçu")
        self._update_summary()
        self._start(Worker(_analyse, folder), self._on_scanned)

    def _on_scanned(self, result):
        n_files, groups = result
        if self.worker.is_cancelled():
            self.summary.setText("Analyse annulée.")
            return
        if not groups:
            self.summary.setText(f"Aucun doublon trouvé — {n_files} fichier(s) analysé(s).")
            return
        self._fill(groups)

    def _fill(self, groups):
        self.tree.blockSignals(True)
        bold = QFont()
        bold.setBold(True)
        for n, g in enumerate(groups, 1):
            label = "identiques (MD5)" if g['kind'] == 'exact' else "similaires (pHash)"
            head = QTreeWidgetItem([f"Groupe {n} — {label} · {len(g['files'])} fichiers"])
            head.setFont(0, bold)
            head.setData(0, PATH, g['kind'])
            self.tree.addTopLevelItem(head)
            for p in g['files']:
                dist = g['distances'].get(p)
                ecart = "" if dist is None else ("réf." if dist == 0 else f"Δ{dist}")
                it = QTreeWidgetItem([p.name, dup.fmt_size(dup.fsize(p)),
                                      dup.fmt_date(p), ecart, str(p.parent)])
                it.setData(0, PATH, p)
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                it.setCheckState(0, Qt.Unchecked)
                it.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
                head.addChild(it)
            head.setFirstColumnSpanned(True)
        self.tree.expandAll()
        for c in range(1, 5):
            self.tree.resizeColumnToContents(c)
        self.tree.blockSignals(False)
        self._select_recommended()

    # ── Sélection ────────────────────────────────────────────────────────────

    def _groups(self):
        for i in range(self.tree.topLevelItemCount()):
            head = self.tree.topLevelItem(i)
            yield head, [head.child(j) for j in range(head.childCount())]

    def _select_with(self, rule, only_exact=False):
        self.tree.blockSignals(True)
        for head, items in self._groups():
            to_del = set()
            if rule and not (only_exact and head.data(0, PATH) != 'exact'):
                _, dels = rule([it.data(0, PATH) for it in items])
                to_del = set(dels)
            for it in items:
                it.setCheckState(0, Qt.Checked if it.data(0, PATH) in to_del else Qt.Unchecked)
        self.tree.blockSignals(False)
        self._update_summary()

    def _select_recommended(self):
        # Les similaires pHash ne sont jamais pré-cochés : probables, pas certains.
        self._select_with(dup.keep_best, only_exact=True)

    def _checked(self):
        return [it.data(0, PATH) for _, items in self._groups()
                for it in items if it.checkState(0) == Qt.Checked]

    def _update_summary(self, *_):
        if not self.tree.topLevelItemCount():
            self.summary.clear()
            self.delete_btn.setEnabled(False)
            return
        checked = self._checked()
        size = sum(dup.fsize(p) for p in checked)
        self.summary.setText(f"{self.tree.topLevelItemCount()} groupe(s) · "
                             f"{len(checked)} coché(s) · {dup.fmt_size(size)}")
        self.delete_btn.setEnabled(bool(checked) and not self.busy)

    # ── Aperçu ───────────────────────────────────────────────────────────────

    def _show_preview(self, item, _prev=None):
        p = item.data(0, PATH) if item else None
        if not isinstance(p, Path):
            self.preview.setText("Aperçu")
            return
        if p.suffix.lower() not in dup.IMAGE_EXT:
            self.preview.setText(f"Vidéo\n{p.name}\n\nDouble-clic pour l'ouvrir")
            return
        reader = QImageReader(str(p))
        reader.setAutoTransform(True)   # respecte l'orientation EXIF
        size = reader.size()
        box = self.preview.size() - QSize(8, 8)
        if size.isValid():
            reader.setScaledSize(size.scaled(box, Qt.KeepAspectRatio))
        img = reader.read()
        if img.isNull():
            self.preview.setText(f"Aperçu indisponible\n{p.name}")
        else:
            self.preview.setPixmap(QPixmap.fromImage(img))

    def _open(self, item, _col):
        p = item.data(0, PATH)
        if isinstance(p, Path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))

    # ── Suppression ──────────────────────────────────────────────────────────

    def _delete(self):
        checked = self._checked()
        if not checked:
            return
        wiped = sum(1 for _, items in self._groups()
                    if all(it.checkState(0) == Qt.Checked for it in items))
        trash = self.trash.isChecked()
        msg = (f"{len(checked)} fichier(s) — {dup.fmt_size(sum(map(dup.fsize, checked)))}\n\n"
               + ("Ils seront déplacés dans la corbeille." if trash
                  else "⚠  Suppression définitive, irréversible."))
        if wiped:
            msg += (f"\n\n⚠  Dans {wiped} groupe(s), TOUS les fichiers sont cochés : "
                    "aucun exemplaire ne sera conservé.")
        if QMessageBox.question(self, "Confirmer", msg) != QMessageBox.Yes:
            return
        remove = _trash if trash else Path.unlink
        self._start(Worker(dup.delete, checked, remove=remove), self._on_deleted)

    def _on_deleted(self, result):
        deleted, errors, cancelled = result
        gone = set(deleted)
        self.tree.blockSignals(True)
        for head, items in reversed(list(self._groups())):
            for it in items:
                if it.data(0, PATH) in gone:
                    head.removeChild(it)
            if head.childCount() < 2:
                self.tree.takeTopLevelItem(self.tree.indexOfTopLevelItem(head))
        self.tree.blockSignals(False)
        self._update_summary()
        lines = [f"{len(deleted)} fichier(s) supprimé(s)."]
        if errors:
            lines.append(f"{errors} erreur(s).")
        if cancelled:
            lines.append("Opération annulée en cours de route.")
        QMessageBox.information(self, "Terminé", "\n".join(lines))
