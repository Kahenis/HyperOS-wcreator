"""
HyperOS-wcreator - images des cadrans officiels Xiaomi.

Bloc image : en-tête de 12 octets
    u8  format       (0x10 = indexé 8 bits avec palette ARGB de 256 couleurs ;
                      0x00 = ARGB 8888 brut, vu sur certains cadrans)
    u8  compression  (0x04 / 0x05 = RLE LVGL v2 ; 0x00 = aucune)
    u16 0
    u16 largeur, u16 hauteur
    u32 longueur des données
puis les données. En indexé : palette (256 × u32 ARGB) puis un octet par pixel.
"""

import struct

from PIL import Image

from xiaomi import rle

FORMAT_INDEXED8 = 0x10
FORMAT_ARGB8888 = 0x00


def parse_header(block: bytes):
    fmt, comp = block[0], block[1]
    w, h, n = struct.unpack_from("<HHI", block, 4)
    return fmt, comp, w, h, n


def _raw_to_image(fmt, w, h, raw):
    if fmt == FORMAT_INDEXED8:
        pal = struct.unpack_from("<256I", raw, 0)
        lut = bytearray()
        for c in pal:  # ARGB -> RGBA
            lut += bytes(((c >> 16) & 255, (c >> 8) & 255, c & 255, (c >> 24) & 255))
        idx = raw[1024:1024 + w * h]
        px = bytearray(w * h * 4)
        for i, v in enumerate(idx):
            px[4 * i:4 * i + 4] = lut[4 * v:4 * v + 4]
        return Image.frombytes("RGBA", (w, h), bytes(px))
    if fmt == FORMAT_ARGB8888:
        return Image.frombytes("RGBA", (w, h), raw[:w * h * 4], "raw", "BGRA")
    raise ValueError(f"format d'image {fmt:#x} non géré")


def decode(block: bytes) -> Image.Image:
    fmt, comp, w, h, n = parse_header(block)
    data = block[12:12 + n]
    raw = rle.decompress(data) if comp else data
    return _raw_to_image(fmt, w, h, raw)


def _indexed_raw(img: Image.Image) -> bytes:
    img = img.convert("RGBA")
    colors = img.getcolors(256)
    if colors is not None:
        # 256 couleurs ou moins : palette exacte, sans perte
        palette = [c for _, c in colors]
        index = {c: i for i, c in enumerate(palette)}
        idx = bytes(index[p] for p in img.getdata())
    else:
        q = img.quantize(256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
        pal = q.getpalette(rawmode="RGBA")[:1024]
        palette = [tuple(pal[i:i + 4]) for i in range(0, len(pal), 4)]
        idx = q.tobytes()
    palette += [(0, 0, 0, 0)] * (256 - len(palette))
    pal_bytes = b"".join(struct.pack("<I", (a << 24) | (r << 16) | (g << 8) | b) for r, g, b, a in palette)
    return pal_bytes + idx


def encode(img: Image.Image, template: bytes) -> bytes:
    """
    Encode `img` en reprenant le format et la compression du bloc `template`
    (le bloc d'origine que l'on remplace). La taille doit être identique.
    """
    fmt, comp, w, h, _ = parse_header(template)
    if img.size != (w, h):
        raise ValueError(f"l'image doit faire {w}×{h} pixels (reçu {img.size[0]}×{img.size[1]})")
    if fmt == FORMAT_INDEXED8:
        raw = _indexed_raw(img)
    elif fmt == FORMAT_ARGB8888:
        raw = img.convert("RGBA").tobytes("raw", "BGRA")
    else:
        raise ValueError(f"format d'image {fmt:#x} non géré")
    data = rle.compress(raw) if comp else raw
    return template[:4] + struct.pack("<HHI", w, h, len(data)) + data
