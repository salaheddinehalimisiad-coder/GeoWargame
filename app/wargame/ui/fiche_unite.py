"""Composants partagés pour la fiche d'unité (jauges, sous-systèmes) entre MainWindow et ClientWindow."""
from __future__ import annotations

from PySide6.QtWidgets import QLabel, QVBoxLayout

from wargame.moteur.unites import SEUIL_PANNE, TYPES_MOTORISES
from wargame.ui import i18n, style
from wargame.ui.widgets import jauge

SOUS_SYSTEMES_AFFICHES = (
    ("chenilles", "Chenilles", "⚙"),
    ("moteur", "Moteur", "🔧"),
    ("optique", "Optique", "👁"),
    ("armement", "Armement", "🎯"),
    ("equipage", "Équipage", "👤"),
)


def vider_layout(lay: QVBoxLayout) -> None:
    """Retire et détache tous les widgets d'un layout vertical."""
    while lay.count():
        w = lay.takeAt(0).widget()
        if w:
            w.setParent(None)


def remplir_jauges_et_systemes(lay: QVBoxLayout, stats: dict, type_unite: str,
                               sous_systemes: dict | None = None) -> None:
    """Ajoute les jauges principales (i18n), l'endurance UAV et l'état des sous-systèmes."""
    couleurs_i18n = (
        ("Santé",     i18n.t("sante"),     style.JAUGE_SANTE),
        ("Morale",    i18n.t("morale"),    style.JAUGE_MORAL),
        ("Munitions", i18n.t("munitions"), style.JAUGE_MUNITIONS),
        ("Carburant", i18n.t("carburant"), style.JAUGE_CARBURANT),
    )
    for k, label_i18n, c in couleurs_i18n:
        lay.addWidget(jauge(label_i18n, float(stats.get(k, 100)), c))

    if type_unite == "air":
        end_val = float(stats.get("Endurance", 8))
        lay.addWidget(jauge(i18n.t("endurance"), end_val / 8 * 100, "#7e57c2"))

    if type_unite in TYPES_MOTORISES:
        ss = sous_systemes or {}
        lay.addWidget(QLabel("<b>Sous-systèmes</b>", objectName="sous_titre"))
        for cle, label, icone in SOUS_SYSTEMES_AFFICHES:
            pct = float(ss.get(cle, 100.0))
            etat = (style.VERT_OK if pct >= SEUIL_PANNE
                    else (style.ORANGE_ATTENTE if pct > 0 else style.ROUGE_ALERTE))
            lay.addWidget(QLabel(f"{icone} {label} : <span style='color:{etat}'><b>{pct:.0f} %</b></span>"))
