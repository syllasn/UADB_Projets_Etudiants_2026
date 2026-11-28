"""Contrats réels des modules de Cissé, testés contre des faux serveurs locaux.

Les faux serveurs reproduisent exactement ce qu'attendent et renvoient les Spaces
Hugging Face et le serveur SUNU-MAIRIE (d'après asr_client.py, tts_client.py et
main.py du dépôt de Cissé). On vérifie ainsi l'adaptateur sans réseau.
"""

import base64
import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

from jokko import Envelope, Pipeline, Registry  # noqa: E402

UPSTREAM_CISSE = RACINE / "modules/asr_tts_pulaar/upstream/services/pulaar.py"
recu: dict = {}


class FauxServeur(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        corps = self.rfile.read(int(self.headers["Content-Length"]))
        recu[self.path] = {"corps": corps, "entetes": {k.lower(): v for k, v in self.headers.items()}}
        if self.path == "/transcribe":
            rep, type_ = json.dumps({"success": True, "transcription": "Mi yiɗi heɓde ndeftaare jibineede"}), "application/json"
        elif self.path == "/tts":
            rep, type_ = "RIFF....WAVEfaux", "audio/wav"
        elif self.path.startswith("/auth/v1/token"):
            identifiants = json.loads(corps)
            if self.headers.get("apikey") != "anon-test" or identifiants.get("password") != "mdp-test":
                self.send_response(400); self.end_headers(); return
            rep, type_ = json.dumps({"access_token": "jeton-test", "expires_in": 3600}), "application/json"
        elif self.path == "/chat":
            if self.headers.get("Authorization") != "Bearer jeton-test":
                self.send_response(401); self.end_headers(); return
            rep, type_ = json.dumps({"reply": "Ndeftaare jibineede ina naamnoo e meeri."}), "application/json"
        else:
            self.send_response(404); self.end_headers(); return
        self.send_response(200)
        self.send_header("Content-Type", type_)
        self.end_headers()
        self.wfile.write(rep.encode())


@unittest.skipUnless(UPSTREAM_CISSE.exists(), "sous-module de Cissé absent (git submodule update --init)")
class TestContratsCisse(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.serveur = HTTPServer(("127.0.0.1", 0), FauxServeur)
        threading.Thread(target=cls.serveur.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{cls.serveur.server_port}"
        cls.env = {"JOKKO_SIMULATION": "0", "ASR_PULAAR_URL": url, "TTS_PULAAR_URL": url,
                   "TTS_PULAAR_API_KEY": "cle-test", "SUNU_MAIRIE_URL": url,
                   "SUNU_MAIRIE_SUPABASE_URL": url, "SUNU_MAIRIE_SUPABASE_ANON_KEY": "anon-test",
                   "SUNU_MAIRIE_EMAIL": "citoyen.test@example.org", "SUNU_MAIRIE_MOT_DE_PASSE": "mdp-test"}
        cls.ancien = {k: os.environ.get(k) for k in cls.env}
        os.environ.update(cls.env)

    @classmethod
    def tearDownClass(cls):
        cls.serveur.shutdown()
        for k, v in cls.ancien.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)

    def message(self):
        return Envelope(schema="requete/v1", langue="fuc", source="test",
                        payload={"canal": "voix", "audio": {"format": "wav", "frequence_hz": 16000,
                                                             "donnees_base64": base64.b64encode(b"RIFFaudio").decode()}})

    def test_asr_envoie_le_wav_dans_le_champ_audio(self):
        sortie = Registry().appeler("asr_tts_pulaar.asr", self.message())
        self.assertEqual(sortie.payload["texte"], "Mi yiɗi heɓde ndeftaare jibineede")
        corps = recu["/transcribe"]["corps"]
        self.assertIn(b'name="audio"; filename="audio.wav"', corps)
        self.assertIn(b"RIFFaudio", corps)

    def test_tts_prepare_le_texte_et_envoie_la_cle(self):
        msg = Envelope(schema="reponse/v1", langue="fuc", source="test",
                       payload={"texte": "Ko 2026", "domaine": "services_publics"})
        sortie = Registry().appeler("asr_tts_pulaar.tts", msg)
        envoye = json.loads(recu["/tts"]["corps"])["text"]
        self.assertNotIn("2026", envoye)  # chiffres énoncés en pulaar par le code de Cissé
        self.assertEqual(recu["/tts"]["entetes"].get("x-api-key"), "cle-test")
        self.assertEqual(base64.b64decode(sortie.payload["audio"]["donnees_base64"]), b"RIFF....WAVEfaux")
        self.assertEqual(sortie.payload["texte"], "Ko 2026")  # le texte affiché n'est pas modifié

    def test_chaine_pulaar_complete(self):
        p = Pipeline.depuis_fichier(RACINE / "pipelines/services_publics.yaml", Registry())
        final, _ = p.executer(self.message())
        self.assertEqual(final.payload["texte"], "Ndeftaare jibineede ina naamnoo e meeri.")
        self.assertTrue(final.payload["audio"]["donnees_base64"])
        self.assertEqual(json.loads(recu["/chat"]["corps"])["message"], "Mi yiɗi heɓde ndeftaare jibineede")
        self.assertEqual(json.loads(recu["/auth/v1/token?grant_type=password"]["corps"])["email"],
                         "citoyen.test@example.org")


if __name__ == "__main__":
    unittest.main()
