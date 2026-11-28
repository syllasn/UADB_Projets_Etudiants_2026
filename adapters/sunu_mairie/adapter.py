"""Adaptateur `sunu_mairie` — responsable : Morlaye Cissé.

Agent d'état civil en pulaar (serveur backend-sunu-mairie-pulaar, déployé à part).
Opération `informer` : mode information, via POST {serveur_url}/chat
    corps  {"session_id": str, "message": str}, en-tête Authorization: Bearer <jeton citoyen>
    retour {"reply": str}   (réponse en pulaar relu, ou en français si non relu)

Authentification : le serveur vérifie un jeton Supabase (JWT) qui expire au bout
d'environ une heure. L'adaptateur se connecte donc lui-même avec un compte
citoyen de TEST (email + mot de passe) et renouvelle le jeton à l'expiration :
    POST {supabase_url}/auth/v1/token?grant_type=password   en-tête apikey: <clé anon publique>
À défaut, un jeton fixe (SUNU_MAIRIE_JETON) est accepté, pour un test de moins d'une heure.

Le parcours administratif complet (questions une à une, pièces, acte) passe par
le WebSocket /ws/v2 du serveur ; il reste dans l'application de Cissé.
"""

from __future__ import annotations

import json
import threading
import time

from jokko import Envelope, ModuleError, operation
from adapters._base import Adapter as _Base


class Adapter(_Base):
    nom = "sunu_mairie"

    def setup(self) -> None:
        self._verrou = threading.Lock()
        self._jeton, self._expire = None, 0.0
        if self.simulation:
            return
        c = self.config
        if not c.get("serveur_url"):
            raise ModuleError("CONFIG_MANQUANTE", "SUNU_MAIRIE_URL doit être défini", self.nom)
        self._par_compte = all(c.get(k) for k in ("supabase_url", "supabase_anon_key", "email", "mot_de_passe"))
        if not self._par_compte and not c.get("jeton"):
            raise ModuleError("CONFIG_MANQUANTE",
                              "définir le compte de test (SUNU_MAIRIE_SUPABASE_URL, SUNU_MAIRIE_SUPABASE_ANON_KEY, "
                              "SUNU_MAIRIE_EMAIL, SUNU_MAIRIE_MOT_DE_PASSE) ou, à défaut, SUNU_MAIRIE_JETON", self.nom)

    def _jeton_valide(self, forcer: bool = False) -> str:
        if not self._par_compte:
            return self.config["jeton"]
        with self._verrou:
            if forcer or not self._jeton or time.time() > self._expire - 60:
                c = self.config
                corps, _ = self.http(f"{c['supabase_url'].rstrip('/')}/auth/v1/token?grant_type=password",
                                     json_corps={"email": c["email"], "password": c["mot_de_passe"]},
                                     entetes={"apikey": c["supabase_anon_key"]}, delai=30)
                rep = json.loads(corps)
                if "access_token" not in rep:
                    raise ModuleError("CONNEXION_REFUSEE", "compte de test refusé par Supabase", self.nom)
                self._jeton, self._expire = rep["access_token"], time.time() + float(rep.get("expires_in", 3600))
            return self._jeton

    def _chat(self, msg: Envelope, question: str, forcer: bool = False) -> str:
        corps, _ = self.http(f"{self.config['serveur_url'].rstrip('/')}/chat",
                             json_corps={"session_id": msg.session_id or msg.request_id, "message": question},
                             entetes={"Authorization": f"Bearer {self._jeton_valide(forcer)}"},
                             delai=60, request_id=msg.request_id)
        return json.loads(corps).get("reply", "")

    @operation("transcription/v1", "reponse/v1")
    def informer(self, msg: Envelope, **params) -> Envelope:
        question = (msg.payload or {}).get("texte") or ""
        if self.simulation:
            reponse = "[SIMULATION] réponse SUNU-MAIRIE sur l'état civil"
        else:
            try:
                reponse = self._chat(msg, question)
            except ModuleError as e:
                if self._par_compte and " -> 401" in e.message:   # jeton expiré entre-temps : une reconnexion
                    reponse = self._chat(msg, question, forcer=True)
                else:
                    raise
        return msg.suite("reponse/v1", {
            "texte": reponse, "domaine": "services_publics",
            "sources": [{"type": "service", "id": "sunu-mairie", "titre": "SUNU-MAIRIE (état civil)"}],
            "confiance": None, "audio": None, "questions_suivantes": []}, source=self.nom, langue="fuc")
