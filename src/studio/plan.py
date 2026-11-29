"""
HyperOS-wcreator - plan des éléments neufs d'un cadran.

Deux usages :
  * les widgets ajoutés (aiguille seule ou chiffres seuls, avec icône et
    graduations facultatives), qu'ils remplacent un widget d'origine ou non ;
  * les widgets d'origine agrandis ou réduits : chaque élément est copié à la
    nouvelle taille (les images partagées avec d'autres widgets ne bougent pas).

Le même plan sert à l'aperçu (éléments injectés dans le moteur d'aperçu) et à
la compilation (éléments ajoutés au fichier) : ce que l'on voit est ce que la
montre reçoit.
"""

import math
import struct

from PIL import Image, ImageDraw

from studio.library import backgrounds as bg
from studio.library import fonts as fnt
from studio.library import hands as hnd
from studio.library import icons
from xiaomi import create as cr
from xiaomi.create import T_ARRAY, T_DATA, T_GROUP, T_IMAGE
from xiaomi.model import ref_split

PERCENT = (0x4108, 0x2110, 0x2310, 0x3128)
HAND_SOURCES = [0x4108, 0x2110, 0x2310, 0x3128, 0x2208]
DIGIT_SOURCES = [0x2108, 0x2208, 0x2308, 0x4108, 0x2110, 0x2310, 0x3128, 0x4208]
# Comme dans les cadrans officiels, ces données ont 11 images de chiffres : la 11e (« - ») sert
# quand la valeur n'est pas disponible (cœur pas encore mesuré, altitude inconnue…).
WITH_DASH = {0x2208, 0x4208, 0x3128, 0x3120, 0x31D0}
DIGITS = {0x2108: 5, 0x2208: 3, 0x2308: 4, 0x4108: 3, 0x2110: 3, 0x2310: 3, 0x3128: 3, 0x4208: 4}
SWEEPS = {360: (0, 360), 270: (-135, 270), 180: (-90, 180)}

WIDGET_DEFAULT = {
    "kind": "aiguille", "source": 0x4108, "cx": 240, "cy": 330, "size": 60, "style": "baton",
    "color": "#ffffff", "icon": True, "icon_pos": "dessous", "sweep": 360, "ticks": True,
    "font": "rajdhani", "hidden": False, "replaces": None, "theme": 0,
}


def value_range(source):
    """Plage de valeurs balayée par une aiguille : 0-100 % ou 40-200 bpm."""
    if source == 0x2208:
        return 40, 160
    return 0, 100


def _col(h, default=(255, 255, 255)):
    return bg.parse_color(h) if h else default


class Plan:
    def __init__(self, project):
        self.p = project
        m = project.model
        self.next = {t: m.bin.next_id(t) for t in (T_IMAGE, T_ARRAY, T_DATA, T_GROUP)}
        self.objects = {}          # (type, id) -> Element, pour l'aperçu
        self.images = {}           # offset fictif -> Image ; ("liste", offset) -> [Image]
        self.blocks = []           # éléments à ajouter au fichier
        self.extra = {}            # thème -> [(rang avant lequel insérer, ref, x, y)]
        self.retarget = {}         # (thème, rang) -> (ref, x, y)
        self.bboxes = {}           # id de widget -> boîte (thème de référence)
        self._fake = -1
        self._copies = {}

    # ---------------------------------------------------------- éléments neufs

    def _new(self, theme, rtype, raw, make, image=None, frames=None):
        ident = self.next[rtype]
        self.next[rtype] += 1
        off = self._fake
        self._fake -= 1
        self.objects[(rtype, ident)] = self.p.model._parse(rtype, ident, off, raw)
        if image is not None:
            self.images[off] = image
        if frames is not None:
            self.images[("liste", off)] = frames
        self.blocks.append({"theme": theme, "rtype": rtype, "ident": ident, "make": make})
        return cr.ref(rtype, ident)

    def image(self, theme, img):
        img = img.convert("RGBA")
        return self._new(theme, T_IMAGE, cr.image_header(*img.size), lambda: cr.image_block(img), image=img)

    def frames(self, theme, frames):
        w, h = frames[0].size
        return self._new(theme, T_ARRAY, cr.list_header(len(frames), w, h), lambda: cr.list_block(frames),
                         frames=frames)

    def data(self, theme, raw):
        return self._new(theme, T_DATA, raw, lambda: raw)

    def group(self, theme, raw):
        return self._new(theme, T_GROUP, raw, lambda: raw)

    def place(self, theme, before, ref, x, y):
        self.extra.setdefault(theme, []).append((before, ref, int(round(x)), int(round(y))))

    # ---------------------------------------------------------- widgets ajoutés

    def widget(self, theme, w, before):
        color = _col(w.get("color"))
        cx, cy, size = w["cx"], w["cy"], max(8, int(w["size"]))
        if w["kind"] == "aiguille":
            return self._hand_widget(theme, w, before, cx, cy, size, color)
        return self._digit_widget(theme, w, before, cx, cy, size, color)

    def _hand_widget(self, theme, w, before, cx, cy, L, color):
        style = w.get("style") or "baton"
        key = ("w-aiguille", style, L, w.get("color"))

        def make_hand():
            W = max(8, int(L * 0.24)) // 2 * 2
            py = round(L / hnd.REACH["minute"]) + 2
            H = py + round(L * 0.22) + 2
            px = W // 2
            pad = hnd.style_pad(style, (W, H), (px, py), "minute", 1.0)
            W, px = W + 2 * pad, px + pad
            c = color if not style.startswith("img:") or w.get("color") else None
            return hnd.make_hand(style, (W, H), (px, py), c, "minute", fit_width=False), (px, py)

        hand, (px, py) = self.p._memo(key, make_hand)
        r = L + 8
        if w.get("ticks") or w.get("icon"):
            dial = self.p._memo(("w-cadran", L, w.get("ticks"), w.get("icon"), w.get("sweep"), w["source"],
                                 w.get("color")), lambda: self._dial(L, w, color))
            self.place(theme, before, self.image(theme, dial), cx - dial.width / 2, cy - dial.height / 2)
        a0, ar = SWEEPS.get(int(w.get("sweep") or 360), SWEEPS[360])
        vs, vr = value_range(w["source"])
        href = self.image(theme, hand)
        # Comme dans les cadrans officiels : l'aiguille est découpée en tronçons de 90° au plus
        # (une plage de valeurs et un secteur d'angle chacun), plus un dernier pour la valeur maximale.
        n = max(1, math.ceil(ar / 90))
        for i in range(n):
            raw = cr.hand_data(w["source"], href, vs + vr * i / n, vr / n, px, py, a0 + ar * i / n, ar / n)
            self.place(theme, before, self.data(theme, raw), cx - px, cy - py)
        raw = cr.hand_data(w["source"], href, vs + vr, 1, px, py, a0 + ar, 0)
        self.place(theme, before, self.data(theme, raw), cx - px, cy - py)
        return (cx - r, cy - r, 2 * r, 2 * r)

    def _dial(self, L, w, color):
        D = 2 * (L + 8)
        S = 4
        img = Image.new("RGBA", (D * S, D * S), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        c = tuple(color) + (255,)
        C = D * S / 2
        if w.get("ticks"):
            a0, ar = SWEEPS.get(int(w.get("sweep") or 360), SWEEPS[360])
            n = 12 if ar == 360 else 10
            steps = n if ar == 360 else n + 1
            for i in range(steps):
                a = math.radians(a0 + ar * i / n)
                major = i % (3 if ar == 360 else 5) == 0
                r1, r2 = (L + 6) * S, (L - (6 if major else 2)) * S
                d.line([(C + r1 * math.sin(a), C - r1 * math.cos(a)), (C + r2 * math.sin(a), C - r2 * math.cos(a))],
                       fill=c, width=max(S, int((2.4 if major else 1.4) * S)))
        img = img.resize((D, D), Image.Resampling.LANCZOS)
        if w.get("icon"):
            s = max(10, round(L * 0.42))
            ic = icons.for_source(w["source"], s, color)
            img.alpha_composite(ic, (D // 2 - s // 2, D // 2 + round(L * 0.25)))
        return img

    def _digit_widget(self, theme, w, before, cx, cy, h, color):
        font = w.get("font") or "rajdhani"
        src = w["source"]
        n = DIGITS.get(src, 3)
        fw = max(4, round(h * 0.68))
        chars = "0123456789-" if src in WITH_DASH else "0123456789"
        frames = self.p._memo(("w-chiffres", font, h, w.get("color"), chars),
                              lambda: fnt.glyphs(font, (fw, h), color, chars))
        lst = self.frames(theme, frames)
        unit_ref, unit_w = 0, 0
        if src in PERCENT:
            pct = self.p._memo(("w-pct", font, h, w.get("color")),
                               lambda: fnt.glyphs(font, (round(h * 0.8), h), color, "%")[0])
            unit_ref, unit_w = self.image(theme, pct), pct.width
        space = round(h * 0.04)
        nref = self.data(theme, cr.number_data(src, n, lst, space, unit_ref, align=1))
        children, icon_w = [], 0
        if w.get("icon") and w.get("icon_pos") == "gauche":
            s = round(h * 0.8)
            ic = Image.new("RGBA", (s + round(h * 0.25), h), (0, 0, 0, 0))
            ic.alpha_composite(icons.for_source(src, s, color), (0, (h - s) // 2))
            children.append(self.image(theme, ic))
            icon_w = ic.width
        children.append(nref)
        box_w = icon_w + n * (fw + space) + unit_w + 4
        gref = self.group(theme, cr.flex_group(children, box_w, h))
        self.place(theme, before, gref, cx - box_w / 2, cy - h / 2)
        top = cy - h / 2
        if w.get("icon") and w.get("icon_pos") != "gauche":
            s = round(h * 0.8)
            above = w.get("icon_pos") == "dessus"
            iy = top - s - 4 if above else cy + h / 2 + 4
            self.place(theme, before, self.image(theme, icons.for_source(src, s, color)), cx - s / 2, iy)
            top = min(top, iy)
            bottom = max(cy + h / 2, iy + s)
        else:
            bottom = cy + h / 2
        return (cx - box_w / 2, top, box_w, bottom - top)

    # ---------------------------------------------------------- mise à l'échelle

    def scaled(self, theme, ref, s):
        """Copie de l'élément `ref` à l'échelle `s` (mémorisée par thème)."""
        key = (theme, ref, round(s, 3))
        if key in self._copies:
            return self._copies[key]
        out = self._scaled(theme, ref, s)
        self._copies[key] = out
        return out

    def _resize(self, img, s):
        return img.resize((max(1, round(img.width * s)), max(1, round(img.height * s))), Image.Resampling.LANCZOS)

    def _scaled(self, theme, ref, s):
        m = self.p.model
        ident, rtype = ref_split(ref)
        el = m.objects.get((rtype, ident))
        if el is None:
            return ref
        k = el.kind
        if k == "image":
            src = m.image(ref)
            if src is None:
                return ref
            img = self.p._memo(("échelle", el.offset, round(s, 3), id(src)), lambda: self._resize(src, s))
            return self.image(theme, img)
        if k == "liste":
            fr = m.frames(ref)
            if not fr:
                return ref
            frames = self.p._memo(("échelle-l", el.offset, round(s, 3), id(fr)),
                                  lambda: [self._resize(f, s) for f in fr])
            return self.frames(theme, frames)
        raw = bytearray(el.raw)
        f = el.fields
        if k == "nombre":
            struct.pack_into("<I", raw, 8, self.scaled(theme, f["ref"], s))
            struct.pack_into("<b", raw, 13, max(-128, min(127, round(f["space"] * s))))
            if f.get("unit") and len(raw) >= 20:
                struct.pack_into("<I", raw, 16, self.scaled(theme, f["unit"], s))
            return self.data(theme, bytes(raw))
        if k == "valeurs":
            struct.pack_into("<I", raw, 8, self.scaled(theme, f["ref"], s))
            return self.data(theme, bytes(raw))
        if k == "aiguille":
            struct.pack_into("<I", raw, 8, self.scaled(theme, f["ref"], s))
            struct.pack_into("<HH", raw, 20, round(f["px"] * s), round(f["py"] * s))
            return self.data(theme, bytes(raw))
        if k == "barre":
            struct.pack_into("<I", raw, 8, self.scaled(theme, f["ref"], s))
            struct.pack_into("<hhhhh", raw, 28, *(round(v * s) for v in (f["sx"], f["sy"], f["ex"], f["ey"], f["bw"])))
            return self.data(theme, bytes(raw))
        if k == "arc":
            struct.pack_into("<I", raw, 8, self.scaled(theme, f["ref"], s))
            struct.pack_into("<HH", raw, 28, round(f["px"] * s), round(f["py"] * s))
            return self.data(theme, bytes(raw))
        if k == "groupe":
            p = 44
            for cref, dx, dy in f["children"]:
                struct.pack_into("<I", raw, p, (round(dy * s) << 16) | (round(dx * s) & 0xFFFF))
                struct.pack_into("<I", raw, p + 4, self.scaled(theme, cref, s))
                p += 8
            if p + 4 <= len(raw):
                struct.pack_into("<HH", raw, p, round(f["h"] * s), round(f["w"] * s))
            return self.group(theme, bytes(raw))
        return ref                                   # texte, emplacements inconnus : inchangés
