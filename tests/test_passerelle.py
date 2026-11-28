"""Passerelle web : page de test et exécution des pipelines par HTTP (mode simulation)."""

import json
import os
import sys
import unittest
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
os.environ.setdefault("JOKKO_SIMULATION", "1")

try:
    from fastapi.testclient import TestClient
    from jokko.passerelle import app
except ImportError:  # fastapi/httpx non installés
    TestClient = None


@unittest.skipIf(TestClient is None, "fastapi ou httpx non installé")
class TestPasserelle(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_page_et_sante(self):
        self.assertIn("JOKKO-IA", self.client.get("/").text)
        sante = self.client.get("/health").json()
        self.assertEqual(sante["statut"], "ok")
        self.assertIn("asr_tts_pulaar", sante["modules"])

    def test_liste_des_pipelines(self):
        noms = {p["nom"] for p in self.client.get("/v1/pipelines").json()}
        self.assertTrue({"services_publics", "agriculture", "reutilisation/analyse_trafic"} <= noms)

    def test_execution_services_publics_pulaar(self):
        corps = json.loads((RACINE / "exemples/requete_pulaar.json").read_text(encoding="utf-8"))
        r = self.client.post("/v1/pipelines/services_publics", json=corps)
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertEqual(d["trace"], ["asr_tts_pulaar", "sunu_mairie", "asr_tts_pulaar"])
        self.assertEqual(d["final"]["schema"], "reponse/v1")

    def test_pipeline_inconnu_et_entree_invalide(self):
        self.assertEqual(self.client.post("/v1/pipelines/nexiste_pas", json={}).status_code, 404)
        self.assertEqual(self.client.post("/v1/pipelines/agriculture", json={"schema": "faux"}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
