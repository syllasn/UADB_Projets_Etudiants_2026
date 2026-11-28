"""Adaptateur du module `frugal` — responsable : Ousmane Diallo.

Le code du membre est dans modules/frugal/upstream (sous-module Git).
Pour brancher : remplacer chaque `self.a_brancher(...)` par l'appel au code du dépôt,
sans changer le format reçu ni le format renvoyé.
"""

from __future__ import annotations

from jokko import Envelope, operation
from adapters._base import Adapter as _Base


class Adapter(_Base):
    nom = "frugal"

    def setup(self) -> None:
        if self.simulation:
            return
        # TODO (Diallo) : importer la boîte à outils de compression et le banc de mesure.
        self.a_brancher("le chargement du banc de mesure")

    @operation("requete/v1", "prediction/v1")
    def benchmark(self, msg: Envelope, **params) -> Envelope:
        """params : modele=<chemin>, appareil=<nom>. Renvoie précision, latence, mémoire, énergie."""
        if not self.simulation:
            self.a_brancher("la mesure d'un modèle")
        return msg.suite("prediction/v1", {
            "domaine": "frugal", "modele": params.get("modele", "?"),
            "resultat": {"latence_ms": None, "memoire_mo": None, "energie_j": None, "precision": None},
            "classe": None, "probabilites": None, "confiance": None, "explication": "SIMULATION"}, source=self.nom)
