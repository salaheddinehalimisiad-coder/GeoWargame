"""Tableau de bord « Résultats du combat » (fin de partie, y compris par forfait ou double forfait).

`bilan_vue` (pur, appelé par l'Arbitre / serveur) construit les données à afficher POUR une vue donnée en réutilisant
les indicateurs du débriefing (`bilan.indicateurs`) et leur filtre de brouillard de guerre
(`pages_siad.valeur_indicateur_vue`) : un camp ne voit de l'adversaire que les pertes constatées. Les postes
n'affichent que ce que l'Arbitre leur envoie. `DialogueResultats` est la fenêtre Qt (poste joueur et Arbitre).
"""
from __future__ import annotations

NOMS = {"blue": "Bleu", "red": "Rouge"}


def bilan_vue(partie, vue_camp: str | None, compteurs: dict | None = None) -> dict:
    """Données du tableau de bord pour la vue `vue_camp` (None = Arbitre, vérité terrain)."""
    from wargame.moteur.bilan import indicateurs
    from wargame.ui.pages_siad import DEFINITIONS_INDICATEURS, INDICATEURS, SECTIONS_DEBRIEF, valeur_indicateur_vue
    ind = indicateurs(partie)
    libelles = dict(INDICATEURS)
    sections = []
    for titre, cles in SECTIONS_DEBRIEF:
        lignes = [{"cle": k, "libelle": libelles[k], "periode": DEFINITIONS_INDICATEURS[k][1],
                   "blue": valeur_indicateur_vue(partie, ind, k, "blue", vue_camp),
                   "red": valeur_indicateur_vue(partie, ind, k, "red", vue_camp)} for k in cles]
        sections.append({"titre": titre, "lignes": lignes})
    colonnes = {c: (NOMS[c] if vue_camp in (None, c) else f"{NOMS[c]} (perçu)") for c in ("blue", "red")}
    tours = f"{min(partie.tour, partie.tour_max)}/{partie.tour_max}"
    return {"vue": vue_camp, "tours": tours, "heure": partie.heure, "colonnes": colonnes, "sections": sections,
            "expirations": dict(compteurs or {})}


def DialogueResultats(res: dict, parent=None):
    """Fenêtre non modale « Résultats du combat » à partir de l'objet de résultat (avec son `bilan`)."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import (QDialog, QFrame, QGridLayout, QHeaderView, QLabel, QPushButton,
                                   QTableWidget, QTableWidgetItem, QVBoxLayout)

    from wargame.ui.overlay_alerte import PALETTES, textes_resultat
    t = textes_resultat(res)
    accent = PALETTES[t["palette"]][1]
    bilan = res.get("bilan") or {}
    dlg = QDialog(parent)
    dlg.setObjectName("dialogue_resultats")
    dlg.setWindowTitle("Résultats du combat")
    dlg.setAttribute(Qt.WA_DeleteOnClose)
    dlg.setStyleSheet("#dialogue_resultats { background: #0b1220; } QLabel { color: #e5e7eb; }"
                      " QTableWidget { background: #111827; color: #e5e7eb; gridline-color: #1f2937; }"
                      " QHeaderView::section { background: #1f2937; color: #e5e7eb; padding: 6px; border: none; }")
    lay = QVBoxLayout(dlg)
    lay.setContentsMargins(24, 20, 24, 20)
    lay.setSpacing(12)
    entete = QFrame(objectName="entete_resultats")
    entete.setStyleSheet(f"#entete_resultats {{ border: 1px solid {accent}; border-radius: 14px;"
                         " background: rgba(255,255,255,0.03); }")
    e = QVBoxLayout(entete)
    titre = QLabel(f"{t['icone']}  {t['titre']}")
    titre.setObjectName("titre_resultats")
    titre.setStyleSheet(f"font-size: 24px; font-weight: 800; color: {accent};")
    sous = QLabel(t["sous_titre"])
    sous.setStyleSheet("font-size: 16px; font-weight: 700;")
    motif = QLabel(res.get("motif", ""))
    motif.setWordWrap(True)
    for w in (titre, sous, motif):
        e.addWidget(w)
    lay.addWidget(entete)

    # cartes de synthèse
    cartes = QGridLayout()
    cpt = res.get("compteurs") or bilan.get("expirations") or {}
    vq = res.get("vainqueur")
    infos = [("Vainqueur", f"Camp {NOMS.get(vq, vq)}" if vq else "Aucun"),
             ("Expirations Bleu", str(cpt.get("blue", 0))), ("Expirations Rouge", str(cpt.get("red", 0))),
             ("Tours joués", bilan.get("tours", "—")), ("Heure de fin (simulée)", bilan.get("heure", "—")),
             ("Fin de partie", (res.get("fin_a") or "").replace("T", " ")[:19])]
    for i, (lib, val) in enumerate(infos):
        c = QFrame(objectName=f"carte_{i}")
        c.setStyleSheet(f"#carte_{i} {{ background: #111827; border: 1px solid #1f2937; border-radius: 10px; }}")
        v = QVBoxLayout(c)
        l1 = QLabel(lib)
        l1.setStyleSheet("color: #9ca3af; font-size: 12px;")
        l2 = QLabel(val)
        l2.setStyleSheet("font-size: 18px; font-weight: 700;")
        v.addWidget(l1)
        v.addWidget(l2)
        cartes.addWidget(c, i // 3, i % 3)
    lay.addLayout(cartes)

    # indicateurs du combat (débriefing filtré pour la vue)
    cols = bilan.get("colonnes") or {"blue": "Bleu", "red": "Rouge"}
    sections = bilan.get("sections") or []
    n = sum(1 + len(s["lignes"]) for s in sections)
    tab = QTableWidget(n, 4)
    tab.setObjectName("table_resultats")
    tab.setHorizontalHeaderLabels(["Indicateur", cols["blue"], cols["red"], "Période"])
    tab.verticalHeader().setVisible(False)
    tab.setEditTriggers(QTableWidget.NoEditTriggers)
    r = 0
    for s in sections:
        it = QTableWidgetItem(s["titre"].upper())
        it.setForeground(QColor(accent))
        f = it.font()
        f.setBold(True)
        it.setFont(f)
        tab.setItem(r, 0, it)
        tab.setSpan(r, 0, 1, 4)
        r += 1
        for ligne in s["lignes"]:
            for c, v in enumerate((ligne["libelle"], ligne["blue"], ligne["red"], ligne["periode"])):
                tab.setItem(r, c, QTableWidgetItem(str(v)))
            r += 1
    tab.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
    for c in (1, 2, 3):
        tab.horizontalHeader().setSectionResizeMode(c, QHeaderView.ResizeToContents)
    lay.addWidget(tab, 1)
    if bilan.get("vue") is not None:
        note = QLabel("Colonne adverse : seules les pertes constatées par vos forces sont connues (brouillard de "
                      "guerre).")
        note.setStyleSheet("color: #9ca3af; font-size: 12px;")
        lay.addWidget(note)
    fermer = QPushButton("Fermer")
    fermer.clicked.connect(dlg.close)
    lay.addWidget(fermer, alignment=Qt.AlignRight)
    dlg.resize(900, 680)
    return dlg
