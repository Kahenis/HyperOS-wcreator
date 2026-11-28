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


from studio.library import backgrounds as bg
from studio.library import fonts as fnt
from studio.library import hands as hnd
from xiaomi.edit import Editor
from xiaomi.model import FaceModel, ref_split

T_IMAGE, T_ARRAY = 2, 3
TIME_HANDS = {0x1108: "heure", 0x1110: "minute", 0x1118: "seconde"}
TIME_DIGITS = {0x1108, 0x1110}

DEFAULTS = {
    "name": "",
    "background": {"mode": "origine", "color": "#1a4dc1", "dark": None, "style": "radial",
                   "photo": None, "zoom": 1.0, "dx": 0.0, "dy": 0.0, "dial": None},
    "hands": {"style": "origine", "color": None, "seconds_color": None, "seconds_style": "assortie",
              "scale_h": 1.0, "scale_m": 1.0, "scale_s": 1.0},
    "digits": {"font": None, "color": None, "time": True, "others": True},
    "decor": {"color": None},
}


def _col(h):
    return bg.parse_color(h) if h else None


class PreviewModel(FaceModel):
    """Moteur d'aperçu dont certaines images sont remplacées à la volée."""

    def __init__(self, data):
        super().__init__(data)
        self.overrides = {}          # offset -> Image ; ("liste", offset) -> [Image]
        self.pads = {}               # offset d'image d'aiguille -> élargissement de chaque côté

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
        if b["mode"] != "origine":
            for el in self.backgrounds:
                size = (el.fields["w"], el.fields["h"])
                key = ("fond", el.offset, json.dumps(b, sort_keys=True))
                if b["mode"] == "teinte":
                    fn = lambda el=el: bg.colorize_background(self._orig_image(el), _col(b["color"]), _col(b["dark"]))
                elif b["mode"] == "genere":
                    fn = lambda size=size: bg.make(b["style"], _col(b["color"]), _col(b["dark"]), size=size[0]).resize(size)
                elif b["mode"] == "cadran" and b.get("dial") and os.path.exists(bg.dial_path(b["dial"])):
                    fn = lambda size=size: bg.dial_image(b["dial"], size)
                elif b["mode"] == "photo" and b.get("photo") and os.path.exists(b["photo"]):
                    fn = lambda size=size: bg.fit_photo(b["photo"], size, b["zoom"], b["dx"], b["dy"])
                else:
                    continue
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
        name = self.settings["name"]
        self.settings = copy.deepcopy(DEFAULTS)
        self.settings["name"] = name

    def is_modified(self):
        s = self.settings
        return (s["name"] != self.original_name or s["background"]["mode"] != "origine"
                or s["hands"]["style"] != "origine" or s["hands"]["color"] or s["hands"]["seconds_color"]
                or s["hands"].get("seconds_style", "assortie") != "assortie"
                or any(abs(s["hands"].get(k, 1.0) - 1) > 1e-3 for k in ("scale_h", "scale_m", "scale_s"))
                or s["digits"]["font"] or s["digits"]["color"] or s["decor"]["color"])

    # ------------------------------------------------------------ export

    def build(self, progress=None) -> bytes:
        ed = Editor(self.original)
        ov = self.overrides()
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


