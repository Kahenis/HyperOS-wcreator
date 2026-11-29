"""
HyperOS-wcreator - icônes des données (pas, batterie, cœur, calories…),
dessinées par l'application dans un style homogène, à la couleur voulue.
"""

import math

from PIL import Image, ImageDraw

SS = 4

# code de source -> clé d'icône
SOURCE_ICON = {0x2108: "pas", 0x2110: "pas", 0x4108: "batterie", 0x2208: "coeur", 0x2308: "calories",
               0x2310: "calories", 0x3128: "humidite", 0x4208: "altitude", 0x3120: "temperature"}


def icon(key, size, color=(255, 255, 255)):
    """Icône carrée `size`×`size`, fond transparent."""
    n = size * SS
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = tuple(color[:3]) + (255,)
    u = n / 24                                     # dessin sur une grille de 24 unités

    def P(*pts):
        return [(x * u, y * u) for x, y in pts]

    if key == "batterie":
        d.rounded_rectangle(P((2, 7), (20, 17)), radius=2 * u, outline=c, width=round(1.8 * u))
        d.rectangle(P((20.5, 10), (22.5, 14)), fill=c)
        d.rounded_rectangle(P((4.5, 9.5), (14, 14.5)), radius=0.8 * u, fill=c)
    elif key == "coeur":
        d.polygon(P((12, 21), (2.5, 11.5), (2.2, 7.5), (4.5, 4.2), (8.5, 3.8), (12, 7), (15.5, 3.8),
                    (19.5, 4.2), (21.8, 7.5), (21.5, 11.5)), fill=c)
        d.ellipse(P((1.8, 3.5), (12.2, 13.5)), fill=c)
        d.ellipse(P((11.8, 3.5), (22.2, 13.5)), fill=c)
    elif key == "pas":
        for dx, dy, flip in ((0, 0, False), (8, -3, True)):
            d.ellipse(P((4 + dx, 6 + dy), (10 + dx, 16 + dy)), fill=c)
            d.ellipse(P((5 + dx, 17 + dy), (9.5 + dx, 21 + dy)), fill=c)
    elif key == "calories":
        d.polygon(P((12, 1.5), (14.5, 5), (17, 8), (19, 11.5), (19.5, 15), (18, 18.5), (15, 21.5), (12, 22.5),
                    (9, 21.5), (6, 18.5), (4.5, 15), (5, 11.5), (6.5, 8.5), (8, 11), (9, 7.5), (10.5, 4.5)), fill=c)
        d.polygon(P((12, 11), (13.8, 14), (14.8, 16.5), (14, 19), (12, 20), (10, 19), (9.2, 16.5), (10.2, 14)),
                  fill=(0, 0, 0, 0))
    elif key == "humidite":
        d.polygon(P((12, 2.5), (5.5, 13), (18.5, 13)), fill=c)
        d.ellipse(P((5.2, 8.5), (18.8, 21.5)), fill=c)
    elif key == "altitude":
        d.polygon(P((1.5, 20), (9, 7), (13, 13), (16, 9.5), (22.5, 20)), fill=c)
    elif key == "temperature":
        d.rounded_rectangle(P((9.5, 2.5), (14.5, 15)), radius=2.5 * u, outline=c, width=round(1.6 * u))
        d.ellipse(P((7, 13), (17, 22.5)), fill=c)
        d.rectangle(P((11.2, 7), (12.8, 15)), fill=c)
    else:
        d.ellipse(P((6, 6), (18, 18)), outline=c, width=round(2 * u))
    return img.resize((size, size), Image.Resampling.LANCZOS)


def for_source(code, size, color=(255, 255, 255)):
    return icon(SOURCE_ICON.get(code, "autre"), size, color)
