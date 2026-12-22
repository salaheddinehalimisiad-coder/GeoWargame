"""Compteurs d'expirations, avertissement, forfait, double expiration, double forfait et écran final.

Numérotation : les cas « (n) » renvoient à la liste des 43 tests de la demande (les cas déjà couverts par
test_delai_expiration.py y sont indiqués). Le serveur est la seule source de vérité ; aucun ordre fictif.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess

import pytest
from PySide6.QtWidgets import QApplication

from tests.outils_p0 import HorlogeFactice
from tests.test_delai_expiration import Horloge, _client_web, _erreurs, _etat, _serveur
from wargame.config import APP_DIR, OUTPUT_DIR
from wargame.moteur.delai_decision import (GestionnaireDelais, SEUIL_FORFAIT, appliquer_resultat, decider_issue,
                                           journaliser_expirations)
from wargame.moteur.temps import MinuteurDecision
from wargame.moteur.unites import Camp
from wargame.reseau.protocole import message_acquitter_resultat
from wargame.reseau.serveur import MESSAGE_DELAI_EXPIRE, MESSAGE_PARTIE_TERMINEE
from wargame.ui.overlay_alerte import BOUTON_RESULTAT, BOUTON_VOIR_RESULTATS, textes_resultat

CARTE = OUTPUT_DIR / "carte_wargame.gpkg"
WEB = APP_DIR / "wargame" / "reseau" / "web_client.html"


def _phase_avec(s, expire, transmet=()):
    """Une phase d'ordres : `transmet` transmet réellement (liste vide), `expire` laisse expirer."""
    for c in transmet:
        s._recevoir_ordres(c, [])
    return s.signaler_expiration(list(expire) + list(transmet))


def _evts(p, cle):
    return [e for e in p.journal.evenements if e.donnees.get(cle)]


# ================================================================ compteurs (1–6)
@pytest.mark.parametrize("camp,autre", [(Camp.BLEU, Camp.ROUGE), (Camp.ROUGE, Camp.BLEU)])
def test_01_02_premiere_expiration_compte_un(camp, autre):
    s, p, _ids, recus = _serveur()
    _phase_avec(s, [camp], [autre])
    assert s.delais.compteur(camp) == 1 and s.delais.compteur(autre) == 0
    assert _etat(recus, camp)["demande_decision"]["expirations"] == 1
    assert not _evts(p, "avertissement_expiration")


@pytest.mark.parametrize("camp,autre", [(Camp.BLEU, Camp.ROUGE), (Camp.ROUGE, Camp.BLEU)])
def test_03_04_deuxieme_expiration_avertissement_renforce(camp, autre):
    s, p, _ids, recus = _serveur()
    for _ in range(2):
        _phase_avec(s, [camp], [autre])
        s.forcer_resolution()
    assert s.delais.compteur(camp) == 2 and not p.terminee()
    av = _evts(p, "avertissement_expiration")
    assert len(av) == 1 and av[0].camp == camp.value
    assert "AVERTISSEMENT — DEUXIÈME EXPIRATION" in av[0].message
    assert "Une nouvelle expiration entraînera un forfait." in av[0].message
    # l'adversaire ne voit ni l'avertissement ni le compteur
    s.diffuser_etat()
    assert not any("DEUXIÈME" in e.get("message", "") for e in _etat(recus, autre)["journal"])


@pytest.mark.parametrize("camp,autre", [(Camp.BLEU, Camp.ROUGE), (Camp.ROUGE, Camp.BLEU)])
def test_05_06_17_18_troisieme_expiration_forfait_victoire_adverse(camp, autre):
    s, p, _ids, recus = _serveur()
    for i in range(3):
        _phase_avec(s, [camp], [autre])
        if i < 2:
            s.forcer_resolution()
    assert p.terminee() and p.force_terminee
    r = s.delais.resultat
    assert r.type == "forfait" and r.vainqueur == autre.value and r.forfaits == [camp.value]
    assert _etat(recus, autre)["resultat_final"]["variante"] == "victory_forfeit"
    assert _etat(recus, camp)["resultat_final"]["variante"] == "defeat_forfeit"
    assert _etat(recus, camp)["termine"] is True
    assert len(_evts(p, "resultat_final")) == 1


# ================================================================ reconnaissance (7–10)
def test_07_08_reconnaissance_ne_change_pas_le_compteur():
    s, p, _ids, _ = _serveur()
    _phase_avec(s, [Camp.BLEU], [Camp.ROUGE])
    for _ in range(3):
        s.acquitter_expiration(Camp.BLEU)
    assert s.delais.compteur(Camp.BLEU) == 1
    assert len(_evts(p, "reconnaissance_expiration")) == 1
    assert Camp.BLEU not in s.camps_ayant_transmis()


def test_09_10_21_reconnexion_et_f5_conservent_compteurs_et_resultat():
    s, p, _ids, recus = _serveur()
    for i in range(3):
        _phase_avec(s, [Camp.BLEU], [Camp.ROUGE])
        if i < 2:
            s.forcer_resolution()
    avant = dict(s.delais.compteurs()), s.delais.resultat.id
    recus[Camp.BLEU].clear()
    s._n_evt_envoyes[Camp.BLEU] = 0                         # reprise de session / F5
    s._envoyer_etat(Camp.BLEU)
    res = _etat(recus, Camp.BLEU)["resultat_final"]
    assert (s.delais.compteurs(), s.delais.resultat.id) == avant
    assert res["variante"] == "defeat_forfeit" and res["compteurs"]["blue"] == 3


# ================================================================ double expiration (11–16)
@pytest.mark.parametrize("expire,transmet", [(Camp.BLEU, Camp.ROUGE), (Camp.ROUGE, Camp.BLEU)])
def test_11_12_un_seul_camp_expire_pas_de_cloture_automatique(expire, transmet):
    s, p, _ids, _ = _serveur()
    _phase_avec(s, [expire], [transmet])
    assert p.tour == 1 and not s.phase_cloturee_auto
    assert s.delais.compteur(transmet) == 0                 # (D) transmission valide : aucune pénalité


def test_13_14_15_16_double_expiration_cloture_automatique_sans_ordre():
    s, p, _ids, recus = _serveur()
    n_ordres = len(p.ordres)
    nouvelles = s.signaler_expiration([Camp.BLEU, Camp.ROUGE])
    assert sorted(d.camp for d in nouvelles) == ["blue", "red"]
    assert s.phase_cloturee_auto and p.tour == 2            # progression WEGO normale (_resoudre_tour)
    assert len(p.ordres) == n_ordres == 0                   # aucun ordre fictif
    assert s.camps_ayant_transmis() == set()                # aucun camp « transmis »
    assert s.delais.compteurs() == {"blue": 1, "red": 1}
    assert s.signaler_expiration([Camp.BLEU, Camp.ROUGE]) != [] and s.delais.compteurs() == {"blue": 2, "red": 2}
    notif = _evts(p, "double_expiration")
    assert len(notif) == 2 and "DOUBLE EXPIRATION DU DÉLAI" in notif[0].message
    assert all(e.visibilite == "arbitre" for e in notif)    # notification Arbitre uniquement
    d1 = s.delais.existante(1, "ordres", "blue")
    assert d1.expiree and d1.transmise_a is None


# ================================================================ forfait (19–23)
def test_19_double_forfait_meme_phase_aucun_vainqueur():
    s, p, _ids, recus = _serveur()
    for _ in range(3):
        s.signaler_expiration([Camp.BLEU, Camp.ROUGE])     # trois doubles expirations successives
    r = s.delais.resultat
    assert r.type == "double_forfait" and r.vainqueur is None and r.forfaits == ["blue", "red"]
    assert p.terminee() and p.tour == 3                     # la 3e phase n'est PAS résolue : partie terminée
    for c in (Camp.BLEU, Camp.ROUGE):
        assert _etat(recus, c)["resultat_final"]["variante"] == "double_forfeit"
    assert not _evts(p, "double_expiration")[-1].tour == 3  # pas de « phase clôturée » annoncée au double forfait


def test_19b_decision_pure_double_forfait_prioritaire():
    assert decider_issue({"blue": 3, "red": 3}, ["blue", "red"]) == ("double_forfait", None, ["blue", "red"])
    assert decider_issue({"blue": 3, "red": 2}, ["blue", "red"]) == ("forfait", "red", ["blue"])
    assert decider_issue({"blue": 2, "red": 3}, ["red"]) == ("forfait", "blue", ["red"])
    assert decider_issue({"blue": 2, "red": 2}, ["blue", "red"]) is None


def test_20_resultat_independant_du_rapport_de_force():
    s, p, _ids, _ = _serveur()
    # Rouge détruit presque entièrement : militairement Bleu domine, mais Bleu fait forfait
    for u in p.unites.values():
        if u.camp == Camp.ROUGE:
            u.stats["Santé"] = 5
    for i in range(3):
        _phase_avec(s, [Camp.BLEU], [Camp.ROUGE])
        if i < 2:
            s.forcer_resolution()
    assert s.delais.resultat.vainqueur == "red"
    s.terminer_partie("arrêt arbitre")                     # un arrêt manuel ultérieur ne remplace pas le forfait
    assert s.delais.resultat.vainqueur == "red"


def test_22_23_requete_tardive_et_resultat_prononce_une_fois(tmp_path):
    s, p, _ids, recus = _serveur()
    cid, _ = _client_web(s, Camp.ROUGE)
    for i in range(3):
        _phase_avec(s, [Camp.BLEU], [Camp.ROUGE])
        if i < 2:
            s.forcer_resolution()
    rid = s.delais.resultat.id
    s._recevoir_ordres(Camp.BLEU, [])                       # Qt tardif
    assert any("terminée" in m for m in _erreurs(recus, Camp.BLEU))
    assert s.soumettre_ordres_web(cid, []) == (False, MESSAGE_PARTIE_TERMINEE)   # Web / API directe
    assert s.signaler_expiration([Camp.BLEU, Camp.ROUGE]) == []
    assert s.delais.prononcer(p.tour, p.phase.value, ["red"]) is None
    assert s.delais.resultat.id == rid and len(_evts(p, "resultat_final")) == 1


def test_compteurs_propres_a_chaque_partie():
    s, p, _ids, _ = _serveur()
    _phase_avec(s, [Camp.BLEU], [Camp.ROUGE])
    from tests.test_partie import nouvelle
    s.lancer_combat(nouvelle()[0])
    assert s.delais.compteurs() == {"blue": 0, "red": 0} and s.delais.resultat is None


# ================================================================ ROE 2 et transmission (24–30)
def test_24_roe2_avant_expiration_puis_transmission_valide_sans_penalite():
    s, p, _ids, _ = _serveur()
    s._roe_en_attente[Camp.BLEU] = True
    s._recevoir_ordres(Camp.BLEU, [])                       # autorisation obtenue et transmise dans le délai
    s.signaler_expiration([Camp.BLEU, Camp.ROUGE])
    assert s.delais.compteur(Camp.BLEU) == 0 and s.delais.compteur(Camp.ROUGE) == 1


def test_25_26_27_roe2_ou_ordre_prepare_apres_expiration_refuse():
    s, p, _ids, recus = _serveur()
    s._recevoir_ordres(Camp.ROUGE, [])
    s._roe_en_attente[Camp.BLEU] = True
    s.signaler_expiration([Camp.BLEU, Camp.ROUGE])
    s._recevoir_ordres(Camp.BLEU, [])                       # réponse ROE 2 / ordre préparé transmis trop tard
    assert MESSAGE_DELAI_EXPIRE in _erreurs(recus, Camp.BLEU)
    assert s.delais.compteur(Camp.BLEU) == 1                # pas de double comptage
    # (28–30) Qt, Web, API directe : couverts par test_delai_expiration (03, 05, 07) et ci-dessus (22)


# ================================================================ interfaces (31–39)
def _res(variante, vainqueur="red", forfaits=("blue",), cpt=None):
    return {"id": "R-T3-ordres-x", "variante": variante, "vainqueur": vainqueur, "forfaits": list(forfaits),
            "compteurs": cpt or {"blue": 3, "red": 1}, "motif": "Forfait du camp Bleu : 3 expirations du délai de "
            "décision", "fin_a": "2026-12-21T10:00:09+01:00", "reconnu": False}


def test_34_35_36_textes_des_trois_variantes():
    v = textes_resultat(_res("victory_forfeit"))
    assert (v["palette"], v["titre"], v["sous_titre"]) == ("vert", "VICTOIRE PAR FORFAIT",
                                                           "VOTRE CAMP EST DÉCLARÉ VAINQUEUR")
    assert v["texte"] == "Le camp adverse a atteint trois expirations de délai de décision pendant cette partie."
    assert "Camp vainqueur : CAMP ROUGE" in v["details"] and "Expirations du camp forfait : 3" in v["details"]
    d = textes_resultat(_res("defeat_forfeit"))
    assert (d["palette"], d["titre"], d["sous_titre"]) == ("rouge", "DÉFAITE PAR FORFAIT",
                                                           "VOTRE CAMP A ATTEINT TROIS EXPIRATIONS")
    assert d["texte"].startswith("Votre camp n'a pas transmis ses décisions dans les délais requis à trois reprises")
    assert "Camp vainqueur : CAMP ROUGE" in d["details"]
    x = textes_resultat(_res("double_forfeit", None, ("blue", "red"), {"blue": 3, "red": 3}))
    assert (x["palette"], x["titre"], x["sous_titre"]) == ("ambre", "DOUBLE FORFAIT", "AUCUN VAINQUEUR")
    assert "Bleu : 3 expirations" in x["details"] and "Résultat : partie terminée sans vainqueur" in x["details"]
    a = textes_resultat(_res("arbitre_forfeit"))
    assert (a["titre"], a["sous_titre"]) == ("VICTOIRE PAR FORFAIT", "CAMP ROUGE VAINQUEUR")


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js absent")
def test_32_web_textes_identiques_a_qt(tmp_path):
    t = WEB.read_text(encoding="utf-8")
    bloc = t[t.index("// <resultat-final>"):t.index("// </resultat-final>")]
    cas = [_res("victory_forfeit"), _res("defeat_forfeit"),
           _res("double_forfeit", None, ("blue", "red"), {"blue": 3, "red": 3})]
    f = tmp_path / "r.js"
    f.write_text(bloc + f"\nconsole.log(JSON.stringify({json.dumps(cas)}.map(textesResultat)));", encoding="utf-8")
    r = json.loads(subprocess.run(["node", str(f)], capture_output=True, text=True, encoding="utf-8",
                                  check=True).stdout)
    assert r == [textes_resultat(c) for c in cas]
    ecran_web = t[t.index('<div id="overlay-resultat"'):t.index("<!-- MODAL -->")]
    assert BOUTON_VOIR_RESULTATS in ecran_web and BOUTON_RESULTAT not in ecran_web   # un seul bouton
    assert ecran_web.count("<button") == 1 and '"/api/acquitter_resultat"' in t
    assert "Reprendre" not in t[t.index('<div id="overlay-resultat"'):t.index("<!-- MODAL -->")]   # (39)


def test_37_reconnaissance_du_resultat_idempotente_sans_effet():
    s, p, _ids, recus = _serveur()
    for _ in range(3):
        s.signaler_expiration([Camp.BLEU, Camp.ROUGE])
    rid = s.delais.resultat.id
    assert s.acquitter_resultat(Camp.BLEU) == "nouvelle"
    s._traiter_message(Camp.BLEU, message_acquitter_resultat())
    assert s.acquitter_resultat(Camp.BLEU) == "deja"
    assert s.delais.resultat.id == rid and s.delais.compteurs() == {"blue": 3, "red": 3}
    assert len(_evts(p, "reconnaissance_resultat")) == 1
    res = _etat(recus, Camp.BLEU)["resultat_final"]
    assert res["reconnu"] and res["reconnu_a"]                # (38) F5 : écran non rejoué, résultat conservé
    assert _etat(recus, Camp.ROUGE)["resultat_final"]["reconnu"] is False


@pytest.fixture
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


def test_34_35_36_ecran_qt_trois_variantes_et_bouton(qapp):
    from PySide6.QtWidgets import QPushButton, QWidget
    from wargame.ui.overlay_alerte import EcranResultat
    parent = QWidget()
    parent.resize(900, 650)
    parent.show()
    ecran = EcranResultat(parent)
    emis = []
    ecran.reconnue.connect(emis.append)
    for v, titre in (("victory_forfeit", "VICTOIRE PAR FORFAIT"), ("defeat_forfeit", "DÉFAITE PAR FORFAIT"),
                     ("double_forfeit", "DOUBLE FORFAIT")):
        r = _res(v)
        r["id"] = v
        ecran.afficher_resultat(r)
        assert ecran.isVisible() and ecran.titre.text() == titre
        assert ecran.bouton_resultats.text() == BOUTON_VOIR_RESULTATS
        assert ecran.geometry() == parent.rect()
    vus = []
    ecran.voir_resultats.connect(lambda: vus.append(1))
    ecran.bouton_resultats.click()
    ecran.bouton_resultats.click()
    assert vus == [1, 1] and emis == ["double_forfeit"]   # tableau rouvrable ; consultation transmise une fois
    visibles = [b.text() for b in ecran.findChildren(QPushButton) if b.isVisible()]
    assert visibles == [BOUTON_VOIR_RESULTATS]             # un seul bouton (39 : aucune reprise possible)
    parent.close()


def test_31_37_38_poste_qt_affiche_le_resultat_puis_le_conserve(qapp):
    if not CARTE.exists():
        pytest.skip("carte absente")
    from tests.test_poste_joueur import _ClientFactice
    from wargame.reseau.protocole import etat_percu_vers_message
    from wargame.ui.client_window import ClientWindow
    from tests.test_partie import nouvelle
    p, _ = nouvelle()
    reg = GestionnaireDelais(horloge=Horloge())
    for _ in range(3):
        reg.expirer(p.tour, p.phase.value, ["blue", "red"])
        p.tour += 1
    p.tour -= 1
    res = reg.prononcer(p.tour, p.phase.value, ["blue", "red"])
    appliquer_resultat(p, res)
    client = _ClientFactice("blue")
    client.acq = 0
    client.acquitter_resultat = lambda: setattr(client, "acq", client.acq + 1)
    c = ClientWindow(CARTE, "127.0.0.1", 1, "bleu", client=client)
    c.show()
    import wargame.ui.client_window as cw
    vues = []
    ancien = cw.QMessageBox.information
    cw.QMessageBox.information = lambda *a, **k: vues.append(a)
    try:
        etat = lambda: etat_percu_vers_message(p, Camp.BLEU, 0, resultat_final=reg.resultat.pour_le_camp("blue"))
        c._afficher_etat(etat())
        assert c.ecran_resultat.isVisible() and c.ecran_resultat.variante == "double_forfeit"
        assert vues == []                                   # pas de boîte modale en plus de l'écran final
        assert "DOUBLE FORFAIT" in c.statut.text() and not c.bouton_valider.isEnabled()
        c._transmettre_ordres()
        assert client.envoyes == []                         # partie terminée : aucune transmission
        c.ecran_resultat.bouton_resultats.click()
        c.ecran_resultat.bouton_resultats.click()
        assert client.acq == 1 and c._dlg_resultats is not None   # tableau ouvert, consultation envoyée une fois
        reg.reconnaitre_resultat("blue")
        c._afficher_etat(etat())                            # F5 / reconnexion : non rejoué, statut conservé
        assert not c.ecran_resultat.isVisible() and "DOUBLE FORFAIT" in c.statut.text()
    finally:
        cw.QMessageBox.information = ancien
        c.close()


def test_33_arbitre_notifications_et_forfait_sans_blocage(qapp, monkeypatch):
    if not CARTE.exists():
        pytest.skip("carte absente")
    from wargame.reseau.serveur import ServeurArbitre
    from wargame.ui.main_window import MainWindow
    w = MainWindow(CARTE)
    w.show()
    w.open_scenario(APP_DIR / "scenarios" / "bouclier_anp2025.json")
    s = ServeurArbitre(w.partie, host="127.0.0.1", port=0)
    w.brancher_serveur(s)
    s._clients = {Camp.BLEU: None, Camp.ROUGE: None}
    recus = {Camp.BLEU: [], Camp.ROUGE: []}
    s._envoyer = lambda camp, msg: recus[camp].append(msg)
    h = HorlogeFactice()

    def phase_bleu_expire():
        w.minuteur = MinuteurDecision(30.0, horloge=h)
        w.minuteur.demarrer()
        s._recevoir_ordres(Camp.ROUGE, [])
        h.avancer(31)
        w._tic_delai()
        w._tic_delai()

    phase_bleu_expire()
    assert s.delais.compteur("blue") == 1 and w.partie.tour == 1
    w._phase()                                              # l'Arbitre force la résolution (inchangé)
    phase_bleu_expire()
    assert [t for t, _ in w.notifications_arbitre] == ["AVERTISSEMENT — DEUXIÈME EXPIRATION"]
    assert "Le camp BLEU a déjà laissé expirer deux délais" in w.notifications_arbitre[0][1]
    w._phase()
    phase_bleu_expire()
    assert w.partie.terminee() and w.ecran_resultat.isVisible()
    assert w.ecran_resultat.titre.text() == "VICTOIRE PAR FORFAIT"
    assert w.ecran_resultat.sous_titre.text() == "CAMP ROUGE VAINQUEUR"
    assert w.ecran_resultat.parent() is w._pile_vues          # console d'arbitrage non masquée
    w._ouvrir_registre_delais()
    assert w._dlg_registre.isVisible()
    w.close()


def test_33b_arbitre_double_expiration_progression_automatique(qapp):
    if not CARTE.exists():
        pytest.skip("carte absente")
    from wargame.reseau.serveur import ServeurArbitre
    from wargame.ui.main_window import MainWindow
    w = MainWindow(CARTE)
    w.show()
    w.open_scenario(APP_DIR / "scenarios" / "bouclier_anp2025.json")
    s = ServeurArbitre(w.partie, host="127.0.0.1", port=0)
    w.brancher_serveur(s)
    s._clients = {Camp.BLEU: None, Camp.ROUGE: None}
    s._envoyer = lambda camp, msg: None
    h = HorlogeFactice()
    w.minuteur = MinuteurDecision(30.0, horloge=h)
    w.minuteur.demarrer()
    h.avancer(31)
    w._tic_delai()
    assert w.partie.tour == 2 and s.phase_cloturee_auto      # clôture automatique, une seule résolution
    assert [t for t, _ in w.notifications_arbitre] == ["DOUBLE EXPIRATION DU DÉLAI"]
    assert w.minuteur.restant() == 30.0                       # chrono relancé pour la nouvelle phase
    w.close()


def test_solo_forfait_et_rex(qapp, tmp_path):
    if not CARTE.exists():
        pytest.skip("carte absente")
    from wargame.moteur.rapport_rex import generer_rapport_rex
    from wargame.ui.main_window import MainWindow
    w = MainWindow(CARTE)
    w.show()
    w.open_scenario(APP_DIR / "scenarios" / "bouclier_anp2025.json")
    w.ia_rouge.setChecked(True)
    h = HorlogeFactice()
    for i in range(3):
        w.minuteur = MinuteurDecision(30.0, horloge=h)
        w.minuteur.demarrer()
        h.avancer(31)
        w._tic_delai()
        if i < 2:
            while w.partie.phase.value != "ordres" or w.partie.tour == i + 1:
                w._phase()
    p = w.partie
    assert p.terminee() and p.resultat_final.vainqueur == "red"
    assert w.ecran_resultat.isVisible()
    html = generer_rapport_rex(p, tmp_path / "rex.html").read_text(encoding="utf-8")
    assert "Victoire Rouge par forfait" in html and "6. Délais de décision et forfait" in html
    assert html.count("Délai de décision dépassé") >= 3
    w.close()


def test_rex_double_forfait():
    from tests.test_partie import nouvelle
    from wargame.moteur.rapport_rex import generer_rapport_rex
    import tempfile
    from pathlib import Path
    p, _ = nouvelle()
    reg = GestionnaireDelais(horloge=Horloge())
    reg.expirer(1, "ordres", ["blue", "red"])
    for t in (2, 3):
        nouv = reg.expirer(t, "ordres", ["blue", "red"])
    p.tour = 3
    res = reg.prononcer(3, "ordres", ["blue", "red"])
    journaliser_expirations(p, reg, nouv, 30.0)
    appliquer_resultat(p, res)
    with tempfile.TemporaryDirectory() as d:
        html = generer_rapport_rex(p, Path(d) / "rex.html").read_text(encoding="utf-8")
    assert "DOUBLE FORFAIT — AUCUN VAINQUEUR" in html


# ================================================================ audio (40–43)
def test_40_43_audio_francais_sans_doublon():
    from wargame.ui import audio
    from wargame.ui import catalogue_sonore as cat
    for cle in ("delai_depasse", "fin_mission"):
        a = cat.ANNONCES_FR[cle]
        assert a.texte and cat.chemin_voix(cle) is None or "fr" in cat.chemin_voix(cle).parts
    assert cat.ANNONCES_FR["delai_depasse"].texte == "Délai de décision écoulé."
    assert cat.ANNONCES_FR["fin_mission"].texte == "L'opération est terminée."
    # les notifications (avertissement, double expiration, résultat) ne déclenchent PAS d'annonce supplémentaire
    for d in ({"avertissement_expiration": True}, {"double_expiration": True}, {"resultat_final": True}):
        assert audio.annonce_pour("systeme", None, "AVERTISSEMENT — DEUXIÈME EXPIRATION", d, "blue") is None
    assert audio.annonce_pour("systeme", "blue", "Délai", {"delai_depasse": True}, "blue") == "delai_depasse"
    assert audio.rang_voix("fin_mission") < audio.rang_voix("delai_depasse")   # priorité de l'annonce de fin


def test_seuil_constant():
    assert SEUIL_FORFAIT == 3


def test_rendu_reel_carte_dessinee_et_flou_complet(qapp):
    """Non-régression (constatée en démonstration réelle) : la carte (textes, bouton) doit être DESSINÉE, et pas
    seulement « visible » ; aucun effet graphique imbriqué ; flou sur toute la largeur."""
    import time
    from PySide6.QtWidgets import QLabel, QWidget
    from wargame.ui.overlay_alerte import EcranResultat, FullScreenAlertOverlay
    for cls in (EcranResultat, FullScreenAlertOverlay):
        w = QWidget()
        w.resize(1000, 700)
        QLabel("fond " * 60, w).move(5, 5)
        w.show()
        e = cls(w)
        if cls is EcranResultat:
            e.afficher_resultat(_res("double_forfeit", None, ("blue", "red"), {"blue": 3, "red": 3}))
        else:
            e.afficher("d")
        assert e.carte.graphicsEffect() is None
        t = time.time()
        while time.time() - t < 0.5:
            qapp.processEvents()
        img = w.grab().toImage()
        k = img.width() / w.width()
        r = e.carte.geometry()
        clairs = sum(1 for x in range(int(r.left() * k), int(r.right() * k), 4)
                     for y in range(int(r.top() * k), int(r.bottom() * k), 4)
                     if img.pixelColor(x, y).lightness() > 200)
        assert clairs > 300, cls.__name__
        w.close()


def test_double_expiration_les_deux_alertes_restent_affichees_jusqu_a_reconnaissance():
    """Scénario A : la phase est close aussitôt, mais chaque camp reçoit SON alerte (phase close) jusqu'à la
    reconnaissance ; le verrou, lui, ne vaut que pour la phase expirée (la nouvelle phase est ouverte)."""
    s, p, _ids, recus = _serveur()
    s.signaler_expiration([Camp.BLEU, Camp.ROUGE])
    assert p.tour == 2
    for c in (Camp.BLEU, Camp.ROUGE):
        e = _etat(recus, c)
        assert e["alerte_expiration"]["id"] == f"T1-ordres-{c.value}" and e["alerte_expiration"]["expirations"] == 1
        assert e["demande_decision"] is None                 # nouvelle phase : pas de verrou hérité
    assert s.acquitter_expiration(Camp.BLEU) == "nouvelle"
    assert s.acquitter_expiration(Camp.BLEU) == "deja"
    assert _etat(recus, Camp.BLEU)["alerte_expiration"] is None
    assert _etat(recus, Camp.ROUGE)["alerte_expiration"] is not None   # cloisonnement : Rouge non affecté
    assert s.delais.existante(1, "ordres", "blue").reconnue_a
    assert s.delais.compteurs() == {"blue": 1, "red": 1}



# ================================================================ tableau de bord des résultats
def test_resultat_envoye_avec_bilan_filtre_par_camp():
    s, p, _ids, recus = _serveur()
    for i in range(3):
        _phase_avec(s, [Camp.BLEU], [Camp.ROUGE])
        if i < 2:
            s.forcer_resolution()
    for camp, autre, nom_autre in ((Camp.BLEU, "red", "Rouge"), (Camp.ROUGE, "blue", "Bleu")):
        b = _etat(recus, camp)["resultat_final"]["bilan"]
        assert b["vue"] == camp.value and b["colonnes"][autre] == f"{nom_autre} (perçu)"
        lignes = {l["cle"]: l for s_ in b["sections"] for l in s_["lignes"]}
        assert lignes["sante_moyenne"][autre] == "Non connu"            # brouillard de guerre respecté
        assert lignes["unites_initiales"][camp.value] != "Non connu"
        assert b["expirations"] == {"blue": 3, "red": 0}


def test_double_forfait_bilan_present_pour_les_deux_camps():
    s, p, _ids, recus = _serveur()
    for _ in range(3):
        s.signaler_expiration([Camp.BLEU, Camp.ROUGE])
    for c in (Camp.BLEU, Camp.ROUGE):
        r = _etat(recus, c)["resultat_final"]
        assert r["variante"] == "double_forfeit" and r["bilan"]["sections"]


def test_dialogue_resultats_qt_et_bouton_voir(qapp):
    from wargame.ui.overlay_alerte import EcranResultat
    from wargame.ui.resultats_combat import DialogueResultats, bilan_vue
    from tests.test_partie import nouvelle
    from PySide6.QtWidgets import QTableWidget, QWidget
    p, _ = nouvelle()
    res = _res("victory_forfeit")
    res["bilan"] = bilan_vue(p, "red", {"blue": 3, "red": 0})
    d = DialogueResultats(res)
    tab = d.findChild(QTableWidget, "table_resultats")
    assert tab.rowCount() == sum(1 + len(s["lignes"]) for s in res["bilan"]["sections"])
    assert tab.horizontalHeaderItem(1).text() == "Bleu (perçu)"
    d.close()
    parent = QWidget()
    parent.show()
    e = EcranResultat(parent)
    vus = []
    e.voir_resultats.connect(lambda: vus.append(1))
    e.afficher_resultat(res)
    cons = []
    e.reconnue.connect(cons.append)
    e.bouton_resultats.click()
    assert vus == [1] and cons == [res["id"]] and not e.bouton.isVisible()   # voir = consultation, un seul bouton
    parent.close()


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js absent")
def test_web_tableau_resultats_echappe(tmp_path):
    t = WEB.read_text(encoding="utf-8")
    bloc = t[t.index("// <resultat-final>"):t.index("// </resultat-final>")]
    res = _res("defeat_forfeit")
    res["motif"] = "<img src=x onerror=alert(1)>"
    res["bilan"] = {"vue": "blue", "tours": "3/15", "heure": "J+0 07h00",
                    "colonnes": {"blue": "Bleu", "red": "Rouge (perçu)"},
                    "sections": [{"titre": "Bilan opérationnel", "lignes": [
                        {"cle": "x", "libelle": "Unités engagées", "blue": "17", "red": "Non connu",
                         "periode": "constant"}]}], "expirations": {"blue": 3, "red": 0}}
    f = tmp_path / "t.js"
    f.write_text(bloc + f"\nconsole.log(JSON.stringify(tableauResultatsHtml({json.dumps(res)})));", encoding="utf-8")
    h = json.loads(subprocess.run(["node", str(f)], capture_output=True, text=True, encoding="utf-8",
                                  check=True).stdout)
    assert "<img" not in h and "&lt;img" in h
    assert "DÉFAITE PAR FORFAIT" in h and "Rouge (perçu)" in h and "Non connu" in h and "Expirations Bleu" in h
    assert 'id="btn-voir-resultats"' in t and 'id="btn-resultats-hdr"' in t


# ================================================================ chrono arrêté à la transmission
def test_chrono_du_poste_arrete_a_la_transmission_et_relance_si_refus(qapp, monkeypatch):
    if not CARTE.exists():
        pytest.skip("carte absente")
    from tests.test_poste_joueur import _ClientFactice
    from tests.test_partie import nouvelle
    from wargame.reseau.protocole import etat_percu_vers_message
    import wargame.ui.client_window as cw
    p, _ = nouvelle()
    client = _ClientFactice("blue")
    c = cw.ClientWindow(CARTE, "127.0.0.1", 1, "bleu", client=client)
    c.show()
    monkeypatch.setattr(cw.QMessageBox, "question", lambda *a, **k: cw.QMessageBox.Yes)
    c._afficher_etat(etat_percu_vers_message(p, Camp.BLEU, 0, delai=(42.0, 60.0)))
    assert c.delai.text().startswith("⏳")
    c._transmettre_ordres()
    assert client.envoyes == [[]]
    assert c.delai.text() == "⏸ 00:42" and c._delai_fin is None              # arrêté à la transmission
    c._afficher_etat(etat_percu_vers_message(p, Camp.BLEU, 0, delai=(40.0, 60.0)))   # rediffusion avant l'accusé
    assert c.delai.text() == "⏸ 00:42"
    c._afficher_etat(etat_percu_vers_message(p, Camp.BLEU, 0, delai=(30.0, 60.0), ordres_transmis=True))
    assert c.delai.text() == "⏸ 00:42"                                       # reste figé après l'accusé
    # nouveau tour : le chrono repart
    p.tour = 2
    c._afficher_etat(etat_percu_vers_message(p, Camp.BLEU, 0, delai=(60.0, 60.0)))
    assert c.delai.text().startswith("⏳")
    # refus (autorisation ROE 2 attendue) : le décompte reprend
    c._transmettre_ordres()
    assert c.delai.text().startswith("⏸")
    c._traiter_message({"type": "ordres_refuses", "refus": [], "en_attente": True})
    assert c.delai.text().startswith("⏳") and c._delai_fin is not None
    # reconnexion sur un tour déjà transmis : figé à la valeur de l'Arbitre
    p.tour = 3
    c2 = cw.ClientWindow(CARTE, "127.0.0.1", 1, "bleu", client=_ClientFactice("blue"))
    c2._afficher_etat(etat_percu_vers_message(p, Camp.BLEU, 0, delai=(25.0, 60.0), ordres_transmis=True))
    assert c2.delai.text() == "⏸ 00:25"
    c.close()
    c2.close()


def test_web_chrono_arrete_a_la_transmission():
    t = WEB.read_text(encoding="utf-8")
    assert "figerDelai();" in t and "relancerDelai();" in t and "⏸" in t
    assert "if (msg.ordres_transmis) {" in t


def test_ecran_final_zone_basse_compacte_rien_n_est_coupe(qapp):
    """Non-régression (constatée sur l'Arbitre) : dans une zone basse, la carte tient entièrement dans la zone et
    tous les détails restent lisibles (mode compact)."""
    import time
    from PySide6.QtWidgets import QWidget
    from wargame.ui.overlay_alerte import EcranResultat
    parent = QWidget()
    parent.resize(1500, 420)
    parent.show()
    e = EcranResultat(parent)
    e.afficher_resultat(_res("victory_forfeit"))
    t = time.time()
    while time.time() - t < 0.4:
        qapp.processEvents()
    assert e.compact and not e.icone.isVisible()
    g = e.carte.geometry()
    assert g.top() >= 0 and g.bottom() <= parent.height()                   # carte entièrement visible
    assert e.carte.sizeHint().height() <= parent.height()
    assert "Camp déclaré forfait : CAMP BLEU" in e.details.text() and "Fin de partie" in e.details.text()
    parent.resize(1500, 900)
    qapp.processEvents()
    assert not e.compact and e.icone.isVisible()
    parent.close()
