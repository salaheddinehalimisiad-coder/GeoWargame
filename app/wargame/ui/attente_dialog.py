"""Écran d'attente bloquant pour les joueurs après authentification (avant le lancement par l'Arbitre)."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QDialog, QLabel, QPushButton, QVBoxLayout, QWidget

from wargame.reseau.client import ClientCommandant
from wargame.ui import style


class _RouletteAttente(QWidget):
    """Indicateur rotatif fluide (roulette de chargement) dessiné via QPainter."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._angle = 0
        self.setFixedSize(72, 72)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._avancer)
        self._timer.start(30)

    def _avancer(self) -> None:
        self._angle = (self._angle + 8) % 360
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect().adjusted(8, 8, -8, -8)
        p.setPen(QPen(QColor("#cbd5e1"), 6))
        p.drawEllipse(r)
        pen = QPen(QColor(style.INDIGO), 6)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.drawArc(r, -self._angle * 16, 110 * 16)


class AttenteDialog(QDialog):
    """Bloque l'accès à la carte tant que l'Arbitre n'a pas cliqué « Lancer le combat »."""

    _msg_recu = Signal(dict)
    _deconnecte = Signal()

    def __init__(self, client: ClientCommandant, identifiant: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Al Qarar (القرار) — En attente de l'Arbitre")
        self.setMinimumWidth(460)
        self.setStyleSheet(style.QSS)
        self.client = client
        self.match_info: dict | None = None

        lay = QVBoxLayout(self)
        lay.setSpacing(14)
        lay.setAlignment(Qt.AlignCenter)

        self.spinner = _RouletteAttente(self)
        lay.addWidget(self.spinner, 0, Qt.AlignCenter)

        self.lbl_msg = QLabel("<b>L'arbitre est en train de régler la configuration du combat…</b>")
        self.lbl_msg.setTextFormat(Qt.RichText)
        self.lbl_msg.setAlignment(Qt.AlignCenter)
        self.lbl_msg.setWordWrap(True)
        lay.addWidget(self.lbl_msg)

        self.lbl_camp = QLabel(f"Connecté en tant que « {identifiant} » — en attente d'affectation d'équipe…",
                               objectName="sous_titre")
        self.lbl_camp.setAlignment(Qt.AlignCenter)
        self.lbl_camp.setWordWrap(True)
        lay.addWidget(self.lbl_camp)

        self.b_annuler = QPushButton("Se déconnecter")
        self.b_annuler.clicked.connect(self.reject)
        lay.addWidget(self.b_annuler, 0, Qt.AlignCenter)

        self._msg_recu.connect(self._traiter, Qt.QueuedConnection)
        self._deconnecte.connect(self._sur_deconnexion, Qt.QueuedConnection)
        self.client.sur_message = lambda m: self._msg_recu.emit(m)
        self.client.sur_deconnexion = lambda: self._deconnecte.emit()

        if self.client.camp in ("blue", "red"):
            self._maj_camp(self.client.camp)

    def _maj_camp(self, camp: str | None) -> None:
        if camp == "blue":
            self.lbl_camp.setText("Équipe assignée : <b style='color:#1d4ed8'>Équipe Bleue (ANP)</b>")
        elif camp == "red":
            self.lbl_camp.setText("Équipe assignée : <b style='color:#dc2626'>Équipe Rouge (Force hostile)</b>")
        else:
            self.lbl_camp.setText("En attente d'affectation d'équipe par l'Arbitre…")
        self.lbl_camp.setTextFormat(Qt.RichText)

    def _traiter(self, msg: dict) -> None:
        t = msg.get("type")
        if t == "lobby_status":
            self._maj_camp(msg.get("camp"))
        elif t == "match_start":
            self.match_info = msg
            self.accept()

    def _sur_deconnexion(self) -> None:
        self.lbl_msg.setText("<b style='color:#dc2626'>Connexion perdue avec l'Arbitre.</b>")
        self.lbl_camp.setText("Vérifiez le Wi-Fi et reconnectez-vous.")

    def done(self, r: int) -> None:
        self.spinner._timer.stop()
        super().done(r)

    def closeEvent(self, e) -> None:
        self.spinner._timer.stop()
        super().closeEvent(e)
