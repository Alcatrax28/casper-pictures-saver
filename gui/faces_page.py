"""F6 — Visages et animaux : analyse, regroupement, noms, images de référence (logique : core/faces.py)."""

from pathlib import Path

from PySide6.QtCore import QEvent, QSize, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QImageReader, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QFileDialog, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                               QListView, QListWidget, QListWidgetItem, QMessageBox,
                               QPushButton, QRadioButton, QSplitter, QVBoxLayout, QWidget)

from core import faces as fc

from .widgets import ProgressPanel, Worker

DATA = Qt.UserRole
GREEN, ORANGE, GREY = QColor(46, 160, 67), QColor(230, 140, 20), QColor(150, 150, 150)


def _pixmap(jpeg):
    pm = QPixmap()
    pm.loadFromData(jpeg)
    return pm


class FacesPage(QWidget):
    def __init__(self):
        super().__init__()
        self.worker = None
        self.conn = None     # ouverte au premier affichage : rien n'est créé tant que F6 ne sert pas
        self.space = 'face'  # 'face' : personnes, 'animal' : chats et chiens

        # ── Dossier ──
        self.folder = QLineEdit(str(Path.home() / 'Images'))
        browse = QPushButton("Parcourir…", clicked=self._browse)
        self.scan_btn = QPushButton("Analyser", clicked=self._scan)
        self.scan_btn.setDefault(True)
        top = QHBoxLayout()
        top.addWidget(QLabel("Dossier :"))
        top.addWidget(self.folder, 1)
        top.addWidget(browse)
        top.addWidget(self.scan_btn)
        self.progress = ProgressPanel()
        self.people_radio = QRadioButton("Personnes")
        self.animals_radio = QRadioButton("Animaux")
        self.people_radio.setChecked(True)
        self.animals_radio.toggled.connect(self._switch_space)
        mode = QHBoxLayout()
        mode.addWidget(self.people_radio)
        mode.addWidget(self.animals_radio)
        mode.addStretch()

        # ── Personnes et groupes ──
        self.groups = QListWidget()
        self.groups.setIconSize(QSize(40, 40))
        self.groups.setAcceptDrops(True)            # visages glissés depuis la grille
        self.groups.viewport().installEventFilter(self)
        self.groups.currentItemChanged.connect(self._show_group)
        self.rename_btn = QPushButton("Renommer…", clicked=self._rename)
        self.forget_btn = QPushButton("Oublier", clicked=self._forget)
        self.forget_btn.setToolTip("Oublie la personne ; ses visages redeviennent inconnus")
        self.more_btn = QPushButton("Chercher d'autres photos", clicked=self._find_more)
        self.more_btn.setToolTip("Compare tous les visages validés de la personne (pas seulement\n"
                                 "ses références) aux inconnus et propose ceux qui lui ressemblent")
        pbtn = QHBoxLayout()
        pbtn.addWidget(self.rename_btn)
        pbtn.addWidget(self.forget_btn)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.addWidget(self.groups, 1)
        lv.addLayout(pbtn)
        lv.addWidget(self.more_btn)

        # ── Visages du groupe choisi ──
        self.grid = QListWidget()
        self.grid.setViewMode(QListView.IconMode)
        self.grid.setIconSize(QSize(fc.THUMB, fc.THUMB))
        self.grid.setResizeMode(QListView.Adjust)
        self.grid.setMovement(QListView.Static)
        self.grid.setSpacing(4)
        self.grid.setSelectionMode(QListWidget.ExtendedSelection)
        self.grid.setDragEnabled(True)
        self.grid.setDragDropMode(QListWidget.DragOnly)
        self.grid.currentItemChanged.connect(self._show_photo)
        self.grid.itemSelectionChanged.connect(self._update_buttons)
        self.grid.itemDoubleClicked.connect(
            lambda it: QDesktopServices.openUrl(QUrl.fromLocalFile(it.data(DATA)[1])))

        # ── Photo avec les noms sur les visages ──
        self.photo = QLabel("Choisissez un visage pour voir la photo.")
        self.photo.setAlignment(Qt.AlignCenter)
        self.photo.setMinimumWidth(300)
        self.photo.setWordWrap(True)

        split = QSplitter()
        for w, stretch in ((left, 1), (self.grid, 3), (self.photo, 2)):
            split.addWidget(w)
            split.setStretchFactor(split.count() - 1, stretch)

        # ── Actions sur les visages ──
        self.name_btn = QPushButton("Nommer…", clicked=self._name)
        self.name_btn.setToolTip("Attribue les visages sélectionnés (ou tous ceux affichés) à une personne")
        self.cat_btns = []
        for cat in fc.CATEGORIES:
            b = QPushButton(f"→ {cat}", clicked=lambda _=False, c=cat: self._to_category(c))
            b.setToolTip(f"Range les visages sélectionnés (ou tous ceux affichés) dans « {cat} » ;\n"
                         "s'ils réapparaissent dans d'autres photos, ils y seront proposés")
            self.cat_btns.append(b)
        self.confirm_btn = QPushButton("Valider", clicked=self._confirm)
        self.confirm_btn.setToolTip("Confirme les propositions sélectionnées (ou toutes)")
        self.reject_btn = QPushButton(clicked=self._reject)
        self.ignore_btn = QPushButton("Ignorer", clicked=self._ignore)
        self.ignore_btn.setToolTip("Masque les visages sélectionnés (inconnus, faux visages…)")
        self.ref_btn = QPushButton("Image de référence", clicked=self._toggle_ref)
        self.ref_btn.setToolTip("Les photos ajoutées plus tard sont comparées aux images de référence")
        self.wipe_btn = QPushButton("Effacer toutes les données…", clicked=self._wipe)
        act = QHBoxLayout()
        for b in (self.name_btn, *self.cat_btns, self.confirm_btn, self.reject_btn,
                  self.ignore_btn, self.ref_btn):
            act.addWidget(b)
        act.addStretch()
        act.addWidget(self.wipe_btn)

        self.summary = QLabel("Légende : ✔ validé · ? proposé · ★ image de référence")
        self._set_texts()
        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(self.progress)
        lay.addLayout(mode)
        lay.addWidget(split, 1)
        lay.addLayout(act)
        lay.addWidget(self.summary)
        self._update_buttons()

    def _set_texts(self):
        animal = self.space == 'animal'
        self.reject_btn.setText("Pas cet animal" if animal else "Pas cette personne")
        self.name_btn.setToolTip("Attribue les " + ("animaux" if animal else "visages")
                                 + " sélectionnés (ou tous ceux affichés) à un nom")
        for b in self.cat_btns:
            b.setVisible(not animal)    # catégories d'inconnus : personnes seulement

    def _switch_space(self):
        self.space = 'animal' if self.animals_radio.isChecked() else 'face'
        self._set_texts()
        if self.conn is not None:
            self._refresh(keep=('none', None))

    def _drop_target(self, pos):
        """Personne ou catégorie sous le curseur (pas un groupe d'inconnus), sinon None."""
        it = self.groups.itemAt(pos)
        return it if it and it.data(DATA)[0] in ('person', 'category') else None

    def eventFilter(self, obj, event):
        t = event.type()
        if obj is self.groups.viewport() and t in (QEvent.DragEnter, QEvent.DragMove, QEvent.Drop):
            if event.source() is not self.grid:
                return False
            target = self._drop_target(event.position().toPoint())
            if t == QEvent.DragEnter:
                event.acceptProposedAction()        # la cible se décide au survol
            elif target is None or target is self.groups.currentItem():
                event.ignore()
            elif t == QEvent.DragMove:
                event.acceptProposedAction()
            else:
                event.acceptProposedAction()
                self._assign(self._ids(), target.data(DATA)[2])
            return True
        return super().eventFilter(obj, event)

    def showEvent(self, event):
        super().showEvent(event)
        if self.conn is None:
            self.conn = fc.connect()
            self._refresh()

    # ── Analyse ──────────────────────────────────────────────────────────────

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Dossier de photos", self.folder.text())
        if d:
            self.folder.setText(d)

    def _scan(self):
        folder = Path(self.folder.text()).expanduser()
        if not folder.is_dir():
            QMessageBox.warning(self, "Dossier introuvable", f"« {folder} » n'est pas un dossier.")
            return
        self.worker = Worker(fc.scan, folder)
        self.progress.run(self.worker, self._on_scanned,
                          disable=(self.scan_btn, self.groups, self.grid, self.wipe_btn,
                                   self.people_radio, self.animals_radio))

    def _on_scanned(self, s):
        parts = [f"{s['photos']} photo(s)", f"{s['analysed']} analysée(s)",
                 f"{s['faces']} visage(s) et {s['animals']} animal(aux) trouvé(s)"]
        if s['moved']:
            parts.append(f"{s['moved']} renommée(s) ou déplacée(s), noms conservés")
        if s['suggested']:
            parts.append(f"{s['suggested']} proposé(s) à des noms connus")
        if s['errors']:
            parts.append(f"{len(s['errors'])} illisible(s)")
        if s['cancelled']:
            parts.append("analyse interrompue")
        self.summary.setText(" · ".join(parts))
        self._refresh()

    # ── Listes ───────────────────────────────────────────────────────────────

    def _refresh(self, keep=None):
        """Recharge personnes et groupes ; keep = donnée de la ligne à resélectionner."""
        current = keep or (self.groups.currentItem().data(DATA) if self.groups.currentItem() else None)
        self.groups.blockSignals(True)
        self.groups.clear()
        for pid, name, ok, todo, thumb, is_cat in fc.people(self.conn, self.space):
            label = f"{name}  ({ok}" + (f" + {todo} ?" if todo else "") + ")"
            it = QListWidgetItem(QIcon(_pixmap(thumb)) if thumb else QIcon(), label)
            it.setData(DATA, ('category' if is_cat else 'person', pid, name))
            if is_cat:
                font = it.font()
                font.setItalic(True)
                it.setFont(font)
            self.groups.addItem(it)
        for k, ids in enumerate(fc.groups(self.conn, self.space), 1):
            thumb = fc.faces(self.conn, face_ids=ids[:1])[0][1]
            it = QListWidgetItem(QIcon(_pixmap(thumb)), f"Inconnu {k}  ({len(ids)})")
            it.setData(DATA, ('group', tuple(ids), None))
            it.setForeground(GREY)
            self.groups.addItem(it)
        self.groups.blockSignals(False)
        rows = [self.groups.item(i).data(DATA) for i in range(self.groups.count())]
        # Ligne d'avant (pour un groupe : celui qui garde ses visages restants), sinon la
        # première du même genre (groupe entièrement rangé → inconnu suivant)
        same = (lambda d: d[0] == 'group' and set(d[1]) & set(current[1])) \
            if current and current[0] == 'group' else (lambda d: current and d[:2] == current[:2])
        row = next((i for i, d in enumerate(rows) if same(d)),
                   next((i for i, d in enumerate(rows) if current and d[0] == current[0]), 0))
        if self.groups.count():
            self.groups.setCurrentRow(row)
        self._show_group(self.groups.currentItem())

    def _selection(self):
        return self.groups.currentItem().data(DATA) if self.groups.currentItem() else (None, None, None)

    def _show_group(self, item, _prev=None):
        self.grid.clear()
        kind, key, _ = self._selection()
        if kind in ('person', 'category'):
            rows = fc.faces(self.conn, person_id=key)
        elif kind == 'group':
            rows = fc.faces(self.conn, face_ids=list(key))
        else:
            rows = []
        for fid, thumb, path, confirmed, is_ref in rows:
            mark = ("★ " if is_ref and kind == 'person' else "") + ("✔" if confirmed else "?") \
                if kind != 'group' else ""
            it = QListWidgetItem(QIcon(_pixmap(thumb)), mark)
            it.setData(DATA, (fid, path))
            it.setToolTip(path)
            self.grid.addItem(it)
        self.photo.setText("Choisissez un visage pour voir la photo.")
        self._update_buttons()

    def _show_photo(self, item, _prev=None):
        if item is None:
            return
        path = item.data(DATA)[1]
        reader = QImageReader(path)
        reader.setAutoTransform(True)      # même orientation que l'analyse (EXIF)
        img = reader.read()
        if img.isNull():
            self.photo.setText(f"Photo illisible :\n{path}")
            return
        pm = QPixmap.fromImage(img).scaled(self.photo.size(), Qt.KeepAspectRatio,
                                           Qt.SmoothTransformation)
        k = pm.width() / img.width()
        p = QPainter(pm)
        font = p.font()
        font.setBold(True)
        p.setFont(font)
        for x, y, w, h, name, confirmed in fc.photo_faces(self.conn, path):
            color = GREY if not name else GREEN if confirmed else ORANGE
            p.setPen(QPen(color, 2))
            p.drawRect(round(x * k), round(y * k), round(w * k), round(h * k))
            if name:
                text = name if confirmed else f"{name} ?"
                tw = p.fontMetrics().horizontalAdvance(text) + 8
                th = p.fontMetrics().height() + 2
                ty = max(0, round(y * k) - th)
                p.fillRect(round(x * k), ty, tw, th, color)
                p.setPen(Qt.white)
                p.drawText(round(x * k) + 4, ty + p.fontMetrics().ascent() + 1, text)
        p.end()
        self.photo.setPixmap(pm)

    def _update_buttons(self):
        kind = self._selection()[0]
        sel = bool(self.grid.selectedItems())
        named = kind in ('person', 'category')
        self.name_btn.setEnabled(self.grid.count() > 0)
        for b in self.cat_btns:
            b.setEnabled(self.grid.count() > 0)
        self.confirm_btn.setEnabled(named and self.grid.count() > 0)
        self.reject_btn.setEnabled(named and sel)
        self.ignore_btn.setEnabled(sel)
        self.ref_btn.setEnabled(kind == 'person' and len(self.grid.selectedItems()) == 1)
        self.rename_btn.setEnabled(kind == 'person')
        self.forget_btn.setEnabled(kind == 'person')
        self.more_btn.setEnabled(kind == 'person')

    # ── Actions ──────────────────────────────────────────────────────────────

    def _ids(self, all_if_none=False):
        items = self.grid.selectedItems() or (
            [self.grid.item(i) for i in range(self.grid.count())] if all_if_none else [])
        return [it.data(DATA)[0] for it in items]

    def _ask_name(self, title, current=""):
        names = [row[1] for row in fc.people(self.conn, self.space) if not row[5]]
        if current and current in names:
            names.remove(current)
            names.insert(0, current)
        label = "Nom de l'animal :" if self.space == 'animal' else "Nom de la personne :"
        name, ok = QInputDialog.getItem(self, title, label, names or [""], 0, True)
        return name.strip() if ok and name.strip() else None

    def _name(self):
        ids = self._ids(all_if_none=True)
        name = self._ask_name(f"Nommer {len(ids)} " + ("animal(aux)" if self.space == 'animal'
                                                       else "visage(s)"))
        if name:
            self._assign(ids, name)

    def _assign(self, ids, name):
        """Attribue ids à name et reste sur la liste en cours : on enchaîne le tri."""
        try:
            fc.name_faces(self.conn, ids, name)
        except ValueError as e:     # nom déjà pris par une personne (ou un animal)
            QMessageBox.warning(self, "Nom déjà utilisé", str(e))
            return
        self._refresh()

    def _find_more(self):
        _, pid, name = self._selection()
        n = fc.suggest(self.conn, person_id=pid)
        self.summary.setText(f"{n} nouvelle(s) proposition(s) pour {name} : à valider ou écarter."
                             if n else f"Aucune autre photo ne ressemble assez à {name}.")
        self._refresh()

    def _to_category(self, cat):
        self._assign(self._ids(all_if_none=True), cat)

    def _confirm(self):
        kind, pid, name = self._selection()
        fc.name_faces(self.conn, self._ids(all_if_none=True), name)
        self._refresh(keep=(kind, pid))

    def _reject(self):
        fc.reject_faces(self.conn, self._ids())
        self._refresh()

    def _ignore(self):
        fc.ignore_faces(self.conn, self._ids())
        self._refresh()

    def _toggle_ref(self):
        item = self.grid.selectedItems()[0]
        is_ref = item.text().startswith("★")
        fc.set_reference(self.conn, item.data(DATA)[0], not is_ref)
        self._refresh()

    def _rename(self):
        kind, pid, name = self._selection()
        new = self._ask_name(f"Renommer « {name} »", current=name)
        if new and new != name:
            if new in [row[1] for row in fc.people(self.conn, self.space)] and QMessageBox.question(
                    self, "Fusionner", f"« {new} » existe déjà : fusionner les deux ?"
            ) != QMessageBox.Yes:
                return
            try:
                self._refresh(keep=('person', fc.rename_person(self.conn, pid, new)))
            except ValueError as e:
                QMessageBox.warning(self, "Nom déjà utilisé", str(e))

    def _forget(self):
        _, pid, name = self._selection()
        if QMessageBox.question(self, "Oublier", f"Oublier « {name} » ? Ses cadres "
                                "redeviennent inconnus (les photos ne sont pas touchées).") == QMessageBox.Yes:
            fc.delete_person(self.conn, pid)
            self._refresh()

    def _wipe(self):
        if QMessageBox.question(
                self, "Effacer les données de visages",
                "Effacer définitivement tous les visages, animaux, noms et images de référence ?\n"
                "Vos photos ne sont pas touchées, mais tout le travail d'identification "
                "sera perdu.") != QMessageBox.Yes:
            return
        self.conn.close()
        fc.delete_all()
        self.conn = fc.connect()
        self._refresh()
        self.summary.setText("Toutes les données de visages ont été effacées.")
