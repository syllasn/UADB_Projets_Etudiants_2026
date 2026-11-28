"""Ligne de commande.

    python -m jokko.cli catalogue
    python -m jokko.cli verifier pipelines/agriculture.yaml
    python -m jokko.cli executer pipelines/agriculture.yaml --entree exemples/requete_pulaar.json [--remote]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .envelope import Envelope
from .module import ModuleError
from .pipeline import Pipeline
from .registry import Registry


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="jokko")
    sp = p.add_subparsers(dest="cmd", required=True)
    sp.add_parser("catalogue", help="lister toutes les opérations disponibles")
    v = sp.add_parser("verifier", help="vérifier un pipeline sans l'exécuter")
    v.add_argument("pipeline")
    x = sp.add_parser("executer", help="exécuter un pipeline sur un message JSON")
    x.add_argument("pipeline")
    x.add_argument("--entree", required=True)
    x.add_argument("--remote", action="store_true", help="appeler les services HTTP au lieu du code local")
    a = p.parse_args(argv)

    registre = Registry(mode="remote" if getattr(a, "remote", False) else None)

    if a.cmd == "catalogue":
        for c in registre.catalogue():
            note = "  [à côté de la plateforme]" if c["deploiement"] == "a_cote" else ""
            print(f"{c['cible']:<28} {c['recoit']:<18} -> {c['renvoie']:<18} {c['responsable']}{note}")
        return 0

    pipe = Pipeline.depuis_fichier(a.pipeline, registre)
    problemes = pipe.verifier()
    if a.cmd == "verifier":
        print("OK" if not problemes else "\n".join(problemes))
        return 0 if not problemes else 1
    if problemes:
        print("\n".join(problemes), file=sys.stderr)
        return 1

    msg = Envelope.from_dict(json.loads(Path(a.entree).read_text(encoding="utf-8")))
    try:
        final, _ = pipe.executer(msg)
    except ModuleError as e:
        print(json.dumps(e.to_dict(), ensure_ascii=False, indent=2), file=sys.stderr)
        return 2
    print(json.dumps(final.to_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
