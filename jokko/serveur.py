"""Expose n'importe quel module comme service HTTP, sans code supplémentaire.

    JOKKO_MODULE=mil uvicorn jokko.serveur:app --port 8104

Routes : GET /health · GET /v1/operations · POST /v1/{operation}
Corps de POST : {"message": <enveloppe>, "params": {...}}  -> renvoie l'enveloppe de sortie.
C'est ce que RemoteModule appelle quand un module est en mode `remote`.
"""

from __future__ import annotations

import os

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse

from .envelope import Envelope
from .module import ModuleError
from .registry import Registry

NOM = os.environ.get("JOKKO_MODULE", "")
registre = Registry(mode="local")
app = FastAPI(title=f"JOKKO-IA · {NOM or 'module'}")


def _module():
    if not NOM:
        raise HTTPException(500, "Variable JOKKO_MODULE non définie")
    return registre.module(NOM)


@app.get("/health")
def health():
    return {"module": NOM, "statut": "ok"}


@app.get("/v1/operations")
def operations():
    return {n: {"recoit": o.recoit, "renvoie": o.renvoie} for n, o in _module().operations().items()}


@app.post("/v1/{operation}")
def appeler(operation: str, corps: dict):
    try:
        msg = Envelope.from_dict(corps["message"])
    except (KeyError, TypeError, ValueError) as e:
        return JSONResponse(status_code=400, content={"erreur": {"code": "ENTREE_INVALIDE", "message": str(e), "service": NOM}})
    try:
        return _module().appeler(operation, msg, **corps.get("params", {})).to_dict()
    except ModuleError as e:
        code = 404 if e.code == "OPERATION_INCONNUE" else 400 if e.code == "FORMAT_INATTENDU" else 500
        return JSONResponse(status_code=code, content=e.to_dict())
    except NotImplementedError as e:
        return JSONResponse(status_code=501, content={"erreur": {"code": "NON_BRANCHE", "message": str(e), "service": NOM}})
