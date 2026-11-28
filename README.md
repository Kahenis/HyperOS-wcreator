# HyperOS-wcreator

Éditeur de cadrans pour montres Xiaomi sous HyperOS, avec la **Xiaomi Watch S5** comme cible principale.

Projet privé, basé sur [Mi Create](https://github.com/ooflet/Mi-Create) (ooflet, GPL-3.0). La compilation est assurée par le compilateur [EasyFace](https://github.com/m0tral/EasyFace) (m0tral).

## Modes

Au démarrage, l'application propose deux modes (choix mémorisable, réinitialisable dans le menu Fichier) :

- **Mode simplifié** : un assistant en 5 étapes génère un cadran complet, avec aperçu en direct. Les étapes : nom et montre, fond (couleur ou image recadrée automatiquement, graduations), heure (numérique avec jour et date, ou analogique avec trotteuse ; couleurs, police, graisse), jusqu'à 4 données (pas, cœur, batterie, calories, SpO2, stress, sommeil, météo…), puis création et compilation. Le projet s'ouvre ensuite dans l'éditeur pour d'éventuels ajustements.
- **Mode expert** : l'éditeur complet hérité de Mi Create.

L'assistant est aussi accessible depuis l'écran d'accueil et depuis *Fichier › Nouveau cadran avec l'assistant…*.

## Historique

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
