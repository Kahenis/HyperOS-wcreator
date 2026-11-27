"""
HyperOS-wcreator - mise à jour des données de modèles depuis EasyFace.

Lit le fichier DeviceInfo.db fourni avec le compilateur EasyFace
(https://github.com/m0tral/EasyFace/releases) et met à jour :
  - src/data/devices.json  (nom, largeur, hauteur, rayon d'écran)
  - src/data/sources.json  (sources de données disponibles par modèle)

Même logique que WatchData.updateDataFiles() de Mi Create, mais utilisable
en ligne de commande, sans lancer l'interface.

Usage :
    python tools/update_device_data.py chemin/vers/DeviceInfo.db
"""

import json
import os
import sys

import xmltodict

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")

sys.path.insert(0, SRC)
from utils.project import FprjProject  # noqa: E402  (table des codes modèles)

FRIENDLY_NAMES = {
    "xiaomi_color": "Xiaomi Watch Color",
    "xiaomi_color_sport": "Xiaomi Watch Color Sport",
    "xiaomi_color_2/s1/s2": "Xiaomi Watch S1/S2/Color 2",
    "xiaomi_watch_s1_pro": "Xiaomi Watch S1 Pro",
    "xiaomi_watch_s3": "Xiaomi Watch S3",
    "xiaomi_watch_s4": "Xiaomi Watch S4",
    "xiaomi_watch_s5": "Xiaomi Watch S5",
    "redmi/poco_watch": "Redmi/Poco Watch",
    "redmi_watch_2_lite": "Redmi Watch 2 Lite",
    "redmi_watch_3": "Redmi Watch 3",
    "redmi_watch_3_active": "Redmi Watch 3 Active",
    "redmi_watch_4": "Redmi Watch 4",
    "redmi_watch_5": "Redmi Watch 5",
    "redmi_watch_5_active": "Redmi Watch 5 Active",
    "redmi_watch_5_lite": "Redmi Watch 5 Lite",
    "redmi_watch_6": "Redmi Watch 6",
    "redmi_watch_6_active": "Redmi Watch 6 Active",
    "redmi_watch_6_lite": "Redmi Watch 6 Lite",
    "redmi_band_pro": "Redmi Band Pro",
    "xiaomi_band_7_pro": "Xiaomi Band 7 Pro",
    "xiaomi_band_8": "Xiaomi Band 8",
    "xiaomi_band_8_pro": "Xiaomi Band 8 Pro",
    "xiaomi_band_9": "Xiaomi Band 9",
    "xiaomi_band_9_pro": "Xiaomi Band 9 Pro",
    "xiaomi_band_10": "Xiaomi Band 10",
    "xiaomi_band_10_pro": "Xiaomi Band 10 Pro",
    "70mai_saphir": "70mai Saphir",
}

# Rayons d'angle corrigés à la main dans Mi Create (écrans rectangulaires)
WATCH_RADIUS = {
    "redmi_watch_3": 86,
    "redmi_watch_4": 90,
    "xiaomi_band_8_pro": 48,
    "xiaomi_band_9_pro": 48,
    "redmi_watch_5": 103,
    "xiaomi_band_8": 100,
    "xiaomi_band_9": 100,
    "redmi_watch_5_active": 82,
    "redmi_watch_5_light": 116,
}

GMF_SOURCE_IDS = {
    "1000911": "0A11",
    "1001911": "1A11",
    "1001912": "1A12",
}


def as_list(value):
    return value if isinstance(value, list) else [value]


def main(device_info_path):
    ids = FprjProject().deviceIds

    with open(device_info_path, "r", encoding="utf-8") as f:
        xml = xmltodict.parse(f.read())

    devices_path = os.path.join(SRC, "data", "devices.json")
    sources_path = os.path.join(SRC, "data", "sources.json")
    with open(devices_path, encoding="utf-8") as f:
        devices = json.load(f)
    with open(sources_path, encoding="utf-8") as f:
        sources = json.load(f)

    unknown = []
    for device in as_list(xml["DeviceList"]["DeviceInfo"]):
        key = ids.get(device["@Type"])
        if key is None:
            unknown.append(f'{device["@Type"]} ({device["@Name"]})')
            continue

        devices[key] = {
            "string": FRIENDLY_NAMES.get(key) or device["@Name"],
            "width": int(device["@Width"]),
            "height": int(device["@Height"]),
            "radius": WATCH_RADIUS.get(key, int(device["@Radius"])),
        }
        sources[key] = [
            {
                "string": src["@Name"],
                "id_fprj": src["@ID"],
                "id_gmf": GMF_SOURCE_IDS.get(src.get("@ID")) or "",
                "tip": src.get("@Tip", ""),
            }
            for src in as_list(device["SourceDataList"]["SRC"])
        ]
        print(f'  {key:<24} {devices[key]["width"]}x{devices[key]["height"]}  '
              f'{len(sources[key])} sources')

    with open(devices_path, "w", encoding="utf-8") as f:
        json.dump(devices, f, indent=4)
    with open(sources_path, "w", encoding="utf-8") as f:
        json.dump(sources, f, indent=4)

    if unknown:
        print("Modèles ignorés (code absent de utils/project.py) :", ", ".join(unknown))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(1)
    main(sys.argv[1])
