"""Réglages de l'application, mémorisés dans %APPDATA%\\HyperOS-wcreator\\reglages.json."""

import json
import os

from studio.paths import config_dir, default_creations_dir

DEFAULTS = {
    "phone_dir": "",            # dossier des cadrans du téléphone (chemin ou chemin Shell MTP)
    "phone_dir_label": "",
    "send_dir": "",             # dossier d'envoi (Download du téléphone)
    "send_dir_label": "",
    "creations_dir": "",
    "window": None,
}


class Config(dict):
    def __init__(self):
        super().__init__(DEFAULTS)
        self.path = os.path.join(config_dir(), "reglages.json")
        try:
            with open(self.path, encoding="utf-8") as f:
                self.update(json.load(f))
        except Exception:
            pass
        # anciennes versions : identifiant interne de l'Explorateur (::{…}) -> chemin lisible
        from studio.phone import normalize
        for key in ("phone_dir", "send_dir"):
            if str(self.get(key) or "").startswith("::"):
                self[key] = normalize(self.get(key + "_label") or "")
        if not self.get("creations_dir"):
            self["creations_dir"] = default_creations_dir()

    def save(self):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(dict(self), f, ensure_ascii=False, indent=1)
