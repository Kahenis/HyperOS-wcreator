"""
HyperOS-wcreator - modifications d'un cadran officiel Xiaomi.

Toutes les fonctions travaillent sur un FaceModel et accumulent des
remplacements de blocs ; `Editor.build()` produit le nouveau resource.bin.
"""

import struct

from PIL import Image

from xiaomi import image as ximg
from xiaomi.model import FaceModel

# ordre des langues dans le bloc des traductions du fichier compilé
LANGUAGES = ["en_US", "zh_CN", "zh_TW", "ja_JP", "es_ES", "fr_FR", "de_DE", "ru_RU", "pt_BR", "pt_PT",
             "it_IT", "ko_KR", "tr_TR", "nl_NL", "th_TH", "sv_SE", "da_DK", "vi_VN", "nb_NO", "pl_PL",
             "fi_FI", "in_ID", "el_GR", "ro_RO", "cs_CZ", "uk_UA", "sk_SK", "hu_HU", "zh_HK", "iw_IL",
             "ar_EG", "lt_LT", "bg_BG"]


class Editor:
    def __init__(self, data: bytes):
        self.model = FaceModel(data)
        self.replacements = {}       # offset d'origine -> nouveaux octets
        self.additions = []          # éléments neufs (FaceBin.build_with)
        self.header_patches = {}     # position -> octets (champs de l'en-tête)

    @property
    def bin(self):
        return self.model.bin

    # ----------------------------------------------------------- identité

    def face_id(self):
        return self.bin.face_id

    def set_id(self, face_id: str):
        if not (face_id.isdigit() and 1 <= len(face_id) <= 12):
            raise ValueError("l'identifiant doit contenir de 1 à 12 chiffres")
        self.header_patches[0x28] = face_id.encode("ascii").ljust(32, b"\0")

    def names(self):
        """Noms du cadran par langue (dict)."""
        off, size = struct.unpack_from("<II", self.bin.data, 0x74)
        if not off:
            return {}
        blk = self.bin.data[off:off + size]
        count = (size - 8 - 0) // 4
        lengths = []
        p = 8
        total = 0
        while p + 4 <= size and len(lengths) < len(LANGUAGES):
            n = struct.unpack_from("<I", blk, p)[0]
            lengths.append(n)
            total += n
            p += 4
        text = blk[8 + 4 * len(lengths):]
        out, q = {}, 0
        for lang, n in zip(LANGUAGES, lengths):
            out[lang] = text[q:q + n].decode("utf-8", "replace")
            q += n
        return out

    def set_name(self, name, per_language=None):
        """Renomme le cadran : `name` partout, sauf les langues précisées dans `per_language`."""
        off, size = struct.unpack_from("<II", self.bin.data, 0x74)
        if not off:
            raise ValueError("ce cadran n'a pas de bloc de traductions")
        head = self.bin.data[off:off + 8]
        texts = [(per_language or {}).get(lang, name).encode("utf-8") for lang in LANGUAGES]
        blk = head + b"".join(struct.pack("<I", len(t)) for t in texts) + b"".join(texts)
        self.replacements[off] = blk

    # ------------------------------------------------------------- images

    def image_blocks(self):
        """Images du cadran : [(offset, largeur, hauteur)]."""
        return [(el.offset, el.fields["w"], el.fields["h"])
                for el in self.model.objects.values() if el.kind == "image"]

    def replace_image(self, offset, img: Image.Image):
        template = self.bin.data[offset:offset + self.bin.blocks[offset].size]
        self.replacements[offset] = ximg.encode(img, template)
        self.model._images.pop(offset, None)

    def _patch(self, offset, fn):
        cur = bytearray(self.replacements.get(offset, self.bin.data[offset:offset + self.bin.blocks[offset].size]))
        fn(cur)
        self.replacements[offset] = bytes(cur)

    def move_layout(self, offset, x, y):
        """Nouvelle position d'un élément de la disposition (enregistrement à `offset`)."""
        self._patch(offset, lambda b: struct.pack_into("<hh", b, 4, int(x), int(y)))

    def set_layout(self, offset, ref, x, y):
        """Élément affiché et position d'un enregistrement de disposition."""
        self._patch(offset, lambda b: struct.pack_into("<Ihh", b, 0, int(ref), int(x), int(y)))

    def set_source(self, offset, code):
        """Change la donnée affichée par un élément de données (16 bits bas du premier mot)."""
        self._patch(offset, lambda b: struct.pack_into("<H", b, 0, code))

    def widen_hand(self, img_offset, img, pad):
        """
        Remplace l'image d'une aiguille par une image plus large de `pad` pixels
        de chaque côté : le pivot des aiguilles qui l'utilisent et leur position
        (dispositions et groupes, tous thèmes) sont décalés d'autant, pour que
        le centre de rotation reste au même endroit.
        """
        template = self.bin.data[img_offset:img_offset + self.bin.blocks[img_offset].size]
        self.replacements[img_offset] = ximg.encode(img, template, resize=True)
        m = self.model
        ident = next(el.ident for el in m.objects.values() if el.kind == "image" and el.offset == img_offset)
        hand_refs = set()
        for el in m.objects.values():
            if el.kind == "aiguille" and el.fields["ref"] & 0xFFFFFF == ident and el.fields["ref"] >> 24 == 2:
                self._patch(el.offset, lambda b: struct.pack_into("<H", b, 20, struct.unpack_from("<H", b, 20)[0] + pad))
                hand_refs.add((7 << 24) | el.ident)
        for rec in self.bin.records:
            if rec.rtype == 0 and struct.unpack_from("<I", self.bin.data, rec.offset)[0] in hand_refs:
                self._patch(rec.offset, lambda b: struct.pack_into("<h", b, 4, struct.unpack_from("<h", b, 4)[0] - pad))
        for el in m.objects.values():
            if el.kind == "groupe" and any(ref in hand_refs for ref, _, _ in el.fields["children"]):
                def fix(b, count=len(el.fields["children"])):
                    for i in range(count):
                        pos, ref = struct.unpack_from("<II", b, 44 + 8 * i)
                        if ref in hand_refs:
                            x = ((pos & 0xFFFF) - pad) & 0xFFFF
                            struct.pack_into("<I", b, 44 + 8 * i, (pos & 0xFFFF0000) | x)
                self._patch(el.offset, fix)

    def replace_list(self, offset, frames):
        """Remplace toutes les images d'une liste (chiffres, icônes…), à taille identique."""
        template = self.bin.data[offset:offset + self.bin.blocks[offset].size]
        self.replacements[offset] = ximg.encode_list(frames, template)

    def current_image(self, offset):
        if offset in self.replacements:
            return ximg.decode(self.replacements[offset])
        return ximg.decode(self.bin.data[offset:offset + self.bin.blocks[offset].size])

    # --------------------------------------------------------- miniatures

    def preview_offsets(self):
        """{thème: offset de sa miniature} pour les thèmes qui en ont une."""
        return {t.index: t.preview for t in self.bin.themes if t.preview}

    def render(self, theme=0):
        """Aperçu tenant compte des remplacements déjà faits."""
        model = FaceModel(self.build(update_previews=False))
        return model.render(theme)

    def add(self, theme, rtype, ident, data, before=None):
        """Ajoute un élément neuf (voir FaceBin.build_with)."""
        self.additions.append(dict(theme=theme, rtype=rtype, ident=ident, data=bytes(data), before=before))

    def build(self, update_previews=True) -> bytes:
        repl = dict(self.replacements)
        adds = getattr(self, "additions", [])
        if update_previews and (adds or any(k for k in repl if self.bin.blocks[k].kind != "traductions")):
            interim = FaceModel(self.bin.build_with(repl, [dict(a) for a in adds]))
            for theme, off in self.preview_offsets().items():
                img = interim.render(theme)
                template = self.bin.data[off:off + self.bin.blocks[off].size]
                _, _, w, h, _ = ximg.parse_header(template)
                repl[off] = ximg.encode(img.resize((w, h), Image.Resampling.LANCZOS), template)
        out = bytearray(self.bin.build_with(repl, [dict(a) for a in adds]))
        for pos, raw in self.header_patches.items():
            out[pos:pos + len(raw)] = raw
        return bytes(out)
