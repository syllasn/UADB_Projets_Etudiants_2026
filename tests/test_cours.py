"""Envoi de cours pour la chaîne éducation : conversion, limites, API et chaîne."""

import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
os.environ.setdefault("JOKKO_SIMULATION", "1")

from jokko import Envelope, Pipeline, Registry, cours  # noqa: E402

TEXTE = ("Le fleuve Sénégal est un grand cours d'eau.\n\n"
         "Un affluent est une rivière qui se jette dans un fleuve. La Falémé est un affluent du fleuve Sénégal.\n")


class AvecDossierTemporaire(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._ancien = os.environ.get("JOKKO_DOSSIER_COURS")
        os.environ["JOKKO_DOSSIER_COURS"] = self._tmp.name

    def tearDown(self):
        os.environ.pop("JOKKO_DOSSIER_COURS") if self._ancien is None else os.environ.__setitem__("JOKKO_DOSSIER_COURS", self._ancien)
        self._tmp.cleanup()


class TestConversion(AvecDossierTemporaire):
    def test_texte_sans_titres_decoupe_en_sections(self):
        long = "\n\n".join(f"Paragraphe {i} : " + "le soleil éclaire la terre. " * 8 for i in range(6))
        md = cours.structurer(long, "Le soleil")
        self.assertTrue(md.startswith("# Le soleil"))
        self.assertGreaterEqual(md.count("\n## "), 3)       # la recherche de Diallo coupe aux titres

    def test_markdown_conserve(self):
        md = cours.structurer("## Le temps\nUn siècle dure 100 ans.", "Histoire")
        self.assertEqual(md, "## Le temps\nUn siècle dure 100 ans.")

    def test_word_titres_et_listes(self):
        import docx
        d = docx.Document()
        d.add_heading("Les états de l'eau", 1)
        d.add_paragraph("L'eau à l'état solide s'appelle la glace.")
        d.add_paragraph("liquide", style="List Bullet")
        b = io.BytesIO(); d.save(b)
        c = cours.ajouter("lecon.docx", b.getvalue(), "IST")
        self.assertIn("## Les états de l'eau", c["contenu"])
        self.assertIn("- liquide", c["contenu"])

    def test_refus(self):
        for nom, octets, motif in [("a.exe", b"MZ", "format"), ("a.txt", b"  \n ", "vide"),
                                   ("a.txt", b"x" * (cours.TAILLE_MAX + 1), "lourd"),
                                   ("a.pdf", b"%PDF-pas-un-pdf", "PDF")]:
            with self.subTest(nom=nom, motif=motif), self.assertRaises(cours.CoursInvalide):
                cours.ajouter(nom, octets)

    def test_identifiant_invalide_refuse(self):
        for mauvais in ("../modules", "abc", "ABCDEF123456"):
            with self.subTest(id=mauvais), self.assertRaises(cours.CoursInvalide):
                cours.lire(mauvais)

    def test_ajouter_lister_supprimer(self):
        c = cours.ajouter("eau.txt", TEXTE.encode(), "Les cours d'eau", "Géographie")
        self.assertEqual([x["id"] for x in cours.lister()], [c["id"]])
        self.assertNotIn("contenu", cours.lister()[0])
        self.assertTrue(cours.supprimer(c["id"]))
        self.assertEqual(cours.lister(), [])


class TestChaine(AvecDossierTemporaire):
    def message(self, options):
        return Envelope(schema="requete/v1", langue="fra", source="test", options=options,
                        payload={"canal": "texte", "texte": "Qu'est-ce qu'un affluent ?"})

    def test_options_transmises_le_long_de_la_chaine(self):
        m = self.message({"cours_id": "abc"})
        suite = m.suite("transcription/v1", {"texte": "x"}, source="a")
        self.assertEqual(suite.options, {"cours_id": "abc"})
        self.assertEqual(Envelope.from_dict(suite.to_dict()).options, {"cours_id": "abc"})

    def test_education_utilise_le_cours_envoye(self):
        c = cours.ajouter("eau.txt", TEXTE.encode(), "Les cours d'eau")
        p = Pipeline.depuis_fichier(RACINE / "pipelines/education.yaml", Registry())
        final, _ = p.executer(self.message({"cours_id": c["id"]}))
        src = final.payload["sources"][0]
        self.assertEqual((src["id"], src["titre"]), (c["id"], "Les cours d'eau"))
        self.assertIn("affluent", src["extrait"].lower())

    def test_mode_ajouter_garde_le_cours_de_diallo(self):
        c = cours.ajouter("eau.txt", TEXTE.encode(), "Les cours d'eau")
        mod = Registry().module("education")
        mod.setup(); mod._pret = True
        texte, source = mod._cours_pour(self.message({"cours_id": c["id"], "cours_mode": "ajouter"}), {})
        self.assertIn("affluent", texte.lower())
        if mod._cours:
            self.assertIn(mod._cours[:40], texte)
        self.assertEqual(source["mode"], "ajouter")

    def test_cours_inconnu(self):
        from jokko import ModuleError
        p = Pipeline.depuis_fichier(RACINE / "pipelines/education.yaml", Registry())
        with self.assertRaises(ModuleError) as ctx:
            p.executer(self.message({"cours_id": "000000000000"}))
        self.assertEqual(ctx.exception.code, "COURS_INTROUVABLE")


try:
    from fastapi.testclient import TestClient
    from jokko.passerelle import app
except ImportError:
    TestClient = None


@unittest.skipIf(TestClient is None, "fastapi non installé")
class TestAPI(AvecDossierTemporaire):
    def test_envoi_liste_lecture_suppression(self):
        client = TestClient(app)
        r = client.post("/v1/cours", files={"fichier": ("eau.txt", TEXTE.encode(), "text/plain")},
                        data={"titre": "Les cours d'eau", "matiere": "Géographie"})
        self.assertEqual(r.status_code, 200, r.text)
        cid = r.json()["id"]
        self.assertEqual([c["id"] for c in client.get("/v1/cours").json()], [cid])
        self.assertIn("affluent", client.get(f"/v1/cours/{cid}").json()["contenu"])
        self.assertEqual(client.post("/v1/cours", files={"fichier": ("x.exe", b"MZ")}).status_code, 400)
        self.assertTrue(client.delete(f"/v1/cours/{cid}").json()["supprime"])
        self.assertEqual(client.get(f"/v1/cours/{cid}").status_code, 404)


if __name__ == "__main__":
    unittest.main()
