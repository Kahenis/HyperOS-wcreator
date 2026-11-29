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

## Listes d'images (type 3)

En-tête de 12 octets : `0x10`, nombre d'images (u8), compression, `00`,
largeur u16, hauteur u16, longueur totale u32 ; puis une table de N tailles
(u32), puis les N images compressées (même format que ci-dessus).
Exemple : batterie de « Custom analog », 21 images de 48×30.

## Éléments de données (type 7)

Les enregistrements suivent l'ordre des `DataItem…` du manifest.

### Aiguille (`DataItemPointer`, 32 octets)

| Octets | Contenu |
|---|---|
| 0–3 | code de la source (u32) |
| 4–5 | options (u16) : `0x04` = recolorable (`supportRecolor`) |
| 6–7 | u16 = 1000 (constante observée) |
| 8–11 | image : `id | type << 24` (id binaire = n° de l'Image du manifest − 1) |
| 12–15 | valueStart × 256 (u32) |
| 16–19 | valueRange × 256 (u32) |
| 20–23 | pivotX u16, pivotY u16 |
| 24–27 | angleStart × 10 (u16), angleRange × 10 (u16) |
| 28–31 | 0 (renderRule « hideWhenOutRange » ?) |

### Liste de valeurs (`DataItemImageValues`)

| Octets | Contenu |
|---|---|
| 0–3 | code de la source |
| 4–7 | 0 |
| 8–11 | référence de la liste d'images (`id | 3 << 24`) |
| 12–15 | `00 02 00 00` (à étudier) |
| 16– | seuils des paliers (u32 chacun) |

### Codes de sources observés

| Source du manifest | Code |
|---|---|
| timeHour | 0x30001108 |
| timeMinute | 0x30001110 |
| timeSecond | 0x30001118 |
| systemStatusBattery | 0x20004108 |

## Disposition (type 0)

16 octets : référence (`id | type << 24`), x u16, y u16, 8 octets nuls.
Pour une aiguille, x = centre − pivotX (ex. 240 − 16 = 224), y = 0.

## Organisation générale (validée sur Custom analog et Beyond time)

1. En-tête fixe de 0xA8 octets.
   - 0x1C : nombre de thèmes (u8) : 2 = normal + AOD ; 4 = 2 styles + 2 AOD.
   - 0x1D : nombre de couleurs de recoloration (u8).
2. Table des couleurs de recoloration : N × u32.
3. Un bloc de 0xA0 octets par thème :
   - u32 options (`0x80000000`, ou `0x8200000A` si recoloration) ;
   - u32 offset de la miniature (0 pour un AOD) ;
   - 10 paires (nombre u32, offset u32) : tables des enregistrements par type ;
   - nom du thème, UTF-8 sur 64 octets ;
   - 8 octets : le dernier u32 vaut 1 pour un thème AOD.
4. Tables des enregistrements de 16 octets, puis données de disposition.
5. Traductions du nom du cadran : `FF FF FF FF`, u32 = 1, 33 longueurs (u32),
   puis les 33 chaînes UTF-8 sans séparateur, dans cet ordre de langues :
   en, zh_CN, zh_TW, ja, es, fr, de, ru, pt_BR, pt_PT, it, ko, tr, nl, th,
   sv, da, vi, nb, pl, fi, in, el, ro, cs, uk, sk, hu, zh_HK, iw, ar, lt, bg
   (l'ordre du manifest est différent pour zh_HK, iw et ar).
6. Miniature (image 480×480), puis images, listes d'images, éléments de données.
   Le fichier se termine exactement à la fin du dernier élément de données.

« Venation 2 » (slots conditionnels, groupes) a des blocs de thème décalés
de 16 octets : probablement 2 types de sections supplémentaires (12 paires).

## Premier mot des éléments de données (type 7)

`bits 0-15` = source (voir `sources.py`, 25 sources identifiées sur 7 cadrans),
`bits 16-23` = paramètre (nombre de chiffres…), `bits 24-31` = type :
`0x1_` nombre, `0x20` liste de valeurs, `0x30` aiguille, `0x40` arc,
`0x50` barre, `0x00` texte.

### Nombre en images (`DataItemImageNumber`, 20 octets)

| Octets | Contenu |
|---|---|
| 0–1 | source |
| 2 | nombre de chiffres |
| 3 | `0x10` + alignement (bits 0-1 : 1 gauche, 2 centre) + `0x04` zéros de tête |
| 4–5 | options : `0x02` = masquer si l'unité ne correspond pas (°C/°F) |
| 6–7 | 1000 |
| 8–11 | liste d'images des chiffres (type 3) |
| 13 | espacement (signé) |
| 16–19 | icône d'unité (image), facultative |

### Barre (`DataItemLineProgressBar`, 40 octets)

source, 0, image, 0, 0, valueStart×256, valueRange×256, puis startX, startY,
endX, endY, épaisseur (i16).

### Arc (`DataItemArcProgressBar`, 40 ou 52 octets)

source, 0, image, …, pivot (u16 × 2) en 28, angles ×10 (i16 × 2) en 32, image
d'indicateur facultative.

## Groupes (type 9)

Nom UTF-8 sur 40 octets, puis u32 : nombre d'enfants (octet bas) et mode
(octet haut : `0x10` positions absolues, `0x50` disposition automatique en
ligne ; les zones tactiles portent le code de l'appli ouverte en octet 2).
Puis, pour chaque enfant : position (x u16, y u16) et référence. Puis hauteur
et largeur (u16 × 2), puis réglages de la disposition (`0x0124` centré).

## Listes d'images non compressées

Si la compression vaut 0, il n'y a pas de table des tailles : les images
(palette + pixels) se suivent, à taille fixe.

## Tables d'enregistrements et ajout d'éléments

Chaque thème a `pair_count` paires (nombre, offset) : la paire *k* est la table
des enregistrements de type *k* (0 disposition, 2 image, 3 liste, 7 donnée,
9 groupe…). Les tables se suivent (thème 0, puis 1…) juste avant les blocs.
Les identifiants d'image, de liste, de donnée et de groupe sont communs à tous
les thèmes ; ceux de disposition repartent de 0 dans chaque thème et suivent
l'ordre d'affichage. Ajouter un élément = réécrire les tables (nouvelles
paires), puis décaler blocs et pointeurs ; les nouveaux blocs vont en fin de
fichier. Les angles des aiguilles de donnée (octets 28 et 30) sont signés.

### Validé sur la montre (v0.7.0)

* Les blocs doivent suivre l'ordre officiel : dispositions (thème par thème, dans l'ordre des tables), puis
  traductions et miniatures, puis images, listes, données, groupes, chacun par identifiant croissant. Des
  blocs ajoutés en fin de fichier sont ignorés par la montre, même si tous les pointeurs sont justes.
* Une aiguille de donnée en un seul enregistrement (plage entière) s'affiche ; plusieurs enregistrements
  de la même donnée sont tous dessinés (les tronçons officiels servent aux effets de lumière : régions
  `pointer0`/`pointer1`, et le premier enregistrement plage entière est l'ombre `pointerShadow`).
* Les nombres du cœur, de l'altitude, de l'humidité et de la température ont 11 images : la 11e (« - »)
  s'affiche quand la valeur est indisponible ; sans elle, rien ne s'affiche.

## Reste à faire

Champs inconnus de l'en-tête (0x04–0x1F, 0x6C–0x7F, table des couleurs),
bloc du thème AOD, table des traductions du nom, miniature, ordre de la
palette des images ≤ 256 couleurs, codes des autres sources (date, pas,
calories, météo…) à partir de « Venation 2 » et « Beyond time ».
