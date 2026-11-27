"""
HyperOS-wcreator - interface du mode simplifié.

  * ModeChooser : petite fenêtre de démarrage « Mode simplifié / Mode expert ».
  * SimpleWizard : assistant en 5 étapes qui génère un cadran complet
    (via simple.generator), avec un aperçu mis à jour en direct.
"""

import json
import os
import re
import shutil
import tempfile

from PyQt6.QtCore import Qt, QTimer, QSettings
from PyQt6.QtGui import QPixmap, QImage, QColor
from PyQt6.QtWidgets import (QDialog, QWizard, QWizardPage, QVBoxLayout, QHBoxLayout, QFormLayout,
                             QLabel, QLineEdit, QComboBox, QPushButton, QRadioButton, QButtonGroup,
                             QCheckBox, QFileDialog, QColorDialog, QWidget, QGroupBox, QMessageBox,
                             QSizePolicy)

from simple import generator as gen

SETTINGS = QSettings("HyperOS-wcreator", "Settings")
MODE_KEY = "StartupMode"          # "simple", "expert" ou absent (= demander)


# --------------------------------------------------------------------------
# Choix du mode au démarrage
# --------------------------------------------------------------------------

class ModeChooser(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("HyperOS-wcreator")
        self.choice = None

        title = QLabel("Comment voulez-vous travailler ?")
        title.setStyleSheet("font-size: 15pt; font-weight: 600;")

        simple = QPushButton("Mode simplifié\n\nUn assistant crée le cadran pour vous :\n"
                             "fond, heure, couleurs, données à afficher.")
        expert = QPushButton("Mode expert\n\nL'éditeur complet : calques, positions au pixel,\n"
                             "images personnalisées, mode AOD…")
        for b in (simple, expert):
            b.setMinimumSize(300, 130)
            b.setStyleSheet("text-align: left; padding: 14px; font-size: 10.5pt;")
        simple.clicked.connect(lambda: self._pick("simple"))
        expert.clicked.connect(lambda: self._pick("expert"))

        self.remember = QCheckBox("Toujours utiliser ce mode au démarrage "
                                  "(modifiable ensuite dans le menu Fichier)")

        buttons = QHBoxLayout()
        buttons.addWidget(simple)
        buttons.addWidget(expert)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)
        layout.addWidget(title)
        layout.addLayout(buttons)
        layout.addWidget(self.remember)

    def _pick(self, mode):
        self.choice = mode
        if self.remember.isChecked():
            SETTINGS.setValue(MODE_KEY, mode)
        self.accept()

    @staticmethod
    def startupMode(parent=None):
        stored = SETTINGS.value(MODE_KEY)
        if stored in ("simple", "expert"):
            return stored
        dlg = ModeChooser(parent)
        dlg.exec()
        return dlg.choice or "expert"


def resetStartupMode():
    SETTINGS.remove(MODE_KEY)


# --------------------------------------------------------------------------
# Petits composants
# --------------------------------------------------------------------------

class ColorButton(QPushButton):
    def __init__(self, color, on_change):
        super().__init__()
        self.color = color
        self.on_change = on_change
        self.setFixedWidth(120)
        self.clicked.connect(self._pick)
        self._refresh()

    def _refresh(self):
        c = QColor(self.color)
        text = "#000" if c.lightness() > 140 else "#fff"
        self.setText(self.color.upper())
        self.setStyleSheet(f"background-color: {self.color}; color: {text}; border-radius: 4px; padding: 4px;")

    def _pick(self):
        c = QColorDialog.getColor(QColor(self.color), self, "Choisir une couleur")
        if c.isValid():
            self.color = c.name()
            self._refresh()
            self.on_change()


def _round_devices():
    with open(os.path.join(gen.SRC, "data", "devices.json"), encoding="utf-8") as f:
        devices = json.load(f)
    out = []
    for key in gen.DEVICE_IDS:
        d = devices.get(key)
        if d and d["width"] == d["height"]:
            out.append((key, d["string"], d["width"], d["height"]))
    return out


# --------------------------------------------------------------------------
# Assistant
# --------------------------------------------------------------------------

class SimpleWizard(QWizard):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Nouveau cadran — mode simplifié")
        self.setWizardStyle(QWizard.WizardStyle.ClassicStyle)
        self.setOption(QWizard.WizardOption.NoBackButtonOnStartPage, True)
        self.setButtonText(QWizard.WizardButton.NextButton, "Suivant >")
        self.setButtonText(QWizard.WizardButton.BackButton, "< Précédent")
        self.setButtonText(QWizard.WizardButton.FinishButton, "Créer le cadran")
        self.setButtonText(QWizard.WizardButton.CancelButton, "Annuler")
        self.resize(980, 620)

        self.resultPath = None
        self.compileNow = False
        self._tmp = tempfile.mkdtemp(prefix="hwc_apercu_")
        self._timer = QTimer(self, singleShot=True, interval=250)
        self._timer.timeout.connect(self._updatePreview)

        # Aperçu, affiché à droite de chaque page
        self.preview = QLabel()
        self.preview.setFixedSize(340, 340)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.previewNote = QLabel("Aperçu indicatif (10:08, valeurs d'exemple)")
        self.previewNote.setStyleSheet("color: palette(mid); font-size: 8.5pt;")
        side = QWidget()
        sideLayout = QVBoxLayout(side)
        sideLayout.addWidget(self.preview)
        sideLayout.addWidget(self.previewNote, 0, Qt.AlignmentFlag.AlignHCenter)
        sideLayout.addStretch()
        self.setSideWidget(side)

        self.addPage(self._pageInfos())
        self.addPage(self._pageFond())
        self.addPage(self._pageHeure())
        self.addPage(self._pageDonnees())
        self.addPage(self._pageFin())

        self.currentIdChanged.connect(lambda _: self.changed())
        self.changed()

    # ---------- pages ----------

    def _page(self, title, subtitle):
        p = QWizardPage()
        p.setTitle(title)
        p.setSubTitle(subtitle)
        return p

    def _pageInfos(self):
        p = self._page("1. Le cadran", "Donnez un nom au cadran et choisissez la montre.")
        self.nameEdit = QLineEdit("Mon cadran")
        self.nameEdit.textChanged.connect(self.changed)
        self.deviceCombo = QComboBox()
        for key, label, w, h in _round_devices():
            self.deviceCombo.addItem(f"{label}  ({w}×{h})", (key, w, h))
        self.deviceCombo.currentIndexChanged.connect(self.changed)

        default_dir = os.path.join(os.path.expanduser("~"), "Documents", "HyperOS-wcreator")
        self.dirEdit = QLineEdit(default_dir)
        browse = QPushButton("Parcourir…")
        browse.clicked.connect(self._browseDir)
        dirRow = QHBoxLayout()
        dirRow.addWidget(self.dirEdit, 1)
        dirRow.addWidget(browse)

        form = QFormLayout(p)
        form.addRow("Nom du cadran :", self.nameEdit)
        form.addRow("Montre :", self.deviceCombo)
        form.addRow("Dossier des projets :", dirRow)
        note = QLabel("Le nom s'affichera dans la liste des cadrans de la montre.")
        note.setStyleSheet("color: palette(mid);")
        form.addRow("", note)
        p.validatePage = self._validateInfos
        return p

    def _pageFond(self):
        p = self._page("2. Le fond", "Une couleur unie ou une image (elle sera recadrée automatiquement au format de l'écran).")
        self.bgColorRadio = QRadioButton("Couleur unie")
        self.bgImageRadio = QRadioButton("Image")
        self.bgColorRadio.setChecked(True)
        grp = QButtonGroup(p)
        grp.addButton(self.bgColorRadio)
        grp.addButton(self.bgImageRadio)
        grp.buttonToggled.connect(lambda *_: self.changed())

        self.bgColorBtn = ColorButton("#000000", self.changed)
        self.bgImagePath = None
        self.bgImageBtn = QPushButton("Choisir une image…")
        self.bgImageBtn.clicked.connect(self._pickImage)
        self.bgImageLabel = QLabel("Aucune image")
        self.bgImageLabel.setStyleSheet("color: palette(mid);")

        self.ticksCheck = QCheckBox("Ajouter des graduations sur le pourtour")
        self.ticksCheck.toggled.connect(self.changed)

        form = QFormLayout(p)
        form.addRow(self.bgColorRadio, self.bgColorBtn)
        imgRow = QHBoxLayout()
        imgRow.addWidget(self.bgImageBtn)
        imgRow.addWidget(self.bgImageLabel, 1)
        form.addRow(self.bgImageRadio, imgRow)
        form.addRow("", self.ticksCheck)
        tip = QLabel("Conseil : les écrans AMOLED consomment moins avec un fond sombre.")
        tip.setStyleSheet("color: palette(mid);")
        form.addRow("", tip)
        return p

    def _pageHeure(self):
        p = self._page("3. L'heure", "Affichage numérique ou à aiguilles, couleurs et police.")
        self.digitalRadio = QRadioButton("Numérique (10:08)")
        self.analogRadio = QRadioButton("Analogique (aiguilles)")
        self.digitalRadio.setChecked(True)
        grp = QButtonGroup(p)
        grp.addButton(self.digitalRadio)
        grp.addButton(self.analogRadio)
        grp.buttonToggled.connect(lambda *_: self.changed())

        self.mainColorBtn = ColorButton("#FFFFFF", self.changed)
        self.accentColorBtn = ColorButton("#FF8A00", self.changed)

        self.fontCombo = QComboBox()
        self.fontCombo.addItem("Inter (intégrée)", gen.DEFAULT_FONT)
        self.fontCombo.addItem("Autre police (.ttf / .otf)…", None)
        self.fontCombo.activated.connect(self._fontChosen)
        self.weightCombo = QComboBox()
        self.weightCombo.addItems(list(gen.FONT_WEIGHTS.keys()))
        self.weightCombo.setCurrentText("Demi-gras")
        self.weightCombo.currentIndexChanged.connect(self.changed)

        self.dateCheck = QCheckBox("Afficher le jour et la date (numérique)")
        self.dateCheck.setChecked(True)
        self.dateCheck.toggled.connect(self.changed)
        self.secondCheck = QCheckBox("Afficher la trotteuse (analogique)")
        self.secondCheck.setChecked(True)
        self.secondCheck.toggled.connect(self.changed)

        form = QFormLayout(p)
        styleRow = QHBoxLayout()
        styleRow.addWidget(self.digitalRadio)
        styleRow.addWidget(self.analogRadio)
        styleRow.addStretch()
        form.addRow("Style :", styleRow)
        form.addRow("Couleur principale :", self.mainColorBtn)
        form.addRow("Couleur d'accent :", self.accentColorBtn)
        form.addRow("Police :", self.fontCombo)
        form.addRow("Graisse :", self.weightCombo)
        form.addRow("", self.dateCheck)
        form.addRow("", self.secondCheck)
        return p

    def _pageDonnees(self):
        p = self._page("4. Les données", "Choisissez jusqu'à 4 informations à afficher sur le cadran.")
        self.slotCombos = {}
        form = QFormLayout(p)
        defaults = {"haut": "batterie", "bas": "coeur", "gauche": "pas", "droite": ""}
        for slot in gen.SLOTS:
            c = QComboBox()
            c.addItem("— Rien —", "")
            self.slotCombos[slot] = c
            c.currentIndexChanged.connect(self.changed)
            form.addRow(gen.SLOT_LABELS[slot] + " :", c)
        self._defaultSlots = defaults
        self.compNote = QLabel("")
        self.compNote.setStyleSheet("color: palette(mid);")
        self.compNote.setWordWrap(True)
        form.addRow("", self.compNote)
        p.initializePage = self._fillComplications
        return p

    def _pageFin(self):
        p = self._page("5. Terminé", "Vérifiez l'aperçu, puis créez le cadran.")
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.compileCheck = QCheckBox("Compiler le cadran (.face) dès sa création")
        self.compileCheck.setChecked(True)
        info = QLabel("Le projet s'ouvrira ensuite dans l'éditeur : vous pourrez encore tout ajuster "
                      "(positions, images…) avant de recompiler.")
        info.setWordWrap(True)
        info.setStyleSheet("color: palette(mid);")
        lay = QVBoxLayout(p)
        lay.addWidget(self.summary)
        lay.addSpacing(10)
        lay.addWidget(self.compileCheck)
        lay.addWidget(info)
        lay.addStretch()
        p.initializePage = self._fillSummary
        return p

    # ---------- actions ----------

    def _browseDir(self):
        d = QFileDialog.getExistingDirectory(self, "Dossier des projets", self.dirEdit.text())
        if d:
            self.dirEdit.setText(d)

    def _pickImage(self):
        f, _ = QFileDialog.getOpenFileName(self, "Image de fond", os.path.expanduser("~"),
                                           "Images (*.png *.jpg *.jpeg *.webp *.bmp)")
        if f:
            self.bgImagePath = f
            self.bgImageLabel.setText(os.path.basename(f))
            self.bgImageRadio.setChecked(True)
            self.changed()

    def _fontChosen(self, index):
        if self.fontCombo.itemData(index) is None:
            f, _ = QFileDialog.getOpenFileName(self, "Police", os.path.expanduser("~"), "Polices (*.ttf *.otf)")
            if f:
                self.fontCombo.insertItem(1, os.path.basename(f), f)
                self.fontCombo.setCurrentIndex(1)
            else:
                self.fontCombo.setCurrentIndex(0)
        self.changed()

    def _fillComplications(self):
        device = self.deviceCombo.currentData()[0]
        avail = gen.available_complications(device)
        for slot, c in self.slotCombos.items():
            current = c.currentData() if c.count() > 1 else self._defaultSlots.get(slot, "")
            c.blockSignals(True)
            c.clear()
            c.addItem("— Rien —", "")
            for key in avail:
                c.addItem(gen.COMPLICATION_LABELS[key], key)
            idx = c.findData(current)
            c.setCurrentIndex(idx if idx >= 0 else 0)
            c.blockSignals(False)
        missing = [gen.COMPLICATION_LABELS[k] for k in gen.COMPLICATIONS if k not in avail]
        self.compNote.setText(("Non disponible sur ce modèle : " + ", ".join(missing)) if missing else "")
        self.changed()

    def _fillSummary(self):
        o = self.options()
        comps = [f"{gen.SLOT_LABELS[s]} : {gen.COMPLICATION_LABELS[k]}" for s, k in o.complications.items() if k]
        self.summary.setText(
            f"<b>{o.name}</b> — {self.deviceCombo.currentText()}<br>"
            f"Heure : {'numérique' if o.time_style == 'numerique' else 'analogique'}<br>"
            f"Fond : {'image ' + os.path.basename(o.background_image) if o.background_image else 'couleur ' + o.background_color}<br>"
            f"Données : {', '.join(comps) if comps else 'aucune'}<br>"
            f"Enregistré dans : {os.path.join(self.dirEdit.text(), o.name)}")

    def _validateInfos(self):
        name = self.nameEdit.text().strip()
        if not name or re.search(r'[\\/:*?"<>|]', name):
            QMessageBox.warning(self, "Nom invalide", "Le nom ne doit pas être vide ni contenir \\ / : * ? \" < > |")
            return False
        if os.path.exists(os.path.join(self.dirEdit.text(), name)):
            QMessageBox.warning(self, "Nom déjà utilisé", "Un projet de ce nom existe déjà dans ce dossier.")
            return False
        return True

    # ---------- options / aperçu ----------

    def options(self):
        key, w, h = self.deviceCombo.currentData()
        comps = {s: c.currentData() for s, c in self.slotCombos.items()} if hasattr(self, "slotCombos") else {}
        if not any(comps.values()) and getattr(self, "slotCombos", None) and self.slotCombos["haut"].count() <= 1:
            comps = dict(self._defaultSlots)
        return gen.SimpleFaceOptions(
            name=self.nameEdit.text().strip() or "Mon cadran",
            device=key, width=w, height=h,
            background_image=self.bgImagePath if self.bgImageRadio.isChecked() and self.bgImagePath else None,
            background_color=self.bgColorBtn.color,
            ticks=self.ticksCheck.isChecked(),
            time_style="numerique" if self.digitalRadio.isChecked() else "analogique",
            main_color=self.mainColorBtn.color,
            accent_color=self.accentColorBtn.color,
            font_path=self.fontCombo.currentData() or gen.DEFAULT_FONT,
            font_weight=self.weightCombo.currentText(),
            show_date=self.dateCheck.isChecked(),
            second_hand=self.secondCheck.isChecked(),
            complications=comps,
        )

    def changed(self):
        if hasattr(self, "_timer"):
            self._timer.start()

    def _updatePreview(self):
        try:
            o = self.options()
            o.name = "apercu"
            target = os.path.join(self._tmp, "apercu")
            shutil.rmtree(target, ignore_errors=True)
            _, layout = gen.generate(o, self._tmp)
            img = gen.render_preview(o, target, layout).convert("RGBA")
            data = img.tobytes("raw", "RGBA")
            qimg = QImage(data, img.width, img.height, QImage.Format.Format_RGBA8888).copy()
            self.preview.setPixmap(QPixmap.fromImage(qimg).scaled(
                340, 340, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        except Exception as e:
            self.preview.setText(f"Aperçu indisponible :\n{e}")

    def accept(self):
        try:
            os.makedirs(self.dirEdit.text(), exist_ok=True)
            path, _ = gen.generate(self.options(), self.dirEdit.text())
        except Exception as e:
            QMessageBox.critical(self, "Erreur", f"Impossible de créer le cadran :\n{e}")
            return
        self.resultPath = path
        self.compileNow = self.compileCheck.isChecked()
        shutil.rmtree(self._tmp, ignore_errors=True)
        super().accept()

    def reject(self):
        shutil.rmtree(self._tmp, ignore_errors=True)
        super().reject()
