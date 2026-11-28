"""Outils communs aux adaptateurs."""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from jokko import Module, ModuleError


class Adapter(Module):
    """Base des adaptateurs.

    simulation = True  -> renvoie une sortie factice, au bon format, marquée SIMULATION.
                          Sert à tester les pipelines avant que le vrai code soit branché.
    simulation = False -> appelle le code du dépôt du membre (modules/<nom>/upstream).
    """

    upstream: Path | None = None  # renseigné par le registre

    @property
    def simulation(self) -> bool:
        """Ordre de priorité : config du module, puis JOKKO_MODULES_REELS, puis JOKKO_SIMULATION."""
        if "simulation" in self.config:
            return bool(self.config["simulation"])
        reels = {m.strip() for m in os.environ.get("JOKKO_MODULES_REELS", "").split(",") if m.strip()}
        if self.nom in reels:
            return False
        return os.environ.get("JOKKO_SIMULATION", "1") == "1"

    def a_brancher(self, quoi: str):
        raise NotImplementedError(
            f"[{self.nom}] {quoi} n'est pas encore branché au code du dépôt. "
            f"Compléter adapters/{self.nom}/adapter.py, ou lancer avec JOKKO_SIMULATION=1."
        )

    @staticmethod
    def texte_saisi(msg) -> str | None:
        """Question tapée au clavier (canal « texte ») : la transcription n'a rien à faire."""
        p = msg.payload or {}
        texte = (p.get("texte") or "").strip()
        return texte if p.get("canal") == "texte" and texte else None

    # --- Accès au code du membre -------------------------------------------------
    def chemin_upstream(self, *sous: str) -> Path:
        """Ajoute modules/<dépôt>/upstream[/sous] au chemin d'import et le renvoie."""
        if not self.upstream or not self.upstream.exists():
            raise ModuleError("DEPOT_ABSENT",
                              f"{self.upstream} introuvable : lancer `git submodule update --init`",
                              self.nom)
        chemin = self.upstream.joinpath(*sous)
        if str(chemin) not in sys.path:
            sys.path.insert(0, str(chemin))
        return chemin

    # --- HTTP minimal, sans dépendance -------------------------------------------
    def http(self, url: str, *, json_corps: Any = None, fichier: tuple[str, bytes, str] | None = None,
             champ: str = "file", entetes: dict[str, str] | None = None, delai: float = 60,
             request_id: str | None = None) -> tuple[bytes, str]:
        """POST JSON ou multipart ; renvoie (corps, content-type). Une relance sur 502/503/504."""
        entetes = dict(entetes or {})
        if fichier is not None:
            limite = uuid.uuid4().hex
            nom_fichier, contenu, type_mime = fichier
            corps = (f"--{limite}\r\nContent-Disposition: form-data; name=\"{champ}\"; "
                     f"filename=\"{nom_fichier}\"\r\nContent-Type: {type_mime}\r\n\r\n").encode() \
                + contenu + f"\r\n--{limite}--\r\n".encode()
            entetes["Content-Type"] = f"multipart/form-data; boundary={limite}"
        else:
            corps = json.dumps(json_corps).encode()
            entetes["Content-Type"] = "application/json"
        derniere: Exception | None = None
        for _ in range(2):
            req = urllib.request.Request(url, data=corps, headers=entetes, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=delai) as rep:
                    return rep.read(), rep.headers.get("Content-Type", "")
            except urllib.error.HTTPError as e:
                derniere = e
                if e.code not in (502, 503, 504):
                    detail = e.read().decode(errors="replace")[:300]
                    raise ModuleError("ERREUR_SERVICE", f"{url} -> {e.code} {detail}", self.nom, request_id)
            except (urllib.error.URLError, TimeoutError) as e:
                derniere = e
        raise ModuleError("SERVICE_INJOIGNABLE", f"{url} : {derniere}", self.nom, request_id)
