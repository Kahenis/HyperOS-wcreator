"""
HyperOS-wcreator - modèle d'un cadran officiel Xiaomi et moteur d'aperçu.

Lit un resource.bin (via binface.FaceBin) et en tire, pour chaque thème, la
liste ordonnée des éléments affichés (images, aiguilles, nombres, listes de
valeurs, barres, groupes…). Le moteur `render()` dessine le cadran pour des
valeurs de démonstration (10:08:36, 85 % de batterie…), ce qui sert à la fois
à l'aperçu de l'application et à régénérer la miniature.
"""

import math
import struct
from dataclasses import dataclass, field

from PIL import Image, ImageDraw

from xiaomi import image as ximg
from xiaomi.binface import FaceBin
from xiaomi.sources import SOURCES, demo_value

T_LAYOUT, T_IMAGE, T_ARRAY, T_SLOT, T_DATA, T_GROUP = 0, 2, 3, 8, 7, 9
FAHRENHEIT_SOURCES = {0x31D0, 0x3268, 0x3270}


def ref_split(ref):
    return ref & 0xFFFFFF, ref >> 24


@dataclass
class Element:
    kind: str
    ident: int
    offset: int
    raw: bytes
    fields: dict = field(default_factory=dict)


class FaceModel:
    def __init__(self, data: bytes):
        self.bin = FaceBin(data)
        self.objects = {}       # (type, id) -> Element
        self._images = {}       # cache d'images décodées par offset
        for rec in self.bin.records:
            key = (rec.rtype, rec.ident)
            if key in self.objects:
                continue
            raw = self.bin.data[rec.offset:rec.offset + rec.size]
            self.objects[key] = self._parse(rec.rtype, rec.ident, rec.offset, raw)
        self.clock = None       # datetime : heure réelle pour l'aperçu animé (sinon 10:08:36)
        self.layouts = {}       # thème -> [(ref, x, y)]
        self.layout_offsets = {}  # thème -> [offset de l'enregistrement de disposition]
        for rec in self.bin.records:
            if rec.rtype == T_LAYOUT:
                raw = self.bin.data[rec.offset:rec.offset + 16]
                ref, x, y = struct.unpack_from("<Ihh", raw, 0)
                self.layouts.setdefault(rec.theme, []).append((ref, x, y))
                self.layout_offsets.setdefault(rec.theme, []).append(rec.offset)

    # ------------------------------------------------------------ analyse

    def _parse(self, rtype, ident, offset, raw):
        if rtype == T_IMAGE:
            fmt, comp, w, h, _ = ximg.parse_header(raw)
            return Element("image", ident, offset, raw, {"w": w, "h": h})
        if rtype == T_ARRAY:
            count, w, h = raw[1], *struct.unpack_from("<HH", raw, 4)
            return Element("liste", ident, offset, raw, {"count": count, "w": w, "h": h})
        if rtype == T_DATA:
            return self._parse_data(ident, offset, raw)
        if rtype == T_GROUP:
            return self._parse_group(ident, offset, raw)
        return Element(f"type{rtype}", ident, offset, raw)

    def _parse_data(self, ident, offset, raw):
        head = struct.unpack_from("<I", raw, 0)[0]
        source, kind = head & 0xFFFF, head >> 24
        f = {"source": source, "head": head}
        if kind == 0x30:                                    # aiguille
            flags, _k, ref, vs, vr, px, py, a0, ar = struct.unpack_from("<HHIIIHHhh", raw, 4)
            f.update(ref=ref, vstart=vs / 256, vrange=vr / 256, px=px, py=py,
                     astart=a0 / 10, arange=ar / 10, recolor=bool(flags & 4))
            return Element("aiguille", ident, offset, raw, f)
        if kind & 0xF0 == 0x10:                             # nombre en images
            digits, mode = (head >> 16) & 0xFF, kind & 0x0F
            ref = struct.unpack_from("<I", raw, 8)[0]
            space = struct.unpack_from("<b", raw, 13)[0]
            unit = struct.unpack_from("<I", raw, 16)[0] if len(raw) >= 20 else 0
            f.update(digits=digits, align={1: "gauche", 2: "centre", 3: "droite"}.get(mode & 3, "gauche"),
                     zeros=bool(mode & 4), ref=ref, space=space, unit=unit)
            return Element("nombre", ident, offset, raw, f)
        if kind == 0x20:                                    # liste de valeurs
            ref = struct.unpack_from("<I", raw, 8)[0]
            n = (len(raw) - 16) // 4
            f.update(ref=ref, values=list(struct.unpack_from(f"<{n}I", raw, 16)))
            return Element("valeurs", ident, offset, raw, f)
        if kind == 0x50:                                    # barre linéaire
            ref = struct.unpack_from("<I", raw, 8)[0]
            vs, vr = struct.unpack_from("<II", raw, 20)
            sx, sy, ex, ey, bw = struct.unpack_from("<hhhhh", raw, 28)
            f.update(ref=ref, vstart=vs / 256, vrange=vr / 256, sx=sx, sy=sy, ex=ex, ey=ey, bw=bw)
            return Element("barre", ident, offset, raw, f)
        if kind == 0x40:                                    # arc
            ref = struct.unpack_from("<I", raw, 8)[0]
            px, py = struct.unpack_from("<HH", raw, 28)
            a0, ar = struct.unpack_from("<hh", raw, 32)
            f.update(ref=ref, px=px, py=py, astart=a0 / 10, arange=ar / 10)
            return Element("arc", ident, offset, raw, f)
        return Element("texte" if kind == 0 else f"donnée{kind:#x}", ident, offset, raw, f)

    def _parse_group(self, ident, offset, raw):
        name = raw[:40].split(b"\0")[0].decode("utf-8", "replace")
        head = struct.unpack_from("<I", raw, 40)[0]
        count, mode = head & 0xFF, head >> 24
        children, p = [], 44            # paires (position, référence) juste après l'en-tête
        for _ in range(count):
            pos, ref = struct.unpack_from("<II", raw, p)
            children.append((ref, pos & 0xFFFF, pos >> 16))
            p += 8
        h, w = struct.unpack_from("<HH", raw, p) if p + 4 <= len(raw) else (0, 0)
        flex = struct.unpack_from("<I", raw, p + 4)[0] if p + 8 <= len(raw) else 0
        return Element("groupe", ident, offset, raw,
                       {"name": name, "mode": mode, "children": children, "w": w, "h": h, "flex": flex})

    # ---------------------------------------------------------- images

    def image(self, ref):
        ident, rtype = ref_split(ref)
        el = self.objects.get((rtype, ident))
        if el is None:
            return None
        if el.offset not in self._images:
            self._images[el.offset] = ximg.decode(el.raw) if el.kind == "image" else None
        return self._images[el.offset]

    def frames(self, ref):
        ident, rtype = ref_split(ref)
        el = self.objects.get((rtype, ident))
        if el is None or el.kind != "liste":
            return []
        key = ("liste", el.offset)
        if key not in self._images:
            self._images[key] = ximg.decode_list(el.raw)
        return self._images[key]

    def hand_pad(self, ref):
        """Élargissement d'une image d'aiguille (aperçu avant compilation) ; 0 par défaut."""
        return 0

    # ------------------------------------------------------------ valeurs

    def value(self, code, fine=False):
        """Valeur affichée pour une source : heure réelle si `clock` est défini, sinon démonstration."""
        c = self.clock
        if c is None:
            return demo_value(code, fine)
        if code == 0x1108:
            return c.hour + (c.minute / 60 + c.second / 3600 if fine else 0)
        if code == 0x1110:
            return c.minute + (c.second / 60 if fine else 0)
        if code == 0x1118:
            return c.second
        if code == 0x1210:
            return c.month
        if code == 0x1218:
            return c.day
        if code == 0x1220:
            return c.isoweekday() % 7
        return demo_value(code, fine)

    # ------------------------------------------------------------ rendu

    def size_of(self, ref):
        ident, rtype = ref_split(ref)
        el = self.objects.get((rtype, ident))
        if el is None:
            return 0, 0
        if el.kind == "image":
            return el.fields["w"], el.fields["h"]
        if el.kind == "groupe":
            return el.fields["w"], el.fields["h"]
        if el.kind == "valeurs":
            fr = self.frames(el.fields["ref"])
            return fr[0].size if fr else (0, 0)
        if el.kind == "nombre":
            img = self._number_image(el)
            return img.size if img else (0, 0)
        return 0, 0

    def _number_image(self, el):
        fr = self.frames(el.fields["ref"])
        if len(fr) < 10:
            return None
        value = int(self.value(el.fields["source"]))
        text = str(abs(value)).rjust(el.fields["digits"], "0") if el.fields["zeros"] else str(abs(value))
        w, h = fr[0].size
        sp = el.fields["space"]
        width = len(text) * w + sp * (len(text) - 1)
        unit = self.image(el.fields["unit"]) if el.fields["unit"] else None
        if unit:
            width += unit.width
        img = Image.new("RGBA", (max(1, width), h), (0, 0, 0, 0))
        x = 0
        for ch in text:
            img.alpha_composite(fr[int(ch)], (x, 0))
            x += w + sp
        if unit:
            img.alpha_composite(unit, (x - sp, max(0, (h - unit.height) // 2)))
        return img

    def draw(self, canvas, ref, x, y):
        ident, rtype = ref_split(ref)
        el = self.objects.get((rtype, ident))
        if el is None:
            return
        k = el.kind
        # éléments réservés à l'unité non choisie (°F quand la montre est en °C) : masqués
        if el.kind in ("nombre", "valeurs", "aiguille", "barre", "arc") and \
                el.fields.get("source") in FAHRENHEIT_SOURCES:
            return
        # export vers un autre format : les éléments convertibles sont relevés au lieu d'être dessinés
        pick = getattr(self, "collect", None)
        if pick is not None and k != "groupe" and pick(el, x, y):
            return
        if k == "image":
            canvas.alpha_composite(self.image(ref), (x, y))
        elif k == "nombre":
            img = self._number_image(el)
            if img:
                canvas.alpha_composite(img, (x, y))
        elif k == "valeurs":
            fr = self.frames(el.fields["ref"])
            if fr:
                v = self.value(el.fields["source"])
                vals = el.fields["values"]
                if vals:
                    idx = max([i for i, t in enumerate(vals) if v >= t] or [0])
                else:
                    idx = int(v)
                canvas.alpha_composite(fr[min(idx, len(fr) - 1)], (x, y))
        elif k == "aiguille":
            f = el.fields
            v = self.value(f["source"], fine=True)
            if not (f["vstart"] <= v < f["vstart"] + max(f["vrange"], 1e-9)):
                return
            img = self.image(f["ref"])
            if img is None:
                return
            ang = f["astart"] + (v - f["vstart"]) / f["vrange"] * f["arange"] if f["vrange"] else f["astart"]
            cx, cy = x + f["px"], y + f["py"]
            pad = self.hand_pad(f["ref"])        # image élargie de `pad` pixels de chaque côté
            layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
            layer.paste(img, (x - pad, y), img)
            canvas.alpha_composite(layer.rotate(-ang, center=(cx, cy), resample=Image.Resampling.BICUBIC))
        elif k == "barre":
            f = el.fields
            img = self.image(f["ref"])
            if img is None:
                return
            frac = max(0.0, min(1.0, (self.value(f["source"]) - f["vstart"]) / (f["vrange"] or 1)))
            length = int(round(abs(f["ex"] - f["sx"]) * frac)) or 1
            part = img.crop((0, 0, min(img.width, length), img.height))
            canvas.alpha_composite(part, (x + f["sx"], y + f["sy"] - img.height // 2))
        elif k == "arc":
            f = el.fields
            img = self.image(f["ref"])
            if img is None:
                return
            frac = 0.6
            mask = Image.new("L", img.size, 0)
            r = max(img.size)
            a0 = f["astart"] - 90
            ImageDraw.Draw(mask).pieslice((f["px"] - r, f["py"] - r, f["px"] + r, f["py"] + r),
                                          a0, a0 + f["arange"] * frac, fill=255)
            part = Image.new("RGBA", img.size, (0, 0, 0, 0))
            part.paste(img, (0, 0), mask)
            canvas.alpha_composite(part, (x, y))
        elif k == "groupe":
            self._draw_group(canvas, el, x, y)

    def _draw_group(self, canvas, el, x, y):
        f = el.fields
        if f["mode"] & 0xF0 == 0x50:            # disposition automatique en ligne
            sizes = [self.size_of(ref) for ref, _, _ in f["children"]]
            total = sum(w for w, _ in sizes)
            justify = f["flex"] & 0x0F
            cx = x + ((f["w"] - total) // 2 if justify == 4 else 0)
            for (ref, _, _), (w, h) in zip(f["children"], sizes):
                self.draw(canvas, ref, cx, y + (f["h"] - h) // 2)
                cx += w
        else:
            for ref, dx, dy in f["children"]:
                self.draw(canvas, ref, x + dx, y + dy)

    def render(self, theme=0, size=(480, 480)):
        canvas = Image.new("RGBA", size, (0, 0, 0, 255))
        for i, (ref, x, y) in enumerate(self.layouts.get(theme, [])):
            pos = self.place(theme, i, ref, x, y)
            if pos is not None:
                self.draw(canvas, ref, *pos)
        return canvas

    def place(self, theme, index, ref, x, y):
        """Position d'un élément de la disposition (None = masqué) ; surchargée par l'éditeur."""
        return x, y
