# JOKKO-IA — dépôt d'orchestration

Ce dépôt rassemble les huit applications de l'équipe sans les modifier. Il permet d'utiliser chaque module, seul ou combiné aux autres, dans n'importe quel pipeline.

| Module | Responsable | Opérations | État |
| --- | --- | --- | --- |
| `asr_tts_pulaar` | Morlaye Cissé | `asr`, `tts` | **Branché** sur ses Spaces Hugging Face |
| `sunu_mairie` | Morlaye Cissé | `informer` (état civil en pulaar) | **Branché** sur son serveur (mode information) |
| `voicebot` | Mamadou Absa Gueye | `transcrire`, `dialogue`, `vocaliser` (Wakhalog, services publics wolof–français) | **Branché** : voix wolof réelle (Spaces) ; dialogue réel si `WAKHALOG_API_URL` |
| `rag` | Abdoulaye Diagne Mbaye | `router`, `query`, `rediger` | Dépôt attendu |
| `mil` | Amadou Dieye Sarr | `yield` | Dépôt attendu |
| `sante` | Fawade Boye | `diagnose` | Dépôt attendu |
| `route` | Alioune Sene | `risk`, `alerte` | Dépôt attendu |
| `education` | Ousmane Diallo | `repondre` (chatbot CE1, cours + modèle GGUF affiné) | **Branché** ; logique transposée et testée, modèle à valider en Codespaces |
| `frugal` | Ousmane Diallo | `benchmark` (exactitude, latence, tokens/s, mémoire d'un modèle GGUF) | **Branché** |
| `ddos` | Fatou Mbengue | `classer_flux` ; tourne **à côté** de la plateforme | **Branché**, vrai modèle XGBoost (93,3 %) |

Les modules « dépôt attendu » répondent en mode simulation (`JOKKO_SIMULATION=1`).

## Tester dans le navigateur

[![Ouvrir dans GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/syllasn/UADB_Projets_Etudiants_2026)

Le lien ouvre un environnement complet : les dépendances s'installent, la passerelle
démarre et la **page de test** s'ouvre (port 8000). On y enregistre une question au
micro, on choisit la chaîne et la langue, et on voit chaque module traversé avant
d'entendre la réponse.

- La voix pulaar de Cissé tourne pour de vrai (Spaces publics, aucun secret requis).
- SUNU-MAIRIE devient réel si ces secrets Codespaces sont définis
  (GitHub → Settings → Codespaces → Secrets, dépôt `UADB_Projets_Etudiants_2026`) :
  `SUNU_MAIRIE_URL`, `SUNU_MAIRIE_SUPABASE_URL`, `SUNU_MAIRIE_SUPABASE_ANON_KEY`,
  `SUNU_MAIRIE_EMAIL`, `SUNU_MAIRIE_MOT_DE_PASSE` (compte citoyen de test).
- Le modèle DDoS de Fatou Mbengue est réel : il est extrait de son dépôt et vérifié
  au lancement (`scripts/preparer_modele_ddos.py`).
- Les autres modules restent en simulation tant que leur dépôt n'est pas branché ;
  la page affiche l'état de chacun.
- L'adresse de la page est privée par défaut : seul le compte GitHub qui a lancé
  l'environnement peut l'ouvrir.

En local : `bash scripts/lancer_passerelle.sh`, puis http://localhost:8000.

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

- `local` : l'adaptateur s'exécute dans l'orchestrateur (il importe le code du membre ou appelle son service) ;
- `remote` : le module tourne comme service HTTP (`jokko/serveur.py`), et l'orchestrateur l'appelle.

## Démarrer

```bash
git clone --recurse-submodules https://github.com/syllasn/UADB_Projets_Etudiants_2026.git
pip install -r requirements.txt
cp .env.example .env    # puis renseigner les adresses et jetons (jamais commités)

# 1. Pour un nouveau membre : renseigner son URL GitHub dans modules.yaml, puis :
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

## Voicebot wolof de Gueye (Wakhalog)

- `voicebot.transcrire` : son Space `Magdji08/wakhalog-asr-wolof` (Whisper large-v2 + LoRA Whosper).
- `voicebot.vocaliser` : son Space `Magdji08/wakhalog-tts-wolof` (Oolel-Voices, voix wolof).
- `voicebot.dialogue` : son chat public `POST /api/chat/public` (sans compte), si `WAKHALOG_API_URL` est défini.

Les Spaces sont publics : la voix wolof marche sans secret. Leur quota GPU est limité
(quelques minutes par jour) ; `HF_TOKEN` le fait compter sur un compte Hugging Face.
La voix est wolof : une réponse en français est lue avec la voix wolof.

## Voix en wolof ou en pulaar vers texte français

Pipeline `voix_vers_francais` : la voix passe par la reconnaissance vocale de
Cissé (pulaar) ou de Gueye (wolof), puis par le module `traduction` de
l'orchestrateur. La page affiche le texte entendu, puis sa traduction française.

| Moteur | Quand | Qualité |
|---|---|---|
| `nllb` (NLLB-200 600M, sur la machine) | par défaut, sans clé | correct en wolof ; approximatif en pulaar (signalé) |
| `llm` (Gemini 2.5 Flash via OpenRouter) | si le secret `TRADUCTION_LLM_CLE` existe | meilleur en pulaar ; payant, en ligne |

NLLB pèse environ 2,5 Go : il est téléchargé au premier lancement, en arrière-plan.
Licence du modèle : CC-BY-NC 4.0 (recherche, pas d'usage commercial).
L'opération `traduction.traduire` accepte `vers: wol` ou `vers: fuc` pour l'autre sens.

## Chaîne services publics : deux branches

```text
langue = pulaar           ─► asr_tts_pulaar.asr ─► sunu_mairie.informer ─► asr_tts_pulaar.tts   (Cissé)
langue = wolof / français ─► voicebot.dialogue ─► voicebot.vocaliser                            (Gueye)
```

Les Spaces de Cissé s'endorment après inactivité (premier appel mesuré à 55 s) :
le délai d'attente est réglé à 180 s dans `modules.yaml`.

## Chaîne éducation

```text
voicebot.transcrire ─► education.repondre ─► voicebot.vocaliser
```

Le chatbot CE1 d'Ousmane Diallo tourne sur le téléphone via llama.cpp. L'orchestrateur
exécute le **même modèle GGUF** avec llama-cpp-python et les mêmes réglages (contexte 512,
décodage glouton, 80 tokens), et la même logique avant/après le modèle, transposée de son
Dart dans `adapters/education/logique.py`. Le modèle répond en français.
`scripts/preparer_modele_education.py` télécharge le modèle depuis son dépôt Hugging Face
et vérifie son empreinte SHA-256 si `EDUCATION_MODELE_SHA256` est défini.

## Envoyer un cours (chaîne éducation)

Sur la page de test, section « Cours de la chaîne éducation » : un enseignant envoie un
cours (.md, .txt, .pdf, .docx ; 2 Mo max), le choisit, puis pose ses questions. Le cours
est converti en Markdown découpé en sections titrées, le format que la recherche d'Ousmane
Diallo sait exploiter (mêmes champs que son modèle `Cours` : titre, matière, contenu, classe).

- **Utiliser ce cours seul** : le chatbot ne répond qu'à partir du cours envoyé.
- **L'ajouter au cours de Diallo** : les deux sont interrogés ensemble.

API : `GET/POST /v1/cours`, `GET/DELETE /v1/cours/{id}` ; dans une requête,
`"options": {"cours_id": "...", "cours_mode": "remplacer" | "ajouter"}`, transmis à toute la chaîne.
Stockage : `JOKKO_DOSSIER_COURS` (défaut `.jokko/cours`, hors Git). Dans Codespaces, les cours
disparaissent avec l'environnement.

Limite constatée : la chaîne de Diallo ne transmet au modèle que **250 caractères** du cours.
En mode « ajouter », une section du cours envoyé peut être évincée par des sections voisines du
cours d'origine. `python -m evaluation.education --cours fichier.md` mesure l'effet d'un cours.

## Évaluation et mesure frugale

```bash
python -m evaluation.education                                   # recherche seule, sans modèle
python -m evaluation.education --modele .jokko/modeles/education/<fichier>.gguf
python -m evaluation.education --modele a.gguf --modele b.gguf   # comparer deux modèles
```

Les 60 questions des QCM CE1 d'Ousmane Diallo passent dans la chaîne éducation, avec les
réglages de son application. Le rapport (`evaluation/resultats/*.md` et `.csv`) donne :
l'alignement entre QCM et cours, la qualité de la recherche, puis pour chaque modèle
l'exactitude, la latence médiane et p90, les tokens/s, la mémoire et le temps de chargement.
La même mesure est disponible comme opération réutilisable : `frugal.benchmark`.

Constat au 28/11/2026 (commit 79bdd90 de son dépôt) : la bonne réponse n'est présente,
telle quelle, dans le cours que pour 65 % des questions de ses QCM ; quand elle l'est, la
recherche transmet le bon passage dans 74 % des cas.

## Tests automatiques

À chaque demande de fusion, GitHub lance les tests, vérifie les pipelines et publie
l'évaluation de la recherche dans le résumé de l'exécution (onglet Actions).

## Protection DDoS

Le module de Fatou Mbengue analyse des flux réseau : il tourne à côté de la plateforme
et surveille tout le trafic entrant, au lieu d'être une étape de pipeline.
Voir `deploiement/ddos-a-cote.md` (y compris les trois actions à faire avant mise en service).

## Pipelines fournis

- `pipelines/assistant_vocal.yaml` : une question vocale dans l'une des trois langues, aiguillée par le RAG vers le bon domaine.
- `pipelines/services_publics.yaml`, `agriculture.yaml`, `sante.yaml`, `route.yaml` : une chaîne par domaine.
- `pipelines/reutilisation/` : modules réutilisés hors des chaînes prévues
  (`pulaar_vers_mil`, `voix_pulaar_aller_retour`, `analyse_trafic`).

## Tests

```bash
python -m unittest discover -s tests
```

`tests/test_contrats_reels.py` vérifie les vrais adaptateurs de Cissé contre de faux
serveurs locaux qui reproduisent exactement le contrat de ses Spaces et de son serveur :
aucun réseau n'est nécessaire.
