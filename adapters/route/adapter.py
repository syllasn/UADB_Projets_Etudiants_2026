"""Adaptateur du module `route` — responsable : Alioune Sene.

Le code du membre est dans modules/route/upstream (sous-module Git).
Pour brancher : remplacer chaque `self.a_brancher(...)` par l'appel au code du dépôt,
sans changer le format reçu ni le format renvoyé.
"""

from __future__ import annotations

from jokko import Envelope, operation
from adapters._base import Adapter as _Base


class Adapter(_Base):
    nom = "route"

    def setup(self) -> None:
        if self.simulation:
            return
        # TODO (Sene) : charger le modèle de risque (version allégée de Diallo si disponible).
        self.a_brancher("le chargement du modèle de risque")

    @operation("requete/v1", "prediction/v1")
    def risk(self, msg: Envelope, **params) -> Envelope:
        if not self.simulation:
            # TODO (Sene) : capteurs = msg.payload["capteurs"] ; classe, probas = self.modele.predire(capteurs)
            self.a_brancher("l'évaluation du risque")
        return msg.suite("prediction/v1", {
            "domaine": "route", "modele": "risque-routier", "resultat": None,
            "classe": "eleve", "probabilites": {"eleve": 1.0},
            "confiance": 0.0, "explication": "SIMULATION"}, source=self.nom)

    @operation("prediction/v1", "alerte/v1")
    def alerte(self, msg: Envelope, **params) -> Envelope:
        niveau = {"eleve": "danger", "moyen": "attention"}.get(msg.payload.get("classe"), "info")
        return msg.suite("alerte/v1", {
            "type": "risque_routier", "niveau": niveau,
            "message": params.get("message", "Risque routier détecté"),
            "action_recommandee": "Ralentir" if niveau != "info" else None,
            "audio": None, "valable_jusqu_a": None}, source=self.nom)
