"""Adaptateur `frugal` — responsable : Ousmane Diallo.

Mesure frugale d'un modèle GGUF, avec la méthode de son écran de mesure
(latence, mémoire) étendue à la qualité : il fait passer les QCM CE1 de son
dépôt dans la chaîne éducation et renvoie exactitude, latence, tokens/s,
mémoire et temps de chargement. Même code que `python -m evaluation.education`.

    params : modele=<chemin .gguf> (défaut : EDUCATION_MODELE_GGUF), limite=<n questions>,
             threads=<n>, corriger_elision=<bool>
"""

from __future__ import annotations

import os

from jokko import Envelope, ModuleError, operation
from adapters._base import Adapter as _Base


class Adapter(_Base):
    nom = "frugal"

    @operation("requete/v1", "prediction/v1")
    def benchmark(self, msg: Envelope, **params) -> Envelope:
        chemin = params.get("modele") or os.environ.get("EDUCATION_MODELE_GGUF", "")
        if self.simulation:
            resume = {"exactitude": None, "latence_mediane_s": None, "tokens_par_s": None,
                      "memoire_pic_mo": None, "note": "SIMULATION"}
        else:
            if not chemin:
                raise ModuleError("CONFIG_MANQUANTE", "paramètre modele ou EDUCATION_MODELE_GGUF requis",
                                  self.nom, msg.request_id)
            from evaluation import education as ev
            questions = ev.charger_questions()
            if params.get("limite"):
                questions = questions[: int(params["limite"])]
            cours = ev.COURS.read_text(encoding="utf-8")
            llm, charge = ev.charger_modele(chemin, int(params.get("threads", 4)))
            lignes = ev.evaluer_modele(llm, questions, cours, bool(params.get("corriger_elision", False)))
            resume = ev.resume_modele(lignes, charge)
        return msg.suite("prediction/v1", {
            "domaine": "frugal", "modele": os.path.basename(chemin) or "?",
            "resultat": resume, "classe": None, "probabilites": None,
            "confiance": None, "explication": "QCM CE1 (Diallo), réglages de l'application"}, source=self.nom)
