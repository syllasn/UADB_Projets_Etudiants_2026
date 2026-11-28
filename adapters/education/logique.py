"""Logique du chatbot éducatif d'Ousmane Diallo, transposée du Dart vers Python.

Source (dépôt chatbot-educatif-mobile, commit 79bdd90) :
  - lib/rag/rag_service.dart        -> extraire_contexte
  - lib/services/ia_service.dart    -> nettoyer_contexte, est_pertinent,
                                       construire_prompt, nettoyer_reponse
Transposition fidèle, règle par règle : le modèle SmolLM2 a été affiné avec ce
format exact de prompt (« tout écart dégrade la qualité », note de l'auteur).
"""

from __future__ import annotations

import re

HORS_PROGRAMME = "__HORS_PROGRAMME__"

# --- rag_service.dart --------------------------------------------------------
_STOP_RAG = {
    "les", "des", "une", "dans", "avec", "pour", "est", "sur", "par", "que",
    "quoi", "comment", "quand", "elle", "ils", "nous", "vous", "aux", "ces",
    "ses", "son", "leur", "leurs", "etre", "avoir", "fait", "faire", "plus",
    "moins", "tres", "tout", "tous", "cet", "cette", "celui",
}


def extraire_contexte(cours: str, question: str) -> str:
    """Trois meilleures sections du cours par score lexical, tronquées à 700 caractères."""
    if not cours.strip():
        return HORS_PROGRAMME
    paragraphes = [p for p in re.split(r"\n(?=#{1,3}\s)", cours) if p.strip()]
    mots = [m for m in re.split(r"\s+", re.sub(r"[?!.,;:\-\(\)\[\]{}]", "", question.lower())) if m and len(m) > 2]
    filtres = [m for m in mots if m not in _STOP_RAG]
    q_bas = question.lower()

    scores = []
    for i, paragraphe in enumerate(paragraphes):
        texte = paragraphe.lower()
        score = sum(3 * _occurrences(texte, m) for m in filtres)
        if q_bas in texte:
            score += 5
        ouverture = ""
        for ligne in paragraphe.split("\n"):
            t = ligne.strip()
            if t and not t.startswith("#"):
                ouverture = t.lower()
                break
        score += sum(3 for m in filtres if m in ouverture)
        if score > 0:
            scores.append((score, i, paragraphe.strip()))

    if not scores:
        return HORS_PROGRAMME
    scores.sort(key=lambda s: -s[0])          # tri stable, comme List.sort de Dart sur égalité*
    meilleur = "\n\n".join(t for _, _, t in scores[:3])
    return meilleur[:700] + "..." if len(meilleur) > 700 else meilleur
# * Dart ne garantit pas la stabilité du tri ; Python la garantit (ordre du cours à score égal).


def _occurrences(texte: str, mot: str) -> int:
    n, idx = 0, texte.find(mot)
    while idx != -1:
        n += 1
        idx = texte.find(mot, idx + len(mot))
    return n


# --- ia_service.dart ---------------------------------------------------------
_STOP_PERTINENCE = {
    "les", "des", "une", "dans", "avec", "pour", "est", "sur", "par", "que",
    "quoi", "comment", "quand", "elle", "ils", "nous", "vous", "aux", "ces",
    "ses", "son", "leur", "leurs", "faire", "plus", "moins", "tres", "tout",
    "tous", "cest", "cette", "celui", "cela",
}

SYSTEME = ("Tu es un assistant éducatif pour élèves de CE1 au Sénégal. "
           "Réponds en français, en une phrase courte et simple, "
           "en utilisant uniquement le cours fourni. "
           "Si la réponse n'est pas dans le cours, dis que tu ne la trouves pas.")

SYSTEME_HORS_PROGRAMME = ("Tu es un assistant éducatif pour élèves de CE1 au Sénégal. "
                          "Tu n'as pas trouvé cette question dans les leçons disponibles. "
                          "Réponds en français simple en une seule phrase courte : "
                          "dis à l'élève que tu n'as pas la réponse dans tes leçons "
                          "et qu'il doit demander à son maître ou à sa maîtresse.")


def nettoyer_contexte(ctx: str, max_len: int = 250) -> str:
    ctx = re.sub(r"^#{1,3}[^\n]*\n?", "", ctx, flags=re.M)
    ctx = ctx.replace("\n\n", "\n").strip()
    if len(ctx) <= max_len:
        return ctx
    resultat, total, dans_liste = [], 0, False
    for ligne in ctx.split("\n"):
        if total + len(ligne) + 1 > max_len:
            if dans_liste and ligne.strip().startswith(("-", "•")):
                resultat.append(ligne)
            break
        resultat.append(ligne)
        total += len(ligne) + 1
        dans_liste = ligne.strip().startswith(("-", "•"))
    return "\n".join(resultat).strip()


def est_pertinent(question: str, ctx: str, corriger_elision: bool = False) -> bool:
    """corriger_elision=False : comportement d'origine (défaut : « l'aube » -> « laube »).
    corriger_elision=True  : variante proposée, qui coupe aux apostrophes au lieu de les coller
                             (« l'aube » -> « l », « aube »). Sert à mesurer l'effet du défaut."""
    if not ctx:
        return False
    q = question.lower()
    if corriger_elision:
        q = re.sub(r"['’`]", " ", q)
    mots = {m for m in re.split(r"\s+", re.sub(r"[?!.,;:\-\(\)''`]", "", q))
            if len(m) > 3 and m not in _STOP_PERTINENCE}
    if not mots:
        return True
    bas = ctx.lower()
    return any(m in bas for m in mots)


def construire_prompt(question: str, contexte: str) -> str:
    ctx = re.sub(r"\n{3,}", "\n\n", contexte).strip()
    if not ctx:
        return (f"<|im_start|>system\n{SYSTEME_HORS_PROGRAMME}<|im_end|>\n"
                f"<|im_start|>user\n{question}<|im_end|>\n"
                f"<|im_start|>assistant\n")
    return (f"<|im_start|>system\n{SYSTEME}<|im_end|>\n"
            f"<|im_start|>user\nCours : {ctx}\n{question}<|im_end|>\n"
            f"<|im_start|>assistant\n")


_PUCE = re.compile(r"^\d+[\.\)]")


def nettoyer_reponse(reponse: str) -> str:
    r = re.sub(r"<\|im_\w+\|>.*", "", reponse, flags=re.S)
    lignes = [l for l in r.split("\n") if l.strip()]
    if not lignes:
        return ""
    premiere = lignes[0].strip()
    if premiere.startswith(("-", "•")) or _PUCE.match(premiere):
        items = []
        for l in lignes:
            t = l.strip()
            if t.startswith(("-", "•")) or _PUCE.match(t):
                items.append(t)
            else:
                break
        r = "\n".join(items)
    else:
        m = re.search(r"[.!?]\s", premiere)
        r = premiere[: m.start() + 1] if m else premiere
    if r.startswith('"') and r.endswith('"'):
        r = r[1:-1]
    r = re.sub(r"^#+\s*", "", r, flags=re.M)
    r = re.sub(r"\*+", "", r)
    r = re.sub(r"\n{3,}", "\n\n", r)
    return r.strip()


def preparer(question: str, cours: str, corriger_elision: bool = False) -> tuple[str, str]:
    """Chaîne complète avant le modèle : (prompt, contexte retenu), comme genererReponse."""
    q = question.strip()
    contexte = extraire_contexte(cours, q)
    ctx = "" if contexte == HORS_PROGRAMME else nettoyer_contexte(contexte)
    ctx = ctx if est_pertinent(q, ctx, corriger_elision) else ""
    return construire_prompt(q, ctx), ctx
