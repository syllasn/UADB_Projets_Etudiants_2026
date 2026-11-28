"""Adaptateur `ddos` — responsable : Fatou Mbengue.

Détection DDoS sur des flux réseau (31 caractéristiques CICFlowMeter, XGBoost
entraîné sur CIC-DDoS2019). Ce module tourne normalement À CÔTÉ de la
plateforme (voir deploiement/ddos-a-cote.md) ; l'opération `classer_flux`
permet en plus de l'utiliser dans un pipeline d'analyse (ex. fichier de flux).

    payload.flux : [ {"Protocol": 17, "Flow Duration": 1200, ...}, ... ]
                   (noms de colonnes CICFlowMeter ; une valeur absente vaut 0)

Le vrai modèle (model.joblib) n'est pas dans le dépôt de Fatou Mbengue :
renseigner DDOS_DOSSIER_MODELE. Sans lui, le dépôt retombe sur un modèle de
démonstration, et la sortie l'indique (`modele_demo: true`).
"""

from __future__ import annotations

from pathlib import Path

from jokko import Envelope, ModuleError, operation
from adapters._base import Adapter as _Base


class Adapter(_Base):
    nom = "ddos"

    def setup(self) -> None:
        if self.simulation:
            return
        self.chemin_upstream("backend")
        try:
            from app.ml.features import FEATURE_NAMES
            from app.services.ml import DDoSPredictor
        except ImportError as e:
            raise ModuleError("DEPENDANCE_MANQUANTE",
                              f"{e} : installer les dépendances de modules/ddos/upstream/backend", self.nom)
        dossier = self.config.get("dossier_modele") or None
        self._features = list(FEATURE_NAMES)
        self._predicteur = DDoSPredictor(Path(dossier) if dossier else None)
        if not self._predicteur.load():
            raise ModuleError("MODELE_ABSENT", "aucun modèle chargé (DDOS_DOSSIER_MODELE ?)", self.nom)

    @operation("requete/v1", "prediction/v1")
    def classer_flux(self, msg: Envelope, **params) -> Envelope:
        flux = (msg.payload or {}).get("flux")
        if not isinstance(flux, list) or not flux:
            raise ModuleError("ENTREE_INVALIDE", "payload.flux doit être une liste non vide", self.nom, msg.request_id)
        if self.simulation:
            resultats = [{"classe": "BENIGN", "confiance": 0.0, "attaque": False} for _ in flux]
            demo = True
        else:
            vecteurs = [[float(f.get(n, 0.0) or 0.0) for n in self._features] for f in flux]
            # Le prédicteur de F. Mbengue exprime la confiance en pourcentage : ramenée à [0, 1].
            resultats = [{"classe": r.label, "confiance": round(r.confidence / 100 if r.confidence > 1 else r.confidence, 4),
                          "attaque": r.is_attack}
                         for r in self._predicteur.predict_batch(vecteurs)]
            demo = bool(getattr(self._predicteur, "_metadata", {}).get("is_demo", False)) \
                or not getattr(self._predicteur, "_metadata", {})
        attaques = [r for r in resultats if r["attaque"]]
        return msg.suite("prediction/v1", {
            "domaine": "securite", "modele": "ddos-xgboost",
            "resultat": {"flux": resultats, "nb_flux": len(resultats), "nb_attaques": len(attaques)},
            "classe": "attaque" if attaques else "normal",
            "probabilites": None,
            "confiance": max((r["confiance"] for r in resultats), default=None),
            "explication": ("SIMULATION" if self.simulation else None),
            "modele_demo": demo}, source=self.nom)
