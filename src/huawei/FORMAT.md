# Format des cadrans Huawei (.hwt) — Watch GT2

Relevé sur des cadrans officiels et tiers pour la GT2 46 mm (écran HWHD02, 454 × 454). Les champs ci-dessous
sont ceux que le compilateur écrit et relit à l'identique (`watchface.py`).

## Archive

Fichier zip contenant :

| Entrée | Contenu |
|---|---|
| `com.huawei.watchface` | le cadran (binaire ci-dessous) |
| `description.xml` | `<HwTheme>` : `title`, `title-cn`, `author`, `screen` (HWHD02 = 46 mm, HWHD01 = 42 mm), `version` (2.1.2), `font` |
| `preview/cover.jpg` | aperçu 960 × 960 |
| `preview/icon_small.jpg` | aperçu 390 × 390 |

Gadgetbridge vérifie l'écran (`screen`) avant l'installation.

## `com.huawei.watchface`

- En-tête `<HHIII>` : `1`, taille de la description, taille de la table, taille des données, `0`.
- **Description** : suite de messages protobuf `{1: élément, 2: nom, 3: "Unnamed"}`.
- **Table** : paires `u32` (décalage, taille) par image, relatives au début des données.
- **Données** : commencent par `55555555 01000001`, puis les images. L'image n° `001` est la miniature 250 × 250 ;
  les éléments désignent les images par leur numéro sur trois chiffres (`"002"`…).

### Image

`u32` magic `0x88882345`, largeur `u16`, hauteur `u16`, puis les pixels BGRA en `u32`. Une répétition est codée
`0x23456789`, couleur, nombre.

## Éléments

Message `{1: type, type + 2: corps}`.

| Type | Rôle | Corps |
|---|---|---|
| 0 | image fixe | `{1: "nnn", 2: x, 3: y}` |
| 1 | aiguille | `{1: img, 2: x, 3: y, 4: l, 5: h (boîte), 6, 7: pivot dans l'image, 8, 9: angles début/fin en float32 (fixed32), 10: code}` |
| 3 | texte en police système | `{1 x, 2 y, 3 l, 4 h, 5 r, 6 v, 7 b, 8: code, 9: 0, 10: alignement, 11: style 139, 12: opacité}` |
| 6 | images selon une valeur | `{1 x, 2 y, 3: code, 4: 5, 10: {1..15: "nnn"}}` (15 cases, vides en trop) |

Types 2 (ancienne aiguille ou anneau) et 8 (texte avec unité) : non utilisés.

### Codes des aiguilles (type 1)

150 heure, 153 minute, 154 seconde, 157 cœur (0–200), 158 objectif de calories (%), 161 objectif de pas (%),
163 batterie (%).

### Codes des textes (type 3)

0 pas, 1 calories, 2 cœur, 3 minutes d'activité, 4 température, 7 pression, 8 altitude, 9 batterie, 17 jour,
20 température max, 21 température min.

### Codes des images selon une valeur (type 6)

| Code | Valeur | Index |
|---|---|---|
| 50 | AM / PM | |
| 51 | mois | 1 à 12 |
| 52 | jour de la semaine | 1 = lundi … 7 = dimanche |
| 53 | météo | |
| 54 | niveau de batterie | 0 à 10 (par 10 %) |
| 55 / 56 | heure 24 h, dizaines / unités | 0 à 9 |
| 59 / 60 | heure 12 h, dizaines / unités | 0 à 9 |
| 61 / 62 | minutes | 0 à 9 |
| 63 / 64 | secondes | 0 à 9 |
| 65 … 69 | pas, chiffre par chiffre (65 unités … 69 dizaines de milliers) | 0 à 9 |
| 70 / 71 | jour du mois | 0 à 9 |
| 72 | message non lu | |
| 73 | unité °C / °F | |

## Points à vérifier sur une vraie GT2

- affichage ou non des zéros de tête des pas (codes 65 à 69) ;
- plage réelle de l'aiguille du cœur ;
- rendu des textes en police système (taille, couleur, alignement).
