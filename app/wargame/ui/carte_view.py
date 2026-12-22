"""Vue cartographique : grille hexagonale, couches, sélection, survol, unités du scénario."""
from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QWheelEvent
from PySide6.QtWidgets import (QGraphicsEllipseItem, QGraphicsItem, QGraphicsPathItem, QGraphicsPolygonItem,
                               QGraphicsScene, QGraphicsSimpleTextItem, QGraphicsView)

from wargame.sig.carte import Carte
from wargame.ui import thematique as th

SCALE = 0.01   # 1 unité de scène = 100 m ; l'axe y est inversé pour garder le nord en haut

ASSETS_ICONS = Path(__file__).resolve().parent.parent / "assets" / "icons"
# Icônes reprises du prototype C++ (MainWindow.cpp, mapping « Chars/Artillerie/Aviation/EW/Logistique/
# Défense/Observation »). Les types sans équivalent fidèle (infanterie, fortification) gardent le
# symbole vectoriel d'origine plutôt qu'une icône approximative.
ICONES_PAR_TYPE = {
    "tank": "tank.png", "artillery": "artillery.png", "air": "helicopter.png",
    "ew": "communication.png", "supply": "military-truck.png", "defense": "sandbags.png",
    "observation": "telescope.png",
}


def to_scene(x: float, y: float) -> QPointF:
    return QPointF(x * SCALE, -y * SCALE)


class HexItem(QGraphicsPolygonItem):
    def __init__(self, hex_id: int, poly: QPolygonF):
        super().__init__(poly)
        self.hex_id = hex_id
        self.setAcceptHoverEvents(True)
        self.setPen(QPen(QColor(255, 255, 255, 70), 0))
        self.setZValue(0)


class UnitItem(QGraphicsItem):
    """Symbole d'unité : rectangle OTAN (couleur de camp) + icône reprise du prototype C++ quand
    elle existe pour le type ; sinon symbole vectoriel d'origine (croix = infanterie, ovale = blindé)."""
    COLORS = {"blue": QColor("#2e8ee0"), "red": QColor("#e0483e")}
    _ICONES_CACHE: dict[str, QPixmap] = {}

    def __init__(self, side: str, kind: str, name: str, size: float):
        super().__init__()
        self.side, self.kind, self.size = side, kind, size
        self.unit_id = None
        self.setToolTip(f"{name} — {kind} ({'Bleu' if side == 'blue' else 'Rouge'})")
        self.setZValue(10)

    def boundingRect(self):
        s = self.size
        return QRectF(-s, -0.7 * s, 2 * s, 1.4 * s)

    @classmethod
    def _icone(cls, kind: str) -> QPixmap | None:
        nom = ICONES_PAR_TYPE.get(kind)
        if nom is None:
            return None
        if nom not in cls._ICONES_CACHE:
            chemin = ASSETS_ICONS / nom
            cls._ICONES_CACHE[nom] = QPixmap(str(chemin)) if chemin.exists() else QPixmap()
        pix = cls._ICONES_CACHE[nom]
        return pix if not pix.isNull() else None

    def paint(self, p: QPainter, *_):
        s = self.size
        r = QRectF(-s * 0.8, -s * 0.5, s * 1.6, s * 1.0)
        p.setBrush(self.COLORS.get(self.side, QColor("#cccccc")))
        p.setPen(QPen(QColor("white"), s * 0.08))
        p.drawRect(r)
        icone = self._icone(self.kind)
        if icone is not None:
            marge = s * 0.12
            cible = r.adjusted(marge, marge, -marge, -marge)
            img = icone.scaled(int(cible.width()), int(cible.height()), Qt.KeepAspectRatio,
                               Qt.SmoothTransformation)
            p.drawPixmap(cible.center() - QPointF(img.width() / 2, img.height() / 2), img)
        elif self.kind in ("tank", "blinde", "armor"):
            p.drawEllipse(r.adjusted(s * 0.25, s * 0.25, -s * 0.25, -s * 0.25))
        else:
            p.drawLine(r.topLeft(), r.bottomRight())
            p.drawLine(r.topRight(), r.bottomLeft())


class CarteView(QGraphicsView):
    hexHovered = Signal(int, float, float, int, int)   # id, x UTM, y UTM, x écran, y écran (pour le HUD flottant)
    hexSelected = Signal(int)
    hexRightClicked = Signal(int, bool)       # id, Ctrl enfoncé
    hexShiftClicked = Signal(int)             # clic gauche + Maj : bascule sélection d'attaque combinée

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.Antialiasing, True)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setBackgroundBrush(QColor("#0b1035"))
        # habillage fixe (nord, échelle) : rafraîchissement complet pour éviter les traînées au glisser
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFrameShape(QGraphicsView.NoFrame)
        self._auto_fit = True
        self.setMouseTracking(True)
        self.carte: Carte | None = None
        self.items_by_id: dict[int, HexItem] = {}
        self.mode = "relief"
        self.selected: int | None = None
        self._edges = self._flows = self._labels = None
        self._units: list[UnitItem] = []
        self._calque_capteurs: list[QGraphicsPolygonItem] = []
        self._tir_seq = 0
        self._tirs_en_cours = 0                      # tirs programmés ou en cours d'animation
        self._taille_sequence = 0                    # tirs de la séquence en cours
        self._vue_avant_tirs: tuple | None = None    # vue de référence, restaurée à la fin de la séquence
        self._gros_plan_effectue = False             # la séquence a-t-elle zoomé (tir isolé) ? sinon rien à restaurer
        self._combo_hexes: set[int] = set()

    # ------------------------------------------------------------ construction
    def set_carte(self, carte: Carte) -> None:
        self.scene().clear()
        self.items_by_id.clear()
        self._units.clear()
        self._lad, self._verite = [], []         # objets détruits par scene().clear()
        self.carte = carte
        for hid, geom in zip(carte.hex["id"], carte.hex.geometry):
            poly = QPolygonF([to_scene(x, y) for x, y in list(geom.exterior.coords)[:-1]])
            it = HexItem(int(hid), poly)
            self.scene().addItem(it)
            self.items_by_id[int(hid)] = it
        self._edges = self._lines(carte.edges, QColor(79, 216, 255, 90), 0)
        self._flows = self._lines(carte.flows, QColor("#ffd84a"), 0)
        self._labels = self.scene().createItemGroup([])
        f = QFont("Fira Sans", 1)
        f.setPointSizeF(max(1.0, self._side() * 0.35))
        for hid, geom in zip(carte.hex["id"], carte.hex.geometry):
            t = QGraphicsSimpleTextItem(str(int(hid)))
            t.setFont(f)
            t.setBrush(QColor(255, 255, 255, 200))
            c = to_scene(geom.centroid.x, geom.centroid.y)
            br = t.boundingRect()
            t.setPos(c.x() - br.width() / 2, c.y() - br.height() / 2)
            self._labels.addToGroup(t)
        self._edges.setVisible(False)
        self._flows.setVisible(False)
        self._labels.setVisible(False)
        self.apply_mode(self.mode)
        self.fit()

    def _side(self) -> float:
        g = self.carte.hex.geometry.iloc[0]
        return math.sqrt(g.area / (1.5 * math.sqrt(3))) * SCALE

    def _lines(self, gdf, color: QColor, z: int) -> QGraphicsPathItem:
        path = QPainterPath()
        for geom in gdf.geometry:
            (x1, y1), (x2, y2) = list(geom.coords)[0], list(geom.coords)[-1]
            path.moveTo(float(x1) * SCALE, -float(y1) * SCALE)   # flottants : évite un bug de PySide6 6.12
            path.lineTo(float(x2) * SCALE, -float(y2) * SCALE)
        it = QGraphicsPathItem(path)
        it.setPen(QPen(color, 0))
        it.setZValue(5 + z)
        self.scene().addItem(it)
        return it

    # ------------------------------------------------------------ affichage
    def apply_mode(self, mode: str) -> tuple[float, float]:
        self.mode = mode
        field = th.MODES[mode][1]
        values = list(self.carte.hex[field]) if field in self.carte.hex else [None] * len(self.carte.hex)
        lo, hi = th.bounds([v for v in values if not isinstance(v, str)], mode) if mode != "terrain" else (0, 1)
        for hid, v in zip(self.carte.hex["id"], values):
            self.items_by_id[int(hid)].setBrush(QBrush(th.color(v, mode, lo, hi)))
        return lo, hi

    def show_layer(self, name: str, visible: bool) -> None:
        if name == "grille":
            pen = QPen(QColor(255, 255, 255, 70 if visible else 0), 0)
            for it in self.items_by_id.values():
                if it.hex_id != self.selected:
                    it.setPen(pen)
        else:
            {"aretes": self._edges, "flux": self._flows, "ids": self._labels}[name].setVisible(visible)

    def select(self, hex_id: int | None) -> None:
        if self.selected in self.items_by_id:
            self.items_by_id[self.selected].setPen(QPen(QColor(255, 255, 255, 70), 0))
            self.items_by_id[self.selected].setZValue(0)
        self.selected = hex_id
        if hex_id in self.items_by_id:
            it = self.items_by_id[hex_id]
            it.setPen(QPen(QColor("#ffd84a"), self._side() * 0.12))
            it.setZValue(3)
            self.hexSelected.emit(hex_id)

    def set_selection_combinee(self, hex_ids: set[int]) -> None:
        """Bordure jaune épaisse sur les hex sélectionnés pour une attaque combinée (porté de
        `MainWindow::onHexShiftClicked`, prototype C++) ; indépendant de la sélection simple `select()`."""
        for hid in self._combo_hexes - hex_ids:
            it = self.items_by_id.get(hid)
            if it is not None and hid != self.selected:
                it.setPen(QPen(QColor(255, 255, 255, 70), 0))
        for hid in hex_ids - self._combo_hexes:
            it = self.items_by_id.get(hid)
            if it is not None:
                it.setPen(QPen(QColor("yellow"), self._side() * 0.18))
        self._combo_hexes = set(hex_ids)

    def place_units(self, units: list[dict]) -> int:
        for u in self._units:
            self.scene().removeItem(u)
        self._units.clear()
        for u in units:
            it = self.items_by_id.get(int(u["hexId"]))
            if it is None:
                continue
            item = UnitItem(u["side"], u.get("type", "infantry"), u.get("name", ""), self._side() * 0.55)
            item.setPos(it.polygon().boundingRect().center())
            self.scene().addItem(item)
            self._units.append(item)
        return len(self._units)

    # ------------------------------------------------------------ partie
    def draw_units(self, unites, visibles: set[str], contacts: dict) -> None:
        """Unités réelles visibles + contacts estimés (symbole pâle) selon la vue choisie."""
        for u in self._units:
            self.scene().removeItem(u)
        self._units.clear()
        for u in unites:
            if u.stats.get("Santé", 100) <= 0 or u.id not in visibles:
                continue
            self._add_unit(u.camp.value, u.type, u.nom, u.hex_id, 1.0, u.id)
        for c in contacts.values():
            conf = getattr(c, "confiance", None)
            info = (f"Contact estimé (±{c.precision_cellules} cellule) · observé au tour {c.tour_observation}"
                    + (f" · confiance {conf:.0f} % · capteur {getattr(c, 'capteur', '?')}" if conf is not None else ""))
            self._add_unit("red_est", "inconnu", info, c.hex_estime, 0.55, None)

    def _add_unit(self, side, kind, name, hex_id, opacity, uid):
        it = self.items_by_id.get(int(hex_id))
        if it is None:
            return
        item = UnitItem("red" if side == "red_est" else side, kind, name, self._side() * 0.55)
        item.unit_id = uid
        item.setOpacity(opacity)
        item.setPos(it.polygon().boundingRect().center())
        self.scene().addItem(item)
        self._units.append(item)

    def set_verite_terrain(self, unites: list[tuple[int, str, str]]) -> None:
        """Surimpression « Vérité Terrain (Arbitre) » : position RÉELLE des unités ennemies en rouge
        translucide (hexagone hachuré + symbole fantôme), pour mesurer l'écart réel / perçu au rejeu.
        `unites` : liste de (hex_id, type, nom)."""
        self.clear_verite_terrain()
        rouge = QColor(239, 68, 68)
        for hid, kind, nom in unites:
            it = self.items_by_id.get(int(hid))
            if it is None:
                continue
            o = QGraphicsPolygonItem(it.polygon())
            fond = QColor(rouge)
            fond.setAlpha(95)
            o.setBrush(QBrush(fond, Qt.BDiagPattern))
            pen = QPen(rouge, self._side() * 0.08, Qt.DashLine)
            o.setPen(pen)
            o.setZValue(9)
            o.setToolTip(f"Vérité terrain : {nom}")
            self.scene().addItem(o)
            self._verite.append(o)
            u = UnitItem("red", kind, f"[RÉEL] {nom}", self._side() * 0.55)
            u.unit_id = None
            u.setOpacity(0.38)
            u.setPos(it.polygon().boundingRect().center())
            u.setZValue(10)
            self.scene().addItem(u)
            self._verite.append(u)

    def set_lad(self, cellules: list[int]) -> None:
        """Calque permanent de la Ligne d'Arrêt Définie : cellules liserées or tactique en pointillés."""
        for o in getattr(self, "_lad", []):
            if o.scene() is not None:
                self.scene().removeItem(o)
        self._lad = []
        for hid in cellules:
            it = self.items_by_id.get(int(hid))
            if it is None:
                continue
            o = QGraphicsPolygonItem(it.polygon())
            o.setBrush(QBrush(QColor(245, 158, 11, 40)))
            o.setPen(QPen(QColor(245, 158, 11), self._side() * 0.06, Qt.DashLine))
            o.setZValue(3)
            o.setToolTip("Ligne d'Arrêt Définie (LAD)")
            self.scene().addItem(o)
            self._lad.append(o)

    def clear_verite_terrain(self) -> None:
        for o in getattr(self, "_verite", []):
            if o.scene() is not None:
                self.scene().removeItem(o)
        self._verite = []

    def set_overlay(self, cells: dict[int, QColor]) -> None:
        """Surcouche (itinéraire, portée) dessinée par-dessus le thème courant."""
        if getattr(self, "_overlay", None):
            for o in self._overlay:
                self.scene().removeItem(o)
        self._overlay = []
        for hid, col in cells.items():
            it = self.items_by_id.get(hid)
            if it is None:
                continue
            o = QGraphicsPolygonItem(it.polygon())
            o.setBrush(QBrush(col)); o.setPen(QPen(Qt.NoPen)); o.setZValue(4)
            self.scene().addItem(o); self._overlay.append(o)

    def set_cone_radar(self, unites_defense: list[dict]) -> None:
        """Dessine les cônes d'azimut des radars sol-air (arc QPainterPath coloré en cyan).

        Chaque dictionnaire de ``unites_defense`` doit contenir :
        - ``hex_id``     : identifiant de cellule de l'unité ;
        - ``azimut_deg`` : azimut central du radar (0° = Nord) ;
        - ``ouverture_deg`` : largeur angulaire du secteur (par ex. 120°).

        Porté de ``RadarCone::paint`` du prototype C++ (``D:\\WarGameQt\\src\\MainWindow.cpp``).
        """
        # Nettoyage des cônes précédents (groupe séparé du calque capteurs)
        for o in getattr(self, "_calque_radar", []):
            self.scene().removeItem(o)
        self._calque_radar: list = []

        s = self._side() if self.carte else 1.0

        for ud in unites_defense:
            it = self.items_by_id.get(int(ud["hex_id"]))
            if it is None:
                continue
            centre = it.polygon().boundingRect().center()
            az_deg   = float(ud.get("azimut_deg", 0.0))
            ouv_deg  = float(ud.get("ouverture_deg", 120.0))
            rayon    = s * float(ud.get("portee_cellules", 7))

            # Conversion coordonnées scène : azimut 0° = Nord (y- dans le repère scène car y inversé)
            # La scène a y = -y_UTM, donc 0° (Nord) = angle -90° dans QGraphics (axe x vers l'Est).
            angle_scene_centre = -(az_deg - 90.0)   # degrés, sens trigonométrique
            angle_debut  = angle_scene_centre - ouv_deg / 2.0

            path = QPainterPath(centre)
            path.arcTo(
                QRectF(centre.x() - rayon, centre.y() - rayon, 2 * rayon, 2 * rayon),
                angle_debut, ouv_deg,
            )
            path.lineTo(centre)
            path.closeSubpath()

            cone_item = QGraphicsPathItem(path)
            cone_item.setBrush(QBrush(QColor(79, 255, 230, 28)))   # cyan très transparent
            pen = QPen(QColor(79, 255, 230, 160))
            pen.setWidthF(s * 0.06)
            pen.setCosmetic(False)
            cone_item.setPen(pen)
            cone_item.setZValue(3)
            self.scene().addItem(cone_item)
            self._calque_radar.append(cone_item)

    def clear_cone_radar(self) -> None:
        self.set_cone_radar([])

    def set_capteurs(self, halo_bleu: dict[int, float], halo_rouge: dict[int, float]) -> None:
        """Calque SIG : halo semi-transparent des portées capteurs/radar/UAV (analyse spatiale)."""
        for o in self._calque_capteurs:
            self.scene().removeItem(o)
        self._calque_capteurs = []
        for halo, teinte in ((halo_bleu, QColor(79, 216, 255)), (halo_rouge, QColor(224, 72, 62))):
            for hid, intensite in halo.items():
                it = self.items_by_id.get(hid)
                if it is None:
                    continue
                o = QGraphicsPolygonItem(it.polygon())
                c = QColor(teinte)
                c.setAlpha(int(10 + 70 * intensite))
                o.setBrush(QBrush(c))
                o.setPen(Qt.NoPen)
                o.setZValue(2)
                self.scene().addItem(o)
                self._calque_capteurs.append(o)

    def clear_capteurs(self) -> None:
        self.set_capteurs({}, {})

    # ------------------------------------------------------------ animations de tir
    COULEURS_FAISCEAU = {
        "tank": (QColor(255, 255, 200, 230), 3.2),
        "artillery": (QColor(255, 200, 120, 200), 2.8),
        "air": (QColor(255, 255, 255, 220), 2.0),
    }
    TAILLES_IMPACT = {
        # type -> (rayon flash, largeur fumée, hauteur fumée)
        "tank": (13.0, 42.0, 22.0),
        "artillery": (18.0, 60.0, 30.0),
        "air": (16.0, 52.0, 26.0),
    }

    def centre_hex(self, hex_id: int) -> QPointF | None:
        it = self.items_by_id.get(int(hex_id))
        return it.polygon().boundingRect().center() if it is not None else None

    def declencher_tir(self, hex_attaquant: int, hex_cible: int, type_unite: str, succes: bool) -> None:
        """Anime un tir (faisceau coloré selon l'arme, zoom caméra temporaire sur l'impact, puis
        explosion+fumée ou flash de tir manqué) — porté de `MainWindow::showFireEffect` du prototype
        C++ (`D:\\WarGameQt\\src\\MainWindow.cpp`), séquencement par délai croissant inclus pour que
        plusieurs tirs simultanés restent lisibles à l'écran."""
        a = self.centre_hex(hex_attaquant)
        b = self.centre_hex(hex_cible)
        if a is None or b is None:
            return
        # Séquence de tirs : elle commence au premier tir programmé et se termine quand le dernier tir est
        # achevé. La vue de référence est mémorisée UNE fois, au début, avant toute animation.
        if self._tirs_en_cours == 0:
            self._vue_avant_tirs = self._vue_courante()
            self._taille_sequence = 0
            self._tir_seq = 0
            self._gros_plan_effectue = False
        self._tirs_en_cours += 1
        self._taille_sequence += 1
        delai = 40 * self._tir_seq
        self._tir_seq = 0 if self._tir_seq > 50 else self._tir_seq + 1
        # contexte `self` : Qt n'appelle pas le rappel si la vue a été détruite entre-temps
        QTimer.singleShot(delai, self, lambda: self._animer_tir(a, b, type_unite, succes))

    # ------------------------------------------------------------ caméra pendant les tirs
    def _vue_courante(self) -> tuple:
        # Centre géométrique EXACT du viewport (w/2, h/2), celui que vise `centerOn` : `QRect.center()` arrondit
        # vers le bas pour une largeur paire, ce qui décalait la vue d'1 px vers la gauche à chaque restauration.
        r = self.viewport().rect()
        return self.transform(), self.mapToScene(r.width() / 2.0, r.height() / 2.0)

    def _restaurer_vue(self, vue: tuple) -> None:
        transform, centre = vue
        self.setTransform(transform)
        self.centerOn(centre)

    def _abandonner_restauration_tirs(self) -> None:
        """L'utilisateur (ou l'application) recadre pendant une séquence : sa vue prime, aucune restauration."""
        self._vue_avant_tirs = None

    def _fin_tir(self) -> None:
        """Un tir de la séquence est achevé ; au dernier, la vue de référence est restaurée une seule fois."""
        self._tirs_en_cours = max(0, self._tirs_en_cours - 1)
        if self._tirs_en_cours == 0:
            vue, self._vue_avant_tirs = self._vue_avant_tirs, None
            # restauration seulement si un gros plan a réellement déplacé la caméra (rafale : la vue n'a pas bougé)
            if vue is not None and getattr(self, "_gros_plan_effectue", False):
                self._restaurer_vue(vue)
            self._gros_plan_effectue = False
            self._taille_sequence = 0
            self._tir_seq = 0

    @property
    def animations_tir_en_cours(self) -> int:
        return self._tirs_en_cours

    def _animer_tir(self, a: QPointF, b: QPointF, type_unite: str, succes: bool) -> None:
        scene = self.scene()
        if scene is None:
            self._fin_tir()
            return
        faisceau = QGraphicsPathItem(QPainterPath(a))
        chemin = faisceau.path()
        chemin.lineTo(b)
        faisceau.setPath(chemin)
        if type_unite in self.COULEURS_FAISCEAU:
            couleur, largeur = self.COULEURS_FAISCEAU[type_unite]
        else:
            couleur = QColor(255, 220, 80, 220) if succes else QColor(200, 200, 255, 200)
            largeur = 2.3
        plume = QPen(couleur)
        plume.setWidthF(largeur)
        plume.setCosmetic(True)
        faisceau.setPen(plume)
        faisceau.setZValue(18.0)
        scene.addItem(faisceau)

        # Caméra : gros plan sur l'impact pour un tir ISOLÉ seulement ; en rafale, la vue ne bouge pas
        # (les effets restent visibles) — sinon la caméra sauterait d'une cible à l'autre.
        if self._taille_sequence == 1 and self._vue_avant_tirs is not None:
            self._gros_plan_effectue = True
            self.fitInView(QRectF(b - QPointF(40, 40), QSizeF(80, 80)), Qt.KeepAspectRatio)
            self.centerOn(b)
        QTimer.singleShot(900, self, self._fin_tir)
        QTimer.singleShot(150, self, lambda: (scene.removeItem(faisceau) if faisceau.scene() else None))

        if succes:
            rayon, l_fumee, h_fumee = self.TAILLES_IMPACT.get(type_unite, (10.0, 36.0, 18.0))

            def impact(pos: QPointF) -> None:
                flash = QGraphicsEllipseItem(QRectF(pos - QPointF(rayon, rayon), QSizeF(2 * rayon, 2 * rayon)))
                flash.setBrush(QColor(255, 180, 60, 220))
                flash.setPen(Qt.NoPen)
                flash.setZValue(20.0)
                scene.addItem(flash)
                fumee = QGraphicsEllipseItem(QRectF(pos - QPointF(l_fumee / 2, h_fumee / 2), QSizeF(l_fumee, h_fumee)))
                fumee.setBrush(QColor(40, 40, 40, 180))
                fumee.setPen(Qt.NoPen)
                fumee.setZValue(19.0)
                scene.addItem(fumee)
                QTimer.singleShot(700, lambda: (
                    scene.removeItem(flash) if flash.scene() else None,
                    scene.removeItem(fumee) if fumee.scene() else None,
                ))

            if type_unite == "air":
                impact(b + QPointF(-4, -3))
                impact(b + QPointF(5, 2))
            impact(b)
        else:
            rate = QGraphicsEllipseItem(QRectF(b - QPointF(6, 6), QSizeF(12, 12)))
            rate.setBrush(QColor(200, 220, 255, 180))
            rate.setPen(Qt.NoPen)
            rate.setZValue(19.0)
            scene.addItem(rate)
            QTimer.singleShot(300, lambda: (scene.removeItem(rate) if rate.scene() else None))

    def set_fog(self, vues: set[int] | None,
                recentes: set[int] | None = None) -> None:
        """Applique le brouillard de guerre en 3 niveaux d'opacité
        (porté de m_fowPersistenceTurns du prototype C++ WarGameQt) :

        - ``None`` (vue arbitre) : tout est à 1.0.
        - ``vues`` (cellules visibles ce tour) : opacité 1.0.
        - ``recentes`` (vues dans les 2 derniers tours) : opacité 0.65.
        - Ailleurs (jamais vues ou trop anciennes) : opacité 0.2.

        L'ancien comportement binaire (vues vs non-vues) est conservé quand
        ``recentes`` n'est pas fourni (rétrocompatibilité).
        """
        for hid, it in self.items_by_id.items():
            if vues is None:
                it.setOpacity(1.0)
            elif hid in vues:
                it.setOpacity(1.0)
            elif recentes is not None and hid in recentes:
                it.setOpacity(0.65)
            else:
                it.setOpacity(0.2 if recentes is not None else 0.35)

    def fit(self) -> None:
        """Cadre toute la carte ; réactive le recadrage automatique au redimensionnement."""
        self._abandonner_restauration_tirs()
        self._zone = None
        self._ajuster()
        self._auto_fit = True

    def _ajuster(self) -> None:
        """Recadrage automatique : zone d'opérations si elle a été choisie, sinon carte entière."""
        if not self.items_by_id:
            return
        r = getattr(self, "_zone", None)
        if r is None:
            r = self.scene().itemsBoundingRect()
            m = max(r.width(), r.height()) * 0.03
            r = r.adjusted(-m, -m, m, m)
        self.fitInView(r, Qt.KeepAspectRatio)

    def cadrer_sur(self, hex_ids, marge: float = 0.35) -> bool:
        """Cadre la zone des cellules `hex_ids` (zone d'opérations) avec une marge relative. Le cadrage suit les
        redimensionnements de la fenêtre jusqu'à un zoom manuel ; « Recentrer » (F) revient à la carte entière."""
        rects = [self.items_by_id[h].sceneBoundingRect() for h in hex_ids if h in self.items_by_id]
        if not rects:
            return False
        r = rects[0]
        for x in rects[1:]:
            r = r.united(x)
        m = max(r.width(), r.height()) * marge
        # jamais au-delà de la carte : sur une petite carte, la zone se confond avec la carte entière
        self._zone = r.adjusted(-m, -m, m, m).intersected(self.scene().itemsBoundingRect())
        self._abandonner_restauration_tirs()
        self._auto_fit = True
        self._ajuster()
        return True

    def zoomer(self, f: float) -> None:
        self._abandonner_restauration_tirs()
        self._auto_fit = False
        self.scale(f, f)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        if getattr(self, "_auto_fit", True):
            self._ajuster()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        if getattr(self, "_auto_fit", True):
            self._ajuster()

    def drawForeground(self, painter, rect) -> None:
        """Habillage cartographique fixe à l'écran : flèche du nord et barre d'échelle."""
        super().drawForeground(painter, rect)
        if not self.items_by_id:
            return
        from wargame.ui.tableau_bord import peindre_boussole_echelle
        m11 = abs(self.transform().m11()) or 1.0
        painter.save()
        painter.resetTransform()
        peindre_boussole_echelle(painter, QRectF(self.viewport().rect()), 1.0 / (m11 * SCALE))
        painter.restore()

    # ------------------------------------------------------------ interaction
    def wheelEvent(self, e: QWheelEvent) -> None:
        f = 1.2 if e.angleDelta().y() > 0 else 1 / 1.2
        self.zoomer(f)

    def _hex_at(self, pos) -> HexItem | None:
        for it in self.items(pos):
            if isinstance(it, HexItem):
                return it
        return None

    def mouseMoveEvent(self, e) -> None:
        super().mouseMoveEvent(e)
        pt = e.position().toPoint()
        it = self._hex_at(pt)
        sp = self.mapToScene(pt)
        self.hexHovered.emit(it.hex_id if it else -1, sp.x() / SCALE, -sp.y() / SCALE, pt.x(), pt.y())

    def mousePressEvent(self, e) -> None:
        it = self._hex_at(e.position().toPoint())
        if e.button() == Qt.LeftButton and it is not None and (e.modifiers() & Qt.ShiftModifier):
            self.hexShiftClicked.emit(it.hex_id)
            return
        if e.button() == Qt.LeftButton and it is not None:
            self.select(it.hex_id)
        elif e.button() == Qt.RightButton and it is not None:
            self.hexRightClicked.emit(it.hex_id, bool(e.modifiers() & Qt.ControlModifier))
            return
        super().mousePressEvent(e)
