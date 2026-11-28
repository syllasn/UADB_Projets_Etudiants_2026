"""Interface commune des modules.

Chaque dépôt d'un membre est enveloppé dans une classe qui hérite de `Module`.
Les opérations sont des méthodes décorées par `@operation(recoit, renvoie)`.
Une opération reçoit une Envelope et renvoie une Envelope : c'est ce contrat
unique qui permet de brancher n'importe quel module dans n'importe quel pipeline.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from .envelope import Envelope


class ModuleError(RuntimeError):
    """Erreur levée par un module ; reprend le format d'erreur commun."""

    def __init__(self, code: str, message: str, service: str, request_id: str | None = None):
        super().__init__(f"[{service}] {code} : {message}")
        self.code, self.message, self.service, self.request_id = code, message, service, request_id

    def to_dict(self) -> dict[str, Any]:
        return {"erreur": {"code": self.code, "message": self.message,
                           "service": self.service, "request_id": self.request_id}}


@dataclass(frozen=True)
class Operation:
    nom: str
    recoit: str
    renvoie: str
    fn: Callable[..., Envelope]


def operation(recoit: str, renvoie: str, nom: str | None = None):
    """Déclare une méthode de module comme opération réutilisable."""

    def deco(fn):
        fn.__jokko_op__ = (nom or fn.__name__, recoit, renvoie)
        return fn

    return deco


class Module:
    nom: str = "module"

    def __init__(self, config: dict[str, Any] | None = None):
        self.config = config or {}
        self._pret = False

    # À surcharger : charger les modèles une seule fois.
    def setup(self) -> None:
        pass

    def operations(self) -> dict[str, Operation]:
        ops: dict[str, Operation] = {}
        for attr in dir(type(self)):
            fn = getattr(type(self), attr, None)
            meta = getattr(fn, "__jokko_op__", None)
            if meta:
                nom, recoit, renvoie = meta
                ops[nom] = Operation(nom, recoit, renvoie, getattr(self, attr))
        return ops

    def appeler(self, nom_op: str, msg: Envelope, **params: Any) -> Envelope:
        if not self._pret:
            self.setup()
            self._pret = True
        ops = self.operations()
        if nom_op not in ops:
            raise ModuleError("OPERATION_INCONNUE", f"{nom_op!r} n'existe pas (disponibles : {', '.join(ops)})",
                              self.nom, msg.request_id)
        op = ops[nom_op]
        if msg.schema != op.recoit:
            raise ModuleError("FORMAT_INATTENDU", f"{self.nom}.{nom_op} reçoit {op.recoit}, pas {msg.schema}",
                              self.nom, msg.request_id)
        sortie = op.fn(msg, **params)
        if not isinstance(sortie, Envelope) or sortie.schema != op.renvoie:
            raise ModuleError("SORTIE_INVALIDE", f"{self.nom}.{nom_op} doit renvoyer {op.renvoie}",
                              self.nom, msg.request_id)
        return sortie
