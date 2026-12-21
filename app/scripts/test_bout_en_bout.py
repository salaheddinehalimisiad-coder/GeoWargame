"""Test de bout en bout sur l'écran réel : pilote l'application par de vrais événements souris / clavier
et photographie la fenêtre à chaque étape.

    python scripts/test_bout_en_bout.py [dossier_captures]

Les boîtes de dialogue modales (confirmation du Commandement, choix du fichier REX, ciblage de
sous-système) sont automatisées pour que le parcours se déroule sans intervention.
Code retour 0 si toutes les étapes passent ; la liste des anomalies est imprimée.

Ce fichier est un SCRIPT (exécution directe), pas un module de test pytest : rien ne s'exécute à l'import
(`main()` n'est appelé que sous `if __name__ == "__main__"`), et un argument commençant par « - » n'est jamais
pris pour le dossier de captures (cause du dossier parasite « -q » créé lors d'une collecte pytest).
"""
from __future__ import annotations

import sys
import traceback
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox  # noqa: E402

SORTIE: Path = RACINE / "output" / "e2e"
w = None                                   # fenêtre principale pilotée (définie par main)
APP = None
anomalies: list[str] = []
etapes: list[str] = []
erreurs_qt: list[str] = []
actifs: list[bool] = []


def crochet(t, v, tb):
    erreurs_qt.append("".join(traceback.format_exception(t, v, tb)))


def verifier(cond: bool, msg: str) -> None:
    (etapes if cond else anomalies).append(("OK   " if cond else "ÉCHEC ") + msg)


def attendre(ms: int = 400) -> None:
    QTest.qWait(ms)


def capture(nom: str) -> None:
    attendre(300)
    w.grab().save(str(SORTIE / f"{nom}.png"))


def point_hex(hex_id: int) -> QPoint:
    w.view.centerOn(w.view.centre_hex(hex_id))
    attendre(150)
    return w.view.mapFromScene(w.view.centre_hex(hex_id))


def touche(key, mod=Qt.NoModifier) -> None:
    """Frappe clavier comme un utilisateur : vers le widget qui a le focus, fenêtre active."""
    w.activateWindow()
    attendre(50)
    actifs.append(QApplication.activeWindow() is w)
    QTest.keyClick(QApplication.focusWidget() or w, key, mod)
    attendre(150)


def clic(hex_id: int, bouton=Qt.LeftButton, mod=Qt.NoModifier) -> None:
    pos = point_hex(hex_id)
    QTest.mouseClick(w.view.viewport(), bouton, mod, pos)
    attendre(250)


def main(argv: list[str] | None = None) -> int:
    global SORTIE, w, APP
    args = [a for a in (sys.argv[1:] if argv is None else argv) if not a.startswith("-")]
    if args:
        SORTIE = Path(args[0])
    SORTIE.mkdir(parents=True, exist_ok=True)
    sys.excepthook = crochet
    APP = QApplication.instance() or QApplication(sys.argv)   # conservée : la fenêtre en dépend
    import wargame.ui.main_window as mw  # noqa: E402

    # dialogues modaux automatisés
    mw.QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
    mw.SubsystemTargetDialog.demander = staticmethod(lambda c, parent=None: (True, None))
    rex = SORTIE / "rapport_rex_e2e.html"
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (str(rex), "Rapport REX / AAR (*.html)"))

    w = mw.MainWindow()
    w.showMaximized()
    w.raise_()
    w.activateWindow()
    attendre(800)
    try:
        # 1. ouverture du scénario
        n = w.open_scenario(RACINE / "scenarios" / "bouclier_anp2025.json")
        p = w.partie
        attendre(500)
        verifier(n == 39, f"scénario chargé : {n} unités placées")
        verifier(p.heure == "J+0 06h00", f"horloge de départ {p.heure}")
        verifier(w.isMaximized() and w.width() > 1000, f"fenêtre maximisée {w.width()}×{w.height()}")
        capture("01_situation")

        # 2. planification : ordre de bataille
        touche(Qt.Key_2, Qt.AltModifier)
        attendre()
        verifier(w.espace == "planification" and w.arbre_orbat.topLevelItemCount() >= 1, "Alt+2 → Planification, ORBAT affiché")
        capture("02_planification_orbat")

        # 3. sélection d'un T-90SA par clic sur la carte, puis mouvement par clic droit
        touche(Qt.Key_1, Qt.AltModifier)
        t90 = next(u for u in p.vivantes() if u.capacites.get("materiel") == "T-90SA")
        clic(t90.hex_id)
        verifier(w.unite_sel == t90.id, f"clic gauche sélectionne {t90.nom}")
        import math
        dest = next(h for h in sorted(p.lad.territoire) if p.terrain.distance(h, t90.hex_id) == 2
                    and not p.occupant(h) and not math.isinf(p.graphe.cout(h, t90.mobilite)))
        clic(dest, Qt.RightButton)
        verifier(w.aide.mode == "deplacement" and p.ordres.get(t90.id) is not None,
                 "clic droit → options Alpha/Bravo et ordre de mouvement posé")
        capture("03_aide_decision_deplacement")
        QTest.mouseClick(w.aide.btn_valider, Qt.LeftButton)
        attendre()
        verifier(any(e.type.value == "decision" for e in p.journal.evenements), "« Valider la décision » trace la décision")

        # 4. tours de jeu (Espace) jusqu'à l'incursion
        incursion = None
        for _ in range(40):
            touche(Qt.Key_Space)
            if p.phase.value == "ordres":
                incursion = next((u for u in p.vivantes() if u.camp.value == "red"
                                  and p.lad.franchie_par(u.hex_id, p.graphe)), None)
                if incursion:
                    break
        verifier(incursion is not None, f"incursion de la FH au tour {p.tour}")
        verifier(any(e.donnees.get("evenement") == "incursion" for e in p.journal.evenements), "événement « Incursion » déclenché")
        capture("04_incursion_tableau_de_bord")

        # 5. tir sous ROE 2 (Ctrl + clic droit) : bandeau ROE + confirmation du Commandement
        if incursion:
            tireur = min((u for u in p.vivantes() if u.camp.value == "blue" and u.portee_tir > 0),
                         key=lambda u: p.terrain.distance(u.hex_id, incursion.hex_id))
            clic(tireur.hex_id)
            clic(incursion.hex_id, Qt.RightButton, Qt.ControlModifier)
            verifier(w.aide.mode == "attaque" and w.aide.bandeau_roe is not None,
                     f"Ctrl+clic droit → analyse pré-tir, bandeau « {w.aide.bandeau_roe.text() if w.aide.bandeau_roe else '—'} »")
            capture("05_analyse_pre_tir_roe")

        # 6. mode accéléré
        QTest.mouseClick(w.b_auto, Qt.LeftButton)
        w.vitesse_auto.setCurrentIndex(3)
        tour0 = p.tour
        attendre(3500)
        QTest.mouseClick(w.b_auto, Qt.LeftButton)
        verifier(p.tour > tour0 or p.terminee(), f"mode Auto ×8 : tour {tour0} → {p.tour}")
        capture("06_apres_mode_auto")

        # 7. simulation : rejeu en lecture
        touche(Qt.Key_3, Qt.AltModifier)
        w.curseur.setValue(0)
        QTest.mouseClick(w.b_lecture, Qt.LeftButton)
        attendre(2500)
        verifier(w.curseur.value() > 0, f"rejeu en lecture : instantané {w.curseur.value()}")
        QTest.mouseClick(w.b_lecture, Qt.LeftButton)
        capture("07_rejeu")

        # 8. analyse
        touche(Qt.Key_5, Qt.AltModifier)
        verifier(w._pile_vues.currentWidget() is w.page_analyse, "Alt+5 → page Analyse")
        capture("08_analyse")

        # 9. rapports + génération du REX
        touche(Qt.Key_6, Qt.AltModifier)
        verifier(w.table_peda.rowCount() == 6, f"objectifs pédagogiques : {w.table_peda.rowCount()} lignes")
        capture("09_rapports")
        w._exporter_journal()
        verifier(rex.exists() and "Analyse des écarts" in rex.read_text(encoding="utf-8"), f"rapport REX généré : {rex.name}")

        # 10. vue Bleu (brouillard) et panneau Ctrl+J
        touche(Qt.Key_1, Qt.AltModifier)
        w.vue.setCurrentIndex(1)
        attendre()
        verifier(w.vue_camp == "blue" and "brouillard" in w.forces.cartes["red"].note.text(), "vue Bleu : FH estimée (brouillard)")
        capture("10_vue_bleu")
        touche(Qt.Key_J, Qt.ControlModifier)
        attendre()
        verifier(w.dock_suivi.isHidden(), "Ctrl+J masque le panneau bas")
        touche(Qt.Key_J, Qt.ControlModifier)
        attendre()
        verifier(not w.dock_suivi.isHidden(), "Ctrl+J réaffiche le panneau bas")
    except Exception:  # noqa: BLE001
        anomalies.append("EXCEPTION " + traceback.format_exc())
    finally:
        for e in erreurs_qt:
            anomalies.append("ERREUR QT " + e)
        print("\n".join(etapes))
        print("\n".join(anomalies) if anomalies else "Aucune anomalie.")
        print(f"Captures : {SORTIE}")
        w.close()
        return 1 if anomalies else 0


if __name__ == "__main__":
    sys.exit(main())
