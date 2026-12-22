"""Pages centrales « Analyse » et « Rapports & REX » extraites de MainWindow."""
from __future__ import annotations

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QListWidget,
                               QListWidgetItem, QPushButton, QScrollArea, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from wargame.moteur import synthese
from wargame.moteur.bilan import COMPOSANTES_CDA, indicateurs
from wargame.moteur.journal import TypeEvt, visible_par
from wargame.moteur.partie import Partie, Phase
from wargame.moteur.pedagogie import analyser_ecarts, taux_atteinte
from wargame.moteur.roe import LIBELLES_ROE
from wargame.ui import style
from wargame.ui import tableau_bord as tbd
from wargame.ui.panneau_bas import DelegueHtml, ligne_journal

def valeur_indicateur_vue(p, ind: dict, cle: str, camp: str, vue_camp: str | None) -> str:
    """Valeur d'un indicateur de bilan telle que la vue a le droit de la connaître.
    Vue Arbitre (None) ou camp de la vue : valeur réelle. Camp ADVERSE en vue filtrée : jamais la vérité terrain —
    seules les pertes constatées (annoncées au journal du camp, évaluation des dommages) sont connues ; le reste est
    « Non connu ». `indicateurs(p)` est calculé sur la vérité terrain : ce filtre est donc indispensable."""
    if vue_camp is None or camp == vue_camp:
        return str(ind[camp][cle])
    if cle == "unites_detruites":
        return f"{synthese.pertes(p, camp, vue_camp)} (constatées)"
    return "Non connu"


INDICATEURS = [
    ("unites_initiales", "Unités engagées"),
    ("unites_detruites", "Unités détruites"),
    ("sante_moyenne", "Santé moyenne"),
    ("ordres", "Ordres donnés"),
    ("ordres_par_tour", "Charge décisionnelle (ordres / tour)"),
    ("cellules_parcourues", "Cellules parcourues"),
    ("detections", "Détections"),
    ("engagements", "Engagements"),
    ("objectifs_tenus", "Points d'objectif tenus"),
    ("cda", "Charge Décisionnelle Abstraite — CDA moyenne (0–100)"),
    ("cda_max", "CDA — pic"),
    ("disponibilite_pct", "Disponibilité relative (%)"),
    ("observation_pct", "Capacité d'observation (% zone)"),
    ("mobilite_pct", "Mobilité relative (%)"),
]


# Traçabilité de chaque indicateur de bilan (`bilan.indicateurs`) : définition, période, source.
DEFINITIONS_INDICATEURS = {
    "unites_initiales": ("Unités du camp au début de la partie.", "constant", "ordre de bataille du scénario"),
    "unites_detruites": ("Unités du camp dont la santé est tombée à 0.", "cumul", "état des unités"),
    "sante_moyenne": ("Santé moyenne des unités du camp (%), détruites comprises.", "instantané", "état des unités"),
    "disponibilite_pct": ("Part des unités encore actives (%).", "instantané", "état des unités"),
    "cellules_parcourues": ("Cellules franchies par les unités du camp.", "cumul", "journal des mouvements"),
    "mobilite_pct": ("Mobilité relative des unités actives (%).", "instantané", "sous-systèmes de mobilité"),
    "detections": ("Détections réalisées par les capteurs du camp.", "cumul", "journal des détections"),
    "observation_pct": ("Part de la zone couverte par les capteurs du camp (%).", "instantané", "état perçu du camp"),
    "engagements": ("Tirs et engagements initiés par le camp.", "cumul", "journal des engagements"),
    "objectifs_tenus": ("Valeur des objectifs occupés par une unité du camp AU TOUR COURANT (présence "
                        "momentanée, pas l'évaluation d'un objectif de fin d'exercice).", "instantané",
                        "positions des unités"),
    "ordres": ("Ordres posés par le camp depuis le début de la partie.", "cumul", "journal des ordres"),
    "ordres_par_tour": ("Ordres posés rapportés au nombre de tours joués.", "moyenne", "journal des ordres"),
    "cda": ("Charge Décisionnelle Abstraite moyenne (0–100), indicateur de simulation non clinique.", "moyenne",
            "historique des tours (CdC § 9.1)"),
    "cda_max": ("Valeur maximale de la CDA atteinte pendant la session.", "maximum", "historique des tours"),
}
# Débriefing structuré (mission, opérations, décisions) ; chaque clé appartient à une seule section
SECTIONS_DEBRIEF = [
    ("Mission et objectifs", ["objectifs_tenus"]),
    ("Bilan opérationnel", ["unites_initiales", "unites_detruites", "sante_moyenne", "disponibilite_pct",
                            "cellules_parcourues", "mobilite_pct", "detections", "observation_pct", "engagements"]),
    ("Bilan décisionnel", ["ordres", "ordres_par_tour", "cda", "cda_max"]),
]


def construire_debrief(table: QTableWidget) -> dict[str, int]:
    """Lignes du débriefing : un intitulé de section puis ses indicateurs (libellé, période, définition et source en
    info-bulle). Renvoie la ligne de chaque indicateur."""
    libelles = dict(INDICATEURS)
    n = sum(1 + len(cles) for _t, cles in SECTIONS_DEBRIEF)
    table.setRowCount(n)
    lignes, r = {}, 0
    for titre, cles in SECTIONS_DEBRIEF:
        it = QTableWidgetItem(titre.upper())
        it.setForeground(QColor(style.CYAN))
        f = it.font()
        f.setBold(True)
        it.setFont(f)
        it.setFlags(Qt.ItemIsEnabled)
        table.setItem(r, 0, it)
        table.setSpan(r, 0, 1, table.columnCount())
        r += 1
        for cle in cles:
            definition, periode, source = DEFINITIONS_INDICATEURS[cle]
            lib = QTableWidgetItem(libelles[cle])
            lib.setToolTip(f"{definition}\nPériode : {periode} · Source : {source}")
            table.setItem(r, 0, lib)
            per = QTableWidgetItem(periode)
            per.setForeground(QColor(style.MUTED))
            per.setToolTip(f"Source : {source}")
            table.setItem(r, 3, per)
            lignes[cle] = r
            r += 1
    return lignes


def creer_table_lecture(rows: int, cols: list[str]) -> QTableWidget:
    t = QTableWidget(rows, len(cols))
    t.setHorizontalHeaderLabels(cols)
    t.verticalHeader().hide()
    t.setAlternatingRowColors(True)
    t.setEditTriggers(QTableWidget.NoEditTriggers)
    t.setSelectionMode(QTableWidget.NoSelection)
    t.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
    for c in range(1, len(cols)):
        t.horizontalHeader().setSectionResizeMode(c, QHeaderView.ResizeToContents)
    return t


class PageAnalyse(QScrollArea):
    """Page centrale d'analyse : KPIs, courbes CDA(t), composantes CDA, potentiel et tableau."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        inner = QWidget(objectName="page_centrale")
        g = QGridLayout(inner)
        g.setContentsMargins(12, 12, 12, 12)
        g.setSpacing(10)

        bandeau = QWidget()
        hb = QHBoxLayout(bandeau)
        hb.setContentsMargins(0, 0, 0, 0)
        self.kpi = {k: tbd.CarteKPI(l, ic) for k, l, ic in (
            ("tours", "Tours joués", "⏱"),
            ("ordres", "Ordres donnés", "☷"),
            ("engagements", "Engagements", "✸"),
            ("detections", "Détections", "◉"),
            ("cda", "CDA moyenne", "◈"),
        )}
        for k in self.kpi.values():
            cadre = QFrame(objectName="tb_carte")
            lc = QVBoxLayout(cadre)
            lc.setContentsMargins(8, 4, 8, 4)
            lc.addWidget(k)
            cadre.setFixedHeight(62)
            hb.addWidget(cadre, 1)
        g.addWidget(bandeau, 0, 0, 1, 2)

        self.graphe_cda = tbd.GraphiqueLignes(y_max=100, suffixe="")
        g.addWidget(tbd.Carte("Charge Décisionnelle Abstraite — CDA(t), CdC § 9.1", self.graphe_cda), 1, 0)
        self.barres_cda = tbd.GraphiqueBarres(y_max=1.0)
        g.addWidget(tbd.Carte("Composantes de la CDA — dernier tour", self.barres_cda), 1, 1)
        self.graphe_potentiel = tbd.GraphiqueLignes()
        g.addWidget(tbd.Carte("Potentiel de combat (% de l'initial)", self.graphe_potentiel), 2, 0)

        self.table = creer_table_lecture(len(INDICATEURS), ["Indicateur", "ANP (Bleu)", "FH (Rouge)"])
        for i, (_, l) in enumerate(INDICATEURS):
            self.table.setItem(i, 0, QTableWidgetItem(l))
        g.addWidget(tbd.Carte("Indicateurs de débriefing", self.table), 2, 1)
        for r in (1, 2):
            g.setRowMinimumHeight(r, 280)
        self.setWidget(inner)

    def rafraichir(self, p: Partie, vue_camp: str | None, camp_ami: str) -> None:
        ind = indicateurs(p)
        camps = ("blue", "red") if vue_camp is None else (vue_camp,)
        coul = {"blue": style.BLEU_AMI, "red": style.ROUGE_HOSTILE}
        self.graphe_cda.definir([(synthese.NOMS_CAMP[c], coul[c], [(s["tour"], s["cda"]) for s in ind[c]["cda_serie"]])
                                 for c in camps])
        self.barres_cda.definir(["Événements", "Informations", "Incertitude", "Options", "Temps"],
                                [(synthese.NOMS_CAMP[c], coul[c],
                                  [ind[c]["cda_serie"][-1][k] if ind[c]["cda_serie"] else 0 for k in COMPOSANTES_CDA])
                                 for c in camps])
        self.graphe_potentiel.definir([(synthese.NOMS_CAMP[c], coul[c], pts)
                                       for c, pts in synthese.serie_potentiel(p, vue_camp).items()])
        for i, (k, _) in enumerate(INDICATEURS):
            for j, c in enumerate(("blue", "red"), start=1):
                txt = valeur_indicateur_vue(p, ind, k, c, vue_camp)
                self.table.setItem(i, j, QTableWidgetItem(txt))
        a = ind[camp_ami]
        tours = max(0, p.tour - 1 if p.phase == Phase.ORDRES else p.tour)
        for k, v in (("tours", f"{tours}/{p.tour_max}"), ("ordres", a["ordres"]), ("engagements", a["engagements"]),
                     ("detections", a["detections"]), ("cda", f"{a['cda']:.0f}")):
            self.kpi[k].definir(str(v))


# Chronologie : pictogramme et libellé par nature d'événement (le détail technique reste en info-bulle)
NATURES_CHRONO = {
    TypeEvt.DECISION: ("✔", "Décision"), TypeEvt.ENGAGEMENT: ("⚔", "Engagement"), TypeEvt.PERTE: ("✖", "Perte"),
    TypeEvt.EVENEMENT: ("◆", "Événement"), TypeEvt.SYSTEME: ("⚑", "Commandement"),
}


def nature_chrono(e) -> tuple[str, str]:
    if "ROE" in e.message or "Commandement" in e.message:
        return "⚠", "ROE / autorisation"
    if "Objectif" in e.message or "objectif" in e.message:
        return "◎", "Objectif"
    return NATURES_CHRONO.get(e.type, ("•", e.type.value.capitalize()))


class PageRapports(QScrollArea):
    """Page centrale de rapports : REX HTML, export JSON, chronologie des décisions et objectifs pédagogiques."""
    # indice (dans le journal) d'un événement de la chronologie : la fenêtre ouvre le rejeu à l'état correspondant
    evenementChoisi = Signal(int)

    def __init__(self, on_exporter_html, on_exporter_json, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.dernier_rex = None
        inner = QWidget(objectName="page_centrale")
        g = QGridLayout(inner)
        g.setContentsMargins(12, 12, 12, 12)
        g.setSpacing(10)

        self.meta = QLabel("Aucune partie.", objectName="mono")
        self.meta.setWordWrap(True)
        self.meta.setTextFormat(Qt.RichText)
        self.meta.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        actions = QWidget()
        la = QVBoxLayout(actions)
        la.setContentsMargins(0, 0, 0, 0)
        la.addWidget(self.meta)
        b1 = QPushButton("▤  Générer le rapport REX / AAR (HTML)…", objectName="primaire")
        b1.clicked.connect(on_exporter_html)
        b2 = QPushButton("{ }  Exporter le journal brut (JSON)…")
        b2.clicked.connect(on_exporter_json)
        self.b_ouvrir_rex = QPushButton("↗  Ouvrir le dernier rapport généré")
        self.b_ouvrir_rex.setEnabled(False)
        self.b_ouvrir_rex.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.dernier_rex))))
        for b in (b1, b2, self.b_ouvrir_rex):
            la.addWidget(b)
        la.addStretch(1)
        g.addWidget(tbd.Carte("Rapport de retour d'expérience (REX)", actions), 0, 0)

        self.chrono = QListWidget(objectName="console")
        self.chrono.setItemDelegate(DelegueHtml(self.chrono, retour_ligne=True))
        self.chrono.setWordWrap(True)
        self.chrono.setResizeMode(QListWidget.Adjust)            # hauteurs recalculées quand la largeur change
        self.chrono.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.chrono.setToolTip("Double-clic : revoir la carte à cet instant (rejeu)")
        self.chrono.itemDoubleClicked.connect(
            lambda it: self.evenementChoisi.emit(int(it.data(Qt.UserRole))) if it.data(Qt.UserRole) is not None
            else None)
        carte_chrono = tbd.Carte("Chronologie des décisions clés", self.chrono)
        aide = QLabel("double-clic : rejeu à cet instant", objectName="sous_titre")
        carte_chrono.ajouter_entete(aide)
        g.addWidget(carte_chrono, 0, 1, 2, 1)

        self.synthese = QLabel("", objectName="sous_titre")
        self.synthese.setWordWrap(True)
        self.synthese.setTextFormat(Qt.RichText)
        self.synthese.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        g.addWidget(tbd.Carte("Synthèse de l'exercice", self.synthese), 1, 0)

        self.table_peda = creer_table_lecture(0, ["Objectif pédagogique", "Mesuré", "Attendu", "Écart"])
        self.table_peda.setWordWrap(True)
        self.carte_peda = tbd.Carte("Objectifs pédagogiques — analyse des écarts (CdC § 14)", self.table_peda)
        g.addWidget(self.carte_peda, 2, 0, 1, 2)
        g.setRowMinimumHeight(2, 230)
        g.setColumnStretch(0, 2)
        g.setColumnStretch(1, 3)
        self.setWidget(inner)

    def rafraichir(self, p: Partie, vue_camp: str | None, camp_ami: str, nom_scenario: str) -> None:
        vainqueur = p.objectif_rempli()
        issue = (f"Victoire {synthese.NOMS_CAMP.get(vainqueur, vainqueur)} (tenue d'objectif)" if vainqueur
                 else "Partie terminée" if p.terminee() else "Partie en cours")
        res = getattr(p, "resultat_final", None)
        if res is not None:
            issue = ("DOUBLE FORFAIT — AUCUN VAINQUEUR" if res.type == "double_forfait"
                     else f"Victoire {synthese.NOMS_CAMP.get(res.vainqueur, res.vainqueur)} par forfait")
        self.meta.setText(
            f"<b>Scénario</b> : {nom_scenario}<br><b>Tour</b> : {min(p.tour, p.tour_max)}/{p.tour_max}"
            f" · {p.heure}<br><b>Posture</b> : {LIBELLES_ROE[p.posture_roe]}<br><b>Issue</b> : {issue}<br>"
            f"<b>Événements journalisés</b> : {len(p.journal.evenements)}")
        self.chrono.clear()
        from html import escape
        from wargame.moteur.journal import etiquette_tour, texte_pour
        from wargame.ui.panneau_bas import couleur_evenement
        # décisions clés : décisions validées, engagements, pertes, ROE / autorisations, objectifs et événements du
        # scénario. Les ordres élémentaires (mouvements) restent consultables dans l'onglet Journal.
        for i, e in enumerate(p.journal.evenements):
            if not visible_par(e, vue_camp):
                continue
            if not (e.type in (TypeEvt.DECISION, TypeEvt.ENGAGEMENT, TypeEvt.PERTE, TypeEvt.EVENEMENT)
                    or "ROE" in e.message or "Objectif" in e.message):
                continue
            icone, nature = nature_chrono(e)
            quand = "fin d'exercice" if etiquette_tour(e, p.tour_max) == "FIN" else \
                f"T{e.tour:02d} · {synthese.heure_tour(p, e.tour)}"
            message = texte_pour(e, vue_camp, p.tour_max)
            brut, _riche = ligne_journal(e, vue_camp, p.tour_max)
            it = QListWidgetItem(f"{quand} — {nature} : {message}")
            it.setData(DelegueHtml.ROLE_HTML,
                       f"<span style='color:{style.DIM}'>{escape(quand)}</span>&nbsp;&nbsp;"
                       f"<span style='color:{couleur_evenement(e)}'>{icone} <b>{escape(nature)}</b></span>"
                       f"&nbsp;— {escape(message)}")
            it.setToolTip(f"Détail technique : {brut} (type {e.type.value}, phase {e.phase})\n"
                          "Double-clic : revoir la carte à cet instant")
            it.setData(Qt.UserRole, i)
            self.chrono.addItem(it)
        self._maj_objectifs_pedagogiques(p, vue_camp)
        ind = indicateurs(p)
        a = ind[camp_ami]
        self.synthese.setText(
            f"{synthese.NOMS_CAMP[camp_ami]} : {a['unites_detruites']}/{a['unites_initiales']} unités perdues, "
            f"santé moyenne {a['sante_moyenne']} %, {a['ordres']} ordres ({a['ordres_par_tour']} / tour), "
            f"CDA moyenne {a['cda']} (pic {a['cda_max']}).<br>"
            f"Contrôle instantané des objectifs (tour courant) : {synthese.controle_objectifs(p, camp_ami):.0f} % "
            f"de la valeur.")

    def _maj_objectifs_pedagogiques(self, p: Partie, vue_camp: str | None) -> None:
        objs = [o for o in getattr(p, "objectifs_pedagogiques", [])
                if vue_camp is None or o.camp == vue_camp]
        res = analyser_ecarts(p, objs)
        self.table_peda.setRowCount(len(res))
        for i, r in enumerate(res):
            # provisoire : pendant la partie, le résultat peut encore changer (objectif de fin d'exercice, moyenne,
            # cumul non dépassé) — affiché « en cours », jamais comme définitivement atteint
            non_eval = r.get("non_evaluable", False)
            if non_eval:
                # aucune donnée : ni atteint ni manqué (la raison est affichée dans la colonne Mesuré)
                icone, couleur = ("◌ non évaluable — ", style.MUTED)
            elif r["provisoire"]:
                icone, couleur = ("⏳ en cours — ", style.MUTED)
            else:
                icone, couleur = (("✔ ", style.VERT_RADAR) if r["atteint"] else ("✘ ", style.ROUGE_HOSTILE))
            it = QTableWidgetItem(icone + r["intitule"])
            it.setForeground(QColor(couleur))
            it.setToolTip(f"{r['definition']}\nPériode : {r['libelle_periode']}"
                          + (" — résultat provisoire tant que la partie n'est pas terminée" if r["provisoire"] else "")
                          + (f"\nNon évaluable : {r['raison_non_evaluable']}" if non_eval else "")
                          + (f"\n{r['statut']}" if r["statut"] else ""))
            self.table_peda.setItem(i, 0, it)
            mesure = QTableWidgetItem("" if r["valeur"] is None else
                                      f"{r['valeur']:g}{r['unite']}" + (" (provisoire)" if r["provisoire"] else ""))
            if r["contexte"]:
                mesure.setText(r["contexte"])
            mesure.setToolTip(f"{r['libelle']} — {r['libelle_periode']}")
            self.table_peda.setItem(i, 1, mesure)
            self.table_peda.setItem(i, 2, QTableWidgetItem(f"{r['comparateur']} {r['seuil']:g}{r['unite']}"))
            e = QTableWidgetItem("—" if r["ecart"] is None else f"{r['ecart']:+g}")
            e.setForeground(QColor(couleur))
            self.table_peda.setItem(i, 3, e)
        self.table_peda.resizeColumnToContents(1)
        titre = "Objectifs pédagogiques — analyse des écarts (CdC § 14)"
        provisoires = sum(r["provisoire"] for r in res)
        non_evaluables = sum(r.get("non_evaluable", False) for r in res)
        suffixe = ((" · aucun objectif évaluable" if non_evaluables == len(res) else
                    f" · {taux_atteinte(res):.0f} % atteints définitivement")
                   + (" (sur les objectifs évaluables)" if 0 < non_evaluables < len(res) else "")
                   + (f" · {provisoires} en cours d'évaluation" if provisoires else "")
                   + (f" · {non_evaluables} non évaluable(s)" if non_evaluables else "")) if res \
            else " · aucun objectif défini"
        self.carte_peda.titre.setText(titre + suffixe)
