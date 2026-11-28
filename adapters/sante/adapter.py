"""Adaptateur du module `sante` — responsable : Fawade Boye.

Le code du membre est dans modules/sante/upstream (sous-module Git).
Pour brancher : remplacer chaque `self.a_brancher(...)` par l'appel au code du dépôt,
sans changer le format reçu ni le format renvoyé.
"""

from __future__ import annotations

from jokko import Envelope, operation
from adapters._base import Adapter as _Base


class Adapter(_Base):
    nom = "sante"

    def setup(self) -> None:
        if self.simulation:
            return
        # TODO (Boye) : charger le modèle global issu de l'apprentissage fédéré.
        self.a_brancher("le chargement du modèle de diagnostic")

    @operation("requete/v1", "prediction/v1")
    def diagnose(self, msg: Envelope, **params) -> Envelope:
        """Renvoie une orientation (consulter, urgence, conseil), jamais un diagnostic définitif."""
        if not self.simulation:
            self.a_brancher("l'orientation médicale")
        return msg.suite("prediction/v1", {
            "domaine": "sante", "modele": "diagnostic-federe", "resultat": None,
            "classe": "consulter", "probabilites": {"consulter": 1.0},
            "confiance": 0.0, "explication": "SIMULATION"}, source=self.nom)
