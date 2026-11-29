"""Adaptateur `voicebot` — responsable : Mamadou Absa Gueye (Wakhalog).

Wakhalog est un assistant vocal wolof–français pour les démarches administratives
(dépôt magDji08/wakhalog). Ses trois briques sont appelées avec leur contrat exact,
lu dans son code (wakhalog-backend/app/api/voice.py, app/api/chat.py,
deploy/spaces/asr/app.py, deploy/spaces/tts/app.py) :

    transcrire : Space Gradio `Magdji08/wakhalog-asr-wolof`, api_name "/transcribe",
                 argument `chemin_audio` (fichier) -> texte wolof
                 (Whisper large-v2 + adaptateur LoRA « Whosper »)
    vocaliser  : Space Gradio `Magdji08/wakhalog-tts-wolof`, api_name "/synthesize",
                 argument `texte` -> (chemin du .wav, note)  (Oolel-Voices ; le Space
                 réécrit lui-même dates et nombres pour la voix)
    dialogue   : son backend, POST {api_url}/chat/public  {message, langue: "wo"|"fr"}
                 -> {answer, sources_used, ...}   (sans compte, sans sauvegarde)

Les Spaces sont publics : la voix wolof fonctionne sans aucun secret. HF_TOKEN est
facultatif ; il fait compter le quota ZeroGPU quotidien sur un compte plutôt que sur
l'adresse du serveur (2 min/jour sans compte, 5 avec, d'après son code).
Le dialogue réel demande l'adresse d'un backend Wakhalog (WAKHALOG_API_URL) ; sans
elle, il répond en simulation et le signale.
"""

from __future__ import annotations

import base64
import json
import os
import tempfile
from pathlib import Path

from jokko import Envelope, ModuleError, operation
from adapters._base import Adapter as _Base

LANGUE_WAKHALOG = {"wol": "wo", "fra": "fr"}

# Le Space ASR de Gueye ne renvoie pas une chaîne vide quand il refuse un enregistrement :
# il renvoie une phrase d'explication (deploy/spaces/asr/app.py). Il ne faut pas la
# prendre pour la question de l'usager.
REFUS_ASR = ("Rien d'exploitable dans cet enregistrement", "Aucun son reçu")


class Adapter(_Base):
    nom = "voicebot"

    def setup(self) -> None:
        self._client_gradio = None
        if self.simulation:
            return
        try:
            from gradio_client import Client, handle_file
        except ImportError:
            raise ModuleError("DEPENDANCE_MANQUANTE", "installer gradio_client (requirements.txt)", self.nom)
        jeton = self.config.get("hf_token") or None
        self._handle_file = handle_file
        # Un client par appel, comme dans son backend : un Space qui redémarre
        # laisserait sinon un client périmé.
        self._client_gradio = lambda space: Client(space, token=jeton, verbose=False)

    # --- Appels -------------------------------------------------------------
    def _space(self, cle: str, api_name: str, request_id: str | None, **arguments):
        space = self.config.get(cle)
        try:
            return self._client_gradio(space).predict(api_name=api_name, **arguments)
        except Exception as e:  # quota ZeroGPU épuisé, Space endormi ou en erreur
            texte = str(e)
            code = "QUOTA_EPUISE" if "quota" in texte.lower() else "SERVICE_INJOIGNABLE"
            raise ModuleError(code, f"{space}{api_name} : {texte[:200]}", self.nom, request_id)

    def _texte_entendu(self, msg: Envelope) -> str:
        saisi = self.texte_saisi(msg)
        if saisi:
            return saisi
        donnees = ((msg.payload or {}).get("audio") or {}).get("donnees_base64")
        if not donnees:
            raise ModuleError("ENTREE_INVALIDE", "ni audio ni question tapée", self.nom, msg.request_id)
        try:
            audio = base64.b64decode(donnees, validate=True)
        except ValueError:
            raise ModuleError("ENTREE_INVALIDE", "audio base64 illisible", self.nom, msg.request_id)
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(audio)
            chemin = f.name
        try:
            texte = self._space("asr_space", "/transcribe", msg.request_id, chemin_audio=self._handle_file(chemin))
        finally:
            Path(chemin).unlink(missing_ok=True)
        texte = (texte or "").strip()
        if not texte or texte.startswith(REFUS_ASR):
            raise ModuleError("RIEN_ENTENDU",
                              texte or "aucune parole reconnue : parlez plus longtemps et plus près du micro",
                              self.nom, msg.request_id)
        return texte

    # --- Opérations ---------------------------------------------------------
    @operation("requete/v1", "transcription/v1")
    def transcrire(self, msg: Envelope, **params) -> Envelope:
        saisi = self.texte_saisi(msg)
        if saisi:
            return msg.suite("transcription/v1", {
                "texte": saisi, "langue_detectee": msg.langue, "confiance": 1.0,
                "duree_audio_s": None, "modele": "saisie clavier"}, source=self.nom)
        if self.simulation:
            texte = "[SIMULATION] question transcrite"
        else:
            texte = self._texte_entendu(msg)
        return msg.suite("transcription/v1", {
            "texte": texte, "langue_detectee": "wol", "confiance": None,
            "duree_audio_s": None, "modele": "whosper-large-v2 (Space Wakhalog)"}, source=self.nom)

    @operation("requete/v1", "reponse/v1")
    def dialogue(self, msg: Envelope, **params) -> Envelope:
        """Chaîne services publics en wolof ou en français : question -> réponse Wakhalog."""
        api = (self.config.get("api_url") or "").rstrip("/")
        if self.simulation or not api:
            note = "" if self.simulation else " (WAKHALOG_API_URL non défini : dialogue simulé)"
            entendu = self.texte_saisi(msg) if self.simulation else self._texte_entendu(msg)
            return msg.suite("reponse/v1", {
                "texte": f"[SIMULATION] réponse Wakhalog sur une démarche administrative{note}",
                "domaine": "services_publics", "sources": [], "confiance": None,
                "audio": None, "questions_suivantes": [], "question_entendue": entendu}, source=self.nom)
        question = self._texte_entendu(msg)
        langue = LANGUE_WAKHALOG.get(msg.langue, "fr")
        corps, _ = self.http(f"{api}/chat/public", json_corps={"message": question, "langue": langue},
                             delai=90, request_id=msg.request_id)
        rep = json.loads(corps)
        return msg.suite("reponse/v1", {
            "texte": rep.get("answer", ""), "domaine": "services_publics",
            "sources": [{"type": "procedure", "id": s} for s in rep.get("sources_used", [])],
            "confiance": None, "audio": None, "questions_suivantes": [],
            "question_entendue": question, "mode_wakhalog": rep.get("mode")}, source=self.nom)

    @operation("reponse/v1", "reponse/v1")
    def vocaliser(self, msg: Envelope, **params) -> Envelope:
        payload = dict(msg.payload)
        texte = (payload.get("texte") or "").strip()
        if self.simulation:
            payload["audio"] = {"format": "wav", "frequence_hz": 16000, "donnees_base64": "SIMULATION"}
            return msg.suite("reponse/v1", payload, source=self.nom)
        if not texte:
            raise ModuleError("ENTREE_INVALIDE", "rien à dire : payload.texte est vide", self.nom, msg.request_id)
        resultat = self._space("tts_space", "/synthesize", msg.request_id, texte=texte)
        chemin = resultat[0] if isinstance(resultat, (list, tuple)) else resultat
        if not chemin or not os.path.exists(str(chemin)):
            raise ModuleError("ECHEC_TTS", "le Space de synthèse n'a rien produit", self.nom, msg.request_id)
        payload["audio"] = {"format": "wav", "frequence_hz": None, "voix": "wolof (Oolel-Voices)",
                            "donnees_base64": base64.b64encode(Path(chemin).read_bytes()).decode()}
        return msg.suite("reponse/v1", payload, source=self.nom)
