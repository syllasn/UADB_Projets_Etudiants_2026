#!/usr/bin/env bash
# Lance la passerelle et la page de test sur le port 8000.
# Les modules sans secret ni modèle manquant tournent pour de vrai ;
# les autres restent en simulation tant que leur configuration n'est pas fournie.
set -euo pipefail
cd "$(dirname "$0")/.."

reels="asr_tts_pulaar"                                   # Spaces publics de Cissé : aucun secret requis
if [[ -n "${SUNU_MAIRIE_URL:-}" && ( -n "${SUNU_MAIRIE_EMAIL:-}" || -n "${SUNU_MAIRIE_JETON:-}" ) ]]; then
  reels="$reels,sunu_mairie"
fi
if [[ -n "${DDOS_DOSSIER_MODELE:-}" ]]; then
  reels="$reels,ddos"
fi
export JOKKO_MODULES_REELS="${JOKKO_MODULES_REELS:-$reels}"

echo "Modules réels : $JOKKO_MODULES_REELS (les autres en simulation)"
exec python -m uvicorn jokko.passerelle:app --host 0.0.0.0 --port 8000
