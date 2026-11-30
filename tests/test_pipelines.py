"""Tests de l'orchestrateur, en mode simulation (aucun dépôt membre requis).

    JOKKO_SIMULATION=1 python -m pytest -q      # ou : python -m unittest discover tests
"""

import json
import os
import sys
import unittest
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
os.environ.setdefault("JOKKO_SIMULATION", "1")

from jokko import Envelope, ModuleError, Pipeline, Registry  # noqa: E402


def charger(nom):
    return Envelope.from_dict(json.loads((RACINE / "exemples" / nom).read_text(encoding="utf-8")))


class TestPipelines(unittest.TestCase):
    def setUp(self):
        self.registre = Registry()

    def test_tous_les_pipelines_sont_valides(self):
        for f in sorted((RACINE / "pipelines").rglob("*.yaml")):
            with self.subTest(pipeline=f.name):
                self.assertEqual(Pipeline.depuis_fichier(f, self.registre).verifier(), [])

    def test_catalogue_couvre_les_huit_modules(self):
        modules = {c["cible"].split(".")[0] for c in self.registre.catalogue()}
        # 8 membres ; Cissé (voix + SUNU-MAIRIE) et Diallo (éducation + frugal) en portent deux ;
        # plus la traduction, propre à l'orchestrateur
        self.assertEqual(len(modules), 11)

    def test_operations_declarees_existent_dans_les_adaptateurs(self):
        for nom, d in self.registre.decl.items():
            with self.subTest(module=nom):
                ops = self.registre.module(nom).operations()
                for op, o in d["operations"].items():
                    self.assertIn(op, ops)
                    self.assertEqual((ops[op].recoit, ops[op].renvoie), (o["recoit"], o["renvoie"]))

    def test_agriculture_pulaar(self):
        p = Pipeline.depuis_fichier(RACINE / "pipelines/agriculture.yaml", self.registre)
        final, sorties = p.executer(charger("requete_pulaar.json"))
        self.assertEqual(final.schema, "reponse/v1")
        self.assertEqual(final.langue, "fuc")
        self.assertIsNotNone(final.payload["audio"])
        self.assertEqual(sorties["prevision"].payload["domaine"], "agriculture")

    def test_assistant_vocal_aiguille_selon_le_domaine(self):
        reg = Registry()
        rag = reg.module("rag")
        for domaine, attendu in [("agriculture", "agriculture"), ("sante", "sante"),
                                 ("services_publics", "services_publics")]:
            with self.subTest(domaine=domaine):
                rag.config["domaine_force"] = domaine
                p = Pipeline({"nom": "t", "etapes": [
                    {"id": "filtre", "utilise": "voicebot.transcrire", "entree": "depart"},
                    {"utilise": "rag.router", "params": {"domaine_force": domaine}},
                    {"selon": "payload.domaine", "cas": {
                        "agriculture": [{"utilise": "mil.yield", "entree": "depart"}, {"utilise": "rag.rediger"}],
                        "sante": [{"utilise": "sante.diagnose", "entree": "depart"}, {"utilise": "rag.rediger"}],
                        "services_publics": [{"utilise": "voicebot.dialogue", "entree": "depart"}]},
                     "sinon": [{"utilise": "rag.query"}]}]}, reg)
                final, _ = p.executer(charger("requete_wolof.json"))
                self.assertEqual(final.payload["domaine"], attendu)

    def test_services_publics_deux_branches(self):
        p = Pipeline.depuis_fichier(RACINE / "pipelines/services_publics.yaml", self.registre)
        final, _ = p.executer(charger("requete_pulaar.json"))
        self.assertEqual(final.trace[-2:], ["sunu_mairie", "asr_tts_pulaar"])
        final, _ = p.executer(charger("requete_wolof.json"))
        self.assertEqual(final.trace[-1], "voicebot")
        self.assertEqual(final.payload["domaine"], "services_publics")

    def test_ddos_interdit_dans_un_pipeline_ordinaire(self):
        p = Pipeline({"nom": "t", "etapes": [{"utilise": "ddos.classer_flux"}]}, self.registre)
        self.assertTrue(p.verifier())
        p = Pipeline.depuis_fichier(RACINE / "pipelines/reutilisation/analyse_trafic.yaml", self.registre)
        self.assertEqual(p.verifier(), [])
        final, _ = p.executer(charger("flux_reseau.json"))
        self.assertEqual(final.payload["resultat"]["nb_flux"], 2)

    def test_route_declenche_une_alerte(self):
        p = Pipeline.depuis_fichier(RACINE / "pipelines/route.yaml", self.registre)
        final, _ = p.executer(charger("capteurs_route.json"))
        self.assertEqual(final.schema, "alerte/v1")
        self.assertEqual(final.payload["niveau"], "danger")

    def test_request_id_conserve_de_bout_en_bout(self):
        depart = charger("requete_pulaar.json")
        p = Pipeline.depuis_fichier(RACINE / "pipelines/agriculture.yaml", self.registre)
        final, _ = p.executer(depart)
        self.assertEqual(final.request_id, depart.request_id)
        self.assertIn("mil", final.trace)

    def test_mauvais_format_refuse(self):
        msg = charger("requete_pulaar.json")
        with self.assertRaises(ModuleError) as ctx:
            self.registre.appeler("rag.query", msg)  # rag.query attend une transcription
        self.assertEqual(ctx.exception.code, "FORMAT_INATTENDU")

    def test_module_non_branche_le_dit_clairement(self):
        reg = Registry()
        reg.module("mil").config["simulation"] = False
        reg.module("mil")._pret = False
        with self.assertRaises(NotImplementedError):
            reg.appeler("mil.yield", charger("requete_pulaar.json"))


if __name__ == "__main__":
    unittest.main()
