"""Pipelines déclaratifs : un fichier YAML décrit l'enchaînement des modules.

Exemple :

    nom: agriculture
    etapes:
      - id: transcrire
        utilise: asr_tts_pulaar.asr
      - id: aiguiller
        selon: payload.domaine          # branche selon un champ
        cas:
          agriculture:
            - utilise: mil.yield
              entree: depart            # repart du message initial
            - utilise: rag.rediger
        sinon:
          - utilise: rag.query
      - id: vocaliser
        utilise: asr_tts_pulaar.tts

Règles :
  - une étape reçoit par défaut la sortie de l'étape précédente ;
  - `entree: <id>` la fait repartir de la sortie d'une étape nommée (`depart` = message initial) ;
  - `si: {champ: langue, egal: fuc}` (ou `dans: [...]`) saute l'étape si la condition est fausse ;
  - `params: {...}` est transmis à l'opération ;
  - `selon` + `cas` (+ `sinon`) choisit une sous-liste d'étapes selon la valeur d'un champ ;
  - `optionnel: true` : si l'étape échoue (service en pause, quota épuisé…), la chaîne
    continue avec le message précédent, et l'échec est noté dans payload.avertissements.
    Réservé aux étapes de confort, comme la synthèse vocale : la réponse écrite reste.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from .envelope import Envelope
from .module import ModuleError
from .registry import Registry


class Pipeline:
    def __init__(self, definition: dict[str, Any], registre: Registry):
        self.nom = definition.get("nom", "pipeline")
        self.autoriser_a_cote = bool(definition.get("autoriser_a_cote", False))
        self.etapes = definition["etapes"]
        self.registre = registre

    @classmethod
    def depuis_fichier(cls, chemin: str | Path, registre: Registry) -> "Pipeline":
        return cls(yaml.safe_load(Path(chemin).read_text(encoding="utf-8")), registre)

    def verifier(self) -> list[str]:
        """Vérifie, sans rien exécuter, que chaque cible existe dans modules.yaml."""
        entrees = self.registre.catalogue()
        catalogue = {c["cible"] for c in entrees}
        a_cote = {c["cible"] for c in entrees if c["deploiement"] == "a_cote"}
        problemes: list[str] = []

        def parcourir(etapes):
            for e in etapes:
                if "utilise" in e and e["utilise"] not in catalogue:
                    problemes.append(f"cible inconnue : {e['utilise']}")
                elif "utilise" in e and e["utilise"] in a_cote and not self.autoriser_a_cote:
                    problemes.append(f"{e['utilise']} tourne à côté de la plateforme : "
                                     "ajouter `autoriser_a_cote: true` au pipeline pour l'utiliser en analyse")
                for sous in e.get("cas", {}).values():
                    parcourir(sous)
                parcourir(e.get("sinon", []))

        parcourir(self.etapes)
        return problemes

    def executer(self, msg: Envelope) -> tuple[Envelope, dict[str, Envelope]]:
        sorties: dict[str, Envelope] = {"depart": msg}
        final = self._executer(self.etapes, msg, sorties)
        return final, sorties

    def _executer(self, etapes: list[dict[str, Any]], courant: Envelope, sorties: dict[str, Envelope]) -> Envelope:
        for i, e in enumerate(etapes):
            entree = sorties[e["entree"]] if "entree" in e else courant
            if "si" in e and not self._condition(e["si"], entree):
                continue
            try:
                if "selon" in e:
                    valeur = entree.get(e["selon"])
                    branche = e.get("cas", {}).get(valeur, e.get("sinon", []))
                    resultat = self._executer(branche, entree, sorties)
                else:
                    resultat = self.registre.appeler(e["utilise"], entree, **e.get("params", {}))
            except ModuleError as err:
                if not e.get("optionnel"):
                    raise
                note = {"etape": e.get("id", e.get("utilise", "?")), "code": err.code, "message": err.message}
                payload = {**entree.payload, "avertissements": [*entree.payload.get("avertissements", []), note]}
                resultat = entree.suite(entree.schema, payload, source=f"{err.service}:échec")
            sorties[e.get("id", f"{e.get('utilise', 'branche')}#{i}")] = resultat
            courant = resultat
        return courant

    @staticmethod
    def _condition(c: dict[str, Any], msg: Envelope) -> bool:
        valeur = msg.get(c["champ"])
        if "egal" in c:
            return valeur == c["egal"]
        if "dans" in c:
            return valeur in c["dans"]
        if "different" in c:
            return valeur != c["different"]
        raise ValueError(f"Condition non reconnue : {c}")
