"""
HyperOS-wcreator - application principale (mode simple).

Écran « Mes cadrans » : les cadrans officiels lus sur le téléphone et mes
créations, en miniatures. Un clic ouvre l'éditeur : aperçu en direct à gauche,
réglages simples à droite (palettes, fond, aiguilles, chiffres, décor, nom),
puis « Envoyer à la montre » compile au format Xiaomi et dépose le fichier dans
le dossier Download du téléphone, prêt pour Gadgetbridge.
"""

import datetime
import os
import shutil
import sys
import traceback

from PyQt6.QtCore import QSize, Qt, QThreadPool, QTimer, QUrl
from PyQt6.QtGui import QDesktopServices, QIcon
from PyQt6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                             QFileDialog, QFormLayout, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListView,
                             QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox, QProgressDialog,
                             QPushButton, QRadioButton, QScrollArea, QSlider, QStackedWidget, QTabWidget,
                             QVBoxLayout, QWidget)

from studio import VERSION, phone
from studio import project as pj
from studio.config import Config
from studio.library import backgrounds as bgl
from studio.library import fonts as fntl
from studio.library import hands as hndl
from studio.paths import asset, config_dir
from studio.widgets import STYLE, ColorRow, FacePreview, Gallery, Section, Task, to_pixmap

POOL = QThreadPool.globalInstance()


def run_task(owner, fn, done, failed=None, progress=None):
    task = Task(fn)
    owner._tasks = getattr(owner, "_tasks", []) + [task]
    task.signals.done.connect(done)
    task.signals.failed.connect(failed or (lambda msg: QMessageBox.warning(owner, "HyperOS-wcreator", msg)))
    if progress:
        task.signals.progress.connect(progress)
    POOL.start(task)
    return task


# =====================================================================  paramètres

class SettingsDialog(QDialog):
    ROWS = [
        ("phone_dir", "Dossier des cadrans du téléphone",
         "Exemple : Ce PC\\HONOR Magic V2\\Mémoire de stockage interne\\Android\\data\\com.xiaomi.wearable"
         "\\files\\WatchFace — à taper, coller ou choisir avec Parcourir. Téléphone branché en USB, "
         "déverrouillé, en mode « Transfert de fichiers ». Un dossier ordinaire (C:\\…) marche aussi."),
        ("send_dir", "Dossier d'envoi (Download du téléphone)",
         "Exemple : Ce PC\\HONOR Magic V2\\Mémoire de stockage interne\\Download — les cadrans terminés "
         "y sont déposés ; installez-les ensuite depuis Gadgetbridge."),
        ("creations_dir", "Dossier de mes créations",
         "Vos cadrans modifiés (.face) et leurs projets, sur ce PC."),
    ]

    def __init__(self, cfg, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.setWindowTitle("Paramètres")
        self.setMinimumWidth(860)
        lay = QVBoxLayout(self)
        self.lines, self.states = {}, {}
        for key, label, hint in self.ROWS:
            title = QLabel(f"<b>{label}</b>")
            lay.addWidget(title)
            row = QHBoxLayout()
            line = QLineEdit(cfg.get(key) or "")
            line.setPlaceholderText("Non défini")
            line.editingFinished.connect(lambda k=key, l=line: self.store(k, l.text()))
            row.addWidget(line, 1)
            browse = QPushButton("Parcourir…")
            browse.clicked.connect(lambda _=False, k=key: self.browse(k))
            row.addWidget(browse)
            if key != "creations_dir":
                check = QPushButton("Vérifier")
                check.clicked.connect(lambda _=False, k=key: self.check(k))
                row.addWidget(check)
            lay.addLayout(row)
            state = QLabel()
            state.setWordWrap(True)
            lay.addWidget(state)
            h = QLabel(hint)
            h.setObjectName("hint")
            h.setWordWrap(True)
            lay.addWidget(h)
            lay.addSpacing(8)
            self.lines[key], self.states[key] = line, state
        tools = QHBoxLayout()
        log = QPushButton("Ouvrir le journal de lecture")
        log.clicked.connect(self.open_log)
        tools.addWidget(log)
        cache = QPushButton("Vider le cache des cadrans copiés")
        cache.clicked.connect(self.clear_cache)
        tools.addWidget(cache)
        tools.addStretch(1)
        lay.addLayout(tools)
        about = QLabel(f"HyperOS-wcreator {VERSION} — usage personnel. Polices sous licence SIL OFL.")
        about.setObjectName("hint")
        lay.addWidget(about)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.button(QDialogButtonBox.StandardButton.Close).setText("Fermer")
        bb.rejected.connect(self.accept)
        lay.addWidget(bb)

    def store(self, key, text):
        value = phone.normalize(text) if key != "creations_dir" else text.strip()
        if value != (self.cfg.get(key) or ""):
            self.cfg[key] = value
            self.cfg[key + "_label"] = value
            self.cfg.save()
            self.states[key].setText("")
        if self.lines[key].text() != value:
            self.lines[key].setText(value)

    def accept(self):
        for key, line in self.lines.items():          # une saisie non validée par Entrée compte aussi
            self.store(key, line.text())
        super().accept()

    def browse(self, key):
        if key != "creations_dir" and phone.IS_WINDOWS:
            from studio import shellbrowser
            title = "Dossier des cadrans du téléphone" if key == "phone_dir" else "Dossier d'envoi (Download)"
            hint = ("Ouvrez Ce PC › votre téléphone › Mémoire de stockage interne › Android › data › "
                    "com.xiaomi.wearable › files › WatchFace, puis choisissez WatchFace."
                    if key == "phone_dir" else
                    "Ouvrez Ce PC › votre téléphone › Mémoire de stockage interne, puis choisissez Download.")
            try:
                got = shellbrowser.choose(None, title, hint, self)
            except Exception as e:  # noqa: BLE001
                QMessageBox.warning(self, "Paramètres", f"Impossible de parcourir les dossiers : {e}")
                return
            if not got:
                return
            _, label = got
            path = label
        else:
            path = QFileDialog.getExistingDirectory(self, "Choisir un dossier", self.cfg.get(key) or "")
            if not path:
                return
        self.lines[key].setText(phone.normalize(path) if key != "creations_dir" else path)
        self.store(key, self.lines[key].text())

    def check(self, key):
        self.store(key, self.lines[key].text())
        path = self.cfg.get(key)
        state = self.states[key]
        state.setStyleSheet("color:#9a9aa6")
        state.setText("Vérification en cours…")

        def work(progress, cancelled):
            if key == "phone_dir":
                found = phone.scan(path, progress, cancelled, read=False)
                return f"✓ {len(found)} cadran(s) trouvé(s)"
            return "✓ " + phone.check_send_dir(path)

        def done(msg):
            state.setStyleSheet("color:#7bd88f")
            state.setText(msg)

        def failed(msg):
            state.setStyleSheet("color:#ff7a6b")
            state.setText("✗ " + msg)

        def progress(msg):
            if isinstance(msg, str):
                state.setText(msg)

        run_task(self, work, done, failed, progress)

    def open_log(self):
        path = phone.log_path()
        if not os.path.exists(path):
            QMessageBox.information(self, "Journal", "Pas encore de journal : lancez une lecture ou une vérification.")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def clear_cache(self):
        phone.clear_cache()
        QMessageBox.information(self, "Paramètres", "Cache vidé : les cadrans seront relus à la prochaine lecture.")


# =====================================================================  accueil

class FaceGrid(QListWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setIconSize(QSize(150, 150))
        self.setGridSize(QSize(190, 200))
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setWordWrap(True)
        self.setSpacing(8)

    def add_face(self, path, name, face_id, img, extra=""):
        it = QListWidgetItem(name)
        if img is not None:
            it.setIcon(QIcon(to_pixmap(bgl.circle_preview(img, 150))))
        it.setData(Qt.ItemDataRole.UserRole, path)
        it.setToolTip(f"{name}\nIdentifiant : {face_id}{extra}")
        self.addItem(it)


class HomePage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        title = QLabel("Mes cadrans")
        title.setObjectName("title")
        top.addWidget(title)
        top.addStretch(1)
        blank_btn = QPushButton("Démarrer un cadran vierge")
        blank_btn.setObjectName("primary")
        blank_btn.clicked.connect(self.new_blank)
        top.addWidget(blank_btn)
        self.refresh_btn = QPushButton("Lire le téléphone")
        self.refresh_btn.clicked.connect(self.scan_phone)
        open_btn = QPushButton("Ouvrir un fichier…")
        open_btn.clicked.connect(self.open_file)
        settings_btn = QPushButton("Paramètres")
        settings_btn.clicked.connect(self.win.open_settings)
        for b in (self.refresh_btn, open_btn, settings_btn):
            top.addWidget(b)
        lay.addLayout(top)
        self.status = QLabel()
        self.status.setObjectName("hint")
        lay.addWidget(self.status)
        self.tabs = QTabWidget()
        self.phone_grid = FaceGrid()
        self.mine_grid = FaceGrid()
        self.tabs.addTab(self.phone_grid, "Sur le téléphone")
        self.tabs.addTab(self.mine_grid, "Mes créations")
        lay.addWidget(self.tabs, 1)
        for g in (self.phone_grid, self.mine_grid):
            g.itemActivated.connect(lambda it: self.win.open_face(it.data(Qt.ItemDataRole.UserRole)))
            g.itemClicked.connect(lambda it: self.win.open_face(it.data(Qt.ItemDataRole.UserRole)))
        self.mine_grid.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.mine_grid.customContextMenuRequested.connect(self.mine_menu)
        self.scan_task = None

    # ------------------------------------------------------------ lecture

    @staticmethod
    def _thumbs(paths, progress, cancelled):
        out = []
        for path, where in paths:
            if cancelled():
                break
            try:
                with open(path, "rb") as f:
                    img, name, fid = pj.thumbnail(f.read())
                out.append((path, name, fid, img, where))
            except Exception:  # noqa: BLE001 - fichier illisible : ignoré
                continue
        return out

    def scan_phone(self):
        cfg = self.win.cfg
        if not cfg.get("phone_dir"):
            self.status.setText("Choisissez d'abord le dossier des cadrans du téléphone dans les Paramètres.")
            return
        if self.scan_task:
            self.scan_task.cancel = True
        self.refresh_btn.setEnabled(False)
        self.status.setText("Lecture du téléphone…")

        def work(progress, cancelled):
            found = phone.scan(cfg["phone_dir"], progress, cancelled)
            return self._thumbs(found, progress, cancelled)

        def done(items):
            self.refresh_btn.setEnabled(True)
            self.phone_grid.clear()
            for path, name, fid, img, where in sorted(items, key=lambda t: t[1].lower()):
                self.phone_grid.add_face(path, name, fid, img, f"\nSur le téléphone : {where}")
            self.status.setText(f"{len(items)} cadran(s) trouvé(s) sur le téléphone." if items else
                                "Aucun cadran trouvé : vérifiez le dossier choisi dans les Paramètres.")

        def failed(msg):
            self.refresh_btn.setEnabled(True)
            self.status.setText(msg)

        self.scan_task = run_task(self, work, done, failed, self.status.setText)

    def load_creations(self):
        d = self.win.cfg["creations_dir"]
        files = []
        if os.path.isdir(d):
            files = [(os.path.join(d, f), "") for f in sorted(os.listdir(d)) if f.lower().endswith(".face")]

        def done(items):
            self.mine_grid.clear()
            for path, name, fid, img, _ in items:
                self.mine_grid.add_face(path, name, fid, img, f"\n{os.path.basename(path)}")

        run_task(self, lambda p, c: self._thumbs(files, p, c), done)

    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Ouvrir un cadran", "",
                                              "Cadrans Xiaomi (*.face *.bin);;Tous les fichiers (*)")
        if path:
            self.win.open_face(path)

    def new_blank(self):
        d = BlankDialog(self)
        if d.exec() != QDialog.DialogCode.Accepted:
            return
        name, styles, aod = d.result_value
        try:
            project = pj.new_blank(name, styles, aod)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Cadran vierge", f"Création impossible :\n{e}")
            return
        self.win.editor.load(project)
        self.win.stack.setCurrentWidget(self.win.editor)

    def mine_menu(self, pos):
        it = self.mine_grid.itemAt(pos)
        if it is None:
            return
        path = it.data(Qt.ItemDataRole.UserRole)
        m = QMenu(self)
        m.addAction("Modifier", lambda: self.win.open_face(path))
        m.addAction("Renommer…", lambda: self.rename(path))
        m.addAction("Envoyer à la montre", lambda: self.win.send_file(path))
        m.addAction("Exporter pour Huawei Watch GT2…", lambda: self.win.export_huawei_file(path))
        m.addAction("Afficher dans l'Explorateur",
                    lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path))))
        m.addSeparator()
        m.addAction("Supprimer", lambda: self.delete(path))
        m.exec(self.mine_grid.mapToGlobal(pos))

    def rename(self, path):
        import types
        try:
            with open(path, "rb") as f:
                img, name, fid = pj.thumbnail(f.read())
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Renommer", f"Fichier illisible : {e}")
            return
        fake = types.SimpleNamespace(settings={"name": name}, original_name=name, face_id=fid)
        d = NameDialog(fake, self.win.cfg["creations_dir"], False, self, rename=True)
        if d.exec() != QDialog.DialogCode.Accepted:
            return
        new_name = d.result_value[0]
        if new_name == name:
            return
        try:
            pj.rename_creation(self.win.cfg["creations_dir"], path, new_name)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Renommer", f"Le renommage a échoué :\n{e}")
        self.load_creations()

    def delete(self, path):
        if QMessageBox.question(self, "Supprimer", f"Supprimer « {os.path.basename(path)} » de mes créations ?") \
                != QMessageBox.StandardButton.Yes:
            return
        try:
            with open(path, "rb") as f:
                fid = f.read(0x48)[0x28:0x48].split(b"\0")[0].decode("ascii", "replace")
            os.remove(path)
            shutil.rmtree(pj.project_dir(self.win.cfg["creations_dir"], fid), ignore_errors=True)
        except OSError as e:
            QMessageBox.warning(self, "Supprimer", str(e))
        self.load_creations()


# =====================================================================  éditeur

class EditorPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.project = None
        self._loading = False
        root = QVBoxLayout(self)
        top = QHBoxLayout()
        back = QPushButton("← Mes cadrans")
        back.clicked.connect(self.win.go_home)
        top.addWidget(back)
        self.title = QLabel()
        self.title.setObjectName("title")
        top.addWidget(self.title, 1)
        root.addLayout(top)

        body = QHBoxLayout()
        root.addLayout(body, 1)
        # ---- colonne aperçu
        left = QVBoxLayout()
        self.preview = FacePreview(420)
        self.preview.hit = self._hit
        self.preview.picked.connect(self._pick)
        self.preview.dragged.connect(self._drag)
        self.preview.released.connect(lambda: self.refresh(now=True))
        self.preview.nudged.connect(self._nudge)
        self.preview.delete.connect(lambda: self._hide_selected(True))
        self.preview.bg_dragged.connect(self._bg_drag)
        self.preview.wheel.connect(self._bg_wheel)
        left.addWidget(self.preview)
        row = QHBoxLayout()
        self.theme_box = QComboBox()
        self.theme_box.currentIndexChanged.connect(lambda _: (self._fill_elements(), self.refresh(now=True)))
        row.addWidget(self.theme_box, 1)
        self.live = QCheckBox("Heure réelle")
        self.live.toggled.connect(self.toggle_live)
        row.addWidget(self.live)
        left.addLayout(row)
        self.info = QLabel()
        self.info.setObjectName("hint")
        self.info.setWordWrap(True)
        left.addWidget(self.info)
        # ---- éléments du cadran
        el_title = QLabel("Éléments du cadran")
        el_title.setObjectName("sectionTitle")
        left.addWidget(el_title)
        hint = QLabel("Cliquez sur un élément de l'aperçu pour le sélectionner, glissez-le pour le déplacer "
                      "(flèches : 1 px, Maj+flèches : 10 px, Suppr : masquer). Décochez pour masquer.")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        left.addWidget(hint)
        self.el_list = QListWidget()
        self.el_list.setFixedWidth(420)
        self.el_list.setMinimumHeight(150)
        self.el_list.itemChanged.connect(self._el_checked)
        self.el_list.currentItemChanged.connect(self._el_current)
        left.addWidget(self.el_list, 1)
        srow = QHBoxLayout()
        srow.addWidget(QLabel("Donnée :"))
        self.src_box = QComboBox()
        self.src_box.currentIndexChanged.connect(self._src_changed)
        srow.addWidget(self.src_box, 1)
        left.addLayout(srow)
        brow = QHBoxLayout()
        self.reset_el = QPushButton("Remettre en place")
        self.reset_el.clicked.connect(self._reset_selected)
        brow.addWidget(self.reset_el)
        all_btn = QPushButton("Tout remettre")
        all_btn.clicked.connect(self._reset_all_layout)
        brow.addWidget(all_btn)
        clear = QPushButton("Vider le cadran")
        clear.setToolTip("Masque tout sauf l'heure ; le fond passe en noir s'il était d'origine")
        clear.clicked.connect(self._clear_face)
        brow.addWidget(clear)
        left.addLayout(brow)
        arow = QHBoxLayout()
        arow.addWidget(QLabel("Ajouter un widget :"))
        add_hand = QPushButton("+ Aiguille")
        add_hand.clicked.connect(lambda: self._add_widget("aiguille"))
        arow.addWidget(add_hand)
        add_dig = QPushButton("+ Chiffres")
        add_dig.clicked.connect(lambda: self._add_widget("chiffres"))
        arow.addWidget(add_dig)
        arow.addStretch(1)
        left.addLayout(arow)
        lrow = QHBoxLayout()
        self.linked = QCheckBox("« Toujours allumé » suit le style")
        self.linked.toggled.connect(self._linked)
        lrow.addWidget(self.linked)
        lrow.addStretch(1)
        self.copy_styles = QPushButton("Copier sur les autres styles")
        self.copy_styles.setToolTip("Recopie sur les autres styles les déplacements, masquages, tailles, "
                                    "données et widgets du style affiché")
        self.copy_styles.clicked.connect(self._copy_styles)
        lrow.addWidget(self.copy_styles)
        left.addLayout(lrow)
        self.selected = None
        self._drag_base = None
        self._bg_base = None
        body.addLayout(left)

        # ---- colonne réglages
        right = QVBoxLayout()
        self.sel_panel = QWidget()
        self.sel_panel.setObjectName("selPanel")
        self.sel_panel.setStyleSheet("QWidget#selPanel{background:#22232a;border:1px solid #ffb84d;border-radius:8px}")
        right.addWidget(self.sel_panel)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        panel = QWidget()
        self.panel = QVBoxLayout(panel)
        scroll.setWidget(panel)
        right.addWidget(scroll, 1)
        body.addLayout(right, 1)
        self._build_sections()
        self._build_selection()

        bottom = QHBoxLayout()
        self.reset_btn = QPushButton("Tout remettre d'origine")
        self.reset_btn.clicked.connect(self.reset)
        bottom.addWidget(self.reset_btn)
        bottom.addStretch(1)
        gt2 = QPushButton("Exporter pour Huawei GT2…")
        gt2.setToolTip("Crée un fichier .hwt pour la Huawei Watch GT2 46 mm (à installer avec Gadgetbridge)")
        gt2.clicked.connect(self.export_huawei)
        bottom.addWidget(gt2)
        save = QPushButton("Enregistrer dans mes créations")
        save.clicked.connect(lambda: self.save(send=False))
        bottom.addWidget(save)
        send = QPushButton("Envoyer à la montre")
        send.setObjectName("primary")
        send.clicked.connect(lambda: self.save(send=True))
        bottom.addWidget(send)
        root.addLayout(bottom)

        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._render)
        self.clock = QTimer(self)
        self.clock.timeout.connect(self._render)

    # ------------------------------------------------------------ sections

    def _build_sections(self):
        P = self.panel
        # palettes
        s = Section("Palettes express", "Un clic recolore tout le cadran ; affinez ensuite ci-dessous.")
        grid = QGridLayout()
        for i, (name, cols) in enumerate(bgl.PALETTES.items()):
            b = QPushButton(name)
            a, d, h_ = (bgl.hex_color(c) for c in cols[:3])
            b.setStyleSheet(f"QPushButton{{background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {a},stop:1 {d});"
                            f"color:{h_};font-weight:600;border:1px solid #444;border-radius:8px;padding:8px}}")
            b.clicked.connect(lambda _=False, n=name: self.palette(n))
            grid.addWidget(b, i // 4, i % 4)
        w = QWidget()
        w.setLayout(grid)
        s.add(w)
        P.addWidget(s)

        # nom
        s = Section("Nom du cadran", "Affiché dans la liste des cadrans de la montre (toutes les langues).")
        self.name_edit = QLineEdit()
        self.name_edit.setMaxLength(40)
        self.name_edit.textChanged.connect(self._name_changed)
        s.add(self.name_edit)
        P.addWidget(s)

        # fond
        self.sec_bg = Section("Fond")
        modes = QHBoxLayout()
        self.bg_modes = QButtonGroup(self)
        for key, label in (("origine", "D'origine"), ("noir", "Aucun (noir)"), ("teinte", "Teinter"),
                           ("cadran", "Cadran de la bibliothèque"), ("genere", "Fond généré"), ("photo", "Ma photo")):
            r = QRadioButton(label)
            r.setProperty("key", key)
            self.bg_modes.addButton(r)
            modes.addWidget(r)
        modes.addStretch(1)
        self.bg_modes.buttonClicked.connect(lambda b: self._set("background", "mode", b.property("key")))
        w = QWidget()
        w.setLayout(modes)
        self.sec_bg.add(w)
        self.bg_hint = QLabel()
        self.bg_hint.setObjectName("hint")
        self.bg_hint.setWordWrap(True)
        self.sec_bg.add(self.bg_hint)
        self.bg_color = ColorRow(allow_original=False)
        self.bg_color.changed.connect(self._bg_color)
        self.sec_bg.add(self.bg_color)
        self.bg_gallery = Gallery(icon=64, rows=2, text=True)
        for key, label in bgl.STYLES.items():
            self.bg_gallery.add(key, label)
        self.bg_gallery.chosen.connect(self._bg_style)
        self.sec_bg.add(self.bg_gallery)
        self.dial_gallery = Gallery(icon=84, rows=3, text=True)
        self.dial_gallery.chosen.connect(lambda k: self._set("background", "dial", k))
        self.sec_bg.add(self.dial_gallery)
        self.dial_folder_btn = QPushButton("Ajouter mes propres cadrans…")
        self.dial_folder_btn.setToolTip("Ouvre le dossier où déposer vos images de cadran (PNG 480×480 de préférence)")
        self.dial_folder_btn.clicked.connect(self._open_dial_folder)
        self.sec_bg.add(self.dial_folder_btn)
        self._dial_keys = None
        prow = QHBoxLayout()
        self.photo_btn = QPushButton("Choisir une photo…")
        self.photo_btn.clicked.connect(self._pick_photo)
        prow.addWidget(self.photo_btn)
        prow.addWidget(QLabel("Zoom"))
        self.zoom = QSlider(Qt.Orientation.Horizontal)
        self.zoom.setRange(100, 300)
        self.zoom.valueChanged.connect(lambda v: self._set("background", "zoom", v / 100))
        prow.addWidget(self.zoom, 1)
        prow.addWidget(QLabel("↔"))
        self.dx = QSlider(Qt.Orientation.Horizontal)
        self.dx.setRange(-100, 100)
        self.dx.valueChanged.connect(lambda v: self._set("background", "dx", v / 100))
        prow.addWidget(self.dx, 1)
        prow.addWidget(QLabel("↕"))
        self.dy = QSlider(Qt.Orientation.Horizontal)
        self.dy.setRange(-100, 100)
        self.dy.valueChanged.connect(lambda v: self._set("background", "dy", v / 100))
        prow.addWidget(self.dy, 1)
        self.photo_row = QWidget()
        self.photo_row.setLayout(prow)
        self.sec_bg.add(self.photo_row)
        zrow = QHBoxLayout()
        zrow.addWidget(QLabel("Zoom du fond"))
        self.bzoom = QSlider(Qt.Orientation.Horizontal)
        self.bzoom.setRange(100, 250)
        self.bzoom_lbl = QLabel("100 %")
        self.bzoom.valueChanged.connect(lambda v: (self.bzoom_lbl.setText(f"{v} %"),
                                                   self._set("background", "bzoom", v / 100)))
        zrow.addWidget(self.bzoom, 2)
        zrow.addWidget(self.bzoom_lbl)
        zrow.addWidget(QLabel("↔"))
        self.bdx = QSlider(Qt.Orientation.Horizontal)
        self.bdx.setRange(-100, 100)
        self.bdx.valueChanged.connect(lambda v: self._set("background", "bdx", v / 100))
        zrow.addWidget(self.bdx, 1)
        zrow.addWidget(QLabel("↕"))
        self.bdy = QSlider(Qt.Orientation.Horizontal)
        self.bdy.setRange(-100, 100)
        self.bdy.valueChanged.connect(lambda v: self._set("background", "bdy", v / 100))
        zrow.addWidget(self.bdy, 1)
        recenter = QPushButton("Recentrer")
        recenter.setObjectName("chip")
        recenter.clicked.connect(self._bg_recenter)
        zrow.addWidget(recenter)
        self.zoom_row = QWidget()
        self.zoom_row.setLayout(zrow)
        self.sec_bg.add(self.zoom_row)
        zh = QLabel("Astuce : dans l'aperçu, glissez sur une zone vide pour déplacer le fond, molette pour zoomer.")
        zh.setObjectName("hint")
        self.zoom_hint = zh
        self.sec_bg.add(zh)
        P.addWidget(self.sec_bg)

        # aiguilles
        self.sec_hands = Section("Aiguilles", "8 styles dessinés (couleur au choix) et 64 aiguilles en images "
                                 "(couleurs d'origine, ou teintées si vous choisissez une couleur).")
        self.sec_hands.add(QLabel("<b>Heures et minutes</b>"))
        self.hand_gallery = Gallery(icon=72, rows=3, text=True)
        self.hand_gallery.add("origine", "D'origine")
        for key, (label, desc) in hndl.STYLES.items():
            self.hand_gallery.add(key, label).setToolTip(desc)
        for key, label in hndl.library():
            self.hand_gallery.add(key, label)
        self.hand_gallery.chosen.connect(lambda k: self._set("hands", "style", k))
        self.sec_hands.add(self.hand_gallery)
        self.sec_hands.add(QLabel("Couleur des aiguilles"))
        self.hand_color = ColorRow()
        self.hand_color.changed.connect(lambda v: self._set("hands", "color", v))
        self.sec_hands.add(self.hand_color)
        self.scale_h = self._size_slider("Taille des heures", "scale_h")
        self.scale_m = self._size_slider("Taille des minutes", "scale_m")

        self.sec_hands.add(QLabel("<b>Trotteuse</b>"))
        self.sec_gallery = Gallery(icon=60, rows=2, text=True)
        self.sec_gallery.add("assortie", "Assortie").setToolTip("Version fine du style choisi pour les aiguilles")
        self.sec_gallery.add("origine", "D'origine")
        for key, (label, desc) in hndl.STYLES.items():
            self.sec_gallery.add(key, label).setToolTip(desc)
        for key, label in hndl.library():
            self.sec_gallery.add(key, label)
        self.sec_gallery.chosen.connect(lambda k: self._set("hands", "seconds_style", k))
        self.sec_hands.add(self.sec_gallery)
        self.sec_hands.add(QLabel("Couleur de la trotteuse"))
        self.sec_color = ColorRow()
        self.sec_color.changed.connect(lambda v: self._set("hands", "seconds_color", v))
        self.sec_hands.add(self.sec_color)
        self.scale_s = self._size_slider("Taille de la trotteuse", "scale_s")
        P.addWidget(self.sec_hands)
        self._lib_icons_done = False

        # chiffres
        self.sec_digits = Section("Chiffres", "Police appliquée aux chiffres du cadran (36 polices libres).")
        self.font_list = QListWidget()
        self.font_list.setIconSize(QSize(150, 34))
        self.font_list.setFixedHeight(230)
        it = QListWidgetItem("D'origine")
        it.setData(Qt.ItemDataRole.UserRole, None)
        self.font_list.addItem(it)
        for key in fntl.available():
            name, style, _ = fntl.FONTS[key]
            it = QListWidgetItem(f"{name} — {style}")
            it.setIcon(QIcon(to_pixmap(fntl.sample(key, height=30))))
            it.setData(Qt.ItemDataRole.UserRole, key)
            self.font_list.addItem(it)
        self.font_list.itemClicked.connect(lambda it: self._set("digits", "font", it.data(Qt.ItemDataRole.UserRole)))
        self.sec_digits.add(self.font_list)
        self.sec_digits.add(QLabel("Couleur des chiffres"))
        self.digit_color = ColorRow()
        self.digit_color.changed.connect(lambda v: self._set("digits", "color", v))
        self.sec_digits.add(self.digit_color)
        crow = QHBoxLayout()
        self.dig_time = QCheckBox("Heure et minutes")
        self.dig_time.toggled.connect(lambda v: self._set("digits", "time", v))
        self.dig_other = QCheckBox("Autres chiffres (date, pas, batterie…)")
        self.dig_other.toggled.connect(lambda v: self._set("digits", "others", v))
        crow.addWidget(self.dig_time)
        crow.addWidget(self.dig_other)
        crow.addStretch(1)
        w = QWidget()
        w.setLayout(crow)
        self.sec_digits.add(w)
        P.addWidget(self.sec_digits)

        # décor
        self.sec_decor = Section("Décor", "Icônes, graduations, textes et petites jauges : une couleur pour tout, "
                                 "ou les couleurs d'origine.")
        self.decor_color = ColorRow()
        self.decor_color.changed.connect(lambda v: self._set("decor", "color", v))
        self.sec_decor.add(self.decor_color)
        P.addWidget(self.sec_decor)
        P.addStretch(1)

    def _size_slider(self, label, key):
        row = QHBoxLayout()
        name = QLabel(label)
        name.setMinimumWidth(150)
        row.addWidget(name)
        sl = QSlider(Qt.Orientation.Horizontal)
        sl.setRange(50, 130)
        sl.setValue(100)
        value = QLabel("100 %")
        value.setMinimumWidth(48)
        sl.valueChanged.connect(lambda v: (value.setText(f"{v} %"), self._set("hands", key, v / 100)))
        row.addWidget(sl, 1)
        row.addWidget(value)
        reset = QPushButton("100 %")
        reset.setObjectName("chip")
        reset.clicked.connect(lambda: sl.setValue(100))
        row.addWidget(reset)
        w = QWidget()
        w.setLayout(row)
        self.sec_hands.add(w)
        return sl

    # ------------------------------------------------------------ projet

    def load(self, project):
        self.project = project
        self._loading = True
        caps = project.capabilities()
        self.title.setText(project.settings["name"])
        self.theme_box.clear()
        for idx, label in project.themes:
            self.theme_box.addItem(label, idx)
        self.sec_bg.setEnabled(caps["fond"])
        self.sec_hands.setEnabled(caps["aiguilles"] or caps["trotteuse"])
        self.sec_hands.setVisible(caps["aiguilles"] or caps["trotteuse"])
        self.sec_digits.setVisible(caps["chiffres"])
        self.dig_time.setVisible(caps["chiffres_heure"])
        self.dig_other.setVisible(caps["chiffres_autres"])
        self.sec_decor.setVisible(caps["decor"])
        if project.settings["background"]["mode"] == "cadran":
            self._load_dials()
        self._sync_widgets()
        self._loading = False
        self.info.setText(f"Origine : {project.original_name} ({project.original_id})\n"
                          f"Identifiant de la création : {project.face_id}")
        self._refresh_galleries()
        self.selected = None
        self._fill_elements()
        self.refresh(now=True)

    def _sync_widgets(self):
        s = self.project.settings
        self.name_edit.setText(s["name"])
        b = s["background"]
        for btn in self.bg_modes.buttons():
            btn.setChecked(btn.property("key") == b["mode"])
        self.bg_color.set(b["color"])
        self.bg_gallery.select(b["style"])
        self.dial_gallery.select(b.get("dial"))
        self.zoom.setValue(int(b["zoom"] * 100))
        self.bzoom.setValue(round(float(b.get("bzoom", 1.0)) * 100))
        self.bdx.setValue(round(float(b.get("bdx", 0.0)) * 100))
        self.bdy.setValue(round(float(b.get("bdy", 0.0)) * 100))
        self.dx.setValue(int(b["dx"] * 100))
        self.dy.setValue(int(b["dy"] * 100))
        self._bg_widgets()
        self.hand_gallery.select(s["hands"]["style"])
        self.sec_gallery.select(s["hands"].get("seconds_style", "assortie"))
        self.hand_color.set(s["hands"]["color"])
        self.sec_color.set(s["hands"]["seconds_color"])
        self.scale_h.setValue(round(s["hands"].get("scale_h", 1.0) * 100))
        self.scale_m.setValue(round(s["hands"].get("scale_m", 1.0) * 100))
        self.scale_s.setValue(round(s["hands"].get("scale_s", 1.0) * 100))
        for i in range(self.font_list.count()):
            it = self.font_list.item(i)
            it.setSelected(it.data(Qt.ItemDataRole.UserRole) == s["digits"]["font"])
        self.digit_color.set(s["digits"]["color"])
        self.dig_time.setChecked(s["digits"]["time"])
        self.dig_other.setChecked(s["digits"]["others"])
        self.decor_color.set(s["decor"]["color"])

    def _bg_widgets(self):
        mode = self.project.settings["background"]["mode"]
        self.bg_color.setVisible(mode in ("teinte", "genere"))
        self.bg_gallery.setVisible(mode == "genere")
        self.dial_gallery.setVisible(mode == "cadran")
        self.dial_folder_btn.setVisible(mode == "cadran")
        self.photo_row.setVisible(mode == "photo")
        self.zoom_row.setVisible(mode not in ("photo", "noir"))
        self.zoom_hint.setVisible(mode not in ("photo", "noir"))
        self.bg_hint.setText({
            "origine": "Le fond d'origine est conservé.",
            "noir": "Le fond d'origine est supprimé : écran noir sous les éléments.",
            "teinte": "Le fond d'origine garde son dessin (graduations, compteurs…) et prend la couleur choisie.",
            "cadran": "Le fond est remplacé par un cadran complet (graduations, compteurs…) ; les aiguilles, "
                      "chiffres et données du cadran restent par-dessus.",
            "genere": "Le fond est remplacé : les graduations dessinées dans le fond d'origine disparaissent.",
            "photo": "Votre photo remplit le cadran ; réglez le cadrage avec le zoom et les décalages.",
        }[mode])

    def _refresh_galleries(self):
        s = self.project.settings
        col = bgl.parse_color(s["background"]["color"])
        dark = bgl.parse_color(s["background"]["dark"]) if s["background"]["dark"] else None
        for key in bgl.STYLES:
            self.bg_gallery.set_icon(key, bgl.circle_preview(bgl.make(key, col, dark, size=128), 64))
        hcol = bgl.parse_color(s["hands"]["color"]) if s["hands"]["color"] else (240, 240, 240)
        for key in hndl.STYLES:
            icon = hndl.preview(key, hcol, 72)
            self.hand_gallery.set_icon(key, icon)
            self.sec_gallery.set_icon(key, icon)
        if not self._lib_icons_done:           # vignettes des aiguilles en images : une seule fois
            for key, _ in hndl.library():
                icon = hndl.preview(key, size=72)
                self.hand_gallery.set_icon(key, icon)
                self.sec_gallery.set_icon(key, icon)
            self._lib_icons_done = True

    def _set(self, group, key, value):
        if self._loading or self.project is None:
            return
        self.project.settings[group][key] = value
        if group == "background" and key == "mode":
            if value == "photo" and not self.project.settings["background"].get("photo"):
                self._pick_photo()
            if value == "cadran":
                self._load_dials()
                if not self.project.settings["background"].get("dial") and self._dial_keys:
                    self.project.settings["background"]["dial"] = self._dial_keys[0]
                    self.dial_gallery.select(self._dial_keys[0])
            self._bg_widgets()
        if (group, key) in (("hands", "color"),):
            self._refresh_galleries()
        self.refresh()

    def _dial_dir(self):
        return os.path.join(self.win.cfg["creations_dir"], "Bibliothèque", "Cadrans")

    def _load_dials(self, force=False):
        """Vignettes des cadrans (chargées au premier usage, puis gardées)."""
        if self._dial_keys is not None and not force:
            return
        self.dial_gallery.clear()
        self._dial_keys = []
        for key, label in bgl.dial_library(self._dial_dir()):
            try:
                img = bgl.circle_preview(bgl.dial_image(key, (480, 480)), 84)
            except Exception:  # noqa: BLE001 - image illisible : ignorée
                continue
            self.dial_gallery.add(key, label, img)
            self._dial_keys.append(key)
        self.dial_gallery.select(self.project.settings["background"].get("dial"))

    def _open_dial_folder(self):
        d = self._dial_dir()
        os.makedirs(d, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(d))
        QMessageBox.information(self, "Mes cadrans",
                                "Déposez vos images de cadran dans ce dossier (PNG 480×480 de préférence, "
                                "fond transparent autour du rond), puis cliquez sur OK pour les afficher.")
        self._load_dials(force=True)

    def _bg_color(self, value):
        self._set("background", "color", value)
        self.project.settings["background"]["dark"] = None
        self._refresh_galleries()

    def _bg_style(self, key):
        self._set("background", "style", key)

    def _name_changed(self, text):
        if self._loading or self.project is None:
            return
        self.project.settings["name"] = text
        self.title.setText(text)

    def _pick_photo(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choisir une photo", "",
                                              "Images (*.jpg *.jpeg *.png *.webp *.bmp)")
        if path:
            self.project.settings["background"]["photo"] = path
            self.project.settings["background"]["mode"] = "photo"
            self._loading = True
            self._sync_widgets()
            self._loading = False
            self.refresh()

    def palette(self, name):
        self.project.apply_palette(name)
        self._loading = True
        self._sync_widgets()
        self._loading = False
        self._refresh_galleries()
        self.refresh()

    def reset(self):
        self.project.reset()
        self._fill_elements()
        self._loading = True
        self._sync_widgets()
        self._loading = False
        self._refresh_galleries()
        self.refresh()

    # ------------------------------------------------------------ éléments

    def _theme(self):
        return self.theme_box.currentData() or 0

    def _comps(self):
        return self.project.components(self._theme()) if self.project else []

    def _comp(self, cid):
        return next((c for c in self._comps() if c["id"] == cid), None)

    def _hit(self, x, y):
        if self.project is None:
            return None
        t = self._theme()
        best = None
        for c in self._comps():
            if self.project.comp_hidden(t, c):
                continue
            bx, by, bw, bh = self.project.comp_bbox(t, c)
            if bx <= x <= bx + bw and by <= y <= by + bh and (best is None or bw * bh < best[0]):
                best = (bw * bh, c["id"])
        return best[1] if best else None

    def _fill_elements(self):
        if self.project is None:
            return
        self._loading = True
        self.el_list.clear()
        t = self._theme()
        for c in self._comps():
            it = QListWidgetItem(c["name"])
            it.setData(Qt.ItemDataRole.UserRole, c["id"])
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Unchecked if self.project.comp_hidden(t, c) else Qt.CheckState.Checked)
            self.el_list.addItem(it)
        self.linked.setChecked(self.project.settings["layout"]["linked"])
        self.copy_styles.setVisible(bool(self.project.other_styles(self._theme()))
                                    and not self.project.model.bin.themes[self._theme()].is_aod)
        self._loading = False
        self._select(self.selected if self._comp(self.selected) else None)

    def _select(self, cid):
        self.selected = cid
        self._loading = True
        for i in range(self.el_list.count()):
            it = self.el_list.item(i)
            if it.data(Qt.ItemDataRole.UserRole) == cid:
                self.el_list.setCurrentItem(it)
                break
        else:
            self.el_list.setCurrentItem(None)
        comp = self._comp(cid)
        self.src_box.clear()
        choices = self.project.source_choices(comp) if comp else []
        from xiaomi.sources import label as slabel
        if choices:
            cur = self.project.comp_source(comp)
            if cur not in choices:
                choices = [cur] + choices
            for code in choices:
                self.src_box.addItem(slabel(code), code)
            self.src_box.setCurrentIndex(choices.index(cur))
        else:
            self.src_box.addItem("(non modifiable pour cet élément)" if comp else "(aucun élément sélectionné)")
        self.src_box.setEnabled(bool(choices))
        self.reset_el.setEnabled(comp is not None)
        self._update_selection(comp)
        self._loading = False
        self.refresh(now=True)

    # ------------------------------------------------------------ sélection

    def _build_selection(self):
        lay = QVBoxLayout(self.sel_panel)
        lay.setContentsMargins(10, 8, 10, 8)
        self.sel_title = QLabel()
        self.sel_title.setObjectName("sectionTitle")
        lay.addWidget(self.sel_title)
        # widget d'origine
        self.orig_box = QWidget()
        ol = QHBoxLayout(self.orig_box)
        ol.setContentsMargins(0, 0, 0, 0)
        ol.addWidget(QLabel("Remplacer par :"))
        self.repl_box = QComboBox()
        for key, label in ((None, "D'origine"), ("aiguille", "Aiguille seule"), ("chiffres", "Chiffres seuls")):
            self.repl_box.addItem(label, key)
        self.repl_box.currentIndexChanged.connect(self._replace_changed)
        ol.addWidget(self.repl_box)
        ol.addSpacing(16)
        ol.addWidget(QLabel("Taille :"))
        self.scale_sl = QSlider(Qt.Orientation.Horizontal)
        self.scale_sl.setRange(50, 150)
        self.scale_sl.setValue(100)
        self.scale_lbl = QLabel("100 %")
        self.scale_sl.valueChanged.connect(self._scale_changed)
        ol.addWidget(self.scale_sl, 1)
        ol.addWidget(self.scale_lbl)
        lay.addWidget(self.orig_box)
        # widget ajouté
        self.wid_box = QWidget()
        wl = QGridLayout(self.wid_box)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.addWidget(QLabel("Taille :"), 0, 0)
        self.wsize = QSlider(Qt.Orientation.Horizontal)
        self.wsize.setRange(10, 160)
        self.wsize_lbl = QLabel()
        self.wsize.valueChanged.connect(lambda v: self._wset("size", v))
        wl.addWidget(self.wsize, 0, 1, 1, 3)
        wl.addWidget(self.wsize_lbl, 0, 4)
        self.wstyle_lbl = QLabel("Aiguille :")
        wl.addWidget(self.wstyle_lbl, 1, 0)
        self.wstyle = QComboBox()
        self.wstyle.setIconSize(QSize(40, 40))
        self.wstyle.currentIndexChanged.connect(lambda _: self._wset("style", self.wstyle.currentData()))
        wl.addWidget(self.wstyle, 1, 1)
        self.wfont_lbl = QLabel("Police :")
        wl.addWidget(self.wfont_lbl, 1, 2)
        self.wfont = QComboBox()
        self.wfont.setIconSize(QSize(110, 26))
        for key in fntl.available():
            self.wfont.addItem(QIcon(to_pixmap(fntl.sample(key, height=24))), fntl.FONTS[key][0], key)
        self.wfont.currentIndexChanged.connect(lambda _: self._wset("font", self.wfont.currentData()))
        wl.addWidget(self.wfont, 1, 3, 1, 2)
        self.wicon = QCheckBox("Icône")
        self.wicon.toggled.connect(lambda v: self._wset("icon", v))
        wl.addWidget(self.wicon, 2, 0)
        self.wicon_pos = QComboBox()
        for key, label in (("gauche", "à gauche"), ("dessus", "au-dessus"), ("dessous", "en dessous")):
            self.wicon_pos.addItem(label, key)
        self.wicon_pos.currentIndexChanged.connect(lambda _: self._wset("icon_pos", self.wicon_pos.currentData()))
        wl.addWidget(self.wicon_pos, 2, 1)
        self.wticks = QCheckBox("Graduations")
        self.wticks.toggled.connect(lambda v: self._wset("ticks", v))
        wl.addWidget(self.wticks, 2, 2)
        self.wsweep = QComboBox()
        for v, label in ((360, "tour complet"), (270, "arc de 270°"), (180, "demi-cercle")):
            self.wsweep.addItem(label, v)
        self.wsweep.currentIndexChanged.connect(lambda _: self._wset("sweep", self.wsweep.currentData()))
        wl.addWidget(self.wsweep, 2, 3)
        wl.addWidget(QLabel("Couleur :"), 3, 0)
        self.wcolor = ColorRow()
        self.wcolor.changed.connect(lambda v: self._wset("color", v))
        wl.addWidget(self.wcolor, 3, 1, 1, 3)
        rm = QPushButton("Supprimer ce widget")
        rm.clicked.connect(self._delete_widget)
        wl.addWidget(rm, 3, 4)
        lay.addWidget(self.wid_box)
        self.sel_panel.setVisible(False)

    def _hand_styles(self):
        if self.wstyle.count():
            return
        for i in range(self.hand_gallery.count()):
            it = self.hand_gallery.item(i)
            key = it.data(Qt.ItemDataRole.UserRole)
            if key != "origine":
                self.wstyle.addItem(it.icon(), it.text(), key)

    def _update_selection(self, comp):
        if comp is None:
            self.sel_panel.setVisible(False)
            return
        self.sel_panel.setVisible(True)
        self.sel_title.setText("Sélection : " + comp["name"])
        t = self._theme()
        w = self.project.widget(comp["widget"]) if comp.get("widget") else None
        self.orig_box.setVisible(w is None)
        self.wid_box.setVisible(w is not None)
        if w is None:
            rep = self.project.replacement_of(t, comp)
            self.repl_box.setCurrentIndex(0 if rep is None else (1 if rep["kind"] == "aiguille" else 2))
            s = round(self.project.scale_of(t, comp) * 100)
            self.scale_sl.setValue(s)
            self.scale_lbl.setText(f"{s} %")
            self.scale_sl.setEnabled(rep is None)
            return
        hand = w["kind"] == "aiguille"
        self._hand_styles()
        self.wsize.setRange(15, 160) if hand else self.wsize.setRange(10, 110)
        self.wsize.setValue(int(w["size"]))
        self.wsize_lbl.setText(f"{int(w['size'])} px")
        for wdg in (self.wstyle_lbl, self.wstyle, self.wticks, self.wsweep):
            wdg.setVisible(hand)
        for wdg in (self.wfont_lbl, self.wfont, self.wicon_pos):
            wdg.setVisible(not hand)
        i = self.wstyle.findData(w.get("style"))
        self.wstyle.setCurrentIndex(max(0, i))
        i = self.wfont.findData(w.get("font"))
        self.wfont.setCurrentIndex(max(0, i))
        self.wicon.setChecked(bool(w.get("icon")))
        self.wicon_pos.setCurrentIndex(max(0, self.wicon_pos.findData(w.get("icon_pos"))))
        self.wticks.setChecked(bool(w.get("ticks")))
        self.wsweep.setCurrentIndex(max(0, self.wsweep.findData(int(w.get("sweep") or 360))))
        self.wcolor.set(w.get("color"))

    def _wset(self, key, value):
        if self._loading:
            return
        comp = self._comp(self.selected)
        if comp is None or not comp.get("widget"):
            return
        w = self.project.widget(comp["widget"])
        w[key] = value
        if key == "size":
            self.wsize_lbl.setText(f"{int(value)} px")
        self.refresh()

    def _replace_changed(self, _i):
        if self._loading:
            return
        comp = self._comp(self.selected)
        if comp is None or comp.get("widget"):
            return
        w = self.project.replace(self._theme(), comp, self.repl_box.currentData())
        self.project.render(self._theme())                 # calcule la boîte du nouveau widget
        self._fill_elements()
        self._select("w:" + w["id"] if w else comp["id"])

    def _scale_changed(self, v):
        self.scale_lbl.setText(f"{v} %")
        if self._loading:
            return
        comp = self._comp(self.selected)
        if comp is not None and not comp.get("widget"):
            self.project.set_scale(self._theme(), comp, v / 100)
            self.refresh()

    def _add_widget(self, kind):
        if self.project is None:
            return
        w = self.project.new_widget(self._theme(), kind)
        self.project.render(self._theme())
        self._fill_elements()
        self._select("w:" + w["id"])

    def _delete_widget(self):
        comp = self._comp(self.selected)
        if comp is None or not comp.get("widget"):
            return
        self.project.delete_widget(comp["widget"])
        self.selected = None
        self._fill_elements()
        self.refresh(now=True)

    def _bg_sync(self):
        b = self.project.settings["background"]
        self._loading = True
        self.bzoom.setValue(round(b["bzoom"] * 100))
        self.bdx.setValue(round(b["bdx"] * 100))
        self.bdy.setValue(round(b["bdy"] * 100))
        self._loading = False
        self.refresh()

    def _bg_drag(self, dx, dy):
        """Glisser sur une zone vide : le fond suit la souris (s'il est agrandi)."""
        b = self.project.settings["background"] if self.project else None
        if b is None or b["mode"] in ("photo", "noir") or self._bg_base is None:
            return
        z = max(1.0, float(b.get("bzoom", 1.0)))
        if z <= 1.001:
            return
        room = 480 * (1 - 1 / z) / 2 * z                 # pixels d'écran pour aller d'un bord à l'autre
        b["bdx"] = max(-1.0, min(1.0, self._bg_base[0] - dx / room))
        b["bdy"] = max(-1.0, min(1.0, self._bg_base[1] - dy / room))
        self._bg_sync()

    def _bg_wheel(self, steps):
        if self.project is None or self.selected is not None:
            return
        b = self.project.settings["background"]
        if b["mode"] in ("photo", "noir"):
            return
        b["bzoom"] = max(1.0, min(2.5, round(float(b.get("bzoom", 1.0)) + 0.1 * steps, 2)))
        self._bg_sync()

    def _bg_recenter(self):
        b = self.project.settings["background"]
        b.update(bzoom=1.0, bdx=0.0, bdy=0.0)
        self._bg_sync()

    def _pick(self, cid):
        self._select(cid)
        comp = self._comp(cid)
        self._drag_base = self.project.get_offset(self._theme(), comp) if comp else None
        b = self.project.settings["background"]
        self._bg_base = (float(b.get("bdx", 0.0)), float(b.get("bdy", 0.0))) if not comp else None

    def _drag(self, dx, dy):
        comp = self._comp(self.selected)
        if comp is None or self._drag_base is None:
            return
        self.project.set_offset(self._theme(), comp, [self._drag_base[0] + dx, self._drag_base[1] + dy])
        self.refresh(now=True)

    def _nudge(self, dx, dy):
        comp = self._comp(self.selected)
        if comp is not None:
            self.project.move_component(self._theme(), comp, dx, dy)
            self.refresh(now=True)

    def _hide_selected(self, hide):
        comp = self._comp(self.selected)
        if comp is None:
            return
        if comp.get("widget") and hide:
            self._delete_widget()
            return
        self.project.set_hidden(self._theme(), comp, hide)
        self._fill_elements()
        self.refresh(now=True)

    def _el_checked(self, it):
        if self._loading or self.project is None:
            return
        comp = self._comp(it.data(Qt.ItemDataRole.UserRole))
        if comp is not None:
            self.project.set_hidden(self._theme(), comp, it.checkState() != Qt.CheckState.Checked)
            self.refresh(now=True)

    def _el_current(self, it, _prev):
        if self._loading or it is None:
            return
        self._select(it.data(Qt.ItemDataRole.UserRole))

    def _src_changed(self, _i):
        if self._loading:
            return
        comp = self._comp(self.selected)
        code = self.src_box.currentData()
        if comp is not None and code is not None:
            self.project.set_comp_source(comp, int(code), self._theme())
            if comp.get("widget"):
                self._fill_elements()
            self.refresh(now=True)

    def _reset_selected(self):
        comp = self._comp(self.selected)
        if comp is not None:
            self.project.reset_component(self._theme(), comp)
            self._fill_elements()
            self.refresh(now=True)

    def _reset_all_layout(self):
        self.project.reset_layout()
        self._fill_elements()
        self.refresh(now=True)

    def _clear_face(self):
        self.project.clear_face(self._theme())
        self._loading = True
        self._sync_widgets()
        self._loading = False
        self._fill_elements()
        self.refresh(now=True)

    def _copy_styles(self):
        n = self.project.copy_to_other_styles(self._theme())
        self._fill_elements()
        self.refresh(now=True)
        QMessageBox.information(self, "Copier sur les autres styles",
                                f"Réglages du {self.theme_box.currentText()} recopiés sur {n} autre(s) style(s).")

    def _layout_flag(self, key, on):
        if self._loading or self.project is None:
            return
        self.project.settings["layout"][key] = on
        self.refresh(now=True)

    def _linked(self, on):
        if self._loading or self.project is None:
            return
        self.project.settings["layout"]["linked"] = on

    # ------------------------------------------------------------ aperçu

    def toggle_live(self, on):
        if on:
            self.clock.start(1000)
        else:
            self.clock.stop()
        self.refresh(now=True)

    def refresh(self, now=False):
        self.timer.start(0 if now else 90)

    def _render(self):
        if self.project is None:
            return
        theme = self.theme_box.currentData() or 0
        clock = datetime.datetime.now() if self.live.isChecked() else None
        try:
            img = self.project.render(theme, clock)
        except Exception as e:  # noqa: BLE001
            self.info.setText(f"Erreur d'aperçu : {e}")
            return
        comp = self._comp(self.selected)
        if comp is not None and not self.project.comp_hidden(self._theme(), comp):
            from PIL import ImageDraw
            img = img.copy()
            x, y, w, h = self.project.comp_bbox(self._theme(), comp)
            d = ImageDraw.Draw(img)
            d.rectangle((x - 3, y - 3, x + w + 3, y + h + 3), outline=(255, 159, 26, 255), width=3)
        self.preview.setPixmap(to_pixmap(bgl.circle_preview(img, 420)))

    # ------------------------------------------------------------ export

    def _ask_name(self, send):
        """Fenêtre « Nom du cadran » avant l'enregistrement ou l'envoi ; False si annulé."""
        d = NameDialog(self.project, self.win.cfg["creations_dir"], send, self)
        if d.exec() != QDialog.DialogCode.Accepted:
            return False
        name, new_copy = d.result_value
        if new_copy:
            self.project.face_id = pj.new_face_id()
        self.project.settings["name"] = name
        self._loading = True
        self.name_edit.setText(name)
        self._loading = False
        self.title.setText(name)
        return True

    def save(self, send):
        cfg = self.win.cfg
        if send and not cfg.get("send_dir"):
            QMessageBox.information(self, "Envoyer à la montre",
                                    "Choisissez d'abord le dossier d'envoi (Download du téléphone) dans les Paramètres.")
            self.win.open_settings()
            if not cfg.get("send_dir"):
                return
        if not self._ask_name(send):
            return
        dlg = QProgressDialog("Compilation du cadran au format Xiaomi…", None, 0, 100, self)
        dlg.setWindowTitle("HyperOS-wcreator")
        dlg.setWindowModality(Qt.WindowModality.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.setValue(0)
        project = self.project

        def work(progress, cancelled):
            path = project.save(cfg["creations_dir"], lambda i, n: progress(int(90 * i / max(n, 1))))
            if send:
                progress("Copie vers le téléphone…")
                phone.send(path, cfg["send_dir"])
            progress(100)
            return path

        def on_progress(v):
            if isinstance(v, int):
                dlg.setValue(v)
            else:
                dlg.setLabelText(v)

        def done(path):
            dlg.close()
            self.win.home.load_creations()
            self.info.setText(f"Origine : {project.original_name} ({project.original_id})\n"
                              f"Identifiant de la création : {project.face_id}")
            if send:
                QMessageBox.information(
                    self, "Envoyer à la montre",
                    f"« {os.path.basename(path)} » est dans le dossier d'envoi du téléphone.\n\n"
                    "Sur le téléphone, ouvrez Gadgetbridge et installez ce fichier sur la montre, "
                    "comme pour les essais précédents. Il s'ajoute à côté du cadran d'origine.")
            else:
                QMessageBox.information(self, "Enregistré", f"Cadran enregistré :\n{path}")

        def failed(msg):
            dlg.close()
            QMessageBox.warning(self, "HyperOS-wcreator", f"L'opération a échoué :\n{msg}")

        run_task(self, work, done, failed, on_progress)


    def export_huawei(self):
        if self.project is None:
            return
        t = self._theme()
        if self.project.model.bin.themes[t].is_aod:
            t = next((i for i, th in enumerate(self.project.model.bin.themes) if not th.is_aod), 0)
        self.win.export_huawei(self.project, t)


class BlankDialog(QDialog):
    """Choix avant de démarrer un cadran vierge : nom, styles, écran de veille."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Démarrer un cadran vierge")
        self.setMinimumWidth(420)
        lay = QVBoxLayout(self)
        hint = QLabel("Fond noir et aiguilles d'heure, de minute et de seconde : à compléter dans l'éditeur "
                      "(fond, aiguilles, « + Aiguille », « + Chiffres »…).")
        hint.setWordWrap(True)
        hint.setObjectName("hint")
        lay.addWidget(hint)
        form = QFormLayout()
        self.name = QLineEdit("Mon cadran")
        self.name.selectAll()
        form.addRow("Nom du cadran", self.name)
        self.styles = {}
        row = QHBoxLayout()
        for n, label in ((1, "1 style"), (2, "2 styles")):
            r = QRadioButton(label)
            r.setChecked(n == 1)
            self.styles[n] = r
            row.addWidget(r)
        row.addStretch(1)
        box = QWidget()
        box.setLayout(row)
        form.addRow("Styles", box)
        self.aod = {}
        col = QVBoxLayout()
        for key, label in pj.BLANK_AOD.items():
            r = QRadioButton(label[0].upper() + label[1:])
            r.setChecked(key == "aiguilles")
            self.aod[key] = r
            col.addWidget(r)
        abox = QWidget()
        abox.setLayout(col)
        form.addRow("Écran de veille", abox)
        lay.addLayout(form)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText("Créer")
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.result_value = None

    def _ok(self):
        name = self.name.text().strip()
        if not name:
            QMessageBox.information(self, "Cadran vierge", "Donnez un nom au cadran.")
            return
        styles = next(n for n, r in self.styles.items() if r.isChecked())
        aod = next(k for k, r in self.aod.items() if r.isChecked())
        self.result_value = (name, styles, aod)
        self.accept()


class NameDialog(QDialog):
    """Nom du cadran (montre et fichier) ; pour une création existante : mise à jour ou nouvelle création."""

    def __init__(self, project, creations_dir, send, parent=None, rename=False):
        super().__init__(parent)
        self.project, self.dir = project, creations_dir
        self.result_value = None
        self.setWindowTitle("Renommer" if rename else "Envoyer à la montre" if send else "Enregistrer dans mes créations")
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("<b>Nom du cadran</b>"))
        hint = QLabel("Affiché dans la liste des cadrans de la montre (toutes les langues) et utilisé pour le "
                      "nom du fichier .face.")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        self.edit = QLineEdit(project.settings["name"] or project.original_name)
        self.edit.setMaxLength(40)
        self.edit.selectAll()
        self.edit.textChanged.connect(self._check)
        lay.addWidget(self.edit)
        self.warn = QLabel()
        self.warn.setWordWrap(True)
        self.warn.setStyleSheet("color:#ffb84d")
        lay.addWidget(self.warn)
        self.suggest = QPushButton()
        self.suggest.setObjectName("chip")
        self.suggest.clicked.connect(lambda: self.edit.setText(self._free_name(self.edit.text())))
        lay.addWidget(self.suggest, 0, Qt.AlignmentFlag.AlignLeft)
        self.existing = pj.read_project(creations_dir, project.face_id) is not None and not rename
        self.update_rb = QRadioButton("Mettre à jour la création (remplace l'ancienne version sur la montre)")
        self.copy_rb = QRadioButton("Enregistrer comme nouvelle création (les deux cadrans coexistent)")
        self.update_rb.setChecked(True)
        for rb in (self.update_rb, self.copy_rb):
            rb.setVisible(self.existing)
            rb.toggled.connect(lambda _: self._check(self.edit.text()))
            lay.addWidget(rb)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText("Renommer" if rename else "Envoyer" if send else "Enregistrer")
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        self.ok = bb.button(QDialogButtonBox.StandardButton.Ok)
        lay.addWidget(bb)
        self._check(self.edit.text())

    def _owner(self, name):
        """Identifiant du cadran qui occupe déjà « name.face » dans mes créations (None si libre)."""
        path = os.path.join(self.dir, pj.safe_filename(name) + ".face")
        if not os.path.exists(path):
            return None
        try:
            with open(path, "rb") as f:
                return f.read(0x48)[0x28:0x48].split(b"\0")[0].decode("ascii", "replace")
        except OSError:
            return "?"

    def _taken(self, name):
        owner = self._owner(name)
        mine = self.project.face_id if not self.copy_rb.isChecked() else None
        return owner is not None and owner != mine

    def _free_name(self, name):
        base = name.strip() or "cadran"
        n = 2
        while self._taken(f"{base} ({n})"):
            n += 1
        return f"{base} ({n})"

    def _check(self, text):
        name = text.strip()
        self.ok.setEnabled(bool(name))
        if name and self._taken(name):
            self.warn.setText(f"Une autre création s'appelle déjà « {name} ». Elle serait écrasée.")
            self.suggest.setText(f"Utiliser « {self._free_name(name)} »")
            self.warn.setVisible(True)
            self.suggest.setVisible(True)
        else:
            self.warn.setVisible(False)
            self.suggest.setVisible(False)

    def _accept(self):
        name = self.edit.text().strip()
        if not name:
            return
        if self._taken(name):
            name = self._free_name(name)       # jamais d'écrasement d'une autre création
        self.result_value = (name, self.existing and self.copy_rb.isChecked())
        self.accept()


# =====================================================================  fenêtre

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.cfg = Config()
        self.setWindowTitle(f"HyperOS-wcreator {VERSION}")
        self.resize(1300, 900)
        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)
        self.home = HomePage(self)
        self.editor = EditorPage(self)
        self.stack.addWidget(self.home)
        self.stack.addWidget(self.editor)
        self.home.load_creations()
        if self.cfg.get("phone_dir"):
            QTimer.singleShot(300, self.home.scan_phone)
        else:
            self.home.status.setText("Bienvenue ! Ouvrez les Paramètres pour indiquer le dossier des cadrans du "
                                     "téléphone, ou ouvrez directement un fichier .face / resource.bin.")

    def open_settings(self):
        before = self.cfg.get("phone_dir")
        SettingsDialog(self.cfg, self).exec()
        self.home.load_creations()
        if self.cfg.get("phone_dir") and self.cfg.get("phone_dir") != before:
            self.home.scan_phone()

    def open_face(self, path):
        try:
            project = pj.open_file(path, self.cfg["creations_dir"])
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Ouvrir", f"Ce fichier n'est pas un cadran lisible :\n{e}")
            return
        self.editor.load(project)
        self.stack.setCurrentWidget(self.editor)

    def go_home(self):
        self.editor.live.setChecked(False)
        self.stack.setCurrentWidget(self.home)

    def send_file(self, path):
        if not self.cfg.get("send_dir"):
            self.open_settings()
            if not self.cfg.get("send_dir"):
                return
        run_task(self, lambda p, c: phone.send(path, self.cfg["send_dir"]),
                 lambda _: QMessageBox.information(self, "Envoyer à la montre",
                                                   f"« {os.path.basename(path)} » est dans le dossier d'envoi. "
                                                   "Installez-le depuis Gadgetbridge."))


    # ------------------------------------------------------------ Huawei

    def export_huawei_file(self, path):
        try:
            project = pj.open_file(path, self.cfg["creations_dir"])
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Exporter pour Huawei", f"Ce fichier n'est pas un cadran lisible :\n{e}")
            return
        theme = next((i for i, th in enumerate(project.model.bin.themes) if not th.is_aod), 0)
        self.export_huawei(project, theme)

    def export_huawei(self, project, theme):
        name = (project.settings.get("name") or project.original_name or "cadran").strip()
        safe = "".join(c if c.isalnum() or c in " -_" else "_" for c in name).strip() or "cadran"
        folder = os.path.join(self.cfg["creations_dir"], "Huawei GT2")
        os.makedirs(folder, exist_ok=True)
        dest, _ = QFileDialog.getSaveFileName(self, "Exporter pour Huawei Watch GT2",
                                              os.path.join(folder, f"{safe}_GT2.hwt"),
                                              "Cadrans Huawei (*.hwt)")
        if not dest:
            return
        if not dest.lower().endswith(".hwt"):
            dest += ".hwt"

        def work(progress, cancelled):
            from huawei.export import export
            data, report = export(project, theme)
            with open(dest, "wb") as f:
                f.write(data)
            return report

        def done(report):
            msg = (f"Cadran Huawei créé :\n{dest}\n\n"
                   "Pour l'installer : copiez ce fichier sur le téléphone, puis ouvrez-le avec Gadgetbridge "
                   "(montre Huawei Watch GT2 46 mm associée).")
            frozen = [r for r in report if "figé" in r]
            notes = [r for r in report if "figé" not in r]
            if frozen:
                msg += "\n\nÉléments figés dans le fond (ils ne bougent pas sur la GT2) :\n• " + "\n• ".join(frozen)
            if notes:
                msg += "\n\nÀ savoir :\n• " + "\n• ".join(notes)
            msg += "\n\nCe format n'a pas encore été essayé sur une vraie GT2."
            QMessageBox.information(self, "Exporter pour Huawei", msg)

        run_task(self, work, done,
                 lambda m: QMessageBox.warning(self, "Exporter pour Huawei", f"L'export a échoué :\n{m}"))


def _excepthook(kind, value, tb):
    text = "".join(traceback.format_exception(kind, value, tb))
    try:
        with open(os.path.join(config_dir(), "erreurs.log"), "a", encoding="utf-8") as f:
            f.write(f"\n--- {datetime.datetime.now()}\n{text}")
    except OSError:
        pass
    QMessageBox.critical(None, "HyperOS-wcreator", f"Erreur inattendue :\n{value}\n\n(détails dans erreurs.log)")


def main():
    sys.excepthook = _excepthook
    app = QApplication(sys.argv)
    app.setApplicationName("HyperOS-wcreator")
    app.setStyleSheet(STYLE)
    icon = asset("icone.ico")
    if os.path.exists(icon):
        app.setWindowIcon(QIcon(icon))
    win = MainWindow()
    win.show()
    if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
        win.open_face(sys.argv[1])
    return app.exec()
