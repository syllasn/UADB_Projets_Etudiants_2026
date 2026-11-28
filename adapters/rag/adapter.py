"""Adaptateur du module `rag` — responsable : Abdoulaye Diagne Mbaye.

Le code du membre est dans modules/rag/upstream (sous-module Git).
Pour brancher : remplacer chaque `self.a_brancher(...)` par l'appel au code du dépôt,
sans changer le format reçu ni le format renvoyé.
"""

from __future__ import annotations

from jokko import Envelope, operation
from adapters._base import Adapter as _Base


class Adapter(_Base):
    nom = "rag"

    DOMAINES = ("services_publics", "agriculture", "sante", "route", "education")

    def setup(self) -> None:
        if self.simulation:
            return
        # TODO (Mbaye) : charger l'index vectoriel, le graphe et le routeur contextuel.
        self.a_brancher("le chargement du RAG")

    @operation("transcription/v1", "transcription/v1")
    def router(self, msg: Envelope, **params) -> Envelope:
        """Ajoute payload.domaine : sert à aiguiller le pipeline vers le bon module métier."""
        payload = dict(msg.payload)
        if self.simulation:
            payload["domaine"] = params.get("domaine_force", "agriculture")
        else:
            # TODO (Mbaye) : payload["domaine"] = self.routeur.classer(payload["texte"])
            self.a_brancher("le routage")
        return msg.suite("transcription/v1", payload, source=self.nom)

    @operation("transcription/v1", "reponse/v1")
    def query(self, msg: Envelope, **params) -> Envelope:
        if not self.simulation:
            self.a_brancher("la réponse RAG")
        return msg.suite("reponse/v1", {
            "texte": "[SIMULATION] réponse du RAG", "domaine": msg.payload.get("domaine"),
            "sources": [], "confiance": 0.0, "audio": None, "questions_suivantes": []}, source=self.nom)

    @operation("prediction/v1", "reponse/v1")
    def rediger(self, msg: Envelope, **params) -> Envelope:
        """Transforme une prédiction (mil, santé, route) en phrase pour l'usager."""
        r = msg.payload
        if self.simulation:
            res = r.get("resultat") or {}
            texte = f"[SIMULATION] {r.get('domaine')} : {res.get('valeur', r.get('classe'))} {res.get('unite', '')}".strip()
        else:
            self.a_brancher("la rédaction de la réponse")
        return msg.suite("reponse/v1", {
            "texte": texte, "domaine": r.get("domaine"), "sources": [{"type": "modele", "id": r.get("modele")}],
            "confiance": r.get("confiance"), "audio": None, "questions_suivantes": []}, source=self.nom)
