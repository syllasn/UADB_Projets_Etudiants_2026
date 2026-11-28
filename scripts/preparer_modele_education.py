"""Télécharge le modèle du chatbot éducatif d'Ousmane Diallo (GGUF).

    python scripts/preparer_modele_education.py              # -> .jokko/modeles/education/<fichier>.gguf
    EDUCATION_MODELE_SHA256=<empreinte> python scripts/preparer_modele_education.py

Lit version.json dans le dépôt Hugging Face de l'auteur (le même que son
application), télécharge le fichier indiqué et affiche son empreinte SHA-256.
Si EDUCATION_MODELE_SHA256 est défini, le fichier est refusé s'il ne correspond pas :
c'est la vérification d'intégrité qui manque à l'application mobile.
Un GGUF ne contient que des poids, pas de code Python exécutable.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
DEPOT = os.environ.get("EDUCATION_DEPOT_HF", "https://huggingface.co/ouzoouz/edu-mobile-llm/resolve/main")


def main() -> int:
    dest = Path(os.environ.get("EDUCATION_DOSSIER", RACINE / ".jokko/modeles/education"))
    with urllib.request.urlopen(f"{DEPOT}/version.json", timeout=30) as r:
        info = json.load(r)
    nom = Path(info["nom_fichier"]).name
    if not nom.endswith(".gguf"):
        raise SystemExit(f"Fichier inattendu dans version.json : {nom}")
    url = info.get("url") or f"{DEPOT}/{nom}"
    cible = dest / nom
    dest.mkdir(parents=True, exist_ok=True)
    if not cible.exists():
        print(f"Téléchargement de {nom} (version {info.get('version')})…", file=sys.stderr)
        tmp = cible.with_suffix(".part")
        with urllib.request.urlopen(url, timeout=600) as r, open(tmp, "wb") as f:
            while bloc := r.read(1 << 20):
                f.write(bloc)
        tmp.rename(cible)
    empreinte = hashlib.sha256(cible.read_bytes()).hexdigest()
    attendue = os.environ.get("EDUCATION_MODELE_SHA256", "").strip().lower()
    if attendue and attendue != empreinte:
        cible.unlink()
        raise SystemExit(f"REFUSÉ : empreinte {empreinte} différente de celle attendue")
    print(f"SHA-256 {empreinte}" + ("" if attendue else " (non vérifiée : définir EDUCATION_MODELE_SHA256)"), file=sys.stderr)
    print(cible)
    return 0


if __name__ == "__main__":
    sys.exit(main())
