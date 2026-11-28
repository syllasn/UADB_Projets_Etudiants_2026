"""Rattache chaque dépôt déclaré dans modules.yaml comme sous-module Git.

    python scripts/recuperer_modules.py            # ajoute les sous-modules manquants
    python scripts/recuperer_modules.py --maj      # met aussi à jour ceux déjà présents

Chaque dépôt arrive dans modules/<nom>/upstream, épinglé sur la référence `ref`.
Les dépôts sans URL sont signalés et ignorés.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import yaml

RACINE = Path(__file__).resolve().parent.parent


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=RACINE, text=True, capture_output=True)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--maj", action="store_true", help="mettre à jour les sous-modules déjà présents")
    a = p.parse_args()

    modules = yaml.safe_load((RACINE / "modules.yaml").read_text(encoding="utf-8"))["modules"]
    erreurs = 0
    for nom, d in modules.items():
        if d.get("depot_de"):
            print(f"= {nom:<16} utilise le dépôt de {d['depot_de']}")
            continue
        url, ref = d.get("repo", "").strip(), d.get("ref", "main")
        chemin = f"modules/{nom}/upstream"
        if not url:
            print(f"- {nom:<16} URL manquante dans modules.yaml ({d.get('responsable', '')})")
            continue
        if (RACINE / chemin / ".git").exists():
            if a.maj:
                r = git("-C", chemin, "fetch", "--tags", "origin")
                r = r if r.returncode else git("-C", chemin, "checkout", ref)
                r = r if r.returncode else git("-C", chemin, "pull", "--ff-only", "origin", ref)
                print(f"{'x' if r.returncode else '+'} {nom:<16} mis à jour sur {ref}" + (f" : {r.stderr.strip()}" if r.returncode else ""))
                erreurs += bool(r.returncode)
            else:
                print(f"= {nom:<16} déjà présent")
            continue
        r = git("submodule", "add", "--force", url, chemin)
        if r.returncode == 0:
            r = git("-C", chemin, "checkout", ref)
        if r.returncode:
            print(f"x {nom:<16} {r.stderr.strip()}")
            erreurs += 1
        else:
            print(f"+ {nom:<16} ajouté depuis {url} ({ref})")
    print("\nPensez à valider : git add .gitmodules modules && git commit -m 'Rattache les modules'")
    return 1 if erreurs else 0


if __name__ == "__main__":
    sys.exit(main())
