"""Adaptateur `asr_tts_pulaar` — responsable : Morlaye Cissé.

Branche les deux Spaces Hugging Face de Cissé, avec leur contrat exact
(lu dans backend-sunu-mairie-pulaar : asr_client.py et tts_client.py) :

    ASR : POST {asr_url}/transcribe   multipart, champ "audio" (WAV)
          -> {"success": bool, "transcription": str, ...}
    TTS : POST {tts_url}/tts          JSON {"text": ...}, en-tête X-API-Key facultatif
          -> octets WAV

Avant la synthèse, le texte passe par `services.pulaar.texte_pour_synthese`
du dépôt de Cissé (chiffres en toutes lettres, mots français) : sans cette
étape, le modèle MMS-TTS pulaar produit du bruit sur les nombres.
"""

from __future__ import annotations

import base64

from jokko import Envelope, ModuleError, operation
from adapters._base import Adapter as _Base


class Adapter(_Base):
    nom = "asr_tts_pulaar"

    def setup(self) -> None:
        self._preparer = None
        if self.simulation:
            return
        if not self.config.get("asr_url") or not self.config.get("tts_url"):
            raise ModuleError("CONFIG_MANQUANTE", "asr_url et tts_url doivent être renseignés", self.nom)
        self.chemin_upstream()
        from services.pulaar import texte_pour_synthese  # code de Cissé, sans dépendance externe
        self._preparer = texte_pour_synthese

    def _audio(self, msg: Envelope) -> bytes:
        audio = (msg.payload or {}).get("audio") or {}
        donnees = audio.get("donnees_base64")
        if not donnees:
            raise ModuleError("ENTREE_INVALIDE", "payload.audio.donnees_base64 manquant", self.nom, msg.request_id)
        try:
            return base64.b64decode(donnees, validate=True)
        except ValueError:
            raise ModuleError("ENTREE_INVALIDE", "audio base64 illisible", self.nom, msg.request_id)

    @operation("requete/v1", "transcription/v1")
    def asr(self, msg: Envelope, **params) -> Envelope:
        saisi = self.texte_saisi(msg)
        if saisi:
            return msg.suite("transcription/v1", {
                "texte": saisi, "langue_detectee": msg.langue, "confiance": 1.0,
                "duree_audio_s": None, "modele": "saisie clavier"}, source=self.nom)
        if self.simulation:
            texte, confiance = "[SIMULATION] question transcrite en pulaar", 0.0
        else:
            corps, _ = self.http(f"{self.config['asr_url'].rstrip('/')}/transcribe",
                                 fichier=("audio.wav", self._audio(msg), "audio/wav"), champ="audio",
                                 delai=float(self.config.get("delai_s", 180)), request_id=msg.request_id)
            import json
            rep = json.loads(corps)
            if not rep.get("success"):
                raise ModuleError("ECHEC_ASR", str(rep.get("error", "transcription refusée")), self.nom, msg.request_id)
            texte, confiance = (rep.get("transcription") or "").strip(), rep.get("confidence")
        return msg.suite("transcription/v1", {
            "texte": texte, "langue_detectee": "fuc", "confiance": confiance,
            "duree_audio_s": None, "modele": "whisper-pulaar (Space)"}, source=self.nom, langue="fuc")

    @operation("reponse/v1", "reponse/v1")
    def tts(self, msg: Envelope, **params) -> Envelope:
        payload = dict(msg.payload)
        texte = payload.get("texte") or ""
        if self.simulation:
            payload["audio"] = {"format": "wav", "frequence_hz": 16000, "donnees_base64": "SIMULATION"}
            return msg.suite("reponse/v1", payload, source=self.nom)
        if not texte.strip():
            raise ModuleError("ENTREE_INVALIDE", "rien à dire : payload.texte est vide", self.nom, msg.request_id)
        entetes = {"X-API-Key": self.config["tts_api_key"]} if self.config.get("tts_api_key") else {}
        wav, _ = self.http(f"{self.config['tts_url'].rstrip('/')}/tts",
                           json_corps={"text": self._preparer(texte)}, entetes=entetes,
                           delai=float(self.config.get("delai_s", 180)), request_id=msg.request_id)
        payload["audio"] = {"format": "wav", "frequence_hz": None,
                            "donnees_base64": base64.b64encode(wav).decode()}
        return msg.suite("reponse/v1", payload, source=self.nom)
