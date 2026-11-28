# Format `resource.bin` des cadrans officiels Xiaomi (Watch S5, Vela)

Notes de rétro-analyse, établies sur « Custom analog » (120917418637),
« Venation 2 » (120917387004) et « Beyond time » (120917406065).

## En-tête

| Offset | Contenu |
|---|---|
| 0x00 | `5A A5 34 12` (signature) |
| 0x04 | version / options (`05 00 03 00` Custom analog ; `0F 01 01 00` les deux autres) — à étudier |
| 0x20 | u32 : offset de la miniature (image type 3 de la liste principale) |
| 0x28 | identifiant ASCII (12 chiffres pour les cadrans officiels) |
| 0x68 | `FF FF FF FF` : nom traduit (table des traductions plus loin) |
| 0xA8 | table de 10 couleurs (u32), recoloration probable |
| 0xD4 | u32 nombre/flags (`0A 00 00 82`), puis u32 offset miniature |
| 0xDC | table des sections du thème 1 : 10 paires (nombre u32, offset u32) |
| 0x12C | nom du thème (UTF-8, ex. « 样式1 »), complété par des zéros |
| ~0x178 | même structure pour le thème AOD |

## Enregistrements (16 octets)

`u32 (id | type << 24)`, `u32 0`, `u32 offset absolu`, `u32 taille`

| Type | Rôle |
|---|---|
| 0 | élément de disposition : référence (id, type) + x, y (u16) |
| 2 | image |
| 3 | liste d'images (ex. batterie, 11 états) |
| 7 | aiguille pilotée par une donnée (source, image, angles…) |

## Images (type 2)

En-tête de 12 octets : `0x10` (indexé 8 bits), compression (`05` si
recolorable, `04` sinon), `00 00`, largeur u16, hauteur u16, longueur u32.
Données : RLE LVGL v2 (voir `rle.py`). Une fois décompressées :
palette de 256 couleurs ARGB (u32 LE, 1 024 octets) puis un index par pixel.

Validé : recompression identique à l'octet près pour les 12 images de
« Custom analog ».

Reste à faire : listes d'images (type 3), aiguilles (type 7), traductions,
champs inconnus de l'en-tête, ordre de la palette (images ≤ 256 couleurs).
