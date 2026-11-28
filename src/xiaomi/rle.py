"""
Compression « RLEReversed » des cadrans officiels Xiaomi (montres Vela / HyperOS).

C'est l'algorithme RLE de la bibliothèque graphique LVGL (version 2) :
  en-tête  : e0 21 a5 5a | u32 LE = (taille décompressée << 4) | taille de bloc
  données  : octet de contrôle c, n = c & 0x7f
             c & 0x80 -> n blocs littéraux suivent
             sinon    -> 1 bloc, répété n fois

Le compresseur de Xiaomi utilise le seuil 5 : une série de moins de 5 blocs
identiques reste dans un bloc littéral. Avec ce seuil, la recompression des
12 images de « Custom analog » est identique à l'octet près au fichier officiel.
"""

import struct

MAGIC = bytes.fromhex("e021a55a")
THRESHOLD = 5
MAX_COUNT = 127


def decompress(blob: bytes) -> bytes:
    if blob[:4] != MAGIC:
        raise ValueError("en-tête RLE absent")
    header = struct.unpack_from("<I", blob, 4)[0]
    block = (blob[4] & 0xF) or 1
    size = (header >> 4) & 0xFFFFFFF
    out = bytearray()
    i = 8
    while i < len(blob):
        c = blob[i]
        i += 1
        n = c & 0x7F
        if c & 0x80:
            out += blob[i:i + n * block]
            i += n * block
        else:
            out += blob[i:i + block] * n
            i += block
    if len(out) != size:
        raise ValueError(f"taille décompressée {len(out)} au lieu de {size}")
    return bytes(out)


def _repeat_count(m, bs):
    if len(m) < bs:
        return 0
    start = m[:bs]
    idx = count = 0
    while True:
        if m[idx:idx + bs] != start:
            break
        count += 1
        if count == MAX_COUNT:
            break
        idx += bs
        if idx >= len(m):
            break
    return count


def _nonrepeat_count(m, bs, threshold):
    if len(m) < bs:
        return 0
    prev = m[:bs]
    idx = count = repeat = 0
    while True:
        value = m[idx:idx + bs]
        if value == prev:
            repeat += 1
            if repeat > threshold:
                break
        else:
            prev = value
            count += 1 + repeat
            repeat = 0
            if count >= MAX_COUNT:
                count = MAX_COUNT
                break
        idx += bs
        if idx >= len(m):
            break
    return count


def compress(raw: bytes, block: int = 1, threshold: int = THRESHOLD) -> bytes:
    m = memoryview(raw)
    out = bytearray()
    i = 0
    while i < len(raw):
        rc = _repeat_count(m[i:], block)
        if rc == 0:
            break
        if rc < threshold:
            nr = _nonrepeat_count(m[i:], block, threshold) or rc
            out.append(0x80 | nr)
            out += m[i:i + nr * block]
            i += nr * block
        else:
            out.append(rc)
            out += m[i:i + block]
            i += rc * block
    return MAGIC + struct.pack("<I", (len(raw) << 4) | block) + bytes(out)
