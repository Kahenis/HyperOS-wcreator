"""
HyperOS-wcreator - accès aux cadrans du téléphone et envoi vers la montre.

Deux cas :
  * un dossier ordinaire (C:\\…, D:\\…) : lecture et copie directes ;
  * un téléphone branché en USB (MTP) : Windows ne lui donne pas de lettre de
    lecteur. On mémorise alors le chemin tel que l'Explorateur l'affiche,
    « Ce PC\\HONOR Magic V2\\Mémoire de stockage interne\\Android\\… », et on
    retrouve le dossier en suivant ces noms un par un depuis « Ce PC »
    (éléments Shell IShellItem). Les fichiers sont lus par flux, l'envoi se
    fait par IFileOperation : tout est synchrone et marche en tâche de fond.

Chaque lecture écrit un journal (lecture.log) : ce qui a été vu, et l'erreur
complète en cas d'échec.
"""

import hashlib
import os
import re
import shutil
import sys
import traceback

from studio.paths import cache_dir, config_dir

IS_WINDOWS = sys.platform == "win32"
MAX_DEPTH = 6
THIS_PC = "::{20D04FE0-3AEA-1069-A2D8-08002B30309D}"
ROOT_NAMES = {"ce pc", "this pc", "ordinateur", "poste de travail", "computer", "my computer"}
SIGNATURE = b"\x5a\xa5\x34\x12"


class PhoneError(Exception):
    pass


def log_path():
    return os.path.join(config_dir(), "lecture.log")


# ------------------------------------------------------------- chemins lisibles

def split_path(path):
    """« Ce PC\\HONOR\\Mémoire › Android/data » -> ["HONOR", "Mémoire", "Android", "data"]."""
    parts = [p.strip() for p in re.split(r"[\\/›]+", path or "") if p.strip()]
    if parts and parts[0].lower() in ROOT_NAMES:
        parts = parts[1:]
    return parts


def is_device_path(path):
    """Vrai pour un chemin « Ce PC\\téléphone\\… », faux pour un dossier ordinaire."""
    return bool(path) and not os.path.isdir(path) and not re.match(r"^([A-Za-z]:[\\/]|\\\\)", path)


def normalize(path):
    """Forme affichée et mémorisée d'un chemin : « Ce PC\\…\\… » ou chemin Windows ordinaire."""
    path = (path or "").strip().strip('"')
    if not path or not is_device_path(path):
        return path
    return "\\".join(["Ce PC"] + split_path(path))


# ------------------------------------------------------------- éléments Shell

class Shell:
    """Petite couche sur IShellItem (remplaçable dans les tests)."""

    def __init__(self):
        if not IS_WINDOWS:
            raise PhoneError("L'accès au téléphone en USB n'existe que sous Windows.")
        import pythoncom
        from win32com.shell import shell, shellcon
        pythoncom.CoInitialize()
        self.pythoncom, self.shell, self.con = pythoncom, shell, shellcon

    def root(self):
        return self.shell.SHCreateItemFromParsingName(THIS_PC, None, self.shell.IID_IShellItem)

    def names(self, item):
        out = []
        for sigdn in (self.con.SIGDN_NORMALDISPLAY, self.con.SIGDN_PARENTRELATIVEEDITING,
                      getattr(self.con, "SIGDN_PARENTRELATIVE", 0x80080001)):
            try:
                n = str(item.GetDisplayName(sigdn))
            except Exception:  # noqa: BLE001
                continue
            if n and n not in out:
                out.append(n)
        return out or ["?"]

    def children(self, item):
        enum = item.BindToHandler(None, self.shell.BHID_EnumItems, self.shell.IID_IEnumShellItems)
        out = []
        while True:
            got = enum.Next(64)
            if not got:
                break
            out.extend(got)
        return out

    def is_folder(self, item):
        try:
            return bool(item.GetAttributes(self.con.SFGAO_FOLDER) & self.con.SFGAO_FOLDER)
        except Exception:  # noqa: BLE001
            return False

    def read(self, item):
        stream = item.BindToHandler(None, self.shell.BHID_Stream, self.pythoncom.IID_IStream)
        chunks = []
        while True:
            part = stream.Read(1 << 20)
            if not part:
                break
            chunks.append(bytes(part))
        return b"".join(chunks)

    def copy_into(self, local_file, folder_item, name):
        src = self.shell.SHCreateItemFromParsingName(os.path.abspath(local_file), None, self.shell.IID_IShellItem)
        op = self.pythoncom.CoCreateInstance(self.shell.CLSID_FileOperation, None, self.pythoncom.CLSCTX_ALL,
                                             self.shell.IID_IFileOperation)
        op.SetOperationFlags(self.con.FOF_NOCONFIRMATION | self.con.FOF_SILENT | self.con.FOF_NOERRORUI)
        op.CopyItem(src, folder_item, name, None)
        op.PerformOperations()
        if op.GetAnyOperationsAborted():
            raise PhoneError("La copie vers le téléphone a été interrompue.")


def resolve(sh, path):
    """Suit le chemin lisible nom par nom depuis « Ce PC » ; message précis si une étape manque."""
    item = sh.root()
    where = "Ce PC"
    for part in split_path(path):
        try:
            kids = sh.children(item)
        except Exception as e:  # noqa: BLE001
            raise PhoneError(f"Impossible d'ouvrir « {where} » ({e}). Le téléphone est-il déverrouillé, "
                             "en mode « Transfert de fichiers » ?")
        match, seen = None, []
        for child in kids:
            names = sh.names(child)
            seen.append(names[0])
            if any(n.casefold() == part.casefold() for n in names):
                match = child
                break
        if match is None:
            listing = ", ".join(sorted(seen)[:12]) or "rien (téléphone verrouillé ?)"
            raise PhoneError(f"« {part} » introuvable dans « {where} ». Contenu : {listing}"
                             + ("…" if len(seen) > 12 else ""))
        item, where = match, part
    return item


# ------------------------------------------------------------- lecture

def _is_resource(names):
    return any(n.lower() in ("resource.bin", "resource") for n in names)


def _walk_device(sh, item, log, stats, found, progress, cancelled, rel=(), depth=0):
    if cancelled():
        return
    stats["dossiers"] += 1
    try:
        kids = sh.children(item)
    except Exception as e:  # noqa: BLE001
        log.append(f"{'  ' * depth}(illisible : {e})")
        return
    for child in kids:
        if cancelled():
            return
        names = sh.names(child)
        folder = sh.is_folder(child) and not names[0].lower().endswith((".zip", ".7z", ".rar"))
        log.append(f"{'  ' * depth}{'[dossier] ' if folder else ''}{' | '.join(names)}")
        if not folder:
            stats["fichiers"] += 1
            if _is_resource(names):
                found.append((child, "/".join(rel) or "racine"))
        elif depth < MAX_DEPTH and not names[0].startswith("."):
            progress(f"Recherche… {'/'.join(rel + (names[0],))}")
            _walk_device(sh, child, log, stats, found, progress, cancelled, rel + (names[0],), depth + 1)


def _cache_file(path, key):
    d = os.path.join(cache_dir(), hashlib.sha1(f"{path}|{key}".encode()).hexdigest()[:16])
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "resource.bin")


def scan(path, progress=lambda msg: None, cancelled=lambda: False, read=True, shell_factory=None):
    """
    Liste [(chemin local du resource.bin, emplacement relatif)] ; avec read=False,
    se contente de trouver les cadrans (bouton « Vérifier »).
    """
    if not path:
        raise PhoneError("Aucun dossier de cadrans n'est choisi : ouvrez les Paramètres.")
    log = [f"Dossier : {path}"]
    stats = {"dossiers": 0, "fichiers": 0}
    out = []
    try:
        if not is_device_path(path):
            if not os.path.isdir(path):
                raise PhoneError(f"Le dossier « {path} » n'existe pas.")
            base = os.path.abspath(path)
            for root, dirs, files in os.walk(base):
                if cancelled():
                    break
                depth = os.path.relpath(root, base).count(os.sep)
                dirs[:] = [d for d in dirs if not d.startswith(".")] if depth < MAX_DEPTH else []
                stats["dossiers"] += 1
                stats["fichiers"] += len(files)
                progress(f"Recherche… {os.path.relpath(root, base)}")
                for fn in files:
                    log.append(os.path.join(os.path.relpath(root, base), fn))
                    if fn.lower() == "resource.bin":
                        out.append((os.path.join(root, fn), os.path.relpath(root, base).replace(os.sep, "/")))
            log.append(f"\n{stats['dossiers']} dossier(s), {stats['fichiers']} fichier(s), {len(out)} resource.bin")
            if not out:
                raise PhoneError(f"Aucun cadran trouvé ({stats['dossiers']} dossier(s) et {stats['fichiers']} "
                                 "fichier(s) parcourus). Détail dans le journal.")
            return out
        sh = (shell_factory or Shell)()
        progress("Ouverture du dossier du téléphone…")
        start = resolve(sh, path)
        found = []
        _walk_device(sh, start, log, stats, found, progress, cancelled)
        log.append(f"\n{stats['dossiers']} dossier(s), {stats['fichiers']} fichier(s), {len(found)} resource.bin")
        if not found:
            raise PhoneError(f"Aucun cadran trouvé ({stats['dossiers']} dossier(s) et {stats['fichiers']} "
                             "fichier(s) parcourus). Détail dans le journal.")
        if not read:
            return [(None, key) for _, key in found]
        for n, (item, key) in enumerate(found, 1):
            if cancelled():
                break
            progress(f"Lecture du cadran {n}/{len(found)}…")
            try:
                data = sh.read(item)
            except Exception as e:  # noqa: BLE001
                log.append(f"!! lecture impossible de {key}/resource.bin : {e}")
                continue
            if data[:4] != SIGNATURE:
                log.append(f"!! {key}/resource.bin ignoré (pas un cadran, {len(data)} octets)")
                continue
            dest = _cache_file(path, key)
            with open(dest, "wb") as f:
                f.write(data)
            out.append((dest, key))
        log.append(f"{len(out)} cadran(s) lu(s)")
        if not out:
            raise PhoneError("Les cadrans ont été trouvés mais n'ont pas pu être lus. Détail dans le journal.")
        return out
    except PhoneError as e:
        log.append(f"\nÉCHEC : {e}")
        raise
    except Exception as e:  # noqa: BLE001
        log.append("\nERREUR :\n" + traceback.format_exc())
        raise PhoneError(f"Erreur pendant la lecture : {e} (détail dans le journal)")
    finally:
        try:
            with open(log_path(), "w", encoding="utf-8") as f:
                f.write("\n".join(log[:20000]))
        except OSError:
            pass


def check_send_dir(dest, shell_factory=None):
    """Vérifie que le dossier d'envoi est accessible ; renvoie un message."""
    if not dest:
        raise PhoneError("Aucun dossier d'envoi n'est choisi.")
    if not is_device_path(dest):
        if not os.path.isdir(dest):
            raise PhoneError(f"Le dossier « {dest} » n'existe pas.")
        return "dossier accessible"
    resolve((shell_factory or Shell)(), dest)
    return "dossier accessible sur le téléphone"


def send(local_file, dest, shell_factory=None):
    """Copie un fichier vers le dossier d'envoi (dossier ordinaire ou dossier du téléphone)."""
    if not dest:
        raise PhoneError("Aucun dossier d'envoi n'est choisi : ouvrez les Paramètres.")
    name = os.path.basename(local_file)
    if not is_device_path(dest):
        shutil.copyfile(local_file, os.path.join(dest, name))
        return
    sh = (shell_factory or Shell)()
    sh.copy_into(local_file, resolve(sh, dest), name)


def clear_cache():
    shutil.rmtree(cache_dir(), ignore_errors=True)
    cache_dir()


def subfolder(item):
    """(Sélecteur de dossier) dossier Shell.Application d'un élément, ou None si c'est un fichier."""
    def flag(name):
        try:
            return bool(getattr(item, name))
        except Exception:  # noqa: BLE001
            return False
    try:
        name = str(item.Name)
    except Exception:  # noqa: BLE001
        name = ""
    if name.lower().endswith((".zip", ".cab", ".7z", ".rar")):
        return None
    try:
        size = int(item.Size or 0)
    except Exception:  # noqa: BLE001
        size = 0
    if not (flag("IsFolder") or flag("IsBrowsable")) and size > 0:
        return None
    try:
        return item.GetFolder
    except Exception:  # noqa: BLE001
        return None
