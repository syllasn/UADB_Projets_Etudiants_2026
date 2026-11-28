"""Évaluation de la chaîne éducation et mesure frugale (sans vrai modèle)."""

import os
import sys
import unittest
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
os.environ.setdefault("JOKKO_SIMULATION", "1")

from evaluation import education as ev  # noqa: E402
from jokko import Envelope, Registry  # noqa: E402


class TestComparaison(unittest.TestCase):
    def test_contient(self):
        self.assertTrue(ev.contient("Le mouvement de rotation dure un jour.", "1 jour"))
        self.assertTrue(ev.contient("Une colline est une petite élévation.", "Une colline"))
        self.assertTrue(ev.contient("La plante a trois parties.", "3"))
        self.assertTrue(ev.contient("Le soleil se lève à l'Est.", "Est"))
        self.assertFalse(ev.contient("Hier, c'est le passé.", "Le futur"))
        self.assertFalse(ev.contient("Il fait beau.", ""))


class FauxLlama:
    def create_completion(self, prompt, **kw):
        bonne = "Est" if "cardinaux" in prompt or "soleil" in prompt.lower() else "Je ne sais pas"
        return {"choices": [{"text": f"{bonne}.<|im_end|>"}], "usage": {"completion_tokens": 3}}


@unittest.skipUnless(ev.COURS.exists(), "sous-module de Diallo absent")
class TestEvaluation(unittest.TestCase):
    def test_soixante_questions_et_alignement(self):
        qs = ev.charger_questions()
        self.assertEqual(len(qs), 60)
        r = ev.resume_recherche(ev.evaluer_recherche(qs, ev.COURS.read_text(encoding="utf-8"), False))
        self.assertGreater(r["dans_le_cours"], 0.5)        # 65 % au 28/11/2026 (commit 79bdd90)
        self.assertGreater(r["couverture_si_presente"], 0.6)

    def test_mesures_modele(self):
        qs = ev.charger_questions()[:5]
        lignes = ev.evaluer_modele(FauxLlama(), qs, ev.COURS.read_text(encoding="utf-8"), False)
        res = ev.resume_modele(lignes, {"chargement_s": 0.1, "memoire_modele_mo": 1.0})
        self.assertEqual(res["n"], 5)
        self.assertTrue(0 <= res["exactitude"] <= 1)
        self.assertIsNotNone(res["latence_mediane_s"])

    def test_rapport_cli_recherche_seule(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(ev.main(["--sortie", d]), 0)
            fichiers = sorted(p.suffix for p in Path(d).iterdir())
            self.assertEqual(fichiers, [".csv", ".md"])

    def test_frugal_benchmark_avec_faux_modele(self):
        reg = Registry()
        mod = reg.module("frugal")
        mod.config["simulation"] = False
        ev_charger = ev.charger_modele
        ev.charger_modele = lambda chemin, threads=4: (FauxLlama(), {"chargement_s": 0.0, "memoire_modele_mo": 0.0})
        try:
            sortie = mod.appeler("benchmark", Envelope(schema="requete/v1", langue="fra", source="test", payload={}),
                                 modele="faux.gguf", limite=3)
        finally:
            ev.charger_modele = ev_charger
        self.assertEqual(sortie.payload["resultat"]["n"], 3)
        self.assertEqual(sortie.payload["modele"], "faux.gguf")


if __name__ == "__main__":
    unittest.main()
