"""
HyperOS-wcreator - sélecteur de dossier qui voit le téléphone branché en USB.

La fenêtre « Rechercher un dossier » de Windows refuse les dossiers d'un
téléphone (MTP) : « Le dossier ne peut pas être utilisé ». On parcourt donc
nous-mêmes l'espace de noms de l'Explorateur (Ce PC › téléphone › …) avec les
objets Shell.Application, ceux-là mêmes qui servent ensuite à lire et copier.
"""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QDialog, QDialogButtonBox, QLabel, QLineEdit, QTreeWidget, QTreeWidgetItem,
                             QVBoxLayout)

THIS_PC = 17          # constante Shell « Ce PC » (ssfDRIVES)
PLACEHOLDER = "…"


def _name(item):
    try:
        n = item.ExtendedProperty("System.FileName")
        if n:
            return str(n)
    except Exception:  # noqa: BLE001
        pass
    return str(item.Name)


def readable(folder):
    parts = []
    f = folder
    for _ in range(16):
        if f is None:
            break
        try:
            parts.append(str(f.Title))
            f = f.ParentFolder
        except Exception:  # noqa: BLE001
            break
    parts = [p for p in reversed(parts) if p and p not in ("Bureau", "Desktop")]
    return " › ".join(parts)


class ShellFolderDialog(QDialog):
    def __init__(self, shell, title, hint="", parent=None):
        super().__init__(parent)
        self.shell = shell
        self.result_folder = None
        self.setWindowTitle(title)
        self.resize(620, 560)
        lay = QVBoxLayout(self)
        if hint:
            h = QLabel(hint)
            h.setWordWrap(True)
            h.setObjectName("hint")
            lay.addWidget(h)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.itemExpanded.connect(self._expand)
        self.tree.itemCollapsed.connect(self._collapse)
        self.tree.currentItemChanged.connect(self._selected)
        self.tree.itemDoubleClicked.connect(lambda it, _c: it.setExpanded(not it.isExpanded()))
        lay.addWidget(self.tree, 1)
        self.path = QLineEdit()
        self.path.setReadOnly(True)
        self.path.setPlaceholderText("Aucun dossier sélectionné")
        lay.addWidget(self.path)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText("Choisir ce dossier")
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        self.ok = bb.button(QDialogButtonBox.StandardButton.Ok)
        self.ok.setEnabled(False)
        lay.addWidget(bb)
        root = shell.NameSpace(THIS_PC)
        top = QTreeWidgetItem([str(root.Title) if root is not None else "Ce PC"])
        top.setData(0, Qt.ItemDataRole.UserRole, root)
        self.tree.addTopLevelItem(top)
        self._add_placeholder(top)
        top.setExpanded(True)

    @staticmethod
    def _add_placeholder(node):
        node.addChild(QTreeWidgetItem([PLACEHOLDER]))

    def _expand(self, node):
        if node.childCount() != 1 or node.child(0).text(0) != PLACEHOLDER:
            return
        node.takeChildren()
        folder = node.data(0, Qt.ItemDataRole.UserRole)
        if folder is None:
            return
        self.setCursor(Qt.CursorShape.WaitCursor)
        from studio.phone import subfolder
        subs, errors = [], []
        try:
            try:
                items = list(folder.Items())
            except Exception as e:  # noqa: BLE001
                items, errors = [], [str(e)]
            for item in items:
                try:
                    sub = subfolder(item)
                    name = _name(item)
                except Exception as e:  # noqa: BLE001 - élément inaccessible
                    errors.append(str(e))
                    continue
                if sub is not None:
                    subs.append((name, sub))
            for name, sub in sorted(subs, key=lambda t: t[0].lower()):
                child = QTreeWidgetItem([name])
                child.setData(0, Qt.ItemDataRole.UserRole, sub)
                node.addChild(child)
                self._add_placeholder(child)
            if not subs:
                # on dit ce qui se passe au lieu d'un nœud muet
                msg = ("(vide : déverrouillez le téléphone et choisissez « Transfert de fichiers », puis rouvrez)"
                       if not errors else f"(inaccessible : {errors[0][:120]})")
                info = QTreeWidgetItem([msg])
                info.setFlags(Qt.ItemFlag.NoItemFlags)
                node.addChild(info)
                if not errors and items:
                    node.child(0).setText(0, f"(aucun dossier, {len(items)} fichier(s))")
        finally:
            self.unsetCursor()

    def _collapse(self, node):
        """Un nœud resté vide (téléphone verrouillé…) sera relu à la prochaine ouverture."""
        if node.childCount() == 1 and node.child(0).text(0).startswith("("):
            node.takeChildren()
            self._add_placeholder(node)

    def _selected(self, node, _prev):
        folder = node.data(0, Qt.ItemDataRole.UserRole) if node else None
        self.ok.setEnabled(folder is not None and node.parent() is not None)
        self.path.setText(readable(folder) if folder is not None else "")

    def _accept(self):
        node = self.tree.currentItem()
        folder = node.data(0, Qt.ItemDataRole.UserRole) if node else None
        if folder is None:
            return
        self.result_folder = (str(folder.Self.Path), readable(folder))
        self.accept()


def choose(shell, title, hint="", parent=None):
    """Renvoie (chemin mémorisable, libellé lisible) ou None."""
    if shell is None:
        import pythoncom
        import win32com.client
        pythoncom.CoInitialize()
        shell = win32com.client.Dispatch("Shell.Application")
    dlg = ShellFolderDialog(shell, title, hint, parent)
    return dlg.result_folder if dlg.exec() == QDialog.DialogCode.Accepted else None
