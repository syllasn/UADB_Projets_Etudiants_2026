"""Évaluation de la chaîne éducation (Ousmane Diallo) et mesure frugale des modèles.

Deux niveaux, sur les 60 questions des QCM de son dépôt (histoire, géographie, IST) :

1. Recherche dans le cours (sans modèle, déterministe)
   - couverture : le passage transmis au modèle contient-il la bonne réponse ?
   - rejet à tort : question du programme déclarée « hors programme »
   Mesuré avec le code d'origine ET avec la correction du défaut des apostrophes.

2. Modèle (avec un ou plusieurs fichiers GGUF, via llama-cpp-python)
   - exactitude : la réponse générée contient-elle la bonne option du QCM ?
   - frugalité  : temps de chargement, latence par question, tokens/s, mémoire (RSS)
   Mêmes réglages que l'application : contexte 512, 4 threads, glouton, 80 tokens.

    python -m evaluation.education                       # recherche seule
    python -m evaluation.education --modele a.gguf --modele b.gguf
    python -m evaluation.education --modele a.gguf --corriger-elision
    python -m evaluation.education --cours complement.md            # cours ajouté à celui de Diallo

Résultats : evaluation/resultats/<date>_education.md (+ .csv détaillé).
L'exactitude « contient la bonne option » est une mesure automatique approchée :
une réponse juste mais formulée autrement peut être comptée fausse (voir le CSV).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import statistics
import time
import unicodedata
import re
from datetime import datetime
from pathlib import Path

from adapters.education import logique

RACINE = Path(__file__).resolve().parent.parent
APP = RACINE / "modules/education/upstream/flutter_application_1"
COURS = APP / "assets/cours/cours_complet.md"
QCM = sorted((APP / "assets/qcm").glob("qcm_*.json"))

_NOMBRES = {"0": "zero", "1": "un", "2": "deux", "3": "trois", "4": "quatre", "5": "cinq", "6": "six",
            "7": "sept", "8": "huit", "9": "neuf", "10": "dix", "11": "onze", "12": "douze"}


# --- Données ----------------------------------------------------------------
def charger_questions() -> list[dict]:
    questions = []
    for f in QCM:
        d = json.loads(f.read_text(encoding="utf-8"))
        for q in d["questions"]:
            questions.append({"matiere": d.get("matiere", f.stem), "id": q["id"], "question": q["texte"],
                              "reponse": q["bonneReponse"], "choix": q["choix"], "theme": q.get("theme", "")})
    return questions


# --- Comparaison de textes ----------------------------------------------------
def normaliser(texte: str) -> str:
    t = unicodedata.normalize("NFD", texte.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    t = re.sub(r"[’'`]", " ", t)
    t = re.sub(r"[^a-z0-9 ]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


_ARTICLES = {"le", "la", "les", "l", "un", "une", "des", "du", "de", "d", "au", "aux", "par", "a", "en"}
_MOTS_NOMBRES = {v: k for k, v in _NOMBRES.items()}


def _en_chiffres(texte: str) -> str:
    return " ".join(_MOTS_NOMBRES.get(m, m) for m in texte.split())


def contient(texte: str, reponse: str) -> bool:
    """La bonne option figure-t-elle dans le texte ?

    Ignore accents, casse, articles en tête (« Une colline » ~ « colline ») et
    l'écriture des nombres (« 1 jour » ~ « un jour »).
    """
    t = f" {_en_chiffres(normaliser(texte))} "
    mots = _en_chiffres(normaliser(reponse)).split()
    while len(mots) > 1 and mots[0] in _ARTICLES:
        mots = mots[1:]
    r = " ".join(mots)
    return bool(r) and f" {r} " in t


# --- 1. Recherche -----------------------------------------------------------
def evaluer_recherche(questions: list[dict], cours: str, corriger_elision: bool) -> list[dict]:
    lignes = []
    for q in questions:
        _, ctx = logique.preparer(q["question"], cours, corriger_elision)
        lignes.append({**q, "dans_le_cours": contient(cours, q["reponse"]), "contexte_vide": ctx == "",
                       "contexte_contient": contient(ctx, q["reponse"]), "contexte": ctx})
    return lignes


def resume_recherche(lignes: list[dict]) -> dict:
    n = len(lignes)
    presentes = [l for l in lignes if l["dans_le_cours"]]
    return {"n": n,
            "dans_le_cours": len(presentes) / n,
            "couverture": sum(l["contexte_contient"] for l in lignes) / n,
            "couverture_si_presente": sum(l["contexte_contient"] for l in presentes) / max(1, len(presentes)),
            "rejet_a_tort": sum(l["contexte_vide"] for l in presentes) / max(1, len(presentes))}


# --- 2. Modèle --------------------------------------------------------------
def memoire_mo() -> tuple[float | None, float | None]:
    """(RSS actuelle, pic RSS) du processus en Mo ; Linux (/proc)."""
    try:
        champs = dict(l.split(":", 1) for l in Path("/proc/self/status").read_text().splitlines() if ":" in l)
        return int(champs["VmRSS"].split()[0]) / 1024, int(champs["VmHWM"].split()[0]) / 1024
    except (OSError, KeyError, ValueError):
        return None, None


def charger_modele(chemin: str, threads: int = 4):
    from llama_cpp import Llama
    avant, _ = memoire_mo()
    debut = time.perf_counter()
    llm = Llama(model_path=chemin, n_ctx=512, n_threads=threads, n_threads_batch=threads, verbose=False)
    duree = time.perf_counter() - debut
    apres, _ = memoire_mo()
    return llm, {"chargement_s": round(duree, 2),
                 "memoire_modele_mo": round(apres - avant, 1) if avant and apres else None}


def evaluer_modele(llm, questions: list[dict], cours: str, corriger_elision: bool) -> list[dict]:
    lignes = []
    for q in questions:
        prompt, ctx = logique.preparer(q["question"], cours, corriger_elision)
        debut = time.perf_counter()
        sortie = llm.create_completion(prompt, max_tokens=80, temperature=0.0, top_k=1, stop=["<|im_end|>"])
        duree = time.perf_counter() - debut
        brut = sortie["choices"][0]["text"]
        reponse = logique.nettoyer_reponse(brut) or "Je ne trouve pas dans le cours."
        n = sortie.get("usage", {}).get("completion_tokens", 0)
        lignes.append({**q, "dans_le_cours": contient(cours, q["reponse"]), "contexte_vide": ctx == "",
                       "contexte_contient": contient(ctx, q["reponse"]), "reponse_modele": reponse, "juste": contient(reponse, q["reponse"]),
                       "latence_s": duree, "tokens": n})
    return lignes


def resume_modele(lignes: list[dict], charge: dict) -> dict:
    lat = [l["latence_s"] for l in lignes]
    tps = [l["tokens"] / l["latence_s"] for l in lignes if l["latence_s"] > 0 and l["tokens"]]
    _, pic = memoire_mo()
    par_matiere = {}
    for m in sorted({l["matiere"] for l in lignes}):
        sous = [l for l in lignes if l["matiere"] == m]
        par_matiere[m] = sum(l["juste"] for l in sous) / len(sous)
    return {**charge, "n": len(lignes),
            "exactitude": sum(l["juste"] for l in lignes) / len(lignes),
            "exactitude_si_contexte": (sum(l["juste"] for l in lignes if l["contexte_contient"])
                                       / max(1, sum(l["contexte_contient"] for l in lignes))),
            "par_matiere": par_matiere,
            "latence_mediane_s": round(statistics.median(lat), 3),
            "latence_p90_s": round(sorted(lat)[int(0.9 * (len(lat) - 1))], 3),
            "tokens_par_s": round(statistics.median(tps), 1) if tps else None,
            "memoire_pic_mo": round(pic, 1) if pic else None}


# --- Rapport ----------------------------------------------------------------
def pct(x: float) -> str:
    return f"{100 * x:.0f} %"


def rapport(recherche: dict[str, dict], modeles: dict[str, dict], machine: str) -> str:
    l = [f"# Évaluation de la chaîne éducation — {datetime.now():%d/%m/%Y %H:%M}", "",
         f"60 questions des QCM CE1 d'Ousmane Diallo (histoire, géographie, IST). Machine : {machine}.", "",
         "## Alignement entre les QCM et le cours", "",
         f"Bonne réponse présente, telle quelle, dans le cours : **{pct(next(iter(recherche.values()))['dans_le_cours'])}** "
         "des questions. Pour les autres, le chatbot ne peut pas répondre juste en s'en tenant au cours, "
         "comme le lui demande son prompt : c'est une limite du contenu, pas du modèle.", "",
         "## Recherche dans le cours (sans modèle)", "",
         "| Variante | Passage transmis contenant la réponse (toutes questions) | … parmi les réponses présentes dans le cours | Rejetées à tort (réponse présente) |",
         "| --- | --- | --- | --- |"]
    for nom, r in recherche.items():
        l.append(f"| {nom} | {pct(r['couverture'])} | {pct(r['couverture_si_presente'])} | {pct(r['rejet_a_tort'])} |")
    if modeles:
        l += ["", "## Modèles", "",
              "| Modèle | Exactitude | … si le passage contient la réponse | Latence médiane | Latence p90 | Tokens/s | Mémoire du modèle | Pic mémoire | Chargement |",
              "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
        for nom, m in modeles.items():
            l.append(f"| {nom} | {pct(m['exactitude'])} | {pct(m['exactitude_si_contexte'])} | {m['latence_mediane_s']} s "
                     f"| {m['latence_p90_s']} s | {m['tokens_par_s']} | {m['memoire_modele_mo']} Mo | {m['memoire_pic_mo']} Mo "
                     f"| {m['chargement_s']} s |")
        l += ["", "Exactitude par matière :", ""]
        for nom, m in modeles.items():
            l.append(f"- {nom} : " + ", ".join(f"{k} {pct(v)}" for k, v in m["par_matiere"].items()))
    l += ["", "Exactitude = la réponse générée contient la bonne option du QCM (mesure automatique approchée).",
          "Les mesures de temps et de mémoire sont prises sur la machine indiquée, pas sur un téléphone."]
    return "\n".join(l) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--modele", action="append", default=[], help="fichier .gguf (répétable)")
    p.add_argument("--corriger-elision", action="store_true", help="modèles évalués avec la correction des apostrophes")
    p.add_argument("--cours", action="append", default=[],
                   help="fichier de cours (.md/.txt/.pdf/.docx) ajouté au cours de Diallo (répétable)")
    p.add_argument("--threads", type=int, default=4)
    p.add_argument("--sortie", default=str(RACINE / "evaluation/resultats"))
    a = p.parse_args(argv)

    cours, questions = COURS.read_text(encoding="utf-8"), charger_questions()
    if a.cours:
        from jokko import cours as bibliotheque
        for f in a.cours:
            chemin = Path(f)
            cours += "\n\n" + bibliotheque.structurer(
                bibliotheque.extraire_texte(chemin.name, chemin.read_bytes()), chemin.stem)
    recherche_orig = evaluer_recherche(questions, cours, False)
    recherche_corr = evaluer_recherche(questions, cours, True)
    recherche = {"Code d'origine": resume_recherche(recherche_orig),
                 "Apostrophes corrigées": resume_recherche(recherche_corr)}

    modeles, details = {}, []
    for chemin in a.modele:
        llm, charge = charger_modele(chemin, a.threads)
        lignes = evaluer_modele(llm, questions, cours, a.corriger_elision)
        nom = Path(chemin).stem
        modeles[nom] = resume_modele(lignes, charge)
        details += [{"modele": nom, **x} for x in lignes]
        del llm

    machine = f"{os.cpu_count()} cœurs, {a.threads} threads ({os.uname().machine})"
    texte = rapport(recherche, modeles, machine)
    sortie = Path(a.sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    base = sortie / f"{datetime.now():%Y%m%d-%H%M}_education"
    base.with_suffix(".md").write_text(texte, encoding="utf-8")
    lignes_csv = details or [{"modele": "(recherche)", **x} for x in recherche_orig]
    with open(base.with_suffix(".csv"), "w", newline="", encoding="utf-8") as f:
        champs = [c for c in lignes_csv[0] if c not in ("choix", "contexte")]
        w = csv.DictWriter(f, fieldnames=champs, extrasaction="ignore")
        w.writeheader()
        w.writerows(lignes_csv)
    print(texte)
    print(f"Rapport : {base.with_suffix('.md')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
