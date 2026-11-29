"""
HyperOS-wcreator - fabrication d'éléments neufs au format Xiaomi (watchOS Vela).

Les formats suivent ceux relevés dans les cadrans officiels (voir FORMAT.md) :
images indexées compressées, listes d'images, aiguille de donnée (32 octets),
nombre en images (20 octets), groupe en ligne centré, disposition (16 octets).
"""

import struct

from xiaomi import image as ximg
from xiaomi import rle

T_LAYOUT, T_IMAGE, T_ARRAY, T_DATA, T_GROUP = 0, 2, 3, 7, 9


def ref(rtype, ident):
    return (rtype << 24) | ident


def image_header(w, h, length=0):
    """En-tête d'image indexée compressée (format des fonds validés sur la montre)."""
    return bytes((0x10, 0x04, 0, 0)) + struct.pack("<HHI", w, h, length)


def image_block(img):
    return ximg.encode(img.convert("RGBA"), image_header(*img.size), resize=True)


def list_header(count, w, h, length=0):
    return bytes((0x10, count, 0x05, 0)) + struct.pack("<HHI", w, h, length)


def list_block(frames):
    w, h = frames[0].size
    blobs = [rle.compress(ximg._raw_of(f.convert("RGBA"), ximg.FORMAT_INDEXED8)) for f in frames]
    data = b"".join(blobs)
    table = b"".join(struct.pack("<I", len(b)) for b in blobs)
    return list_header(len(frames), w, h, len(data)) + table + data


def hand_data(source, img_ref, vstart, vrange, px, py, astart, arange):
    """Aiguille qui tourne selon une donnée : angle = astart + (v - vstart) / vrange × arange."""
    head = source | (0x30 << 24)
    return struct.pack("<IHHIIIHHhh", head, 0, 1000, img_ref, round(vstart * 256), round(vrange * 256),
                       int(px), int(py), round(astart * 10), round(arange * 10)) + bytes(4)


def number_data(source, digits, list_ref, space=0, unit_ref=0, align=1, zeros=False):
    """Nombre en images : chiffres pris dans `list_ref`, icône d'unité facultative après."""
    mode = 0x10 | (align & 3) | (4 if zeros else 0)
    head = source | (digits << 16) | (mode << 24)
    return struct.pack("<IHHIBbHI", head, 0, 1000, list_ref, 0, int(space), 0, unit_ref)


def flex_group(children, w, h, name=b"wcreator"):
    """Groupe en ligne, centré : les enfants sont alignés et centrés dans la boîte w×h."""
    raw = name[:39].ljust(40, b"\0") + struct.pack("<I", len(children) | (0x50 << 24))
    for r in children:
        raw += struct.pack("<II", 0, r)
    return raw + struct.pack("<HHI", int(h), int(w), 0x124)


def layout_block(element_ref, x, y):
    return struct.pack("<Ihh", element_ref, int(x), int(y)) + bytes(8)
