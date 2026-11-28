"""Chaîne éducation d'Ousmane Diallo : fidélité de la transposition et adaptateur."""

import os
import sys
import unittest
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
os.environ.setdefault("JOKKO_SIMULATION", "1")

from adapters.education import logique  # noqa: E402
from jokko import Envelope, Pipeline, Registry  # noqa: E402

COURS = RACINE / "modules/education/upstream/flutter_application_1/assets/cours/cours_complet.md"


@unittest.skipUnless(COURS.exists(), "sous-module de Diallo absent (git submodule update --init)")
class TestRechercheSurSonCours(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cours = COURS.read_text(encoding="utf-8")

    def test_trouve_la_bonne_lecon(self):
        _, ctx = logique.preparer("Qu'est-ce que le crépuscule ?", self.cours)
        self.assertIn("crépuscule", ctx.lower())
        _, ctx = logique.preparer("Quels sont les points cardinaux ?", self.cours)
        self.assertIn("points cardinaux", ctx.lower())

    def test_defaut_elision_reproduit_fidelement(self):
        """Défaut du code d'origine (ia_service.dart, _estPertinent) : les apostrophes sont
        retirées de la question (« l'aube » -> « laube ») mais pas du cours, donc une question
        dont le seul mot-clé est élidé passe pour hors programme alors que la leçon existe.
        À signaler à l'auteur ; ce test changera quand son code sera corrigé."""
        brut = logique.extraire_contexte(self.cours, "Qu'est-ce que l'aube ?")
        self.assertIn("aube", brut.lower())                     # la recherche trouve bien la leçon…
        _, ctx = logique.preparer("Qu'est-ce que l'aube ?", self.cours)
        self.assertEqual(ctx, "")                               # … mais le contrôle de pertinence l'écarte

    def test_hors_programme(self):
        prompt, ctx = logique.preparer("Qui a gagné la coupe du monde ?", self.cours)
        self.assertEqual(ctx, "")
        self.assertIn(logique.SYSTEME_HORS_PROGRAMME, prompt)

    def test_contexte_limite_comme_dans_l_application(self):
        brut = logique.extraire_contexte(self.cours, "soleil terre nuit jour")
        self.assertLessEqual(len(brut), 703)                   # 700 + "..."
        self.assertLessEqual(len(logique.nettoyer_contexte(brut)), 260)


class TestFormatIdentiqueAuFineTuning(unittest.TestCase):
    def test_prompt_chatml(self):
        p = logique.construire_prompt("Quelle est la capitale ?", "Dakar est la capitale.")
        self.assertEqual(p, "<|im_start|>system\n" + logique.SYSTEME + "<|im_end|>\n"
                            "<|im_start|>user\nCours : Dakar est la capitale.\nQuelle est la capitale ?<|im_end|>\n"
                            "<|im_start|>assistant\n")

    def test_nettoyage_reponse(self):
        self.assertEqual(logique.nettoyer_reponse("La terre est ronde. Elle tourne.<|im_end|>bla"), "La terre est ronde.")
        self.assertEqual(logique.nettoyer_reponse("- Est\n- Ouest\nAutre"), "- Est\n- Ouest")
        self.assertEqual(logique.nettoyer_reponse('"**Le Nord**"'), "Le Nord")
        self.assertEqual(logique.nettoyer_reponse("<|im_end|>"), "")


class FauxLlama:
    """Remplace llama-cpp-python : vérifie les réglages transmis au modèle."""
    def __init__(self):
        self.appels = []

    def create_completion(self, prompt, **kw):
        self.appels.append((prompt, kw))
        return {"choices": [{"text": "L'aube est juste avant le lever du soleil. Puis le jour.<|im_end|>"}],
                "usage": {"completion_tokens": 14}}


@unittest.skipUnless(COURS.exists(), "sous-module de Diallo absent")
class TestAdaptateur(unittest.TestCase):
    def test_reglages_identiques_au_code_natif(self):
        reg = Registry()
        mod = reg.module("education")
        mod.config["simulation"] = True
        mod.setup()
        mod._pret = True
        mod.config["simulation"] = False
        mod._llm = FauxLlama()
        msg = Envelope(schema="transcription/v1", langue="fra", source="test", payload={"texte": "Quels sont les points cardinaux ?"})
        sortie = mod.appeler("repondre", msg)
        prompt, kw = mod._llm.appels[0]
        self.assertEqual((kw["max_tokens"], kw["temperature"], kw["top_k"]), (80, 0.0, 1))  # glouton, 80 tokens
        self.assertIn("Cours : ", prompt)
        self.assertEqual(sortie.payload["texte"], "L'aube est juste avant le lever du soleil.")
        self.assertEqual(sortie.payload["mesures"]["tokens"], 14)

    def test_question_tapee_arrive_telle_quelle_au_modele(self):
        p = Pipeline.depuis_fichier(RACINE / "pipelines/education.yaml", Registry())
        msg = Envelope(schema="requete/v1", langue="fra", source="test",
                       payload={"canal": "texte", "texte": "Qu'est-ce que le crépuscule ?"})
        final, sorties = p.executer(msg)
        self.assertEqual(sorties["transcription"].payload["texte"], "Qu'est-ce que le crépuscule ?")
        self.assertIn("crépuscule", final.payload["sources"][0]["extrait"].lower())

    def test_pipeline_education_en_simulation(self):
        p = Pipeline.depuis_fichier(RACINE / "pipelines/education.yaml", Registry())
        msg = Envelope(schema="requete/v1", langue="fra", source="test",
                       payload={"canal": "voix", "audio": {"donnees_base64": "AA=="}})
        final, _ = p.executer(msg)
        self.assertEqual(final.payload["domaine"], "education")
        self.assertEqual(final.trace[-2:], ["education", "voicebot"])


if __name__ == "__main__":
    unittest.main()
