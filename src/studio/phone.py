"""
HyperOS-wcreator - accès aux cadrans du téléphone et envoi vers la montre.

Deux cas :
  * un dossier ordinaire (lettre de lecteur, dossier copié…) : lecture directe ;
  * un téléphone branché en USB (MTP) : Windows ne lui donne pas de lettre de
    lecteur, on passe donc par l'Explorateur (objets Shell.Application), comme
    un copier-coller fait à la main. Les resource.bin trouvés sont copiés dans
    un cache local ; ils ne sont recopiés que s'ils ont changé.

Le chemin mémorisé d'un dossier MTP est son « chemin d'analyse » Shell
(::{…}\\\\?\\usb#…), que Windows sait rouvrir tant que le téléphone est branché
et déverrouillé en mode « Transfert de fichiers ».
"""

import hashlib
import json
import os
import shutil
import sys
import time

from studio.paths import cache_dir

IS_WINDOWS = sys.platform == "win32"
MAX_DEPTH = 6
# options de CopyHere : pas de barre de progression (4), oui à tout (16),
# pas de confirmation de création de dossier (512), pas d'erreur affichée (1024)
COPY_FLAGS = 4 | 16 | 512 | 1024


class PhoneError(Exception):
    pass


def is_shell_path(path):
    return bool(path) and not os.path.isdir(path)


# ------------------------------------------------------------- Shell (MTP)

def _shell():
    if not IS_WINDOWS:
        raise PhoneError("L'accès au téléphone en USB n'existe que sous Windows.")
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    return win32com.client.Dispatch("Shell.Application")


def browse_shell_folder(title, hwnd=0):
    """
    Fenêtre « Rechercher un dossier » de Windows, qui montre aussi les
    téléphones branchés en USB. Renvoie (chemin mémorisable, libellé lisible) ou None.
    """
    shell = _shell()
    # 0x40 : nouvelle présentation ; 0x200 : pas de bouton « Nouveau dossier »
    folder = shell.BrowseForFolder(hwnd, title, 0x40 | 0x200, 17)   # 17 = Ce PC
    if folder is None:
        return None
    return folder.Self.Path, readable_name(folder)


def readable_name(folder):
    parts = []
    f = folder
    for _ in range(12):
        if f is None:
            break
        try:
            parts.append(f.Title)
            f = f.ParentFolder
        except Exception:
            break
    parts = [p for p in reversed(parts) if p and p != "Bureau" and p != "Desktop"]
    return " › ".join(parts)


def _item_name(item):
    try:
        n = item.ExtendedProperty("System.FileName")
        if n:
            return str(n)
    except Exception:
        pass
    return str(item.Name)


def subfolder(item):
    """
    Dossier Shell d'un élément, ou None si c'est un fichier. On ne se fie pas
    seulement à IsFolder : sur un téléphone (MTP), la mémoire interne et
    certains dossiers ne sont pas marqués comme tels mais restent ouvrables.
    """
    def flag(name):
        try:
            return bool(getattr(item, name))
        except Exception:  # noqa: BLE001
            return False
    name = _item_name(item)
    if name.lower().endswith((".zip", ".cab", ".7z", ".rar")):
        return None                         # l'Explorateur présente les archives comme des dossiers
    try:
        size = int(item.Size or 0)
    except Exception:  # noqa: BLE001
        size = 0
    if not (flag("IsFolder") or flag("IsBrowsable")) and size > 0:
        return None                         # un fichier (les dossiers ont une taille nulle)
    try:
        sub = item.GetFolder
    except Exception:  # noqa: BLE001 - c'était un fichier
        return None
    return sub if sub is not None else None


def _wait_file(path, size=None, timeout=120):
    t0 = time.time()
    last = -1
    while time.time() - t0 < timeout:
        if os.path.exists(path):
            cur = os.path.getsize(path)
            if (size and cur == size) or (not size and cur == last and cur > 0):
                return True
            last = cur
        time.sleep(0.25)
    return False


def _scan_shell(path, progress, cancelled):
    shell = _shell()
    root = shell.NameSpace(path)
    if root is None:
        raise PhoneError("Le dossier du téléphone est introuvable. Vérifiez que le téléphone est branché, "
                         "déverrouillé et en mode « Transfert de fichiers ».")
    found = []

    def walk(folder, rel, depth):
        if cancelled():
            return
        for item in folder.Items():
            if cancelled():
                return
            name = _item_name(item)
            if name.lower() in ("resource.bin", "resource"):
                found.append((item, folder, rel))
                continue
            if depth < MAX_DEPTH and not name.startswith("."):
                sub = subfolder(item)
                if sub is not None:
                    progress(f"Recherche… {'/'.join(rel + [name])}")
                    walk(sub, rel + [name], depth + 1)

    walk(root, [], 0)
    index_path = os.path.join(cache_dir(), "index.json")
    try:
        with open(index_path, encoding="utf-8") as f:
            index = json.load(f)
    except Exception:
        index = {}
    out = []
    for n, (item, folder, rel) in enumerate(found, 1):
        if cancelled():
            break
        key = "/".join(rel) or "racine"
        dest_dir = os.path.join(cache_dir(), hashlib.sha1(f"{path}|{key}".encode()).hexdigest()[:16])
        dest = os.path.join(dest_dir, "resource.bin")
        size = int(item.Size or 0)
        stamp = f"{item.ModifyDate}|{size}"
        if not (index.get(dest) == stamp and os.path.exists(dest) and os.path.getsize(dest) == size):
            progress(f"Copie du cadran {n}/{len(found)}…")
            os.makedirs(dest_dir, exist_ok=True)
            if os.path.exists(dest):
                os.remove(dest)
            shell.NameSpace(dest_dir).CopyHere(item, COPY_FLAGS)
            got = os.path.join(dest_dir, _item_name(item))
            if not _wait_file(got, size):
                continue
            if got != dest:
                os.replace(got, dest)
            index[dest] = stamp
        out.append((dest, key))
    with open(index_path, "w", encoding="utf-8") as f:
        json.dump(index, f)
    return out


# ------------------------------------------------------------- dossier ordinaire

def _scan_dir(path, progress, cancelled):
    out = []
    base = os.path.abspath(path)
    for root, dirs, files in os.walk(base):
        if cancelled():
            break
        depth = os.path.relpath(root, base).count(os.sep)
        if depth >= MAX_DEPTH:
            dirs[:] = []
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        progress(f"Recherche… {os.path.relpath(root, base)}")
        for fn in files:
            if fn.lower() == "resource.bin":
                out.append((os.path.join(root, fn), os.path.relpath(root, base).replace(os.sep, "/")))
    return out


# ------------------------------------------------------------- interface commune

def scan(path, progress=lambda msg: None, cancelled=lambda: False):
    """Liste [(chemin local du resource.bin, emplacement relatif sur le téléphone)]."""
    if not path:
        raise PhoneError("Aucun dossier de cadrans n'est choisi : ouvrez les Paramètres.")
    if os.path.isdir(path):
        return _scan_dir(path, progress, cancelled)
    return _scan_shell(path, progress, cancelled)


def send(local_file, dest):
    """Copie un fichier vers le dossier d'envoi (dossier ordinaire ou dossier du téléphone)."""
    if not dest:
        raise PhoneError("Aucun dossier d'envoi n'est choisi : ouvrez les Paramètres.")
    name = os.path.basename(local_file)
    if os.path.isdir(dest):
        shutil.copyfile(local_file, os.path.join(dest, name))
        return
    shell = _shell()
    folder = shell.NameSpace(dest)
    if folder is None:
        raise PhoneError("Le dossier d'envoi du téléphone est introuvable. Vérifiez que le téléphone est "
                         "branché, déverrouillé et en mode « Transfert de fichiers ».")
    size = os.path.getsize(local_file)
    folder.CopyHere(os.path.abspath(local_file), COPY_FLAGS)
    t0 = time.time()
    while time.time() - t0 < 120:                    # la copie Shell est asynchrone
        for item in folder.Items():
            if _item_name(item) == name and int(item.Size or 0) == size:
                return
        time.sleep(0.5)
    raise PhoneError("La copie vers le téléphone n'a pas pu être vérifiée (délai dépassé).")


def clear_cache():
    shutil.rmtree(cache_dir(), ignore_errors=True)
    cache_dir()
