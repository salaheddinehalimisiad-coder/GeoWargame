"""Lot P0 — chrono de décision en multi-postes (T1, #24, #25).

Le chrono est armé au DÉBUT de la phase de décision (lancement du combat, puis chaque résolution de tour) ; une
diffusion d'état ne le relance jamais : elle transmet seulement le temps restant. Les dépassements sont attribués
aux seuls camps qui n'avaient pas transmis leurs ordres."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from tests.outils_p0 import HorlogeFactice, attendre, comptes_de_test, tls_de_test
from tests.test_partie import nouvelle
from wargame.config import APP_DIR, OUTPUT_DIR
from wargame.moteur.pedagogie import delais_depasses
from wargame.moteur.temps import MinuteurDecision
from wargame.moteur.unites import Camp
from wargame.reseau.client import ClientCommandant
from wargame.reseau.protocole import etat_percu_vers_message
from wargame.reseau.serveur import ServeurArbitre

TLS_SERVEUR, TLS_CLIENT, _ = tls_de_test()
CARTE = OUTPUT_DIR / "carte_wargame.gpkg"


def _serveur_capture(partie, horloge, delai_s=60.0):
    """Serveur (sans réseau) dont les envois sont capturés par camp ; chrono = vrai `MinuteurDecision`."""
    s = ServeurArbitre(partie, host="127.0.0.1", port=0)
    m = MinuteurDecision(delai_s, horloge=horloge)
    m.demarrer()
    s.fournisseur_delai = lambda: (m.restant(), m.delai_s)
    s._clients = {Camp.BLEU: None, Camp.ROUGE: None}
    recus = {Camp.BLEU: [], Camp.ROUGE: []}
    s._envoyer = lambda camp, msg: recus[camp].append(msg)
    return s, m, recus


def _etats(recus, camp):
    return [m for m in recus[camp] if m["type"] == "perceived_state"]


def test_diffusion_repetee_ne_relance_pas_le_chrono_et_le_temps_diminue():
    h = HorlogeFactice()
    p, _ = nouvelle(1)
    s, m, recus = _serveur_capture(p, h)
    h.avancer(10)
    for _ in range(3):
        s.diffuser_etat()                                   # diffusions répétées (actions d'arbitrage…)
    assert [e["delai_restant_s"] for e in _etats(recus, Camp.BLEU)] == [50.0, 50.0, 50.0]
    h.avancer(15)
    s.diffuser_etat()
    assert _etats(recus, Camp.BLEU)[-1]["delai_restant_s"] == 35.0  # le temps restant diminue réellement
    assert m.restant() == 35.0


def test_les_deux_camps_recoivent_le_meme_delai():
    h = HorlogeFactice()
    p, _ = nouvelle(1)
    s, m, recus = _serveur_capture(p, h, delai_s=90.0)
    h.avancer(30)
    s.diffuser_etat()
    for camp in (Camp.BLEU, Camp.ROUGE):
        e = _etats(recus, camp)[-1]
        assert e["delai_restant_s"] == 60.0 and e["delai_decision_s"] == 90.0


def test_camp_ayant_transmis_identifie_et_signale_a_lui_seul():
    h = HorlogeFactice()
    p, _ = nouvelle(1)
    s, m, recus = _serveur_capture(p, h)
    s._recevoir_ordres(Camp.BLEU, [])
    assert s.camps_ayant_transmis() == {Camp.BLEU}
    s.diffuser_etat()
    assert _etats(recus, Camp.BLEU)[-1]["ordres_transmis"] is True
    assert _etats(recus, Camp.ROUGE)[-1]["ordres_transmis"] is False
    s._recevoir_ordres(Camp.ROUGE, [])                      # les deux camps ont transmis : tour résolu
    assert p.tour == 2 and s.camps_ayant_transmis() == set()


def test_indicateur_delais_depasses_par_camp():
    p, _ = nouvelle(1)
    from wargame.moteur.journal import TypeEvt
    p._log(TypeEvt.SYSTEME, Camp.ROUGE, "Délai de décision dépassé", delai_depasse=True, camp_en_retard="red")
    assert delais_depasses(p, "red") == 1 and delais_depasses(p, "blue") == 0
    rouge = " | ".join(e["message"] for e in etat_percu_vers_message(p, Camp.ROUGE, 0)["journal"])
    bleu = " | ".join(e["message"] for e in etat_percu_vers_message(p, Camp.BLEU, 0)["journal"])
    assert "Délai de décision dépassé" in rouge and "Délai de décision dépassé" not in bleu


def test_reconnexion_conserve_l_etat_transmis_et_le_temps_restant(tmp_path):
    h = HorlogeFactice()
    g, mdps = comptes_de_test(tmp_path)
    s = ServeurArbitre(None, host="127.0.0.1", port=0, comptes=g, tls=TLS_SERVEUR)
    port = s.demarrer()
    m = MinuteurDecision(120.0, horloge=h)
    s.fournisseur_delai = lambda: (m.restant(), m.delai_s)
    try:
        c1 = ClientCommandant("127.0.0.1", port, "auto", tls=TLS_CLIENT)
        c2 = ClientCommandant("127.0.0.1", port, "auto", tls=TLS_CLIENT)
        assert c1.connecter_auth("joueur1", mdps["joueur1"], "PC-1")[0]
        assert c2.connecter_auth("joueur2", mdps["joueur2"], "PC-2")[0]
        assert attendre(lambda: len(s.lobby_clients()) == 2)
        pcs = {x["identifiant"]: x["client_id"] for x in s.lobby_clients()}
        s.assigner_camp(pcs["joueur1"], Camp.BLEU)
        s.assigner_camp(pcs["joueur2"], Camp.ROUGE)
        partie, _ = nouvelle(1)
        m.demarrer()                                       # début de la phase de décision
        s.lancer_combat(partie, "Chrono")
        c1.envoyer_ordres([])
        assert attendre(lambda: s.camps_ayant_transmis() == {Camp.BLEU})
        h.avancer(40)
        jeton = c1.jeton
        c1.fermer()
        assert attendre(lambda: Camp.BLEU not in s._clients)
        r = ClientCommandant("127.0.0.1", port, "auto", tls=TLS_CLIENT)
        assert r.reprendre(jeton)[0]
        assert attendre(lambda: r.dernier_etat is not None)
        etat = r.dernier_etat
        assert etat["ordres_transmis"] is True                  # ses ordres restent enregistrés
        assert etat["delai_restant_s"] == 80.0                  # temps restant courant, pas un délai relancé
        assert s.camps_ayant_transmis() == {Camp.BLEU} and partie.tour == 1
        r.fermer(); c2.fermer()
    finally:
        s.arreter()


# ---------------------------------------------------------------- intégration fenêtre Arbitre (carte réelle)
@pytest.fixture
def arbitre():
    if not CARTE.exists():
        pytest.skip("carte absente")
    from wargame.ui.main_window import MainWindow
    QApplication.instance() or QApplication([])
    w = MainWindow(CARTE)
    w.open_scenario(APP_DIR / "scenarios" / "bouclier_anp2025.json")
    s = ServeurArbitre(w.partie, host="127.0.0.1", port=0)
    w.brancher_serveur(s)
    h = HorlogeFactice()
    w.minuteur = MinuteurDecision(60.0, horloge=h)
    w.minuteur.demarrer()
    s._clients = {Camp.BLEU: None, Camp.ROUGE: None}
    recus = {Camp.BLEU: [], Camp.ROUGE: []}
    s._envoyer = lambda camp, msg: recus[camp].append(msg)
    yield w, s, h, recus
    w.close()


def test_fenetre_arbitre_chrono_relance_une_seule_fois_par_resolution(arbitre):
    w, s, h, recus = arbitre
    h.avancer(20)
    for _ in range(4):
        s.diffuser_si_nouveau()
        s.diffuser_etat()
        w._rafraichir()
    assert w.minuteur.restant() == 40.0                     # ni diffusion ni rafraîchissement ne le relancent
    h.avancer(30)
    w._phase()                                              # l'Arbitre force la résolution
    assert w.partie.tour == 2
    assert w.minuteur.restant() == 60.0                     # relancé au début de la nouvelle phase de décision
    dernier = _etats(recus, Camp.BLEU)[-1]
    assert dernier["tour"] == 2 and dernier["delai_restant_s"] == 60.0   # délai transmis = délai complet
    h.avancer(7)
    s.diffuser_etat()
    assert _etats(recus, Camp.ROUGE)[-1]["delai_restant_s"] == 53.0


def test_fenetre_arbitre_depassement_attribue_au_seul_camp_en_retard(arbitre):
    w, s, h, recus = arbitre
    s._recevoir_ordres(Camp.BLEU, [])                       # Bleu a transmis, Rouge non
    h.avancer(61)
    w._tic_delai()
    w._tic_delai()                                          # signalé une seule fois
    dep = [e for e in w.partie.journal.evenements if e.donnees.get("delai_depasse")]
    assert [e.camp for e in dep] == ["red"]
    assert delais_depasses(w.partie, "red") == 1 and delais_depasses(w.partie, "blue") == 0


def test_fenetre_solo_depassement_attribue_au_camp_humain():
    if not CARTE.exists():
        pytest.skip("carte absente")
    from wargame.ui.main_window import MainWindow
    QApplication.instance() or QApplication([])
    w = MainWindow(CARTE)
    w.open_scenario(APP_DIR / "scenarios" / "bouclier_anp2025.json")
    h = HorlogeFactice()
    w.minuteur = MinuteurDecision(30.0, horloge=h)
    w.minuteur.demarrer()
    w.ia_rouge.setChecked(True)                             # Rouge confié à l'IA : seul Bleu décide
    h.avancer(31)
    w._tic_delai()
    assert [e.camp for e in w.partie.journal.evenements if e.donnees.get("delai_depasse")] == ["blue"]
    w.close()
