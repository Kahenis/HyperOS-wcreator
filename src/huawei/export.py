"""
HyperOS-wcreator - export d'une création Xiaomi vers un cadran Huawei (.hwt).

Principe :
  * tout ce qui ne bouge pas (fond, décor, disques des compteurs, icônes…) est
    dessiné une fois dans une image de fond à la taille de l'écran Huawei ;
  * ce qui bouge est converti en éléments Huawei : aiguilles de l'heure et des
    données, chiffres de l'heure, des minutes, des secondes et du jour (avec
    les images de chiffres du cadran), jour de la semaine et mois (images),
    autres nombres (pas, cœur, calories, batterie…) en police du système ;
  * ce qui n'a pas d'équivalent connu est figé dans le fond, à sa valeur de
    démonstration, et signalé dans le rapport.
"""

import io
import zipfile
from xml.sax.saxutils import escape

import numpy as np
from PIL import Image, ImageDraw

from huawei import watchface as hw
from studio.library import hands as hnd
from studio.library.backgrounds import circle_preview

SCREENS = {"HWHD02": ("Huawei Watch GT 2 (46 mm)", 454), "HWHD01": ("Huawei Watch GT 2 (42 mm)", 390)}

HAND_CODES = {0x1108: hw.HAND_HOUR, 0x1110: hw.HAND_MINUTE, 0x1118: hw.HAND_SECOND,
              0x4108: hw.HAND_BATTERY, 0x2208: hw.HAND_HEART, 0x2110: hw.HAND_STEPS_PCT,
              0x2310: hw.HAND_CAL_PCT}
# plage de valeurs que la montre Huawei fait balayer à ses aiguilles de données
HAND_RANGE = {0x4108: (0, 100), 0x2110: (0, 100), 0x2310: (0, 100), 0x2208: (0, 200)}
DIGIT_CODES = {0x1108: (hw.IMG_HOUR24_T, hw.IMG_HOUR24_U), 0x1110: (hw.IMG_MIN_T, hw.IMG_MIN_U),
               0x1118: (hw.IMG_SEC_T, hw.IMG_SEC_U), 0x1218: (hw.IMG_DAY_T, hw.IMG_DAY_U)}
TEXT_CODES = {0x2108: hw.TXT_STEPS, 0x2308: hw.TXT_CALORIES, 0x2208: hw.TXT_HEART, 0x4108: hw.TXT_BATTERY,
              0x4208: hw.TXT_ALTITUDE, 0x3120: hw.TXT_TEMP, 0x3218: hw.TXT_TEMP_MAX, 0x3220: hw.TXT_TEMP_MIN}
VALUE_CODES = {0x1210: hw.IMG_MONTH, 0x1220: hw.IMG_WEEKDAY, 0x4108: hw.IMG_BATTERY_LEVEL}
STEPS = 0x2108
TIME = (0x1108, 0x1110, 0x1118)


def _scaled(img, k):
    return img.resize((max(1, round(img.width * k)), max(1, round(img.height * k))), Image.Resampling.LANCZOS)


def _frame_for(el, frames, v):
    vals = el.fields.get("values") or []
    idx = max([i for i, t in enumerate(vals) if v >= t] or [0]) if vals else int(v)
    return frames[min(idx, len(frames) - 1)]


def _main_color(frames):
    a = np.concatenate([np.asarray(f.convert("RGBA"), np.float32).reshape(-1, 4) for f in frames])
    a = a[a[:, 3] > 160]
    if not len(a):
        return (255, 255, 255)
    return tuple(int(v) for v in np.median(a[:, :3], axis=0))


class Exporter:
    def __init__(self, project, theme=0, screen="HWHD02"):
        self.p = project
        self.theme = theme
        self.screen = screen
        self.size = SCREENS[screen][1]
        self.k = self.size / 480
        self.report = []

    def _collect(self):
        m = self.p.model
        self.p.render(self.theme)                       # prépare images remplacées, plan, données
        found = []

        def pick(el, x, y):
            src = el.fields.get("source")
            if el.kind == "aiguille" and src in HAND_CODES:
                ok = True
            elif el.kind == "nombre" and (src in DIGIT_CODES or src in TEXT_CODES):
                ok = True
            elif el.kind == "valeurs" and src in VALUE_CODES:
                ok = True
            else:
                ok = False
            if ok:
                # images résolues tout de suite : les éléments ajoutés (widgets) ne vivent que pendant le rendu
                ref = el.fields.get("ref")
                res = {}
                if el.kind == "aiguille":
                    res["img"], res["pad"] = m.image(ref), m.hand_pad(ref)
                else:
                    res["frames"] = m.frames(ref) or []
                    if el.kind == "nombre":
                        res["number"] = m._number_image(el)
                el.fields["_export"] = res
                found.append((el, x, y))
            elif el.kind in ("nombre", "valeurs", "aiguille", "barre", "arc", "texte"):
                self._note(el)
            return ok

        m.collect = pick
        try:
            static = m.render(self.theme)
        finally:
            m.collect = None
        return static, found

    def _note(self, el):
        from xiaomi.sources import label
        kind = {"nombre": "nombre", "valeurs": "image selon une valeur", "aiguille": "aiguille",
                "barre": "barre de progression", "arc": "jauge en arc", "texte": "texte"}[el.kind]
        msg = f"{kind} « {label(el.fields.get('source', 0))} » figé(e) dans le fond (pas d'équivalent Huawei connu)"
        if msg not in self.report:
            self.report.append(msg)

    # ------------------------------------------------------------ éléments

    def _hands(self, w, items):
        m, k = self.p.model, self.k
        by_src = {}
        for el, x, y in items:
            by_src.setdefault(el.fields["source"], []).append((el, x, y))
        for src, lst in by_src.items():
            f0 = [e.fields for e, _, _ in lst]
            vmin = min(f["vstart"] for f in f0)

            def angle(v):
                best = min(lst, key=lambda t: 0 if t[0].fields["vstart"] <= v <= t[0].fields["vstart"] + t[0].fields["vrange"] else 1)
                f = best[0].fields
                return f["astart"] + (v - f["vstart"]) / max(f["vrange"], 1e-9) * f["arange"]

            if src in TIME:
                a0 = angle(vmin)
                a1 = a0 + 360.0
            else:
                lo, hi = HAND_RANGE[src]
                a0, a1 = angle(lo), angle(hi)
            # ombres d'abord, puis une seule image d'aiguille (celle de la valeur de démonstration)
            shadows, mains = [], []
            for el, x, y in lst:
                img = el.fields["_export"]["img"]
                if img is None:
                    continue
                (shadows if hnd.is_shadow(img) else mains).append((el, x, y, img))
            demo = m.value(src, fine=True)
            mains.sort(key=lambda t: 0 if t[0].fields["vstart"] <= demo < t[0].fields["vstart"] + t[0].fields["vrange"] else 1)
            seen = set()
            for el, x, y, img in shadows[:1] + mains[:1]:
                if id(img) in seen:
                    continue
                seen.add(id(img))
                f = el.fields
                pad = f["_export"]["pad"]
                cx, cy = (x + f["px"]) * k, (y + f["py"]) * k
                w.hand(_scaled(img, k), cx, cy, (f["px"] + pad) * k, f["py"] * k, HAND_CODES[src], a0, a1)
            if src not in TIME and len({id(t[3]) for t in mains}) > 1:
                self.report.append("aiguille à plusieurs images (effet de lumière) : une seule image gardée")

    def _numbers(self, w, items):
        k = self.k
        for el, x, y in items:
            f = el.fields
            src = f["source"]
            frames = f["_export"]["frames"]
            if not frames:
                continue
            codes = DIGIT_CODES.get(src) or (hw.IMG_STEPS_DIGITS if src == STEPS and len(frames) >= 10 else None)
            if codes:
                fw = frames[0].width
                sc = [_scaled(fr, k) for fr in frames[:10]]
                if src == STEPS:
                    msg = "pas en chiffres-images sur 5 positions (la GT2 peut afficher des zéros devant, ex. 08542)"
                    if msg not in self.report:
                        self.report.append(msg)
                for i, code in enumerate(codes):
                    w.images_by_value((x + i * (fw + f["space"])) * k, y * k, code, sc)
            else:
                img = f["_export"]["number"]
                bw, bh = (img.size if img else (frames[0].width * f["digits"], frames[0].height))
                al = f.get("align", 1)
                align = 1 if al in (2, "centre", "center") else 2 if al in (3, "droite", "right") else 0
                w.text(x * k, y * k, max(bw, frames[0].width * f["digits"]) * k, bh * k,
                       _main_color(frames[:10]), TEXT_CODES[src], align=align)
                msg = "nombres de données (pas, cœur…) en police de la montre (la police du cadran n'est pas reprise)"
                if msg not in self.report:
                    self.report.append(msg)

    def _values(self, w, items):
        k = self.k
        for el, x, y in items:
            f = el.fields
            frames = f["_export"]["frames"]
            if not frames:
                continue
            if f["source"] == 0x4108:                       # batterie : paliers 0, 10 … 100 %
                lst = [_frame_for(el, frames, v) for v in range(0, 101, 10)]
            elif f["source"] == 0x1210:                     # mois : 1 à 12
                lst = [None] + [_frame_for(el, frames, v) for v in range(1, 13)]
            else:                                           # jour : Huawei 1 = lundi … 7 = dimanche
                lst = [None] + [_frame_for(el, frames, v) for v in (1, 2, 3, 4, 5, 6, 0)]
            cache = {}
            sc = [None if fr is None else cache.setdefault(id(fr), _scaled(fr, k)) for fr in lst]
            w.images_by_value(x * k, y * k, VALUE_CODES[f["source"]], sc)

    # ------------------------------------------------------------ assemblage

    def build(self):
        static, found = self._collect()
        name = (self.p.settings.get("name") or self.p.original_name).strip()
        final = self.p.render(self.theme)
        preview = circle_preview(final, 250)
        w = hw.WatchfaceWriter(name, preview)
        bg = static.convert("RGBA").resize((self.size, self.size), Image.Resampling.LANCZOS)
        w.image(bg, 0, 0)
        hands = [t for t in found if t[0].kind == "aiguille"]
        nums = [t for t in found if t[0].kind == "nombre"]
        vals = [t for t in found if t[0].kind == "valeurs"]
        self._values(w, vals)
        self._numbers(w, nums)
        # aiguilles de données sous celles de l'heure
        self._hands(w, [t for t in hands if t[0].fields["source"] not in TIME])
        self._hands(w, [t for t in hands if t[0].fields["source"] in TIME])
        body = w.build()
        return self._package(name, body, final), w

    def _package(self, name, body, final):
        def jpg(img, size):
            buf = io.BytesIO()
            img.resize((size, size), Image.Resampling.LANCZOS).convert("RGB").save(buf, "JPEG", quality=90)
            return buf.getvalue()
        disc = Image.new("RGBA", final.size, (0, 0, 0, 255))
        mask = Image.new("L", final.size, 0)
        ImageDraw.Draw(mask).ellipse((0, 0, final.width - 1, final.height - 1), fill=255)
        disc.paste(final, (0, 0), mask)
        t = escape(name[:40])
        xml = ('<?xml version="1.0" encoding="UTF-8"?>\n<HwTheme>\n'
               f"  <title>{t}</title>\n  <title-cn>{t}</title-cn>\n  <author>HyperOS-wcreator</author>\n"
               f"  <designer/>\n  <screen>{self.screen}</screen>\n  <version>2.1.2</version>\n"
               "  <font>Default</font>\n  <font-cn>Default</font-cn>\n  <briefinfo/>\n</HwTheme>\n")
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("com.huawei.watchface", body)
            z.writestr("description.xml", xml.encode("utf-8"))
            z.writestr(zipfile.ZipInfo("preview/"), b"")
            z.writestr("preview/cover.jpg", jpg(disc, 960))
            z.writestr("preview/icon_small.jpg", jpg(disc, 390))
        return out.getvalue()


def export(project, theme=0, screen="HWHD02"):
    """Renvoie (octets du .hwt, rapport [messages])."""
    ex = Exporter(project, theme, screen)
    data, _w = ex.build()
    return data, ex.report
