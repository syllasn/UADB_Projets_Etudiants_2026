"""Prépare le modèle DDoS de Fatou Mbengue pour l'orchestrateur.

    python scripts/preparer_modele_ddos.py            # -> .jokko/modeles/ddos
    python scripts/preparer_modele_ddos.py --dest /data/models/ddos

Extrait artefacts_ddos.zip (livré dans son dépôt) vers un dossier hors Git, après
une vérification de sécurité : un fichier .joblib est un « pickle » Python, qui
peut exécuter du code à l'ouverture. Le script le charge donc d'abord avec un
chargeur restreint, qui n'accepte que les objets XGBoost, scikit-learn et NumPy
et refuse tout autre objet AVANT de le créer. Affiche le dossier préparé.

(joblib insère les tableaux NumPy en données brutes dans le flux : une lecture
purement statique des références perd le fil après le premier tableau ; d'où ce
chargement restreint, qui suit exactement le même chemin que joblib.load.)
"""

from __future__ import annotations

import argparse
import io
import json
import sys
import zipfile
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
ARCHIVE = RACINE / "modules/ddos/upstream/artefacts_ddos.zip"
FICHIERS = ("model.joblib", "scaler.joblib", "metadata.json")
AUTORISES = ("xgboost.", "sklearn.", "numpy", "joblib.numpy_pickle")
BUILTINS_AUTORISES = {"bytearray", "bytes", "set", "frozenset", "slice", "complex"}


class ObjetRefuse(Exception):
    pass


def autorise(module: str, nom: str) -> bool:
    if module == "builtins":
        return nom in BUILTINS_AUTORISES
    return f"{module}.".startswith(AUTORISES) or module.startswith(AUTORISES)


def verifier(donnees: bytes, nom_fichier: str) -> list[str]:
    """Charge le pickle joblib avec un chargeur restreint ; renvoie les objets créés.

    Lève ObjetRefuse au premier objet hors liste, avant qu'il soit construit.
    """
    from joblib.numpy_pickle import NumpyUnpickler

    vus: list[str] = []

    class ChargeurRestreint(NumpyUnpickler):
        def find_class(self, module, nom):
            if not autorise(module, nom):
                raise ObjetRefuse(f"{module}.{nom}")
            vus.append(f"{module}.{nom}")
            return super().find_class(module, nom)

    ChargeurRestreint(nom_fichier, io.BytesIO(donnees), ensure_native_byte_order=False).load()
    return sorted(set(vus))


def preparer(dest: Path, archive: Path = ARCHIVE) -> Path:
    if not archive.exists():
        raise SystemExit(f"Archive introuvable : {archive} (git submodule update --init ?)")
    with zipfile.ZipFile(archive) as z:
        manquants = [f for f in FICHIERS if f not in z.namelist()]
        if manquants:
            raise SystemExit(f"Fichiers absents de l'archive : {', '.join(manquants)}")
        for nom in ("model.joblib", "scaler.joblib"):
            try:
                verifier(z.read(nom), nom)
            except ObjetRefuse as e:
                raise SystemExit(f"REFUSÉ : {nom} contient un objet non autorisé : {e}")
        meta = json.loads(z.read("metadata.json"))
        if meta.get("is_demo"):
            print("Attention : metadata.json indique un modèle de démonstration.", file=sys.stderr)
        dest.mkdir(parents=True, exist_ok=True)
        for nom in FICHIERS:
            (dest / nom).write_bytes(z.read(nom))
    return dest


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--dest", default=str(RACINE / ".jokko/modeles/ddos"))
    a = p.parse_args()
    print(preparer(Path(a.dest)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
