# JOKKO-IA — dépôt d'orchestration

Ce dépôt rassemble les huit applications de l'équipe sans les modifier. Il permet d'utiliser chaque module, seul ou combiné aux autres, dans n'importe quel pipeline.

| Module | Responsable | Opérations |
| --- | --- | --- |
| `asr_tts_pulaar` | Morlaye Cissé | `asr`, `tts` |
| `voicebot` | Mamadou Absa Gueye | `transcrire`, `dialogue`, `vocaliser` (services publics, wolof–français) |
| `rag` | Abdoulaye Diagne Mbaye | `router`, `query`, `rediger` |
| `mil` | Amadou Dieye Sarr | `yield` |
| `sante` | Fawade Boye | `diagnose` |
| `route` | Alioune Sene | `risk`, `alerte` |
| `frugal` | Ousmane Diallo | `benchmark` |
| `firewall` | Fatou Mbengue | `inspecter` |

## Principe

```text
dépôt GitHub du membre          ce dépôt
──────────────────────          ─────────────────────────────────────────────
                                modules/<nom>/upstream   ← sous-module Git, code intact
                                adapters/<nom>/adapter.py ← traduit vers le contrat commun
                                modules.yaml             ← registre : dépôt, version, opérations
                                pipelines/*.yaml         ← enchaînements déclaratifs
```

Le contrat commun est simple : **chaque opération reçoit une enveloppe JSON et renvoie une enveloppe JSON**, dans l'un des cinq formats `requete/v1`, `transcription/v1`, `reponse/v1`, `prediction/v1`, `alerte/v1` (voir `jokko/envelope.py`). Deux opérations se branchent l'une sur l'autre dès que le format de sortie de la première est le format d'entrée de la seconde.

Chaque module peut tourner de deux façons, sans changer les pipelines :

- `local` : l'adaptateur importe le code Python du dépôt du membre ;
- `remote` : le module tourne comme service HTTP (`jokko/serveur.py`), et l'orchestrateur l'appelle.

## Démarrer

```bash
pip install -r requirements.txt

# 1. Renseigner l'URL GitHub de chaque membre dans modules.yaml, puis :
python scripts/recuperer_modules.py
git add .gitmodules modules && git commit -m "Rattache les modules"

# 2. Voir toutes les opérations disponibles
python -m jokko.cli catalogue

# 3. Exécuter un pipeline en simulation (avant de brancher le vrai code)
JOKKO_SIMULATION=1 python -m jokko.cli executer pipelines/agriculture.yaml --entree exemples/requete_pulaar.json

# 4. Tests
JOKKO_SIMULATION=1 python -m unittest discover -s tests
```

Pour cloner le dépôt avec tous les modules : `git clone --recurse-submodules <url>`.

## Brancher son module (travail de chaque membre)

1. Ouvrir `adapters/<nom>/adapter.py`.
2. Dans `setup()`, charger les modèles une seule fois depuis le code de `modules/<nom>/upstream`.
3. Remplacer chaque `self.a_brancher(...)` par l'appel à son propre code, **sans changer le format reçu ni le format renvoyé**.
4. Lancer `JOKKO_SIMULATION=0 python -m unittest discover -s tests` puis le pipeline de sa chaîne.
5. Ouvrir une demande de fusion ; le binôme relit.

Tant qu'une opération n'est pas branchée, elle le dit clairement (`NotImplementedError`), et le mode simulation (`JOKKO_SIMULATION=1`) renvoie une sortie factice au bon format, marquée `SIMULATION`.

## Réutiliser un module dans un autre pipeline

En YAML, en combinant librement les opérations du catalogue :

```yaml
nom: pulaar_vers_mil
etapes:
  - id: transcription
    utilise: asr_tts_pulaar.asr
  - id: prevision
    utilise: mil.yield
    entree: depart
```

En Python, comme une simple fonction (voir `exemples/reutiliser_un_module.py`) :

```python
from jokko import Envelope, Registry
registre = Registry()
sortie = registre.appeler("asr_tts_pulaar.asr", Envelope(schema="requete/v1", langue="fuc", payload={...}))
```

En HTTP, depuis n'importe quel langage :

```bash
JOKKO_MODULE=mil uvicorn jokko.serveur:app --port 8104
curl -X POST localhost:8104/v1/yield -H 'Content-Type: application/json' -d '{"message": {...}, "params": {}}'
```

## Écrire un pipeline

| Clé | Rôle |
| --- | --- |
| `utilise: module.operation` | l'opération à appeler |
| `id` | nom de l'étape, pour la réutiliser plus loin |
| `entree: <id>` | repartir de la sortie d'une étape nommée (`depart` = message initial) au lieu de la précédente |
| `params: {...}` | paramètres passés à l'opération |
| `si: {champ: ..., egal / dans / different: ...}` | exécuter l'étape seulement si la condition est vraie |
| `selon: <champ>` + `cas:` + `sinon:` | choisir une suite d'étapes selon la valeur d'un champ (langue, domaine…) |

`python -m jokko.cli verifier <pipeline.yaml>` contrôle qu'un pipeline n'appelle que des opérations existantes.

## Pipelines fournis

- `pipelines/assistant_vocal.yaml` : une question vocale dans l'une des trois langues, aiguillée par le RAG vers le bon domaine.
- `pipelines/services_publics.yaml`, `agriculture.yaml`, `sante.yaml`, `route.yaml` : une chaîne par domaine.
- `pipelines/reutilisation/` : exemples de modules réutilisés hors des chaînes prévues.
