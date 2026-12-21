"""Panneaux du poste joueur réseau (Bleu / Rouge) : mission et objectifs, contacts détectés, ordres du tour,
état des forces. Ils n'affichent QUE le contenu du dernier `perceived_state` reçu de l'Arbitre (déjà filtré
par le brouillard de guerre) et ce que le joueur prépare lui-même : aucun accès à la vérité terrain."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QPushButton, QSizePolicy,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from wargame.moteur.synthese import CATEGORIE_DE, CATEGORIES
from wargame.ui import style

# statut d'un ordre du tour -> (libellé, couleur)
STATUTS_ORDRE = {
    "pret": ("Prêt", style.CYAN),
    "transmis": ("Transmis", style.OR_TACTIQUE),
    "accepte": ("Accepté", style.VERT_RADAR),
    "confirme": ("Autorisé", style.VERT_RADAR),
    "refuse": ("Refusé", style.ROUGE_HOSTILE),
}
# résumé de l'en-tête : (singulier, pluriel)
RESUME_STATUT = {"pret": ("prêt", "prêts"), "transmis": ("transmis", "transmis"), "accepte": ("accepté", "acceptés"),
                 "confirme": ("autorisé par le Cdt", "autorisés par le Cdt"), "refuse": ("refusé", "refusés")}
LIBELLES_ORDRE = {"mouvement": "Mouvement", "attaque": "Tir", "tir_cible": "Tir ciblé", "veille": "Veille",
                  "overwatch": "Veille"}
NOMS_TYPE = {"tank": "Blindé", "infantry": "Infanterie", "mech_infantry": "Inf. mécanisée", "artillery": "Artillerie",
             "defense": "Défense sol-air", "observation": "Reconnaissance", "air": "Aérien", "ew": "Guerre électr.",
             "supply": "Soutien", "fort": "Position fortifiée", "inconnu": "Non identifié"}


def _table(colonnes: list[str], etirer: int = 0) -> QTableWidget:
    t = QTableWidget(0, len(colonnes))
    t.setHorizontalHeaderLabels(colonnes)
    t.verticalHeader().hide()
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.setWordWrap(False)
    h = t.horizontalHeader()
    h.setMinimumSectionSize(28)
    for i in range(len(colonnes)):
        h.setSectionResizeMode(i, QHeaderView.Stretch if i == etirer else QHeaderView.ResizeToContents)
    # la table prend la largeur du panneau (jamais plus) : rien n'est coupé à droite, même à 1280 px
    t.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
    t.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    return t


def _ajuster_hauteur(t: QTableWidget, maxi: int) -> None:
    """Hauteur exacte : en-tête + lignes (bornée), pour ne jamais masquer la dernière ligne."""
    lignes = sum(t.rowHeight(r) for r in range(t.rowCount())) or t.verticalHeader().defaultSectionSize()
    t.setFixedHeight(min(maxi, t.horizontalHeader().sizeHint().height() + lignes + 2 * t.frameWidth() + 2))


def _cellule(texte: str, couleur: str | None = None, donnee=None, gras: bool = False) -> QTableWidgetItem:
    it = QTableWidgetItem(texte)
    if couleur:
        it.setForeground(QColor(couleur))
    if gras:
        f = it.font()
        f.setBold(True)
        it.setFont(f)
    if donnee is not None:
        it.setData(Qt.UserRole, donnee)
    return it


class PanneauOrdres(QWidget):
    """Ordres du tour : unité, ordre, cible, statut (prêt / transmis / accepté / refusé) ; annulation possible tant
    que les ordres n'ont pas été transmis (l'Arbitre n'offre pas de retrait d'un ordre déjà reçu)."""

    annuler = Signal(str)
    selectionner = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.vide = QLabel("Aucun ordre préparé. Sélectionnez une unité, puis clic droit sur la carte "
                           "(Ctrl + clic droit sur une piste pour tirer).", objectName="sous_titre")
        self.vide.setWordWrap(True)
        lay.addWidget(self.vide)
        # colonne d'annulation EN PREMIER : toujours visible, même quand le panneau est étroit
        self.table = _table(["", "Unité", "Ordre", "Cellule", "Statut"], etirer=1)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
        self.table.setColumnWidth(0, 34)
        self.table.setMinimumHeight(120)
        self.table.cellClicked.connect(lambda r, _c: self.selectionner.emit(self.table.item(r, 1).data(Qt.UserRole)))
        lay.addWidget(self.table)
        self.detail = QLabel("", objectName="sous_titre")
        self.detail.setWordWrap(True)
        lay.addWidget(self.detail)

    def definir(self, lignes: list[dict], annulable: bool) -> None:
        """`lignes` : {uid, unite, ordre, cible, statut, message}."""
        self.vide.setVisible(not lignes)
        self.table.setVisible(bool(lignes))
        self.table.setRowCount(len(lignes))
        refus = []
        for r, l in enumerate(lignes):
            libelle, couleur = STATUTS_ORDRE.get(l["statut"], (l["statut"], None))
            nom = _cellule(l["unite"], donnee=l["uid"])
            nom.setToolTip(l["unite"])
            self.table.setItem(r, 1, nom)
            self.table.setItem(r, 2, _cellule(LIBELLES_ORDRE.get(l["ordre"], l["ordre"])))
            self.table.setItem(r, 3, _cellule("—" if l["cible"] is None else str(l["cible"])))
            self.table.setItem(r, 4, _cellule(libelle, couleur, gras=True))
            if annulable and l["statut"] == "pret":
                b = QPushButton("×")
                b.setToolTip(f"Annuler l'ordre de {l['unite']} (avant transmission)")
                b.setStyleSheet(f"font-size:16px; font-weight:700; color:{style.ROUGE_HOSTILE}; padding:0;")
                b.setFixedSize(28, 24)
                b.clicked.connect(lambda _=False, uid=l["uid"]: self.annuler.emit(uid))
                self.table.setCellWidget(r, 0, b)
            else:
                self.table.removeCellWidget(r, 0)
                self.table.setItem(r, 0, _cellule(""))
            if l["statut"] == "refuse" and l.get("message"):
                refus.append(f"⛔ <b>{l['unite']}</b> : {l['message']}")
        self.table.resizeRowsToContents()
        _ajuster_hauteur(self.table, 280)
        self.detail.setText("<br>".join(refus))
        self.detail.setVisible(bool(refus))


class PanneauContacts(QWidget):
    """Pistes adverses transmises par l'Arbitre : identifiant pseudonyme, type perçu, position estimée,
    précision, ancienneté et confiance. Un clic recentre la carte sur la piste."""

    selectionner = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.vide = QLabel("Aucun contact : vos capteurs n'ont détecté aucune unité adverse.", objectName="sous_titre")
        self.vide.setWordWrap(True)
        lay.addWidget(self.vide)
        # 4 colonnes lisibles dans un panneau étroit : la qualité de la piste est regroupée (précision · âge · confiance)
        self.table = _table(["Piste", "Cellule", "Qualité"], etirer=0)
        self.table.cellClicked.connect(lambda r, _c: self.selectionner.emit(int(self.table.item(r, 1).data(Qt.UserRole))))
        lay.addWidget(self.table)
        self.legende = QLabel("Qualité : imprécision (± cellules) · ancienneté (T−n) · confiance. "
                              "Cliquez une piste pour la centrer.", objectName="sous_titre")
        self.legende.setWordWrap(True)
        lay.addWidget(self.legende)

    def definir(self, pistes: list[dict], tour: int) -> None:
        pistes = sorted(pistes, key=lambda p: (tour - (p.get("tour_observation") or tour), p.get("precision_cellules", 0)))
        self.vide.setVisible(not pistes)
        self.table.setVisible(bool(pistes))
        self.legende.setVisible(bool(pistes))
        self.table.setRowCount(len(pistes))
        for r, p in enumerate(pistes):
            age = tour - (p.get("tour_observation") or tour)
            conf = p.get("confiance")
            prec = int(p.get("precision_cellules", 0))
            qualite = " · ".join(x for x in ("exacte" if prec == 0 else f"±{prec}",
                                             "ce tour" if age <= 0 else f"T−{age}",
                                             None if conf is None else f"{float(conf):.0f} %") if x)
            couleur = style.VERT_RADAR if (prec == 0 and age <= 0) else (style.MUTED if age > 1 else style.OR_TACTIQUE)
            type_percu = NOMS_TYPE.get(p.get("type") or "inconnu", p.get("type") or "?")
            ident = _cellule("#" + str(p["id"]).replace("piste-", "")[:5] + "\n" + type_percu,
                             style.ROUGE_HOSTILE if p["camp"] == "red" else style.BLEU_AMI)
            ident.setToolTip(f"Piste {p['id']} (identifiant pseudonyme, stable d'un tour à l'autre) — {type_percu}")
            self.table.setItem(r, 0, ident)
            self.table.setItem(r, 1, _cellule(str(p["hex_id"]), donnee=int(p["hex_id"])))
            self.table.setItem(r, 2, _cellule(qualite.replace(" · ", "\n", 1), couleur))
        self.table.resizeRowsToContents()
        _ajuster_hauteur(self.table, 320)


class PanneauMission(QWidget):
    """Mission et objectifs autorisés pour le camp (bloc `briefing` de l'état perçu). La présence de NOS unités
    sur un objectif est déduite de nos seules positions ; l'occupation adverse n'est jamais affichée."""

    selectionner = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.mission = QLabel("—", objectName="sous_titre")
        self.mission.setWordWrap(True)
        self.mission.setTextFormat(Qt.RichText)
        lay.addWidget(self.mission)
        self.boite = QVBoxLayout()
        self.boite.setSpacing(4)
        lay.addLayout(self.boite)

    def definir(self, briefing: dict, hex_amis: set[int], posture: str = "") -> None:
        mission = (briefing or {}).get("mission") or ""
        objectifs = (briefing or {}).get("objectifs") or []
        texte = mission or "Aucune mission rédigée par le scénario pour votre camp : suivez les ordres de l'Arbitre."
        if posture:
            texte += f"<br><span style='color:{style.OR_TACTIQUE}'>Posture : {posture}</span>"
        self.mission.setText(texte)
        while self.boite.count():
            it = self.boite.takeAt(0)
            if it.widget():
                it.widget().setParent(None)
        for o in objectifs:
            tenu = o["hex"] in hex_amis
            etat = (f"<span style='color:{style.VERT_RADAR}'>nos forces présentes</span>" if tenu
                    else f"<span style='color:{style.MUTED}'>nos forces absentes</span>")
            requis = f" · tenir {o['tours_requis']} tours" if o.get("tours_requis") else ""
            b = QPushButton(objectName="fiche_objectif")
            b.setToolTip("Centrer la carte sur l'objectif")
            b.setFlat(True)
            b.setCursor(Qt.PointingHandCursor)
            lbl = QLabel(f"<b style='color:{style.OR_TACTIQUE}'>◎ {o.get('description') or 'Objectif'}</b><br>"
                         f"cellule {o['hex']} · valeur {o.get('valeur', '—')}{requis} · {etat}")
            lbl.setWordWrap(True)
            lbl.setTextFormat(Qt.RichText)
            lbl.setAttribute(Qt.WA_TransparentForMouseEvents)
            bl = QVBoxLayout(b)
            bl.setContentsMargins(6, 4, 6, 4)
            bl.addWidget(lbl)
            b.setMinimumHeight(lbl.sizeHint().height() + 12)
            b.clicked.connect(lambda _=False, h=int(o["hex"]): self.selectionner.emit(h))
            self.boite.addWidget(b)


def synthese_forces_percue(unites: list[dict], camp: str) -> tuple[dict, dict, dict]:
    """(amies, adverses, indicateurs) au format de `tableau_bord.EtatForces`, à partir de l'état perçu seul."""
    propres = [u for u in unites if not u.get("contact") and u["camp"] == camp]
    pistes = [u for u in unites if u.get("contact")]
    categories = {}
    for cle, libelle, _types in CATEGORIES:
        membres = [u for u in propres if CATEGORIE_DE.get(u["type"]) == cle]
        if membres:
            sante = sum(max(0.0, float(u["stats"].get("Santé", 100))) for u in membres) / len(membres)
            categories[cle] = {"libelle": libelle, "sante": sante}
    actives = [u for u in propres if u["stats"].get("Santé", 100) > 0]
    amies = {"camp": camp, "estime": False, "categories": categories, "contacts": 0}
    adverses = {"camp": "red" if camp == "blue" else "blue", "estime": True, "categories": {}, "contacts": len(pistes)}
    moy = lambda cle: (sum(float(u["stats"].get(cle, 100)) for u in actives) / len(actives)) if actives else 0.0  # noqa: E731
    indicateurs = {"actives": len(actives), "total": len(propres), "pertes": len(propres) - len(actives),
                   "sante": moy("Santé"), "munitions": moy("Munitions"), "carburant": moy("Carburant"),
                   "contacts": len(pistes)}
    return amies, adverses, indicateurs


def ligne_kpi(*widgets: QWidget, colonnes: int = 2) -> QWidget:
    """Indicateurs en grille (2 colonnes) : le panneau de suivi reste étroit, la fenêtre tient dans 1280 px."""
    w = QWidget()
    g = QGridLayout(w)
    g.setContentsMargins(0, 0, 0, 0)
    g.setSpacing(8)
    for i, x in enumerate(widgets):
        g.addWidget(x, i // colonnes, i % colonnes)
    for c in range(colonnes):
        g.setColumnStretch(c, 1)
    return w
