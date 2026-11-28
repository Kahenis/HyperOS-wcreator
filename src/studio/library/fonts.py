"""
HyperOS-wcreator - bibliothèque de polices (toutes sous licence libre SIL OFL,
licences dans assets/fonts/licences) et rendu des chiffres 0-9 à la taille des
images d'origine du cadran.
"""

import os

from PIL import Image, ImageDraw, ImageFont

from studio.paths import asset

# fichier : (nom affiché, style, graisse pour les polices variables)
FONTS = {
    "orbitron": ("Orbitron", "Futuriste", 700),
    "bebasneue": ("Bebas Neue", "Condensée", None),
    "anton": ("Anton", "Affiche", None),
    "oswald": ("Oswald", "Étroite", 500),
    "teko": ("Teko", "Compacte", 600),
    "bigshouldersdisplay": ("Big Shoulders", "Industrielle", 800),
    "rajdhani": ("Rajdhani", "Tech carrée", None),
    "michroma": ("Michroma", "Large", None),
    "audiowide": ("Audiowide", "Rétro-futur", None),
    "russoone": ("Russo One", "Sportive", None),
    "quantico": ("Quantico", "Tableau de bord", None),
    "zendots": ("Zen Dots", "Arrondie large", None),
    "rubikmonoone": ("Rubik Mono", "Bloc", None),
    "bowlbyonesc": ("Bowlby One", "Épaisse", None),
    "bungee": ("Bungee", "Enseigne", None),
    "bungeeshade": ("Bungee Shade", "Relief", None),
    "monoton": ("Monoton", "Néon à lignes", None),
    "fasterone": ("Faster One", "Vitesse", None),
    "blackopsone": ("Black Ops One", "Militaire", None),
    "sairastencilone": ("Saira Stencil", "Pochoir", None),
    "pressstart2p": ("Press Start 2P", "Pixel 8 bits", None),
    "silkscreen": ("Silkscreen", "Pixel fin", None),
    "vt323": ("VT323", "Terminal", None),
    "sharetechmono": ("Share Tech Mono", "Technique", None),
    "spacemono": ("Space Mono", "Machine à écrire", None),
    "majormonodisplay": ("Major Mono", "Géométrique", None),
    "unicaone": ("Unica One", "Minimaliste", None),
    "josefinsans": ("Josefin Sans", "Fine", 300),
    "comfortaa": ("Comfortaa", "Douce", 700),
    "fredoka": ("Fredoka", "Arrondie", 600),
    "righteous": ("Righteous", "Années 70", None),
    "abrilfatface": ("Abril Fatface", "Didone", None),
    "playfairdisplay": ("Playfair Display", "Élégante", 700),
    "cinzel": ("Cinzel", "Romaine", 700),
    "lobster": ("Lobster", "Script rétro", None),
    "pacifico": ("Pacifico", "Manuscrite", None),
}


def font_path(key):
    return asset("fonts", f"{key}.ttf")


def load(key, size):
    font = ImageFont.truetype(font_path(key), size)
    weight = FONTS[key][2]
    if weight:
        try:
            axes = font.get_variation_axes()
            font.set_variation_by_axes([weight if a["name"] in (b"Weight", "Weight") else a["default"]
                                        for a in axes])
        except Exception:
            pass
    return font


def _fits(key, size, w, h, chars):
    font = load(key, size)
    boxes = [font.getbbox(c) for c in chars]
    width = max(b[2] - b[0] for b in boxes)
    top = min(b[1] for b in boxes)
    bottom = max(b[3] for b in boxes)
    return width <= w and bottom - top <= h, font, top, bottom


def glyphs(key, size, color, chars="0123456789", margin=0.08):
    """
    Dessine chaque caractère de `chars` dans une image `size` (= celle d'origine).
    Taille de police maximale qui tient, chiffres centrés et posés sur la même ligne.
    """
    w, h = size
    iw, ih = max(1, int(w * (1 - margin))), max(1, int(h * (1 - margin)))
    lo, hi = 4, max(8, h * 2)
    best = None
    while lo <= hi:                                  # recherche de la plus grande taille qui tient
        mid = (lo + hi) // 2
        ok, font, top, bottom = _fits(key, mid, iw, ih, chars)
        if ok:
            best = (font, top, bottom)
            lo = mid + 1
        else:
            hi = mid - 1
    if best is None:
        best = _fits(key, 4, iw, ih, chars)[1:]
    font, top, bottom = best
    y = (h - (bottom - top)) / 2 - top
    col = tuple(color[:3]) + (255,)
    out = []
    for c in chars:
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        b = font.getbbox(c)
        x = (w - (b[2] - b[0])) / 2 - b[0]
        ImageDraw.Draw(img).text((x, y), c, font=font, fill=col)
        out.append(img)
    return out


def sample(key, text="10:08", height=44, color=(240, 240, 240)):
    """Aperçu « 10:08 » pour la liste des polices."""
    font = load(key, height)
    b = font.getbbox(text)
    img = Image.new("RGBA", (b[2] - b[0] + 8, b[3] - b[1] + 8), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((4 - b[0], 4 - b[1]), text, font=font, fill=tuple(color[:3]) + (255,))
    return img


def available():
    return [k for k in FONTS if os.path.exists(font_path(k))]
