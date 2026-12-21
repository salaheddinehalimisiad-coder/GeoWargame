"""Poste joueur restructuré (Qt) et objectif transmis par le protocole :
- briefing par camp : mission au seul camp destinataire, objectifs de ce camp, rien d'autre (ni état de contrôle,
  ni sources, ni information adverse) ; compatibilité si l'Arbitre n'a pas de briefing ;
- fenêtre joueur : affichage d'un état réel contenant des pistes (ancien plantage), camp identifié, objectifs
  visibles, ordres du tour avec statuts, annulation avant transmission, transmission sans ambiguïté.
Tests automatisés hors écran : ils ne remplacent pas une validation humaine de l'interface."""
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from wargame.config import APP_DIR, OUTPUT_DIR
from wargame.moteur.partie import Ordre
from wargame.moteur.unites import Camp
from wargame.moteur.visibilite import Contact
from wargame.reseau.protocole import etat_percu_vers_message

CARTE = OUTPUT_DIR / "carte_wargame.gpkg"
SCENARIO = APP_DIR / "scenarios" / "bouclier_anp2025.json"


@pytest.fixture(scope="module")
def arbitre():
    if not CARTE.exists():
        pytest.skip("carte absente")
    from wargame.ui.main_window import MainWindow
    QApplication.instance() or QApplication([])
    w = MainWindow(CARTE)
    w.open_scenario(SCENARIO)
    yield w
    w.close()


# ================================================================ protocole : briefing par camp
def test_briefing_mission_et_objectifs_du_seul_camp_destinataire(arbitre):
    p = arbitre.partie
    bleu = etat_percu_vers_message(p, Camp.BLEU, 0)["briefing"]
    rouge = etat_percu_vers_message(p, Camp.ROUGE, 0)["briefing"]
    assert bleu["mission"] and [o["hex"] for o in bleu["objectifs"]] == [2802]
    assert rouge["mission"] == "" and rouge["objectifs"] == []          # objectif « camp: blue » non diffusé
    for b in (bleu, rouge):
        assert set(b) == {"mission", "scenario", "objectifs"}
        for o in b["objectifs"]:
            assert set(o) == {"hex", "valeur", "description", "tours_requis"}   # ni source, ni état de contrôle


def test_briefing_ne_revele_rien_de_l_adversaire(arbitre):
    p = arbitre.partie
    texte = json.dumps(etat_percu_vers_message(p, Camp.ROUGE, 0)["briefing"], ensure_ascii=False)
    for u in p.unites.values():
        if u.camp == Camp.BLEU:
            assert u.nom not in texte and u.id not in texte


def test_objectif_sans_camp_commun_aux_deux_camps(tmp_path):
    from wargame.scenario import Scenario
    from wargame.ui.main_window import briefings_par_camp
    d = json.loads(SCENARIO.read_text(encoding="utf-8"))
    d["objectives"] = [dict(d["objectives"][0]), {"hexId": 1234, "value": 5, "description": "Col commun"}]
    f = tmp_path / "sc.json"
    f.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    b = briefings_par_camp(f, Scenario.load(f))
    assert {o["hex"] for o in b["blue"]["objectifs"]} == {2802, 1234}
    assert {o["hex"] for o in b["red"]["objectifs"]} == {1234}


def test_briefing_absent_compatible(arbitre):
    from tests.test_partie import nouvelle
    p, _ = nouvelle()                                    # partie sans briefing (ancien Arbitre / tests)
    assert etat_percu_vers_message(p, Camp.BLEU, 0)["briefing"] == {"mission": "", "scenario": "", "objectifs": []}


# ================================================================ fenêtre joueur
class _ClientFactice:
    """Client réseau minimal : la fenêtre n'utilise que ces attributs ; les ordres « envoyés » sont mémorisés."""
    connecte = True
    jeton = None
    dernier_etat = None

    def __init__(self, camp):
        self.camp = camp
        self.envoyes = []
        self.sur_etat = self.sur_message = self.sur_deconnexion = None

    def envoyer_ordres(self, ordres):
        self.envoyes.append(list(ordres))

    def fermer(self):
        self.connecte = False


@pytest.fixture
def poste(arbitre):
    from wargame.ui.client_window import ClientWindow
    p = arbitre.partie
    client = _ClientFactice("blue")
    w = ClientWindow(CARTE, "127.0.0.1", 1, "bleu", client=client)
    # une piste sur une unité rouge : l'affichage d'un état avec contacts plantait le poste (attribut manquant)
    rouge = next(u for u in p.unites.values() if u.camp == Camp.ROUGE)
    p.percu[Camp.BLEU].contacts[rouge.id] = Contact(rouge.id, rouge.hex_id, p.tour, 1, confiance=40.0)
    msg = etat_percu_vers_message(p, Camp.BLEU, 0, delai=(120.0, 180.0))
    w._afficher_etat(msg)
    yield w, client, p, msg
    p.percu[Camp.BLEU].contacts.pop(rouge.id, None)
    w.close()


def _mes_unites(msg, n):
    return [u for u in msg["unites"] if not u.get("contact") and u["camp"] == "blue"][:n]


def test_poste_identifie_camp_phase_chrono_roe(poste):
    w, _c, _p, _msg = poste
    assert "CAMP BLEU" in w.camp_lbl.text()
    assert "PHASE D'ORDRES" in w.statut.text()
    assert not w.delai.isHidden() and "⏳" in w.delai.text()
    assert not w.roe.isHidden() and "ROE" in w.roe.text()
    assert w.bouton_valider.isEnabled()


def test_poste_affiche_pistes_et_objectifs(poste):
    w, _c, _p, msg = poste
    assert w.contacts_panneau.table.rowCount() == len([u for u in msg["unites"] if u.get("contact")]) >= 1
    textes = " ".join(lbl.text() for lbl in w.mission_panneau.findChildren(type(w.camp_lbl)))
    assert "Conserver Maghnia" in textes and "cellule 2802" in textes


def test_ordres_statuts_annulation_et_transmission(poste):
    w, client, _p, msg = poste
    a, b = _mes_unites(msg, 2)
    w.ordres_en_cours[a["id"]] = Ordre(a["id"], "veille", None)
    w._marquer_pret(a["id"])
    w.ordres_en_cours[b["id"]] = Ordre(b["id"], "veille", None)
    w._marquer_pret(b["id"])
    assert w.ordres_panneau.table.rowCount() == 2 and "2 prêts" in w.resume_ordres.text()
    w._annuler_ordre(a["id"])                                           # annulation avant transmission
    assert list(w.ordres_en_cours) == [b["id"]] and "1 prêt" in w.resume_ordres.text()
    w._transmettre_ordres()
    assert client.envoyes and [o.unite_id for o in client.envoyes[-1]] == [b["id"]]
    assert w._statuts_ordres[b["id"]] == "transmis" and not w.bouton_valider.isEnabled()
    assert "transmis" in w.statut.text()
    w._annuler_ordre(b["id"])                                           # plus d'annulation après transmission
    assert b["id"] in w.ordres_en_cours
    w._traiter_message({"type": "orders_ack"})
    assert w._statuts_ordres[b["id"]] == "accepte" and "1 accepté" in w.resume_ordres.text()


def test_ordre_refuse_affiche_avec_message_neutre(poste):
    w, _c, _p, msg = poste
    (a,) = _mes_unites(msg, 1)
    w.ordres_en_cours[a["id"]] = Ordre(a["id"], "attaque", 1)
    w._marquer_pret(a["id"])
    w._transmettre_ordres()
    w._traiter_message({"type": "ordres_refuses", "en_attente": False,
                        "refus": [{"unite_id": a["id"], "cible_hex": 1, "statut": "RESTRICTION_ROE_1",
                                   "message": "Violation ROE 1", "requiert_autorisation": False}]})
    assert a["id"] not in w.ordres_en_cours
    assert "1 refusé" in w.resume_ordres.text() and "Violation ROE 1" in w.ordres_panneau.detail.text()


def test_tir_sans_piste_non_prepare(poste):
    w, _c, _p, msg = poste
    (a,) = _mes_unites(msg, 1)
    w._choisir_unite(a["id"])
    occupees = {u["hex_id"] for u in msg["unites"]}
    vide = next(h for h in w.graphe.cells if h not in occupees)
    w._on_right(int(vide), True)
    assert a["id"] not in w.ordres_en_cours
