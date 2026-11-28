"""Adaptateur du module `firewall` — responsable : Fatou Mbengue.

Le code du membre est dans modules/firewall/upstream (sous-module Git).
Pour brancher : remplacer chaque `self.a_brancher(...)` par l'appel au code du dépôt,
sans changer le format reçu ni le format renvoyé.
"""

from __future__ import annotations

from jokko import ModuleError
from jokko import Envelope, operation
from adapters._base import Adapter as _Base


class Adapter(_Base):
    nom = "firewall"

    def setup(self) -> None:
        if self.simulation:
            return
        # TODO (Mbengue) : charger le classifieur de trafic.
        self.a_brancher("le chargement du pare-feu ML")

    @operation("requete/v1", "requete/v1")
    def inspecter(self, msg: Envelope, **params) -> Envelope:
        """Laisse passer la requête, ou lève une ModuleError si le trafic est jugé malveillant."""
        if not self.simulation:
            # TODO (Mbengue) : if self.classifieur.est_attaque(meta_requete): raise ModuleError(...)
            self.a_brancher("l'inspection du trafic")
        return msg.suite("requete/v1", dict(msg.payload), source=self.nom)
