"""
HyperOS-wcreator - générateur du mode simplifié.

À partir de quelques choix (fond, style d'heure, couleurs, données à afficher),
ce module :
  1. dessine toutes les images nécessaires (fond, chiffres, aiguilles,
     étiquettes, jours de la semaine) avec Pillow ;
  2. écrit le projet .fprj correspondant, au format attendu par le compilateur
     EasyFace ;
  3. sait produire un aperçu approximatif du résultat.

Il ne dépend pas de l'interface Qt : il peut être testé seul.
"""

import json
import math
import os
from dataclasses import dataclass, field
from typing import Optional

import xmltodict
from PIL import Image, ImageDraw, ImageFont, ImageOps

from utils.faceid import newFaceId

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.dirname(HERE)
DEFAULT_FONT = os.path.join(SRC, "resources", "Inter.ttf")

# Codes modèles (FaceProject@DeviceType), cf. utils/project.py
DEVICE_IDS = {
    "xiaomi_watch_s5": "562",
    "xiaomi_watch_s4": "462",
    "xiaomi_watch_s3": "362",
    "xiaomi_watch_s1_pro": "4",
    "xiaomi_color_2/s1/s2": "3",
}

# Données proposées dans le mode simplifié.
#   nom de la source (sources.json), étiquette affichée, nombre de chiffres max
COMPLICATIONS = {
    "pas":        ("Current step count",       "PAS",    5),
    "coeur":      ("Heart rate",               "BPM",    3),
    "batterie":   ("Battery percent",          "BAT %",  3),
    "calories":   ("Active Calorie",           "KCAL",   4),
    "spo2":       ("OxygenSpO2 value",         "SpO2 %", 3),
    "stress":     ("Psychological stress",     "STRESS", 3),
    "sommeil":    ("Sleep Score",              "SOMMEIL", 3),
    "meteo":      ("Weather temp (C)",         "°C",     2),
    "pas_pct":    ("Current step (percent)",   "OBJ. %", 3),
    "debout":     ("Stand Up value",           "DEBOUT", 2),
}

COMPLICATION_LABELS = {
    "pas": "Nombre de pas",
    "coeur": "Fréquence cardiaque",
    "batterie": "Batterie (%)",
    "calories": "Calories actives",
    "spo2": "Oxygène dans le sang (SpO2)",
    "stress": "Stress",
    "sommeil": "Score de sommeil",
    "meteo": "Température (°C)",
    "pas_pct": "Objectif de pas (%)",
    "debout": "Heures debout",
}

SLOTS = ("haut", "bas", "gauche", "droite")
SLOT_LABELS = {"haut": "En haut", "bas": "En bas", "gauche": "À gauche", "droite": "À droite"}

WEEKDAYS = ["DIM", "LUN", "MAR", "MER", "JEU", "VEN", "SAM"]  # 0 = dimanche

FONT_WEIGHTS = {"Fin": b"Light", "Normal": b"Regular", "Demi-gras": b"SemiBold", "Gras": b"Bold"}


@dataclass
class SimpleFaceOptions:
    name: str
    device: str = "xiaomi_watch_s5"
    width: int = 480
    height: int = 480

    background_image: Optional[str] = None      # chemin d'une image, sinon couleur unie
    background_color: str = "#000000"
    ticks: bool = False                         # graduations autour du cadran

    time_style: str = "numerique"               # "numerique" ou "analogique"
    main_color: str = "#FFFFFF"
    accent_color: str = "#FF8A00"
    font_path: str = DEFAULT_FONT
    font_weight: str = "Demi-gras"
    show_date: bool = True                      # numérique : jour + date
    second_hand: bool = True                    # analogique : trotteuse

    complications: dict = field(default_factory=dict)  # emplacement -> clé COMPLICATIONS


# --------------------------------------------------------------------------
# Outils graphiques
# --------------------------------------------------------------------------

def _rgba(color, alpha=255):
    color = color.lstrip("#")
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4)) + (alpha,)


def _font(path, size, weight):
    font = ImageFont.truetype(path, size)
    try:
        font.set_variation_by_name(FONT_WEIGHTS.get(weight, b"Regular"))
    except Exception:
        pass  # police non variable : on garde la graisse d'origine
    return font


def _text_image(text, font, color, box_w=None, box_h=None):
    """Texte centré dans une boîte fixe (pour que tous les chiffres aient la même taille)."""
    l, t, r, b = font.getbbox(text)
    w, h = r - l, b - t
    box_w = box_w or w
    box_h = box_h or h
    img = Image.new("RGBA", (box_w, box_h), (0, 0, 0, 0))
    ImageDraw.Draw(img).text(((box_w - w) / 2 - l, (box_h - h) / 2 - t), text, font=font, fill=color)
    return img


def _digit_set(folder, prefix, font, color):
    """Dessine 0..9 dans des boîtes identiques. Renvoie (noms de fichiers, largeur, hauteur)."""
    boxes = [font.getbbox(str(d)) for d in range(10)]
    w = max(b[2] - b[0] for b in boxes) + 2
    h = max(b[3] - b[1] for b in boxes) + 2
    names = []
    for d in range(10):
        name = f"{prefix}_{d}.png"
        _text_image(str(d), font, color, w, h).save(os.path.join(folder, name))
        names.append(name)
    return names, w, h


def _hand(length, back, width, color, tip_round=True):
    """Aiguille verticale pointant vers le haut. Renvoie (image, pivot_x, pivot_y)."""
    w = width + 4
    h = length + back
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    x0, x1 = 2, 2 + width - 1
    d.rounded_rectangle((x0, 0, x1, h - 1), radius=width // 2 if tip_round else 0, fill=color)
    return img, w // 2, length


def _background(opt):
    W, H = opt.width, opt.height
    if opt.background_image:
        img = Image.open(opt.background_image).convert("RGBA")
        img = ImageOps.fit(img, (W, H), Image.Resampling.LANCZOS, centering=(0.5, 0.5))
    else:
        img = Image.new("RGBA", (W, H), _rgba(opt.background_color))

    if opt.ticks:
        d = ImageDraw.Draw(img)
        cx, cy, r = W / 2, H / 2, min(W, H) / 2
        for i in range(60):
            a = math.radians(i * 6)
            major = i % 5 == 0
            r1 = r - 8
            r2 = r - (34 if major else 18)
            width = 6 if major else 2
            color = _rgba(opt.accent_color if i == 0 else opt.main_color, 255 if major else 170)
            d.line((cx + r1 * math.sin(a), cy - r1 * math.cos(a),
                    cx + r2 * math.sin(a), cy - r2 * math.cos(a)), fill=color, width=width)
    return img


# --------------------------------------------------------------------------
# Widgets .fprj
# --------------------------------------------------------------------------

def _w_image(name, x, y, w, h, bitmap):
    return {"@Shape": "30", "@Name": name, "@Bitmap": bitmap, "@X": str(int(x)), "@Y": str(int(y)),
            "@Width": str(int(w)), "@Height": str(int(h)), "@Alpha": "255", "@Visible_Src": "0"}


def _w_number(name, x, y, w, h, digits, source, bitmaps, align=1, blanking=False, spacing=0):
    return {"@Shape": "32", "@Name": name, "@BitmapList": "|".join(bitmaps),
            "@X": str(int(x)), "@Y": str(int(y)), "@Width": str(int(w)), "@Height": str(int(h)),
            "@Alpha": "255", "@Visible_Src": "0", "@Digits": str(digits), "@Alignment": str(align),
            "@Value_Src": source, "@Spacing": str(spacing), "@Blanking": "1" if blanking else "0"}


def _w_imagelist(name, x, y, w, h, source, bitmaps):
    lst = "|".join(f"({i}):{b}" for i, b in enumerate(bitmaps))
    return {"@Shape": "31", "@Name": name, "@BitmapList": lst, "@X": str(int(x)), "@Y": str(int(y)),
            "@Width": str(int(w)), "@Height": str(int(h)), "@Alpha": "255", "@Alignment": "0",
            "@DefaultIndex": "0", "@Value_Src": source, "@Spacing": "0", "@Blanking": "0",
            "@Visible_Src": "0"}


def _w_analog(W, H, hr, mn, sec):
    d = {"@Shape": "27", "@Name": "aiguilles", "@X": "0", "@Y": "0", "@Width": str(W), "@Height": str(H),
         "@Alpha": "255", "@Visible_Src": "0", "@HourHandCorrection_En": "1", "@MinuteHandCorrection_En": "1",
         "@Background_ImageName": "", "@BgImage_rotate_xc": "0", "@BgImage_rotate_yc": "0",
         "@HourHand_ImageName": hr[0], "@HourImage_rotate_xc": str(hr[1]), "@HourImage_rotate_yc": str(hr[2]),
         "@MinuteHand_Image": mn[0], "@MinuteImage_rotate_xc": str(mn[1]), "@MinuteImage_rotate_yc": str(mn[2]),
         "@SecondHand_Image": "", "@SecondImage_rotate_xc": "0", "@SecondImage_rotate_yc": "0"}
    if sec:
        d.update({"@SecondHand_Image": sec[0], "@SecondImage_rotate_xc": str(sec[1]),
                  "@SecondImage_rotate_yc": str(sec[2])})
    return d


# --------------------------------------------------------------------------
# Génération
# --------------------------------------------------------------------------

def load_source_ids(device):
    with open(os.path.join(SRC, "data", "sources.json"), encoding="utf-8") as f:
        sources = json.load(f).get(device, [])
    return {s["string"]: s["id_fprj"] for s in sources}


def available_complications(device):
    ids = load_source_ids(device)
    return {k: v for k, v in COMPLICATIONS.items() if v[0] in ids}


def _slot_centers(opt):
    W, H = opt.width, opt.height
    if opt.time_style == "numerique":
        return {"haut": (W * .5, H * .17), "bas": (W * .5, H * .84),
                "gauche": (W * .30, H * .68), "droite": (W * .70, H * .68)}
    return {"haut": (W * .5, H * .26), "bas": (W * .5, H * .74),
            "gauche": (W * .25, H * .5), "droite": (W * .75, H * .5)}


def generate(opt: SimpleFaceOptions, parent_dir: str):
    """
    Crée le dossier du projet, ses images et son .fprj.
    :return: (chemin du .fprj, liste des éléments placés pour l'aperçu)
    """
    W, H = opt.width, opt.height
    folder = os.path.join(parent_dir, opt.name)
    images = os.path.join(folder, "images")
    os.makedirs(images, exist_ok=False)
    os.makedirs(os.path.join(folder, "output"), exist_ok=True)

    src = load_source_ids(opt.device)
    main = _rgba(opt.main_color)
    accent = _rgba(opt.accent_color)
    widgets = []
    layout = []  # (type, données) pour l'aperçu
    top_widgets, top_layout = [], []

    # Fond
    _background(opt).save(os.path.join(images, "fond.png"))
    widgets.append(_w_image("fond", 0, 0, W, H, "fond.png"))
    layout.append(("image", "fond.png", 0, 0))

    # Heure
    if opt.time_style == "numerique":
        big = _font(opt.font_path, int(H * .25), opt.font_weight)
        names, dw, dh = _digit_set(images, "h", big, main)
        colon = _text_image(":", big, accent)
        colon.save(os.path.join(images, "deux_points.png"))
        total = 4 * dw + colon.width + 8
        x0 = (W - total) / 2
        y0 = H * .40 - dh / 2
        widgets.append(_w_number("heures", x0, y0, 2 * dw, dh, 2, src["Hour"], names, align=2))
        cx = x0 + 2 * dw + 4
        widgets.append(_w_image("deux_points", cx, y0 + (dh - colon.height) / 2, colon.width, colon.height, "deux_points.png"))
        widgets.append(_w_number("minutes", cx + colon.width + 4, y0, 2 * dw, dh, 2, src["Minute"], names, align=0))
        layout += [("num", names, x0, y0, dw, "10"), ("image", "deux_points.png", cx, y0 + (dh - colon.height) / 2),
                   ("num", names, cx + colon.width + 4, y0, dw, "08")]

        if opt.show_date:
            small = _font(opt.font_path, int(H * .065), opt.font_weight)
            day_box = max(small.getbbox(d)[2] - small.getbbox(d)[0] for d in WEEKDAYS) + 4
            day_h = max(small.getbbox(d)[3] - small.getbbox(d)[1] for d in WEEKDAYS) + 4
            day_files = []
            for i, d in enumerate(WEEKDAYS):
                n = f"jour_{i}.png"
                _text_image(d, small, accent, day_box, day_h).save(os.path.join(images, n))
                day_files.append(n)
            dnames, ddw, ddh = _digit_set(images, "d", small, main)
            gap = 10
            total = day_box + gap + 2 * ddw
            dx = (W - total) / 2
            dy = y0 + dh + H * .03
            widgets.append(_w_imagelist("jour_semaine", dx, dy, day_box, day_h, src["Week"], day_files))
            widgets.append(_w_number("date", dx + day_box + gap, dy + (day_h - ddh) / 2, 2 * ddw, ddh, 2,
                                     src["Day"], dnames, align=0))
            layout += [("image", day_files[5], dx, dy), ("num", dnames, dx + day_box + gap, dy + (day_h - ddh) / 2, ddw, "27")]
    else:
        R = min(W, H) / 2
        hr = _hand(int(R * .50), int(R * .08), max(8, int(R * .055)), main)
        mn = _hand(int(R * .78), int(R * .10), max(6, int(R * .038)), main)
        hr[0].save(os.path.join(images, "aiguille_heures.png"))
        mn[0].save(os.path.join(images, "aiguille_minutes.png"))
        sec = None
        if opt.second_hand:
            s = _hand(int(R * .86), int(R * .16), max(3, int(R * .014)), accent)
            s[0].save(os.path.join(images, "trotteuse.png"))
            sec = ("trotteuse.png", s[1], s[2])
        # cache central
        cap_r = max(8, int(R * .045))
        cap = Image.new("RGBA", (cap_r * 2, cap_r * 2), (0, 0, 0, 0))
        ImageDraw.Draw(cap).ellipse((0, 0, cap_r * 2 - 1, cap_r * 2 - 1), fill=accent)
        cap.save(os.path.join(images, "centre.png"))
        # les aiguilles sont ajoutées après les données, pour passer au-dessus
        top_widgets = [_w_analog(W, H, ("aiguille_heures.png", hr[1], hr[2]),
                                 ("aiguille_minutes.png", mn[1], mn[2]), sec),
                       _w_image("centre", W / 2 - cap_r, H / 2 - cap_r, cap_r * 2, cap_r * 2, "centre.png")]
        top_layout = [("analog", hr, mn, (s[0], s[1], s[2]) if sec else (None, 0, 0)),
                      ("image", "centre.png", W / 2 - cap_r, H / 2 - cap_r)]

    # Données (complications)
    comp_keys = [k for k in opt.complications.values() if k]
    if comp_keys:
        val_font = _font(opt.font_path, int(H * .07), opt.font_weight)
        lab_font = _font(opt.font_path, int(H * .035), "Demi-gras")
        cnames, cw, ch = _digit_set(images, "c", val_font, main)
        centers = _slot_centers(opt)
        demo = {"pas": "8542", "coeur": "72", "batterie": "85", "calories": "320", "spo2": "98",
                "stress": "24", "sommeil": "81", "meteo": "12", "pas_pct": "85", "debout": "6"}
        for slot in SLOTS:
            key = opt.complications.get(slot)
            if not key:
                continue
            source_name, label, digits = COMPLICATIONS[key]
            if source_name not in src:
                continue
            cx, cy = centers[slot]
            lab = _text_image(label, lab_font, accent)
            lab_name = f"label_{slot}.png"
            lab.save(os.path.join(images, lab_name))
            ly = cy - (lab.height + 4 + ch) / 2
            widgets.append(_w_image(f"label_{slot}", cx - lab.width / 2, ly, lab.width, lab.height, lab_name))
            nw = digits * cw
            ny = ly + lab.height + 4
            widgets.append(_w_number(f"valeur_{slot}", cx - nw / 2, ny, nw, ch, digits,
                                     src[source_name], cnames, align=1, blanking=True))
            layout.append(("image", lab_name, cx - lab.width / 2, ly))
            layout.append(("num_center", cnames, cx, ny, cw, demo.get(key, "0")))

    widgets += top_widgets
    layout += top_layout

    # Projet .fprj
    fprj = {"FaceProject": {"@DeviceType": DEVICE_IDS.get(opt.device, "562"), "@Id": newFaceId(),
                            "Screen": {"@Title": opt.name, "@Bitmap": "", "Widget": widgets}}}
    path = os.path.join(folder, f"{opt.name}.fprj")
    with open(path, "w", encoding="utf-8") as f:
        f.write(xmltodict.unparse(fprj, pretty=True))
    return path, layout


def render_preview(opt: SimpleFaceOptions, folder: str, layout) -> Image.Image:
    """Aperçu approximatif (heure fictive 10:08), masqué à la forme ronde de l'écran."""
    W, H = opt.width, opt.height
    images = os.path.join(folder, "images")
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 255))

    def paste(name, x, y):
        im = Image.open(os.path.join(images, name)).convert("RGBA")
        canvas.alpha_composite(im, (int(x), int(y)))

    for item in layout:
        kind = item[0]
        if kind == "image":
            paste(item[1], item[2], item[3])
        elif kind == "num":
            _, names, x, y, dw, value = item
            for i, ch in enumerate(value):
                paste(names[int(ch)], x + i * dw, y)
        elif kind == "num_center":
            _, names, cx, y, dw, value = item
            x = cx - len(value) * dw / 2
            for i, ch in enumerate(value):
                paste(names[int(ch)], x + i * dw, y)
        elif kind == "analog":
            _, hr, mn, sec = item
            for (img, px, py), angle in ((hr, (10 + 8 / 60) * 30), (mn, 8 * 6), (sec, 36 * 6)):
                if img is None:
                    continue
                # pivote autour du pivot, puis place le pivot au centre de l'écran
                big = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                big.alpha_composite(img, (int(W / 2 - px), int(H / 2 - py)))
                canvas.alpha_composite(big.rotate(-angle, center=(W / 2, H / 2), resample=Image.Resampling.BICUBIC))

    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, W - 1, H - 1), fill=255)
    out = Image.new("RGBA", (W, H), (30, 30, 30, 255))
    out.paste(canvas, (0, 0), mask)
    return out
