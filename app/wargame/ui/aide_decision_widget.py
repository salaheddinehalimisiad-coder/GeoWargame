"""Widget d'aide à la décision (SIAD), intégré au panneau « Détails ».

- Mode Déplacement : Option Alpha (rapide) et Option Bravo (sécurisée) côte à côte, badges de risque,
  score AHP, et bouton d'application directe de l'itinéraire.
- Mode Attaque : analyse pré-tir — probabilité de succès, pertes mutuelles attendues, risque sur les
  sous-systèmes et recommandation tactique.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QProgressBar, QPushButton,
                               QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

from wargame.moteur.aide_decision import AnalyseDeplacement, OptionDeplacement, PredictionCombat
from wargame.ui import style

BADGES = {"FAIBLE": "badge_faible", "MODÉRÉ": "badge_modere", "ÉLEVÉ": "badge_eleve",
          "FAVORABLE": "badge_faible", "INCERTAIN": "badge_modere", "DÉFAVORABLE": "badge_eleve",
          "IMPOSSIBLE": "badge_eleve"}


def _badge(texte: str) -> QLabel:
    b = QLabel(texte, objectName=BADGES.get(texte, "badge_modere"), alignment=Qt.AlignCenter)
    b.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
    b.setMaximumHeight(22)
    return b


def _mono(texte: str) -> QLabel:
    return QLabel(texte, objectName="mono")


class _CarteOption(QFrame):
    """Carte d'une option de déplacement."""
    appliquer = Signal(str)

    def __init__(self, option: OptionDeplacement, recommandee: bool, appliquee: bool, parent=None):
        super().__init__(parent)
        self.setObjectName("option_carte")
        self.setProperty("recommandee", "true" if recommandee else "false")
        self.code = option.code
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(4)
        nom, _, sous = option.libelle.partition(" — ")
        titre = QLabel(f"<b>{nom.replace('Option ', '').upper()}</b>")
        titre.setStyleSheet(f"color:{style.VERT_RADAR if option.code == 'alpha' else style.CYAN}; letter-spacing:1px;")
        lay.addWidget(titre)
        st = QLabel(sous, objectName="sous_titre")
        st.setWordWrap(True)
        lay.addWidget(st)
        if recommandee:
            reco = QLabel("★ RECOMMANDÉE")
            reco.setStyleSheet(f"color:{style.OR_TACTIQUE}; font-weight:bold; font-size:11px;")
            lay.addWidget(reco)
        if not option.trouve:
            lay.addWidget(QLabel("Aucun itinéraire", objectName="sous_titre"))
            lay.addStretch(1)
            return
        lay.addWidget(_badge(option.niveau_risque))
        g = QGridLayout()
        g.setHorizontalSpacing(6)
        g.setVerticalSpacing(1)
        lignes = [("Cellules", f"{option.nb_cellules}"), ("PM", f"{option.cout_pm:.1f}"),
                  ("Carb.", f"{option.carburant:.0f}%"), ("Expo.", f"{option.exposition:.0f}"),
                  ("Tours", f"{option.tours_estimes}" if option.tours_estimes >= 0 else "∞"),
                  ("Score", f"{option.score:.0f}")]
        for i, (k, v) in enumerate(lignes):
            g.addWidget(QLabel(k, objectName="sous_titre"), i, 0)
            val = _mono(v)
            val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            if k == "Score":
                val.setStyleSheet(f"color:{style.OR_TACTIQUE}; font-weight:bold;")
            g.addWidget(val, i, 1)
        lay.addLayout(g)
        self.bouton = QPushButton("✓ Ordre actif" if appliquee else "Appliquer", objectName="appliquer")
        self.bouton.setEnabled(not appliquee)
        self.bouton.setToolTip("Donner l'ordre de mouvement en suivant exactement cet itinéraire.")
        self.bouton.clicked.connect(lambda: self.appliquer.emit(self.code))
        lay.addWidget(self.bouton)


class AideDecisionWidget(QWidget):
    """Panneau compact d'aide à la décision ; émet `itineraireApplique(code)` quand le commandant
    choisit une option de déplacement."""
    itineraireApplique = Signal(str)
    decisionValidee = Signal(str)          # "deplacement:<code>" | "attaque"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.analyse: AnalyseDeplacement | None = None
        self.prediction: PredictionCombat | None = None
        self.option_appliquee: str | None = None
        self.mode = "vide"
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        # Objectif stratégique de la mission (scénario) et posture d'engagement
        self.mission = QFrame(objectName="mission")
        lm = QHBoxLayout(self.mission)
        lm.setContentsMargins(8, 6, 8, 6)
        lm.setSpacing(10)
        cible = QLabel("◎")
        cible.setStyleSheet(f"color:{style.ROUGE_HOSTILE}; font-size:24px;")
        lm.addWidget(cible, 0, Qt.AlignTop)
        self.mission_txt = QLabel("<b>Objectif stratégique</b><br>—")
        self.mission_txt.setWordWrap(True)
        lm.addWidget(self.mission_txt, 1)
        lay.addWidget(self.mission)
        self.entete = QLabel("—", objectName="sous_titre")
        self.entete.setWordWrap(True)
        lay.addWidget(self.entete)
        self.pile = QStackedWidget()
        lay.addWidget(self.pile)
        self._vide = QLabel("Clic droit sur une destination (mouvement) ou Ctrl+clic droit sur une cible "
                            "(attaque) pour obtenir une analyse.", objectName="sous_titre")
        self._vide.setWordWrap(True)
        self._page_dep = QWidget()
        self._page_att = QWidget()
        for w in (self._vide, self._page_dep, self._page_att):
            self.pile.addWidget(w)
        QVBoxLayout(self._page_dep).setContentsMargins(0, 0, 0, 0)
        QVBoxLayout(self._page_att).setContentsMargins(0, 0, 0, 0)
        self.effacer()

    # ------------------------------------------------------------ utilitaires
    @staticmethod
    def _vider(w: QWidget) -> None:
        lay = w.layout()
        while lay.count():
            it = lay.takeAt(0)
            if it.widget():
                it.widget().setParent(None)
            elif it.layout():
                sous = it.layout()
                while sous.count():
                    x = sous.takeAt(0)
                    if x.widget():
                        x.widget().setParent(None)

    def definir_mission(self, objectif: str, posture: str = "") -> None:
        self.mission.setToolTip(objectif)
        if len(objectif) > 170:                       # texte complet en info-bulle
            objectif = objectif[:170].rsplit(" ", 1)[0] + " …"
        self.mission_txt.setText(f"<b>Objectif stratégique</b><br><span style='color:{style.MUTED}'>{objectif}</span>"
                                 + (f"<br><span style='color:{style.OR_TACTIQUE}; font-size:11px'>Posture : {posture}</span>"
                                    if posture else ""))

    def _bouton_valider(self, lay, texte: str, cle: str) -> None:
        self.btn_valider = QPushButton(f"✓  {texte}", objectName="valider")
        self.btn_valider.setCursor(Qt.PointingHandCursor)
        self.btn_valider.setToolTip("Valide la décision : l'ordre est confirmé et tracé au journal (chronologie REX).")
        self.btn_valider.clicked.connect(lambda: self._valider(cle))
        lay.addWidget(self.btn_valider)

    def _valider(self, cle: str) -> None:
        self.btn_valider.setEnabled(False)
        self.btn_valider.setText("✓  Décision validée")
        self.decisionValidee.emit(cle)

    @staticmethod
    def _encadre_reco(titre: str, texte: str, couleur: str) -> QFrame:
        f = QFrame(objectName="reco")
        f.setStyleSheet(f"QFrame#reco {{ background:{style.rgba(couleur, 31)}; border:1px solid {couleur}; border-radius:5px; }}")
        h = QHBoxLayout(f)
        h.setContentsMargins(8, 6, 8, 6)
        ic = QLabel("✔" if couleur == style.VERT_RADAR else "⚠")
        ic.setStyleSheet(f"color:{couleur}; font-size:20px; border:none; background:transparent;")
        h.addWidget(ic, 0, Qt.AlignTop)
        t = QLabel(f"<span style='color:{couleur}; font-weight:bold'>{titre}</span><br>"
                   f"<span style='color:{style.INK}'>{texte}</span>")
        t.setWordWrap(True)
        t.setStyleSheet("border:none; background:transparent;")
        h.addWidget(t, 1)
        return f

    def _tableau_multicritere(self, analyse: AnalyseDeplacement) -> QWidget:
        """Matrice de décision : critères × options, meilleure valeur en vert, option active surlignée."""
        cadre = QWidget()
        g = QGridLayout(cadre)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(2)
        g.setVerticalSpacing(2)
        codes = [c for c in ("alpha", "bravo") if analyse.options[c].trouve]
        criteres = [("Exposition au feu", lambda o: o.exposition, "{:.0f}/100", min),
                    ("Coût en PM", lambda o: o.cout_pm, "{:.1f}", min),
                    ("Carburant", lambda o: o.carburant, "{:.0f} %", min),
                    ("Délai (tours)", lambda o: o.tours_estimes, "{:.0f}", min),
                    ("Score AHP", lambda o: o.score, "{:.0f}", max)]
        g.addWidget(QLabel("Critère", objectName="mc_entete"), 0, 0)
        for j, c in enumerate(codes, start=1):
            e = QLabel(c.capitalize(), objectName="mc_entete_actif" if c == self.option_appliquee else "mc_entete")
            e.setAlignment(Qt.AlignCenter)
            g.addWidget(e, 0, j)
        for i, (lib, f, fmt, best) in enumerate(criteres, start=1):
            g.addWidget(QLabel(lib, objectName="mc_critere"), i, 0)
            vals = {c: f(analyse.options[c]) for c in codes}
            meilleur = best(vals.values()) if vals else None
            for j, c in enumerate(codes, start=1):
                v = vals[c]
                cell = QLabel(fmt.format(v), objectName="mc_meilleur" if (v == meilleur and len(set(vals.values())) > 1)
                              else "mc_cellule")
                cell.setAlignment(Qt.AlignCenter)
                g.addWidget(cell, i, j)
        g.setColumnStretch(0, 2)
        for j in range(1, len(codes) + 1):
            g.setColumnStretch(j, 1)
        return cadre

    def effacer(self, message: str | None = None) -> None:
        self.mode = "vide"
        self.analyse, self.prediction, self.option_appliquee = None, None, None
        self.entete.setText("AIDE À LA DÉCISION — en attente")
        if message:
            self._vide.setText(message)
        self.pile.setCurrentWidget(self._vide)

    # ------------------------------------------------------------ déplacement
    def afficher_deplacement(self, analyse: AnalyseDeplacement, nom_unite: str,
                             appliquee: str | None = None) -> None:
        self.mode = "deplacement"
        self._nom_unite = nom_unite
        self.analyse, self.prediction = analyse, None
        self.option_appliquee = appliquee if appliquee is not None else analyse.recommandee
        self.entete.setText(f"<b style='color:{style.CYAN}'>DÉPLACEMENT</b> · {nom_unite}")
        self._vider(self._page_dep)
        lay = self._page_dep.layout()
        ligne = QHBoxLayout()
        ligne.setSpacing(6)
        self.cartes: dict[str, _CarteOption] = {}
        for code in ("alpha", "bravo"):
            c = _CarteOption(analyse.options[code], analyse.recommandee == code, self.option_appliquee == code)
            c.appliquer.connect(self._sur_appliquer)
            self.cartes[code] = c
            ligne.addWidget(c, 1)
        lay.addLayout(ligne)
        lay.addWidget(QLabel("Analyse multicritère", objectName="titre_carte"))
        lay.addWidget(self._tableau_multicritere(analyse))
        reco = analyse.option_recommandee
        if reco is not None:
            lay.addWidget(self._encadre_reco(f"Recommandation : {reco.libelle.split(' — ')[0]}",
                                             analyse.justification, style.VERT_RADAR))
        w = analyse.poids
        ahp = QLabel(f"AHP : sécurité {w.get('securite', 0):.2f} · rapidité {w.get('rapidite', 0):.2f} · "
                     f"économie {w.get('economie', 0):.2f} · CR = {analyse.ratio_coherence:.3f}", objectName="sous_titre")
        ahp.setStyleSheet(f"font-family:{style.MONO}; font-size:11px; color:{style.DIM};")
        ahp.setWordWrap(True)
        lay.addWidget(ahp)
        self._bouton_valider(lay, "Valider la décision", f"deplacement:{self.option_appliquee}")
        self.pile.setCurrentWidget(self._page_dep)

    def _sur_appliquer(self, code: str) -> None:
        self.itineraireApplique.emit(code)

    def marquer_appliquee(self, code: str) -> None:
        if self.analyse is not None:
            self.afficher_deplacement(self.analyse, self._nom_unite, appliquee=code)

    # ------------------------------------------------------------ attaque
    def afficher_attaque(self, pred: PredictionCombat, nom_att: str, nom_def: str) -> None:
        self.mode = "attaque"
        self.bandeau_roe = None
        self.prediction, self.analyse = pred, None
        self.entete.setText(f"<b style='color:{style.ROUGE_HOSTILE}'>ANALYSE PRÉ-TIR</b> · {nom_att} → {nom_def}")
        self._vider(self._page_att)
        lay = self._page_att.layout()
        self.bandeau_roe = self._bandeau_roe(pred)
        if self.bandeau_roe is not None:
            lay.addWidget(self.bandeau_roe)
        ligne = QHBoxLayout()
        ligne.addWidget(QLabel("Probabilité de succès", objectName="sous_titre"))
        ligne.addStretch(1)
        ligne.addWidget(_badge(pred.niveau))
        lay.addLayout(ligne)
        self.barre_proba = QProgressBar()
        self.barre_proba.setRange(0, 100)
        self.barre_proba.setValue(int(round(pred.probabilite_succes)))
        self.barre_proba.setFormat(f"{pred.probabilite_succes:.1f} %")
        couleur = (style.VERT_RADAR if pred.probabilite_succes >= 70 else
                   style.OR_TACTIQUE if pred.probabilite_succes >= 40 else style.ROUGE_HOSTILE)
        self.barre_proba.setStyleSheet(style.style_jauge(couleur))
        lay.addWidget(self.barre_proba)
        g = QGridLayout()
        g.setVerticalSpacing(2)
        lignes = [("Rapport de force R", f"{pred.rapport:.2f}"),
                  ("VPC att. / déf.", f"{pred.vpc_attaquant:.0f} / {pred.vpc_defenseur:.0f}"),
                  ("Bonus défense terrain", f"×{pred.bonus_defense:.2f}"),
                  ("Pertes attaquant", f"{pred.pertes_attaquant[0]:.0f}–{pred.pertes_attaquant[1]:.0f} %"),
                  ("Pertes défenseur", f"{pred.pertes_defenseur[0]:.0f}–{pred.pertes_defenseur[1]:.0f} %")]
        for i, (k, v) in enumerate(lignes):
            g.addWidget(QLabel(k, objectName="sous_titre"), i, 0)
            val = _mono(v)
            val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            g.addWidget(val, i, 1)
        lay.addLayout(g)
        ss_def = pred.risque_sous_systemes.get("defenseur", {})
        if ss_def:
            neutralisables = [s for s, d in ss_def.items() if d["probabilite_neutralisation"] > 0]
            txt = ("Tir ciblé : " + ", ".join(neutralisables) + " neutralisable(s) (60 %)") if neutralisables \
                else "Tir ciblé : sous-systèmes adverses trop robustes pour une neutralisation en un tir"
            lay.addWidget(self._texte(txt))
        ss_att = pred.risque_sous_systemes.get("attaquant", {})
        if ss_att:
            deja = ss_att.get("deja_endommages") or []
            lay.addWidget(self._texte(f"Risque pour nos systèmes : {ss_att.get('niveau', '—')}"
                                      + (f" (déjà touchés : {', '.join(deja)})" if deja else "")))
        favorable = pred.niveau == "FAVORABLE" and pred.statut_roe == "AUTORISÉ"
        lay.addWidget(self._encadre_reco("Recommandation", pred.recommandation,
                                         style.VERT_RADAR if favorable else style.OR_TACTIQUE))
        if pred.faisable and pred.statut_roe != "RESTRICTION_ROE_1":
            self._bouton_valider(lay, "Valider la décision de tir", "attaque")
        self.pile.setCurrentWidget(self._page_att)

    @staticmethod
    def _bandeau_roe(pred: PredictionCombat) -> QLabel | None:
        """Bandeau de conformité doctrinale : vert (autorisé), orange (alerte ROE 2), rouge (ROE 1)."""
        if not pred.posture_roe:
            return None
        if pred.statut_roe == "RESTRICTION_ROE_1":
            texte, c = "⛔ Interdit : Violation ROE 1 (Surveillance frontalière)", style.ROUGE_HOSTILE
        elif pred.statut_roe == "ALERTE_LAD":
            texte, c = "⚠ Alerte ROE 2 : Validation Commandement requise", style.OR_TACTIQUE
        else:
            texte, c = "✓ Conforme ROE active (Tir autorisé)", style.VERT_RADAR
        b = QLabel(texte, objectName="bandeau_roe")
        b.setProperty("statut", pred.statut_roe)
        b.setWordWrap(True)
        b.setToolTip(pred.message_roe)
        b.setStyleSheet(f"QLabel#bandeau_roe {{ background:{style.rgba(c, 38)}; color:{c}; border:1px solid {c};"
                        f" border-left:4px solid {c}; border-radius:3px; padding:6px 8px; font-weight:bold;"
                        f" font-family:{style.MONO}; }}")
        return b

    @staticmethod
    def _texte(t: str) -> QLabel:
        l = QLabel(t, objectName="sous_titre")
        l.setWordWrap(True)
        return l
