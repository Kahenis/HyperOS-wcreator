"""HyperOS-wcreator - petits composants d'interface réutilisables."""

from PIL import Image
from PyQt6.QtCore import QObject, QRunnable, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QImage, QPixmap
from PyQt6.QtWidgets import (QColorDialog, QHBoxLayout, QLabel, QListView, QListWidget, QListWidgetItem,
                             QPushButton, QSizePolicy, QVBoxLayout, QWidget)

from studio.library.backgrounds import SWATCHES, hex_color


def to_pixmap(img: Image.Image) -> QPixmap:
    img = img.convert("RGBA")
    data = img.tobytes("raw", "RGBA")
    qimg = QImage(data, img.width, img.height, 4 * img.width, QImage.Format.Format_RGBA8888)
    return QPixmap.fromImage(qimg.copy())


# ------------------------------------------------------------------ tâches de fond

class TaskSignals(QObject):
    progress = pyqtSignal(object)
    done = pyqtSignal(object)
    failed = pyqtSignal(str)


class Task(QRunnable):
    """Exécute fn(progress, cancelled) dans un fil séparé."""

    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.signals = TaskSignals()
        self.cancel = False
        self.setAutoDelete(False)

    def run(self):
        try:
            result = self.fn(self.signals.progress.emit, lambda: self.cancel)
        except Exception as e:  # noqa: BLE001 - message affiché à l'utilisateur
            self.signals.failed.emit(str(e) or e.__class__.__name__)
        else:
            self.signals.done.emit(result)


# ------------------------------------------------------------------ couleurs

class ColorRow(QWidget):
    """Nuancier : pastilles + « Autre… » + éventuellement « D'origine »."""
    changed = pyqtSignal(object)      # "#rrggbb" ou None (= d'origine)

    def __init__(self, allow_original=True, parent=None):
        super().__init__(parent)
        self.value = None
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.buttons = []
        if allow_original:
            b = QPushButton("D'origine")
            b.setObjectName("chip")
            b.setCheckable(True)
            b.clicked.connect(lambda: self.set(None, emit=True))
            lay.addWidget(b)
            self.buttons.append((None, b))
        for c in SWATCHES:
            h = hex_color(c)
            b = QPushButton()
            b.setFixedSize(22, 22)
            b.setCheckable(True)
            b.setToolTip(h)
            b.setStyleSheet(f"QPushButton{{background:{h};border:2px solid #444;border-radius:11px}}"
                            f"QPushButton:checked{{border:3px solid #ffb84d}}")
            b.clicked.connect(lambda _=False, h=h: self.set(h, emit=True))
            lay.addWidget(b)
            self.buttons.append((h, b))
        other = QPushButton("Autre…")
        other.setObjectName("chip")
        other.clicked.connect(self._pick)
        lay.addWidget(other)
        self.custom = QLabel()
        self.custom.setFixedSize(22, 22)
        lay.addWidget(self.custom)
        lay.addStretch(1)
        self.set(None)

    def _pick(self):
        c = QColorDialog.getColor(QColor(self.value or "#ffffff"), self, "Choisir une couleur")
        if c.isValid():
            self.set(c.name(), emit=True)

    def set(self, value, emit=False):
        self.value = value
        known = False
        for h, b in self.buttons:
            b.setChecked(h == value)
            known |= h == value
        self.custom.setStyleSheet(
            f"background:{value};border:3px solid #ffb84d;border-radius:11px" if value and not known else "")
        if emit:
            self.changed.emit(value)


# ------------------------------------------------------------------ galeries

class Gallery(QListWidget):
    """Galerie de vignettes cliquables ; `chosen` émet la clé de l'élément."""
    chosen = pyqtSignal(str)

    def __init__(self, icon=72, rows=1, text=True, parent=None):
        super().__init__(parent)
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setFlow(QListView.Flow.LeftToRight)
        self.setWrapping(True)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setIconSize(QSize(icon, icon))
        self.setSpacing(4)
        self.setUniformItemSizes(True)
        self.setGridSize(QSize(icon + 22, icon + (26 if text else 10)))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(rows * (icon + (26 if text else 10)) + 12)
        self.itemClicked.connect(lambda it: self.chosen.emit(it.data(Qt.ItemDataRole.UserRole)))

    def add(self, key, label, img=None):
        it = QListWidgetItem(label)
        if img is not None:
            it.setIcon(QIcon(to_pixmap(img)))
        it.setData(Qt.ItemDataRole.UserRole, key)
        it.setToolTip(label)
        self.addItem(it)
        return it

    def set_icon(self, key, img):
        for i in range(self.count()):
            it = self.item(i)
            if it.data(Qt.ItemDataRole.UserRole) == key:
                it.setIcon(QIcon(to_pixmap(img)))

    def select(self, key):
        for i in range(self.count()):
            it = self.item(i)
            it.setSelected(it.data(Qt.ItemDataRole.UserRole) == key)


class FacePreview(QLabel):
    """
    Aperçu interactif : un clic sélectionne un élément, le glisser le déplace,
    les flèches le décalent d'un pixel (Maj : 10), Suppr le masque.
    """
    picked = pyqtSignal(object)        # identifiant du composant, ou None
    dragged = pyqtSignal(int, int)     # décalage depuis le clic, en pixels de la montre
    released = pyqtSignal()
    nudged = pyqtSignal(int, int)
    delete = pyqtSignal()
    bg_dragged = pyqtSignal(int, int)  # glisser sur une zone vide : déplace le fond
    wheel = pyqtSignal(int)            # crans de molette

    def __init__(self, size=420, face=480, parent=None):
        super().__init__(parent)
        self.k = face / size
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.hit = lambda x, y: None
        self._press = None

    def _face(self, ev):
        p = ev.position()
        return p.x() * self.k, p.y() * self.k

    def mousePressEvent(self, ev):
        self.setFocus()
        if ev.button() != Qt.MouseButton.LeftButton:
            return
        x, y = self._face(ev)
        cid = self.hit(x, y)
        self.picked.emit(cid)
        self._press = (x, y) if cid else None
        self._bg = None if cid else (x, y)
        self.setCursor(Qt.CursorShape.ClosedHandCursor if cid else Qt.CursorShape.SizeAllCursor)

    def mouseMoveEvent(self, ev):
        x, y = self._face(ev)
        if self._press and ev.buttons() & Qt.MouseButton.LeftButton:
            self.dragged.emit(round(x - self._press[0]), round(y - self._press[1]))
        elif getattr(self, "_bg", None) and ev.buttons() & Qt.MouseButton.LeftButton:
            self.bg_dragged.emit(round(x - self._bg[0]), round(y - self._bg[1]))
        else:
            self.setCursor(Qt.CursorShape.OpenHandCursor if self.hit(x, y) else Qt.CursorShape.ArrowCursor)

    def mouseReleaseEvent(self, ev):
        if self._press or getattr(self, "_bg", None):
            self._press = None
            self._bg = None
            self.released.emit()
        self.setCursor(Qt.CursorShape.ArrowCursor)

    def wheelEvent(self, ev):
        steps = round(ev.angleDelta().y() / 120)
        if steps:
            self.wheel.emit(steps)

    def keyPressEvent(self, ev):
        step = 10 if ev.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
        moves = {Qt.Key.Key_Left: (-step, 0), Qt.Key.Key_Right: (step, 0),
                 Qt.Key.Key_Up: (0, -step), Qt.Key.Key_Down: (0, step)}
        if ev.key() in moves:
            self.nudged.emit(*moves[ev.key()])
        elif ev.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete.emit()
        else:
            super().keyPressEvent(ev)


class Section(QWidget):
    """Bloc titré de la colonne de réglages."""

    def __init__(self, title, hint=None, parent=None):
        super().__init__(parent)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 8, 0, 8)
        self.lay.setSpacing(6)
        t = QLabel(title)
        t.setObjectName("sectionTitle")
        self.lay.addWidget(t)
        if hint:
            h = QLabel(hint)
            h.setObjectName("hint")
            h.setWordWrap(True)
            self.lay.addWidget(h)

    def add(self, w):
        self.lay.addWidget(w)
        return w


STYLE = """
QWidget { background:#17181c; color:#e8e8ec; font-size:10pt; }
QLabel#title { font-size:17pt; font-weight:600; }
QLabel#sectionTitle { font-size:11.5pt; font-weight:600; color:#ffb84d; }
QLabel#hint { color:#9a9aa6; }
QPushButton { background:#2a2b32; border:1px solid #3a3b44; border-radius:6px; padding:6px 12px; }
QPushButton:hover { background:#34353e; }
QPushButton:checked { background:#4a3a20; border-color:#ffb84d; }
QPushButton#primary { background:#ff9f1a; color:#111; font-weight:600; border:none; }
QPushButton#primary:hover { background:#ffb84d; }
QPushButton#chip { padding:2px 8px; border-radius:11px; }
QListWidget { background:#1e1f25; border:1px solid #2c2d35; border-radius:8px; }
QListWidget::item:selected { background:#4a3a20; border-radius:6px; color:#fff; }
QListWidget::item:hover { background:#2a2b32; border-radius:6px; }
QLineEdit, QComboBox { background:#22232a; border:1px solid #3a3b44; border-radius:6px; padding:5px; }
QTabWidget::pane { border:none; }
QTabBar::tab { background:#22232a; padding:8px 18px; border-top-left-radius:6px; border-top-right-radius:6px; margin-right:2px; }
QTabBar::tab:selected { background:#2f3038; color:#ffb84d; }
QScrollArea { border:none; }
QCheckBox, QRadioButton { spacing:6px; }
QCheckBox::indicator, QRadioButton::indicator { width:15px; height:15px; border:2px solid #6a6b76; background:#22232a; }
QCheckBox::indicator { border-radius:4px; }
QRadioButton::indicator { border-radius:9px; }
QCheckBox::indicator:checked, QRadioButton::indicator:checked { background:#ffb84d; border-color:#ffb84d; }
QSlider::groove:horizontal { height:4px; background:#3a3b44; border-radius:2px; }
QSlider::handle:horizontal { background:#ffb84d; width:14px; margin:-6px 0; border-radius:7px; }
QProgressBar { border:1px solid #3a3b44; border-radius:6px; text-align:center; }
QProgressBar::chunk { background:#ff9f1a; border-radius:6px; }
"""
