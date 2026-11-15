"""Tests du moteur 3D QtQuick3D (wargame.ui.board3d_quick) : vérifient la construction du widget,
l'alimentation en données (buffering add_hex/set_unit_on_hex/fit) et l'absence d'exception — pas
le rendu pixel par pixel, impossible à vérifier sous la plateforme Qt « offscreen » (pas de
backend RHI, cf. le commentaire de tête de `board3d_quick.py`). La confirmation visuelle se fait
séparément, sur un poste avec un véritable écran.

Ignorés automatiquement si QtQuick3D n'est pas disponible dans l'environnement d'exécution
(reproduit alors la situation que `MainWindow._creer_vue_3d` doit absorber par un repli)."""
import pytest
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

pytest.importorskip("PySide6.QtQuick3D", reason="QtQuick3D indisponible dans cet environnement")


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def board3d_quick(app):
    try:
        from wargame.ui.board3d_quick import Board3DQuick
        return Board3DQuick()
    except RuntimeError as exc:
        pytest.skip(f"Scène QtQuick3D non chargeable dans cet environnement : {exc}")


def test_construction_ne_leve_pas(board3d_quick):
    assert board3d_quick is not None


def test_add_hex_et_fit_sans_unite(board3d_quick):
    board3d_quick.clear()
    for i in range(10):
        board3d_quick.add_hex(i, QPointF(i * 20.0, 0.0), 10.0, 3.0, QColor("#8a6040"),
                               altitude=100.0 + i * 5.0)
    board3d_quick.fit()   # ne doit pas lever, même sans unité


def test_set_unit_on_hex_ignore_hex_inconnu(board3d_quick):
    board3d_quick.clear()
    # Aucun add_hex() préalable pour le hex 999 : set_unit_on_hex ne doit pas planter, seulement
    # ignorer ce marqueur faute de cellule de référence (voir fit()).
    board3d_quick.set_unit_on_hex(999, "tank", 1, QColor("#4f83ff"))
    board3d_quick.fit()


def test_unites_placees_sur_relief_connu(board3d_quick):
    board3d_quick.clear()
    board3d_quick.add_hex(1, QPointF(0.0, 0.0), 10.0, 3.0, QColor("#8a6040"), altitude=150.0)
    board3d_quick.set_unit_on_hex(1, "tank", 2, QColor("#4f83ff"))
    board3d_quick.fit()
    assert board3d_quick._units_model.rowCount() == 1


def test_clear_vide_les_tampons(board3d_quick):
    board3d_quick.add_hex(1, QPointF(0.0, 0.0), 10.0, 3.0, QColor("#8a6040"), altitude=100.0)
    board3d_quick.set_unit_on_hex(1, "tank", 1, QColor("#4f83ff"))
    board3d_quick.clear()
    assert board3d_quick._cellules == {}
    assert board3d_quick._marqueurs_attente == []


def test_set_ground_color_ne_leve_pas(board3d_quick):
    board3d_quick.set_ground_color(QColor("#202830"))
