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


@unittest.skipIf(TestClient is None, "fastapi ou httpx non installé")
class TestDiagnostic(unittest.TestCase):
    def test_presence_sans_valeur(self):
        import jokko.passerelle as pas
        ancien = {k: os.environ.get(k) for k in pas.SECRETS["sunu_mairie"]}
        os.environ["SUNU_MAIRIE_SUPABASE_URL"] = "http://127.0.0.1:9"   # port fermé : injoignable
        os.environ["SUNU_MAIRIE_SUPABASE_ANON_KEY"] = "sb_publishable_valeur_secrete"
        for k in ("SUNU_MAIRIE_URL", "SUNU_MAIRIE_EMAIL", "SUNU_MAIRIE_MOT_DE_PASSE"):
            os.environ.pop(k, None)
        try:
            r = TestClient(app).get("/v1/diagnostic")
        finally:
            for k, v in ancien.items():
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("valeur_secrete", r.text)                    # jamais de valeur renvoyée
        d = r.json()["sunu_mairie"]
        presents = {s["nom"]: s["present"] for s in d["secrets"]}
        self.assertTrue(presents["SUNU_MAIRIE_SUPABASE_ANON_KEY"])
        self.assertFalse(presents["SUNU_MAIRIE_URL"])
        self.assertEqual(d["supabase"]["statut"], "injoignable")
        self.assertEqual(len(d["manque"]), 3)


@unittest.skipIf(TestClient is None, "fastapi ou httpx non installé")
class TestCompteDeTest(unittest.TestCase):
    """Création et test du compte citoyen de test contre un faux Supabase local."""

    @classmethod
    def setUpClass(cls):
        import json as _json
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        comptes = {"deja@test.sn": ("motdepasse1", True), "attente@test.sn": ("motdepasse1", False)}
        cls.recu = []

        class Faux(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def repondre(self, code, corps):
                self.send_response(code); self.send_header("Content-Type", "application/json"); self.end_headers()
                self.wfile.write(_json.dumps(corps).encode())

            def do_POST(self):
                corps = _json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                TestCompteDeTest.recu.append((self.path, self.headers.get("apikey")))
                if self.headers.get("apikey") != "cle-publique":
                    return self.repondre(401, {"msg": "Invalid API key"})
                email, mdp = corps["email"], corps["password"]
                if self.path == "/auth/v1/signup":
                    if email in comptes:
                        return self.repondre(422, {"msg": "User already registered"})
                    comptes[email] = (mdp, email.startswith("auto"))
                    return self.repondre(200, {"access_token": "j"} if email.startswith("auto") else {"id": "u1"})
                if self.path.startswith("/auth/v1/token"):
                    if email not in comptes or comptes[email][0] != mdp:
                        return self.repondre(400, {"error_description": "Invalid login credentials"})
                    if not comptes[email][1]:
                        return self.repondre(400, {"error_description": "Email not confirmed"})
                    return self.repondre(200, {"access_token": "j"})
                return self.repondre(404, {})

        cls.serveur = HTTPServer(("127.0.0.1", 0), Faux)
        threading.Thread(target=cls.serveur.serve_forever, daemon=True).start()
        cls.ancien = {k: os.environ.get(k) for k in ("SUNU_MAIRIE_SUPABASE_URL", "SUNU_MAIRIE_SUPABASE_ANON_KEY")}
        os.environ["SUNU_MAIRIE_SUPABASE_URL"] = f"http://127.0.0.1:{cls.serveur.server_port}"
        os.environ["SUNU_MAIRIE_SUPABASE_ANON_KEY"] = "cle-publique"
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        cls.serveur.shutdown()
        for k, v in cls.ancien.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)

    def appel(self, email, mdp, action):
        return self.client.post("/v1/diagnostic/sunu_mairie/compte",
                                json={"email": email, "mot_de_passe": mdp, "action": action})

    def test_creation_confirmation_auto(self):
        r = self.appel("auto@test.sn", "motdepasse1", "creer")
        self.assertEqual(r.json()["resultat"], "cree")
        self.assertEqual(self.appel("auto@test.sn", "motdepasse1", "tester").json()["resultat"], "connexion_ok")

    def test_creation_avec_confirmation_par_email(self):
        self.assertEqual(self.appel("nouveau@test.sn", "motdepasse1", "creer").json()["resultat"], "a_confirmer")
        self.assertEqual(self.appel("attente@test.sn", "motdepasse1", "tester").json()["resultat"], "a_confirmer")

    def test_compte_existant_et_mauvais_mot_de_passe(self):
        self.assertEqual(self.appel("deja@test.sn", "motdepasse1", "creer").json()["resultat"], "existe")
        r = self.appel("deja@test.sn", "mauvais-mdp", "tester")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["erreur"]["code"], "CONNEXION_REFUSEE")

    def test_validation_et_mot_de_passe_jamais_renvoye(self):
        self.assertEqual(self.appel("pas-un-email", "motdepasse1", "creer").status_code, 400)
        self.assertEqual(self.appel("x@test.sn", "court", "creer").status_code, 400)
        r = self.appel("auto2@test.sn", "secret-tres-long", "creer")
        self.assertNotIn("secret-tres-long", r.text)
        self.assertTrue(all(cle == "cle-publique" for _, cle in self.recu))   # seule la clé publique est utilisée
