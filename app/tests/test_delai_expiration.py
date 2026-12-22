"""Expiration du délai de décision : verrou serveur, reconnaissance de l'alerte, Qt, Web, solo.

Règles vérifiées (autorisation D1–D6) : l'Arbitre (serveur) est la seule source de vérité ; l'expiration est signalée
une seule fois ; après elle, AUCUN ordre (Qt, Web, appel direct, retransmission ROE 2, message retardé) n'est accepté
pour la demande close ; les ordres acceptés AVANT restent acquis ; la reconnaissance (« J'ai pris connaissance ») n'est
jamais une décision et n'invente aucun ordre ; l'adversaire ne voit ni l'expiration ni la reconnaissance de l'autre
camp ; l'Arbitre n'est jamais bloqué et garde la résolution forcée (mécanisme WEGO inchangé).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess

import pytest
from PySide6.QtWidgets import QApplication

from tests.outils_p0 import HorlogeFactice
from tests.test_partie import nouvelle
from wargame.config import APP_DIR, OUTPUT_DIR
from wargame.moteur.delai_decision import GestionnaireDelais
from wargame.moteur.temps import MinuteurDecision
from wargame.moteur.unites import Camp
from wargame.reseau.protocole import etat_percu_vers_message, message_acquitter_expiration
from wargame.reseau.serveur import MESSAGE_DELAI_EXPIRE, ServeurArbitre, _ClientLobby, _Session
from wargame.ui import catalogue_sonore as cat
from wargame.ui.overlay_alerte import BOUTON, SOUS_TITRE, STATUT_VERROU, TEXTE_1, TEXTE_2, TITRE

CARTE = OUTPUT_DIR / "carte_wargame.gpkg"
WEB = APP_DIR / "wargame" / "reseau" / "web_client.html"


# ---------------------------------------------------------------- outils
class Horloge:
    """Horloge serveur factice : chaque lecture avance d'une seconde (horodatages distincts et ordonnés)."""
    def __init__(self):
        self.n = 0

    def __call__(self) -> str:
        self.n += 1
        return f"2026-12-21T10:00:{self.n:02d}+01:00"


def _serveur():
    partie, ids = nouvelle()
    s = ServeurArbitre(partie, host="127.0.0.1", port=0)
    s.delais = GestionnaireDelais(horloge=Horloge())
    s._clients = {Camp.BLEU: None, Camp.ROUGE: None}
    recus = {Camp.BLEU: [], Camp.ROUGE: []}
    s._envoyer = lambda camp, msg: recus[camp].append(msg)
    return s, partie, ids, recus


def _etat(recus, camp):
    return [m for m in recus[camp] if m["type"] == "perceived_state"][-1]


def _erreurs(recus, camp):
    return [m.get("message", "") for m in recus[camp] if m["type"] == "erreur"]


def _ordre(uid, hex_id):
    return {"unite_id": uid, "type": "mouvement", "cible_hex": hex_id}


def _client_web(s, camp, cid="w1"):
    sess = _Session("jeton", "joueur", camp, s._maintenant(), s._maintenant())
    s._lobby[cid] = _ClientLobby(cid, "joueur", "pc", "127.0.0.1", None, None, camp=camp, session=sess)
    s._match_lance = True
    return cid, None


# ================================================================ serveur : verrou
def test_01_expiration_signalee_une_seule_fois_et_horodatee():
    s, p, _ids, _ = _serveur()
    s._recevoir_ordres(Camp.ROUGE, [])                      # un seul camp expire (pas de clôture automatique)
    n1 = s.signaler_expiration([Camp.BLEU, Camp.ROUGE])
    n2 = s.signaler_expiration([Camp.BLEU, Camp.ROUGE])
    assert [d.camp for d in n1] == ["blue"] and n2 == []
    d = s.delais.existante(p.tour, p.phase.value, Camp.BLEU)
    assert d.expiree_a and d.expiree_a.startswith("2026-12-21T10:00:") and d.reconnue_a is None


def test_02_ordre_transmis_juste_avant_expiration_reste_acquis():
    s, p, ids, recus = _serveur()
    s._recevoir_ordres(Camp.BLEU, [])                       # transmission normale avant l'échéance
    nouvelles = s.signaler_expiration([Camp.BLEU, Camp.ROUGE])
    assert [d.camp for d in nouvelles] == ["red"]           # Bleu n'est pas expiré
    assert s.camps_ayant_transmis() == {Camp.BLEU}
    assert _etat(recus, Camp.ROUGE)["demande_decision"]["expiree"] is True
    d = s.delais.existante(p.tour, p.phase.value, Camp.BLEU)
    assert d.transmise_a and not d.expiree


def test_03_ordre_qt_apres_expiration_refuse_sans_effet():
    s, p, ids, recus = _serveur()
    s._recevoir_ordres(Camp.ROUGE, [])
    s.signaler_expiration([Camp.BLEU, Camp.ROUGE])
    s._recevoir_ordres(Camp.BLEU, [_ordre("b1", ids[next(iter(ids))])])
    assert MESSAGE_DELAI_EXPIRE in _erreurs(recus, Camp.BLEU)
    assert s.camps_ayant_transmis() == {Camp.ROUGE}
    assert not any(m["type"] == "orders_ack" for m in recus[Camp.BLEU])


def test_04_message_reseau_retarde_ou_repete_refuse():
    s, p, _ids, recus = _serveur()
    s.signaler_expiration([Camp.ROUGE])
    for _ in range(3):                                      # message en retard puis répété
        s._traiter_message(Camp.ROUGE, {"type": "submit_orders", "ordres": []})
    assert _erreurs(recus, Camp.ROUGE).count(MESSAGE_DELAI_EXPIRE) == 3
    assert Camp.ROUGE not in s.camps_ayant_transmis()


def test_05_api_web_directe_refusee_explicitement():
    s, p, _ids, _ = _serveur()
    cid, _ = _client_web(s, Camp.BLEU)
    s.signaler_expiration([Camp.BLEU])
    ok, err = s.soumettre_ordres_web(cid, [])
    assert ok is False and err == MESSAGE_DELAI_EXPIRE
    assert Camp.BLEU not in s.camps_ayant_transmis()


def test_06_api_web_avant_expiration_acceptee():
    s, p, _ids, _ = _serveur()
    cid, _ = _client_web(s, Camp.BLEU)
    ok, err = s.soumettre_ordres_web(cid, [])
    assert ok and err == "" and Camp.BLEU in s.camps_ayant_transmis()


def test_07_roe2_en_attente_motif_et_retransmission_refusee():
    s, p, _ids, recus = _serveur()
    s._roe_en_attente[Camp.BLEU] = True                     # alerte ROE 2 : ordre préparé, autorisation non donnée
    d = s.signaler_expiration([Camp.BLEU])[0]
    assert d.transmission_a_expiration == "autorisation ROE 2 en attente"
    s._recevoir_ordres(Camp.BLEU, [])                       # retransmission « autorisée » arrivée trop tard
    assert MESSAGE_DELAI_EXPIRE in _erreurs(recus, Camp.BLEU)
    assert Camp.BLEU not in s.camps_ayant_transmis()


def test_08_message_neutre_sans_information_adverse():
    assert "rouge" not in MESSAGE_DELAI_EXPIRE.lower() and "bleu" not in MESSAGE_DELAI_EXPIRE.lower()
    assert "adversaire" not in MESSAGE_DELAI_EXPIRE.lower()


# ================================================================ reconnaissance
def test_09_reconnaissance_idempotente_et_journalisee_une_fois():
    s, p, _ids, recus = _serveur()
    s.signaler_expiration([Camp.BLEU])
    assert s.acquitter_expiration(Camp.BLEU) == "nouvelle"
    assert s.acquitter_expiration(Camp.BLEU) == "deja"      # double clic / double message
    rec = [e for e in p.journal.evenements if e.donnees.get("reconnaissance_expiration")]
    assert len(rec) == 1 and rec[0].camp == "blue"
    dd = _etat(recus, Camp.BLEU)["demande_decision"]
    assert dd["reconnue"] and dd["reconnue_a"] > dd["expiree_a"]


def test_10_reconnaissance_n_est_pas_une_decision():
    s, p, _ids, _ = _serveur()
    s._recevoir_ordres(Camp.ROUGE, [])
    s.signaler_expiration([Camp.BLEU, Camp.ROUGE])
    n_ordres = len(getattr(p, "ordres", {}) or {})
    s.acquitter_expiration(Camp.BLEU)
    s._traiter_message(Camp.BLEU, message_acquitter_expiration())
    assert s.camps_ayant_transmis() == {Camp.ROUGE}         # aucune transmission fabriquée pour Bleu
    assert len(getattr(p, "ordres", {}) or {}) == n_ordres  # aucun ordre fictif
    assert p.tour == 1                                       # pas de résolution automatique
    assert s.delais.est_expiree(p.tour, p.phase.value, Camp.BLEU)   # le verrou demeure


def test_11_reconnaissance_sans_expiration_sans_objet():
    s, p, _ids, recus = _serveur()
    assert s.acquitter_expiration(Camp.BLEU) == "sans_objet"
    assert not any(e.donnees.get("reconnaissance_expiration") for e in p.journal.evenements)


def test_12_cloisonnement_entre_camps():
    s, p, _ids, recus = _serveur()
    s._recevoir_ordres(Camp.ROUGE, [])
    s.signaler_expiration([Camp.BLEU, Camp.ROUGE])
    s.acquitter_expiration(Camp.BLEU)
    s.diffuser_etat()
    assert _etat(recus, Camp.ROUGE)["demande_decision"]["expiree"] is False
    assert not any("reconnue" in str(e.get("message", "")) for e in _etat(recus, Camp.ROUGE)["journal"])
    # le message d'état ne contient jamais la demande de l'autre camp
    msg = etat_percu_vers_message(p, Camp.ROUGE, 0, demande_decision=s.delais.etat_pour(p.tour, p.phase.value,
                                                                                      Camp.ROUGE))
    assert msg["demande_decision"]["id"].endswith("red")


def test_13_reconnexion_reconstruit_l_etat_sans_rejouer_ni_relancer():
    s, p, _ids, recus = _serveur()
    s.signaler_expiration([Camp.BLEU])
    s.acquitter_expiration(Camp.BLEU)
    recus[Camp.BLEU].clear()
    s._n_evt_envoyes[Camp.BLEU] = 0                         # reprise de session / F5 : état renvoyé depuis zéro
    s._envoyer_etat(Camp.BLEU)
    dd = _etat(recus, Camp.BLEU)["demande_decision"]
    assert dd["expiree"] and dd["reconnue"]                 # verrou conservé, alerte non rejouée
    s._recevoir_ordres(Camp.BLEU, [])
    assert MESSAGE_DELAI_EXPIRE in _erreurs(recus, Camp.BLEU)


# ================================================================ WEGO et Arbitre
def test_14_resolution_forcee_puis_tour_suivant_deverrouille():
    s, p, _ids, recus = _serveur()
    s._recevoir_ordres(Camp.BLEU, [])
    s.signaler_expiration([Camp.ROUGE])
    s.forcer_resolution()                                   # l'Arbitre résout avec Rouge sans ordre
    assert p.tour == 2
    dd = _etat(recus, Camp.ROUGE)["demande_decision"]
    assert dd is None or not dd["expiree"]                  # nouvelle demande : pas de verrou hérité
    s._recevoir_ordres(Camp.ROUGE, [])
    assert Camp.ROUGE in s.camps_ayant_transmis()


def test_15_expiration_hors_phase_ou_partie_terminee_ignoree():
    s, p, _ids, _ = _serveur()
    s.partie = None
    assert s.signaler_expiration([Camp.BLEU]) == []


# ================================================================ Web (logique pure, Node)
@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js absent")
def test_16_web_logique_expiration_et_texte_exact(tmp_path):
    t = WEB.read_text(encoding="utf-8")
    for texte in (TITRE, SOUS_TITRE, TEXTE_1, TEXTE_2, BOUTON):
        assert texte in t
    bloc = t[t.index("// <expiration-delai>"):t.index("// </expiration-delai>")]
    f = tmp_path / "e.js"
    f.write_text(bloc + """
const base = {tour: 3, phase: "ordres", termine: false};
const dd = (o) => Object.assign({id: "T3-ordres-blue", tour: 3, phase: "ordres", expiree: true, reconnue: false}, o);
console.log(JSON.stringify({
  aucune: etatExpiration(Object.assign({}, base, {demande_decision: null})),
  expiree: etatExpiration(Object.assign({}, base, {demande_decision: dd({})})),
  reconnue: etatExpiration(Object.assign({}, base, {demande_decision: dd({reconnue: true})})),
  ancienTour: etatExpiration(Object.assign({}, base, {tour: 4, demande_decision: dd({})})),
  fin: etatExpiration(Object.assign({}, base, {termine: true, demande_decision: dd({})})),
  statut: STATUT_VERROU }));
""", encoding="utf-8")
    r = json.loads(subprocess.run(["node", str(f)], capture_output=True, text=True, encoding="utf-8", check=True).stdout)
    assert r["aucune"] == {"verrou": False, "alerte": False, "id": None}
    assert r["expiree"] == {"verrou": True, "alerte": True, "id": "T3-ordres-blue"}
    assert r["reconnue"] == {"verrou": True, "alerte": False, "id": "T3-ordres-blue"}   # F5 : pas rejouée
    assert not r["ancienTour"]["verrou"] and not r["fin"]["verrou"]
    assert r["statut"] == STATUT_VERROU == "DÉLAI EXPIRÉ — DÉCISION NON TRANSMISE"


def test_17_web_toutes_les_actions_de_decision_gardees():
    t = WEB.read_text(encoding="utf-8")
    assert t.count("verrouExpiration()") >= 7               # transmettre, ROE 2, veille, annuler, carte, options
    assert '"/api/acquitter_expiration"' in t
    assert "localStorage.setItem(\"expir" not in t           # l'état ne vient que du serveur


# ================================================================ Qt : poste joueur et solo
@pytest.fixture
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


def test_18_overlay_qt_texte_exact_double_clic_et_redimensionnement(qapp):
    from PySide6.QtWidgets import QWidget
    from wargame.ui.overlay_alerte import FullScreenAlertOverlay
    parent = QWidget()
    parent.resize(800, 600)
    parent.show()
    ov = FullScreenAlertOverlay(parent)
    emis = []
    ov.reconnue.connect(emis.append)
    ov.afficher("T1-ordres-blue")
    assert ov.isVisible() and ov.geometry() == parent.rect()
    assert (ov.titre.text(), ov.sous_titre.text(), ov.bouton.text()) == (TITRE, SOUS_TITRE, BOUTON)
    assert ov.texte.text() == f"{TEXTE_1}\n{TEXTE_2}"
    parent.resize(1280, 900)
    qapp.processEvents()
    assert ov.geometry() == parent.rect()
    ov.bouton.click()
    ov.bouton.click()                                       # second clic ignoré
    assert emis == ["T1-ordres-blue"]
    parent.close()


def test_19_poste_qt_verrouille_les_actions_et_n_envoie_qu_une_reconnaissance(qapp):
    if not CARTE.exists():
        pytest.skip("carte absente")
    from tests.test_poste_joueur import _ClientFactice
    from wargame.ui.client_window import ClientWindow
    from wargame.ui.main_window import MainWindow
    arb = MainWindow(CARTE)
    arb.open_scenario(APP_DIR / "scenarios" / "bouclier_anp2025.json")
    p = arb.partie
    client = _ClientFactice("blue")
    client.acquittements = 0
    client.acquitter_expiration = lambda: setattr(client, "acquittements", client.acquittements + 1)
    c = ClientWindow(CARTE, "127.0.0.1", 1, "bleu", client=client)
    c.show()
    reg = GestionnaireDelais(horloge=Horloge())
    etat = lambda: etat_percu_vers_message(p, Camp.BLEU, 0, delai=(0.0, 180.0),
                                           demande_decision=reg.etat_pour(p.tour, p.phase.value, Camp.BLEU))
    c._afficher_etat(etat())
    assert c.bouton_valider.isEnabled() and not c.overlay_delai.isVisible()
    reg.expirer(p.tour, p.phase.value, [Camp.BLEU])
    c._afficher_etat(etat())
    assert c.overlay_delai.isVisible() and not c.bouton_valider.isEnabled()
    assert STATUT_VERROU in c.statut.text()
    # toutes les actions de décision sont inertes (même appelées directement)
    uu = next(x for x in etat()["unites"] if not x.get("contact") and x["camp"] == "blue")
    c._choisir_unite(uu["id"])
    avant = dict(c.ordres_en_cours)
    c._on_right(int(uu["hex_id"]), False)
    c._donner_ordre_veille(uu["id"])
    c._annuler_ordre(uu["id"])
    c._transmettre_ordres()
    assert dict(c.ordres_en_cours) == avant and client.envoyes == []
    c.overlay_delai.bouton.click()
    c.overlay_delai.bouton.click()
    assert client.acquittements == 1                        # une seule reconnaissance envoyée
    reg.reconnaitre(p.tour, p.phase.value, Camp.BLEU)
    c._afficher_etat(etat())                               # état renvoyé par l'Arbitre (ou après reconnexion)
    assert not c.overlay_delai.isVisible() and not c.bouton_valider.isEnabled()   # verrou conservé
    c.close()
    arb.close()


def test_20_solo_alerte_sans_bloquer_l_arbitre(qapp):
    if not CARTE.exists():
        pytest.skip("carte absente")
    from wargame.ui.main_window import MainWindow
    w = MainWindow(CARTE)
    w.show()
    w.open_scenario(APP_DIR / "scenarios" / "bouclier_anp2025.json")
    h = HorlogeFactice()
    w.minuteur = MinuteurDecision(30.0, horloge=h)
    w.minuteur.demarrer()
    w.ia_rouge.setChecked(True)
    h.avancer(31)
    w._tic_delai()
    w._tic_delai()
    assert w.overlay_delai.isVisible()
    assert w.overlay_delai.parent() is w._pile_vues          # couvre la zone de travail, pas la console d'arbitrage
    dep = [e for e in w.partie.journal.evenements if e.donnees.get("delai_depasse")]
    assert len(dep) == 1 and dep[0].donnees.get("expiree_a")
    w.overlay_delai.bouton.click()
    w.overlay_delai.bouton.click()
    rec = [e for e in w.partie.journal.evenements if e.donnees.get("reconnaissance_expiration")]
    assert len(rec) == 1 and not w.overlay_delai.isVisible()
    assert w.partie.tour == 1                                # aucune résolution ni décision fabriquée
    avant = (w.partie.tour, w.partie.phase)
    w._phase()                                               # l'Arbitre garde la main (avance de phase existante)
    assert (w.partie.tour, w.partie.phase) != avant and not w.overlay_delai.isVisible()
    w.close()


# ================================================================ audio : jamais de voix arabe
def test_21_aucune_voix_arabe_meme_si_un_ancien_fichier_reapparait(tmp_path, monkeypatch):
    monkeypatch.setattr(cat, "ASSETS", tmp_path)
    (tmp_path / "voix").mkdir()
    (tmp_path / "voix" / "delai_depasse.wav").write_bytes(b"RIFF")
    assert cat.chemin_voix("delai_depasse") is None or "fr" in cat.chemin_voix("delai_depasse").parts
    assert not list((APP_DIR / "wargame" / "assets" / "voix").glob("*.wav"))
