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

import numpy as np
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


def _median_cut(img: Image.Image, n: int):
    """
    Réduction à `n` couleurs par coupe médiane sur RGBA, pondérée par le nombre
    de pixels. La distance tient compte de la transparence (couleurs
    prémultipliées) : les pixels presque transparents sont regroupés entre eux.
    """
    px = np.asarray(img, dtype=np.uint8).reshape(-1, 4)
    keys = px.view(np.uint32).ravel()
    uniq, inverse, counts = np.unique(keys, return_inverse=True, return_counts=True)
    cols = uniq.view(np.uint8).reshape(-1, 4).astype(np.float64)
    a = cols[:, 3:4] / 255.0
    feat = np.hstack([cols[:, :3] * a, cols[:, 3:4]])
    boxes = [np.arange(len(uniq))]
    while len(boxes) < n:
        best, score = None, -1.0
        for i, b in enumerate(boxes):
            if len(b) < 2:
                continue
            rng = feat[b].max(0) - feat[b].min(0)
            sc = rng.max() * counts[b].sum()
            if sc > score:
                best, score = i, sc
        if best is None:
            break
        b = boxes.pop(best)
        axis = int(np.argmax(feat[b].max(0) - feat[b].min(0)))
        order = b[np.argsort(feat[b, axis], kind="stable")]
        cum = np.cumsum(counts[order])
        cut = int(np.searchsorted(cum, cum[-1] / 2)) + 1
        cut = min(max(cut, 1), len(order) - 1)
        boxes += [order[:cut], order[cut:]]
    palette, centers = [], []
    for b in boxes:
        w = counts[b][:, None].astype(np.float64)
        c = (cols[b] * w).sum(0) / w.sum()
        palette.append(tuple(int(round(v)) for v in c))
        f = (feat[b] * w).sum(0) / w.sum()
        centers.append(f)
    centers = np.array(centers)
    nearest = np.empty(len(uniq), dtype=np.uint8)
    for start in range(0, len(uniq), 4096):
        chunk = feat[start:start + 4096]
        d = ((chunk[:, None, :] - centers[None, :, :]) ** 2).sum(-1)
        nearest[start:start + 4096] = d.argmin(1)
    return palette, nearest[inverse].tobytes()


def _indexed_raw(img: Image.Image) -> bytes:
    img = img.convert("RGBA")
    colors = img.getcolors(256)
    if colors is not None:
        # 256 couleurs ou moins : palette exacte, sans perte
        palette = [c for _, c in colors]
        index = {c: i for i, c in enumerate(palette)}
        idx = bytes(index[p] for p in img.getdata())
    else:
        palette, idx = _median_cut(img, 256)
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
