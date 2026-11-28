"""
HyperOS-wcreator - lecture et réécriture des cadrans officiels Xiaomi (resource.bin).

Principe : le fichier est vu comme une suite de blocs référencés (images, listes
d'images, éléments de données, dispositions, miniature, traductions) séparés par
des zones que l'on ne modifie jamais (en-tête, tables…). Chaque bloc connaît
l'emplacement de tous les champs qui pointent vers lui. Remplacer un bloc par un
contenu de taille différente décale les blocs suivants, et tous les pointeurs
sont recalculés ; le reste du fichier est recopié à l'identique.

Garantie de base : FaceBin(data).build() == data pour un fichier non modifié.
"""

import struct
from dataclasses import dataclass, field

MAGIC = b"\x5a\xa5\x34\x12"
HEADER_SIZE = 0xA8
RECORD_SIZE = 16
THEME_NAME_SIZE = 64

TYPE_NAMES = {0: "disposition", 1: "type1", 2: "image", 3: "liste d'images", 4: "type4",
              5: "type5", 6: "type6", 7: "donnée", 8: "type8", 9: "type9", 10: "type10", 11: "type11"}


@dataclass
class Record:
    theme: int
    pair: int          # rang de la table dans le bloc du thème
    pos: int           # position de l'enregistrement dans le fichier
    ident: int
    rtype: int
    offset: int
    size: int


@dataclass
class Block:
    offset: int
    size: int
    kind: str
    offset_fields: list = field(default_factory=list)   # positions des u32 « offset »
    size_fields: list = field(default_factory=list)     # positions des u32 « taille »
    records: list = field(default_factory=list)


@dataclass
class Theme:
    index: int
    pos: int
    flags: int
    preview: int
    pairs: list
    name: str
    is_aod: bool


class FaceBin:
    def __init__(self, data: bytes):
        if data[:4] != MAGIC:
            raise ValueError("signature 5A A5 34 12 absente : ce n'est pas un cadran Xiaomi")
        self.data = bytes(data)
        self.face_id = data[0x28:0x48].split(b"\0")[0].decode("ascii", "replace")
        self.theme_count = data[0x1C]
        self.color_count = data[0x1D]
        self.themes_start = HEADER_SIZE + 4 * self.color_count
        self.themes = []
        self.records = []
        self.blocks = {}
        self._parse()

    # ------------------------------------------------------------------ lecture

    def _u32(self, pos):
        return struct.unpack_from("<I", self.data, pos)[0]

    def _add_block(self, offset, size, kind, offset_field=None, size_field=None, record=None):
        if offset == 0 and size == 0:
            return
        blk = self.blocks.get(offset)
        if blk is None:
            blk = self.blocks[offset] = Block(offset, size, kind)
        elif blk.size != size:
            raise ValueError(f"bloc {offset:#x} référencé avec deux tailles ({blk.size} et {size})")
        if offset_field is not None and offset_field not in blk.offset_fields:
            blk.offset_fields.append(offset_field)
        if size_field is not None and size_field not in blk.size_fields:
            blk.size_fields.append(size_field)
        if record is not None:
            blk.records.append(record)

    def _parse(self):
        d = self.data
        first_table = self._u32(self.themes_start + 12)
        span = first_table - self.themes_start
        if self.theme_count == 0 or span % self.theme_count:
            raise ValueError("taille des blocs de thème incohérente")
        self.theme_block_size = span // self.theme_count
        self.pair_count = (self.theme_block_size - 8 - THEME_NAME_SIZE - 8) // 8

        for t in range(self.theme_count):
            pos = self.themes_start + t * self.theme_block_size
            flags, preview = struct.unpack_from("<II", d, pos)
            pairs = [struct.unpack_from("<II", d, pos + 8 + 8 * k) for k in range(self.pair_count)]
            npos = pos + 8 + 8 * self.pair_count
            name = d[npos:npos + THEME_NAME_SIZE].split(b"\0")[0].decode("utf-8", "replace")
            is_aod = self._u32(pos + self.theme_block_size - 4) == 1
            self.themes.append(Theme(t, pos, flags, preview, pairs, name, is_aod))
            for k, (count, off) in enumerate(pairs):
                for i in range(count):
                    rpos = off + RECORD_SIZE * i
                    tag, _zero, boff, bsize = struct.unpack_from("<IIII", d, rpos)
                    rec = Record(t, k, rpos, tag & 0xFFFFFF, tag >> 24, boff, bsize)
                    self.records.append(rec)
                    self._add_block(boff, bsize, TYPE_NAMES.get(rec.rtype, f"type{rec.rtype}"),
                                    rpos + 8, rpos + 12, rec)

        # miniatures : celle de l'en-tête (0x20) et celle de chaque style
        preview = self._u32(0x20)
        if preview:
            self._add_block(preview, 12 + self._u32(preview + 8), "miniature", 0x20)
        for th in self.themes:
            if th.preview:
                self._add_block(th.preview, 12 + self._u32(th.preview + 8), "miniature", th.pos + 4)

        # traductions du nom : offset et taille en 0x74 / 0x78
        toff, tsize = self._u32(0x74), self._u32(0x78)
        if toff and tsize:
            self._add_block(toff, tsize, "traductions", 0x74, 0x78)

        # contrôles : pas de chevauchement, tout dans le fichier
        prev_end = 0
        for off in sorted(self.blocks):
            blk = self.blocks[off]
            if off < prev_end:
                raise ValueError(f"blocs qui se chevauchent en {off:#x}")
            if off + blk.size > len(d):
                raise ValueError(f"bloc {off:#x} hors du fichier")
            prev_end = off + blk.size

    # --------------------------------------------------------------- accès

    def block_bytes(self, offset):
        blk = self.blocks[offset]
        return self.data[blk.offset:blk.offset + blk.size]

    def coverage(self):
        """Part du fichier couverte par des blocs identifiés (le reste = en-tête, tables, inconnu)."""
        return sum(b.size for b in self.blocks.values()) / len(self.data)

    def gaps(self):
        """Zones non référencées, hors en-tête et tables : à examiner."""
        out, cur = [], self._tables_end()
        for off in sorted(self.blocks):
            if off > cur:
                out.append((cur, off - cur))
            cur = max(cur, off + self.blocks[off].size)
        if cur < len(self.data):
            out.append((cur, len(self.data) - cur))
        return out

    def _tables_end(self):
        end = self.themes_start + self.theme_count * self.theme_block_size
        for th in self.themes:
            for count, off in th.pairs:
                if count:
                    end = max(end, off + RECORD_SIZE * count)
        return end

    # ------------------------------------------------------------ réécriture

    def build(self, replacements=None) -> bytes:
        """
        Reconstruit le fichier. `replacements` : {offset d'origine du bloc: nouveaux octets}.
        Les blocs suivants sont décalés et tous les pointeurs mis à jour.
        """
        replacements = replacements or {}
        d = self.data
        out = bytearray()
        new_pos = {}
        cur = 0
        for off in sorted(self.blocks):
            blk = self.blocks[off]
            out += d[cur:off]
            new_pos[off] = len(out)
            out += replacements.get(off, d[off:off + blk.size])
            cur = off + blk.size
        out += d[cur:]

        new_size = {off: (len(replacements[off]) if off in replacements else blk.size)
                    for off, blk in self.blocks.items()}
        for off, blk in self.blocks.items():
            for f in blk.offset_fields:
                struct.pack_into("<I", out, self._moved(f, new_pos, new_size), new_pos[off])
            if blk.kind != "miniature":   # la taille de la miniature est dans son propre en-tête
                for f in blk.size_fields:
                    struct.pack_into("<I", out, self._moved(f, new_pos, new_size), new_size[off])
        return bytes(out)

    def _moved(self, pos, new_pos, new_size):
        """Nouvelle position d'un champ situé à `pos` dans le fichier d'origine."""
        before = [o for o in self.blocks if o <= pos]
        if not before:
            return pos
        last = max(before)
        old_end = last + self.blocks[last].size
        if pos < old_end:                      # champ à l'intérieur d'un bloc
            return new_pos[last] + (pos - last)
        return pos + (new_pos[last] + new_size[last]) - old_end   # zone fixe décalée
