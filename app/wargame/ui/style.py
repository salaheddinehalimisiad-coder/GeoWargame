"""Thème « C4ISR CommandView — Dark Tactical » : salle d'opérations, haute lisibilité.

Principes (critères ergonomiques de Bastien & Scapin) :
- guidage / groupement : panneaux sur une surface unique (#111827) séparés par des filets discrets ;
- lisibilité : texte clair sur fond sombre, contraste ≥ 7:1 pour le texte principal ;
- signifiance des codes : couleurs tactiques normalisées et réservées à leur sens
  (bleu = ami, rouge = hostile, or = attention / objectif, vert = nominal) ;
- homogénéité : coordonnées, horloge et valeurs numériques en police à chasse fixe.

Les noms historiques des constantes (NAVY, INDIGO, GOLD…) sont conservés : ils sont importés par
les autres modules d'interface.
"""

# ---- surfaces
CANVAS = "#0b0f19"          # fond général (salle d'opérations)
SURFACE = "#111827"         # docks, panneaux, barres
SURFACE_2 = "#162033"       # champs, en-têtes, éléments en relief
LINE = "#1f293d"            # bordures subtiles
LINE_FORTE = "#2c3a55"
SEPARATEUR = "#1f2937"      # séparateurs fins entre panneaux
ONGLET_ACTIF = "#1e293b"    # onglets du panneau bas (style VS Code)
ONGLET_INACTIF = "#0f172a"
MAP_BG = "#0b1035"

# ---- texte
INK = "#e5e9f2"             # texte principal
MUTED = "#8b97b0"           # texte secondaire
DIM = "#5d6a85"

# ---- accents tactiques normalisés
BLEU_AMI = "#3b82f6"
ROUGE_HOSTILE = "#ef4444"
OR_TACTIQUE = "#f59e0b"
VERT_RADAR = "#10b981"
CYAN = "#22d3ee"

# ---- alias historiques (compatibilité des imports existants)
NAVY = BLEU_AMI
INDIGO = "#60a5fa"
BLUE_LIGHT = "#1e3a8a"
GOLD = OR_TACTIQUE
BLUE_SIDE = BLEU_AMI
RED_SIDE = ROUGE_HOSTILE
VERT_OK = VERT_RADAR
ORANGE_ATTENTE = OR_TACTIQUE
ROUGE_ALERTE = ROUGE_HOSTILE

# ---- couleurs des jauges de ressources
JAUGE_SANTE = VERT_RADAR
JAUGE_CARBURANT = "#fb923c"
JAUGE_MUNITIONS = OR_TACTIQUE
JAUGE_MORAL = "#60a5fa"

MONO = "'Cascadia Code','JetBrains Mono','Consolas','Courier New',monospace"


def rgba(couleur: str, alpha: int) -> str:
    """'#rrggbb' + alpha (0-255) -> 'rgba(r,g,b,a)' (Qt interprète #rrggbbaa comme #aarrggbb)."""
    c = couleur.lstrip("#")
    r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    return f"rgba({r},{g},{b},{alpha})"


def style_jauge(couleur: str) -> str:
    """Barre de ressource « technologique » : rail sombre, remplissage dégradé lumineux."""
    return (f"QProgressBar {{ background:{CANVAS}; border:1px solid {LINE_FORTE}; border-radius:3px; height:10px;"
            f" font-family:{MONO}; font-size:11px; color:{INK}; text-align:center; }}"
            f"QProgressBar::chunk {{ border-radius:2px; background:qlineargradient(x1:0,y1:0,x2:1,y2:0,"
            f" stop:0 {rgba(couleur, 85)}, stop:1 {couleur}); }}")


QSS = f"""
* {{ font-family:'Inter','Segoe UI',sans-serif; font-size:13px; color:{INK}; }}
QMainWindow, QWidget#fond, QDialog {{ background:{CANVAS}; }}
QWidget#panneau, QScrollArea, QScrollArea > QWidget > QWidget {{ background:{SURFACE}; border:none; }}
QToolTip {{ background:{SURFACE_2}; color:{INK}; border:1px solid {LINE_FORTE}; padding:4px 6px; }}
QMenuBar {{ background:{SURFACE}; border-bottom:1px solid {LINE}; }}
QMenuBar::item {{ padding:6px 10px; background:transparent; }}
QMenuBar::item:selected, QMenu::item:selected {{ background:{BLUE_LIGHT}; color:white; }}
QMenu {{ background:{SURFACE}; border:1px solid {LINE_FORTE}; }}
QMenu::item {{ padding:5px 18px; }}
QMenu::separator {{ height:1px; background:{LINE}; margin:4px 8px; }}
QToolBar {{ background:{SURFACE}; border:none; border-bottom:1px solid {LINE}; spacing:10px; padding:6px 10px; }}
QToolBar QToolButton {{ background:transparent; border:1px solid transparent; border-radius:4px; padding:4px 8px; color:{INK}; }}
QToolBar QToolButton:hover {{ border-color:{LINE_FORTE}; background:{SURFACE_2}; }}
QStatusBar {{ background:{SURFACE}; border-top:1px solid {LINE}; color:{MUTED}; font-family:{MONO}; font-size:12px; }}
QStatusBar QLabel {{ color:{MUTED}; }}
QDockWidget {{ titlebar-close-icon:none; color:{INK}; }}
QDockWidget::title {{ background:{SURFACE}; padding:8px 12px; border-bottom:1px solid {LINE};
    font-weight:bold; color:{OR_TACTIQUE}; text-transform:uppercase; letter-spacing:1px; }}
QFrame#carte_section {{ background:{CANVAS}; border:1px solid {LINE}; border-radius:6px; }}
QToolButton#entete_section {{ background:transparent; border:none; font-weight:bold; font-size:12px; color:{CYAN};
    padding:8px 6px; text-align:left; letter-spacing:1px; }}
QToolButton#entete_section:hover {{ color:white; }}
QComboBox, QLineEdit, QSpinBox {{ background:{SURFACE_2}; border:1px solid {LINE_FORTE}; border-radius:4px;
    padding:5px 8px; min-height:20px; color:{INK}; }}
QComboBox:hover, QLineEdit:focus {{ border-color:{BLEU_AMI}; }}
QComboBox QAbstractItemView {{ background:{SURFACE}; border:1px solid {LINE_FORTE}; selection-background-color:{BLUE_LIGHT}; }}
QPushButton {{ background:{SURFACE_2}; border:1px solid {LINE_FORTE}; border-radius:4px; padding:6px 12px; color:{INK}; }}
QPushButton:hover {{ border-color:{BLEU_AMI}; color:white; }}
QPushButton:pressed {{ background:{BLUE_LIGHT}; }}
QPushButton:disabled {{ color:{DIM}; border-color:{LINE}; }}
QPushButton:flat {{ background:transparent; border:none; color:{MUTED}; }}
QPushButton:flat:hover {{ color:white; }}
QPushButton#primaire {{ background:{BLEU_AMI}; color:white; border:none; font-weight:bold; padding:8px 16px; }}
QPushButton#primaire:hover {{ background:#2563eb; }}
QPushButton#primaire:disabled {{ background:{LINE_FORTE}; color:{DIM}; }}
QPushButton#valider {{ background:{VERT_RADAR}; color:#04140e; border:none; font-weight:bold; padding:8px 18px; border-radius:4px; }}
QPushButton#valider:hover {{ background:#34d399; }}
QPushButton#valider:disabled {{ background:{LINE_FORTE}; color:{DIM}; }}
QPushButton#appliquer {{ background:transparent; border:1px solid {VERT_RADAR}; color:{VERT_RADAR}; font-weight:bold; }}
QPushButton#appliquer:hover {{ background:{VERT_RADAR}; color:#04140e; }}
QCheckBox {{ spacing:8px; color:{INK}; }}
QCheckBox::indicator {{ width:15px; height:15px; border:1px solid {LINE_FORTE}; border-radius:3px; background:{SURFACE_2}; }}
QCheckBox::indicator:checked {{ background:{BLEU_AMI}; border-color:{BLEU_AMI}; }}
QTableWidget, QListWidget {{ background:{CANVAS}; border:1px solid {LINE}; border-radius:4px; gridline-color:{LINE};
    alternate-background-color:#0f1522; selection-background-color:{BLUE_LIGHT}; selection-color:white; color:{INK}; }}
QTreeWidget, QTreeView {{ background:{CANVAS}; border:1px solid {LINE}; border-radius:4px; color:{INK};
    alternate-background-color:#0f1522; selection-background-color:{BLUE_LIGHT}; selection-color:white; }}
QTreeView::item {{ padding:2px 0; }}
QTreeView::item:hover {{ background:{SURFACE_2}; }}
QHeaderView::section {{ background:{SURFACE_2}; color:{OR_TACTIQUE}; border:none; border-bottom:1px solid {LINE_FORTE};
    padding:6px; font-weight:bold; }}
QTableCornerButton::section {{ background:{SURFACE_2}; border:none; }}
QTabWidget::pane {{ border:none; background:{SURFACE}; }}
QTabBar::tab {{ background:transparent; padding:8px 16px; color:{MUTED}; border-bottom:2px solid transparent; }}
QTabBar::tab:hover {{ color:{INK}; }}
QTabBar::tab:selected {{ color:white; border-bottom:2px solid {OR_TACTIQUE}; font-weight:bold; }}
QSlider::groove:horizontal {{ height:4px; background:{LINE_FORTE}; border-radius:2px; }}
QSlider::sub-page:horizontal {{ background:{BLEU_AMI}; border-radius:2px; }}
QSlider::handle:horizontal {{ background:{OR_TACTIQUE}; width:14px; margin:-6px 0; border-radius:7px; }}
QLabel {{ background:transparent; }}
QLabel#horloge {{ font-family:{MONO}; font-size:15px; font-weight:bold; color:{VERT_RADAR}; letter-spacing:1px; }}
QLabel#sous_titre {{ color:{MUTED}; }}
QLabel#mono {{ font-family:{MONO}; color:{INK}; }}
QLabel#pastille {{ background:{SURFACE_2}; color:{INK}; border:1px solid {LINE_FORTE}; border-radius:3px; padding:3px 10px; font-weight:bold; font-family:{MONO}; }}
QLabel#pastille_ok {{ background:rgba(16,185,129,40); color:{VERT_RADAR}; border:1px solid {VERT_RADAR}; border-radius:3px; padding:3px 10px; font-weight:bold; font-family:{MONO}; }}
QLabel#pastille_attente {{ background:rgba(245,158,11,40); color:{OR_TACTIQUE}; border:1px solid {OR_TACTIQUE}; border-radius:3px; padding:3px 10px; font-weight:bold; font-family:{MONO}; }}
QLabel#pastille_alerte {{ background:rgba(239,68,68,45); color:#fca5a5; border:1px solid {ROUGE_HOSTILE}; border-radius:3px; padding:3px 10px; font-weight:bold; font-family:{MONO}; }}
QLabel#badge_faible {{ background:rgba(16,185,129,40); color:{VERT_RADAR}; border-radius:3px; padding:2px 8px; font-weight:bold; font-size:11px; }}
QLabel#badge_modere {{ background:rgba(245,158,11,40); color:{OR_TACTIQUE}; border-radius:3px; padding:2px 8px; font-weight:bold; font-size:11px; }}
QLabel#badge_eleve {{ background:rgba(239,68,68,45); color:#fca5a5; border-radius:3px; padding:2px 8px; font-weight:bold; font-size:11px; }}
QLabel#bop_bleu {{ font-family:{MONO}; font-weight:bold; color:{BLEU_AMI}; }}
QLabel#bop_rouge {{ font-family:{MONO}; font-weight:bold; color:{ROUGE_HOSTILE}; }}
QFrame#option_carte {{ background:{CANVAS}; border:1px solid {LINE_FORTE}; border-radius:6px; }}
QFrame#option_carte[recommandee="true"] {{ border:1px solid {VERT_RADAR}; background:rgba(16,185,129,18); }}
QFrame#option_carte[selectionnee="true"] {{ border:2px solid {CYAN}; }}
QToolButton#icone {{ background:{SURFACE_2}; border:1px solid {LINE_FORTE}; border-radius:4px; padding:5px; }}
QToolButton#icone:hover {{ border-color:{BLEU_AMI}; }}
QListWidget#console {{ font-family:{MONO}; font-size:12px; background:#05080f; color:#a7f3d0; border:1px solid {LINE}; border-radius:4px; }}
QListWidget#console::item {{ padding:2px 4px; }}
QProgressBar {{ background:{CANVAS}; border:1px solid {LINE_FORTE}; border-radius:3px; height:10px; text-align:center;
    font-family:{MONO}; font-size:11px; color:{INK}; }}
QProgressBar::chunk {{ border-radius:2px; background:{BLEU_AMI}; }}
QFrame#hex_hud {{ background:rgba(11,15,25,240); border:1px solid {LINE_FORTE}; border-radius:6px; }}
QLabel#hud_titre {{ color:{OR_TACTIQUE}; font-weight:bold; font-size:13px; font-family:{MONO}; }}
QLabel#hud_corps {{ color:{INK}; font-size:12px; }}
QScrollBar:vertical {{ width:10px; background:transparent; }}
QScrollBar::handle:vertical {{ background:{LINE_FORTE}; border-radius:5px; min-height:30px; }}
QScrollBar:horizontal {{ height:10px; background:transparent; }}
QScrollBar::handle:horizontal {{ background:{LINE_FORTE}; border-radius:5px; min-width:30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height:0; width:0; }}
QMessageBox {{ background:{SURFACE}; }}
/* ---- en-tête C4ISR ---- */
QToolBar#entete {{ background:#080c15; border-bottom:1px solid {SEPARATEUR}; padding:4px 10px; spacing:6px; }}
QToolBar#situation {{ background:{SURFACE}; border-bottom:1px solid {SEPARATEUR}; padding:4px 10px; spacing:8px; }}
QLabel#embleme {{ color:{OR_TACTIQUE}; font-size:26px; padding:0 4px; }}
QLabel#titre_app {{ color:#ffffff; padding-right:14px; }}
QToolButton#nav {{ background:transparent; border:none; border-bottom:2px solid transparent; color:#94a3b8;
    padding:9px 8px; font-size:13px; }}
QToolButton#nav:hover {{ color:#ffffff; background:{ONGLET_ACTIF}; }}
QToolButton#nav:checked {{ color:#ffffff; background:{ONGLET_ACTIF}; border-bottom:2px solid {BLEU_AMI}; font-weight:bold; }}
QLabel#statut_sim {{ color:{VERT_RADAR}; font-family:{MONO}; font-size:12px; padding:0 8px; }}
QLabel#statut_sim[termine="true"] {{ color:{OR_TACTIQUE}; }}
QLabel#horloge_reelle {{ color:{INK}; font-family:{MONO}; font-size:13px; padding-left:8px; }}
QLabel#delai {{ color:{OR_TACTIQUE}; font-family:{MONO}; font-size:14px; font-weight:bold; padding:0 8px; }}
QLabel#delai[urgent="true"] {{ color:{ROUGE_HOSTILE}; }}
QToolButton#btn_auto {{ background:{SURFACE_2}; border:1px solid {LINE_FORTE}; border-radius:4px; padding:5px 10px; color:{INK}; }}
QToolButton#btn_auto:checked {{ background:{OR_TACTIQUE}; color:#111; border-color:{OR_TACTIQUE}; font-weight:bold; }}
QLabel#etiquette {{ color:{DIM}; font-size:10px; font-weight:bold; letter-spacing:1px; }}
/* ---- cartes du tableau de bord ---- */
QFrame#tb_carte {{ background:{SURFACE}; border:1px solid {SEPARATEUR}; border-radius:6px; }}
QLabel#titre_carte {{ color:#e2e8f0; font-weight:bold; font-size:12px; }}
QWidget#page_centrale {{ background:{CANVAS}; }}
QFrame#kpi {{ background:transparent; border:none; }}
QLabel#kpi_libelle {{ color:#cbd5e1; font-size:12px; }}
QLabel#kpi_sous {{ color:{DIM}; font-size:10px; }}
QLabel#kpi_icone {{ color:{MUTED}; font-size:18px; padding:0 6px; }}
QLabel#kpi_valeur {{ color:#ffffff; font-family:{MONO}; font-size:17px; font-weight:bold; }}
QFrame#carte_camp_blue {{ background:rgba(59,130,246,18); border:1px solid rgba(59,130,246,90); border-left:3px solid {BLEU_AMI}; border-radius:5px; }}
QFrame#carte_camp_red {{ background:rgba(239,68,68,16); border:1px solid rgba(239,68,68,80); border-left:3px solid {ROUGE_HOSTILE}; border-radius:5px; }}
QFrame#carte_soutien {{ background:rgba(16,185,129,14); border:1px solid rgba(16,185,129,70); border-radius:5px; }}
QLabel#camp_nom {{ color:#e2e8f0; font-weight:bold; }}
QLabel#camp_vpc {{ font-family:{MONO}; font-size:16px; font-weight:bold; color:#ffffff; }}
QFrame#alerte_ligne {{ background:transparent; border:none; border-bottom:1px solid {SEPARATEUR}; }}
QToolButton#segment {{ background:{ONGLET_INACTIF}; color:#94a3b8; border:1px solid {SEPARATEUR}; padding:4px 10px; }}
QToolButton#segment:checked {{ background:{ONGLET_ACTIF}; color:#ffffff; border-bottom:2px solid {BLEU_AMI}; }}
QToolButton#btn_carte {{ background:rgba(11,15,25,215); color:#e5e9f2; border:1px solid {LINE_FORTE}; border-radius:6px;
    font-size:17px; }}
QToolButton#btn_carte:hover {{ border-color:{BLEU_AMI}; color:#ffffff; }}
QFrame#mission {{ background:rgba(239,68,68,10); border:1px solid {SEPARATEUR}; border-radius:6px; }}
QLabel#mc_entete {{ background:{ONGLET_INACTIF}; color:#94a3b8; padding:4px; font-size:11px; font-weight:bold; }}
QLabel#mc_entete_actif {{ background:rgba(16,185,129,45); color:#ffffff; padding:4px; font-size:11px; font-weight:bold;
    border-bottom:2px solid {VERT_RADAR}; }}
QLabel#mc_critere {{ background:{ONGLET_INACTIF}; color:#cbd5e1; padding:4px 6px; font-size:11px; }}
QLabel#mc_cellule {{ background:#0d1424; color:{INK}; padding:4px; font-family:{MONO}; font-size:11px; }}
QLabel#mc_meilleur {{ background:rgba(16,185,129,55); color:#ffffff; padding:4px; font-family:{MONO}; font-size:11px; font-weight:bold; }}
/* ---- séparateurs fins entre panneaux (poignées de redimensionnement) ---- */
QMainWindow::separator {{ background:{SEPARATEUR}; width:3px; height:3px; }}
QMainWindow::separator:hover {{ background:{BLEU_AMI}; }}
QSplitter::handle {{ background:{SEPARATEUR}; }}
QSplitter::handle:hover {{ background:{BLEU_AMI}; }}
/* ---- panneau inférieur « style VS Code » ---- */
QWidget#entete_suivi {{ background:{ONGLET_INACTIF}; border-top:1px solid {SEPARATEUR}; border-bottom:1px solid {SEPARATEUR}; }}
QTabBar#onglets_bas {{ background:transparent; border:none; }}
QTabBar#onglets_bas::tab {{ background:{ONGLET_INACTIF}; color:#94a3b8; padding:6px 14px; margin:0; min-width:70px;
    border:none; border-top:2px solid transparent; font-size:11px; letter-spacing:1px; }}
QTabBar#onglets_bas::tab:hover {{ color:#e2e8f0; }}
QTabBar#onglets_bas::tab:selected {{ background:{ONGLET_ACTIF}; color:#ffffff; border-top:2px solid {BLEU_AMI}; font-weight:bold; }}
QToolButton#ctrl_panneau, QToolButton#ctrl_panneau_fermer {{ background:transparent; border:none; border-radius:3px;
    color:#94a3b8; font-size:13px; }}
QToolButton#ctrl_panneau:hover {{ background:{ONGLET_ACTIF}; color:#ffffff; }}
QToolButton#ctrl_panneau_fermer:hover {{ background:{ROUGE_HOSTILE}; color:#ffffff; }}
QToolButton#btn_suivi {{ background:transparent; border:1px solid transparent; border-radius:3px; padding:1px 8px;
    color:{MUTED}; font-family:{MONO}; font-size:11px; }}
QToolButton#btn_suivi:hover {{ border-color:{LINE_FORTE}; color:{INK}; }}
QToolButton#btn_suivi[actif="true"] {{ color:{BLEU_AMI}; }}
"""
