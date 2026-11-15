"""Rejoue le scénario Mookow jusqu'à la victoire (ou la limite de tours) et capture
les onglets Journal, Débriefing et Rejeu du panneau « Suivi de la partie ».

Doit être lancé avec QT_QPA_PLATFORM=offscreen et PYTHONPATH pointant sur app/.
Écrit A/G_journal.png, H_debriefing.png, I_rejeu.png dans le dossier donné en argument.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))

from wargame.config import SCENARIO_DIR  # noqa: E402
from wargame.moteur.unites import Camp  # noqa: E402
from wargame.ui.main_window import MainWindow  # noqa: E402


def main() -> None:
    sortie = Path(sys.argv[1]) if len(sys.argv) > 1 else APP_DIR / "output"
    sortie.mkdir(parents=True, exist_ok=True)

    app = QApplication.instance() or QApplication([])
    w = MainWindow()
    assert w.carte is not None, "carte_wargame.gpkg introuvable : lancer la génération SIG d'abord."
    w.resize(1600, 950)
    w.show()
    app.processEvents()

    scenario_path = SCENARIO_DIR / "mookow2025_original.json"
    n = w.open_scenario(scenario_path)
    print(f"Scénario chargé : {n} unités placées.")

    # Place un char bleu sur l'objectif (hex 1742) via l'arbitrage, pour une démonstration
    # déterministe et reproductible de la condition de victoire par tenue consécutive.
    objectif_hid = next(iter(w.partie.tours_requis))
    porteur = next(uid for uid, u in w.partie.unites.items() if u.camp == Camp.BLEU and u.type == "tank")
    ok = w.partie.arbitre_deplacer_unite(porteur, objectif_hid)
    print(f"Arbitrage : {porteur} repositionné sur l'objectif {objectif_hid} : {ok}")

    # IA désactivée pour le camp Rouge : démonstration propre et reproductible de la tenue
    # de l'objectif, sans aléa de combat qui déborderait la portée de cette capture.
    w.ia_rouge.setChecked(False)

    requis = w.partie.tours_requis[objectif_hid]
    tour = 0
    while not w.partie.terminee() and tour < requis + 2:
        for _ in range(5):          # 5 appels _phase() = un tour complet (ORDRES..FIN)
            w._phase()
        tour += 1
        print(f"Tour {tour} : tenue={w.partie.tenue.get(objectif_hid)}/{requis}, "
              f"terminee={w.partie.terminee()}, vainqueur={w.partie.objectif_rempli()}")

    assert w.partie.objectif_rempli() == "blue", (
        f"La condition de victoire n'a pas été atteinte (tenue={w.partie.tenue.get(objectif_hid)})."
    )
    print("Victoire bleue confirmée par tenue consécutive de l'objectif.")

    w._rafraichir()
    app.processEvents()

    w.onglets_suivi.setCurrentIndex(0)
    app.processEvents()
    w.grab().save(str(sortie / "G_journal.png"))

    w.onglets_suivi.setCurrentIndex(2)
    w.debrief.resizeColumnsToContents()
    w.debrief.resizeRowsToContents()
    app.processEvents()
    # Le tableau (9 indicateurs) dépasse la hauteur du dock : on descend l'ascenseur
    # pour que la dernière ligne, "Points d'objectif tenus" — celle qui prouve la
    # condition de victoire par tenue consécutive — soit visible sur la capture.
    w.debrief.scrollToBottom()
    app.processEvents()
    w.grab().save(str(sortie / "H_debriefing.png"))

    # Rejeu : recule au milieu de la partie pour illustrer la navigation dans l'historique
    # (le slider déclenche _rejouer() via valueChanged, qui remplit le journal filtré et le titre).
    w.onglets_suivi.setCurrentIndex(1)
    milieu = len(w.partie.historique) // 2
    w.curseur.setValue(milieu)
    app.processEvents()
    w.grab().save(str(sortie / "I_rejeu.png"))

    print(f"Captures écrites dans {sortie}")


if __name__ == "__main__":
    main()
