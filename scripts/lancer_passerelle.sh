#!/usr/bin/env bash
# Lance la passerelle et la page de test sur le port 8000.
# Les modules sans secret ni modèle manquant tournent pour de vrai ;
# les autres restent en simulation tant que leur configuration n'est pas fournie.
set -euo pipefail
cd "$(dirname "$0")/.."

reels="asr_tts_pulaar,voicebot"                          # Spaces publics de Cissé et de Gueye : aucun secret requis
if [[ -n "${SUNU_MAIRIE_URL:-}" && ( -n "${SUNU_MAIRIE_EMAIL:-}" || -n "${SUNU_MAIRIE_JETON:-}" ) ]]; then
  reels="$reels,sunu_mairie"
fi
# Modèle DDoS de Fatou Mbengue : extrait et vérifié depuis son dépôt si aucun dossier n'est fourni
if [[ -z "${DDOS_DOSSIER_MODELE:-}" && -f modules/ddos/upstream/artefacts_ddos.zip ]]; then
  if DDOS_DOSSIER_MODELE="$(python scripts/preparer_modele_ddos.py)"; then
    export DDOS_DOSSIER_MODELE
  else
    unset DDOS_DOSSIER_MODELE
    echo "Modèle DDoS non préparé : le module reste en simulation." >&2
  fi
fi
if [[ -n "${DDOS_DOSSIER_MODELE:-}" ]] && python -c "import xgboost, sklearn" 2>/dev/null; then
  reels="$reels,ddos"
fi
# Chatbot éducatif d'Ousmane Diallo : modèle GGUF téléchargé depuis son dépôt Hugging Face
if [[ -z "${EDUCATION_MODELE_GGUF:-}" ]] && python -c "import llama_cpp" 2>/dev/null; then
  if EDUCATION_MODELE_GGUF="$(python scripts/preparer_modele_education.py)"; then
    export EDUCATION_MODELE_GGUF
  else
    unset EDUCATION_MODELE_GGUF
    echo "Modèle éducatif non téléchargé : le module reste en simulation." >&2
  fi
fi
if [[ -n "${EDUCATION_MODELE_GGUF:-}" ]] && python -c "import llama_cpp" 2>/dev/null; then
  reels="$reels,education"
fi

# Traduction vers le français : moteur LLM si une clé est fournie, sinon NLLB local
if [[ -n "${TRADUCTION_LLM_CLE:-}" ]]; then
  reels="$reels,traduction"
else
  if ! python -c "import transformers, torch, sentencepiece" 2>/dev/null; then
    echo "Installation du moteur de traduction NLLB (une seule fois, ~1 min)…" >&2
    pip install -q -r requirements-traduction.txt >&2 || echo "Installation NLLB échouée : traduction en simulation." >&2
  fi
  if python -c "import transformers, torch, sentencepiece" 2>/dev/null; then
    reels="$reels,traduction"
  fi
fi

export JOKKO_MODULES_REELS="${JOKKO_MODULES_REELS:-$reels}"

echo "Modules réels : $JOKKO_MODULES_REELS (les autres en simulation)"
exec python -m uvicorn jokko.passerelle:app --host 0.0.0.0 --port 8000
