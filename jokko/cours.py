"""Bibliothèque de cours pour la chaîne éducation.

Un enseignant envoie un cours (Markdown, texte, PDF ou Word) ; il est converti en
Markdown découpé en sections, le format que la recherche d'Ousmane Diallo sait
exploiter : son RAG coupe le cours aux titres « # », « ## », « ### » et note chaque
section. Un texte sans titres serait une seule section géante, tronquée à 700
caractères : on le découpe donc en sections courtes, chacune avec un titre.

Même champs que le modèle `Cours` de son application : titre, matiere, contenu, classeId.

Stockage : un fichier JSON par cours dans JOKKO_DOSSIER_COURS (défaut .jokko/cours),
hors Git. Aucun fichier envoyé n'est exécuté ; seuls des formats texte sont acceptés.
"""

from __future__ import annotations

import io
import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
TAILLE_MAX = 2 * 1024 * 1024          # 2 Mo par fichier
CARACTERES_MAX = 200_000               # cours converti
SECTION_CIBLE = 450                    # caractères par section quand le texte n'a pas de titres
EXTENSIONS = {".md", ".markdown", ".txt", ".pdf", ".docx"}
_ID = re.compile(r"^[a-z0-9]{12}$")


class CoursInvalide(ValueError):
    pass


def dossier() -> Path:
    d = Path(os.environ.get("JOKKO_DOSSIER_COURS", RACINE / ".jokko/cours"))
    d.mkdir(parents=True, exist_ok=True)
    return d


# --- Conversion ---------------------------------------------------------------
def extraire_texte(nom_fichier: str, octets: bytes) -> str:
    ext = Path(nom_fichier).suffix.lower()
    if ext not in EXTENSIONS:
        raise CoursInvalide(f"format non accepté ({ext or 'sans extension'}) : {', '.join(sorted(EXTENSIONS))}")
    if len(octets) > TAILLE_MAX:
        raise CoursInvalide(f"fichier trop lourd ({len(octets) // 1024} Ko, maximum {TAILLE_MAX // 1024} Ko)")
    if ext in (".md", ".markdown", ".txt"):
        for codage in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                return octets.decode(codage)
            except UnicodeDecodeError:
                continue
    if ext == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            raise CoursInvalide("lecture PDF indisponible (installer pypdf)")
        try:
            pages = [p.extract_text() or "" for p in PdfReader(io.BytesIO(octets)).pages]
        except Exception as e:
            raise CoursInvalide(f"PDF illisible : {e}")
        texte = "\n\n".join(pages)
        if not texte.strip():
            raise CoursInvalide("PDF sans texte (document scanné ?) : envoyer une version texte")
        return texte
    if ext == ".docx":
        try:
            import docx
        except ImportError:
            raise CoursInvalide("lecture Word indisponible (installer python-docx)")
        try:
            document = docx.Document(io.BytesIO(octets))
        except Exception as e:
            raise CoursInvalide(f"document Word illisible : {e}")
        lignes = []
        for p in document.paragraphs:
            t = p.text.strip()
            if not t:
                lignes.append("")
                continue
            style = (p.style.name or "").lower() if p.style is not None else ""
            niveau = re.search(r"(heading|titre)\s*(\d)", style)
            if style in ("title", "titre"):
                lignes.append(f"# {t}")
            elif niveau:
                lignes.append(f"{'#' * min(3, int(niveau.group(2)) + 1)} {t}")
            elif style.startswith(("list", "liste")):
                lignes.append(f"- {t}")
            else:
                lignes.append(t)
        return "\n".join(lignes)
    raise CoursInvalide("format non pris en charge")


def structurer(texte: str, titre: str) -> str:
    """Markdown découpé en sections titrées, prêt pour la recherche de Diallo."""
    texte = texte.replace("\r\n", "\n").replace("\r", "\n")
    texte = re.sub(r"[ \t]+\n", "\n", texte)
    texte = re.sub(r"\n{3,}", "\n\n", texte).strip()
    if not texte:
        raise CoursInvalide("le cours est vide")
    if len(texte) > CARACTERES_MAX:
        raise CoursInvalide(f"cours trop long ({len(texte)} caractères, maximum {CARACTERES_MAX})")
    if re.search(r"^#{1,3}\s+\S", texte, flags=re.M):
        return texte if texte.lstrip().startswith("#") else f"## {titre}\n{texte}"

    # Pas de titres : regrouper les paragraphes en sections d'environ SECTION_CIBLE caractères.
    paragraphes = [p.strip() for p in texte.split("\n\n") if p.strip()]
    sections, courante = [], []
    for p in paragraphes:
        if courante and sum(len(x) for x in courante) + len(p) > SECTION_CIBLE:
            sections.append(courante)
            courante = []
        courante.append(p)
    if courante:
        sections.append(courante)
    blocs = []
    for i, sec in enumerate(sections, 1):
        premiere = re.sub(r"\s+", " ", sec[0])[:60].rstrip(" ,;:.")
        entete = premiere if len(sections) > 1 else titre
        blocs.append(f"## {entete or f'{titre} – partie {i}'}\n" + "\n".join(sec))
    return f"# {titre}\n\n" + "\n\n".join(blocs)


# --- Stockage -----------------------------------------------------------------
def ajouter(nom_fichier: str, octets: bytes, titre: str = "", matiere: str = "", classe_id: str = "") -> dict:
    titre = (titre or Path(nom_fichier).stem).strip()[:120]
    contenu = structurer(extraire_texte(nom_fichier, octets), titre)
    cours = {
        "id": uuid.uuid4().hex[:12],
        "titre": titre,
        "matiere": matiere.strip()[:60],
        "classeId": classe_id.strip()[:60],
        "contenu": contenu,
        "source": Path(nom_fichier).name[:120],
        "sections": len(re.findall(r"^#{1,3}\s", contenu, flags=re.M)),
        "caracteres": len(contenu),
        "dateModif": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    (dossier() / f"{cours['id']}.json").write_text(json.dumps(cours, ensure_ascii=False), encoding="utf-8")
    return cours


def _chemin(cours_id: str) -> Path:
    if not _ID.match(cours_id or ""):
        raise CoursInvalide("identifiant de cours invalide")
    return dossier() / f"{cours_id}.json"


def lire(cours_id: str) -> dict:
    chemin = _chemin(cours_id)
    if not chemin.exists():
        raise CoursInvalide(f"cours {cours_id} introuvable")
    return json.loads(chemin.read_text(encoding="utf-8"))


def lister() -> list[dict]:
    tous = []
    for f in sorted(dossier().glob("*.json")):
        try:
            c = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        tous.append({k: v for k, v in c.items() if k != "contenu"})
    return sorted(tous, key=lambda c: c["dateModif"], reverse=True)


def supprimer(cours_id: str) -> bool:
    chemin = _chemin(cours_id)
    if chemin.exists():
        chemin.unlink()
        return True
    return False
