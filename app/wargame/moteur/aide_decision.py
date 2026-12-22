"""Moteur d'aide à la décision (cœur SIAD).

Deux services, tous deux SANS effet de bord sur la partie (aucune stat modifiée, aucun tirage
aléatoire consommé) — ce sont des analyses « What-If » destinées au commandant :

- `evaluer_options_deplacement` : compare deux courses d'action de mouvement
    * Option Alpha (directe / rapide)    : A* standard (alpha = 0.0) ;
    * Option Bravo (sécurisée / relief)  : A* Risk-Aware (alpha = 2.5) ;
  chacune est notée par un Score d'Opportunité Décisionnelle multicritère pondéré par AHP
  (Analytic Hierarchy Process, Saaty) et le système désigne l'option recommandée.

- `evaluer_prediction_combat` : prédit l'issue d'un engagement (rapport de forces R prévisionnel,
  probabilité de succès, fourchettes de pertes, risque sur les sous-systèmes, recommandation).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from wargame.moteur import combat
from wargame.moteur.deplacement import Graphe
from wargame.moteur.unites import SEUIL_PANNE

ALPHA_RAPIDE = 0.0
ALPHA_SECURISE = 2.5
# Constante de saturation de l'exposition : une somme de menace de K donne ≈ 63 % d'exposition.
K_EXPOSITION = 50.0
# Tolérance d'équivalence entre deux options (points de Score d'Opportunité, échelle 0–100). Justification : le
# score agrège des grandeurs elles-mêmes arrondies (exposition au dixième d'une estimation heuristique, carburant au
# dixième de %) et s'affiche à l'unité ; un écart inférieur à 1 point n'est ni lisible ni opérationnellement
# significatif. Ce n'est PAS un paramètre AHP : poids, critères et scores ne sont pas modifiés.
TOLERANCE_SCORE = 1.0
LIBELLES_CRITERES = {"securite": "sécurité (exposition à la menace perçue)", "rapidite": "rapidité (coût en PM)",
                     "economie": "économie (carburant)"}

# ---------------------------------------------------------------- AHP (Saaty)
# Critères du choix d'itinéraire, du plus au moins important pour un commandant en zone de contact.
CRITERES = ("securite", "rapidite", "economie")
# Matrice de comparaison par paires (échelle de Saaty 1–9) : sécurité ≻ rapidité ≻ économie.
MATRICE_AHP = (
    (1.0, 3.0, 5.0),
    (1 / 3, 1.0, 2.0),
    (1 / 5, 1 / 2, 1.0),
)
_INDICE_ALEATOIRE = {1: 0.0, 2: 0.0, 3: 0.58, 4: 0.90, 5: 1.12}


def poids_ahp(matrice=MATRICE_AHP) -> tuple[dict[str, float], float]:
    """Vecteur de priorité (moyenne géométrique des lignes) et ratio de cohérence CR de Saaty.
    CR < 0.10 : jugements acceptablement cohérents."""
    n = len(matrice)
    geo = [math.prod(ligne) ** (1 / n) for ligne in matrice]
    s = sum(geo)
    w = [g / s for g in geo]
    lambda_max = sum(sum(matrice[i][j] * w[j] for j in range(n)) / w[i] for i in range(n)) / n
    ci = (lambda_max - n) / (n - 1) if n > 1 else 0.0
    ri = _INDICE_ALEATOIRE.get(n, 1.12)
    cr = ci / ri if ri else 0.0
    return dict(zip(CRITERES, (round(x, 4) for x in w))), round(cr, 4)


# ---------------------------------------------------------------- déplacement
@dataclass
class OptionDeplacement:
    code: str                   # "alpha" | "bravo"
    libelle: str
    alpha_risque: float
    cellules: list[int]
    cout_pm: float = math.inf   # points de mouvement (coût terrain cumulé)
    carburant: float = 0.0      # % de carburant estimé
    exposition: float = 0.0     # 0–100
    tours_estimes: int = 0
    score: float = 0.0          # Score d'Opportunité Décisionnelle (0–100)
    # contribution pondérée de chaque critère au score (points, somme = score) : explique la recommandation
    contributions: dict[str, float] = field(default_factory=dict)

    @property
    def trouve(self) -> bool:
        return bool(self.cellules)

    @property
    def nb_cellules(self) -> int:
        return max(0, len(self.cellules) - 1)

    @property
    def niveau_risque(self) -> str:
        if self.exposition < 15:
            return "FAIBLE"
        if self.exposition < 45:
            return "MODÉRÉ"
        return "ÉLEVÉ"

    def en_dict(self) -> dict:
        return {"code": self.code, "libelle": self.libelle, "alpha": self.alpha_risque,
                "cellules": list(self.cellules), "nb_cellules": self.nb_cellules,
                "cout_pm": self.cout_pm, "carburant": self.carburant, "exposition": self.exposition,
                "niveau_risque": self.niveau_risque, "tours_estimes": self.tours_estimes, "score": self.score,
                "contributions": dict(self.contributions)}


@dataclass
class AnalyseDeplacement:
    options: dict[str, OptionDeplacement]
    recommandee: str | None
    poids: dict[str, float] = field(default_factory=dict)
    ratio_coherence: float = 0.0
    justification: str = ""
    # Nature du résultat (la clé `recommandee` reste l'option RETENUE, posée en ordre, pour la compatibilité) :
    #   "recommandee"  avantage de score significatif (≥ TOLERANCE_SCORE) ;
    #   "departage"    écart non significatif, mais le critère prioritaire de l'AHP départage dans le même sens ;
    #   "equivalentes" aucun avantage significatif (itinéraire identique, ou compromis) : option par défaut, pas
    #                  une recommandation ;
    #   "unique"       une seule option praticable ; "aucune" : aucun itinéraire.
    statut: str = "recommandee"
    ecart_score: float = 0.0
    critere_decisif: str | None = None

    @property
    def est_recommandation(self) -> bool:
        """Vrai si le SIAD recommande réellement l'option retenue (sinon : option par défaut)."""
        return self.statut in ("recommandee", "departage", "unique")

    @property
    def alpha(self) -> OptionDeplacement:
        return self.options["alpha"]

    @property
    def bravo(self) -> OptionDeplacement:
        return self.options["bravo"]

    @property
    def option_recommandee(self) -> OptionDeplacement | None:
        return self.options.get(self.recommandee) if self.recommandee else None

    def en_dict(self) -> dict:
        return {"options": {k: o.en_dict() for k, o in self.options.items()}, "recommandee": self.recommandee,
                "poids_ahp": dict(self.poids), "ratio_coherence": self.ratio_coherence,
                "justification": self.justification, "statut": self.statut, "ecart_score": self.ecart_score,
                "critere_decisif": self.critere_decisif, "est_recommandation": self.est_recommandation}


def _carburant_itineraire(graphe: Graphe, cellules: list[int], facteur: float) -> float:
    """Même barème que la consommation réelle de `Partie._mouvement` (pente, routes)."""
    total = 0.0
    for hid in cellules[1:]:
        cell = graphe.cells.get(hid, {})
        pente = float(cell.get("slope_deg", 0.0) or 0.0)
        routes = float(cell.get("route_principale_m", 0) or 0) + float(cell.get("route_secondaire_m", 0) or 0)
        total += (1.5 + pente / 15.0) * (0.8 if routes > 0 else 1.0)
    return round(total * facteur, 1)


def exposition_itineraire(cellules: list[int], carte_menace: dict[int, float]) -> float:
    """Somme de la menace sur les cellules traversées (départ exclu), normalisée sur 0–100
    par saturation exponentielle : 100 · (1 − e^(−Σ/K))."""
    somme = sum(float(carte_menace.get(h, 0.0)) for h in cellules[1:])
    return round(100.0 * (1.0 - math.exp(-somme / K_EXPOSITION)), 1)


def evaluer_options_deplacement(unite, arrivee_hex: int, graphe: Graphe,
                                carte_menace: dict[int, float]) -> AnalyseDeplacement:
    """Compare les options Alpha (rapide) et Bravo (sécurisée) et désigne la recommandation AHP."""
    mob = unite.mobilite
    budget = float(getattr(unite, "points_mouvement_effectifs", getattr(unite, "points_mouvement", 10.0)))
    facteur = float(getattr(unite, "facteur_consommation", 1.0))
    options: dict[str, OptionDeplacement] = {}
    for code, libelle, a in (("alpha", "Option Alpha — Directe / Rapide", ALPHA_RAPIDE),
                             ("bravo", "Option Bravo — Sécurisée / Relief", ALPHA_SECURISE)):
        it = graphe.a_etoile_risque(unite.hex_id, arrivee_hex, mob, carte_menace, alpha=a)
        o = OptionDeplacement(code, libelle, a, list(it.cellules))
        if o.trouve:
            o.cout_pm = round(sum(graphe.cout(h, mob) for h in o.cellules[1:]), 2)
            o.carburant = _carburant_itineraire(graphe, o.cellules, facteur)
            o.exposition = exposition_itineraire(o.cellules, carte_menace)
            o.tours_estimes = 0 if o.cout_pm == 0 else (math.ceil(o.cout_pm / budget) if budget > 0 else -1)
        options[code] = o

    poids, cr = poids_ahp()
    valides = [o for o in options.values() if o.trouve]
    if not valides:
        return AnalyseDeplacement(options, None, poids, cr, "Aucun itinéraire praticable pour ce type d'unité.",
                                  statut="aucune")

    cout_min = min(o.cout_pm for o in valides) or 1e-6
    carb_min = min(o.carburant for o in valides) or 1e-6
    for o in valides:
        s_securite = (100.0 - o.exposition) / 100.0
        s_rapidite = cout_min / o.cout_pm if o.cout_pm > 0 else 1.0
        s_economie = carb_min / o.carburant if o.carburant > 0 else 1.0
        o.score = round(100.0 * (poids["securite"] * s_securite + poids["rapidite"] * s_rapidite
                                 + poids["economie"] * s_economie), 1)
        o.contributions = {"securite": 100.0 * poids["securite"] * s_securite,
                           "rapidite": 100.0 * poids["rapidite"] * s_rapidite,
                           "economie": 100.0 * poids["economie"] * s_economie}

    a, b = options["alpha"], options["bravo"]
    if a.trouve and b.trouve and a.cellules == b.cellules:
        # option retenue inchangée (Alpha) : c'est une option PAR DÉFAUT, pas une recommandation
        return AnalyseDeplacement(options, "alpha", poids, cr,
                                  "Les deux options empruntent le même itinéraire : aucun détour n'améliore la sûreté.",
                                  statut="equivalentes", ecart_score=0.0)
    reco = max(valides, key=lambda o: (o.score, o.code == "bravo")).code      # option retenue : règle inchangée
    r, autre = options[reco], options["bravo" if reco == "alpha" else "alpha"]
    nom_r = r.libelle.split(" — ")[0]
    if not autre.trouve:
        return AnalyseDeplacement(options, reco, poids, cr, f"{nom_r} : seule option praticable.", statut="unique")
    statut, critere, just = _qualifier(r, autre, poids)
    return AnalyseDeplacement(options, reco, poids, cr, just, statut=statut,
                              ecart_score=round(r.score - autre.score, 2), critere_decisif=critere)


def _qualifier(r: OptionDeplacement, autre: OptionDeplacement, poids: dict[str, float]) -> tuple:
    """Qualifie l'option retenue `r` face à `autre` à partir des contributions pondérées (aucun recalcul de score).
    Renvoie (statut, critère décisif, justification rédigée à partir des valeurs calculées)."""
    nom_r, nom_a = r.libelle.split(" — ")[0], autre.libelle.split(" — ")[0]
    ecart = r.score - autre.score                                     # scores non arrondis à l'affichage
    delta = {c: r.contributions.get(c, 0.0) - autre.contributions.get(c, 0.0) for c in CRITERES}
    pour = [c for c in sorted(CRITERES, key=lambda c: -delta[c]) if delta[c] > 0.05]
    contre = [c for c in sorted(CRITERES, key=lambda c: delta[c]) if delta[c] < -0.05]
    valeurs = (f"exposition {r.exposition:.0f} vs {autre.exposition:.0f} / 100, {r.cout_pm:.1f} vs "
               f"{autre.cout_pm:.1f} PM, carburant {r.carburant:.1f} vs {autre.carburant:.1f} %")
    if ecart >= TOLERANCE_SCORE:
        motif = f"avantage décisif : {LIBELLES_CRITERES[pour[0]]} (+{delta[pour[0]]:.1f} pt)" if pour else ""
        compromis = (f" ; compromis accepté : {LIBELLES_CRITERES[contre[0]]} ({delta[contre[0]]:.1f} pt)"
                     if contre else "")
        return ("recommandee", pour[0] if pour else None,
                f"{nom_r} recommandée : score {r.score:.1f} contre {autre.score:.1f} (écart {ecart:.1f} pt) — "
                f"{motif}{compromis}. Valeurs : {valeurs}.")
    # écart non significatif : départage par le critère prioritaire de l'AHP sur lequel les options diffèrent
    prioritaires = sorted((c for c in CRITERES if abs(delta[c]) > 0.05), key=lambda c: -poids.get(c, 0.0))
    if prioritaires and delta[prioritaires[0]] > 0:
        c = prioritaires[0]
        return ("departage", c,
                f"Écart de score non significatif ({ecart:.1f} pt < {TOLERANCE_SCORE:.0f} pt) : {nom_r} départagée par "
                f"le critère prioritaire de l'AHP, {LIBELLES_CRITERES[c]} (+{delta[c]:.1f} pt). Valeurs : {valeurs}.")
    if prioritaires:
        c = prioritaires[0]
        return ("equivalentes", None,
                f"Options équivalentes — aucun avantage opérationnel significatif identifié (écart {ecart:.1f} pt "
                f"< {TOLERANCE_SCORE:.0f} pt) : {nom_a} est meilleure en {LIBELLES_CRITERES[c]}, {nom_r} compense "
                f"sur les autres critères. {nom_r} est posée par défaut. Valeurs : {valeurs}.")
    return ("equivalentes", None,
            f"Options équivalentes — aucun avantage opérationnel significatif identifié : indicateurs identiques. "
            f"{nom_r} est posée par défaut. Valeurs : {valeurs}.")


# ---------------------------------------------------------------- combat (What-If)
@dataclass
class PredictionCombat:
    vpc_attaquant: float
    vpc_defenseur: float
    bonus_defense: float
    rapport: float
    probabilite_succes: float                      # %
    pertes_attaquant: tuple[float, float]          # (min, max) en % de santé
    pertes_defenseur: tuple[float, float]
    risque_sous_systemes: dict = field(default_factory=dict)
    faisable: bool = True
    contraintes: list[str] = field(default_factory=list)
    recommandation: str = ""
    niveau: str = ""                               # FAVORABLE | INCERTAIN | DÉFAVORABLE
    # Conformité doctrinale (ROE) : AUTORISÉ | ALERTE_LAD | RESTRICTION_ROE_1
    statut_roe: str = "AUTORISÉ"
    message_roe: str = ""
    posture_roe: str | None = None

    def en_dict(self) -> dict:
        return {"vpc_attaquant": self.vpc_attaquant, "vpc_defenseur": self.vpc_defenseur,
                "bonus_defense": self.bonus_defense, "rapport": self.rapport,
                "probabilite_succes": self.probabilite_succes,
                "pertes_attaquant": list(self.pertes_attaquant), "pertes_defenseur": list(self.pertes_defenseur),
                "risque_sous_systemes": self.risque_sous_systemes, "faisable": self.faisable,
                "contraintes": list(self.contraintes), "recommandation": self.recommandation, "niveau": self.niveau,
                "statut_roe": self.statut_roe, "message_roe": self.message_roe, "posture_roe": self.posture_roe}


def _vpc_unite(u) -> float:
    stats = u.stats_effectifs() if hasattr(u, "stats_effectifs") else dict(u.stats)
    return combat.vpc(u.type, stats) * float(getattr(u, "facteur_armement", 1.0))


def evaluer_prediction_combat(attaquant, defenseur, cell_def: dict | None = None, terrain=None,
                              partie=None) -> PredictionCombat:
    """Simulation prédictive d'un engagement direct, sans effet de bord.

    R = VPC_att / (VPC_déf × BonusDéfense) ; P(succès) = clamp(50·R, 5, 95) %.
    Les fourchettes de pertes reprennent les bornes de l'aléa de `combat.resoudre` (0.8–1.2).
    Si `partie` est fournie : cellule et terrain en sont déduits, et la conformité aux règles
    d'engagement (ROE) de la doctrine est évaluée et intégrée à la recommandation."""
    if partie is not None:
        cell_def = cell_def if cell_def is not None else partie.graphe.cells.get(defenseur.hex_id, {})
        terrain = terrain if terrain is not None else partie.terrain
    v_att, v_def = _vpc_unite(attaquant), _vpc_unite(defenseur)
    bonus = combat.bonus_defense(cell_def or {})
    r = v_att / max(1e-6, v_def * bonus)
    proba = round(min(95.0, max(5.0, 50.0 * r)), 1)
    pertes_def = (round(min(40.0, 12.0 * r * 0.8), 1), round(min(40.0, 12.0 * r * 1.2), 1))
    pertes_att = (round(min(40.0, 12.0 / max(r, 0.2) * 0.8), 1), round(min(40.0, 12.0 / max(r, 0.2) * 1.2), 1))

    contraintes: list[str] = []
    if attaquant.stats.get("Munitions", 100) <= 0:
        contraintes.append("munitions épuisées")
    if attaquant.stats.get("Santé", 100) <= 0:
        contraintes.append("attaquant hors de combat")
    if terrain is not None:
        d = terrain.distance(attaquant.hex_id, defenseur.hex_id)
        portee = int(getattr(attaquant, "portee_tir", 1))
        if d > portee:
            contraintes.append(f"cible hors de portée ({d} > {portee} cellules)" if portee > 0
                               else "aucune capacité de tir sol-sol")
        elif d < int(getattr(attaquant, "portee_tir_min", 0)):
            contraintes.append(f"cible trop proche (portée minimale {attaquant.portee_tir_min} cellules)")
        elif d > 1 and attaquant.type != "artillery" and not terrain.ligne_de_vue(attaquant.hex_id, defenseur.hex_id):
            contraintes.append("pas de ligne de vue")
    faisable = not contraintes
    if not faisable:
        proba = 0.0

    # Risque sur les sous-systèmes
    risque: dict = {"defenseur": {}, "attaquant": {}}
    if getattr(defenseur, "motorisee", False):
        for s in ("chenilles", "armement", "optique"):
            etat = float(defenseur.sous_systemes.get(s, 100.0))
            # tir ciblé : 60 % de toucher, −55 points → neutralisation si l'état passe sous le seuil
            neutralise = etat - 55.0 < SEUIL_PANNE
            risque["defenseur"][s] = {"etat": etat, "probabilite_neutralisation": 60.0 if neutralise else 0.0}
    if getattr(attaquant, "motorisee", False):
        niveau_att = "ÉLEVÉ" if pertes_att[1] >= 25 else ("MODÉRÉ" if pertes_att[1] >= 12 else "FAIBLE")
        deja = [s for s, v in attaquant.sous_systemes.items() if float(v) < SEUIL_PANNE]
        risque["attaquant"] = {"niveau": niveau_att, "deja_endommages": deja}

    if not faisable:
        niveau, reco = "IMPOSSIBLE", "Engagement impossible : " + ", ".join(contraintes) + "."
    elif r >= 1.5:
        niveau, reco = "FAVORABLE", "Rapport de forces favorable : engagement recommandé."
    elif r >= 0.8:
        niveau, reco = "INCERTAIN", "Issue incertaine : appui feu ou attaque combinée conseillés avant l'assaut."
    else:
        niveau, reco = "DÉFAVORABLE", ("Rapport défavorable : éviter l'engagement direct, privilégier "
                                       "l'appui indirect ou le tir ciblé sur un sous-système.")
    pred = PredictionCombat(round(v_att, 2), round(v_def, 2), round(bonus, 3), round(r, 2), proba,
                            pertes_att, pertes_def, risque, faisable, contraintes, reco, niveau)
    if partie is not None:
        from wargame.moteur.roe import ALERTE_LAD, RESTRICTION_ROE_1, evaluer_roe
        ev = evaluer_roe(partie, attaquant, defenseur.hex_id, cible=defenseur)
        pred.statut_roe, pred.message_roe = ev.statut, ev.message
        pred.posture_roe = ev.posture.value if ev.posture is not None else None
        if ev.statut == RESTRICTION_ROE_1:
            pred.recommandation = ("Déconseillé : risque de violation du cessez-le-feu / ROE 1 — tir offensif "
                                   "interdit hors légitime défense. Maintenir la surveillance et rendre compte.")
        elif ev.statut == ALERTE_LAD:
            pred.recommandation = ("Tir suspendu : " + "; ".join(ev.details) + ". Demander la confirmation du "
                                   "Commandement de Région Militaire avant tout engagement. "
                                   f"(Tactiquement : {reco[0].lower()}{reco[1:]})")
    return pred
