"""Module d'internationalisation bilingue Français / Arabe (ar_SA) avec support RTL.

Porté des fonctionnalités bilingues du prototype C++ WarGameQt (`D:\\WarGameQt`).
Permet d'inverser dynamiquement le sens de lecture et de disposition de l'interface
(`setLayoutDirection(Qt.RightToLeft)` / `Qt.LeftToRight`).
"""
from __future__ import annotations

from typing import Literal

Langue = Literal["fr", "ar"]

LANGUE_COURANTE: Langue = "fr"

TRADUCTIONS: dict[str, dict[Langue, str]] = {
    # Fenêtre et menus
    "titre_fenetre": {
        "fr": "Wargame — Entraînement à la prise de décision",
        "ar": "لعبة الحرب — التدريب التكتيكي على اتخاذ القرار",
    },
    "menu_fichier": {"fr": "&Fichier", "ar": "ملف"},
    "menu_affichage": {"fr": "&Affichage", "ar": "عرض"},
    "menu_arbitrage": {"fr": "&Arbitrage", "ar": "تحكيم"},
    "menu_aide": {"fr": "&Aide", "ar": "مساعدة"},
    "ouvrir_carte": {"fr": "Ouvrir une carte…", "ar": "فتح خريطة…"},
    "ouvrir_scenario": {"fr": "Ouvrir un scénario…", "ar": "فتح سيناريو…"},
    "enregistrer_scenario": {"fr": "Enregistrer le scénario sous…", "ar": "حفظ السيناريو باسم…"},
    "quitter": {"fr": "Quitter", "ar": "خروج"},
    "carte_seule": {"fr": "Mode carte seule", "ar": "وضع الخريطة فقط"},
    "relief_3d": {"fr": "Relief pseudo-3D", "ar": "تضاريس ثلاثية الأبعاد"},
    "arbitre_neutraliser": {"fr": "Neutraliser l'unité sélectionnée", "ar": "تحييد الوحدة المحددة"},
    "arbitre_ravitailler": {"fr": "Réapprovisionner l'unité sélectionnée (100% Mun/Carb)", "ar": "إعادة تموين الوحدة (100% ذخيرة/وقود)"},
    "arbitre_repositionner": {"fr": "Repositionner l'unité sur la cellule sélectionnée", "ar": "إعادة تموضع الوحدة إلى الخلية المحددة"},
    "carte_menace": {"fr": "Afficher la carte de menace (Threat Heatmap)", "ar": "عرض خريطة التهديد الحرارية"},

    # Phases
    "phase_ordres": {"fr": "PHASE D'ORDRES", "ar": "مرحلة إصدار الأوامر"},
    "phase_mvt": {"fr": "MOUVEMENT & DÉTECTION", "ar": "الحركة والاستكشاف"},
    "phase_combat": {"fr": "RÉSOLUTION DU COMBAT", "ar": "فض الاشتباك والقتال"},
    "phase_fin": {"fr": "FIN DE TOUR", "ar": "نهاية الدور"},
    "valider_ordres": {"fr": "VALIDER LES ORDRES", "ar": "تأكيد الأوامر"},
    "phase_suivante": {"fr": "Phase suivante  ▶", "ar": "المرحلة التالية  ◀"},

    # Camps
    "blue": {"fr": "Bleu", "ar": "الأزرق"},
    "red": {"fr": "Rouge", "ar": "الأحمر"},

    # Types d'unités
    "tank": {"fr": "Blindé", "ar": "مدرعة / دبابة"},
    "infantry": {"fr": "Infanterie", "ar": "مشاة"},
    "mech_infantry": {"fr": "Infanterie mécanisée", "ar": "مشاة ميكانيكية"},
    "artillery": {"fr": "Artillerie", "ar": "مدفعية"},
    "defense": {"fr": "Défense sol-air", "ar": "دفاع جوي"},
    "observation": {"fr": "Reconnaissance", "ar": "استطلاع"},
    "supply": {"fr": "Soutien logistique", "ar": "إمداد ودعم لوجستي"},
    "ew": {"fr": "Guerre électronique", "ar": "حرب إلكترونية"},
    "fort": {"fr": "Fortification", "ar": "تحصينات"},
    "air": {"fr": "Aérien (UAV / Drone)", "ar": "سلاح الجو / مسيرة"},

    # Commandes et jauges
    "sante": {"fr": "Santé", "ar": "الحالة / الجاهزية"},
    "morale": {"fr": "Morale", "ar": "الروح المعنوية"},
    "munitions": {"fr": "Munitions", "ar": "الذخيرة"},
    "carburant": {"fr": "Carburant", "ar": "الوقود"},
    "endurance": {"fr": "Autonomie drone", "ar": "بطارية المسيرة"},
    "portee_tir": {"fr": "Portée de tir direct", "ar": "مدى الرماية المباشرة"},
    "aucune_unite": {"fr": "Aucune unité sélectionnée.", "ar": "لم يتم اختيار أي وحدة."},
}


def t(cle: str, lang: Langue | None = None) -> str:
    """Traduit une clé technique dans la langue active (par défaut `LANGUE_COURANTE`)."""
    code = lang or LANGUE_COURANTE
    entree = TRADUCTIONS.get(cle)
    if entree is None:
        return cle
    return entree.get(code, entree.get("fr", cle))


def definir_langue(lang: Langue) -> None:
    """Définit la langue globale et met à jour l'orientation LTR / RTL de l'application."""
    global LANGUE_COURANTE
    LANGUE_COURANTE = lang
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        if app:
            direction = Qt.RightToLeft if lang == "ar" else Qt.LeftToRight
            app.setLayoutDirection(direction)
    except Exception:
        pass

