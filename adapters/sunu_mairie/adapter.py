"""Adaptateur `sunu_mairie` — responsable : Morlaye Cissé.

Agent d'état civil en pulaar (serveur backend-sunu-mairie-pulaar, déployé à part).
Opération `informer` : mode information, via POST {serveur_url}/chat
    corps  {"session_id": str, "message": str}, en-tête Authorization: Bearer <jeton citoyen>
    retour {"reply": str}   (réponse en pulaar relu, ou en français si non relu)

Le parcours administratif complet (questions une à une, pièces, acte) passe par
le WebSocket /ws/v2 du serveur ; il reste dans l'application de Cissé et n'est
pas réimplémenté ici.
"""

from __future__ import annotations

import json

from jokko import Envelope, ModuleError, operation
from adapters._base import Adapter as _Base


class Adapter(_Base):
    nom = "sunu_mairie"

    def setup(self) -> None:
        if self.simulation:
            return
        if not self.config.get("serveur_url") or not self.config.get("jeton"):
            raise ModuleError("CONFIG_MANQUANTE",
                              "SUNU_MAIRIE_URL et SUNU_MAIRIE_JETON doivent être définis dans .env", self.nom)

    @operation("transcription/v1", "reponse/v1")
    def informer(self, msg: Envelope, **params) -> Envelope:
        question = (msg.payload or {}).get("texte") or ""
        if self.simulation:
            reponse = "[SIMULATION] réponse SUNU-MAIRIE sur l'état civil"
        else:
            corps, _ = self.http(f"{self.config['serveur_url'].rstrip('/')}/chat",
                                 json_corps={"session_id": msg.session_id or msg.request_id, "message": question},
                                 entetes={"Authorization": f"Bearer {self.config['jeton']}"},
                                 delai=60, request_id=msg.request_id)
            reponse = json.loads(corps).get("reply", "")
        return msg.suite("reponse/v1", {
            "texte": reponse, "domaine": "services_publics",
            "sources": [{"type": "service", "id": "sunu-mairie", "titre": "SUNU-MAIRIE (état civil)"}],
            "confiance": None, "audio": None, "questions_suivantes": []}, source=self.nom, langue="fuc")
