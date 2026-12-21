"""Boucle de jeu : tours, phases, ordres, mouvement, capteurs, combat, journal."""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from enum import Enum
from types import SimpleNamespace

from wargame.moteur import combat
from wargame.moteur.deplacement import Graphe
from wargame.moteur.journal import Journal, TypeEvt
from wargame.moteur.roe import (LIBELLES_ROE, TYPES_TIR, LigneArretDefinie, PostureROE, ViolationROE,
                                evaluer_roe)
from wargame.moteur.unites import Camp, Unite
from wargame.moteur.visibilite import EtatPercu, Terrain, mettre_a_jour


TYPES_ORDRE = ("mouvement", "attaque", "tir_cible", "veille", "overwatch")
# sous-systèmes visables par un tir ciblé (clés de `Partie.NOMS_SOUS_SYSTEME`)
SOUS_SYSTEMES_CIBLABLES = ("chenilles", "armement", "optique")


class Phase(str, Enum):
    ORDRES = "ordres"
    MOUVEMENT = "mouvement"
    CAPTEURS = "capteurs"
    COMBAT = "combat"
    FIN = "fin de tour"


@dataclass
class Ordre:
    unite_id: str
    type: str                    # "mouvement" | "attaque"
    cible_hex: int
    cible_systeme: str | None = None   # tir ciblé : "chenilles" | "armement" | "optique" | None (tir général)
    itineraire: list[int] | None = None  # itinéraire imposé (option d'aide à la décision), sinon A* standard
    autorisation_commandement: bool = False  # ROE 2 : tir confirmé par le Commandement de Région Militaire


# -------------------------------------------------------------- constantes morale
# Terrains dégradant la cohésion : marécage / eau (pénalité élevée)
_TERRAIN_MALUS_MORALE: dict[str, float] = {
    "water":        -8.0,
    "water_part":   -6.0,
    "marais":       -5.0,
}
# Bonus de morale offensif accordé aux attaquants victorieux chaque tour
_BONUS_MORALE_VICTOIRE = 5.0
# Malus de morale imposé aux perdants d'un engagement ce tour
_MALUS_MORALE_DEFAITE  = 10.0
# Pente forte (> 20°) : fatigue supplémentaire
_SEUIL_PENTE_MORALE    = 20.0
_MALUS_PENTE_MORALE    = -4.0


@dataclass
class Partie:
    graphe: Graphe
    unites: dict[str, Unite]
    tour_max: int = 15
    minutes_par_tour: int = 30
    graine: int = 0
    tour: int = 1
    phase: Phase = Phase.ORDRES
    ordres: dict[str, Ordre] = field(default_factory=dict)
    journal: Journal = field(default_factory=Journal)
    objectifs: dict[int, int] = field(default_factory=dict)        # hex -> valeur
    tours_requis: dict[int, int] = field(default_factory=dict)     # hex -> tours consécutifs à tenir
    camp_objectif: dict[int, str] = field(default_factory=dict)    # hex -> camp qui doit le tenir
    tenue: dict[int, int] = field(default_factory=dict)            # hex -> tours consécutifs tenus
    historique: list[dict] = field(default_factory=list)           # instantanés pour le rejeu
    # Doctrine : posture ROE du camp soumis aux règles d'engagement (None = aucun camp soumis)
    posture_roe: PostureROE = PostureROE.ROE_2_RIPOSTE_GRADUEE
    camp_roe: Camp | None = None
    lad: LigneArretDefinie | None = None                            # Ligne d'Arrêt Définie (frontière)
    parametres_cda: dict = field(default_factory=dict)              # CdC § 9.1 : poids / saturations
    heure_debut_min: int = 0                                        # CdC § 8 : horloge configurable (minutes)
    evenements_scenario: list = field(default_factory=list)         # CdC § 8, § 15 : événements du scénario
    force_terminee: bool = False                                    # arrêt anticipé décidé par l'Arbitre
    resultat_final: object = None                                   # forfait prononcé (delai_decision.ResultatFinal)

    def __post_init__(self):
        self.rng = random.Random(self.graine)
        self.terrain = Terrain(self.graphe.cells)
        self.percu = {c: EtatPercu(c) for c in Camp}
        self._tirs_combines: set[str] = set()       # unités ayant participé à un tir combiné ce tour
        self._log(TypeEvt.SYSTEME, None, f"Début de partie : {len(self.unites)} unités.", visibilite="arbitre")
        self._instantane()

    def _instantane(self) -> None:
        self.historique.append({"tour": self.tour, "phase": self.phase.value, "heure": self.heure,
                                "n_evt": len(self.journal.evenements),
                                "unites": {u.id: (u.hex_id, u.stats.get("Santé", 100)) for u in self.unites.values()},
                                # état logistique et incertitude perçue : alimentent la courbe CDA (bilan)
                                "logistique": {u.id: (u.stats.get("Carburant", 100), u.stats.get("Munitions", 100))
                                               for u in self.unites.values()},
                                "contacts": {c.value: {uid: (k.hex_estime, k.tour_observation, k.precision_cellules)
                                                       for uid, k in e.contacts.items()}
                                             for c, e in self.percu.items()}})

    # -------------------------------------------------------------- outils
    @property
    def heure(self) -> str:
        m = self.heure_debut_min + (self.tour - 1) * self.minutes_par_tour
        return f"J+{m // 1440} {m % 1440 // 60:02d}h{m % 60:02d}"

    def _log(self, t: TypeEvt, camp, msg: str, visibilite: str | None = None, message_camp: str | None = None, **d):
        """Journalise un événement. `visibilite` restreint sa diffusion (voir `journal.visible_par`) ;
        `message_camp` est le texte montré au camp, sans détail de vérité terrain (l'Arbitre voit `msg`)."""
        self.journal.ajouter(self.tour, self.phase.value, t, camp.value if isinstance(camp, Camp) else camp, msg, d,
                             visibilite=visibilite, message_camp=message_camp)

    def vivantes(self, camp: Camp | None = None) -> list[Unite]:
        return [u for u in self.unites.values() if u.stats.get("Santé", 100) > 0 and (camp is None or u.camp == camp)]

    def occupant(self, hex_id: int) -> Unite | None:
        return next((u for u in self.vivantes() if u.hex_id == hex_id), None)

    # -------------------------------------------------------------- ordres
    def donner_ordre(self, o: Ordre) -> None:
        if self.phase != Phase.ORDRES:
            raise RuntimeError("Les ordres se donnent pendant la phase « ordres ».")
        u = self.unites.get(o.unite_id)
        if u is None:
            raise RuntimeError(f"Unité inconnue : {o.unite_id}")
        if u.stats.get("Santé", 100) <= 0:
            raise RuntimeError(f"{u.nom} est détruite : aucun ordre possible.")
        if self.terminee():
            raise RuntimeError("La partie est terminée.")
        if o.type not in TYPES_ORDRE:
            raise RuntimeError(f"Type d'ordre inconnu : {o.type}")
        if o.type not in ("veille", "overwatch") and (o.cible_hex is None or o.cible_hex not in self.graphe.cells):
            raise RuntimeError(f"Cellule cible invalide : {o.cible_hex}")
        if o.cible_systeme is not None:
            # frontière métier : un sous-système mal formé ferait échouer la résolution du tour (P0-1)
            if not isinstance(o.cible_systeme, str) or o.cible_systeme not in SOUS_SYSTEMES_CIBLABLES:
                raise RuntimeError("Sous-système visé invalide (attendu : chenilles, armement ou optique).")
            if o.type not in TYPES_TIR:
                raise RuntimeError("Un sous-système ne se vise qu'avec un ordre de tir.")
        if o.type in TYPES_TIR:
            ev = evaluer_roe(self, u, o.cible_hex)
            if not ev.autorise and not (ev.requiert_autorisation and o.autorisation_commandement):
                self._log(TypeEvt.SYSTEME, u.camp, f"SIAD/ROE : ordre de tir de {u.nom} refusé — {ev.message}",
                          message_camp=f"SIAD/ROE : ordre de tir de {u.nom} refusé — {ev.message_joueur}",
                          unite=u.id, cible=o.cible_hex, roe=ev.statut, posture=self.posture_roe.value)
                raise ViolationROE(ev)
            if not ev.autorise:
                self._log(TypeEvt.SYSTEME, u.camp, f"SIAD/ROE : tir de {u.nom} autorisé par le Commandement "
                          f"de Région Militaire (dérogation ROE 2)", unite=u.id, cible=o.cible_hex, roe=ev.statut)
        if o.type in TYPES_TIR and not self.contact_sur(u.camp, o.cible_hex):
            # Brouillard de guerre (lot P0) : on ne tire que sur une cible CONNUE du camp. Sinon, l'issue du tir
            # (engagement, pertes du tireur) révélerait une unité non détectée ; le refus est identique que la
            # cellule soit vide ou occupée.
            raise RuntimeError("aucun contact identifié par vos capteurs sur cette cellule : tir impossible")
        self.ordres[o.unite_id] = o
        self._log(TypeEvt.ORDRE, u.camp, f"{u.nom} : {o.type} vers {o.cible_hex}", unite=u.id, cible=o.cible_hex)

    def contact_sur(self, camp: Camp, hex_id: int) -> bool:
        """Le camp a-t-il un contact (piste) dont la position estimée est `hex_id` ?"""
        return any(c.hex_estime == hex_id for c in self.percu[camp].contacts.values())

    def journaliser_decision(self, camp, message: str, **donnees) -> None:
        """Trace une décision (CdC § 9 et § 13) : situation perçue, informations disponibles, options
        envisagées, option sélectionnée, heure de début et heure de validation. Le résultat observé est
        reconstruit a posteriori depuis le journal (`wargame.moteur.decisions.resultat_decision`)."""
        donnees.setdefault("heure_validation", self.heure)
        self._log(TypeEvt.DECISION, camp, f"Décision validée : {message}", decision=True, **donnees)

    def changer_posture_roe(self, posture: PostureROE) -> None:
        """Change la posture ROE globale ; les ordres de tir déjà posés et devenus non conformes sont annulés."""
        posture = PostureROE(posture)
        if posture == self.posture_roe:
            return
        self.posture_roe = posture
        self._log(TypeEvt.SYSTEME, self.camp_roe, f"Posture d'engagement : {LIBELLES_ROE[posture]}",
                  posture=posture.value)
        for uid, o in list(self.ordres.items()):
            if o.type in TYPES_TIR and not o.autorisation_commandement                     and not evaluer_roe(self, self.unites[uid], o.cible_hex).autorise:
                del self.ordres[uid]
                self._log(TypeEvt.SYSTEME, self.unites[uid].camp,
                          f"SIAD/ROE : ordre de tir de {self.unites[uid].nom} annulé (non conforme à la nouvelle posture)",
                          unite=uid)

    # -------------------------------------------------------------- phases
    def phase_suivante(self) -> Phase:
        actions = {Phase.ORDRES: self._mouvement, Phase.MOUVEMENT: self._capteurs,
                   Phase.CAPTEURS: self._combat, Phase.COMBAT: self._fin_de_tour, Phase.FIN: self._nouveau_tour}
        ordre = list(Phase)
        self.phase = ordre[(ordre.index(self.phase) + 1) % len(ordre)]
        actions[ordre[ordre.index(self.phase) - 1]]()
        self.evaluer_evenements()
        self._instantane()
        return self.phase

    # -------------------------------------------------------------- événements du scénario (§ 8)
    def evaluer_evenements(self) -> list:
        """Déclenche les événements planifiés ou conditionnels dont la condition est satisfaite."""
        from wargame.moteur.evenements import condition_satisfaite
        declenches = []
        for ev in self.evenements_scenario:
            if ev.manuel or (ev.declenche_au_tour is not None and not ev.repetable):
                continue
            if ev.repetable and ev.declenche_au_tour == self.tour:
                continue
            if condition_satisfaite(self, ev):
                self._appliquer_evenement(ev, cause="condition satisfaite" if "tour" not in ev.declencheur
                                          else "déclenchement planifié")
                declenches.append(ev)
        return declenches

    def declencher_evenement(self, ev_id: str) -> bool:
        """Arbitre : déclenchement d'un événement externe (manuel) du scénario (§ 11)."""
        ev = next((e for e in self.evenements_scenario if e.id == ev_id), None)
        if ev is None or (ev.declenche_au_tour is not None and not ev.repetable):
            return False
        self._appliquer_evenement(ev, cause="événement externe (arbitre)")
        return True

    def _appliquer_evenement(self, ev, cause: str) -> None:
        ev.declenche_au_tour = self.tour
        vis = getattr(ev, "visibilite", "arbitre")
        self._log(TypeEvt.EVENEMENT, None, f"Événement : {ev.nom} ({cause})", visibilite=vis, evenement=ev.id,
                  cause=cause, declencheur=dict(ev.declencheur))
        for eff in ev.effets:
            if "message" in eff:
                camp_eff = eff.get("camp")
                self._log(TypeEvt.EVENEMENT, camp_eff, eff["message"],
                          visibilite=camp_eff if camp_eff in ("blue", "red") else vis, evenement=ev.id)
            if "posture_roe" in eff:
                self.changer_posture_roe(PostureROE(eff["posture_roe"]))

    def jouer_tour(self) -> None:
        if self.terminee():
            return
        while True:
            if self.phase_suivante() == Phase.ORDRES:
                return

    def _mouvement(self):
        # Recensement des unités en posture d'observation / tir d'opportunité (Overwatch)
        # (porté de la règle tactique Overwatch de WarGameQt)
        veilleurs = [self.unites[uid] for uid, ordr in self.ordres.items()
                     if ordr.type in ("veille", "overwatch")
                     and self.unites[uid].stats.get("Santé", 0) > 0
                     and self.unites[uid].stats.get("Munitions", 0) > 0]

        # WEGO : ordre de résolution des mouvements tiré au sort (graine de la partie), pour qu'aucun
        # camp ne soit avantagé par l'ordre dans lequel les ordres ont été posés.
        a_bouger = sorted(uid for uid, o in self.ordres.items() if o.type == "mouvement")
        self.rng.shuffle(a_bouger)
        deja_tire: set[tuple[str, str]] = set()      # (veilleur, cible) : un seul tir d'opportunité par tour
        for uid in a_bouger:
            o = self.ordres[uid]
            u = self.unites[uid]
            if u.stats.get("Santé", 0) <= 0:
                continue
            it = self._itineraire_ordre(u, o)
            if not it.trouve:
                self._log(TypeEvt.MOUVEMENT, u.camp, f"{u.nom} : aucun itinéraire vers {o.cible_hex}", unite=u.id)
                continue
            budget, parcours = u.points_mouvement_effectifs, [u.hex_id]
            if budget <= 0:
                cause = "panne de carburant" if (u.motorisee and u.stats.get("Carburant", 100) <= 0) else "chenilles détruites"
                self._log(TypeEvt.MOUVEMENT, u.camp, f"{u.nom} : immobilisée ({cause})", unite=u.id)
                continue

            interrompu_par_feu = False
            for hid in it.cellules[1:]:
                c = self.graphe.cout(hid, u.mobilite)
                occ = self.occupant(hid)
                if c > budget or (occ and occ.camp != u.camp):
                    break
                budget -= c
                parcours.append(hid)

                # Interception Overwatch : les unités adverses en veille déclenchent un tir d'opportunité
                for v in veilleurs:
                    if v.camp != u.camp and v.stats.get("Munitions", 0) > 0 and v.stats.get("Santé", 0) > 0 \
                            and (v.id, u.id) not in deja_tire:
                        dist = self.terrain.distance(v.hex_id, hid)
                        if dist <= v.portee_tir and self.terrain.ligne_de_vue(v.hex_id, hid):
                            # Doctrine : le tir d'opportunité reste soumis aux ROE (pas de dérogation
                            # du Commandement possible pour un tir réflexe).
                            ev = evaluer_roe(self, v, hid, cible=SimpleNamespace(id=u.id, hex_id=hid))
                            if not ev.autorise:
                                deja_tire.add((v.id, u.id))
                                self._log(TypeEvt.SYSTEME, v.camp,
                                          f"SIAD/ROE : tir d'opportunité de {v.nom} sur {hid} retenu — {ev.message}",
                                          message_camp=f"SIAD/ROE : tir d'opportunité de {v.nom} sur {hid} retenu — "
                                                       f"{ev.message_joueur}",
                                          unite=v.id, hex=hid, roe_veille=ev.statut)
                                continue
                            deja_tire.add((v.id, u.id))
                            # Tir réflexe d'opportunité
                            res = combat.resoudre_overwatch(v, u, self.graphe.cells[hid], self.rng)
                            pertes = res.pertes_defenseur
                            u.stats["Santé"] = max(0, u.stats["Santé"] - pertes)
                            u.stats["Morale"] = max(0, u.stats.get("Morale", 100) - 15)
                            v.stats["Munitions"] = max(0, v.stats.get("Munitions", 100) - 15)
                            self._log(TypeEvt.ENGAGEMENT, v.camp,
                                      f"Tir d'opportunité (Overwatch) : {v.nom} intercepte {u.nom} en {hid} ({pertes} % de pertes)",
                                      message_camp=f"Tir d'opportunité (Overwatch) : {v.nom} intercepte une unité "
                                                   f"adverse en {hid}",
                                      attaquant=v.id, defenseur=u.id, pertes_def=pertes, overwatch=True)
                            if u.stats["Santé"] <= 0:
                                self._log(TypeEvt.PERTE, u.camp, f"{u.nom} est détruite pendant sa manœuvre", unite=u.id)
                                interrompu_par_feu = True
                                break
                            if pertes >= 10.0:
                                self._log(TypeEvt.MOUVEMENT, u.camp,
                                          f"{u.nom} est fixée sous les feux d'opportunité et stoppe sa progression en {hid}",
                                          unite=u.id)
                                interrompu_par_feu = True
                                break
                if interrompu_par_feu:
                    break

            # Éviter l'empilement sur une cellule finale occupée par une unité amie
            while len(parcours) > 1:
                occ_fin = self.occupant(parcours[-1])
                if occ_fin is not None and occ_fin.id != u.id:
                    parcours.pop()
                else:
                    break
            u.hex_id = parcours[-1]
            if u.stats.get("Santé", 0) <= 0:
                continue                          # détruite en cours de manœuvre : ni arrivée, ni consommation
            # Consommation réaliste : prise en compte de la pente et des voies de communication
            conso_totale = 0.0
            for hid in parcours[1:]:
                cell = self.graphe.cells.get(hid, {})
                pente = float(cell.get("slope_deg", 0.0) or 0.0)
                routes = float(cell.get("route_principale_m", 0) or 0) + float(cell.get("route_secondaire_m", 0) or 0)
                facteur_route = 0.8 if routes > 0 else 1.0
                if "conso_pct_cellule" in u.capacites:
                    # matériel réel : 100·pas/autonomie sur route plate, même modulation pente / hors route
                    conso_etape = u.capacites["conso_pct_cellule"] * (1 + pente / 22.5) * (facteur_route / 0.8)
                else:
                    conso_etape = (1.5 + (pente / 15.0)) * facteur_route
                conso_totale += conso_etape
            u.stats["Carburant"] = max(0, round(u.stats.get("Carburant", 100) - conso_totale * u.facteur_consommation, 1))
            self._log(TypeEvt.MOUVEMENT, u.camp, f"{u.nom} : {len(parcours) - 1} cellules, arrive en {u.hex_id}",
                      unite=u.id, parcours=parcours)

    def _itineraire_ordre(self, u: Unite, o: Ordre):
        """Itinéraire imposé par l'ordre (ex. option « Bravo » sécurisée) s'il est cohérent :
        part de la position de l'unité, aboutit à la cible, cellules voisines et praticables.
        Sinon : A* standard."""
        from wargame.moteur.deplacement import Itineraire
        c = o.itineraire
        if c and len(c) >= 2 and c[0] == u.hex_id and c[-1] == o.cible_hex                 and all(b in self.graphe.voisins.get(a, ()) for a, b in zip(c, c[1:]))                 and not any(math.isinf(self.graphe.cout(h, u.mobilite)) for h in c[1:]):
            return Itineraire(list(c), sum(self.graphe.cout(h, u.mobilite) for h in c[1:]))
        return self.graphe.a_etoile(u.hex_id, o.cible_hex, u.mobilite)

    def _capteurs(self):
        for camp, etat in self.percu.items():
            avant = {uid: c.precision_cellules for uid, c in etat.contacts.items()}
            mettre_a_jour(etat, self.terrain, self.vivantes(), self.tour, self.rng)
            for uid, c in etat.contacts.items():
                nouveau = uid not in avant
                precise = not nouveau and c.tour_observation == self.tour and c.precision_cellules < avant[uid]
                if not (nouveau or precise):
                    continue
                src = self.unites.get(c.source)
                detail = (f" — confiance {c.confiance:.0f} %, source {src.nom} ({c.capteur})"
                          if c.confiance is not None and src is not None else "")
                self._log(TypeEvt.DETECTION, camp,
                          (f"Contact : unité adverse près de {c.hex_estime}" if nouveau
                           else f"Contact précisé : unité adverse en {c.hex_estime}") + detail,
                          unite=uid, hex=c.hex_estime, precision=c.precision_cellules, source=c.source,
                          capteur=c.capteur, confiance=c.confiance, persistant=not nouveau)

    PORTEE_ARTILLERIE = {"artillery": 6}       # portée en cellules (≈ 30 km pour des cellules de 5 km)

    def _tir_indirect(self, att: Unite, o: Ordre) -> None:
        """Tir indirect : pas besoin de ligne de vue, mais d'une cible CONNUE du camp (contact) et à portée.
        Le tir peut tomber sur une cellule voisine si le contact est imprécis."""
        portee = att.capacites.get("portee_tir", self.PORTEE_ARTILLERIE.get(att.type, 0))
        d = self.terrain.distance(att.hex_id, o.cible_hex)
        if d > portee:
            self._log(TypeEvt.ENGAGEMENT, att.camp, f"{att.nom} : cible hors de portée ({d} > {portee} cellules)")
            return
        if d < att.portee_tir_min:
            self._log(TypeEvt.ENGAGEMENT, att.camp,
                      f"{att.nom} : cible trop proche ({d} < portée minimale {att.portee_tir_min} cellules)",
                      attaquant=att.id, hex=o.cible_hex)
            return
        if att.stats.get("Munitions", 100) <= 0:
            self._log(TypeEvt.ENGAGEMENT, att.camp, f"{att.nom} : munitions épuisées, tir d'artillerie impossible",
                      attaquant=att.id, hex=o.cible_hex)
            return
        connus = {c.hex_estime for c in self.percu[att.camp].contacts.values()}
        if o.cible_hex not in connus:
            self._log(TypeEvt.ENGAGEMENT, att.camp, f"{att.nom} : aucun contact connu en {o.cible_hex}, tir annulé")
            return
        cible = self.occupant(o.cible_hex)
        att.stats["Munitions"] = max(0, att.stats.get("Munitions", 100) - 20)
        touche, pertes = (False, 0.0) if (cible is None or cible.camp == att.camp) \
            else combat.resoudre_tir_indirect(self.graphe.cells[cible.hex_id], self.rng)
        if not touche:
            self._log(TypeEvt.ENGAGEMENT, att.camp, f"{att.nom} : tir d'artillerie sur {o.cible_hex}, sans effet",
                      attaquant=att.id, hex=o.cible_hex)
            return
        cible.stats["Santé"] = max(0, cible.stats["Santé"] - pertes)
        cible.stats["Morale"] = max(0, cible.stats.get("Morale", 100) - 10)
        self._log(TypeEvt.ENGAGEMENT, att.camp, f"{att.nom} frappe {cible.nom} ({pertes} % de pertes)",
                  message_camp=f"{att.nom} frappe une unité adverse en {o.cible_hex}",
                  attaquant=att.id, defenseur=cible.id, pertes_def=pertes, indirect=True)
        if cible.stats["Santé"] <= 0:
            self._log(TypeEvt.PERTE, cible.camp, f"{cible.nom} est détruite", unite=cible.id)

    PROBA_TIR_CIBLE = 0.6
    DEGATS_SOUS_SYSTEME = 55.0
    NOMS_SOUS_SYSTEME = {"chenilles": "la mobilité", "armement": "l'armement", "optique": "l'optique"}

    def _tir_cible(self, att: Unite, cible: Unite, systeme: str) -> bool:
        """Tir ciblé sur un sous-système : moins létal pour la santé, mais peut dégrader le système visé."""
        if not cible.motorisee or systeme not in cible.sous_systemes:
            return False
        if self.rng.random() > self.PROBA_TIR_CIBLE:
            self._log(TypeEvt.ENGAGEMENT, att.camp, f"{att.nom} : tir ciblé sur {self.NOMS_SOUS_SYSTEME.get(systeme, systeme)} manqué")
            return False
        cible.sous_systemes[systeme] = max(0.0, cible.sous_systemes[systeme] - self.DEGATS_SOUS_SYSTEME)
        self._log(TypeEvt.ENGAGEMENT, att.camp,
                  f"{cible.nom} : {self.NOMS_SOUS_SYSTEME.get(systeme, systeme)} touché(e) "
                  f"({cible.sous_systemes[systeme]:.0f} %)",
                  message_camp=f"{att.nom} : tir ciblé — {self.NOMS_SOUS_SYSTEME.get(systeme, systeme)} de la cible "
                               f"touché(e)", unite=cible.id, systeme=systeme)
        return True

    def _combat(self):
        """Combat WEGO : tous les tirs directs sont calculés sur l'état du début de phase, puis
        appliqués ensemble — l'ordre de pose des ordres ne donne aucun avantage."""
        tirs = []
        for uid, o in self.ordres.items():
            if o.type == "attaque" and self.unites[uid].type in self.PORTEE_ARTILLERIE \
                    and self.unites[uid].stats.get("Santé", 0) > 0:
                continue
            att = self.unites[uid]
            cible = self.occupant(o.cible_hex)
            if o.type != "attaque" or att.stats.get("Santé", 0) <= 0 or cible is None or cible.camp == att.camp:
                continue
            if att.stats.get("Munitions", 100) <= 0:
                self._log(TypeEvt.ENGAGEMENT, att.camp, f"{att.nom} : munitions épuisées, attaque impossible",
                          attaquant=att.id, hex=o.cible_hex)
                continue
            dist = self.terrain.distance(att.hex_id, o.cible_hex)
            if dist > att.portee_tir:
                self._log(TypeEvt.ENGAGEMENT, att.camp, f"{att.nom} : cible hors de portée ({dist} > {att.portee_tir} cellules)",
                          attaquant=att.id, hex=o.cible_hex)
                continue
            if dist > 1 and not self.terrain.ligne_de_vue(att.hex_id, o.cible_hex):
                self._log(TypeEvt.ENGAGEMENT, att.camp, f"{att.nom} : cible en {o.cible_hex} masquée par le relief ou la végétation (aucun LoS)",
                          attaquant=att.id, hex=o.cible_hex)
                continue
            res = combat.resoudre(combat.vpc_unite(att), combat.vpc_unite(cible),
                                  self.graphe.cells[cible.hex_id], self.rng)
            tirs.append((att, cible, o, res))
        for uid, o in self.ordres.items():                    # feux indirects (artillerie)
            if o.type == "attaque" and self.unites[uid].type in self.PORTEE_ARTILLERIE \
                    and self.unites[uid].stats.get("Santé", 0) > 0:
                self._tir_indirect(self.unites[uid], o)
        detruites = {u.id for u in self.unites.values() if u.stats.get("Santé", 100) <= 0}
        for att, cible, o, res in tirs:
            pertes_def = res.pertes_defenseur
            if o.cible_systeme:
                self._tir_cible(att, cible, o.cible_systeme)
                pertes_def *= 0.5          # tir ciblé : moins létal, privilégie la neutralisation du système
            att.stats["Santé"] = max(0, att.stats["Santé"] - res.pertes_attaquant)
            cible.stats["Santé"] = max(0, cible.stats["Santé"] - pertes_def)
            att.stats["Munitions"] = max(0, att.stats.get("Munitions", 100) - 15)
            self._log(TypeEvt.ENGAGEMENT, att.camp, f"{att.nom} attaque {cible.nom} (R = {res.rapport})",
                      message_camp=f"{att.nom} engage une unité adverse en {cible.hex_id}",
                      attaquant=att.id, defenseur=cible.id, rapport=res.rapport,
                      pertes_att=res.pertes_attaquant, pertes_def=pertes_def)
            for u in (att, cible):
                if u.stats["Santé"] <= 0 and u.id not in detruites:
                    detruites.add(u.id)
                    self._log(TypeEvt.PERTE, u.camp, f"{u.nom} est détruite", unite=u.id)

    def attaque_combinee(self, ids_attaquants: list[str], cible_id: str,
                         autorisation_commandement: bool = False) -> tuple[bool, float]:
        """Attaque combinée : plusieurs unités amies concentrent leur feu sur une même cible en une
        seule résolution immédiate, hors du cycle normal d'ordres/combat — porté de
        `CombinedAttackPanel`/`MainWindow::resolveCombinedAttack` (prototype C++, `D:\\WarGameQt`).
        Bonus de précision +15 %/unité supplémentaire, bonus de dégâts +10 %/unité supplémentaire,
        probabilité de base 65 % ; dégâts calculés avec la même formule que `_combat` (VPC combiné des
        attaquants vs VPC de la cible), pour rester dans le même barème que le combat ordinaire.
        Contrôles (identiques à un tir ordinaire) : phase « ordres », cible identifiée par le camp
        (brouillard de guerre), portée et ligne de vue de chaque tireur, règles d'engagement (lève
        `ViolationROE` ; dérogation ROE 2 possible avec `autorisation_commandement`), un seul tir
        combiné par unité et par tour.
        Retourne (touché, pertes en % de santé infligées)."""
        if self.phase != Phase.ORDRES or self.terminee():
            return False, 0.0
        attaquants = [self.unites[i] for i in ids_attaquants
                      if i in self.unites and self.unites[i].stats.get("Santé", 100) > 0
                      and self.unites[i].stats.get("Munitions", 100) > 0 and i not in self._tirs_combines]
        cible = self.unites.get(cible_id)
        if len(attaquants) < 2 or cible is None or cible.stats.get("Santé", 100) <= 0:
            return False, 0.0
        camp = attaquants[0].camp
        attaquants = [a for a in attaquants if a.camp == camp]
        if cible.camp == camp:
            return False, 0.0
        if cible.id not in self.percu[camp].contacts:
            self._log(TypeEvt.ENGAGEMENT, camp, "Tir combiné annulé : cible non identifiée par nos capteurs",
                      combinee=True, hex=cible.hex_id)
            return False, 0.0
        a_portee = []
        for a in attaquants:
            d = self.terrain.distance(a.hex_id, cible.hex_id)
            if d <= a.portee_tir and d >= a.portee_tir_min and (d <= 1 or self.terrain.ligne_de_vue(a.hex_id, cible.hex_id)):
                a_portee.append(a)
        if len(a_portee) < 2:
            self._log(TypeEvt.ENGAGEMENT, camp, f"Tir combiné annulé : moins de deux unités à portée et en vue "
                      f"de {cible.hex_id}", combinee=True, hex=cible.hex_id)
            return False, 0.0
        attaquants = a_portee
        for a in attaquants:
            ev = evaluer_roe(self, a, cible.hex_id, cible=cible)
            if ev.autorise:
                continue
            if ev.requiert_autorisation and autorisation_commandement:
                self._log(TypeEvt.SYSTEME, camp, f"SIAD/ROE : tir de {a.nom} autorisé par le Commandement "
                          f"de Région Militaire (dérogation ROE 2)", unite=a.id, cible=cible.hex_id, roe=ev.statut)
                continue
            self._log(TypeEvt.SYSTEME, camp, f"SIAD/ROE : ordre de tir de {a.nom} refusé — {ev.message}",
                      message_camp=f"SIAD/ROE : ordre de tir de {a.nom} refusé — {ev.message_joueur}",
                      unite=a.id, cible=cible.hex_id, roe=ev.statut, posture=self.posture_roe.value, combinee=True)
            raise ViolationROE(ev)
        ids_attaquants = [a.id for a in attaquants]
        self._tirs_combines.update(ids_attaquants)
        for a in attaquants:
            a.stats["Munitions"] = max(0, a.stats.get("Munitions", 100) - 15)
        touche, res = combat.resoudre_attaque_combinee(attaquants, cible, self.graphe.cells[cible.hex_id], self.rng)
        if not touche or res is None:
            self._log(TypeEvt.ENGAGEMENT, camp, f"Tir combiné de {len(attaquants)} unités sur {cible.nom} : manqué",
                      message_camp=f"Tir combiné de {len(attaquants)} unités sur une unité adverse en {cible.hex_id} : manqué",
                      attaquants=ids_attaquants, cible=cible.id, combinee=True)
            return False, 0.0
        cible.stats["Santé"] = max(0, cible.stats["Santé"] - res.pertes_defenseur)
        cible.stats["Morale"] = max(0, cible.stats.get("Morale", 100) - 10)
        self._log(TypeEvt.ENGAGEMENT, camp,
                  f"Tir combiné de {len(attaquants)} unités sur {cible.nom} ({res.pertes_defenseur} % de pertes, "
                  f"R = {res.rapport})",
                  message_camp=f"Tir combiné de {len(attaquants)} unités sur une unité adverse en {cible.hex_id}",
                  attaquants=ids_attaquants, defenseur=cible.id, pertes_def=res.pertes_defenseur, combinee=True)
        if cible.stats["Santé"] <= 0:
            self._log(TypeEvt.PERTE, cible.camp, f"{cible.nom} est détruite", unite=cible.id)
        return True, res.pertes_defenseur

    def _ravitaillement(self) -> None:
        """Logistique : les unités de soutien ('supply') ravitaillent automatiquement les unités
        alliées à portée tactique (3 hexagones) en carburant et munitions."""
        soutiens = [u for u in self.vivantes() if u.type == "supply"]
        for s in soutiens:
            for u in self.vivantes(s.camp):
                if u.id == s.id:
                    continue
                if self.terrain.distance(s.hex_id, u.hex_id) <= 3:
                    besoin_mun = u.stats.get("Munitions", 100) < 100
                    besoin_carb = u.stats.get("Carburant", 100) < 100
                    besoin_end = u.type == "air" and u.stats.get("Endurance", 8) < u.endurance_max
                    if besoin_mun or besoin_carb or besoin_end:
                        u.stats["Munitions"] = min(100, u.stats.get("Munitions", 100) + 25)
                        u.stats["Carburant"] = min(100, u.stats.get("Carburant", 100) + 30)
                        if u.type == "air":
                            u.stats["Endurance"] = u.endurance_max
                        extra_txt = " + recharge UAV" if u.type == "air" else ""
                        self._log(TypeEvt.SYSTEME, s.camp,
                                  f"Ravitaillement : {s.nom} approvisionne {u.nom} (+25 Mun, +30 Carb{extra_txt})",
                                  unite=u.id, ravitailleur=s.id)

    # -------------------------------------------------------------- morale dynamique

    def _morale(self) -> None:
        """Mise à jour de la morale en fin de tour (porté de WarGameQt::updateUnitMorale).

        Appliqué *avant* la remise à zéro des ordres pour pouvoir lire les
        résultats des combats de ce tour depuis le journal.

        Règles :
        - Terrain difficile (eau, marais) : malus fixe par type de terrain.
        - Forte pente (> 20°) : malus supplémentaire lié à la fatigue.
        - Unité qui a infligé des pertes ce tour : +5 morale (sentiment de victoire).
        - Unité qui a encaissé des pertes ce tour : -10 morale.
        - Morale bornée entre 0 et 100.
        """
        # Recense les unités gagnantes et perdantes de ce tour depuis le journal
        gagnantes: set[str] = set()
        perdantes: set[str] = set()
        for e in self.journal.evenements:
            if e.tour != self.tour or e.type != TypeEvt.ENGAGEMENT:
                continue
            if e.donnees.get("pertes_def", 0) > 0:
                att_id = e.donnees.get("attaquant") or e.donnees.get("attaquants", [None])[0]
                if att_id:
                    gagnantes.add(att_id)
            if e.donnees.get("pertes_att", 0) > 0:
                def_id = e.donnees.get("defenseur")
                if def_id:
                    perdantes.add(def_id)

        for u in self.vivantes():
            delta = 0.0
            # Terrain
            terrain_type = self.graphe.cells.get(u.hex_id, {}).get("terrain_type", "")
            delta += _TERRAIN_MALUS_MORALE.get(terrain_type, 0.0)
            # Pente
            pente = float(self.graphe.cells.get(u.hex_id, {}).get("slope_deg", 0.0) or 0.0)
            if pente > _SEUIL_PENTE_MORALE:
                delta += _MALUS_PENTE_MORALE
            # Résultat combat
            if u.id in gagnantes:
                delta += _BONUS_MORALE_VICTOIRE
            if u.id in perdantes:
                delta -= _MALUS_MORALE_DEFAITE
            if delta != 0.0:
                ancienne = u.stats.get("Morale", 100)
                u.stats["Morale"] = max(0, min(100, ancienne + delta))
                if abs(delta) >= 5.0:
                    self._log(TypeEvt.SYSTEME, u.camp,
                              f"Morale {u.nom} : {ancienne:.0f} → {u.stats['Morale']:.0f} "
                              f"({delta:+.0f})", unite=u.id)

    def _fin_de_tour(self):
        self._morale()
        self._ravitaillement()
        self._compter_tenue_objectifs()
        # Consommation de l'endurance de vol des drones (UAV)
        for u in self.vivantes():
            if u.type == "air":
                end = u.stats.get("Endurance", 8)
                u.stats["Endurance"] = max(0, end - 1)
        self.ordres.clear()
        self._tirs_combines.clear()

    def _compter_tenue_objectifs(self) -> None:
        """Incrémente le compteur de tenue consécutive de chaque objectif à condition de
        victoire (tours_requis > 0) ; le remet à zéro dès que le camp requis perd la main."""
        for hid, detenteur in self.controle_objectifs().items():
            requis = self.tours_requis.get(hid, 0)
            if not requis:
                continue
            camp = self.camp_objectif.get(hid)
            if detenteur is not None and (camp is None or detenteur == camp):
                self.tenue[hid] = self.tenue.get(hid, 0) + 1
                if self.tenue[hid] == requis:
                    self._log(TypeEvt.SYSTEME, Camp(detenteur) if detenteur in ("blue", "red") else None,
                              f"Objectif {hid} tenu {requis} tours consécutifs par {detenteur}.")
            elif self.tenue.get(hid):
                self.tenue[hid] = 0

    def objectif_rempli(self) -> str | None:
        """Renvoie le camp vainqueur si une condition de victoire par tenue consécutive
        d'objectif est remplie, sinon None."""
        for hid, requis in self.tours_requis.items():
            if requis and self.tenue.get(hid, 0) >= requis:
                detenteur = self.controle_objectifs().get(hid)
                if detenteur is not None and (self.camp_objectif.get(hid) in (None, detenteur)):
                    return detenteur
        return None

    def _nouveau_tour(self):
        self.tour += 1
        self.phase = Phase.ORDRES
        self._log(TypeEvt.SYSTEME, None, f"Tour {self.tour} ({self.heure})")

    # -------------------------------------------------------------- bilan
    def controle_objectifs(self) -> dict[int, str | None]:
        out = {}
        for hid in self.objectifs:
            u = self.occupant(hid)
            out[hid] = u.camp.value if u else None
        return out

    def terminee(self) -> bool:
        return (self.force_terminee or self.tour > self.tour_max
                or not self.vivantes(Camp.BLEU) or not self.vivantes(Camp.ROUGE)
                or self.objectif_rempli() is not None)

    # -------------------------------------------------------------- arbitrage
    def arbitre_detruire_unite(self, unite_id: str) -> bool:
        """Arbitre : destruction immédiate d'une unité (porté d'ArbiterDock C++)."""
        u = self.unites.get(unite_id)
        if not u or u.stats.get("Santé", 0) <= 0:
            return False
        u.stats["Santé"] = 0
        self._log(TypeEvt.PERTE, u.camp, f"Arbitre : neutralisation d'urgence de {u.nom}", unite=u.id)
        return True

    def arbitre_ravitailler_unite(self, unite_id: str) -> bool:
        """Arbitre : réapprovisionnement complet d'une unité à 100 % (porté d'ArbiterDock C++)."""
        u = self.unites.get(unite_id)
        if not u or u.stats.get("Santé", 0) <= 0:
            return False
        u.stats["Munitions"] = 100
        u.stats["Carburant"] = 100
        if u.type == "air":
            u.stats["Endurance"] = u.endurance_max
        self._log(TypeEvt.SYSTEME, u.camp, f"Arbitre : réapprovisionnement d'urgence pour {u.nom} (Mun=100, Carb=100)",
                  unite=u.id)
        return True

    def arbitre_deplacer_unite(self, unite_id: str, nouveau_hex: int) -> bool:
        """Arbitre : déplacement forcé / repositionnement d'urgence d'une unité (porté d'ArbiterDock C++)."""
        u = self.unites.get(unite_id)
        if not u or u.stats.get("Santé", 0) <= 0 or nouveau_hex not in self.terrain.cells:
            return False
        ancien = u.hex_id
        u.hex_id = nouveau_hex
        self._log(TypeEvt.SYSTEME, u.camp, f"Arbitre : repositionnement forcé de {u.nom} (hex {ancien} → {nouveau_hex})",
                  unite=u.id, ancien_hex=ancien, nouveau_hex=nouveau_hex)
        return True
