"""
HyperOS-wcreator - analyse d'un cadran compilé (.face) et des images d'un projet.

Sans dépendance Qt :
  - lecture et contrôle de l'en-tête (signature, identifiant, nom, miniature) ;
  - décodage de la miniature réellement enregistrée (RLE 32 bits des montres
    Xiaomi récentes, format rétro-analysé sur les fichiers du compilateur
    EasyFace v4.51) ;
  - estimation du poids des images une fois compressées ;
  - réglages de qualité de la miniature.
"""

import json
import os
import struct
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageFilter

FACE_MAGIC = b"\x5a\xa5"

# Au-delà de ce poids, la miniature est signalée. Les cadrans officiels Xiaomi
# pour la Watch S5 ont des miniatures d'environ 160 à 170 Ko.
PREVIEW_WARN_BYTES = 200 * 1024
PREVIEW_RLE_MAGIC = b"\xe0\x21\xa5\x5a"

# Qualité de la miniature : (filtre médian, nombre de couleurs) ; None = intacte
PREVIEW_QUALITY = {
    "maximale": None,
    "equilibree": (3, 96),
    "legere": (5, 48),
}
PREVIEW_QUALITY_LABELS = {
    "maximale": "Maximale (image intacte, fichier plus lourd)",
    "equilibree": "Équilibrée (environ 2 fois plus légère, recommandé)",
    "legere": "Légère (environ 2,5 fois plus légère, couleurs réduites)",
}


def reduce_for_rle(img: Image.Image, quality: str) -> Image.Image:
    """Lisse et réduit les couleurs pour allonger les séries de pixels identiques."""
    preset = PREVIEW_QUALITY.get(quality)
    if not preset:
        return img
    median, colors = preset
    rgba = img.convert("RGBA")
    alpha = rgba.getchannel("A")
    rgb = rgba.convert("RGB").filter(ImageFilter.MedianFilter(median))
    rgb = rgb.quantize(colors, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE).convert("RGB")
    out = rgb.convert("RGBA")
    out.putalpha(alpha)
    return out


def estimate_rle_size(img: Image.Image) -> int:
    """Estimation du poids compressé (séries de pixels identiques, 4 octets par pixel)."""
    a = np.asarray(img.convert("RGBA"), dtype=np.uint8).reshape(-1, 4).view(np.uint32).ravel()
    if a.size == 0:
        return 0
    change = np.empty(a.size, dtype=bool)
    change[0] = True
    change[1:] = a[1:] != a[:-1]
    starts = np.flatnonzero(change)
    lengths = np.diff(np.append(starts, a.size))
    runs = lengths[lengths >= 2]
    singles = int((lengths == 1).sum())
    run_bytes = int((np.ceil(runs / 127) * 5).sum())
    single_bytes = singles * 4 + int(np.ceil(singles / 127))
    return 8 + run_bytes + single_bytes


@dataclass
class FaceReport:
    path: str
    size: int = 0
    ok: bool = True
    face_id: str = ""
    name: str = ""
    preview_size: tuple = (0, 0)
    preview_bytes: int = 0
    preview_image: Image.Image = None
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


def decode_preview(data: bytes, offset: int):
    """Décode la miniature. Renvoie (image ou None, largeur, hauteur, octets)."""
    kind = data[offset:offset + 4]
    w, h = struct.unpack_from("<HH", data, offset + 4)
    length = struct.unpack_from("<I", data, offset + 8)[0]
    blob = data[offset + 12:offset + 12 + length]
    if kind != b"\x00\x04\x00\x00" or blob[:4] != PREVIEW_RLE_MAGIC:
        return None, w, h, length  # autre format : taille connue, image non décodée

    i, px, total = 8, bytearray(), w * h * 4
    while i < len(blob) and len(px) < total:
        b = blob[i]
        i += 1
        if b & 0x80:
            n = (b & 0x7F) * 4
            px += blob[i:i + n]
            i += n
        else:
            px += blob[i:i + 4] * b
            i += 4
    if len(px) != total:
        return None, w, h, length
    return Image.frombytes("RGBA", (w, h), bytes(px), "raw", "BGRA"), w, h, length


def check_face(path: str, expected_id: str = None, expected_preview=None, quality: str = None) -> FaceReport:
    r = FaceReport(path=path)
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as e:
        r.ok = False
        r.errors.append(f"Fichier illisible : {e}")
        return r

    r.size = len(data)
    if data[:2] != FACE_MAGIC:
        r.ok = False
        r.errors.append("Signature invalide (attendu 5A A5) : ce n'est pas un cadran Xiaomi valide.")
        return r

    r.face_id = data[0x28:0x38].split(b"\0")[0].decode("ascii", "replace")
    r.name = data[0x68:0xA8].split(b"\0")[0].decode("utf-8", "replace")

    # Gadgetbridge exige un identifiant entièrement numérique ; nos projets en
    # utilisent 9 chiffres, les cadrans officiels Xiaomi 12.
    if not (r.face_id.isdigit() and 1 <= len(r.face_id) <= 12):
        r.ok = False
        r.errors.append(f"Identifiant invalide « {r.face_id} » (uniquement des chiffres, 12 au maximum).")
    elif r.face_id == "167210065":
        r.warnings.append("Identifiant par défaut de Mi Create : il risque d'entrer en conflit avec d'autres cadrans.")
    if expected_id and r.face_id != expected_id:
        r.warnings.append(f"Identifiant {r.face_id} différent de celui du projet ({expected_id}).")
    if not r.name:
        r.warnings.append("Nom du cadran vide.")

    try:
        offset = struct.unpack_from("<I", data, 0x20)[0]
        img, w, h, length = decode_preview(data, offset)
        r.preview_size, r.preview_bytes, r.preview_image = (w, h), length, img
        if expected_preview and tuple(expected_preview) != (w, h):
            r.ok = False
            r.errors.append(f"Miniature {w}×{h}, attendu {expected_preview[0]}×{expected_preview[1]}.")
    except Exception as e:  # noqa: BLE001
        r.warnings.append(f"Miniature illisible : {e}")

    if r.preview_bytes > PREVIEW_WARN_BYTES:
        msg = (f"Miniature lourde ({format_size(r.preview_bytes)}, contre environ 170 Ko "
               "pour les cadrans officiels Xiaomi)")
        if quality == "maximale":
            msg += " : choisissez la qualité « Équilibrée » dans le menu Fichier pour l'alléger."
        elif quality == "equilibree":
            msg += " : la qualité « Légère » l'allégerait encore, au prix de couleurs réduites."
        else:
            msg += " : c'est souvent dû à une photo ou à des dégradés en fond."
        r.warnings.append(msg)
    return r


def heaviest_images(image_folder: str, used=None, limit=3, skip=("hwc_preview.png",)):
    """Images du projet classées par poids compressé estimé (les plus lourdes d'abord)."""
    out = []
    for name in os.listdir(image_folder):
        if name in skip or not name.lower().endswith(".png"):
            continue
        if used is not None and name not in used:
            continue
        try:
            with Image.open(os.path.join(image_folder, name)) as im:
                out.append((estimate_rle_size(im), name, im.size))
        except Exception:  # noqa: BLE001
            continue
    out.sort(reverse=True)
    return out[:limit]


def format_size(n: int) -> str:
    if n >= 1024 * 1024:
        return f"{n / 1024 / 1024:.2f} Mo".replace(".", ",")
    return f"{n / 1024:.0f} Ko"
