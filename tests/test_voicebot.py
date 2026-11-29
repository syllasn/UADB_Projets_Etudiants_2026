"""Voicebot de Gueye (Wakhalog) : contrats de ses Spaces et de son chat public, sans réseau."""

import base64
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

from jokko import Envelope, ModuleError, Pipeline, Registry  # noqa: E402

try:
    import gradio_client  # noqa: F401
    GRADIO = True
except ImportError:
    GRADIO = False

WAV = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
WAV.write(b"RIFF....WAVEvoix-wolof"); WAV.close()


class FauxSpace:
    """Remplace gradio_client.Client : vérifie l'api_name et les arguments, comme ses Spaces."""
    appels = []

    def __init__(self, space):
        self.space = space

    def predict(self, api_name=None, **kw):
        FauxSpace.appels.append((self.space, api_name, kw))
        if api_name == "/transcribe":
            assert set(kw) == {"chemin_audio"}
            return "Naka laa mëna jote sama extrait de naissance ?"
        if api_name == "/synthesize":
            assert set(kw) == {"texte"}
            if "quota" in kw["texte"]:
                raise RuntimeError("You have exceeded your GPU quota")
            return WAV.name, "note"
        raise AssertionError(api_name)


class FauxBackend(BaseHTTPRequestHandler):
    recu = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        corps = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FauxBackend.recu.append((self.path, corps))
        if self.path != "/api/chat/public":
            self.send_response(404); self.end_headers(); return
        rep = {"answer": "Dafay laaj sa kàrt d'identité.", "conversation_id": "00000000-0000-0000-0000-000000000000",
               "mode": "info", "sources_used": ["extrait-naissance"]}
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write(json.dumps(rep).encode())


@unittest.skipUnless(GRADIO, "gradio_client non installé")
class TestVoicebotReel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.serveur = HTTPServer(("127.0.0.1", 0), FauxBackend)
        threading.Thread(target=cls.serveur.serve_forever, daemon=True).start()
        cls.env = {"JOKKO_MODULES_REELS": "voicebot",
                   "WAKHALOG_API_URL": f"http://127.0.0.1:{cls.serveur.server_port}/api"}
        cls.ancien = {k: os.environ.get(k) for k in cls.env}
        os.environ.update(cls.env)

    @classmethod
    def tearDownClass(cls):
        cls.serveur.shutdown()
        for k, v in cls.ancien.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)

    def registre(self):
        reg = Registry()
        mod = reg.module("voicebot")
        mod.setup(); mod._pret = True
        mod._client_gradio = FauxSpace
        return reg

    def requete(self, langue="wol", texte=None):
        payload = ({"canal": "texte", "texte": texte} if texte else
                   {"canal": "voix", "audio": {"format": "wav", "donnees_base64": base64.b64encode(b"RIFFaudio").decode()}})
        return Envelope(schema="requete/v1", langue=langue, source="test", payload=payload)

    def test_transcription_par_son_space(self):
        sortie = self.registre().appeler("voicebot.transcrire", self.requete())
        self.assertEqual(sortie.payload["texte"], "Naka laa mëna jote sama extrait de naissance ?")
        space, api, kw = FauxSpace.appels[-1]
        self.assertEqual((space, api), ("Magdji08/wakhalog-asr-wolof", "/transcribe"))

    def test_dialogue_par_son_chat_public(self):
        sortie = self.registre().appeler("voicebot.dialogue", self.requete())
        self.assertEqual(sortie.payload["texte"], "Dafay laaj sa kàrt d'identité.")
        chemin, corps = FauxBackend.recu[-1]
        self.assertEqual(corps, {"message": "Naka laa mëna jote sama extrait de naissance ?", "langue": "wo"})

    def test_langue_francaise_transmise(self):
        self.registre().appeler("voicebot.dialogue", self.requete("fra", "Comment obtenir un casier judiciaire ?"))
        self.assertEqual(FauxBackend.recu[-1][1]["langue"], "fr")

    def test_synthese_par_son_space(self):
        msg = Envelope(schema="reponse/v1", langue="wol", source="test", payload={"texte": "Jërëjëf."})
        sortie = self.registre().appeler("voicebot.vocaliser", msg)
        self.assertEqual(base64.b64decode(sortie.payload["audio"]["donnees_base64"]), b"RIFF....WAVEvoix-wolof")
        self.assertEqual(FauxSpace.appels[-1][:2], ("Magdji08/wakhalog-tts-wolof", "/synthesize"))

    def test_quota_epuise_signale(self):
        msg = Envelope(schema="reponse/v1", langue="wol", source="test", payload={"texte": "quota"})
        with self.assertRaises(ModuleError) as ctx:
            self.registre().appeler("voicebot.vocaliser", msg)
        self.assertEqual(ctx.exception.code, "QUOTA_EPUISE")

    def test_chaine_services_publics_en_wolof(self):
        reg = self.registre()
        final, _ = Pipeline.depuis_fichier(RACINE / "pipelines/services_publics.yaml", reg).executer(self.requete())
        self.assertEqual(final.trace, ["voicebot", "voicebot"])
        self.assertEqual(final.payload["texte"], "Dafay laaj sa kàrt d'identité.")
        self.assertTrue(final.payload["audio"]["donnees_base64"])


class TestVoicebotSansBackend(unittest.TestCase):
    @unittest.skipUnless(GRADIO, "gradio_client non installé")
    def test_dialogue_signale_l_absence_d_adresse(self):
        ancien = {k: os.environ.get(k) for k in ("JOKKO_MODULES_REELS", "WAKHALOG_API_URL")}
        os.environ["JOKKO_MODULES_REELS"] = "voicebot"
        os.environ.pop("WAKHALOG_API_URL", None)
        try:
            reg = Registry()
            msg = Envelope(schema="requete/v1", langue="wol", source="test", payload={"canal": "texte", "texte": "x"})
            sortie = reg.appeler("voicebot.dialogue", msg)
        finally:
            for k, v in ancien.items():
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        self.assertIn("WAKHALOG_API_URL non défini", sortie.payload["texte"])


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(GRADIO, "gradio_client non installé")
class TestVoixFacultative(unittest.TestCase):
    """Space de synthèse en pause : la réponse écrite arrive quand même, avec un avertissement."""

    def test_space_en_pause(self):
        class SpaceEnPause(FauxSpace):
            def predict(self, api_name=None, **kw):
                if api_name == "/synthesize":
                    raise RuntimeError("The current space is in the invalid state: PAUSED.")
                return super().predict(api_name=api_name, **kw)

        ancien = os.environ.get("JOKKO_MODULES_REELS")
        os.environ["JOKKO_MODULES_REELS"] = "voicebot"
        try:
            reg = Registry()
            mod = reg.module("voicebot"); mod.setup(); mod._pret = True
            mod._client_gradio = SpaceEnPause
            msg = Envelope(schema="requete/v1", langue="wol", source="test", payload={"canal": "texte", "texte": "Naka?"})
            final, _ = Pipeline.depuis_fichier(RACINE / "pipelines/services_publics.yaml", reg).executer(msg)
        finally:
            os.environ.pop("JOKKO_MODULES_REELS", None) if ancien is None else os.environ.__setitem__("JOKKO_MODULES_REELS", ancien)
        self.assertEqual(final.schema, "reponse/v1")
        self.assertTrue(final.payload["texte"])                       # la réponse écrite est là
        self.assertIsNone(final.payload.get("audio"))
        self.assertEqual(final.payload["avertissements"][0]["code"], "SERVICE_INJOIGNABLE")
        self.assertIn("PAUSED", final.payload["avertissements"][0]["message"])

    def test_etape_obligatoire_echoue_toujours(self):
        from jokko import Pipeline as P
        reg = Registry()
        p = P({"nom": "t", "etapes": [{"utilise": "rag.query"}]}, reg)       # mauvais format, non optionnel
        msg = Envelope(schema="requete/v1", langue="fra", source="test", payload={})
        with self.assertRaises(ModuleError):
            p.executer(msg)


@unittest.skipUnless(GRADIO, "gradio_client non installé")
class TestRefusDuSpace(unittest.TestCase):
    """Le Space ASR de Gueye renvoie une phrase d'explication quand il refuse l'audio."""

    def test_refus_non_pris_pour_une_question(self):
        class SpaceQuiRefuse(FauxSpace):
            def predict(self, api_name=None, **kw):
                return ("Rien d'exploitable dans cet enregistrement : trop court, trop faible, "
                        "ou silencieux. Parlez plus près du micro.")

        ancien = os.environ.get("JOKKO_MODULES_REELS")
        os.environ["JOKKO_MODULES_REELS"] = "voicebot"
        try:
            reg = Registry()
            mod = reg.module("voicebot"); mod.setup(); mod._pret = True
            mod._client_gradio = SpaceQuiRefuse
            msg = Envelope(schema="requete/v1", langue="wol", source="test",
                           payload={"canal": "voix", "audio": {"donnees_base64": base64.b64encode(b"RIFF").decode()}})
            with self.assertRaises(ModuleError) as ctx:
                reg.appeler("voicebot.transcrire", msg)
        finally:
            os.environ.pop("JOKKO_MODULES_REELS", None) if ancien is None else os.environ.__setitem__("JOKKO_MODULES_REELS", ancien)
        self.assertEqual(ctx.exception.code, "RIEN_ENTENDU")
        self.assertIn("trop court", ctx.exception.message)
