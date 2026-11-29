"""
HyperOS-wcreator - fonds générés (480×480 par défaut), palettes et teintes.

Chaque fond se décline avec deux couleurs : la couleur principale et une
couleur sombre. Tout est calculé avec numpy : instantané.
"""



import numpy as np
from PIL import Image, ImageFilter, ImageOps

# clé : nom affiché
STYLES = {
    "uni": "Uni",
    "radial": "Dégradé rond",
    "lineaire": "Dégradé vertical",
    "diagonal": "Dégradé diagonal",
    "rayons": "Rayons de soleil",
    "guilloche": "Guilloché",
    "anneaux": "Anneaux",
    "carbone": "Carbone",
    "points": "Points",
    "ondes": "Ondes",
    "grille": "Grille",
    "nebuleuse": "Nébuleuse",
    "aurore": "Aurore",
    "vinyle": "Vinyle",
}

# palettes prêtes à l'emploi : nom -> couleurs (fond, sombre, aiguilles, trotteuse, chiffres, décor)
PALETTES = {
    "Minuit": ((40, 60, 110), (5, 8, 20), (235, 240, 255), (255, 90, 70), (235, 240, 255), (140, 170, 255)),
    "Océan": ((0, 120, 170), (0, 20, 40), (240, 250, 255), (255, 200, 60), (230, 250, 255), (90, 220, 255)),
    "Forêt": ((40, 110, 60), (5, 25, 10), (240, 235, 210), (230, 170, 60), (240, 235, 210), (160, 220, 120)),
    "Corail": ((240, 110, 90), (60, 15, 20), (255, 250, 240), (255, 230, 120), (255, 245, 235), (255, 190, 160)),
    "Lavande": ((130, 100, 200), (20, 10, 40), (250, 245, 255), (255, 210, 90), (245, 240, 255), (200, 180, 255)),
    "Sable": ((200, 170, 120), (50, 38, 22), (40, 30, 20), (170, 40, 30), (40, 30, 20), (120, 90, 60)),
    "Carbone": ((70, 70, 75), (10, 10, 12), (240, 240, 240), (255, 70, 40), (240, 240, 240), (255, 120, 40)),
    "Or noir": ((90, 70, 30), (8, 6, 2), (240, 200, 110), (240, 200, 110), (240, 200, 110), (200, 160, 80)),
    "Glace": ((200, 225, 240), (90, 120, 150), (20, 40, 70), (230, 60, 60), (20, 40, 70), (40, 90, 140)),
    "Néon": ((20, 20, 30), (0, 0, 0), (0, 255, 200), (255, 0, 140), (0, 255, 200), (255, 0, 140)),
    "Bordeaux": ((120, 20, 40), (25, 0, 8), (250, 230, 210), (250, 200, 120), (250, 230, 210), (230, 160, 150)),
    "Menthe": ((120, 220, 180), (10, 60, 50), (10, 40, 35), (255, 90, 90), (10, 40, 35), (20, 110, 90)),
}

# nuancier rapide proposé partout
SWATCHES = [(255, 255, 255), (200, 200, 205), (120, 120, 128), (20, 20, 22), (234, 50, 50), (255, 120, 40),
            (235, 200, 44), (120, 210, 60), (18, 189, 143), (0, 180, 230), (26, 77, 193), (98, 62, 216),
            (220, 80, 180), (240, 200, 110), (125, 87, 63), (144, 149, 142)]


def _grid(n):
    y, x = np.mgrid[0:n, 0:n].astype(np.float32)
    c = (n - 1) / 2
    dx, dy = (x - c) / c, (y - c) / c
    return x, y, dx, dy, np.sqrt(dx * dx + dy * dy), np.arctan2(dy, dx)


def _mix(t, c1, c2):
    t = np.clip(t, 0, 1)[..., None]
    a = np.array(c1[:3], np.float32)
    b = np.array(c2[:3], np.float32)
    return a * (1 - t) + b * t


def make(style, color, dark=None, size=480, seed=7):
    """Fond `style` dans les tons de `color` (couleur claire) et `dark` (couleur sombre)."""
    n = size
    color = tuple(color[:3])
    dark = tuple(dark[:3]) if dark else tuple(int(v * 0.15) for v in color)
    x, y, dx, dy, r, a = _grid(n)
    rng = np.random.default_rng(seed)
    if style == "uni":
        rgb = _mix(np.zeros((n, n), np.float32), color, color)
    elif style == "radial":
        rgb = _mix(r ** 1.3, color, dark)
    elif style == "lineaire":
        rgb = _mix(y / (n - 1), color, dark)
    elif style == "diagonal":
        rgb = _mix((x + y) / (2 * (n - 1)), color, dark)
    elif style == "rayons":
        rays = 0.5 + 0.5 * np.cos(a * 60)
        rgb = _mix(r * 0.9 + rays * 0.18, color, dark)
    elif style == "guilloche":
        wave = 0.5 + 0.5 * np.sin(r * 90 + np.sin(a * 24) * 1.6)
        rgb = _mix(r * 0.75 + wave * 0.25, color, dark)
    elif style == "anneaux":
        rings = (np.sin(r * 70) > 0.6).astype(np.float32)
        rgb = _mix(r * 0.8 + rings * 0.2, color, dark)
    elif style == "carbone":
        cell = 8
        cx, cy = (x // cell).astype(int), (y // cell).astype(int)
        fx, fy = (x % cell) / cell, (y % cell) / cell
        checker = (cx + cy) % 2 == 0
        shade = np.where(checker, fx, fy)
        rgb = _mix(0.55 + 0.35 * shade + 0.25 * r, color, dark)
    elif style == "points":
        step = 16
        fx, fy = (x % step) - step / 2, (y % step) - step / 2
        dot = np.sqrt(fx * fx + fy * fy) < (2.2 + 2.5 * (1 - r))
        rgb = _mix(np.where(dot, 0.15, 0.85) + r * 0.1, color, dark)
    elif style == "ondes":
        wave = 0.5 + 0.5 * np.sin(y / n * 40 + np.sin(x / n * 6) * 3)
        rgb = _mix(0.35 + wave * 0.45 + r * 0.2, color, dark)
    elif style == "grille":
        step = 24
        line = ((x % step) < 1.5) | ((y % step) < 1.5)
        rgb = _mix(np.where(line, 0.35, 0.9) + r * 0.1, color, dark)
    elif style == "nebuleuse":
        noise = np.zeros((n, n), np.float32)
        for k, amp in ((8, 1.0), (16, 0.5), (32, 0.25), (64, 0.12)):
            small = rng.random((k, k)).astype(np.float32)
            noise += amp * np.asarray(Image.fromarray((small * 255).astype(np.uint8)).resize(
                (n, n), Image.Resampling.BICUBIC), np.float32) / 255
        noise = (noise - noise.min()) / (noise.max() - noise.min())
        stars = (rng.random((n, n)) > 0.9985).astype(np.float32)
        rgb = _mix(1 - noise ** 1.6, color, dark) + stars[..., None] * 200
    elif style == "aurore":
        band = np.exp(-((dy + 0.25 * np.sin(dx * 3.2)) ** 2) / 0.08)
        band2 = np.exp(-((dy - 0.35 + 0.2 * np.sin(dx * 4 + 1)) ** 2) / 0.03)
        rgb = _mix(1 - np.clip(band + band2 * 0.6, 0, 1), color, dark)
    elif style == "vinyle":
        grooves = 0.5 + 0.5 * np.sin(r * 400)
        sheen = 0.5 + 0.5 * np.cos(a * 2)
        rgb = _mix(0.6 + grooves * 0.1 - sheen * 0.25 + r * 0.1, color, dark)
    else:
        raise ValueError(f"fond inconnu : {style}")
    arr = np.clip(rgb, 0, 255).astype(np.uint8)
    img = Image.fromarray(arr, "RGB").convert("RGBA")
    if style == "nebuleuse":
        img = img.filter(ImageFilter.GaussianBlur(0.6))
    return img


DIAL_EXT = (".png", ".jpg", ".jpeg", ".webp")


def dial_library(user_dir=None):
    """
    Cadrans complets prêts à l'emploi : ceux livrés avec l'application
    (clé « lib:nom.png ») puis ceux que l'utilisateur dépose dans son dossier
    (clé = chemin complet). Renvoie [(clé, libellé)].
    """
    import os
    from studio.paths import asset
    out = []
    base = asset("cadrans")
    if os.path.isdir(base):
        for i, f in enumerate(sorted(x for x in os.listdir(base) if x.lower().endswith(DIAL_EXT)), 1):
            out.append((f"lib:{f}", f"Cadran {i}"))
    if user_dir and os.path.isdir(user_dir):
        for f in sorted(x for x in os.listdir(user_dir) if x.lower().endswith(DIAL_EXT)):
            out.append((os.path.join(user_dir, f), os.path.splitext(f)[0]))
    return out


def dial_path(key):
    """Chemin réel d'une clé de cadran (les clés « lib: » suivent l'emplacement de l'application)."""
    if key and key.startswith("lib:"):
        from studio.paths import asset
        return asset("cadrans", key[4:])
    return key


def dial_image(key, size):
    """Cadran redimensionné à `size`, posé sur du noir (l'écran de la montre est noir autour)."""
    img = fit_photo(dial_path(key), size)
    out = Image.new("RGBA", size, (0, 0, 0, 255))
    out.alpha_composite(img)
    return out


def zoom_crop(img, zoom, dx=0.0, dy=0.0):
    """
    Agrandit un fond et n'en garde que la zone choisie, à la même taille :
    zoom ≥ 1, décalages -1..1 (de bord à bord de la zone disponible).
    """
    w, h = img.size
    zoom = max(1.0, zoom)
    cw, ch = w / zoom, h / zoom
    cx = w / 2 + max(-1.0, min(1.0, dx)) * (w - cw) / 2
    cy = h / 2 + max(-1.0, min(1.0, dy)) * (h - ch) / 2
    box = (cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2)
    return img.convert("RGBA").resize((w, h), Image.Resampling.LANCZOS, box=box)


def fit_photo(path_or_img, size, zoom=1.0, dx=0.0, dy=0.0):
    """Recadre une photo pour remplir exactement `size` (zoom ≥ 1, décalage -1..1)."""
    img = path_or_img if isinstance(path_or_img, Image.Image) else Image.open(path_or_img)
    img = ImageOps.exif_transpose(img).convert("RGBA")
    w, h = size
    scale = max(w / img.width, h / img.height) * max(1.0, zoom)
    big = img.resize((max(w, round(img.width * scale)), max(h, round(img.height * scale))), Image.Resampling.LANCZOS)
    left = (big.width - w) / 2 * (1 + dx)
    top = (big.height - h) / 2 * (1 + dy)
    return big.crop((round(left), round(top), round(left) + w, round(top) + h))


def tint(img, color, keep_shading=True):
    """
    Recolore une image en gardant sa transparence et son relief :
    la luminosité de chaque pixel module la nouvelle couleur.
    """
    img = img.convert("RGBA")
    arr = np.asarray(img, np.float32)
    lum = (arr[..., 0] * 0.299 + arr[..., 1] * 0.587 + arr[..., 2] * 0.114) / 255
    if keep_shading:
        top = max(float(lum[arr[..., 3] > 8].max()) if (arr[..., 3] > 8).any() else 1.0, 1e-3)
        lum = np.clip(lum / top, 0, 1)
    else:
        lum = np.ones_like(lum)
    c = np.array(color[:3], np.float32)
    out = np.empty_like(arr)
    out[..., :3] = lum[..., None] * c
    out[..., 3] = arr[..., 3]
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGBA")


def colorize_background(img, color, dark=None):
    """Recolore un fond : noir -> couleur sombre, blanc -> couleur choisie."""
    dark = dark or tuple(int(v * 0.12) for v in color[:3])
    a = img.getchannel("A") if img.mode == "RGBA" else None
    out = ImageOps.colorize(img.convert("L"), black=tuple(dark[:3]), white=tuple(color[:3])).convert("RGBA")
    if a is not None:
        out.putalpha(a)
    return out


def circle_preview(img, size):
    """Vignette ronde."""
    from PIL import ImageDraw
    img = img.resize((size, size), Image.Resampling.LANCZOS).convert("RGBA")
    mask = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
    mask = mask.resize((size, size), Image.Resampling.LANCZOS)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(img, (0, 0), mask)
    return out


def hex_color(c):
    return "#%02x%02x%02x" % tuple(c[:3])


def parse_color(s):
    s = s.lstrip("#")
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))



