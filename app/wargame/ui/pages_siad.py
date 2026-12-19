"""Pages centrales « Analyse » et « Rapports & REX » extraites de MainWindow."""
from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QListWidget,
                               QListWidgetItem, QPushButton, QScrollArea, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from wargame.moteur import synthese
from wargame.moteur.bilan import COMPOSANTES_CDA, indicateurs
from wargame.moteur.journal import TypeEvt
from wargame.moteur.partie import Partie, Phase
from wargame.moteur.pedagogie import analyser_ecarts, taux_atteinte
from wargame.moteur.roe import LIBELLES_ROE
from wargame.ui import style
from wargame.ui import tableau_bord as tbd
from wargame.ui.panneau_bas import DelegueHtml, ligne_journal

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
                txt = str(ind[c][k]) if (vue_camp is None or c == vue_camp) else "—"
                self.table.setItem(i, j, QTableWidgetItem(txt))
        a = ind[camp_ami]
        tours = max(0, p.tour - 1 if p.phase == Phase.ORDRES else p.tour)
        for k, v in (("tours", f"{tours}/{p.tour_max}"), ("ordres", a["ordres"]), ("engagements", a["engagements"]),
                     ("detections", a["detections"]), ("cda", f"{a['cda']:.0f}")):
            self.kpi[k].definir(str(v))


class PageRapports(QScrollArea):
    """Page centrale de rapports : REX HTML, export JSON, chronologie des décisions et objectifs pédagogiques."""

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
        self.chrono.setItemDelegate(DelegueHtml(self.chrono))
        g.addWidget(tbd.Carte("Chronologie des décisions clés", self.chrono), 0, 1, 2, 1)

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
        self.meta.setText(
            f"<b>Scénario</b> : {nom_scenario}<br><b>Tour</b> : {min(p.tour, p.tour_max)}/{p.tour_max}"
            f" · {p.heure}<br><b>Posture</b> : {LIBELLES_ROE[p.posture_roe]}<br><b>Issue</b> : {issue}<br>"
            f"<b>Événements journalisés</b> : {len(p.journal.evenements)}")
        self.chrono.clear()
        for e in p.journal.evenements:
            if vue_camp is not None and e.camp not in (None, vue_camp):
                continue
            if e.type in (TypeEvt.ORDRE, TypeEvt.DECISION, TypeEvt.ENGAGEMENT, TypeEvt.PERTE) \
                    or "ROE" in e.message or "Objectif" in e.message:
                brut, riche = ligne_journal(e)
                it = QListWidgetItem(brut)
                it.setData(DelegueHtml.ROLE_HTML, riche)
                self.chrono.addItem(it)
        self._maj_objectifs_pedagogiques(p, vue_camp)
        ind = indicateurs(p)
        a = ind[camp_ami]
        self.synthese.setText(
            f"{synthese.NOMS_CAMP[camp_ami]} : {a['unites_detruites']}/{a['unites_initiales']} unités perdues, "
            f"santé moyenne {a['sante_moyenne']} %, {a['ordres']} ordres ({a['ordres_par_tour']} / tour), "
            f"CDA moyenne {a['cda']} (pic {a['cda_max']}).<br>"
            f"Contrôle des objectifs : {synthese.controle_objectifs(p, camp_ami):.0f} % de la valeur.")

    def _maj_objectifs_pedagogiques(self, p: Partie, vue_camp: str | None) -> None:
        objs = [o for o in getattr(p, "objectifs_pedagogiques", [])
                if vue_camp is None or o.camp == vue_camp]
        res = analyser_ecarts(p, objs)
        self.table_peda.setRowCount(len(res))
        for i, r in enumerate(res):
            it = QTableWidgetItem(("✔ " if r["atteint"] else "✘ ") + r["intitule"])
            it.setForeground(QColor(style.VERT_RADAR if r["atteint"] else style.ROUGE_HOSTILE))
            it.setToolTip(f"{r['definition']}\n{r['statut']}")
            self.table_peda.setItem(i, 0, it)
            self.table_peda.setItem(i, 1, QTableWidgetItem(f"{r['valeur']:g}{r['unite']}"))
            self.table_peda.setItem(i, 2, QTableWidgetItem(f"{r['comparateur']} {r['seuil']:g}{r['unite']}"))
            e = QTableWidgetItem(f"{r['ecart']:+g}")
            e.setForeground(QColor(style.VERT_RADAR if r["atteint"] else style.ROUGE_HOSTILE))
            self.table_peda.setItem(i, 3, e)
        titre = "Objectifs pédagogiques — analyse des écarts (CdC § 14)"
        self.carte_peda.titre.setText(f"{titre} · {taux_atteinte(res):.0f} % atteints" if res
                                      else titre + " · aucun objectif défini")
