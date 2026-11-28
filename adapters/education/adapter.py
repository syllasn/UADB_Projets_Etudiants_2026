"""Adaptateur `education` — responsable : Ousmane Diallo.

Chatbot éducatif CE1 (dépôt chatbot-educatif-mobile). Sur le téléphone, le modèle
tourne via llama.cpp (JNI). Ici, le MÊME modèle GGUF tourne via llama-cpp-python,
avec les mêmes réglages que son code natif (llama_bridge.cpp) :
    contexte 512 tokens, 4 threads, décodage glouton, 80 tokens au plus,
et la même logique avant/après le modèle (adapters/education/logique.py,
transposée de rag_service.dart et ia_service.dart).

Le cours vient de son dépôt (assets/cours/cours_complet.md), ou d'un cours envoyé
par un enseignant : options.cours_id dans la requête (voir jokko/cours.py).
options.cours_mode = "remplacer" (défaut) n'utilise que le cours envoyé ;
"ajouter" le combine au cours de Diallo.
Le modèle : EDUCATION_MODELE_GGUF, préparé par scripts/preparer_modele_education.py.
Le modèle répond en français (affiné sur le programme CE1 en français).
"""

from __future__ import annotations

import time

from jokko import Envelope, ModuleError, operation
from jokko import cours as bibliotheque
from adapters._base import Adapter as _Base
from adapters.education import logique

COURS = "flutter_application_1/assets/cours/cours_complet.md"


class Adapter(_Base):
    nom = "education"

    def setup(self) -> None:
        self._llm = None
        self._cours = ""
        try:
            self._cours = (self.chemin_upstream() / COURS).read_text(encoding="utf-8")
        except (ModuleError, OSError):
            if not self.simulation:
                raise ModuleError("COURS_ABSENT", f"{COURS} introuvable dans le dépôt de Diallo", self.nom)
        if self.simulation:
            return
        chemin = self.config.get("modele_gguf")
        if not chemin:
            raise ModuleError("CONFIG_MANQUANTE", "EDUCATION_MODELE_GGUF doit pointer vers le fichier .gguf", self.nom)
        try:
            from llama_cpp import Llama
        except ImportError:
            raise ModuleError("DEPENDANCE_MANQUANTE", "installer requirements-education.txt (llama-cpp-python)", self.nom)
        self._llm = Llama(model_path=chemin, n_ctx=512, n_threads=int(self.config.get("threads", 4)),
                          n_threads_batch=int(self.config.get("threads", 4)), verbose=False)

    def _cours_pour(self, msg: Envelope, params: dict) -> tuple[str, dict]:
        """Texte du cours à interroger et sa description (source)."""
        cours_id = params.get("cours_id") or (msg.options or {}).get("cours_id")
        if not cours_id:
            return self._cours, {"type": "cours", "id": "cours_complet", "titre": "Cours CE1 (Diallo)"}
        try:
            c = bibliotheque.lire(cours_id)
        except bibliotheque.CoursInvalide as e:
            raise ModuleError("COURS_INTROUVABLE", str(e), self.nom, msg.request_id)
        mode = params.get("cours_mode") or (msg.options or {}).get("cours_mode", "remplacer")
        texte = c["contenu"] if mode != "ajouter" else f"{self._cours}\n\n{c['contenu']}"
        return texte, {"type": "cours", "id": c["id"], "titre": c["titre"], "mode": mode}

    @operation("transcription/v1", "reponse/v1")
    def repondre(self, msg: Envelope, **params) -> Envelope:
        question = ((msg.payload or {}).get("texte") or "").strip()
        cours, source = self._cours_pour(msg, params)
        if not question:
            texte, ctx, mesures = "Pose une question.", "", {}
        else:
            prompt, ctx = logique.preparer(question, cours)
            if self.simulation:
                texte, mesures = f"[SIMULATION] réponse tirée du cours : {ctx[:80] or 'hors programme'}", {}
            else:
                debut = time.perf_counter()
                sortie = self._llm.create_completion(prompt, max_tokens=80, temperature=0.0,
                                                     top_k=1, stop=["<|im_end|>"])
                duree = time.perf_counter() - debut
                brut = sortie["choices"][0]["text"]
                texte = logique.nettoyer_reponse(brut) or "Je ne trouve pas dans le cours."
                n = sortie.get("usage", {}).get("completion_tokens", 0)
                mesures = {"latence_s": round(duree, 3), "tokens": n,
                           "tokens_par_s": round(n / duree, 1) if duree > 0 and n else None}
        return msg.suite("reponse/v1", {
            "texte": texte, "domaine": "education",
            "sources": [{**source, "extrait": ctx}] if ctx else [{**source, "extrait": ""}],
            "confiance": None, "audio": None, "questions_suivantes": [],
            "mesures": mesures}, source=self.nom, langue="fra")
