"""Passerelle web de JOKKO-IA : page de test + API des pipelines.

    uvicorn jokko.passerelle:app --port 8000

Routes :
    GET  /                         page de test (micro ou fichier WAV)
    GET  /health
    GET  /v1/catalogue             opérations disponibles
    GET  /v1/pipelines             pipelines disponibles
    POST /v1/pipelines/{nom}       exécute un pipeline sur une enveloppe JSON
    GET  /v1/cours                 cours envoyés (sans leur contenu)
    POST /v1/cours                 envoyer un cours (.md, .txt, .pdf, .docx ; 2 Mo max)
    GET  /v1/cours/{id}            un cours, avec son contenu converti
    DELETE /v1/cours/{id}          retirer un cours

Réglages (variables d'environnement) :
    JOKKO_SIMULATION=1             sorties factices par défaut
    JOKKO_MODULES_REELS=a,b        modules à faire tourner pour de vrai malgré tout
"""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from . import cours as bibliotheque

from .envelope import Envelope
from .module import ModuleError
from .pipeline import Pipeline
from .registry import RACINE, Registry

DOSSIER_PIPELINES = RACINE / "pipelines"
app = FastAPI(title="JOKKO-IA · passerelle")
registre = Registry()


def _pipelines() -> dict[str, Path]:
    return {f.stem if f.parent == DOSSIER_PIPELINES else f"{f.parent.name}/{f.stem}": f
            for f in sorted(DOSSIER_PIPELINES.rglob("*.yaml"))}


def _allege(payload: dict[str, Any]) -> dict[str, Any]:
    """Retire l'audio des étapes intermédiaires pour garder une réponse légère."""
    p = dict(payload)
    if isinstance(p.get("audio"), dict) and len(str(p["audio"].get("donnees_base64", ""))) > 200:
        p["audio"] = {**p["audio"], "donnees_base64": f"<{len(p['audio']['donnees_base64'])} caractères>"}
    return p


def _modes() -> dict[str, str]:
    modes = {}
    for nom in registre.noms():
        try:
            modes[nom] = "simulation" if registre.module(nom).simulation else "réel"
        except Exception:  # module mal configuré : on le signale sans bloquer la page
            modes[nom] = "indisponible"
    return modes


@app.get("/")
def page_de_test():
    return FileResponse(Path(__file__).parent / "statique" / "test.html")


@app.get("/health")
def health():
    return {"statut": "ok", "modules": _modes()}


# Secrets attendus par module : seule leur PRÉSENCE est renvoyée, jamais leur valeur.
SECRETS = {
    "voicebot": {
        "WAKHALOG_API_URL": "adresse du backend Wakhalog (dialogue réel)",
        "HF_TOKEN": "jeton Hugging Face (facultatif, quota des Spaces)",
    },
    "sunu_mairie": {
        "SUNU_MAIRIE_SUPABASE_URL": "adresse du projet Supabase",
        "SUNU_MAIRIE_SUPABASE_ANON_KEY": "clé publique Supabase",
        "SUNU_MAIRIE_URL": "adresse du serveur SUNU-MAIRIE",
        "SUNU_MAIRIE_EMAIL": "compte citoyen de test (e-mail)",
        "SUNU_MAIRIE_MOT_DE_PASSE": "compte citoyen de test (mot de passe)",
    },
}


def _verifier_supabase(url: str, cle: str) -> dict:
    """Supabase accepte-t-il cette adresse et cette clé ? (GET /auth/v1/settings, sans compte)"""
    import json
    import urllib.error
    import urllib.request
    req = urllib.request.Request(url.rstrip("/") + "/auth/v1/settings", headers={"apikey": cle})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            rep = json.load(r)
        return {"statut": "ok", "connexion_email": bool(rep.get("external", {}).get("email"))}
    except urllib.error.HTTPError as e:
        motif = "clé refusée" if e.code in (401, 403) else f"réponse {e.code}"
        return {"statut": "refus", "detail": motif}
    except Exception as e:  # réseau, adresse invalide
        return {"statut": "injoignable", "detail": type(e).__name__}


@app.get("/v1/diagnostic")
def diagnostic():
    """État de la configuration, sans aucune valeur secrète."""
    resultat = {}
    for module, attendus in SECRETS.items():
        presents = {nom: bool(os.environ.get(nom, "").strip()) for nom in attendus}
        bloc = {"secrets": [{"nom": n, "role": r, "present": presents[n]} for n, r in attendus.items()],
                "mode": _modes().get(module)}
        if module == "sunu_mairie" and presents["SUNU_MAIRIE_SUPABASE_URL"] and presents["SUNU_MAIRIE_SUPABASE_ANON_KEY"]:
            bloc["supabase"] = _verifier_supabase(os.environ["SUNU_MAIRIE_SUPABASE_URL"].strip(),
                                                  os.environ["SUNU_MAIRIE_SUPABASE_ANON_KEY"].strip())
        manquants = [r for n, r in attendus.items() if not presents[n]]
        bloc["manque"] = manquants
        resultat[module] = bloc
    return resultat


@app.get("/v1/catalogue")
def catalogue():
    return registre.catalogue()


@app.get("/v1/pipelines")
def pipelines():
    return [{"nom": n, "a_cote": Pipeline.depuis_fichier(f, registre).autoriser_a_cote} for n, f in _pipelines().items()]


@app.get("/v1/cours")
def cours_liste():
    return bibliotheque.lister()


@app.post("/v1/cours")
async def cours_envoyer(fichier: UploadFile = File(...), titre: str = Form(""), matiere: str = Form(""),
                        classe_id: str = Form("")):
    octets = await fichier.read(bibliotheque.TAILLE_MAX + 1)
    try:
        c = bibliotheque.ajouter(fichier.filename or "cours.txt", octets, titre, matiere, classe_id)
    except bibliotheque.CoursInvalide as e:
        return JSONResponse(status_code=400, content={"erreur": {"code": "COURS_INVALIDE", "message": str(e)}})
    return {k: v for k, v in c.items() if k != "contenu"} | {"apercu": c["contenu"][:600]}


@app.get("/v1/cours/{cours_id}")
def cours_lire(cours_id: str):
    try:
        return bibliotheque.lire(cours_id)
    except bibliotheque.CoursInvalide as e:
        return JSONResponse(status_code=404, content={"erreur": {"code": "COURS_INTROUVABLE", "message": str(e)}})


@app.delete("/v1/cours/{cours_id}")
def cours_supprimer(cours_id: str):
    try:
        return {"supprime": bibliotheque.supprimer(cours_id)}
    except bibliotheque.CoursInvalide as e:
        return JSONResponse(status_code=400, content={"erreur": {"code": "COURS_INVALIDE", "message": str(e)}})


@app.post("/v1/pipelines/{nom:path}")
def executer(nom: str, corps: dict):
    fichier = _pipelines().get(nom)
    if not fichier:
        return JSONResponse(status_code=404, content={"erreur": {"code": "PIPELINE_INCONNU", "message": nom}})
    try:
        msg = Envelope.from_dict(corps)
    except (TypeError, ValueError, KeyError) as e:
        return JSONResponse(status_code=400, content={"erreur": {"code": "ENTREE_INVALIDE", "message": str(e)}})
    pipe = Pipeline.depuis_fichier(fichier, registre)
    debut = time.perf_counter()
    try:
        final, sorties = pipe.executer(msg)
    except ModuleError as e:
        code = 400 if e.code in ("ENTREE_INVALIDE", "FORMAT_INATTENDU") else 502
        return JSONResponse(status_code=code, content=e.to_dict())
    except NotImplementedError as e:
        return JSONResponse(status_code=501, content={"erreur": {"code": "NON_BRANCHE", "message": str(e)}})
    return {
        "pipeline": nom,
        "duree_ms": round((time.perf_counter() - debut) * 1000),
        "trace": final.trace,
        "modes": _modes(),
        "etapes": {k: {"schema": v.schema, "source": v.source, "payload": _allege(v.payload)}
                   for k, v in sorties.items() if k != "depart"},
        "final": final.to_dict(),
    }


if os.environ.get("JOKKO_PRECHAUFFER") == "1":
    @app.on_event("startup")
    def prechauffer():
        """Réveille les Spaces endormis pour que la première requête ne paie pas les 55 s."""
        import threading
        import urllib.request

        def ping():
            for cle in ("asr_url", "tts_url"):
                url = registre.module("asr_tts_pulaar").config.get(cle)
                if url:
                    try:
                        urllib.request.urlopen(url, timeout=120).read(64)
                    except Exception:
                        pass
        threading.Thread(target=ping, daemon=True).start()
