"""
HyperOS-wcreator - lecture et écriture du fichier com.huawei.watchface.

Structure :
    en-tête 16 octets : u16 1, u16 taille de la description, u32 taille de la
                        table des images, u32 taille des données, u32 0
    description       : suite de messages protobuf, un par élément :
                        {1: élément, 2: nom du cadran, 3: "Unnamed"}
    table des images  : (décalage u32, taille u32) par image, décalages relatifs
                        au début des données
    données           : 55 55 55 55 01 00 00 01, puis les images

Image : u32 0x88882345, u16 largeur, u16 hauteur, puis les pixels BGRA (u32) ;
le mot 0x23456789 annonce une série : couleur u32, nombre u32.
L'image n° 1 est la miniature (250×250 pour un écran 454×454).

Élément {1: type, (type + 2): paramètres} :
    0 image fixe      {1: "nnn", 2: x, 3: y}
    1 aiguille        {1: "nnn", 2: x, 3: y, 4: l, 5: h (carré centré sur le
                       pivot), 6: px, 7: py (pivot dans l'image), 8: angle de
                       départ, 9: angle de fin (float32), 10: donnée}
    3 texte           {1: x, 2: y, 3: l, 4: h, 5-7: r, v, b, 8: donnée,
                       9: 0, 10: alignement (0 gauche, 1 centre, 2 droite),
                       11: style de police, 12: opacité}
    6 images selon    {1: x, 2: y, 3: donnée, 4: 5, 10: {1..15: "nnn" ou ""}}
      une valeur
"""

import struct

import numpy as np
from PIL import Image

MARK = 0x23456789
IMG_MAGIC = 0x88882345
DATA_PREFIX = b"\x55\x55\x55\x55\x01\x00\x00\x01"

# ---------------------------------------------------------------- données
# aiguilles (type 1)
HAND_HOUR, HAND_MINUTE, HAND_SECOND = 150, 153, 154
HAND_HEART, HAND_BATTERY, HAND_STEPS_PCT, HAND_CAL_PCT = 157, 163, 161, 158
# textes en police du système (type 3)
TXT_STEPS, TXT_CALORIES, TXT_HEART, TXT_ACTIVE_MIN, TXT_TEMP = 0, 1, 2, 3, 4
TXT_PRESSURE, TXT_ALTITUDE, TXT_BATTERY, TXT_DAY, TXT_TEMP_MAX, TXT_TEMP_MIN = 7, 8, 9, 17, 20, 21
# images selon une valeur (type 6)
IMG_AMPM, IMG_MONTH, IMG_WEEKDAY, IMG_WEATHER, IMG_BATTERY_LEVEL = 50, 51, 52, 53, 54
IMG_HOUR24_T, IMG_HOUR24_U, IMG_HOUR12_T, IMG_HOUR12_U = 55, 56, 59, 60
IMG_MIN_T, IMG_MIN_U, IMG_SEC_T, IMG_SEC_U, IMG_DAY_T, IMG_DAY_U = 61, 62, 63, 64, 70, 71
IMG_MESSAGE, IMG_TEMP_UNIT = 72, 73
# pas en chiffres-images : 65 unités (à droite) … 69 dizaines de milliers (à gauche)
IMG_STEPS_DIGITS = (69, 68, 67, 66, 65)


# ---------------------------------------------------------------- protobuf

def _varint(v):
    v &= (1 << 64) - 1                       # négatifs : complément à deux sur 64 bits
    out = bytearray()
    while True:
        b = v & 0x7F
        v >>= 7
        if v:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _key(field, wire):
    return _varint((field << 3) | wire)


class F32(float):
    """Nombre à virgule codé sur 32 bits (type protobuf « fixed32 »)."""


def pb(fields):
    """Encode [(champ, valeur)] : int -> varint, F32 -> fixed32, bytes/str -> longueur, list -> message."""
    out = bytearray()
    for field, value in fields:
        if isinstance(value, F32):
            out += _key(field, 5) + struct.pack("<f", value)
            continue
        if isinstance(value, bool):
            value = int(value)
        if isinstance(value, int):
            out += _key(field, 0) + _varint(value)
        else:
            if isinstance(value, str):
                value = value.encode("utf-8")
            elif isinstance(value, list):
                value = pb(value)
            out += _key(field, 2) + _varint(len(value)) + bytes(value)
    return bytes(out)


def _read_varint(b, p):
    r = s = 0
    while True:
        c = b[p]
        p += 1
        r |= (c & 0x7F) << s
        s += 7
        if c < 0x80:
            return r, p


def pb_parse(b):
    out, p = [], 0
    while p < len(b):
        k, p = _read_varint(b, p)
        f, w = k >> 3, k & 7
        if w == 0:
            v, p = _read_varint(b, p)
        elif w == 2:
            n, p = _read_varint(b, p)
            v, p = b[p:p + n], p + n
        elif w == 5:
            v, p = F32(struct.unpack_from("<f", b, p)[0]), p + 4
        elif w == 1:
            v, p = struct.unpack_from("<Q", b, p)[0], p + 8
        else:
            raise ValueError(f"protobuf : type {w} inconnu")
        out.append((f, v))
    return out


# ---------------------------------------------------------------- images

def encode_image(img):
    img = img.convert("RGBA")
    w, h = img.size
    a = np.asarray(img, np.uint8)[..., [2, 1, 0, 3]].copy()
    px = a.reshape(-1, 4).view("<u4").ravel()
    out = [struct.pack("<IHH", IMG_MAGIC, w, h)]
    n = len(px)
    # séries : limites des plages de pixels identiques
    change = np.flatnonzero(np.diff(px)) + 1
    starts = np.concatenate(([0], change))
    ends = np.concatenate((change, [n]))
    words = []
    for s, e in zip(starts.tolist(), ends.tolist()):
        c = int(px[s])
        cnt = e - s
        if cnt >= 4 or c == MARK:
            words += [MARK, c, cnt]
        else:
            words += [c] * cnt
    out.append(np.asarray(words, dtype="<u4").tobytes())
    return b"".join(out)


def decode_image(blob):
    magic, w, h = struct.unpack_from("<IHH", blob, 0)
    words = np.frombuffer(blob[8:8 + (len(blob) - 8) // 4 * 4], dtype="<u4")
    out = np.zeros(w * h, dtype="<u4")
    n = i = 0
    while n < w * h and i < len(words):
        v = words[i]
        if v == MARK:
            c, cnt = int(words[i + 1]), int(words[i + 2])
            out[n:n + cnt] = c
            n += cnt
            i += 3
        else:
            out[n] = v
            n += 1
            i += 1
    a = out.view(np.uint8).reshape(h, w, 4)[..., [2, 1, 0, 3]]
    return Image.fromarray(np.ascontiguousarray(a), "RGBA")


# ---------------------------------------------------------------- fichier

class WatchfaceWriter:
    def __init__(self, name, preview):
        self.name = name
        self.images = []          # Image ; l'image n° 1 est la miniature
        self.elements = []
        self.add_image(preview)

    def add_image(self, img):
        self.images.append(img.convert("RGBA"))
        return "%03d" % len(self.images)

    def image(self, img, x, y):
        self.elements.append([(1, 0), (2, [(1, self.add_image(img)), (2, int(x)), (3, int(y))])])

    def hand(self, img, cx, cy, px, py, code, a0=0.0, a1=360.0):
        """Aiguille qui tourne autour de (cx, cy) ; (px, py) = pivot dans l'image."""
        r = int(round(max(py, img.height - py, px, img.width - px)))
        ref = self.add_image(img)
        self.elements.append([(1, 1), (3, [(1, ref), (2, int(round(cx - r))), (3, int(round(cy - r))),
                                           (4, 2 * r), (5, 2 * r), (6, int(round(px))), (7, int(round(py))),
                                           (8, F32(a0)), (9, F32(a1)), (10, code)])])

    def text(self, x, y, w, h, color, code, align=1, style=139, alpha=255):
        r, g, b = color[:3]
        self.elements.append([(1, 3), (5, [(1, int(x)), (2, int(y)), (3, int(w)), (4, int(h)), (5, r), (6, g),
                                           (7, b), (8, code), (9, 0), (10, align), (11, style), (12, alpha)])])

    def images_by_value(self, x, y, code, frames):
        """frames : jusqu'à 15 images (ou None) ; l'index suit la valeur de la donnée."""
        refs = [self.add_image(f) if f is not None else "" for f in frames][:15]
        refs += [""] * (15 - len(refs))
        self.elements.append([(1, 6), (8, [(1, int(x)), (2, int(y)), (3, code), (4, 5),
                                           (10, [(i + 1, r) for i, r in enumerate(refs)])])])

    def build(self):
        desc = b"".join(pb([(1, el), (2, self.name), (3, "Unnamed")]) for el in self.elements)
        blobs = [encode_image(im) for im in self.images]
        table, data, off = bytearray(), bytearray(DATA_PREFIX), len(DATA_PREFIX)
        for b in blobs:
            table += struct.pack("<II", off, len(b))
            data += b
            off += len(b)
        if len(desc) > 0xFFFF:
            raise ValueError("description du cadran trop longue")
        head = struct.pack("<HHIII", 1, len(desc), len(table), len(data), 0)
        return head + desc + bytes(table) + bytes(data)


def read(data):
    """Lit un com.huawei.watchface : (éléments [(type, {champ: valeur})], images)."""
    _, dl, tl, _rest, _ = struct.unpack_from("<HHIII", data, 0)
    desc = data[16:16 + dl]
    tab = struct.unpack_from(f"<{tl // 4}I", data, 16 + dl)
    base = 16 + dl + tl
    images = [decode_image(data[base + tab[i]: base + tab[i] + tab[i + 1]]) for i in range(0, len(tab), 2)]
    elements = []
    for f, v in pb_parse(desc):
        if f != 1:
            continue
        top = dict(pb_parse(v))
        t = top.get(1, 0)
        body = dict(pb_parse(top.get(t + 2, b"")))
        if t == 6 and 10 in body:
            body[10] = [s.decode() for _f, s in pb_parse(body[10])]
        for k, val in list(body.items()):
            if isinstance(val, bytes):
                body[k] = val.decode("utf-8", "replace")
            elif isinstance(val, int) and not isinstance(val, float) and val >= 1 << 63:
                body[k] = val - (1 << 64)
        elements.append((t, body))
    return elements, images
