"""Adaptateur du module `voicebot` — responsable : Mamadou Absa Gueye.

Le code du membre est dans modules/voicebot/upstream (sous-module Git).
Pour brancher : remplacer chaque `self.a_brancher(...)` par l'appel au code du dépôt,
sans changer le format reçu ni le format renvoyé.
"""

from __future__ import annotations

from jokko import Envelope, operation
from adapters._base import Adapter as _Base


class Adapter(_Base):
    nom = "voicebot"

    def setup(self) -> None:
        if self.simulation:
            return
        # TODO (Gueye) : charger ASR wolof/français, base des démarches, TTS.
        self.a_brancher("le chargement du voicebot")

    @operation("requete/v1", "transcription/v1")
    def transcrire(self, msg: Envelope, **params) -> Envelope:
        saisi = self.texte_saisi(msg)
        if saisi:
            return msg.suite("transcription/v1", {
                "texte": saisi, "langue_detectee": msg.langue, "confiance": 1.0,
                "duree_audio_s": None, "modele": "saisie clavier"}, source=self.nom)
        if not self.simulation:
            self.a_brancher("la transcription wolof/français")
        return msg.suite("transcription/v1", {
            "texte": "[SIMULATION] question transcrite", "langue_detectee": msg.langue,
            "confiance": 0.0, "duree_audio_s": None, "modele": "voicebot-asr"}, source=self.nom)

    @operation("requete/v1", "reponse/v1")
    def dialogue(self, msg: Envelope, **params) -> Envelope:
        """Chaîne services publics complète : audio -> réponse sur une démarche administrative."""
        if not self.simulation:
            self.a_brancher("le dialogue services publics")
        return msg.suite("reponse/v1", {
            "texte": "[SIMULATION] pièces à fournir pour un extrait de naissance",
            "domaine": "services_publics", "sources": [], "confiance": 0.0,
            "audio": None, "questions_suivantes": []}, source=self.nom)

    @operation("reponse/v1", "reponse/v1")
    def vocaliser(self, msg: Envelope, **params) -> Envelope:
        payload = dict(msg.payload)
        if not self.simulation:
            self.a_brancher("la synthèse wolof/français")
        payload["audio"] = {"format": "wav", "frequence_hz": 16000, "donnees_base64": "SIMULATION"}
        return msg.suite("reponse/v1", payload, source=self.nom)
