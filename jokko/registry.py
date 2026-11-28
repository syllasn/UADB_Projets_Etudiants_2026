"""Registre : charge les modules déclarés dans modules.yaml."""

from __future__ import annotations

import importlib
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import yaml

from .envelope import Envelope
from .module import Module, ModuleError, Operation

RACINE = Path(__file__).resolve().parent.parent

_VAR = re.compile(r"\$\{([A-Z0-9_]+)(?::-([^}]*))?\}")


def developper(valeur: Any) -> Any:
    """Remplace ${VAR} ou ${VAR:-défaut} par la variable d'environnement (les secrets restent dans .env)."""
    if isinstance(valeur, str):
        return _VAR.sub(lambda m: os.environ.get(m.group(1), m.group(2) or ""), valeur)
    if isinstance(valeur, dict):
        return {k: developper(v) for k, v in valeur.items()}
    if isinstance(valeur, list):
        return [developper(v) for v in valeur]
    return valeur


def dossier_upstream(nom: str, decl: dict[str, Any]) -> Path:
    """Dossier du code du membre ; `depot_de` réutilise le dépôt d'un autre module."""
    return RACINE / "modules" / (decl.get("depot_de") or nom) / "upstream"


class RemoteModule(Module):
    """Appelle un module déployé comme service HTTP : POST {url}/v1/{operation}."""

    def __init__(self, nom: str, url: str, declarees: dict[str, dict[str, str]], timeout: float = 30):
        super().__init__({"url": url})
        self.nom, self.url, self.declarees, self.timeout = nom, url.rstrip("/"), declarees, timeout

    def operations(self) -> dict[str, Operation]:
        ops = {}
        for nom_op, d in self.declarees.items():
            ops[nom_op] = Operation(nom_op, d["recoit"], d["renvoie"],
                                    lambda msg, _op=nom_op, **p: self._post(_op, msg, p))
        return ops

    def _post(self, nom_op: str, msg: Envelope, params: dict[str, Any]) -> Envelope:
        corps = json.dumps({"message": msg.to_dict(), "params": params}).encode()
        req = urllib.request.Request(f"{self.url}/v1/{nom_op}", data=corps,
                                     headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as rep:
                return Envelope.from_dict(json.loads(rep.read()))
        except urllib.error.HTTPError as e:
            raise ModuleError("ERREUR_SERVICE", e.read().decode(errors="replace")[:300], self.nom, msg.request_id)
        except urllib.error.URLError as e:
            raise ModuleError("SERVICE_INJOIGNABLE", str(e.reason), self.nom, msg.request_id)


class Registry:
    def __init__(self, fichier: str | Path = RACINE / "modules.yaml", mode: str | None = None):
        self.decl: dict[str, dict[str, Any]] = yaml.safe_load(Path(fichier).read_text(encoding="utf-8"))["modules"]
        self.mode_force = mode  # "local" ou "remote" pour tout le registre
        self._instances: dict[str, Module] = {}

    def noms(self) -> list[str]:
        return list(self.decl)

    def enregistrer(self, nom: str, module: Module) -> None:
        """Remplace un module (utile pour les tests ou un module externe)."""
        self._instances[nom] = module

    def module(self, nom: str) -> Module:
        if nom in self._instances:
            return self._instances[nom]
        if nom not in self.decl:
            raise KeyError(f"Module inconnu : {nom!r}. Modules déclarés : {', '.join(self.decl)}")
        d = self.decl[nom]
        mode = self.mode_force or d.get("mode", "local")
        if mode == "remote":
            inst: Module = RemoteModule(nom, d["url"], d["operations"])
        else:
            classe = importlib.import_module(f"adapters.{nom}.adapter").Adapter
            inst = classe(developper(d.get("config", {})))
            inst.nom = nom
            inst.upstream = dossier_upstream(nom, d)
        self._instances[nom] = inst
        return inst

    def appeler(self, cible: str, msg: Envelope, **params: Any) -> Envelope:
        """cible = 'module.operation', ex. 'asr_tts_pulaar.asr'."""
        nom, _, op = cible.partition(".")
        if not op:
            raise ValueError(f"Cible {cible!r} : écrire 'module.operation'")
        return self.module(nom).appeler(op, msg, **params)

    def catalogue(self) -> list[dict[str, str]]:
        """Liste de toutes les opérations disponibles, d'après modules.yaml."""
        return [{"cible": f"{n}.{op}", "recoit": o["recoit"], "renvoie": o["renvoie"],
                 "responsable": d.get("responsable", ""), "deploiement": d.get("deploiement", "pipeline")}
                for n, d in self.decl.items() for op, o in d["operations"].items()]
