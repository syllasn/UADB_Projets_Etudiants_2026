"""Module DDoS de Fatou Mbengue : vérification de sécurité du modèle et vrai modèle."""

import importlib.util
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
sys.path.insert(0, str(RACINE / "scripts"))

import preparer_modele_ddos as prep  # noqa: E402
from jokko import Envelope, Registry  # noqa: E402

ARCHIVE = prep.ARCHIVE
DEPS = all(importlib.util.find_spec(m) for m in ("xgboost", "sklearn", "pydantic_settings"))


class TestSecuriteModele(unittest.TestCase):
    def test_pickle_piege_refuse_sans_etre_ouvert(self):
        piege = b"cos\nsystem\n(S'echo pirate'\ntR."   # appellerait os.system s'il était chargé
        with self.assertRaises(prep.ObjetRefuse) as ctx:
            prep.verifier(piege, "piege.joblib")
        self.assertEqual(str(ctx.exception), "os.system")
        with tempfile.TemporaryDirectory() as d:
            archive = Path(d) / "piege.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("model.joblib", piege)
                z.writestr("scaler.joblib", piege)
                z.writestr("metadata.json", "{}")
            with self.assertRaises(SystemExit) as ctx:
                prep.preparer(Path(d) / "sortie", archive)
            self.assertIn("REFUSÉ", str(ctx.exception))
            self.assertFalse((Path(d) / "sortie").exists())

    @unittest.skipUnless(ARCHIVE.exists() and DEPS, "sous-module ou dépendances DDoS absents")
    def test_modele_livre_ne_reference_que_xgboost_sklearn_numpy(self):
        with zipfile.ZipFile(ARCHIVE) as z:
            vus = prep.verifier(z.read("model.joblib"), "model.joblib") + prep.verifier(z.read("scaler.joblib"), "scaler.joblib")
        self.assertIn("xgboost.sklearn.XGBClassifier", vus)
        self.assertIn("sklearn.preprocessing._data.MinMaxScaler", vus)
        with zipfile.ZipFile(ARCHIVE) as z:
            meta = json.loads(z.read("metadata.json"))
        self.assertFalse(meta["is_demo"])
        self.assertEqual(len(meta["features"]), 31)


@unittest.skipUnless(ARCHIVE.exists() and DEPS, "archive ou dépendances DDoS absentes (requirements-ddos.txt)")
class TestVraiModele(unittest.TestCase):
    def test_classement_avec_le_vrai_modele(self):
        with tempfile.TemporaryDirectory() as d:
            dossier = prep.preparer(Path(d) / "ddos")
            ancien = {k: os.environ.get(k) for k in ("DDOS_DOSSIER_MODELE", "JOKKO_MODULES_REELS")}
            os.environ.update({"DDOS_DOSSIER_MODELE": str(dossier), "JOKKO_MODULES_REELS": "ddos"})
            try:
                msg = Envelope.from_dict(json.loads((RACINE / "exemples/flux_reseau.json").read_text(encoding="utf-8")))
                sortie = Registry().appeler("ddos.classer_flux", msg)
            finally:
                for k, v in ancien.items():
                    os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        self.assertFalse(sortie.payload["modele_demo"])
        self.assertEqual(sortie.payload["resultat"]["nb_flux"], 2)
        for f in sortie.payload["resultat"]["flux"]:
            self.assertTrue(0 <= f["confiance"] <= 1)


if __name__ == "__main__":
    unittest.main()
