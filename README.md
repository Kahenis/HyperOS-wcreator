# HyperOS-wcreator

Éditeur de cadrans pour montres Xiaomi sous HyperOS, avec la **Xiaomi Watch S5** comme cible principale.

Projet **privé**, à usage personnel. Depuis la v0.4.0, l'application ne crée plus de cadrans de zéro : elle
**modifie les cadrans officiels** installés sur le téléphone et les recompile au **format officiel Xiaomi** avec
son propre compilateur (`src/xiaomi/`, format documenté dans `src/xiaomi/FORMAT.md`).

## Utilisation

1. **Paramètres** : indiquer le dossier des cadrans du téléphone (téléphone branché en USB, mode « Transfert de
   fichiers » ; un dossier ordinaire marche aussi), le dossier d'envoi (Download du téléphone) et le dossier de
   mes créations. Les chemins sont mémorisés.
2. **Mes cadrans** : les cadrans du téléphone s'affichent avec leur miniature ; un clic ouvre l'éditeur.
3. **Mode simple** : palettes express, nom, fond (teinte, 25 cadrans complets de la bibliothèque, 14 fonds
   générés, photo), 8 styles d'aiguilles dessinés et 64 aiguilles en images (heures/minutes et trotteuse au choix, taille réglable de
   50 à 130 %),
   36 polices libres pour les chiffres, couleur du décor ; aperçu en direct (à 10:08 ou à l'heure réelle).
4. **Envoyer à la montre** : compilation, nouvel identifiant, miniature régénérée, nom dans les 33 langues ;
   le fichier est déposé dans Download, à installer avec Gadgetbridge.
5. **Démarrer un cadran vierge** (page principale) : nom, 1 ou 2 styles, écran de veille (avec aiguilles
   seules, sans aiguille, ou pas d'écran de veille) ; l'éditeur s'ouvre sur un fond noir avec les aiguilles
   d'heure, de minute et de seconde, à compléter (fond, aiguilles, « + Aiguille », « + Chiffres »…).
6. **Exporter pour Huawei GT2** (bouton de l'éditeur ou clic droit sur une création) : crée un cadran `.hwt`
   pour la **Huawei Watch GT2 46 mm** (454 × 454, écran HWHD02), rangé par défaut dans
   `Mes créations\Huawei GT2`. À copier sur le téléphone et installer avec Gadgetbridge. Format documenté dans
   `src/huawei/FORMAT.md`.

Le code de l'application est dans `src/studio/` (point d'entrée `src/wcreator.py`). Les polices sont sous licence
SIL OFL (`src/studio/assets/fonts/licences/`). L'ancienne application issue de Mi Create (`src/main.py`) reste dans
le dépôt mais n'est plus compilée.

## Historique

### v0.9.0 — cadran vierge
- Bouton **« Démarrer un cadran vierge »** sur la page principale, avec une fenêtre de choix : nom, nombre de
  styles (1 ou 2), écran de veille (avec aiguilles seules, sans aiguille, pas d'écran de veille).
- Le cadran part d'un modèle intégré (`studio/assets/modele_vierge.bin`, cadran officiel analogique simple),
  restructuré par `xiaomi/restructure.py` : styles dupliqués ou retirés, dispositions copiées par style, blocs
  communs partagés comme dans les cadrans officiels.
- « Tout remettre d'origine » ramène un cadran vierge à son état vierge.
- Un cadran sans écran de veille n'a pas encore d'équivalent officiel connu : à essayer sur la montre.

### v0.8.0 — export Huawei Watch GT2 (46 mm)
- Nouveau compilateur Huawei (`src/huawei/`) : fichier `.hwt` (zip, `description.xml`, aperçus,
  `com.huawei.watchface`), images au format Huawei compressé, aiguilles, chiffres-images, textes.
- Conversion d'une création : fond, décor et icônes réunis dans une image 454 × 454 ; aiguilles de l'heure et
  des données (cœur, batterie, objectifs de pas et de calories) ; chiffres de l'heure, des minutes, des secondes
  et du jour avec la police du cadran ; jour de la semaine, mois et niveau de batterie en images ; pas en
  chiffres-images ; cœur, calories, batterie, altitude, températures en police de la montre.
- Ce qui n'a pas d'équivalent connu (barres, arcs, météo, phase de lune…) est figé dans le fond ; la liste
  s'affiche après l'export.
- Pas encore essayé sur une vraie GT2.

### v0.7.1
- **Renommer** une création (clic droit dans « Mes créations ») : nom sur la montre (33 langues), nom du
  fichier et projet ; même identifiant, donc le cadran renvoyé remplace l'ancien sur la montre.

### v0.7.0 — widgets validés sur la montre
- **Ordre des blocs officiel** à la reconstruction : dispositions de chaque thème contiguës, puis chaque élément
  neuf rangé après les derniers de son type. Avant, la montre installait le cadran mais ignorait les ajouts.
- **Aiguilles de widget en un seul enregistrement** sur toute la plage (comme l'aiguille d'objectif de pas
  officielle) ; le découpage en tronçons faisait dessiner plusieurs aiguilles.
- **Chiffres : 11e image « - »** pour le cœur, l'altitude, l'humidité et la température (valeur indisponible).
- Bouton **« Copier sur les autres styles »** à la place de la case « Tous les styles » : masquages,
  déplacements, tailles, données et widgets du style affiché recopiés sur les autres (et leur mode toujours
  allumé si « Toujours allumé suit le style » est cochée).

### v0.6.3
- Aiguilles de widget **découpées en tronçons de 90° au plus**, plus un tronçon pour la valeur maximale, exactement
  comme les compteurs des cadrans officiels (les aiguilles d'un seul tenant ne s'affichaient pas sur la montre).
- Case **« Tous les styles »** (cochée par défaut) : déplacements, masquages, tailles, données et widgets sont
  recopiés sur les éléments correspondants des autres styles (même nom, même endroit) ; case « et le mode
  toujours allumé ».

### v0.6.2
- Fenêtre **« Nom du cadran »** à l'enregistrement et à l'envoi (nom sur la montre et nom du fichier).
- Pour une création existante : **mettre à jour** (même identifiant, remplace sur la montre) ou **enregistrer
  comme nouvelle création** (nouvel identifiant).
- Nom déjà pris par une autre création : avertissement et proposition « (2) » ; jamais d'écrasement.

### v0.6.1
- **Zoom du fond** (100 à 250 %) et décalages ↔ ↕ pour tous les fonds sauf la photo (qui a les siens) : on cache
  un contour disgracieux en ne gardant que la zone voulue. Dans l'aperçu : glisser sur une zone vide déplace le
  fond, la molette zoome ; bouton « Recentrer ».

### v0.6.0 — mode expert, second volet
- **Ajout d'éléments au fichier** (`FaceBin.build_with`, `xiaomi/create.py`) : tables d'enregistrements
  réécrites, identifiants libres, dispositions renumérotées par thème, insertion sous les aiguilles de l'heure.
- **Remplacer un widget d'origine** par une *aiguille seule* (style dessiné ou de la bibliothèque, couleur,
  taille, tour complet / 270° / 180°, graduations) ou des *chiffres seuls* (36 polices, couleur, taille, « % »
  pour les pourcentages), avec ou sans **icône** (pas, batterie, cœur, calories, humidité, altitude).
- **Ajouter un widget** n'importe où, même sur un cadran qui n'en avait pas.
- **Taille des widgets d'origine** (50 à 150 %) : copies mises à l'échelle (images, listes, aiguilles, groupes,
  positions) ; les éléments partagés avec d'autres widgets restent intacts.
- Angles des aiguilles de donnée lus en signé (aperçu des compteurs corrigé).

### v0.5.0 — mode expert, premier volet
- **Aperçu interactif** : clic pour sélectionner, glisser pour déplacer, flèches (1 px / Maj 10 px), Suppr pour
  masquer.
- **Éléments du cadran** : liste avec cases visible/masqué ; les compteurs (disque + chiffres + aiguilles + point
  central) sont regroupés automatiquement et se déplacent d'un bloc.
- **Changer la donnée** d'un compteur (batterie, objectif de pas, objectif de calories, humidité) ou d'un nombre
  (pas, cœur, calories, altitude…).
- Fond **« Aucun (noir) »** et bouton **« Vider le cadran »** (tout masquer sauf l'heure).
- Le mode « toujours allumé » suit les déplacements et masquages (case pour les dissocier).
- Dans le fichier : déplacer = nouvelle position dans la disposition ; masquer = position hors écran ; donnée =
  code de source de l'élément.

### v0.4.6
- Chemins **lisibles et modifiables** (`Ce PC\HONOR Magic V2\Mémoire de stockage interne\…`), à taper, coller
  ou choisir ; le dossier est retrouvé nom par nom depuis « Ce PC » (l'identifiant interne mémorisé avant était
  refusé : « Paramètre incorrect »). Anciens réglages convertis automatiquement.
- Boutons **Vérifier** (nombre de cadrans trouvés, ou étape manquante avec le contenu du dossier) et
  **Ouvrir le journal de lecture** ; le journal est écrit dans tous les cas, erreur complète comprise.

### v0.4.5
- Lecture du téléphone réécrite avec les éléments Shell (IShellItem) : énumération et lecture directe des
  fichiers par flux, sans le copier-coller de l'Explorateur (qui ne fonctionnait pas en tâche de fond).
- Envoi vers Download par IFileOperation (copie synchrone, vérifiée).
- Journal de lecture `lecture.log` (dans %APPDATA%\HyperOS-wcreator) indiqué en cas d'échec.

### v0.4.4
- Sélecteur et lecture du téléphone : la mémoire interne d'un téléphone MTP n'est pas marquée « dossier » par
  l'Explorateur ; on tente désormais d'ouvrir tout élément qui n'est pas un fichier. Message explicite quand un
  dossier reste vide ou inaccessible ; refermer puis rouvrir un nœud le relit.

### v0.4.3
- Sélecteur de dossier maison (`studio/shellbrowser.py`) : la fenêtre « Rechercher un dossier » de Windows
  refusait les dossiers du téléphone (« Le dossier ne peut pas être utilisé »). Le nouveau sélecteur parcourt
  Ce PC › téléphone › … avec les objets de l'Explorateur.

### v0.4.2
- Bibliothèque de **64 aiguilles en images** (`src/studio/assets/aiguilles/`, pointe en haut, pivot dans
  `catalogue.json`), utilisables pour les heures/minutes et pour la trotteuse ; teinte facultative.
- **Taille réglable** des aiguilles des heures, des minutes et de la trotteuse (50 à 130 %), y compris pour les
  aiguilles d'origine.
- Si une aiguille est plus large que l'image d'origine, l'image est **élargie** et le pivot (données de
  l'aiguille, dispositions et groupes de tous les thèmes) est recalé, au lieu de rapetisser l'aiguille.
- Cadrans 11 et 17 de la bibliothèque retirés (aiguilles dessinées dans l'image).

### v0.4.1
- Bibliothèque de **27 cadrans complets** (25 depuis la v0.4.2) (`src/studio/assets/cadrans/`) : mode de fond « Cadran de la
  bibliothèque ». On peut ajouter ses propres images dans `Mes créations/Bibliothèque/Cadrans`
  (bouton « Ajouter mes propres cadrans… »).

### v0.4.0 — nouvelle application
- Lecture des cadrans du téléphone (USB/MTP via l'Explorateur, avec cache local) ou d'un dossier ordinaire.
- Éditeur simple avec aperçu en direct, bibliothèques d'aiguilles, de polices, de fonds et de palettes.
- Compilateur maison au format officiel : images et listes d'images réencodées (RLE LVGL), miniatures
  régénérées, nom traduit, identifiant `99xxxxxxxxxx` propre à chaque création.
- Créations enregistrées avec leur projet : on peut les rouvrir et les retoucher sans perte.

### Étape 1

- Base Mi Create v1.1.1 importée.
- **Watch S5** ajoutée : code modèle `562`, écran rond 480×480, 76 sources de données.
- Ajout aussi de la Redmi Watch 6 / 6 Active / 6 Lite et de la Band 10 Pro.
- Compilateur EasyFace **v4.51** (24/11/2026) à la place de la v4.22.
- Interface en **français** par défaut.
- Mise à jour automatique depuis le dépôt Mi Create d'origine **désactivée**, pour ne pas écraser ce fork.
- Réglages séparés de Mi Create (clé `HyperOS-wcreator`), les deux peuvent cohabiter.

### Étape 2 (v0.2.0)
- Choix du mode au démarrage, assistant du mode simplifié (`src/simple/`).

### v0.2.1
- Identifiant de cadran unique (9 chiffres) par projet. L'ID par défaut de Mi Create (`167210065`), partagé par tous les projets, est remplacé automatiquement à la compilation.

### Étape 3 (v0.3.0)
- **Qualité de la miniature** (menu *Fichier*) : *Maximale*, *Équilibrée* (par défaut, environ 2 fois plus légère) ou *Légère*. La miniature est lissée puis ses couleurs sont réduites, pour que la compression RLE de la montre soit efficace.
- **Rapport après chaque compilation** : affiche la miniature réellement enregistrée dans le `.face` (décodée), puis contrôle la signature, l'identifiant, le nom, la taille de la miniature et le poids total. Il liste aussi les images les plus lourdes du projet.
- Module `utils/facecheck.py` : analyse d'un `.face` et décodage de la miniature (RLE 32 bits BGRA).

### v0.3.1
- **Correction de l'erreur « NullReferenceException » à la compilation** des cadrans numériques. Le compilateur lit la source d'une liste d'images (jour de la semaine…) dans l'attribut `Index_Src`, alors que l'assistant et le modèle hérité de Mi Create écrivaient `Value_Src`. Les projets existants sont réparés automatiquement à la compilation.
- Messages d'erreur du compilateur affichés avec les bons accents (page de code OEM).

### v0.3.2
- Rapport : la miniature n'est signalée qu'au-delà de **200 Ko** (les cadrans officiels Xiaomi sont vers 170 Ko), au lieu de « plus d'un tiers du fichier », qui donnait de fausses alertes sur les cadrans légers. Le conseil affiché dépend de la qualité choisie.
- Rapport : identifiants acceptés jusqu'à 12 chiffres (format des cadrans officiels Xiaomi).


## Installation (Windows, sans Python)

1. Ouvrir la page [Releases](https://github.com/Kahenis/HyperOS-wcreator/releases) et télécharger `HyperOS-wcreator-windows.zip` (dernière version).
2. Décompresser le zip où vous voulez, par exemple dans `C:\Outils\`.
3. Lancer `HyperOS-wcreator\HyperOS-wcreator.exe`.

Chaque envoi sur `main` reconstruit l'exécutable automatiquement (GitHub Actions, Windows). Pour publier une nouvelle version, il suffit de changer `programVersion` dans `src/main.py`.

Pour les développeurs : `pip install -r requirements.txt`, puis `python main.py` depuis `src`.

## Données Watch S5

| Élément | Valeur |
|---|---|
| Code modèle (`DeviceType`) | 562 |
| Écran | 480 × 480, rond, rayon 240, RGB565 |
| Miniature (aperçu) | **480 × 480 uniquement** (table interne du compilateur v4.51), générée automatiquement à chaque compilation |

Sources de données disponibles, avec leur `id` dans le fichier `.fprj` :

- **Heure et date** : heure, minute, seconde (valeur ou chiffre par chiffre), jour, mois, année, jour de la semaine, AM/PM.
- **Activité** : pas `0821`, objectif de pas en % `1021`, distance en km `1821`, calories actives `0823` / % `1023`, temps debout `0824` / % `1024`.
- **Santé** : fréquence cardiaque `0822` (zone `1022`, min `1822`, max `2022`), SpO2 `0825`, stress `0826`, sommeil (durée `0828`, score `1028`, objectif `1828`, qualité `2028`).
- **Météo** : icône `3031`, température °C `2031` / °F, ressentie, min/max du jour et du lendemain, humidité, vent, pression, UV, visibilité, risque de pluie, qualité de l'air, lever et coucher du soleil.
- **Système** : batterie `0841`, charge `1041`, Bluetooth `2041`, verrouillage `3041`, mode sommeil `1841`, alarme.

Le **score de vitalité** (`182B` / `202B`) est présent dans le fichier EasyFace v4.51, mais **désactivé par ses auteurs** (mis en commentaire). Il n'est donc pas proposé pour l'instant.

## Mettre à jour les modèles depuis une nouvelle version d'EasyFace

1. Télécharger le dernier `EasyFace_Gen2_Compiler*.zip` depuis les [Releases EasyFace](https://github.com/m0tral/EasyFace/releases).
2. Remplacer `src/compiler/compile.exe` par le `Compiler.exe` de l'archive, en le renommant.
3. Régénérer les données des modèles :
   ```
   python tools/update_device_data.py chemin\vers\DeviceInfo.db
   ```
4. Si un nouveau modèle est signalé comme « ignoré », ajouter son code dans `src/utils/project.py` et `src/utils/data.py`.

## Prudence

Un cadran défectueux peut bloquer une montre. Il faut toujours tester d'abord dans l'émulateur EasyFace, et seulement ensuite sur la montre.
