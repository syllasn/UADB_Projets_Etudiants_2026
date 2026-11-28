"""Outils communs aux adaptateurs."""

from __future__ import annotations

import os

from jokko import Module


class Adapter(Module):
    """Base des adaptateurs.

    simulation = True  -> renvoie une sortie factice, au bon format, marquée SIMULATION.
                          Sert à tester les pipelines avant que le vrai code soit branché.
    simulation = False -> appelle le code du dépôt du membre (modules/<nom>/upstream).
    """

    @property
    def simulation(self) -> bool:
        if "simulation" in self.config:
            return bool(self.config["simulation"])
        return os.environ.get("JOKKO_SIMULATION", "1") == "1"

    def a_brancher(self, quoi: str):
        raise NotImplementedError(
            f"[{self.nom}] {quoi} n'est pas encore branché au code du dépôt. "
            f"Compléter adapters/{self.nom}/adapter.py, ou lancer avec JOKKO_SIMULATION=1."
        )
