"""Itinéraires sur le graphe de voisinage : A* avec une heuristique admissible."""
from __future__ import annotations

import heapq
import math
from dataclasses import dataclass

from wargame.moteur.unites import Mobilite, cout_cellule


@dataclass
class Itineraire:
    cellules: list[int]
    cout: float

    @property
    def trouve(self) -> bool:
        return bool(self.cellules)


class Graphe:
    """Graphe construit depuis la carte (couche hex + couche edges)."""

    def __init__(self, hex_df, edges_df):
        self.cells = {int(r["id"]): r for r in hex_df.to_dict("records")}
        self.voisins: dict[int, list[int]] = {i: [] for i in self.cells}
        for s, d in zip(edges_df["src_id"], edges_df["dst_id"]):
            self.voisins[int(s)].append(int(d))
        self.qr = {i: (int(c["q"]), int(c["r"])) for i, c in self.cells.items()}

    def distance(self, a: int, b: int) -> int:
        (q1, r1), (q2, r2) = self.qr[a], self.qr[b]
        dq, dr = q1 - q2, r1 - r2
        return max(abs(dq), abs(dr), abs(dq + dr))

    def cout(self, hex_id: int, mob: Mobilite) -> float:
        return cout_cellule(self.cells[hex_id], mob)

    def a_etoile(self, depart: int, arrivee: int, mob: Mobilite) -> Itineraire:
        if depart == arrivee:
            return Itineraire([depart], 0.0)
        if math.isinf(self.cout(arrivee, mob)):
            return Itineraire([], math.inf)
        cmin = min((c for c in (self.cout(i, mob) for i in self.cells) if not math.isinf(c)), default=1.0)
        ouverts = [(self.distance(depart, arrivee) * cmin, 0.0, depart)]
        g = {depart: 0.0}
        parent: dict[int, int] = {}
        while ouverts:
            _, gc, cur = heapq.heappop(ouverts)
            if cur == arrivee:
                chemin = [cur]
                while cur in parent:
                    cur = parent[cur]
                    chemin.append(cur)
                return Itineraire(chemin[::-1], round(gc, 3))
            if gc > g.get(cur, math.inf):
                continue
            for n in self.voisins[cur]:
                c = self.cout(n, mob)
                if math.isinf(c):
                    continue
                ng = gc + c
                if ng < g.get(n, math.inf):
                    g[n], parent[n] = ng, cur
                    heapq.heappush(ouverts, (ng + self.distance(n, arrivee) * cmin, ng, n))
        return Itineraire([], math.inf)

    def portee(self, depart: int, budget: float, mob: Mobilite) -> dict[int, float]:
        """Cellules atteignables avec un budget de points de mouvement (Dijkstra borné)."""
        best = {depart: 0.0}
        file = [(0.0, depart)]
        while file:
            gc, cur = heapq.heappop(file)
            if gc > best[cur]:
                continue
            for n in self.voisins[cur]:
                ng = gc + self.cout(n, mob)
                if ng <= budget and ng < best.get(n, math.inf):
                    best[n] = ng
                    heapq.heappush(file, (ng, n))
        return best

    def a_etoile_risque(self, depart: int, arrivee: int, mob: Mobilite,
                        carte_menace: dict[int, float], alpha: float = 1.0) -> Itineraire:
        """A* Risk-Aware (porté fidèlement de `dijkstraRiskAware` C++) :
        Coût effectif = Coût de terrain + alpha × Menace(cellule).
        alpha = 0.0 : trajet rapide direct (Alpha 0)
        alpha = 1.0 : trajet équilibré
        alpha = 2.5 : trajet sécurisé contournant les feux adverses.
        """
        if depart == arrivee:
            return Itineraire([depart], 0.0)
        if math.isinf(self.cout(arrivee, mob)):
            return Itineraire([], math.inf)
        cmin = min((c for c in (self.cout(i, mob) for i in self.cells) if not math.isinf(c)), default=1.0)
        ouverts = [(self.distance(depart, arrivee) * cmin, 0.0, depart)]
        g = {depart: 0.0}
        parent: dict[int, int] = {}
        while ouverts:
            _, gc, cur = heapq.heappop(ouverts)
            if cur == arrivee:
                chemin = [cur]
                while cur in parent:
                    cur = parent[cur]
                    chemin.append(cur)
                return Itineraire(chemin[::-1], round(gc, 3))
            if gc > g.get(cur, math.inf):
                continue
            for n in self.voisins[cur]:
                c = self.cout(n, mob)
                if math.isinf(c):
                    continue
                cout_total = c + alpha * carte_menace.get(n, 0.0)
                ng = gc + cout_total
                if ng < g.get(n, math.inf):
                    g[n], parent[n] = ng, cur
                    heapq.heappush(ouverts, (ng + self.distance(n, arrivee) * cmin, ng, n))
        return Itineraire([], math.inf)


def a_etoile_risque(graphe: Graphe, depart: int, arrivee: int, mob: Mobilite,
                    carte_menace: dict[int, float], alpha: float = 1.0) -> Itineraire:
    """Fonction utilitaire appelant Graphe.a_etoile_risque."""
    return graphe.a_etoile_risque(depart, arrivee, mob, carte_menace, alpha=alpha)


def calculer_carte_menace(unites: list, graphe: Graphe, camp_adverse=None) -> dict[int, float]:
    """Calcule la carte de chaleur de menace (Threat Heatmap) projetée par le camp adverse.
    Pour chaque unité adverse vivante et armée, le danger décroît avec la distance à son arme."""
    menace: dict[int, float] = {hid: 0.0 for hid in graphe.cells}
    for u in unites:
        if camp_adverse is not None and u.camp != camp_adverse:
            continue
        if u.stats.get("Santé", 0) <= 0 or u.stats.get("Munitions", 0) <= 0:
            continue
        portee = getattr(u, "portee_tir", 1)
        puissance = (float(u.stats.get("Santé", 100)) / 100.0) * (1.5 if u.type == "tank" else 1.0)
        for hid in graphe.cells:
            d = graphe.distance(u.hex_id, hid)
            if d <= portee:
                facteur = 1.0 - (d / (portee + 1))
                menace[hid] += round(puissance * facteur * 10.0, 2)
    return menace
