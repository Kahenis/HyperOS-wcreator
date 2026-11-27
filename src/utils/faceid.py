"""HyperOS-wcreator - identifiants de cadran (9 chiffres, sans dépendance Qt)."""

import secrets

DEFAULT_FACE_ID = "167210065"  # identifiant par défaut de Mi Create, partagé par tous les projets


def newFaceId() -> str:
    """Identifiant aléatoire de 9 chiffres, sans zéro en tête."""
    while True:
        faceId = str(secrets.randbelow(900_000_000) + 100_000_000)
        if faceId != DEFAULT_FACE_ID:
            return faceId


def needsNewFaceId(faceId) -> bool:
    """Vrai si l'identifiant est absent, invalide ou égal à celui par défaut."""
    faceId = str(faceId or "")
    return faceId == DEFAULT_FACE_ID or not faceId.isdigit() or len(faceId) != 9
