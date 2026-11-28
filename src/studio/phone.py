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
    """
    Lecture du téléphone avec les éléments Shell (IShellItem) : énumération
    des dossiers et lecture directe des fichiers par flux, sans copier-coller
    de l'Explorateur (qui ne fonctionne pas hors du fil principal).
    Un journal de ce qui a été vu est écrit dans lecture.log.
    """
    import pythoncom
    from win32com.shell import shell, shellcon
    pythoncom.CoInitialize()
    log = []
    stats = {"dossiers": 0, "fichiers": 0}
    try:
        root = shell.SHCreateItemFromParsingName(path, None, shell.IID_IShellItem)
    except Exception as e:  # noqa: BLE001
        raise PhoneError("Le dossier du téléphone est introuvable. Vérifiez que le téléphone est branché, "
                         f"déverrouillé et en mode « Transfert de fichiers ». ({e})")

    def names(item):
        out = []
        for sigdn in (shellcon.SIGDN_NORMALDISPLAY, shellcon.SIGDN_PARENTRELATIVEEDITING,
                      getattr(shellcon, "SIGDN_PARENTRELATIVE", 0x80080001)):
            try:
                n = str(item.GetDisplayName(sigdn))
            except Exception:  # noqa: BLE001
                continue
            if n and n not in out:
                out.append(n)
        return out or ["?"]

    def children(item):
        enum = item.BindToHandler(None, shell.BHID_EnumItems, shell.IID_IEnumShellItems)
        while True:
            got = enum.Next(64)
            if not got:
                break
            yield from got

    found = []

    def walk(item, rel, depth):
        if cancelled():
            return
        stats["dossiers"] += 1
        try:
            kids = list(children(item))
        except Exception as e:  # noqa: BLE001
            log.append(f"{'/'.join(rel) or '(racine)'} : illisible ({e})")
            return
        for child in kids:
            if cancelled():
                return
            ns = names(child)
            try:
                attrs = child.GetAttributes(shellcon.SFGAO_FOLDER | shellcon.SFGAO_STREAM)
            except Exception:  # noqa: BLE001
                attrs = 0
            is_folder = bool(attrs & shellcon.SFGAO_FOLDER) and not ns[0].lower().endswith((".zip", ".7z", ".rar"))
            log.append(f"{'  ' * depth}{'[D] ' if is_folder else ''}{' | '.join(ns)}")
            if not is_folder:
                stats["fichiers"] += 1
                if any(n.lower() in ("resource.bin", "resource") for n in ns):
                    found.append((child, rel))
            elif depth < MAX_DEPTH and not ns[0].startswith("."):
                progress(f"Recherche… {'/'.join(rel + [ns[0]])}")
                walk(child, rel + [ns[0]], depth + 1)

    walk(root, [], 0)
    out = []
    for n, (item, rel) in enumerate(found, 1):
        if cancelled():
            break
        progress(f"Lecture du cadran {n}/{len(found)}…")
        key = "/".join(rel) or "racine"
        dest_dir = os.path.join(cache_dir(), hashlib.sha1(f"{path}|{key}".encode()).hexdigest()[:16])
        dest = os.path.join(dest_dir, "resource.bin")
        try:
            stream = item.BindToHandler(None, shell.BHID_Stream, pythoncom.IID_IStream)
            chunks = []
            while True:
                part = stream.Read(1 << 20)
                if not part:
                    break
                chunks.append(bytes(part))
            data = b"".join(chunks)
        except Exception as e:  # noqa: BLE001
            log.append(f"!! lecture impossible de {key}/resource.bin : {e}")
            continue
        if len(data) < 64 or data[:4] != b"\x5a\xa5\x34\x12":
            log.append(f"!! {key}/resource.bin ignoré (pas un cadran, {len(data)} octets)")
            continue
        os.makedirs(dest_dir, exist_ok=True)
        with open(dest, "wb") as f:
            f.write(data)
        out.append((dest, key))
    _write_log(path, log, stats, len(found), len(out))
    if not out:
        raise PhoneError(f"Aucun cadran trouvé ({stats['dossiers']} dossier(s) et {stats['fichiers']} fichier(s) "
                         f"parcourus). Détail dans {log_path()}")
    return out


def log_path():
    from studio.paths import config_dir
    return os.path.join(config_dir(), "lecture.log")


def _write_log(path, log, stats, found, read):
    try:
        with open(log_path(), "w", encoding="utf-8") as f:
            f.write(f"Dossier : {path}\n{stats['dossiers']} dossier(s), {stats['fichiers']} fichier(s), "
                    f"{found} resource.bin trouvé(s), {read} lu(s)\n\n")
            f.write("\n".join(log[:5000]))
    except OSError:
        pass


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
    import pythoncom
    from win32com.shell import shell, shellcon
    pythoncom.CoInitialize()
    try:
        dst = shell.SHCreateItemFromParsingName(dest, None, shell.IID_IShellItem)
    except Exception as e:  # noqa: BLE001
        raise PhoneError("Le dossier d'envoi du téléphone est introuvable. Vérifiez que le téléphone est "
                         f"branché, déverrouillé et en mode « Transfert de fichiers ». ({e})")
    src = shell.SHCreateItemFromParsingName(os.path.abspath(local_file), None, shell.IID_IShellItem)
    op = pythoncom.CoCreateInstance(shell.CLSID_FileOperation, None, pythoncom.CLSCTX_ALL, shell.IID_IFileOperation)
    op.SetOperationFlags(shellcon.FOF_NOCONFIRMATION | shellcon.FOF_SILENT | shellcon.FOF_NOERRORUI)
    op.CopyItem(src, dst, name, None)
    op.PerformOperations()
    if op.GetAnyOperationsAborted():
        raise PhoneError("La copie vers le téléphone a été interrompue.")


def clear_cache():
    shutil.rmtree(cache_dir(), ignore_errors=True)
    cache_dir()
