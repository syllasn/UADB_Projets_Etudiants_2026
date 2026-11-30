"""Module `traduction` : chaîne voix -> texte -> français, sans réseau ni modèle téléchargé."""

import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
os.environ.setdefault("JOKKO_SIMULATION", "1")

from jokko import Envelope, ModuleError, Pipeline, Registry  # noqa: E402
from adapters.traduction.adapter import decouper  # noqa: E402

PIPELINE = RACINE / "pipelines" / "reutilisation" / "voix_vers_francais.yaml"


def transcription(texte, langue):
    return Envelope(schema="transcription/v1", langue=langue, source="test",
                    payload={"texte": texte, "langue_detectee": langue, "confiance": 0.9})


class FauxOpenRouter(BaseHTTPRequestHandler):
    recu = []

    def do_POST(self):
        corps = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FauxOpenRouter.recu.append((self.path, dict(self.headers), corps))
        rep = json.dumps({"choices": [{"message": {"content": "« Comment obtenir un extrait de naissance ? »"}}]})
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write(rep.encode())

    def log_message(self, *a):
        pass


class TestTraductionSimulation(unittest.TestCase):
    def test_pipeline_valide_et_aiguillage(self):
        reg = Registry()
        pipe = Pipeline.depuis_fichier(PIPELINE, reg)
        self.assertEqual(pipe.verifier(), [])
        for langue, asr in (("fuc", "asr_tts_pulaar"), ("wol", "voicebot")):
            with self.subTest(langue=langue):
                depart = Envelope(schema="requete/v1", langue=langue, source="test",
                                  payload={"canal": "texte", "texte": "Mi yiɗi heɓde ..."})
                final, _ = pipe.executer(depart)
                self.assertEqual(final.langue, "fra")
                self.assertEqual(final.payload["langue_source"], langue)
                self.assertIn(asr, final.trace)
                self.assertEqual(final.trace[-1], "traduction")

    def test_meme_langue_sans_traduction(self):
        sortie = Registry().appeler("traduction.traduire", transcription("Bonjour", "fra"))
        self.assertEqual(sortie.payload["texte"], "Bonjour")
        self.assertEqual(sortie.payload["moteur"], "aucun")

    def test_texte_vide_refuse(self):
        with self.assertRaises(ModuleError) as ctx:
            Registry().appeler("traduction.traduire", transcription("  ", "wol"))
        self.assertEqual(ctx.exception.code, "ENTREE_INVALIDE")

    def test_decoupage_en_phrases(self):
        self.assertEqual(decouper("Salam. Naka nga def ?"), ["Salam. Naka nga def ?"])
        longs = decouper("a" * 300 + ". " + "b" * 300 + ".")
        self.assertEqual(len(longs), 2)


class TestTraductionReelle(unittest.TestCase):
    def setUp(self):
        self.ancien = {k: os.environ.get(k) for k in ("JOKKO_MODULES_REELS", "TRADUCTION_LLM_CLE", "TRADUCTION_LLM_URL")}
        self.serveur = HTTPServer(("127.0.0.1", 0), FauxOpenRouter)
        threading.Thread(target=self.serveur.serve_forever, daemon=True).start()
        os.environ["JOKKO_MODULES_REELS"] = "traduction"
        os.environ["TRADUCTION_LLM_URL"] = f"http://127.0.0.1:{self.serveur.server_port}/api/v1"

    def tearDown(self):
        self.serveur.shutdown()
        for k, v in self.ancien.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)

    def test_moteur_llm_quand_une_cle_est_fournie(self):
        os.environ["TRADUCTION_LLM_CLE"] = "cle-de-test"
        sortie = Registry().appeler("traduction.traduire", transcription("Mi yiɗi heɓde ekstre jibineede", "fuc"))
        self.assertEqual(sortie.payload["texte"], "Comment obtenir un extrait de naissance ?")
        self.assertEqual(sortie.payload["moteur"], "llm")
        chemin, entetes, corps = FauxOpenRouter.recu[-1]
        self.assertEqual(chemin, "/api/v1/chat/completions")
        self.assertEqual({k.lower(): v for k, v in entetes.items()}["authorization"], "Bearer cle-de-test")
        self.assertIn("pulaar", corps["messages"][0]["content"])
        self.assertEqual(corps["messages"][1]["content"], "Mi yiɗi heɓde ekstre jibineede")
        self.assertEqual(corps["temperature"], 0)

    def test_sans_cle_le_moteur_est_nllb_et_signale_le_pulaar(self):
        os.environ.pop("TRADUCTION_LLM_CLE", None)
        reg = Registry()
        mod = reg.module("traduction")
        mod._nllb = lambda texte, source, cible: (f"<{source}->{cible}> {texte}", "faux-nllb")
        sortie = reg.appeler("traduction.traduire", transcription("Mi yiɗi", "fuc"))
        self.assertEqual(sortie.payload["moteur"], "nllb")
        self.assertEqual(sortie.payload["avertissements"][0]["code"], "TRADUCTION_APPROXIMATIVE")
        sortie = reg.appeler("traduction.traduire", transcription("Naka nga def", "wol"))
        self.assertNotIn("avertissements", sortie.payload)


if __name__ == "__main__":
    unittest.main()
