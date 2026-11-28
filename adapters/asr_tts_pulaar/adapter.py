"""Adaptateur du module `asr_tts_pulaar` — responsable : Morlaye Cissé.

Le code du membre est dans modules/asr_tts_pulaar/upstream (sous-module Git).
Pour brancher : remplacer chaque `self.a_brancher(...)` par l'appel au code du dépôt,
sans changer le format reçu ni le format renvoyé.
"""

from __future__ import annotations

from jokko import Envelope, operation
from adapters._base import Adapter as _Base


class Adapter(_Base):
    nom = "asr_tts_pulaar"

    def setup(self) -> None:
        if self.simulation:
            return
        # TODO (Cissé) : charger les modèles depuis le dépôt, une seule fois.
        # ex. from pulaar_asr.inference import load_model ; self.asr_model = load_model("/data/models/asr-pulaar")
        self.a_brancher("le chargement des modèles ASR/TTS")

    @operation("requete/v1", "transcription/v1")
    def asr(self, msg: Envelope, **params) -> Envelope:
        if self.simulation:
            texte = "[SIMULATION] question transcrite en pulaar"
        else:
            # TODO (Cissé) : audio = base64 -> WAV 16 kHz ; texte = self.asr_model.transcribe(audio)
            self.a_brancher("la transcription")
        return msg.suite("transcription/v1", {
            "texte": texte, "langue_detectee": "fuc", "confiance": 0.0 if self.simulation else None,
            "duree_audio_s": None, "modele": "asr-pulaar"}, source=self.nom, langue="fuc")

    @operation("reponse/v1", "reponse/v1")
    def tts(self, msg: Envelope, **params) -> Envelope:
        payload = dict(msg.payload)
        if self.simulation:
            payload["audio"] = {"format": "wav", "frequence_hz": 16000, "donnees_base64": "SIMULATION"}
        else:
            # TODO (Cissé) : wav = self.tts_model.synthesize(payload["texte"]) ; encoder en base64
            self.a_brancher("la synthèse vocale")
        return msg.suite("reponse/v1", payload, source=self.nom)
