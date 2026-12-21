"""Widget d'aide à la décision (SIAD), intégré au panneau « Détails ».

- Mode Déplacement : Option Alpha (rapide) et Option Bravo (sécurisée) côte à côte, badges de risque,
  score AHP, et bouton d'application directe de l'itinéraire.
- Mode Attaque : analyse pré-tir — probabilité de succès, pertes mutuelles attendues, risque sur les
  sous-systèmes et recommandation tactique.
"""
from __future__ import annotations

from PySide6.QtCore import QCoreApplication, QEvent, QEventLoop, QPoint, Qt, Signal
from PySide6.QtWidgets import (QBoxLayout, QFrame, QGridLayout, QHBoxLayout, QLabel, QProgressBar, QPushButton,
                               QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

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


def _terminer_mise_en_page() -> None:
    """Applique les mises en page en attente (fiches tout juste créées ou resserrées), sans traiter les actions de
    l'utilisateur : plusieurs passes, car chaque niveau (fiche, panneau, zone défilante) en déclenche une autre."""
    for _ in range(4):
        QCoreApplication.sendPostedEvents(None, QEvent.LayoutRequest)
        QCoreApplication.processEvents(QEventLoop.ExcludeUserInputEvents)


class _CarteOption(QFrame):
    """Carte d'une option de déplacement."""
    appliquer = Signal(str)

    def __init__(self, option: OptionDeplacement, recommandee: bool, appliquee: bool, parent=None,
                 marque: str = ""):
        super().__init__(parent)
        self.setObjectName("option_carte")
        self.setProperty("recommandee", "true" if recommandee else "false")
        self.setProperty("selectionnee", "true" if appliquee else "false")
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
        # marque de l'option retenue : « RECOMMANDÉE » seulement si le SIAD la recommande réellement ;
        # « PAR DÉFAUT » quand les options sont équivalentes (option posée pour poursuivre, sans préférence)
        if marque:
            texte, couleur = {"recommandee": ("★ RECOMMANDÉE", style.OR_TACTIQUE),
                              "departage": ("◆ DÉPARTAGÉE", style.OR_TACTIQUE),
                              "defaut": ("◇ PAR DÉFAUT", style.MUTED)}[marque]
            reco = QLabel(texte)
            reco.setToolTip({"recommandee": "Avantage de score significatif selon l'analyse multicritère.",
                             "departage": "Écart de score non significatif : départage par le critère prioritaire.",
                             "defaut": "Options équivalentes : option posée par défaut, sans préférence du SIAD."}[marque])
            reco.setStyleSheet(f"color:{couleur}; font-weight:bold; font-size:11px;")
            lay.addWidget(reco)
        if not option.trouve:
            lay.addWidget(QLabel("Aucun itinéraire", objectName="sous_titre"))
            lay.addStretch(1)
            return
        lay.addWidget(_badge(option.niveau_risque))
        g = QGridLayout()
        g.setHorizontalSpacing(6)
        g.setVerticalSpacing(1)
        # mêmes libellés, mêmes unités et même ordre sur les deux fiches : comparaison ligne à ligne
        tours = f"{option.tours_estimes}" if option.tours_estimes >= 0 else "∞"
        # même ordre, mêmes libellés sur les deux fiches ; l'UNITÉ figure dans le libellé, la valeur reste courte
        lignes = [("Cellules", f"{option.nb_cellules}", "Nombre de cellules traversées (départ exclu)"),
                  ("Coût PM", f"{option.cout_pm:.1f}", "Coût en points de mouvement (PM) cumulés sur le terrain"),
                  ("Carb. %", f"{option.carburant:.1f}", "Carburant consommé, en % du plein (estimation)"),
                  ("Expo. /100", f"{option.exposition:.0f}",
                   "Exposition estimée sur 100 à la menace PERÇUE (0 = aucune menace connue sur l'itinéraire)"),
                  ("Durée tours", tours, "Tours nécessaires avec le budget de points de mouvement de l'unité "
                                           "(∞ : destination non atteignable)"),
                  ("Score /100", f"{option.score:.1f}",
                   "Score SIAD : score d'opportunité AHP sur 100 (sécurité, rapidité, économie)")]
        for i, (k, v, aide) in enumerate(lignes):
            lib = QLabel(k, objectName="sous_titre")
            lib.setToolTip(aide)
            g.addWidget(lib, i, 0)
            val = _mono(v)
            val.setToolTip(aide)
            val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            if k.startswith("Score"):
                val.setStyleSheet(f"color:{style.OR_TACTIQUE}; font-weight:bold;")
            g.addWidget(val, i, 1)
        lay.addLayout(g)
        # état de SÉLECTION (choix du commandant, ordre posé) — distinct de la recommandation du SIAD
        self.bouton = QPushButton("✓ Sélectionnée" if appliquee else "Sélectionner", objectName="appliquer")
        self.bouton.setEnabled(not appliquee)
        self.bouton.setToolTip("Option retenue : l'ordre de mouvement suit cet itinéraire." if appliquee else
                               "Retenir cette option : l'ordre de mouvement suivra exactement cet itinéraire.")
        self.bouton.clicked.connect(lambda: self.appliquer.emit(self.code))
        lay.addWidget(self.bouton)

    def compacter(self) -> None:
        """Espacements resserrés quand la hauteur visible manque (U1) : mêmes éléments, mêmes textes."""
        lay = self.layout()
        lay.setContentsMargins(8, 4, 8, 4)
        lay.setSpacing(1)


class AideDecisionWidget(QWidget):
    """Panneau compact d'aide à la décision ; émet `itineraireApplique(code)` quand le commandant
    choisit une option de déplacement."""
    itineraireApplique = Signal(str)
    decisionValidee = Signal(str)          # "deplacement:<code>" | "attaque"
    # Bouton « Valider la décision » : seulement là où la validation a un effet réel (poste principal, qui trace la
    # décision au journal). Un poste qui ne peut pas la traiter le désactive : jamais de validation fictive.
    validation_locale = True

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
        if not self.validation_locale:
            self.btn_valider = None
            return
        self.btn_valider = QPushButton(f"✓  {texte}", objectName="valider")
        self.btn_valider.setCursor(Qt.PointingHandCursor)
        self.btn_valider.setToolTip("Valide la décision : l'ordre est confirmé et tracé au journal (chronologie REX).")
        self.btn_valider.clicked.connect(lambda: self._valider(cle))
        lay.addWidget(self.btn_valider)

    def _valider(self, cle: str) -> None:
        self.btn_valider.setEnabled(False)
        self.btn_valider.setText("✓  Décision validée")
        self.decisionValidee.emit(cle)

    # ------------------------------------------------------------ cadrage dans le panneau défilant (U1)
    def _bornes_options(self, interne: QWidget) -> tuple[int, int, int]:
        """(haut de l'en-tête, haut des fiches, bas des fiches) dans le repère du contenu défilant."""
        haut = min(c.mapTo(interne, QPoint(0, 0)).y() for c in self.cartes.values())
        bas = max(c.mapTo(interne, QPoint(0, c.height())).y() for c in self.cartes.values())
        return self.entete.mapTo(interne, QPoint(0, 0)).y(), haut, bas

    def cadrer_dans(self, zone: QScrollArea, marge: int = 8) -> None:
        """Fait défiler `zone` jusqu'à l'analyse affichée. En déplacement, les fiches Alpha / Bravo et leurs boutons
        « Sélectionner » doivent être ENTIÈREMENT visibles : si la hauteur visible ne suffit pas pour l'en-tête et
        les fiches, les espacements internes des fiches sont resserrés (contenu, libellés et unités inchangés) ;
        s'ils ne suffisent toujours pas, le défilement privilégie les fiches complètes, sans jamais en couper le
        haut. Quand tout tient (grands écrans), le défilement est celui d'avant (en-tête en haut)."""
        interne = zone.widget()
        if interne is None or not self.entete.isVisible():
            return
        # mise en page en attente (analyse tout juste affichée) : sinon positions et plage de défilement périmées
        _terminer_mise_en_page()
        y = max(0, self.entete.mapTo(interne, QPoint(0, 0)).y() - marge)
        if self.mode == "deplacement" and getattr(self, "cartes", None):
            hauteur = zone.viewport().height()
            ent, haut, bas = self._bornes_options(interne)
            if bas - ent > hauteur:                      # en-tête + fiches ne tiennent pas : espacements resserrés
                for c in self.cartes.values():
                    c.compacter()
                _terminer_mise_en_page()
                ent, haut, bas = self._bornes_options(interne)
            if bas - y > hauteur:
                # bas des fiches visible en priorité ; l'en-tête reste visible si possible (marge réduite),
                # le haut des fiches n'est jamais coupé
                y = max(0, min(max(bas - hauteur, min(y, ent)), haut))
        zone.verticalScrollBar().setValue(y)

    @staticmethod
    def _encadre_reco(titre: str, texte: str, couleur: str) -> QFrame:
        f = QFrame(objectName="reco")
        f.setStyleSheet(f"QFrame#reco {{ background:{style.rgba(couleur, 31)}; border:1px solid {couleur}; border-radius:5px; }}")
        h = QHBoxLayout(f)
        h.setContentsMargins(8, 6, 8, 6)
        ic = QLabel("✔" if couleur == style.VERT_RADAR else ("=" if couleur == style.MUTED else "⚠"))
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
        # côte à côte si la largeur le permet, sinon l'une sous l'autre (voir `_adapter_disposition`)
        ligne = QBoxLayout(QBoxLayout.LeftToRight)
        ligne.setSpacing(6)
        self._ligne_options = ligne
        self.cartes: dict[str, _CarteOption] = {}
        for code in ("alpha", "bravo"):
            marque = ""
            if analyse.recommandee == code:
                marque = ("defaut" if not analyse.est_recommandation
                          else "departage" if analyse.statut == "departage" else "recommandee")
            c = _CarteOption(analyse.options[code], marque in ("recommandee", "departage"),
                             self.option_appliquee == code, marque=marque)
            c.appliquer.connect(self._sur_appliquer)
            self.cartes[code] = c
            ligne.addWidget(c, 1)
        lay.addLayout(ligne)
        retenue = analyse.options.get(self.option_appliquee) if self.option_appliquee else None
        if retenue is not None:
            choix = QLabel(f"<span style='color:{style.CYAN}'><b>Option sélectionnée :</b> "
                           f"{retenue.libelle.split(' — ')[0]}</span> — l'ordre de mouvement suit cet itinéraire"
                           + ("" if analyse.est_recommandation or analyse.statut == "aucune"
                              else " (choix par défaut : options équivalentes)")
                           + ("" if not analyse.est_recommandation or self.option_appliquee == analyse.recommandee
                              else " — <span style='color:" + style.OR_TACTIQUE + "'>différente de la "
                                   "recommandation du SIAD</span>"))
            choix.setWordWrap(True)
            choix.setTextFormat(Qt.RichText)
            lay.addWidget(choix)
        lay.addWidget(QLabel("Analyse multicritère", objectName="titre_carte"))
        lay.addWidget(self._tableau_multicritere(analyse))
        reco = analyse.option_recommandee
        if reco is not None:
            nom = reco.libelle.split(" — ")[0]
            titre, couleur = {
                "recommandee": (f"Recommandation : {nom}", style.VERT_RADAR),
                "unique": (f"{nom} — seule option praticable", style.VERT_RADAR),
                "departage": (f"Départage : {nom} (écart de score non significatif)", style.OR_TACTIQUE),
                "equivalentes": ("Options équivalentes — aucun avantage opérationnel significatif identifié",
                                 style.MUTED),
            }.get(analyse.statut, (f"Option retenue : {nom}", style.MUTED))
            lay.addWidget(self._encadre_reco(titre, analyse.justification, couleur))
        w = analyse.poids
        ahp = QLabel(f"AHP : sécurité {w.get('securite', 0):.2f} · rapidité {w.get('rapidite', 0):.2f} · "
                     f"économie {w.get('economie', 0):.2f} · CR = {analyse.ratio_coherence:.3f}", objectName="sous_titre")
        ahp.setStyleSheet(f"font-family:{style.MONO}; font-size:11px; color:{style.DIM};")
        ahp.setWordWrap(True)
        lay.addWidget(ahp)
        self._bouton_valider(lay, "Valider la décision", f"deplacement:{self.option_appliquee}")
        self.pile.setCurrentWidget(self._page_dep)
        self._adapter_disposition()

    def _adapter_disposition(self) -> None:
        """Fiches Alpha / Bravo côte à côte quand le panneau est assez large pour leurs deux largeurs naturelles,
        l'une sous l'autre sinon : aucune valeur n'est tronquée (ni taille fixe, ni réduction de police)."""
        ligne = getattr(self, "_ligne_options", None)
        cartes = getattr(self, "cartes", {})
        if ligne is None or not cartes:
            return
        try:
            besoin = sum(c.minimumSizeHint().width() for c in cartes.values()) + ligne.spacing()
        except RuntimeError:                       # fiches détruites (nouvelle analyse)
            return
        sens = QBoxLayout.LeftToRight if self.width() >= besoin else QBoxLayout.TopToBottom
        if ligne.direction() != sens:
            ligne.setDirection(sens)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._adapter_disposition()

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
