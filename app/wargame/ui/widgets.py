"""Briques d'interface : sections repliables groupées dans des panneaux défilants."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QScrollArea, QSizePolicy,
                               QToolButton, QVBoxLayout, QWidget)


class Section(QFrame):
    """Carte avec un en-tête cliquable : le contenu s'affiche ou se replie."""

    def __init__(self, titre: str, contenu: QWidget, ouverte: bool = True, parent=None):
        super().__init__(parent)
        self.setObjectName("carte_section")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 2, 10, 10)
        lay.setSpacing(6)
        self.entete = QToolButton(objectName="entete_section")
        self.entete.setText(titre)
        self.entete.setCheckable(True)
        self.entete.setChecked(ouverte)
        self.entete.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.entete.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.entete.toggled.connect(self.basculer)
        lay.addWidget(self.entete)
        self.contenu = contenu
        lay.addWidget(contenu)
        self.basculer(ouverte)

    def basculer(self, ouverte: bool) -> None:
        self.entete.setArrowType(Qt.DownArrow if ouverte else Qt.RightArrow)
        self.contenu.setVisible(ouverte)
        if self.entete.isChecked() != ouverte:
            self.entete.setChecked(ouverte)


class Panneau(QScrollArea):
    """Colonne défilante de sections, avec « Tout déplier / Tout replier »."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget(objectName="panneau")
        self._lay = QVBoxLayout(inner)
        self._lay.setContentsMargins(10, 10, 10, 10)
        self._lay.setSpacing(10)
        barre = QHBoxLayout()
        for txt, val in (("Tout déplier", True), ("Tout replier", False)):
            b = QPushButton(txt)
            b.setFlat(True)
            b.clicked.connect(lambda _=False, v=val: self.tout(v))
            barre.addWidget(b)
        barre.addStretch(1)
        self._lay.addLayout(barre)
        self._lay.addStretch(1)
        self.setWidget(inner)
        self.sections: list[Section] = []

    def ajouter(self, titre: str, contenu: QWidget, ouverte: bool = True) -> Section:
        s = Section(titre, contenu, ouverte)
        self._lay.insertWidget(self._lay.count() - 1, s)
        self.sections.append(s)
        return s

    def tout(self, ouvrir: bool) -> None:
        for s in self.sections:
            s.basculer(ouvrir)


def colonne(*widgets, marge: int = 0, espace: int = 6) -> QWidget:
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(marge, marge, marge, marge)
    lay.setSpacing(espace)
    for x in widgets:
        lay.addWidget(x)
    return w


def jauge(libelle: str, valeur: float, couleur: str) -> QWidget:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lab = QLabel(libelle)
    lab.setMinimumWidth(90)
    bar = QProgressBar()
    bar.setRange(0, 100)
    bar.setValue(int(max(0, min(100, valeur))))
    bar.setFormat(f"{valeur:.0f} %")
    bar.setTextVisible(True)
    from wargame.ui.style import style_jauge
    bar.setStyleSheet(style_jauge(couleur))
    lay.addWidget(lab)
    lay.addWidget(bar, 1)
    return w


class JaugeRapportForce(QWidget):
    """Jauge bipolaire « Balance of Power » : part du potentiel de combat (Σ VPC) Bleu vs Rouge.

    Le Bleu remplit depuis la gauche, le Rouge depuis la droite ; le repère central marque l'équilibre.
    `estime=True` signale que la valeur adverse vient des seuls contacts (vue filtrée par le brouillard)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.bleu, self.rouge, self.estime = 0.0, 0.0, False
        self.setMinimumSize(260, 30)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.setToolTip("Rapport de force : cumul des VPC des unités actives de chaque camp.")

    def definir(self, bleu: float, rouge: float, estime: bool = False) -> None:
        self.bleu, self.rouge, self.estime = max(0.0, bleu), max(0.0, rouge), estime
        tot = self.bleu + self.rouge
        part = 100 * self.bleu / tot if tot else 50
        self.setToolTip(f"Rapport de force — Bleu {self.bleu:.0f} VPC ({part:.0f} %) · Rouge {self.rouge:.0f} VPC"
                        f"{' (estimé d’après les contacts)' if estime else ''}")
        self.update()

    @property
    def part_bleu(self) -> float:
        tot = self.bleu + self.rouge
        return self.bleu / tot if tot else 0.5

    def paintEvent(self, _e) -> None:
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen

        from wargame.ui import style
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        barre = QRectF(56, h / 2 - 6, w - 112, 12)
        p.setPen(QPen(QColor(style.LINE_FORTE), 1))
        p.setBrush(QColor(style.CANVAS))
        p.drawRoundedRect(barre, 3, 3)
        xs = barre.left() + barre.width() * self.part_bleu
        gb = QLinearGradient(barre.left(), 0, xs, 0)
        gb.setColorAt(0, QColor(style.BLEU_AMI).darker(160))
        gb.setColorAt(1, QColor(style.BLEU_AMI))
        p.setPen(Qt.NoPen)
        p.setBrush(gb)
        p.drawRoundedRect(QRectF(barre.left() + 1, barre.top() + 1, xs - barre.left() - 1, barre.height() - 2), 2, 2)
        gr = QLinearGradient(xs, 0, barre.right(), 0)
        gr.setColorAt(0, QColor(style.ROUGE_HOSTILE))
        gr.setColorAt(1, QColor(style.ROUGE_HOSTILE).darker(160))
        p.setBrush(gr)
        p.drawRoundedRect(QRectF(xs, barre.top() + 1, barre.right() - xs - 1, barre.height() - 2), 2, 2)
        # repère d'équilibre et curseur
        p.setPen(QPen(QColor(style.OR_TACTIQUE), 1, Qt.DashLine))
        cx = barre.center().x()
        p.drawLine(int(cx), int(barre.top() - 4), int(cx), int(barre.bottom() + 4))
        p.setPen(QPen(QColor("white"), 2))
        p.drawLine(int(xs), int(barre.top() - 2), int(xs), int(barre.bottom() + 2))
        f = QFont("Consolas")
        f.setPointSize(9)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(style.BLEU_AMI))
        p.drawText(QRectF(0, 0, 52, h), Qt.AlignRight | Qt.AlignVCenter, f"{self.bleu:.0f}")
        p.setPen(QColor(style.ROUGE_HOSTILE))
        txt = f"{self.rouge:.0f}{'?' if self.estime else ''}"
        p.drawText(QRectF(w - 52, 0, 52, h), Qt.AlignLeft | Qt.AlignVCenter, txt)
        p.end()
