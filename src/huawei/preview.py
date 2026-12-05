"""
HyperOS-wcreator - aperçu d'un cadran Huawei (vérification des exports).

Dessine un com.huawei.watchface à 10:08:36, le vendredi 27 novembre, avec des
valeurs de démonstration, comme la montre est censée le faire.
"""

import io
import zipfile

from PIL import Image, ImageDraw, ImageFont

from huawei import watchface as hw

DEMO = {hw.HAND_HOUR: 10 + 8 / 60, hw.HAND_MINUTE: 8.6, hw.HAND_SECOND: 36,
        hw.HAND_BATTERY: 85, hw.HAND_HEART: 72, hw.HAND_STEPS_PCT: 85, hw.HAND_CAL_PCT: 45}
HAND_SPAN = {hw.HAND_HOUR: 12, hw.HAND_MINUTE: 60, hw.HAND_SECOND: 60, hw.HAND_BATTERY: 100,
             hw.HAND_HEART: 200, hw.HAND_STEPS_PCT: 100, hw.HAND_CAL_PCT: 100}
TEXT_DEMO = {hw.TXT_STEPS: "8542", hw.TXT_CALORIES: "268", hw.TXT_HEART: "72", hw.TXT_BATTERY: "85",
             hw.TXT_ALTITUDE: "235", hw.TXT_TEMP: "22", hw.TXT_TEMP_MAX: "26", hw.TXT_TEMP_MIN: "14",
             hw.TXT_DAY: "27"}
VALUE_DEMO = {hw.IMG_HOUR24_T: 1, hw.IMG_HOUR24_U: 0, hw.IMG_HOUR12_T: 1, hw.IMG_HOUR12_U: 0,
              hw.IMG_MIN_T: 0, hw.IMG_MIN_U: 8, hw.IMG_SEC_T: 3, hw.IMG_SEC_U: 6, hw.IMG_DAY_T: 2,
              hw.IMG_DAY_U: 7, hw.IMG_MONTH: 11, hw.IMG_WEEKDAY: 5,
              hw.IMG_BATTERY_LEVEL: 8, 69: 0, 68: 8, 67: 5, 66: 4, 65: 2}


def render(watchface, size=454):
    elements, images = hw.read(watchface)

    def img(ref):
        return images[int(ref) - 1] if ref else None

    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 255))
    for t, b in elements:
        if t == 0:
            canvas.alpha_composite(img(b[1]), (int(b[2]), int(b[3])))
        elif t == 1:
            im = img(b[1])
            cx, cy = b[2] + b[4] / 2, b[3] + b[5] / 2
            v = DEMO.get(b[10], 0) / HAND_SPAN.get(b[10], 100)
            ang = b[8] + (b[9] - b[8]) * v
            layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
            layer.alpha_composite(im, (int(round(cx - b[6])), int(round(cy - b[7]))))
            canvas.alpha_composite(layer.rotate(-ang, center=(cx, cy), resample=Image.Resampling.BICUBIC))
        elif t == 3:
            txt = TEXT_DEMO.get(b[8], "--")
            font = ImageFont.load_default(size=max(8, int(b[4] * 0.85)))
            d = ImageDraw.Draw(canvas)
            tw = d.textlength(txt, font=font)
            x = b[1] + {0: 0, 1: (b[3] - tw) / 2, 2: b[3] - tw}.get(b[10], 0)
            d.text((x, b[2]), txt, fill=(b[5], b[6], b[7], b[12]), font=font)
        elif t == 6:
            refs = b.get(10, [])
            v = VALUE_DEMO.get(b[3])
            if v is not None and v < len(refs) and refs[v]:
                canvas.alpha_composite(img(refs[v]), (int(b[1]), int(b[2])))
    return canvas


def render_hwt(data, size=454):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return render(z.read("com.huawei.watchface"), size)
