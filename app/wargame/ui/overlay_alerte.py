"""Écrans plein écran (Qt) : alerte « délai de décision expiré » et écran final de résultat (forfait).

Un seul composant, `FullScreenAlertOverlay`, couvre toute la surface du widget cible (fenêtre du poste joueur ; zone
de travail de l'Arbitre), suit ses changements de taille et intercepte souris et clavier tant qu'il est affiché.
Fond : capture floutée de la fenêtre (verre dépoli) teintée d'une couleur semi-transparente ; carte centrale
contrastée avec halo lumineux ; apparition en fondu. `EcranResultat` réutilise ce composant pour les trois variantes
de fin de partie, pilotées par l'objet de résultat structuré envoyé par l'Arbitre (jamais déduites d'un texte).
Présentation SEULEMENT : l'état vient du serveur ; le clic émet `reconnue`, que le poste transmet à l'Arbitre.
"""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QEvent, QPropertyAnimation, QRectF, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QFrame, QGraphicsBlurEffect, QGraphicsOpacityEffect, QGraphicsPixmapItem,
                               QGraphicsScene, QLabel, QPushButton, QVBoxLayout, QWidget)

TITRE = "ALERTE — DÉLAI DE DÉCISION EXPIRÉ"
SOUS_TITRE = "LE DÉLAI DE DÉCISION EST ÉCOULÉ"
TEXTE_1 = "Aucune action n'a été enregistrée dans le délai imparti."
TEXTE_2 = "Votre décision est toujours attendue. Veuillez traiter cette demande immédiatement."
BOUTON = "J'AI PRIS CONNAISSANCE"
STATUT_VERROU = "DÉLAI EXPIRÉ — DÉCISION NON TRANSMISE"
BOUTON_RESULTAT = "J'AI PRIS CONNAISSANCE DU RÉSULTAT"
BOUTON_VOIR_RESULTATS = "VOIR LES RÉSULTATS DU COMBAT"

ORANGE = QColor(232, 112, 16, 150)           # teinte du fond (semi-transparente : le texte reste lisible sur la carte)

# Palettes : (teinte du fond, accent (icône, halo), sous-titre, fond de carte, texte du bouton)
PALETTES = {
    "alerte": ((232, 112, 16, 150), "#fdba74", "#fed7aa", "rgba(28, 14, 2, 0.62)", "#9a3412"),
    "vert": ((22, 140, 74, 150), "#86efac", "#bbf7d0", "rgba(3, 24, 12, 0.66)", "#14532d"),
    "rouge": ((176, 30, 36, 150), "#fca5a5", "#fecaca", "rgba(28, 4, 6, 0.66)", "#7f1d1d"),
    "ambre": ((202, 138, 4, 150), "#fcd34d", "#fde68a", "rgba(26, 18, 2, 0.66)", "#78350f"),
}

NOMS = {"blue": "Bleu", "red": "Rouge"}


def textes_resultat(res: dict) -> dict:
    """Textes et palette de l'écran final à partir de l'objet de résultat de l'Arbitre (fonction pure).
    La variante est fournie par le serveur ; rien n'est déduit d'un texte ou d'une couleur côté client."""
    v = res.get("variante")
    cpt = res.get("compteurs") or {}
    forfaits = res.get("forfaits") or []
    vq = res.get("vainqueur")
    fin = (res.get("fin_a") or "").replace("T", " ")[:19]
    nom_v = f"CAMP {NOMS.get(vq, vq).upper()}" if vq else ""
    f0 = forfaits[0] if forfaits else None
    if v == "double_forfeit":
        return {"palette": "ambre", "icone": "⚖", "titre": "DOUBLE FORFAIT", "sous_titre": "AUCUN VAINQUEUR",
                "texte": "Les deux camps ont atteint le seuil de trois expirations pendant la même phase de décision.",
                "details": [f"Bleu : {cpt.get('blue', 0)} expirations", f"Rouge : {cpt.get('red', 0)} expirations",
                            "Résultat : partie terminée sans vainqueur", f"Fin de partie : {fin}"]}
    details = [f"Camp vainqueur : {nom_v}", f"Camp déclaré forfait : CAMP {NOMS.get(f0, f0).upper()}",
               f"Motif : {res.get('motif', '')}", f"Expirations du camp forfait : {cpt.get(f0, 0)}",
               f"Fin de partie : {fin}"]
    if v == "victory_forfeit":
        return {"palette": "vert", "icone": "✔", "titre": "VICTOIRE PAR FORFAIT",
                "sous_titre": "VOTRE CAMP EST DÉCLARÉ VAINQUEUR",
                "texte": "Le camp adverse a atteint trois expirations de délai de décision pendant cette partie.",
                "details": details}
    if v == "defeat_forfeit":
        return {"palette": "rouge", "icone": "✖", "titre": "DÉFAITE PAR FORFAIT",
                "sous_titre": "VOTRE CAMP A ATTEINT TROIS EXPIRATIONS",
                "texte": "Votre camp n'a pas transmis ses décisions dans les délais requis à trois reprises pendant "
                         "cette partie.",
                "details": details}
    # Arbitre : résultat neutre (vainqueur nommé)
    return {"palette": "vert", "icone": "✔", "titre": "VICTOIRE PAR FORFAIT", "sous_titre": f"{nom_v} VAINQUEUR",
            "texte": f"Le camp {NOMS.get(f0, f0)} a atteint trois expirations de délai de décision.",
            "details": details}


def _flou(pm: QPixmap, rayon: float = 22.0) -> QPixmap:
    pm = QPixmap(pm)
    pm.setDevicePixelRatio(1.0)          # écrans à 125 % : sinon le flou ne couvre qu'une partie de la fenêtre
    scene = QGraphicsScene()
    item = QGraphicsPixmapItem(pm)
    effet = QGraphicsBlurEffect()
    effet.setBlurRadius(rayon)
    item.setGraphicsEffect(effet)
    scene.addItem(item)
    img = QImage(pm.size(), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    scene.render(p, QRectF(img.rect()), QRectF(pm.rect()))
    p.end()
    return QPixmap.fromImage(img)


class FullScreenAlertOverlay(QWidget):
    reconnue = Signal(str)                  # identifiant de la demande (ou du résultat) reconnu(e)

    def __init__(self, cible: QWidget):
        super().__init__(cible)
        self._cible = cible
        self._fond: QPixmap | None = None
        self._teinte = ORANGE
        self._texte_bouton = BOUTON
        self.demande_id: str | None = None
        self.setObjectName("overlay_delai")
        self.setFocusPolicy(Qt.StrongFocus)
        cible.installEventFilter(self)

        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignCenter)
        self.carte = QFrame(objectName="overlay_carte")
        self.carte.setMaximumWidth(880)
        c = QVBoxLayout(self.carte)
        c.setContentsMargins(48, 36, 48, 36)
        c.setSpacing(14)
        self.icone = QLabel("⚠")
        self.icone.setAlignment(Qt.AlignCenter)
        self.titre = QLabel(TITRE)
        self.titre.setAlignment(Qt.AlignCenter)
        self.titre.setWordWrap(True)
        self.titre.setStyleSheet("font-size: 30px; font-weight: 800; letter-spacing: 1px;")
        self.sous_titre = QLabel(SOUS_TITRE)
        self.sous_titre.setAlignment(Qt.AlignCenter)
        self.sous_titre.setWordWrap(True)
        self.texte = QLabel(f"{TEXTE_1}\n{TEXTE_2}")
        self.texte.setAlignment(Qt.AlignCenter)
        self.texte.setWordWrap(True)
        self.texte.setStyleSheet("font-size: 17px;")
        self.details = QLabel("")
        self.details.setAlignment(Qt.AlignCenter)
        self.details.setWordWrap(True)
        self.details.setStyleSheet("font-size: 15px; color: #f5f5f4;")
        self.details.hide()
        self.bouton = QPushButton(BOUTON)
        self.bouton.setCursor(Qt.PointingHandCursor)
        self.bouton.setMinimumHeight(52)
        self.bouton.clicked.connect(self._cliquer)
        for w in (self.icone, self.titre, self.sous_titre, self.texte, self.details):
            c.addWidget(w)
        c.addSpacing(8)
        c.addWidget(self.bouton, alignment=Qt.AlignCenter)
        lay.addWidget(self.carte)

        # halo lumineux autour de la carte, dessiné par l'écran lui-même (pas d'effet graphique imbriqué :
        # un effet sur la carte, sous l'effet d'opacité de l'écran, empêche Qt de dessiner la carte)
        self._accent = QColor("#fdba74")
        self._intensite_halo = 0.5
        self._anim_halo = QVariantAnimation(self)
        self._anim_halo.setDuration(1800)
        self._anim_halo.setStartValue(0.25)
        self._anim_halo.setKeyValueAt(0.5, 1.0)
        self._anim_halo.setEndValue(0.25)
        self._anim_halo.setLoopCount(-1)
        self._anim_halo.valueChanged.connect(self._maj_halo)

        self._opacite = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._opacite)
        self._anim = QPropertyAnimation(self._opacite, b"opacity", self)
        self._anim.setDuration(320)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self.appliquer_palette("alerte")
        self.hide()

    def appliquer_palette(self, nom: str) -> None:
        teinte, accent, sous, fond_carte, txt_bouton = PALETTES[nom]
        self._teinte = QColor(*teinte)
        self.carte.setStyleSheet(
            f"#overlay_carte {{ background: {fond_carte}; border: 1px solid {accent}; border-radius: 20px; }}"
            "#overlay_carte QLabel { color: #fff7ed; background: transparent; }")
        self.icone.setStyleSheet(f"font-size: 72px; color: {accent};")
        self.sous_titre.setStyleSheet(f"font-size: 20px; font-weight: 700; color: {sous};")
        self.bouton.setStyleSheet(
            f"QPushButton {{ background: #fff7ed; color: {txt_bouton}; font-size: 18px; font-weight: 800;"
            " border: none; border-radius: 10px; padding: 10px 28px; }"
            "QPushButton:hover { background: #ffffff; }"
            f"QPushButton:disabled {{ background: {sous}; color: {txt_bouton}; }}")
        self._accent = QColor(accent)

    def _maj_halo(self, v) -> None:
        self._intensite_halo = float(v)
        self.update()

    # ------------------------------------------------------------ affichage
    @property
    def affiche(self) -> bool:
        return self.isVisible()

    def afficher(self, demande_id: str) -> None:
        """Affiche l'écran pour la demande `demande_id` (sans effet s'il est déjà affiché pour elle)."""
        if self.isVisible() and self.demande_id == demande_id:
            return
        self.demande_id = demande_id
        self.bouton.setEnabled(True)
        self.bouton.setText(self._texte_bouton)
        self.setGeometry(self._cible.rect())
        self._ajuster_largeur()
        try:
            self._fond = _flou(self._cible.grab())
        except Exception:  # noqa: BLE001 — sans capture, la teinte seule reste lisible
            self._fond = None
        self.show()
        self.raise_()
        self.setFocus()
        self._anim.stop()
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.start()
        self._anim_halo.start()

    def masquer(self) -> None:
        self._anim.stop()
        self._anim_halo.stop()
        self._opacite.setOpacity(1.0)
        self.hide()
        self.demande_id = None

    def _cliquer(self) -> None:
        if not self.bouton.isEnabled() or self.demande_id is None:
            return
        self.bouton.setEnabled(False)                     # double clic : une seule reconnaissance envoyée
        self.bouton.setText("RECONNAISSANCE TRANSMISE À L'ARBITRE…")
        self.reconnue.emit(self.demande_id)

    def reactiver(self) -> None:
        """Échec d'envoi (liaison coupée) : le décideur peut reconnaître à nouveau."""
        self.bouton.setEnabled(True)
        self.bouton.setText(self._texte_bouton)

    # ------------------------------------------------------------ rendu et interception
    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        if self._fond is not None:
            p.drawPixmap(self.rect(), self._fond)
        p.fillRect(self.rect(), self._teinte)
        if self.carte.isVisible():
            p.setRenderHint(QPainter.Antialiasing)
            g = QRectF(self.carte.geometry())
            for i in range(1, 9):                         # halo : anneaux concentriques de plus en plus diffus
                c = QColor(self._accent)
                c.setAlphaF(max(0.0, 0.16 * self._intensite_halo * (1 - i / 9)))
                p.setPen(QPen(c, 4))
                p.drawRoundedRect(g.adjusted(-3 * i, -3 * i, 3 * i, 3 * i), 20 + 3 * i, 20 + 3 * i)
        p.end()

    HAUTEUR_COMPACTE = 640                  # en dessous (ex. zone de travail de l'Arbitre) : mise en page compacte

    def _ajuster_largeur(self) -> None:
        """Carte lisible (titre sur une ligne) sans dépasser la zone cible, quelle que soit la résolution ; zone
        basse : mode compact (icône masquée, marges et polices réduites, détails sur deux colonnes)."""
        self.carte.setMinimumWidth(max(320, min(720, self._cible.width() - 64)))
        compact = self._cible.height() < self.HAUTEUR_COMPACTE
        self.compact = compact
        lay = self.carte.layout()
        lay.setContentsMargins(*((28, 12, 28, 12) if compact else (48, 36, 48, 36)))
        lay.setSpacing(5 if compact else 14)
        self.icone.setVisible(not compact)
        self.titre.setStyleSheet(f"font-size: {22 if compact else 30}px; font-weight: 800; letter-spacing: 1px;")
        self.texte.setStyleSheet(f"font-size: {14 if compact else 17}px;")
        self.details.setStyleSheet(f"font-size: {13 if compact else 15}px; color: #f5f5f4;")
        lignes = getattr(self, "_lignes_details", None)
        if lignes:
            if compact:                          # deux colonnes : moins de hauteur, rien n'est coupé
                lignes = ["   ·   ".join(lignes[i:i + 2]) for i in range(0, len(lignes), 2)]
            self.details.setText("\n".join(lignes))
        self.carte.setMaximumHeight(max(200, self._cible.height() - 16))

    def eventFilter(self, obj, ev) -> bool:
        if obj is self._cible and ev.type() == QEvent.Resize and self.isVisible():
            self.setGeometry(self._cible.rect())          # adaptation aux changements de taille / résolution
            self._ajuster_largeur()
        return False

    def mousePressEvent(self, e) -> None:
        e.accept()                                        # rien ne traverse l'écran

    def keyPressEvent(self, e) -> None:
        if e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space) and self.bouton.hasFocus():
            self._cliquer()
        e.accept()                                        # Échap et raccourcis ne ferment pas l'écran


class EcranResultat(FullScreenAlertOverlay):
    """Écran final de résultat (victoire / défaite par forfait, double forfait) — mêmes conventions que l'alerte.
    Un SEUL bouton, « VOIR LES RÉSULTATS DU COMBAT » : il ouvre le tableau de bord (`voir_resultats`) et vaut
    consultation du résultat (`reconnue`, émis une seule fois ; ne modifie jamais le résultat)."""
    voir_resultats = Signal()

    def __init__(self, cible: QWidget):
        super().__init__(cible)
        self.setObjectName("ecran_resultat")
        self._texte_bouton = BOUTON_RESULTAT
        self.resultat: dict | None = None
        self.variante: str | None = None
        self.bouton_resultats = QPushButton(BOUTON_VOIR_RESULTATS)
        self.bouton_resultats.setObjectName("bouton_voir_resultats")
        self.bouton_resultats.setCursor(Qt.PointingHandCursor)
        self.bouton_resultats.setMinimumHeight(46)
        self.bouton_resultats.clicked.connect(self._voir)
        lay = self.carte.layout()
        lay.insertWidget(lay.indexOf(self.bouton), self.bouton_resultats, alignment=Qt.AlignCenter)
        self.bouton.hide()                              # pas de bouton « J'ai pris connaissance » sur l'écran final
        self._consulte = False

    def _voir(self) -> None:
        """Ouvre le tableau de bord ; la première ouverture vaut consultation du résultat (horodatée par l'Arbitre)."""
        self.voir_resultats.emit()
        if not self._consulte and self.demande_id is not None:
            self._consulte = True
            self.reconnue.emit(self.demande_id)

    def reactiver(self) -> None:
        self._consulte = False                          # consultation non transmise : elle le sera au prochain clic

    def keyPressEvent(self, e) -> None:
        if e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space) and self.bouton_resultats.hasFocus():
            self._voir()
        e.accept()

    def appliquer_palette(self, nom: str) -> None:
        super().appliquer_palette(nom)
        if hasattr(self, "bouton_resultats"):
            accent = PALETTES[nom][1]
            self.bouton_resultats.setStyleSheet(
                f"QPushButton {{ background: transparent; color: {accent}; font-size: 16px; font-weight: 800;"
                f" border: 2px solid {accent}; border-radius: 10px; padding: 8px 24px; }}"
                "QPushButton:hover { background: rgba(255, 255, 255, 0.10); }")

    def afficher_resultat(self, res: dict) -> None:
        """Affiche le résultat structuré de l'Arbitre (aucune possibilité de reprendre la partie)."""
        if self.isVisible() and self.resultat is not None and self.resultat.get("id") == res.get("id"):
            return
        t = textes_resultat(res)
        self.resultat = dict(res)
        self.variante = res.get("variante")
        self.appliquer_palette(t["palette"])
        self.icone.setText(t["icone"])
        self.titre.setText(t["titre"])
        self.sous_titre.setText(t["sous_titre"])
        self.texte.setText(t["texte"])
        self._lignes_details = list(t["details"])
        self.details.setText("\n".join(t["details"]))
        self.details.show()
        self._consulte = bool(res.get("reconnu"))
        self.afficher(res.get("id", "resultat"))
        self.bouton.hide()
        self.bouton_resultats.setFocus()
