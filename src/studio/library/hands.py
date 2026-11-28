"""
HyperOS-wcreator - bibliothèque d'aiguilles.

Chaque aiguille est dessinée dans le cadre exact de l'image d'origine (largeur,
hauteur, point de pivot) : la pointe vers le haut, le pivot là où la montre
fait tourner l'image. On dessine en 4× puis on réduit, pour des bords lisses.
"""

import json
import os
from functools import lru_cache

from PIL import Image, ImageDraw

from studio.paths import asset

SS = 4  # suréchantillonnage

# clé : (nom affiché, description courte)
STYLES = {
    "baton": ("Bâton", "Simple et lisible"),
    "glaive": ("Glaive", "Effilée vers la pointe"),
    "feuille": ("Feuille", "Galbée, classique"),
    "dauphine": ("Dauphine", "Losange allongé, montre habillée"),
    "fleche": ("Flèche", "Tige fine et pointe en flèche"),
    "squelette": ("Squelette", "Contour évidé"),
    "sport": ("Sport", "Large, avec insert lumineux"),
    "aiguille": ("Fine", "Trait très fin"),
}

# proportion de la largeur disponible utilisée par chaque type d'aiguille
WIDTH = {"heure": 0.6, "minute": 0.5, "seconde": 0.35}
# et au plus cette fraction de la longueur (évite les aiguilles trapues sur les grands cadres)
SLIM = {"heure": 0.075, "minute": 0.05, "seconde": 0.02}
# longueur de la pointe (fraction de la distance pivot → haut de l'image) : l'heure est plus courte
REACH = {"heure": 0.62, "minute": 0.92, "seconde": 0.96}


def _lighter(color, k=0.55):
    r, g, b = color[:3]
    return (int(r + (255 - r) * k), int(g + (255 - g) * k), int(b + (255 - b) * k), 255)


def _darker(color, k=0.45):
    r, g, b = color[:3]
    return (int(r * (1 - k)), int(g * (1 - k)), int(b * (1 - k)), 255)


# ------------------------------------------------------------ aiguilles en images

@lru_cache(maxsize=1)
def _catalog():
    try:
        with open(asset("aiguilles", "catalogue.json"), encoding="utf-8") as f:
            return json.load(f)
    except OSError:
        return {}


def library():
    """Aiguilles en images livrées avec l'application : [(clé « img:nom », libellé)]."""
    return [(f"img:{name}", f"Aiguille {i}") for i, name in enumerate(sorted(_catalog()), 1)
            if os.path.exists(asset("aiguilles", name + ".png"))]


@lru_cache(maxsize=96)
def load_image(key):
    """(image pointe en haut, (px, py) du pivot) d'une aiguille de la bibliothèque."""
    name = key[4:]
    img = Image.open(asset("aiguilles", name + ".png")).convert("RGBA")
    px, py = _catalog()[name]
    return img, (px, py)


def place(img, src_pivot, size, pivot, length, fit_width=True):
    """
    Pose `img` (pointe en haut, pivot `src_pivot`) dans un cadre `size` dont le
    pivot est `pivot`, avec une longueur pointe→pivot de `length` pixels. Si
    l'aiguille est plus large que le cadre, elle est réduite pour tenir entière.
    """
    w, h = size
    px, py = pivot
    spx, spy = src_pivot
    s = length / max(spy, 1)
    if fit_width:
        left, right = spx * s, (img.width - spx) * s
        room = min(px, w - px)
        if max(left, right) > room:
            s *= room / max(left, right)
    scaled = img.resize((max(1, round(img.width * s)), max(1, round(img.height * s))), Image.Resampling.LANCZOS)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    layer.paste(scaled, (round(px - spx * s), round(py - spy * s)))   # ce qui dépasse du cadre est coupé
    out.alpha_composite(layer)
    return out


def pad_needed(src, src_pivot, length, size, pivot):
    """
    Marge (en pixels, de chaque côté) à ajouter au cadre pour que l'aiguille
    `src`, posée avec la longueur `length`, y tienne en entier.
    """
    import math
    w = size[0]
    px = pivot[0]
    s = length / max(src_pivot[1], 1)
    need = max(src_pivot[0], src.width - src_pivot[0]) * s
    room = min(px, w - px)
    return max(0, math.ceil(need - room) + 1)


def style_pad(style, size, pivot, role="minute", scale=1.0):
    """Marge nécessaire pour une aiguille de la bibliothèque (0 pour les styles dessinés)."""
    if not style.startswith("img:"):
        return 0
    src, src_pivot = load_image(style)
    return pad_needed(src, src_pivot, hand_length(pivot, role, scale), size, pivot)


def hand_length(pivot, role, scale):
    return min(pivot[1] - 1, (pivot[1] - 2) * REACH.get(role, 0.9) * scale)


def rescale(img, pivot, scale, size=None, new_pivot=None):
    """Agrandit ou réduit une aiguille existante autour de son pivot (cadre éventuellement élargi)."""
    if abs(scale - 1) < 1e-3 and size is None:
        return img
    return place(img, pivot, size or img.size, new_pivot or pivot, pivot[1] * scale, fit_width=False)


def make_hand(style, size, pivot, color, role="minute", accent=None, scale=1.0, fit_width=True):
    """
    style : clé de STYLES ou « img:… » ; size : (largeur, hauteur) de l'image d'origine ;
    pivot : (px, py) ; color : (r, g, b) ou None (couleurs de l'image) ;
    role : "heure", "minute" ou "seconde" ; scale : taille relative (1 = normale).
    """
    w, h = size
    px, py = pivot
    if style.startswith("img:"):
        src, src_pivot = load_image(style)
        out = place(src, src_pivot, size, pivot, hand_length(pivot, role, scale), fit_width)
        if color is not None:
            from studio.library.backgrounds import tint
            out = tint(out, color)
        return out
    color = color or (255, 255, 255)
    col = tuple(color[:3]) + (255,)
    acc = tuple(accent[:3]) + (255,) if accent else _lighter(col)
    W, H, PX, PY = w * SS, h * SS, px * SS, py * SS
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    half_room = min(PX, W - PX)                       # demi-largeur disponible autour du pivot
    tip = max(SS, PY - (PY - 2 * SS) * REACH.get(role, 0.9) * scale)  # ordonnée de la pointe
    L = PY - tip
    tail = min(H - 2 * SS, PY + L * (0.22 if role == "seconde" else 0.12))
    hw = max(SS * 1.2, min(half_room * WIDTH.get(role, 0.5), L * SLIM.get(role, 0.05)))
    if role == "seconde" or style == "aiguille":
        hw = max(SS * 1.0, min(hw, half_room * 0.3, SS * 3))

    def poly(points, fill=None, outline=None, width=0):
        d.polygon([(PX + x, y) for x, y in points], fill=fill, outline=outline, width=int(width))

    if style in ("baton", "aiguille") or role == "seconde":
        r = hw
        d.rounded_rectangle((PX - hw, tip, PX + hw, tail), radius=r, fill=col)
    elif style == "glaive":
        poly([(-hw, tail), (-hw, PY - L * 0.15), (0, tip), (hw, PY - L * 0.15), (hw, tail)], fill=col)
    elif style == "feuille":
        pts = []
        steps = 40
        for i in range(steps + 1):                     # flanc gauche, du pivot à la pointe
            t = i / steps
            y = PY - L * t
            x = -hw * (4 * t * (1 - t)) ** 0.8 * 1.15 - hw * 0.25 * (1 - t)
            pts.append((max(-half_room, x), y))
        right = [(-x, y) for x, y in reversed(pts)]
        poly([(-hw * 0.25, tail)] + pts + right + [(hw * 0.25, tail)], fill=col)
    elif style == "dauphine":
        poly([(0, tail), (-hw, PY - L * 0.28), (0, tip), (hw, PY - L * 0.28)], fill=col)
        poly([(0, PY - L * 0.28), (0, tip), (hw, PY - L * 0.28)], fill=_darker(col, 0.25))
    elif style == "fleche":
        shaft = max(SS * 1.2, hw * 0.28)
        head_h = min(L * 0.22, hw * 3.2)
        d.rounded_rectangle((PX - shaft, tip + head_h * 0.8, PX + shaft, tail), radius=shaft, fill=col)
        poly([(-hw, tip + head_h), (0, tip), (hw, tip + head_h), (0, tip + head_h * 0.7)], fill=col)
    elif style == "squelette":
        ow = max(SS * 1.5, hw * 0.28)
        outer = [(-hw, PY - L * 0.08), (-hw, PY - L * 0.75), (0, tip), (hw, PY - L * 0.75), (hw, PY - L * 0.08)]
        poly(outer, outline=col, width=ow)
        d.line([(PX, PY), (PX, PY - L * 0.08)], fill=col, width=int(ow))
        d.rounded_rectangle((PX - ow / 2, PY - L * 0.08, PX + ow / 2, tail), radius=ow / 2, fill=col)
    elif style == "sport":
        d.rounded_rectangle((PX - hw, tip, PX + hw, tail), radius=hw * 0.35, fill=col)
        ins = hw * 0.45
        d.rounded_rectangle((PX - ins, tip + hw * 0.8, PX + ins, PY - L * 0.25), radius=ins, fill=acc)
    else:
        raise ValueError(f"style d'aiguille inconnu : {style}")

    # capuchon central
    cap = min(half_room * 0.9, max(hw * 1.6, SS * 5)) if role != "seconde" else min(half_room * 0.7, SS * 6)
    d.ellipse((PX - cap, PY - cap, PX + cap, PY + cap), fill=col)
    if role == "seconde":
        d.ellipse((PX - cap * 0.45, PY - cap * 0.45, PX + cap * 0.45, PY + cap * 0.45), fill=(20, 20, 20, 255))

    return img.resize((w, h), Image.Resampling.LANCZOS)


def is_shadow(img):
    """Image d'ombre portée (sombre et floue) accompagnant certaines aiguilles."""
    import numpy as np
    a = np.asarray(img.convert("RGBA"), np.float32)
    mask = a[..., 3] > 16
    if not mask.any():
        return False
    lum = (a[..., :3].mean(-1))[mask].mean()
    soft = ((a[..., 3] > 16) & (a[..., 3] < 200)).sum() / mask.sum()
    return lum < 50 and soft > 0.4


def make_shadow(style, size, pivot, role, scale=1.0, fit_width=True):
    """Ombre douce correspondant à une aiguille générée."""
    from PIL import ImageFilter
    hand = make_hand(style, size, pivot, (0, 0, 0), role, scale=scale, fit_width=fit_width)
    alpha = hand.getchannel("A").point(lambda v: v * 0.55).filter(ImageFilter.GaussianBlur(3))
    out = Image.new("RGBA", size, (0, 0, 0, 0))
    out.putalpha(alpha)
    return out


def preview(style, color=(255, 255, 255), size=96, bg=None):
    """Vignette d'un style : heure + minute à 10:08 sur un petit cadran."""
    big = 480
    if bg is None:
        bg = (222, 218, 208) if style.startswith("img:") else (28, 28, 32)   # fond clair : aiguilles noires visibles
    face = Image.new("RGBA", (big, big), bg + (255,))
    d = ImageDraw.Draw(face)
    for i in range(12):
        import math
        a = math.radians(i * 30)
        r1, r2 = 225, 200 if i % 3 == 0 else 212
        d.line([(240 + r1 * math.sin(a), 240 - r1 * math.cos(a)), (240 + r2 * math.sin(a), 240 - r2 * math.cos(a))],
               fill=(120, 120, 130, 255), width=6 if i % 3 == 0 else 3)
    w = 110 if style.startswith("img:") else 44
    for role, ang in (("heure", 304), ("minute", 48)):
        hand = make_hand(style, (w, 480), (w // 2, 240), None if style.startswith("img:") else color, role)
        layer = Image.new("RGBA", face.size, (0, 0, 0, 0))
        layer.alpha_composite(hand, (240 - w // 2, 0))
        face.alpha_composite(layer.rotate(-ang, center=(240, 240), resample=Image.Resampling.BICUBIC))
    mask = Image.new("L", (big, big), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, big - 1, big - 1), fill=255)
    out = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    out.paste(face, (0, 0), mask)
    return out.resize((size, size), Image.Resampling.LANCZOS)
