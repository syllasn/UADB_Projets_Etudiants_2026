# Protection DDoS à côté de la plateforme (module de Fatou Mbengue)

Le détecteur de Fatou Mbengue classe des **flux réseau** (31 caractéristiques
CICFlowMeter), pas des requêtes une par une. Il ne se place donc pas dans un
pipeline : il tourne sur le même serveur que la passerelle JOKKO-IA, observe
tout le trafic entrant, signale et peut bloquer les sources malveillantes.

```text
Internet ──► serveur commun ──► passerelle JOKKO-IA (port 8000) ──► modules
                 │
                 └─ capture du trafic (tshark) ──► ddos-monitor (classement, alertes, blocage)
```

## Avant de démarrer

1. **Révoquer la clé OPNsense** écrite en clair dans le dépôt public de Fatou
   Mbengue (`blocage_opnsense.py`, `backend/app/services/opnsense_service.py`)
   et en créer une nouvelle, lue depuis `.env`. Supprimer les fichiers ne
   suffit pas : la clé reste dans l'historique Git.
2. **Déposer le vrai modèle** (`model.joblib`, `scaler.joblib`, `metadata.json`)
   dans `backend/app/ml/artifacts/`. Sans lui, le service tourne avec un
   modèle de démonstration ; l'orchestrateur le signale par `modele_demo: true`.
3. **Changer les mots de passe par défaut** (`admin123`, `SECRET_KEY`, pgAdmin)
   dans le `.env` du service.

## Lancer sur le serveur commun (Linux)

```bash
cd modules/ddos/upstream
cp .env.example .env          # puis : CAPTURE_BACKEND=tshark, CAPTURE_INTERFACE=<interface publique>,
                              #        SECRET_KEY, FIRST_ADMIN_PASSWORD, POSTGRES_PASSWORD
docker compose -f docker-compose.yml -f docker-compose.capture.yml up -d --build
# blocage effectif (iptables) une fois les alertes jugées fiables :
docker compose -f docker-compose.yml -f docker-compose.capture.yml -f docker-compose.firewall.yml up -d
```

Le tableau de bord écoute sur le port 8080 : ne pas l'ouvrir vers l'extérieur
(accès par tunnel SSH ou réseau interne).

## Utilisation dans un pipeline d'analyse

Le même modèle reste réutilisable hors surveillance, par exemple pour classer
un lot de flux exporté par CICFlowMeter :

```bash
DDOS_DOSSIER_MODELE=/data/models/ddos JOKKO_SIMULATION=0 \
  python -m jokko.cli executer pipelines/reutilisation/analyse_trafic.yaml --entree exemples/flux_reseau.json
```
