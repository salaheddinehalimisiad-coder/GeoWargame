"""Captures d'écran de l'application Al Qarar pour la présentation (rendu réel Windows).
Usage : python presentation/build/captures_app.py  (depuis Waregame/)"""
import sys, os
from pathlib import Path

APP = Path(__file__).resolve().parents[2] / "app"
OUT = Path(__file__).resolve().parents[1] / "captures_v7"
OUT.mkdir(exist_ok=True)
os.chdir(APP); sys.path.insert(0, str(APP))

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer
from wargame.ui.main_window import MainWindow

app = QApplication(sys.argv)
w = MainWindow(None)
w.audio.actif = False
w.open_scenario(APP / "scenarios" / "bouclier_anp2025.json")
w.resize(1920, 1080); w.move(0, 0); w.show()
w.ia_rouge.setChecked(True)

etapes = []


def grab(nom):
    def f():
        app.processEvents()
        w.grab().save(str(OUT / f"{nom}.png"))
        print("capture", nom)
    return f


def faire(f):
    etapes.append(f)


faire(lambda: w.naviguer("situation"))
faire(grab("01_situation_arbitre"))
faire(lambda: w._set_vue("blue"))
faire(lambda: w.naviguer("decision"))
faire(grab("02_decision_bleu"))
faire(lambda: w._set_vue(None))
for _ in range(14):                       # quelques tours de jeu (IA rouge) pour avoir des combats
    faire(w._phase)
faire(lambda: w.naviguer("situation"))
faire(grab("03_situation_tour"))
faire(lambda: w.naviguer("analyse"))
faire(grab("04_analyse"))
faire(lambda: w.naviguer("rapports"))
faire(grab("05_rapports"))
faire(lambda: w.naviguer("planification"))
faire(grab("06_planification"))
faire(lambda: (w.naviguer("situation"), w.act_3d.setChecked(True)))
faire(grab("07_relief_3d"))
faire(app.quit)


def suivant():
    if etapes:
        etapes.pop(0)()
        QTimer.singleShot(1200, suivant)


QTimer.singleShot(2500, suivant)
app.exec()
