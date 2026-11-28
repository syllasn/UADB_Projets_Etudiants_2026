"""Utiliser un module JOKKO-IA dans un autre projet, sans pipeline YAML.

    JOKKO_SIMULATION=1 python exemples/reutiliser_un_module.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jokko import Envelope, Registry  # noqa: E402

registre = Registry()

# 1. Construire un message au format commun.
msg = Envelope(schema="requete/v1", langue="fuc", source="mon-projet",
               payload={"canal": "voix", "audio": {"format": "wav", "frequence_hz": 16000,
                                                   "donnees_base64": "UklGR..."},
                        "localisation": {"region": "Matam"}})

# 2. Appeler une seule opération d'un module, comme une fonction.
transcription = registre.appeler("asr_tts_pulaar.asr", msg)
print(transcription.payload["texte"])

# 3. Ou récupérer le module et l'appeler directement.
mil = registre.module("mil")
prevision = mil.appeler("yield", msg)
print(prevision.payload["resultat"])
