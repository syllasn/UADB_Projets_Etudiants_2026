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
import re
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
    "traduction": {
        "TRADUCTION_LLM_CLE": "clé OpenRouter (facultative : meilleure traduction du pulaar ; sinon NLLB local)",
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
        return {"statut": "ok", "connexion_email": bool(rep.get("external", {}).get("email")),
                "inscriptions_ouvertes": not rep.get("disable_signup", False),
                "confirmation_auto": bool(rep.get("mailer_autoconfirm", False))}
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


_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _supabase_auth(chemin: str, corps: dict) -> tuple[int, dict]:
    """POST sur l'API d'authentification Supabase de Cissé, avec la clé publique."""
    import json
    import urllib.error
    import urllib.request
    url = os.environ.get("SUNU_MAIRIE_SUPABASE_URL", "").strip().rstrip("/")
    cle = os.environ.get("SUNU_MAIRIE_SUPABASE_ANON_KEY", "").strip()
    req = urllib.request.Request(f"{url}/auth/v1/{chemin}", data=json.dumps(corps).encode(), method="POST",
                                 headers={"apikey": cle, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}
    except Exception as e:
        return 0, {"msg": type(e).__name__}


def _message_supabase(rep: dict) -> str:
    return str(rep.get("msg") or rep.get("error_description") or rep.get("message") or rep.get("error") or "")[:200]


@app.post("/v1/diagnostic/sunu_mairie/compte")
def compte_de_test(corps: dict):
    """Crée (action « creer ») ou teste (action « tester ») le compte citoyen de test.

    Passe par l'inscription publique de l'application de Cissé : aucun droit
    particulier, aucune clé secrète. Le mot de passe n'est ni stocké ni renvoyé.
    """
    if not (os.environ.get("SUNU_MAIRIE_SUPABASE_URL") and os.environ.get("SUNU_MAIRIE_SUPABASE_ANON_KEY")):
        return JSONResponse(status_code=400, content={"erreur": {"code": "CONFIG_MANQUANTE",
                            "message": "ajouter d'abord SUNU_MAIRIE_SUPABASE_URL et SUNU_MAIRIE_SUPABASE_ANON_KEY"}})
    email = str(corps.get("email", "")).strip().lower()
    mot = str(corps.get("mot_de_passe", ""))
    action = corps.get("action", "tester")
    if not _EMAIL.match(email):
        return JSONResponse(status_code=400, content={"erreur": {"code": "EMAIL_INVALIDE", "message": "adresse e-mail invalide"}})
    if len(mot) < 8:
        return JSONResponse(status_code=400, content={"erreur": {"code": "MOT_DE_PASSE_COURT",
                            "message": "8 caractères au moins"}})

    if action == "creer":
        code, rep = _supabase_auth("signup", {"email": email, "password": mot})
        if code == 200 and rep.get("access_token"):
            return {"resultat": "cree", "message": "Compte créé et confirmé : il est utilisable tout de suite."}
        if code == 200:
            return {"resultat": "a_confirmer",
                    "message": "Compte créé. Ouvrez l'e-mail de confirmation envoyé à cette adresse, puis testez la connexion."}
        texte = _message_supabase(rep)
        if "already" in texte.lower() or "registered" in texte.lower():
            return {"resultat": "existe", "message": "Ce compte existe déjà : testez la connexion avec son mot de passe."}
        return JSONResponse(status_code=400, content={"erreur": {"code": "INSCRIPTION_REFUSEE",
                            "message": texte or f"réponse {code} de Supabase"}})

    code, rep = _supabase_auth("token?grant_type=password", {"email": email, "password": mot})
    if code == 200 and rep.get("access_token"):
        return {"resultat": "connexion_ok",
                "message": "Connexion réussie. Ajoutez SUNU_MAIRIE_EMAIL et SUNU_MAIRIE_MOT_DE_PASSE dans les secrets Codespaces."}
    texte = _message_supabase(rep)
    if "confirm" in texte.lower():
        return {"resultat": "a_confirmer", "message": "Adresse pas encore confirmée : ouvrez l'e-mail de confirmation."}
    return JSONResponse(status_code=400, content={"erreur": {"code": "CONNEXION_REFUSEE",
                        "message": texte or f"réponse {code} de Supabase"}})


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
        code = 400 if e.code in ("ENTREE_INVALIDE", "FORMAT_INATTENDU", "RIEN_ENTENDU") else 502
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
        def charger_traduction():
            try:
                registre.module("traduction").prechauffer()
            except Exception:
                pass

        threading.Thread(target=ping, daemon=True).start()
        threading.Thread(target=charger_traduction, daemon=True).start()
