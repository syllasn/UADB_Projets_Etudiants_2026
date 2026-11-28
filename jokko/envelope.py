"""Enveloppe commune à tous les messages échangés entre modules.

Voir la section « Les cinq formats JSON communs » du plan de travail.
"""

from __future__ import annotations

import copy
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

FORMATS = (
    "requete/v1",
    "transcription/v1",
    "reponse/v1",
    "prediction/v1",
    "alerte/v1",
)

LANGUES = ("wol", "fra", "fuc")  # ISO 639-3 : wolof, français, pulaar


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class Envelope:
    schema: str
    payload: dict[str, Any]
    langue: str = "fra"
    source: str = "inconnu"
    request_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    session_id: str | None = None
    timestamp: str = field(default_factory=_now)
    trace: list[str] = field(default_factory=list)  # modules traversés, pour le débogage
    options: dict[str, Any] = field(default_factory=dict)  # choix de l'usager transmis à toute la chaîne (ex. cours_id)

    def __post_init__(self) -> None:
        if self.schema not in FORMATS:
            raise ValueError(f"Format inconnu : {self.schema!r} (attendu : {', '.join(FORMATS)})")
        if self.langue not in LANGUES:
            raise ValueError(f"Langue inconnue : {self.langue!r} (attendu : {', '.join(LANGUES)})")

    def suite(self, schema: str, payload: dict[str, Any], source: str, langue: str | None = None) -> "Envelope":
        """Message suivant dans la chaîne : garde request_id, session et trace."""
        return Envelope(
            schema=schema,
            payload=payload,
            langue=langue or self.langue,
            source=source,
            request_id=self.request_id,
            session_id=self.session_id,
            trace=[*self.trace, source],
            options=dict(self.options),
        )

    def get(self, chemin: str, defaut: Any = None) -> Any:
        """Lit un champ par chemin pointé, ex. 'payload.domaine' ou 'langue'."""
        valeur: Any = self.to_dict()
        for morceau in chemin.split("."):
            if not isinstance(valeur, dict) or morceau not in valeur:
                return defaut
            valeur = valeur[morceau]
        return valeur

    def to_dict(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "timestamp": self.timestamp,
            "schema": self.schema,
            "source": self.source,
            "langue": self.langue,
            "session_id": self.session_id,
            "trace": list(self.trace),
            "options": dict(self.options),
            "payload": copy.deepcopy(self.payload),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Envelope":
        champs = {k: data[k] for k in ("schema", "payload") if k in data}
        for k in ("langue", "source", "request_id", "session_id", "timestamp", "trace", "options"):
            if data.get(k) is not None:
                champs[k] = data[k]
        return cls(**champs)
