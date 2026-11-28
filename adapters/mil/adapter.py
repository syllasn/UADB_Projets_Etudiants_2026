"""Adaptateur du module `mil` — responsable : Amadou Dieye Sarr.

Le code du membre est dans modules/mil/upstream (sous-module Git).
Pour brancher : remplacer chaque `self.a_brancher(...)` par l'appel au code du dépôt,
sans changer le format reçu ni le format renvoyé.
"""

from __future__ import annotations

from jokko import Envelope, operation
from adapters._base import Adapter as _Base


class Adapter(_Base):
    nom = "mil"

    def setup(self) -> None:
        if self.simulation:
            return
        # TODO (Sarr) : charger le modèle de rendement et l'accès aux indices satellitaires.
        self.a_brancher("le chargement du modèle de rendement")

    @operation("requete/v1", "prediction/v1", nom="yield")
    def yield_(self, msg: Envelope, **params) -> Envelope:
        if not self.simulation:
            # TODO (Sarr) : zone = msg.payload["localisation"] ; valeur, bas, haut = self.modele.predire(zone)
            self.a_brancher("la prédiction de rendement")
        return msg.suite("prediction/v1", {
            "domaine": "agriculture", "modele": "mil-rendement",
            "resultat": {"valeur": 0, "unite": "kg/ha", "intervalle": [0, 0]},
            "classe": None, "probabilites": None, "confiance": 0.0,
            "explication": "SIMULATION"}, source=self.nom)
