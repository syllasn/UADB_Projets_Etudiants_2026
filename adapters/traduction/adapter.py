"""Adaptateur `traduction` — module de l'orchestrateur (équipe d'intégration).

Aucun dépôt d'étudiant n'expose de traduction vers le français : Morlaye Cissé
traduit seulement français -> pulaar (Gemini via OpenRouter), et Wakhalog répond
directement sans traduire. Ce module comble le trou pour que la sortie de
n'importe quelle reconnaissance vocale (Cissé en pulaar, Gueye en wolof)
puisse être lue en français par un agent, un médecin, un enseignant…

Deux moteurs, choisis par `moteur` (TRADUCTION_MOTEUR) :

  nllb  NLLB-200 de Meta, exécuté sur la machine (transformers, CPU ou GPU).
        Gratuit et hors ligne. Bon en wolof ; en pulaar il n'existe que le
        peul du Nigeria (fuv_Latn) : traduction approximative, signalée.
        Licence du modèle de base : CC-BY-NC 4.0 (recherche, pas d'usage commercial).
  llm   Un grand modèle via une API compatible OpenAI (OpenRouter par défaut,
        google/gemini-2.5-flash : celui que Cissé utilise déjà pour le pulaar).
        Meilleur en pulaar, mais payant et en ligne : la clé va dans les
        secrets Codespaces (TRADUCTION_LLM_CLE), jamais dans le dépôt.
  auto  (défaut) llm si une clé est configurée, sinon nllb.

    params : vers=fra|wol|fuc (défaut fra), moteur=auto|nllb|llm
"""

from __future__ import annotations

import json
import re
import threading

from jokko import Envelope, ModuleError, operation
from adapters._base import Adapter as _Base

NOMS = {"wol": "wolof", "fuc": "pulaar (peul du Sénégal, Fuuta Tooro)", "fra": "français"}
CODES_NLLB = {"wol": "wol_Latn", "fuc": "fuv_Latn", "fra": "fra_Latn"}
APPROXIMATIF_NLLB = {"fuc"}   # NLLB ne connaît pas le pulaar du Sénégal

CONSIGNE_LLM = (
    "Tu es traducteur professionnel au Sénégal. Traduis fidèlement le texte du {source} "
    "vers le {cible}. Le texte vient d'une reconnaissance vocale : il peut manquer de "
    "ponctuation ou contenir des mots mal reconnus ; garde le sens, n'ajoute rien, ne "
    "réponds pas à la question posée. Renvoie uniquement la traduction, sans guillemets "
    "ni commentaire."
)

_modeles_nllb: dict[str, tuple] = {}
_verrou = threading.Lock()


def charger_nllb(nom_modele: str):
    """Charge (une seule fois par processus) le modèle NLLB et son tokenizer."""
    with _verrou:
        if nom_modele not in _modeles_nllb:
            try:
                from transformers import AutoModelForSeq2SeqLM, AutoTokenizer
            except ImportError as e:
                raise ModuleError("DEPENDANCE_MANQUANTE",
                                  "pip install -r requirements-traduction.txt", "traduction") from e
            tok = AutoTokenizer.from_pretrained(nom_modele)
            modele = AutoModelForSeq2SeqLM.from_pretrained(nom_modele)
            modele.eval()
            _modeles_nllb[nom_modele] = (tok, modele)
        return _modeles_nllb[nom_modele]


def decouper(texte: str, longueur_max: int = 400) -> list[str]:
    """Coupe en phrases (NLLB traduit mal les longs passages), en regroupant les très courtes."""
    phrases = [p.strip() for p in re.split(r"(?<=[.!?;])\s+|\n+", texte) if p.strip()]
    morceaux, courant = [], ""
    for p in phrases:
        if courant and len(courant) + len(p) + 1 > longueur_max:
            morceaux.append(courant)
            courant = p
        else:
            courant = f"{courant} {p}".strip()
    if courant:
        morceaux.append(courant)
    return morceaux or [texte.strip()]


class Adapter(_Base):
    nom = "traduction"

    # --- choix du moteur -----------------------------------------------------------
    def _moteur(self, params) -> str:
        moteur = (params.get("moteur") or self.config.get("moteur") or "auto").strip().lower()
        if moteur == "auto":
            return "llm" if (self.config.get("llm_cle") or "").strip() else "nllb"
        if moteur not in ("nllb", "llm"):
            raise ModuleError("ENTREE_INVALIDE", f"moteur inconnu : {moteur} (nllb, llm ou auto)", self.nom)
        return moteur

    def prechauffer(self) -> None:
        """Télécharge et charge NLLB à l'avance (≈ 2,5 Go la première fois)."""
        if not self.simulation and self._moteur({}) == "nllb":
            charger_nllb(self.config.get("nllb_modele") or "facebook/nllb-200-distilled-600M")

    # --- moteurs ---------------------------------------------------------------------
    def _nllb(self, texte: str, source: str, cible: str) -> tuple[str, str]:
        import torch

        nom_modele = self.config.get("nllb_modele") or "facebook/nllb-200-distilled-600M"
        tok, modele = charger_nllb(nom_modele)
        tok.src_lang = CODES_NLLB[source]
        sorties = []
        for morceau in decouper(texte):
            entree = tok(morceau, return_tensors="pt", truncation=True, max_length=512)
            with torch.no_grad():
                ids = modele.generate(
                    **entree,
                    forced_bos_token_id=tok.convert_tokens_to_ids(CODES_NLLB[cible]),
                    num_beams=4,
                    max_new_tokens=int(16 + 1.5 * entree["input_ids"].shape[1]),
                )
            sorties.append(tok.batch_decode(ids, skip_special_tokens=True)[0].strip())
        return " ".join(sorties), nom_modele

    def _llm(self, texte: str, source: str, cible: str, request_id: str | None) -> tuple[str, str]:
        cle = (self.config.get("llm_cle") or "").strip()
        if not cle:
            raise ModuleError("CONFIG_MANQUANTE", "TRADUCTION_LLM_CLE absente (secret Codespaces)",
                              self.nom, request_id)
        url = (self.config.get("llm_url") or "https://openrouter.ai/api/v1").rstrip("/")
        modele = self.config.get("llm_modele") or "google/gemini-2.5-flash"
        corps, _ = self.http(
            f"{url}/chat/completions",
            json_corps={
                "model": modele,
                "temperature": 0,
                "messages": [
                    {"role": "system", "content": CONSIGNE_LLM.format(source=NOMS[source], cible=NOMS[cible])},
                    {"role": "user", "content": texte},
                ],
            },
            entetes={"Authorization": f"Bearer {cle}"},
            delai=float(self.config.get("delai_s", 60)),
            request_id=request_id,
        )
        try:
            traduit = json.loads(corps)["choices"][0]["message"]["content"].strip()
        except (ValueError, KeyError, IndexError, TypeError) as e:
            raise ModuleError("ERREUR_SERVICE", f"réponse inattendue du modèle : {corps[:200]!r}",
                              self.nom, request_id) from e
        return traduit.strip('"« »'), modele

    # --- opération ---------------------------------------------------------------------
    @operation("transcription/v1", "reponse/v1")
    def traduire(self, msg: Envelope, **params) -> Envelope:
        p = msg.payload or {}
        texte = (p.get("texte") or "").strip()
        source = p.get("langue_detectee") or msg.langue
        cible = params.get("vers", "fra")
        for code in (source, cible):
            if code not in NOMS:
                raise ModuleError("ENTREE_INVALIDE", f"langue non prise en charge : {code}", self.nom, msg.request_id)
        if not texte:
            raise ModuleError("ENTREE_INVALIDE", "rien à traduire : payload.texte est vide", self.nom, msg.request_id)

        avertissements = []
        if source == cible:
            traduit, moteur, modele = texte, "aucun", None
        elif self.simulation:
            traduit, moteur, modele = f"[SIMULATION] traduction en {NOMS[cible]} de : {texte}", "simulation", None
        else:
            moteur = self._moteur(params)
            if moteur == "llm":
                traduit, modele = self._llm(texte, source, cible, msg.request_id)
            else:
                traduit, modele = self._nllb(texte, source, cible)
                if {source, cible} & APPROXIMATIF_NLLB:
                    avertissements.append({
                        "code": "TRADUCTION_APPROXIMATIVE",
                        "message": "NLLB ne connaît que le peul du Nigeria : sens général seulement, "
                                   "à faire relire par un locuteur pulaar.",
                    })

        payload = {
            "texte": traduit,
            "texte_source": texte,
            "langue_source": source,
            "langue_cible": cible,
            "moteur": moteur,
            "modele": modele,
        }
        if avertissements:
            payload["avertissements"] = avertissements
        return msg.suite("reponse/v1", payload, source=self.nom, langue=cible)
