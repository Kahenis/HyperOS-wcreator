"""
HyperOS-wcreator - projet de modification d'un cadran officiel en mode simple.

Le projet garde le resource.bin d'origine intact et une liste de réglages
(nom, fond, aiguilles, chiffres, décor). Les images modifiées sont toujours
recalculées à partir de l'origine : on peut changer d'avis sans dégrader le
cadran. L'aperçu se fait sans recompiler (les images sont injectées dans le
moteur d'aperçu) ; la compilation au format Xiaomi n'a lieu qu'à l'export.
"""

import copy
import json
import os
import random
import shutil


from PIL import Image

from studio.library import backgrounds as bg
from studio.library import fonts as fnt
from studio.library import hands as hnd
from studio import plan as pl
from xiaomi import create as cr
from xiaomi.edit import Editor
from xiaomi.model import FaceModel, ref_split
from xiaomi.sources import label as source_label

T_IMAGE, T_ARRAY = 2, 3
TIME_HANDS = {0x1108: "heure", 0x1110: "minute", 0x1118: "seconde"}
TIME_DIGITS = {0x1108, 0x1110}

DEFAULTS = {
    "name": "",
    "background": {"mode": "origine", "color": "#1a4dc1", "dark": None, "style": "radial",
                   "photo": None, "zoom": 1.0, "dx": 0.0, "dy": 0.0, "dial": None,
                   "bzoom": 1.0, "bdx": 0.0, "bdy": 0.0},
    "hands": {"style": "origine", "color": None, "seconds_color": None, "seconds_style": "assortie",
              "scale_h": 1.0, "scale_m": 1.0, "scale_s": 1.0},
    "digits": {"font": None, "color": None, "time": True, "others": True},
    "decor": {"color": None},
    # disposition : déplacements, éléments masqués, données changées
    "layout": {"linked": True, "all_styles": False, "moves": {}, "hidden": [], "sources": {}, "scales": {}},
    # widgets ajoutés (aiguille seule, chiffres seuls)
    "widgets": [],
}

PERCENT_SOURCES = [0x4108, 0x2110, 0x2310, 0x3128]
NUMBER_SOURCES = [0x2108, 0x2208, 0x2308, 0x4108, 0x2110, 0x2310, 0x3128, 0x4208]
OFFSCREEN = -2000


def _col(h):
    return bg.parse_color(h) if h else None


class PreviewModel(FaceModel):
    """Moteur d'aperçu dont certaines images sont remplacées à la volée."""

    def __init__(self, data):
        super().__init__(data)
        self.overrides = {}          # offset -> Image ; ("liste", offset) -> [Image]
        self.pads = {}               # offset d'image d'aiguille -> élargissement de chaque côté
        self.placer = None           # fonction (thème, index, ref, x, y) -> (x, y) ou None

    def place(self, theme, index, ref, x, y):
        return self.placer(theme, index, ref, x, y) if self.placer else (x, y)

    def render(self, theme=0, size=(480, 480)):
        planner = getattr(self, "planner", None)
        if planner is None:
            return super().render(theme, size)
        items, extra = planner(theme)
        self.objects.update(extra)
        try:
            canvas = Image.new("RGBA", size, (0, 0, 0, 255))
            for ref, x, y in items:
                self.draw(canvas, ref, x, y)
        finally:
            for k in extra:
                self.objects.pop(k, None)
        return canvas

    def hand_pad(self, ref):
        ident, rtype = ref_split(ref)
        el = self.objects.get((rtype, ident))
        return self.pads.get(el.offset, 0) if el is not None else 0

    def image(self, ref):
        ident, rtype = ref_split(ref)
        el = self.objects.get((rtype, ident))
        if el is not None and el.offset in self.overrides:
            return self.overrides[el.offset]
        return super().image(ref)

    def frames(self, ref):
        ident, rtype = ref_split(ref)
        el = self.objects.get((rtype, ident))
        if el is not None and ("liste", el.offset) in self.overrides:
            return self.overrides[("liste", el.offset)]
        return super().frames(ref)


class FaceProject:
    def __init__(self, data: bytes, settings=None, face_id=None, origin_label=""):
        self.original = bytes(data)
        self.model = PreviewModel(self.original)
        self.editor = Editor(self.original)
        self.origin_label = origin_label
        self.original_id = self.model.bin.face_id
        self.face_id = face_id or new_face_id()
        names = self.editor.names()
        self.original_name = names.get("fr_FR") or names.get("en_US") or self.original_id
        self.settings = copy.deepcopy(DEFAULTS)
        self.settings["name"] = self.original_name
        if settings:
            for k, v in settings.items():
                if isinstance(v, dict):
                    self.settings.setdefault(k, {}).update(v)
                else:
                    self.settings[k] = v
        self.settings["layout"]["all_styles"] = False   # remplacé par « Copier sur les autres styles »
        self._cache = {}
        self._analyse()

    # ------------------------------------------------------------ analyse

    def _el(self, ref):
        ident, rtype = ref_split(ref)
        return self.model.objects.get((rtype, ident))

    def _analyse(self):
        m = self.model
        self.themes = []
        n = 0
        for t in m.bin.themes:
            if not t.is_aod:
                n += 1
            label = f"Style {max(n, 1)}" + (" – toujours allumé" if t.is_aod else "")
            self.themes.append((t.index, label))
        # fonds : première image plein écran de chaque thème
        self.backgrounds = []
        for theme, items in m.layouts.items():
            for ref, x, y in items[:2]:
                el = self._el(ref)
                if el is not None and el.kind == "image" and el.fields["w"] >= 400 and el.fields["h"] >= 400:
                    if el.offset not in [b.offset for b in self.backgrounds]:
                        self.backgrounds.append(el)
                    break
        # aiguilles de l'heure
        self.hands = []                  # (rôle, élément aiguille, élément image)
        hand_imgs = set()
        for el in m.objects.values():
            if el.kind == "aiguille" and el.fields["source"] in TIME_HANDS:
                img = self._el(el.fields["ref"])
                if img is not None and img.kind == "image":
                    self.hands.append((TIME_HANDS[el.fields["source"]], el, img))
                    hand_imgs.add(img.offset)
        # listes de chiffres utilisées par des nombres
        self.digit_lists = {}            # offset -> (élément liste, est_heure)
        for el in m.objects.values():
            if el.kind == "nombre":
                lst = self._el(el.fields["ref"])
                if lst is not None and lst.kind == "liste" and lst.fields["count"] in (10, 11):
                    prev = self.digit_lists.get(lst.offset)
                    is_time = el.fields["source"] in TIME_DIGITS or (prev and prev[1])
                    self.digit_lists[lst.offset] = (lst, bool(is_time))
        bg_offsets = {b.offset for b in self.backgrounds}
        self.decor_images = [el for el in m.objects.values() if el.kind == "image"
                             and el.offset not in bg_offsets and el.offset not in hand_imgs]
        self.decor_lists = [el for el in m.objects.values() if el.kind == "liste"
                            and el.offset not in self.digit_lists]

    def _hand_style(self, role):
        h = self.settings["hands"]
        if role != "seconde":
            return h["style"]
        sec = h.get("seconds_style", "assortie")
        if sec == "assortie":                # trotteuse fine assortie aux aiguilles générées
            return h["style"] if h["style"] in hnd.STYLES else "origine"
        return sec

    # ------------------------------------------------------- disposition

    def _bbox(self, ref, x, y):
        el = self._el(ref)
        if el is None:
            return (x, y, 1, 1)
        k, f = el.kind, el.fields
        if k == "image":
            return (x, y, f["w"], f["h"])
        if k == "aiguille":
            img = self._el(f["ref"])
            w, h = (img.fields["w"], img.fields["h"]) if img is not None and img.kind == "image" else (10, 10)
            px, py = f["px"], f["py"]
            r = max(((cx - px) ** 2 + (cy - py) ** 2) ** 0.5 for cx in (0, w) for cy in (0, h))
            return (x + px - r, y + py - r, 2 * r, 2 * r)
        if k == "groupe" and f["w"] and f["h"]:
            return (x, y, f["w"], f["h"])
        if k in ("barre", "arc"):
            img = self._el(f.get("ref", 0))
            if img is not None and img.kind == "image":
                return (x, y, img.fields["w"], img.fields["h"])
        try:
            w, h = self.model.size_of(ref)
        except Exception:  # noqa: BLE001
            w, h = 20, 20
        if k == "groupe" and (not w or not h):
            boxes = [self._bbox(r, x + dx, y + dy) for r, dx, dy in f["children"]]
            if boxes:
                x0 = min(b[0] for b in boxes); y0 = min(b[1] for b in boxes)
                x1 = max(b[0] + b[2] for b in boxes); y1 = max(b[1] + b[3] for b in boxes)
                return (x0, y0, x1 - x0, y1 - y0)
        return (x, y, max(w, 1), max(h, 1))

    def _sources_of(self, ref, out):
        el = self._el(ref)
        if el is None:
            return out
        if "source" in el.fields and el.kind in ("nombre", "valeurs", "aiguille", "barre", "arc", "texte"):
            out.append(el)
        if el.kind == "groupe":
            for r, _, _ in el.fields["children"]:
                self._sources_of(r, out)
        return out

    def entries(self, theme):
        """Éléments de la disposition d'un thème : [dict(index, ref, x, y, key, bbox, kind, data)]."""
        cache = self.__dict__.setdefault("_entries", {})
        if theme in cache:
            return cache[theme]
        out, seen = [], {}
        for i, (ref, x, y) in enumerate(self.model.layouts.get(theme, [])):
            n = seen.get(ref, 0)
            seen[ref] = n + 1
            el = self._el(ref)
            data = self._sources_of(ref, [])
            bx, by, bw, bh = self._bbox(ref, x, y)
            x0, y0 = max(bx, -40), max(by, -40)
            x1, y1 = min(bx + bw, 520), min(by + bh, 520)
            out.append({"index": i, "ref": ref, "x": x, "y": y, "key": f"{ref:08x}#{n}",
                        "bbox": (x0, y0, max(1, x1 - x0), max(1, y1 - y0)), "kind": el.kind if el is not None else "?",
                        "data": data, "offset": self.model.layout_offsets[theme][i]})
        cache[theme] = out
        return out

    def components(self, theme):
        """Composants d'origine du thème + widgets ajoutés qui y apparaissent."""
        return self._orig_components(theme) + self._widget_components(theme)

    def _orig_components(self, theme):
        """
        Regroupe les éléments en composants déplaçables : un disque (image de
        40 à 260 px) et tout ce dont le centre tombe dedans forment un compteur.
        L'heure (aiguilles et chiffres de l'heure) et le fond plein écran sont à part.
        """
        cache = self.__dict__.setdefault("_components", {})
        if theme in cache:
            return cache[theme]
        ents = self.entries(theme)

        def is_time(e):
            return any(d.fields["source"] in TIME_HANDS for d in e["data"] if d.kind == "aiguille")

        def full(e):
            return e["kind"] == "image" and e["bbox"][2] >= 400 and e["bbox"][3] >= 400

        known = ("image", "groupe", "nombre", "valeurs", "aiguille", "barre", "arc", "texte")
        pool = [e for e in ents if not is_time(e) and not full(e)]
        # disques : images ou groupes d'images (sans donnée) de 40 à 260 px
        anchors = [e for e in pool if e["kind"] in ("image", "groupe") and not e["data"]
                   and 40 <= e["bbox"][2] <= 260 and 40 <= e["bbox"][3] <= 260]

        def center(b):
            return b[0] + b[2] / 2, b[1] + b[3] / 2

        def inside(pt, b):
            return b[0] <= pt[0] <= b[0] + b[2] and b[1] <= pt[1] <= b[1] + b[3]

        # ne garder que les disques les plus grands (un disque dans un disque en fait partie)
        anchors = [a for a in anchors if not any(o is not a and o["bbox"][2] * o["bbox"][3] > a["bbox"][2] * a["bbox"][3]
                                                 and inside(center(a["bbox"]), o["bbox"]) for o in anchors)]
        groups = {a["key"]: [a] for a in anchors}
        loose = []
        for e in pool:
            if e in anchors:
                continue
            c = center(e["bbox"])
            host = [a for a in anchors if inside(c, a["bbox"])
                    and e["bbox"][2] * e["bbox"][3] <= 2.6 * a["bbox"][2] * a["bbox"][3]]
            if host:
                best = min(host, key=lambda a: a["bbox"][2] * a["bbox"][3])
                groups[best["key"]].append(e)
            elif e["kind"] in known:
                # les segments d'une même aiguille (même donnée, même centre) vont ensemble
                srcs = sorted(d.fields["source"] for d in e["data"])
                twin = next((g for g in loose if srcs and sorted(d.fields["source"] for d in g[0]["data"]) == srcs
                             and abs(center(g[0]["bbox"])[0] - c[0]) < 8 and abs(center(g[0]["bbox"])[1] - c[1]) < 8),
                            None)
                if twin is not None:
                    twin.append(e)
                else:
                    loose.append([e])             # (emplacements inconnus isolés : ignorés)
        comps = []
        for members in list(groups.values()) + loose:
            data = [d for m in members for d in m["data"]]
            srcs = [d.fields["source"] for d in data]
            gauge = [d for d in data if d.kind in ("aiguille", "barre", "arc")]
            if gauge:
                name = "Compteur " + source_label(gauge[0].fields["source"]).lower()
            elif data:
                name = source_label(srcs[0])
                if name.startswith("Source"):
                    name = {"texte": "Texte", "valeurs": "Images selon la donnée"}.get(data[0].kind, "Élément")
            else:
                b = members[0]["bbox"]
                name = f"{'Décor' if members[0]['kind'] == 'image' else 'Groupe'} {int(b[2])}×{int(b[3])}"
            if any(s in TIME_DIGITS for s in srcs):
                name = "Heure (chiffres)"
            numbers = [d for d in data if d.kind == "nombre"]
            change = None
            if gauge and all(d.fields["source"] in PERCENT_SOURCES for d in gauge) and \
                    all(d.fields["source"] in PERCENT_SOURCES + NUMBER_SOURCES for d in numbers):
                change = "pourcentage"
            elif numbers and not gauge and all(d.fields["source"] in NUMBER_SOURCES for d in numbers):
                change = "nombre"
            x0 = min(m["bbox"][0] for m in members); y0 = min(m["bbox"][1] for m in members)
            x1 = max(m["bbox"][0] + m["bbox"][2] for m in members); y1 = max(m["bbox"][1] + m["bbox"][3] for m in members)
            comps.append({"id": members[0]["key"], "name": name, "keys": [m["key"] for m in members],
                          "bbox": (x0, y0, x1 - x0, y1 - y0), "change": change,
                          "data": [d for d in data if d.kind in ("nombre", "aiguille", "barre", "arc")],
                          "is_time": any(s in TIME_DIGITS for s in srcs)})
        # noms uniques
        count = {}
        for c in comps:
            count[c["name"]] = count.get(c["name"], 0) + 1
        num = {}
        for c in comps:
            if count[c["name"]] > 1:
                num[c["name"]] = num.get(c["name"], 0) + 1
                c["name"] = f"{c['name']} {num[c['name']]}"
        comps.sort(key=lambda c: (c["bbox"][1], c["bbox"][0]))
        cache[theme] = comps
        return comps

    # ------------------------------------------------------- widgets ajoutés

    def aod_of(self, theme):
        th = self.model.bin.themes
        return theme + 1 if theme + 1 < len(th) and th[theme + 1].is_aod and not th[theme].is_aod else None

    def widget_scope(self, w):
        return self._targets(w["theme"])

    def _targets(self, theme):
        """Thèmes concernés par une modification faite dans `theme` (tous les styles, toujours allumé)."""
        th = self.model.bin.themes
        lay = self.settings["layout"]
        if th[theme].is_aod:
            return [theme]
        base = [t.index for t in th if not t.is_aod] if lay.get("all_styles", True) else [theme]
        base = [theme] + [b for b in base if b != theme]
        out = list(base)
        if lay["linked"]:
            out += [a for a in (self.aod_of(b) for b in base) if a is not None]
        return out

    def _match(self, comp, theme):
        """Composant de `theme` qui correspond à `comp` (même nom, même endroit), ou None."""
        sx, sy, sw, sh = comp["bbox"]
        c0 = (sx + sw / 2, sy + sh / 2)
        best = None
        for c in self._orig_components(theme):
            if c["name"] != comp["name"]:
                continue
            x, y, w, h = c["bbox"]
            dist = abs(x + w / 2 - c0[0]) + abs(y + h / 2 - c0[1])
            if dist < 40 and (best is None or dist < best[0]):
                best = (dist, c)
        return best[1] if best else None

    def _each(self, theme, comp):
        """(thème, composant correspondant) pour chaque thème concerné."""
        for t in self._targets(theme):
            c = comp if t == theme else self._match(comp, t)
            if c is not None:
                yield t, c

    def other_styles(self, theme):
        th = self.model.bin.themes
        return [t.index for t in th if not t.is_aod and t.index != theme]

    def copy_to_other_styles(self, theme):
        """
        Recopie sur les autres styles ce qui a été fait sur `theme` : masquages,
        déplacements, tailles, données et widgets (et leur mode toujours allumé
        si la case est cochée). Renvoie le nombre de styles mis à jour.
        """
        import uuid
        linked = self.settings["layout"]["linked"]
        targets = self.other_styles(theme)
        for u in targets:
            pairs = [(theme, u)]
            a_src, a_dst = self.aod_of(theme), self.aod_of(u)
            if linked and a_src is not None and a_dst is not None:
                pairs.append((a_src, a_dst))
            for a, b in pairs:
                for comp in self._orig_components(a):
                    m = self._match(comp, b)
                    if m is None:
                        continue
                    self._hide_one(b, m, self.comp_hidden(a, comp))
                    dx, dy = self.move_of(a, comp["keys"][0])
                    self._move_one(b, m, dx, dy, True)
                    self._scale_one(b, m, self.scale_of(a, comp))
                    if comp["data"] and m["data"]:
                        self.set_comp_source(m, self.comp_source(comp))
            # widgets : ceux du style cible sont remplacés par une copie de ceux du style source
            self.settings["widgets"] = [w for w in self.settings["widgets"] if w["theme"] != u]
            for w in [w for w in self.settings["widgets"] if w["theme"] == theme]:
                nw = copy.deepcopy(w)
                nw.update(id=uuid.uuid4().hex[:8], theme=u, replaces=None)
                if w.get("replaces"):
                    src = next((c for c in self._orig_components(theme) if c["id"] == w["replaces"]), None)
                    m = self._match(src, u) if src else None
                    nw["replaces"] = m["id"] if m else None
                self.settings["widgets"].append(nw)
        return len(targets)

    def widget(self, wid):
        return next((w for w in self.settings["widgets"] if w["id"] == wid), None)

    def _widget_name(self, w):
        kind = "Aiguille" if w["kind"] == "aiguille" else "Chiffres"
        return f"{kind} – {source_label(w['source']).lower()}"

    def _widget_components(self, theme):
        out = []
        for w in self.settings["widgets"]:
            if theme not in self.widget_scope(w):
                continue
            out.append({"id": "w:" + w["id"], "name": self._widget_name(w), "keys": [], "widget": w["id"],
                        "bbox": self._widget_box(w), "change": "widget", "data": [], "is_time": False})
        return out

    def _widget_box(self, w):
        box = self.__dict__.get("_wboxes", {}).get(w["id"])
        if box:
            return box
        r = w["size"] + 8 if w["kind"] == "aiguille" else w["size"]
        return (w["cx"] - r, w["cy"] - r, 2 * r, 2 * r)

    def new_widget(self, theme, kind, **kw):
        import uuid
        w = dict(pl.WIDGET_DEFAULT)
        w.update(kind=kind, theme=theme, id=uuid.uuid4().hex[:8])
        if kind == "chiffres":
            w.update(size=34, icon_pos="gauche", source=0x2108)
        w.update(kw)
        self.settings["widgets"].append(w)
        return w

    def delete_widget(self, wid):
        self.settings["widgets"] = [w for w in self.settings["widgets"] if w["id"] != wid]

    def replacement_of(self, theme, comp):
        return next((w for w in self.settings["widgets"]
                     if w.get("replaces") == comp["id"] and w["theme"] == theme), None)

    def replace(self, theme, comp, kind):
        """Remplace un widget d'origine par une aiguille seule / des chiffres seuls (kind None : d'origine)."""
        old = self.replacement_of(theme, comp)
        if old is not None:
            self.delete_widget(old["id"])
        if kind is None:
            self.set_hidden(theme, comp, False)
            return None
        self.set_hidden(theme, comp, True)
        x, y, w, h = self.comp_bbox(theme, comp)
        src = self.comp_source(comp)
        choices = pl.HAND_SOURCES if kind == "aiguille" else pl.DIGIT_SOURCES
        if src not in choices:
            srcs = [d.fields.get("_src0", d.fields["source"]) for d in comp["data"]]
            src = next((c for c in srcs if c in choices), choices[0])
        size = max(20, round(min(w, h) * 0.40)) if kind == "aiguille" else max(16, min(48, round(min(w, h) * 0.28)))
        return self.new_widget(theme, kind, cx=round(x + w / 2), cy=round(y + h / 2), size=size,
                               source=src, replaces=comp["id"])

    def scale_of(self, theme, comp):
        sc = self.settings["layout"]["scales"]
        return float(sc.get(f"t{theme}:{comp['id']}", sc.get(comp["id"], 1.0)))

    def set_scale(self, theme, comp, s):
        for t, c in self._each(theme, comp):
            self._scale_one(t, c, s)

    def _scale_one(self, theme, comp, s):
        sc = self.settings["layout"]["scales"]
        for k in (comp["id"], f"t{theme}:{comp['id']}"):
            sc.pop(k, None)
        if abs(s - 1) > 1e-3:
            sc[self._lkey(theme, comp["id"])] = round(s, 3)

    def get_offset(self, theme, comp):
        if comp.get("widget"):
            w = self.widget(comp["widget"])
            return [w["cx"], w["cy"]]
        return list(self.move_of(theme, comp["keys"][0]))

    def set_offset(self, theme, comp, pos):
        if comp.get("widget"):
            w = self.widget(comp["widget"])
            box = self.__dict__.get("_wboxes", {}).pop(w["id"], None)
            if box:                                   # la boîte suit en attendant le prochain rendu
                self._wboxes[w["id"]] = (box[0] + pos[0] - w["cx"], box[1] + pos[1] - w["cy"], box[2], box[3])
            w["cx"], w["cy"] = int(pos[0]), int(pos[1])
        else:
            self.move_component(theme, comp, pos[0], pos[1], absolute=True)

    # ------------------------------------------------------------- plan

    def _plan(self):
        """Éléments neufs : widgets ajoutés et widgets d'origine mis à l'échelle."""
        p = pl.Plan(self)
        for theme in self.model.layouts:
            ents = self.entries(theme)
            before = next((e["index"] for e in ents if any(
                d.kind == "aiguille" and d.fields["source"] in TIME_HANDS for d in e["data"])), None)
            for w in self.settings["widgets"]:
                if w.get("hidden") or theme not in self.widget_scope(w):
                    continue
                box = p.widget(theme, w, before)
                if theme == w["theme"]:
                    p.bboxes[w["id"]] = box
            for comp in self._orig_components(theme):
                s = self.scale_of(theme, comp)
                if abs(s - 1) < 1e-3 or self.comp_hidden(theme, comp):
                    continue
                bx, by, bw, bh = self.comp_bbox(theme, comp)
                cx, cy = bx + bw / 2, by + bh / 2
                for key in comp["keys"]:
                    e = next((e for e in ents if e["key"] == key), None)
                    if e is None or self.hidden(theme, key):
                        continue
                    dx, dy = self.move_of(theme, key)
                    nref = p.scaled(theme, e["ref"], s)
                    p.retarget[(theme, e["index"])] = (nref, round(cx + (e["x"] + dx - cx) * s),
                                                      round(cy + (e["y"] + dy - cy) * s))
        self._wboxes = dict(p.bboxes)
        return p

    def _items(self, theme, p):
        """Disposition finale d'un thème : (ref, x, y) dans l'ordre d'affichage."""
        ents = self.entries(theme)
        extra = sorted(p.extra.get(theme, []), key=lambda t: len(ents) if t[0] is None else t[0])
        out, j = [], 0
        for e in ents:
            while j < len(extra) and extra[j][0] is not None and extra[j][0] <= e["index"]:
                out.append(extra[j][1:])
                j += 1
            if self.hidden(theme, e["key"]):
                continue
            if (theme, e["index"]) in p.retarget:
                out.append(p.retarget[(theme, e["index"])])
            else:
                dx, dy = self.move_of(theme, e["key"])
                out.append((e["ref"], e["x"] + dx, e["y"] + dy))
        out.extend(t[1:] for t in extra[j:])
        return out

    def _lkey(self, theme, key):
        return f"t{theme}:{key}"

    def move_of(self, theme, key):
        mv = self.settings["layout"]["moves"]
        return mv.get(f"t{theme}:{key}") or mv.get(key) or [0, 0]

    def hidden(self, theme, key):
        hid = self.settings["layout"]["hidden"]
        return f"t{theme}:{key}" in hid or key in hid

    def move_component(self, theme, comp, dx, dy, absolute=False):
        if comp.get("widget"):
            cur = self.get_offset(theme, comp)
            self.set_offset(theme, comp, [dx, dy] if absolute else [cur[0] + dx, cur[1] + dy])
            return
        for t, c in self._each(theme, comp):
            self._move_one(t, c, dx, dy, absolute)

    def _move_one(self, theme, comp, dx, dy, absolute):
        mv = self.settings["layout"]["moves"]
        for k in comp["keys"]:
            cur = [0, 0] if absolute else self.move_of(theme, k)
            new = [int(cur[0] + dx), int(cur[1] + dy)]
            lk = self._lkey(theme, k)
            if new == [0, 0]:
                mv.pop(lk, None)
            else:
                mv[lk] = new

    def set_hidden(self, theme, comp, hide):
        if comp.get("widget"):
            self.widget(comp["widget"])["hidden"] = bool(hide)
            return
        for t, c in self._each(theme, comp):
            self._hide_one(t, c, hide)

    def _hide_one(self, theme, comp, hide):
        hid = self.settings["layout"]["hidden"]
        for k in comp["keys"]:
            for lk in (self._lkey(theme, k), k, f"t{theme}:{k}"):
                while lk in hid:
                    hid.remove(lk)
            if hide:
                hid.append(self._lkey(theme, k))

    def comp_hidden(self, theme, comp):
        if comp.get("widget"):
            return bool(self.widget(comp["widget"]).get("hidden"))
        return all(self.hidden(theme, k) for k in comp["keys"])

    def reset_component(self, theme, comp):
        if comp.get("widget"):
            self.widget(comp["widget"])["hidden"] = False
            return
        old = self.replacement_of(theme, comp)
        if old is not None:
            self.delete_widget(old["id"])
        self.set_scale(theme, comp, 1.0)
        self.set_hidden(theme, comp, False)
        for t, c in self._each(theme, comp):
            for k in c["keys"]:
                for lk in (k, f"t{t}:{k}"):
                    self.settings["layout"]["moves"].pop(lk, None)
            for d in c["data"]:
                self.settings["layout"]["sources"].pop(str(d.ident), None)

    def comp_bbox(self, theme, comp):
        if comp.get("widget"):
            return self._widget_box(self.widget(comp["widget"]))
        x, y, w, h = comp["bbox"]
        s = self.scale_of(theme, comp)
        if abs(s - 1) > 1e-3:
            cx, cy = x + w / 2, y + h / 2
            x, y, w, h = cx - w * s / 2, cy - h * s / 2, w * s, h * s
        dx, dy = self.move_of(theme, comp["keys"][0])
        return (x + dx, y + dy, w, h)

    def source_choices(self, comp):
        if comp.get("widget"):
            w = self.widget(comp["widget"])
            return pl.HAND_SOURCES if w["kind"] == "aiguille" else pl.DIGIT_SOURCES
        if comp["change"] == "pourcentage":
            return PERCENT_SOURCES
        if comp["change"] == "nombre":
            return NUMBER_SOURCES
        return []

    def comp_source(self, comp):
        if comp.get("widget"):
            return self.widget(comp["widget"])["source"]
        if not comp["data"]:
            return None
        d = comp["data"][0]
        return int(self.settings["layout"]["sources"].get(str(d.ident), d.fields.get("_src0", d.fields["source"])))

    def set_comp_source(self, comp, code, theme=None):
        if comp.get("widget"):
            self.widget(comp["widget"])["source"] = int(code)
            return
        if theme is not None:
            for _t, c in self._each(theme, comp):
                self.set_comp_source(c, code)
            return
        src = self.settings["layout"]["sources"]
        for d in comp["data"]:
            orig = d.fields.get("_src0", d.fields["source"])
            if code == orig:
                src.pop(str(d.ident), None)
            else:
                src[str(d.ident)] = int(code)

    def clear_face(self, theme):
        """« Vider le cadran » : masque tout sauf l'heure, fond noir si le fond était d'origine."""
        for c in self.components(theme):
            if not c["is_time"]:
                self.set_hidden(theme, c, True)
        if self.settings["background"]["mode"] == "origine":
            self.settings["background"]["mode"] = "noir"

    def _placer(self):
        by_theme = {}

        def placer(theme, index, ref, x, y):
            if theme not in by_theme:
                by_theme[theme] = {e["index"]: e["key"] for e in self.entries(theme)}
            key = by_theme[theme].get(index)
            if key is None:
                return x, y
            if self.hidden(theme, key):
                return None
            dx, dy = self.move_of(theme, key)
            return x + dx, y + dy
        return placer

    def _apply_sources(self):
        src = self.settings["layout"]["sources"]
        for el in self.model.objects.values():
            if "source" in el.fields and el.kind in ("nombre", "valeurs", "aiguille", "barre", "arc", "texte"):
                orig = el.fields.setdefault("_src0", el.fields["source"])
                el.fields["source"] = int(src.get(str(el.ident), orig))

    def capabilities(self):
        return {
            "fond": bool(self.backgrounds),
            "aiguilles": any(r in ("heure", "minute") for r, _, _ in self.hands),
            "trotteuse": any(r == "seconde" for r, _, _ in self.hands),
            "chiffres": bool(self.digit_lists),
            "chiffres_heure": any(t for _, t in self.digit_lists.values()),
            "chiffres_autres": any(not t for _, t in self.digit_lists.values()),
            "decor": bool(self.decor_images or self.decor_lists),
        }

    # ------------------------------------------------------- remplacements

    def _memo(self, key, fn):
        if key not in self._cache:
            if len(self._cache) > 400:
                self._cache.clear()
            self._cache[key] = fn()
        return self._cache[key]

    def _orig_image(self, el):
        return FaceModel.image(self.model, (T_IMAGE << 24) | el.ident)

    def _orig_frames(self, el):
        return FaceModel.frames(self.model, (T_ARRAY << 24) | el.ident)

    def overrides(self):
        """offset -> Image (images) et ("liste", offset) -> [Image] d'après les réglages."""
        s = self.settings
        out = {}
        self.pads = {}
        # fond
        b = s["background"]
        zoomed = b["mode"] not in ("photo", "noir") and float(b.get("bzoom", 1.0)) > 1.001
        if b["mode"] != "origine" or zoomed:
            for el in self.backgrounds:
                size = (el.fields["w"], el.fields["h"])
                key = ("fond", el.offset, json.dumps(b, sort_keys=True))
                if b["mode"] == "origine":
                    fn = lambda el=el: self._orig_image(el)
                elif b["mode"] == "teinte":
                    fn = lambda el=el: bg.colorize_background(self._orig_image(el), _col(b["color"]), _col(b["dark"]))
                elif b["mode"] == "genere":
                    fn = lambda size=size: bg.make(b["style"], _col(b["color"]), _col(b["dark"]), size=size[0]).resize(size)
                elif b["mode"] == "noir":
                    fn = lambda size=size: Image.new("RGBA", size, (0, 0, 0, 255))
                elif b["mode"] == "cadran" and b.get("dial") and os.path.exists(bg.dial_path(b["dial"])):
                    fn = lambda size=size: bg.dial_image(b["dial"], size)
                elif b["mode"] == "photo" and b.get("photo") and os.path.exists(b["photo"]):
                    fn = lambda size=size: bg.fit_photo(b["photo"], size, b["zoom"], b["dx"], b["dy"])
                else:
                    continue
                if zoomed:
                    fn = lambda fn=fn: bg.zoom_crop(fn(), float(b["bzoom"]), float(b.get("bdx", 0)), float(b.get("bdy", 0)))
                out[el.offset] = self._memo(key, fn)
        # aiguilles
        h = s["hands"]
        for role, hand, img_el in self.hands:
            style = self._hand_style(role)
            color = _col(h["seconds_color"] if role == "seconde" else h["color"])
            scale = float(h.get({"heure": "scale_h", "minute": "scale_m"}.get(role, "scale_s"), 1.0))
            resized = abs(scale - 1) > 1e-3
            if style == "origine" and color is None and not resized:
                continue
            shadow = self._memo(("ombre?", img_el.offset), lambda img_el=img_el: hnd.is_shadow(self._orig_image(img_el)))
            size = (img_el.fields["w"], img_el.fields["h"])
            pivot = (hand.fields["px"], hand.fields["py"])
            key = ("aiguille", img_el.offset, role, style, h["color"], h["seconds_color"], round(scale, 3))
            orig_w = img_el.fields["w"]
            if style == "origine":
                src = self._memo(("orig", img_el.offset), lambda img_el=img_el: self._orig_image(img_el))
                pad = hnd.pad_needed(src, pivot, pivot[1] * scale, size, pivot) if scale > 1 else 0
            else:
                pad = hnd.style_pad(style, size, pivot, role, scale)
            if pad:
                self.pads[img_el.offset] = pad
            fsize, fpivot = (orig_w + 2 * pad, size[1]), (pivot[0] + pad, pivot[1])
            if shadow:
                if style == "origine":       # une ombre ne se recolore pas, mais suit la taille
                    fn = lambda img_el=img_el, pivot=pivot, scale=scale, fsize=fsize, fpivot=fpivot: \
                        hnd.rescale(self._orig_image(img_el), pivot, scale, fsize, fpivot)
                else:
                    fn = lambda style=style, role=role, scale=scale, fsize=fsize, fpivot=fpivot: \
                        hnd.make_shadow(style, fsize, fpivot, role, scale, fit_width=False)
            elif style == "origine":
                def fn(img_el=img_el, pivot=pivot, scale=scale, color=color, fsize=fsize, fpivot=fpivot):
                    img = hnd.rescale(self._orig_image(img_el), pivot, scale, fsize, fpivot)
                    return bg.tint(img, color) if color else img
            else:
                c = color
                if c is None and not style.startswith("img:"):
                    c = (255, 80, 60) if role == "seconde" else (255, 255, 255)
                fn = lambda style=style, c=c, role=role, scale=scale, fsize=fsize, fpivot=fpivot: \
                    hnd.make_hand(style, fsize, fpivot, c, role, scale=scale, fit_width=False)
            out[img_el.offset] = self._memo(key, fn)
        # chiffres
        d = s["digits"]
        for off, (lst, is_time) in self.digit_lists.items():
            if not (d["time"] if is_time else d["others"]):
                continue
            if not d["font"] and not d["color"]:
                continue
            chars = "0123456789-"[:lst.fields["count"]]
            size = (lst.fields["w"], lst.fields["h"])
            key = ("chiffres", off, d["font"], d["color"])
            if d["font"]:
                color = _col(d["color"]) or (255, 255, 255)
                fn = lambda size=size, color=color, chars=chars: fnt.glyphs(d["font"], size, color, chars)
            else:
                fn = lambda lst=lst: [bg.tint(f, _col(d["color"])) for f in self._orig_frames(lst)]
            out[("liste", off)] = self._memo(key, fn)
        # décor
        c = _col(s["decor"]["color"])
        if c:
            for el in self.decor_images:
                out[el.offset] = self._memo(("décor", el.offset, s["decor"]["color"]),
                                            lambda el=el: bg.tint(self._orig_image(el), c))
            for el in self.decor_lists:
                out[("liste", el.offset)] = self._memo(
                    ("décor", el.offset, s["decor"]["color"]),
                    lambda el=el: [bg.tint(f, c) for f in self._orig_frames(el)])
        return out

    # -------------------------------------------------------------- aperçu

    def render(self, theme=0, clock=None):
        self.model.overrides = self.overrides()
        self.model.pads = dict(self.pads)
        self._apply_sources()
        p = self._plan()
        self.model.overrides.update(p.images)
        self.model.planner = lambda t: (self._items(t, p), p.objects)
        self.model.clock = clock
        return self.model.render(theme)

    def apply_palette(self, name):
        fond, dark, aig, sec, chif, deco = bg.PALETTES[name]
        hx = bg.hex_color
        b = self.settings["background"]
        if b["mode"] == "origine":
            b["mode"] = "teinte"          # garde le dessin du cadran (graduations, compteurs…)
        b["color"], b["dark"] = hx(fond), hx(dark)
        self.settings["hands"]["color"] = hx(aig)
        self.settings["hands"]["seconds_color"] = hx(sec)
        self.settings["digits"]["color"] = hx(chif)
        self.settings["decor"]["color"] = hx(deco)

    def reset(self):
        name, blank = self.settings["name"], self.settings.get("vierge")
        self.settings = copy.deepcopy(DEFAULTS)
        self.settings["name"] = name
        self._blank_state(blank)

    def reset_layout(self):
        linked = self.settings["layout"]["linked"]
        self.settings["layout"] = copy.deepcopy(DEFAULTS["layout"])
        self.settings["layout"]["linked"] = linked
        self.settings["widgets"] = []
        self._blank_state(self.settings.get("vierge"), background=False)

    def _blank_state(self, blank, background=True):
        """Cadran vierge : « d'origine » veut dire l'état vierge (fond noir, modèle masqué)."""
        if not blank:
            return
        self.settings["vierge"] = blank
        self.settings["layout"]["hidden"] = list(blank["hidden"])
        if background:
            self.settings["background"]["mode"] = "noir"

    def is_modified(self):
        s = self.settings
        return (s["name"] != self.original_name or s["background"]["mode"] != "origine"
                or float(s["background"].get("bzoom", 1.0)) > 1.001
                or s["hands"]["style"] != "origine" or s["hands"]["color"] or s["hands"]["seconds_color"]
                or s["hands"].get("seconds_style", "assortie") != "assortie"
                or any(abs(s["hands"].get(k, 1.0) - 1) > 1e-3 for k in ("scale_h", "scale_m", "scale_s"))
                or s["digits"]["font"] or s["digits"]["color"] or s["decor"]["color"]
                or s["layout"]["moves"] or s["layout"]["hidden"] or s["layout"]["sources"]
                or s["layout"].get("scales") or s["widgets"])

    # ------------------------------------------------------------ export

    def build(self, progress=None) -> bytes:
        ed = Editor(self.original)
        ov = self.overrides()
        self.model.overrides = dict(ov)
        self.model.pads = dict(self.pads)
        self._apply_sources()
        p = self._plan()
        for theme in self.model.layouts:
            for e in self.entries(theme):
                if self.hidden(theme, e["key"]):
                    ed.move_layout(e["offset"], OFFSCREEN, OFFSCREEN)
                elif (theme, e["index"]) in p.retarget:
                    ref, x, y = p.retarget[(theme, e["index"])]
                    ed.set_layout(e["offset"], ref, x, y)
                else:
                    dx, dy = self.move_of(theme, e["key"])
                    if dx or dy:
                        ed.move_layout(e["offset"], e["x"] + dx, e["y"] + dy)
        for b in p.blocks:
            ed.add(b["theme"], b["rtype"], b["ident"], b["make"]())
        for theme, items in p.extra.items():
            for before, ref, x, y in items:
                ed.add(theme, 0, 0, cr.layout_block(ref, x, y), before)
        for ident, code in self.settings["layout"]["sources"].items():
            el = self.model.objects.get((7, int(ident)))
            if el is not None:
                ed.set_source(el.offset, int(code))
        total = len(ov) + 2
        for i, (key, value) in enumerate(ov.items()):
            if progress:
                progress(i, total)
            if isinstance(key, tuple):
                ed.replace_list(key[1], value)
            elif self.pads.get(key):
                ed.widen_hand(key, value, self.pads[key])
            else:
                ed.replace_image(key, value)
        name = (self.settings["name"] or self.original_name).strip()
        ed.set_name(name)
        ed.set_id(self.face_id)
        if progress:
            progress(total - 1, total)
        data = ed.build(update_previews=True)
        if progress:
            progress(total, total)
        return data

    def save(self, creations_dir, progress=None):
        """Écrit <nom>.face et le projet (origine + réglages) ; renvoie le chemin du .face."""
        data = self.build(progress)
        os.makedirs(creations_dir, exist_ok=True)
        name = safe_filename(self.settings["name"] or self.original_name)
        pdir = project_dir(creations_dir, self.face_id)
        os.makedirs(pdir, exist_ok=True)
        old = read_project(creations_dir, self.face_id)
        if old and old.get("file") and old["file"] != f"{name}.face":
            try:
                os.remove(os.path.join(creations_dir, old["file"]))
            except OSError:
                pass
        path = os.path.join(creations_dir, f"{name}.face")
        with open(path, "wb") as f:
            f.write(data)
        with open(os.path.join(pdir, "origine.bin"), "wb") as f:
            f.write(self.original)
        settings = copy.deepcopy(self.settings)
        photo = settings["background"].get("photo")
        if photo and os.path.exists(photo) and os.path.dirname(os.path.abspath(photo)) != os.path.abspath(pdir):
            ext = os.path.splitext(photo)[1] or ".png"
            dst = os.path.join(pdir, "photo" + ext)
            shutil.copyfile(photo, dst)
            settings["background"]["photo"] = dst
            self.settings["background"]["photo"] = dst
        dial = settings["background"].get("dial")
        if dial and not dial.startswith("lib:") and os.path.exists(dial) \
                and os.path.dirname(os.path.abspath(dial)) != os.path.abspath(pdir):
            dst = os.path.join(pdir, "cadran" + (os.path.splitext(dial)[1] or ".png"))
            shutil.copyfile(dial, dst)
            settings["background"]["dial"] = dst
            self.settings["background"]["dial"] = dst
        with open(os.path.join(pdir, "projet.json"), "w", encoding="utf-8") as f:
            json.dump({"file": f"{name}.face", "face_id": self.face_id, "origin": self.origin_label,
                       "original_id": self.original_id, "settings": settings}, f, ensure_ascii=False, indent=1)
        return path


# ---------------------------------------------------------------- outils

def new_face_id():
    """Identifiant à 12 chiffres commençant par 99 : ne se confond pas avec un cadran officiel (12…)."""
    return "99" + "".join(random.choice("0123456789") for _ in range(10))


def safe_filename(name):
    keep = "".join(c if c.isalnum() or c in " -_()'" else "_" for c in name).strip()
    return keep[:60] or "cadran"


def project_dir(creations_dir, face_id):
    return os.path.join(creations_dir, ".projets", face_id)


def read_project(creations_dir, face_id):
    p = os.path.join(project_dir(creations_dir, face_id), "projet.json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return None


def open_file(path, creations_dir=None):
    """Ouvre un .face/.bin ; si c'est une de nos créations, reprend l'origine et les réglages."""
    with open(path, "rb") as f:
        data = f.read()
    face_id = data[0x28:0x48].split(b"\0")[0].decode("ascii", "replace")
    if creations_dir:
        proj = read_project(creations_dir, face_id)
        orig = os.path.join(project_dir(creations_dir, face_id), "origine.bin")
        if proj and os.path.exists(orig):
            with open(orig, "rb") as f:
                return FaceProject(f.read(), proj.get("settings"), face_id, proj.get("origin", ""))
    if face_id.startswith("99") and len(face_id) == 12:
        return FaceProject(data, face_id=face_id, origin_label=os.path.basename(path))
    return FaceProject(data, origin_label=os.path.basename(path))


def thumbnail(data: bytes):
    """Miniature officielle (thème 0) et nom d'un resource.bin, sans tout analyser."""
    from xiaomi.binface import FaceBin
    from xiaomi import image as ximg
    fb = FaceBin(data)
    img = None
    for t in fb.themes:
        if t.preview:
            blk = fb.blocks[t.preview]
            img = ximg.decode(fb.data[t.preview:t.preview + blk.size])
            break
    ed = Editor.__new__(Editor)
    ed.model = type("M", (), {"bin": fb})()
    names = Editor.names(ed)
    return img, names.get("fr_FR") or names.get("en_US") or fb.face_id, fb.face_id




def rename_creation(creations_dir, path, new_name):
    """
    Renomme une création : nom affiché sur la montre (33 langues), nom du fichier
    et projet enregistré. L'identifiant ne change pas. Renvoie le nouveau chemin.
    """
    with open(path, "rb") as f:
        data = f.read()
    ed = Editor(data)
    ed.set_name(new_name)
    out = ed.build(update_previews=False)
    new_path = os.path.join(os.path.dirname(path), safe_filename(new_name) + ".face")
    tmp = new_path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(out)
    os.replace(tmp, new_path)
    if os.path.abspath(new_path) != os.path.abspath(path):
        os.remove(path)
    face_id = ed.bin.face_id
    proj = read_project(creations_dir, face_id)
    if proj:
        proj["file"] = os.path.basename(new_path)
        proj.setdefault("settings", {})["name"] = new_name
        with open(os.path.join(project_dir(creations_dir, face_id), "projet.json"), "w", encoding="utf-8") as f:
            json.dump(proj, f, ensure_ascii=False, indent=1)
    return new_path


# ---------------------------------------------------------------- cadran vierge

BLANK_AOD = {"aiguilles": "avec aiguilles seules", "vide": "sans aiguille", "aucun": "pas d'écran de veille"}


def new_blank(name, styles=1, aod="aiguilles"):
    """
    Cadran vierge : modèle intégré (cadran officiel analogique simple) réduit à
    ses aiguilles d'heure, fond noir. `styles` : 1 ou 2 ; `aod` : « aiguilles »
    (écran de veille avec les aiguilles), « vide » (écran de veille sans rien)
    ou « aucun » (pas d'écran de veille).
    """
    from studio.paths import asset
    from xiaomi.restructure import restructure
    with open(asset("modele_vierge.bin"), "rb") as f:
        base = f.read()
    plan = []
    for s in range(styles):
        label = f"样式{s + 1}"
        plan.append({"src": 0, "name": label, "aod": False})
        if aod != "aucun":
            plan.append({"src": 1, "name": label, "aod": True})
    p = FaceProject(restructure(base, plan), origin_label="Cadran vierge")
    for th in p.model.bin.themes:
        if th.is_aod and aod == "vide":                  # écran de veille vide : tout masqué
            p.settings["layout"]["hidden"] += [p._lkey(th.index, e["key"]) for e in p.entries(th.index)]
            continue
        for c in p.components(th.index):
            if not c["is_time"]:
                p._hide_one(th.index, c, True)
    p.settings["vierge"] = {"styles": styles, "aod": aod, "hidden": list(p.settings["layout"]["hidden"])}
    p.settings["background"]["mode"] = "noir"
    p.settings["name"] = name
    return p
