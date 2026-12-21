"""Panneau inférieur « style VS Code » : en-tête à onglets, minimiser / agrandir / fermer, Ctrl+J,
et console de journal colorée façon terminal.

Le panneau reste un `QDockWidget` (déplaçable, mémorisé par saveState/restoreState) ; seule sa barre
de titre est remplacée par `EnteteSuivi`. La barre d'onglets du `QTabWidget` d'origine est masquée
et remplacée par celle de l'en-tête, synchronisée dans les deux sens : ainsi, une fois réduit à 32 px,
le panneau n'affiche plus que ses onglets.
"""
from __future__ import annotations

import html

from PySide6.QtCore import QObject, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QAbstractTextDocumentLayout, QPalette, QTextDocument
from PySide6.QtWidgets import (QDockWidget, QHBoxLayout, QMainWindow, QStyle, QStyledItemDelegate,
                               QStyleOptionViewItem, QTabBar, QTabWidget, QToolButton, QWidget)

from wargame.moteur.journal import TypeEvt

HAUTEUR_REDUITE = 32
HAUTEUR_NORMALE = 250
PART_MAX = 0.60

# ---------------------------------------------------------------- couleurs terminal
GRIS_HORODATAGE = "#64748b"
ROUGE_DOUX = "#f87171"      # tirs, pertes
AMBRE = "#fbbf24"           # détections, alertes
BLEU_CIEL = "#38bdf8"       # mouvements, ordres
VERT = "#34d399"            # ravitaillement, succès
TEXTE = "#cbd5e1"

_MOTS_SUCCES = ("Ravitaillement", "réapprovisionnement", "tenu", "autorisé par le Commandement")
_MOTS_ALERTE = ("ROE", "refusé", "annulé", "Alerte", "Morale", "immobilisée", "aucun itinéraire")


def couleur_evenement(e) -> str:
    """Couleur terminal d'un événement de journal selon son type et son contenu."""
    if e.type in (TypeEvt.ENGAGEMENT, TypeEvt.PERTE):
        return ROUGE_DOUX
    if e.type == TypeEvt.DECISION:
        return VERT
    if e.type == TypeEvt.EVENEMENT:
        return AMBRE
    if e.type == TypeEvt.DETECTION:
        return AMBRE
    if e.type in (TypeEvt.MOUVEMENT, TypeEvt.ORDRE):
        return AMBRE if any(m in e.message for m in _MOTS_ALERTE) else BLEU_CIEL
    if any(m in e.message for m in _MOTS_SUCCES):
        return VERT
    if any(m in e.message for m in _MOTS_ALERTE):
        return AMBRE
    return TEXTE


def ligne_journal(e, camp: str | None = None, tour_max: int | None = None) -> tuple[str, str]:
    """(texte brut, HTML coloré) d'une ligne de journal, telle que la voit `camp` (None = Arbitre)."""
    from wargame.moteur.journal import etiquette_tour, texte_pour
    horo = f"[{etiquette_tour(e, tour_max)}·{e.phase[:4].upper()}]"
    message = texte_pour(e, camp, tour_max)
    brut = f"{horo} {message}"
    c = couleur_evenement(e)
    poids = "font-weight:600;" if e.type == TypeEvt.PERTE else ""
    riche = (f"<span style='color:{GRIS_HORODATAGE}; font-family:Consolas;'>{html.escape(horo)}</span>"
             f"&nbsp;<span style='color:{c};{poids}'>{html.escape(message)}</span>")
    return brut, riche


class DelegueHtml(QStyledItemDelegate):
    """Rend les éléments d'un QListWidget en HTML (rôle `ROLE_HTML`), le texte brut restant
    disponible via `item.text()` (copie, recherche, tests)."""
    ROLE_HTML = Qt.UserRole + 41

    def __init__(self, parent=None, retour_ligne: bool = False):
        super().__init__(parent)
        # retour à la ligne : le texte suit la largeur de la liste (aucune information coupée à droite)
        self.retour_ligne = retour_ligne

    def _largeur(self, option) -> float:
        if not self.retour_ligne:
            return -1
        vue = option.widget
        largeur = vue.viewport().width() if vue is not None else option.rect.width()
        return max(120.0, float(largeur) - 12.0)

    def _doc(self, option, index) -> QTextDocument:
        doc = QTextDocument()
        doc.setDefaultFont(option.font)
        doc.setDocumentMargin(1)
        doc.setHtml(index.data(self.ROLE_HTML) or html.escape(index.data(Qt.DisplayRole) or ""))
        doc.setTextWidth(self._largeur(option))
        return doc

    def paint(self, painter, option, index) -> None:
        if not index.data(self.ROLE_HTML):
            return super().paint(painter, option, index)
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ""
        style = opt.widget.style() if opt.widget else None
        if style:
            style.drawControl(QStyle.CE_ItemViewItem, opt, painter, opt.widget)
        doc = self._doc(option, index)
        painter.save()
        painter.translate(opt.rect.left() + 4, opt.rect.top())
        painter.setClipRect(QRectF(0, 0, opt.rect.width() - 4, opt.rect.height()))
        ctx = QAbstractTextDocumentLayout.PaintContext()
        ctx.palette.setColor(QPalette.Text, opt.palette.color(QPalette.Text))
        doc.documentLayout().draw(painter, ctx)
        painter.restore()

    def sizeHint(self, option, index) -> QSize:
        if not index.data(self.ROLE_HTML):
            return super().sizeHint(option, index)
        doc = self._doc(option, index)
        largeur = int(doc.textWidth()) + 8 if self.retour_ligne else int(doc.idealWidth()) + 8
        return QSize(largeur, int(doc.size().height()) + 2)


def _bouton(texte: str, info: str, nom: str) -> QToolButton:
    b = QToolButton(objectName=nom)
    b.setText(texte)
    b.setToolTip(info)
    b.setAutoRaise(True)
    b.setCursor(Qt.PointingHandCursor)
    b.setFixedSize(26, 22)
    return b


class EnteteSuivi(QWidget):
    """Barre de titre du panneau : onglets à gauche, contrôles — / □ / ✕ à droite."""
    minimiser = Signal()
    agrandir = Signal()
    fermer = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("entete_suivi")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedHeight(HAUTEUR_REDUITE)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 0, 6, 0)
        lay.setSpacing(2)
        self.onglets = QTabBar(objectName="onglets_bas")
        self.onglets.setDrawBase(False)
        self.onglets.setExpanding(False)
        self.onglets.setDocumentMode(True)
        lay.addWidget(self.onglets, 0, Qt.AlignBottom)
        lay.addStretch(1)
        self.b_min = _bouton("—", "Réduire le panneau (onglets seuls)", "ctrl_panneau")
        self.b_max = _bouton("□", "Agrandir le panneau (60 % de la fenêtre)", "ctrl_panneau")
        self.b_fermer = _bouton("✕", "Masquer le panneau (Ctrl+J pour le rouvrir)", "ctrl_panneau_fermer")
        for b, sig in ((self.b_min, self.minimiser), (self.b_max, self.agrandir), (self.b_fermer, self.fermer)):
            b.clicked.connect(sig.emit)
            lay.addWidget(b)


class ControleurPanneauBas(QObject):
    """États du panneau : « normal » (200 px), « reduit » (32 px, onglets seuls), « agrandi » (60 %)."""
    etatChange = Signal(str)

    def __init__(self, fenetre: QMainWindow, dock: QDockWidget, onglets: QTabWidget):
        super().__init__(fenetre)
        self.fenetre, self.dock, self.tabs = fenetre, dock, onglets
        self.etat = "normal"
        self._hauteur_normale = HAUTEUR_NORMALE
        self.entete = EnteteSuivi(dock)
        dock.setTitleBarWidget(self.entete)
        dock.setMinimumHeight(HAUTEUR_REDUITE)
        # la barre d'onglets du QTabWidget est remplacée par celle de l'en-tête (synchronisées)
        onglets.tabBar().hide()
        onglets.setDocumentMode(True)
        for i in range(onglets.count()):
            self.entete.onglets.addTab(onglets.tabText(i).upper())
        self._selection_silencieuse = False
        self.entete.onglets.currentChanged.connect(self._onglet_entete)
        onglets.currentChanged.connect(self._onglet_contenu)
        self.entete.onglets.tabBarClicked.connect(self._clic_onglet)
        self.entete.minimiser.connect(self.basculer_reduit)
        self.entete.agrandir.connect(self.basculer_agrandi)
        self.entete.fermer.connect(self.fermer)

    # ------------------------------------------------------------ onglets
    def _onglet_entete(self, i: int) -> None:
        if self.tabs.currentIndex() != i:
            self.tabs.setCurrentIndex(i)

    def _onglet_contenu(self, i: int) -> None:
        if self.entete.onglets.currentIndex() != i:
            self.entete.onglets.setCurrentIndex(i)
        if self.etat == "reduit" and not self._selection_silencieuse:
            self.restaurer()                        # changer d'onglet par programme rouvre le panneau

    def selectionner(self, widget, rouvrir: bool = True) -> None:
        """Sélectionne un onglet par programme ; `rouvrir=False` le sélectionne SANS rouvrir un panneau réduit
        (navigation principale vers une page plein écran : évite une restauration suivie d'une réduction)."""
        self._selection_silencieuse = not rouvrir
        try:
            self.tabs.setCurrentWidget(widget)
        finally:
            self._selection_silencieuse = False

    def _clic_onglet(self, _i: int) -> None:
        if self.etat == "reduit":
            self.restaurer()

    # ------------------------------------------------------------ états
    def _hauteur(self, h: int) -> None:
        self.fenetre.resizeDocks([self.dock], [int(h)], Qt.Vertical)

    def _definir(self, etat: str) -> None:
        self.etat = etat
        self.entete.b_max.setText("❐" if etat == "agrandi" else "□")
        self.entete.b_max.setToolTip("Restaurer la hauteur normale" if etat == "agrandi"
                                     else "Agrandir le panneau (60 % de la fenêtre)")
        self.entete.b_min.setToolTip("Restaurer le panneau" if etat == "reduit" else "Réduire le panneau (onglets seuls)")
        self.etatChange.emit(etat)

    @property
    def contenu_visible(self) -> bool:
        return self.tabs.maximumHeight() > 0

    def _liberer(self) -> None:
        self.tabs.setMaximumHeight(16777215)
        self.dock.setMinimumHeight(HAUTEUR_REDUITE)
        self.dock.setMaximumHeight(16777215)

    def reduire(self) -> None:
        if self.etat == "normal":
            self._hauteur_normale = max(HAUTEUR_NORMALE // 2, self.dock.height())
        # hauteur du contenu ramenée à 0 (et non hide() : un contenu masqué fait perdre au dock
        # toute sa largeur dans la mise en page de QMainWindow)
        self.tabs.setMaximumHeight(0)
        self.dock.setFixedHeight(HAUTEUR_REDUITE)       # min = max : seule la barre d'onglets subsiste
        self._hauteur(HAUTEUR_REDUITE)
        self._definir("reduit")

    def restaurer(self) -> None:
        self._liberer()
        self.dock.show()
        self._hauteur(self._hauteur_normale)
        self._definir("normal")

    def agrandir(self) -> None:
        if self.etat == "normal":
            self._hauteur_normale = max(HAUTEUR_NORMALE // 2, self.dock.height())
        self._liberer()
        self.dock.show()
        self._hauteur(self.fenetre.height() * PART_MAX)
        self._definir("agrandi")

    def basculer_reduit(self) -> None:
        self.restaurer() if self.etat == "reduit" else self.reduire()

    def basculer_agrandi(self) -> None:
        self.restaurer() if self.etat == "agrandi" else self.agrandir()

    def fermer(self) -> None:
        self.dock.hide()

    def basculer_visibilite(self) -> None:
        """Ctrl+J : masque le panneau, ou le rouvre à sa hauteur normale."""
        if self.dock.isVisible():
            self.fermer()
        else:
            self.restaurer()
