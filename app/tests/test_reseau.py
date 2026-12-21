"""Architecture réseau (SyncBus) : connexion client-serveur, échange JSON des ordres, filtrage
de l'état perçu par le brouillard de guerre, anti-triche côté serveur, résolution WEGO."""
import time

from tests.test_partie import nouvelle
from wargame.moteur.partie import Ordre
from wargame.reseau.client import ClientCommandant
from wargame.reseau.serveur import ServeurArbitre
from wargame.sig.hexgrid import Axial
from tests.outils_p0 import tls_de_test

TLS_SERVEUR, TLS_CLIENT, _ = tls_de_test()


def _attendre(condition, timeout=2.0, pas=0.02):
    fin = time.time() + timeout
    while time.time() < fin:
        if condition():
            return True
        time.sleep(pas)
    return condition()


def _serveur(graine=1):
    partie, ids = nouvelle(graine)
    s = ServeurArbitre(partie, host="127.0.0.1", port=0, tls=TLS_SERVEUR)
    port = s.demarrer()
    return s, partie, ids, port


def test_connexion_hello_ok_attribue_le_camp():
    s, partie, ids, port = _serveur()
    try:
        c = ClientCommandant("127.0.0.1", port, "bleu", tls=TLS_CLIENT)
        ok, erreur = c.connecter()
        assert ok, erreur
        assert c.camp == "blue"
        assert c.tour_max == partie.tour_max
        c.fermer()
    finally:
        s.arreter()


def test_role_deja_connecte_est_refuse():
    s, partie, ids, port = _serveur()
    try:
        c1 = ClientCommandant("127.0.0.1", port, "bleu", tls=TLS_CLIENT)
        assert c1.connecter()[0]
        c2 = ClientCommandant("127.0.0.1", port, "bleu", tls=TLS_CLIENT)
        ok, erreur = c2.connecter()
        assert not ok and "blue" in erreur
        c1.fermer()
    finally:
        s.arreter()


def test_echange_json_des_ordres():
    s, partie, ids, port = _serveur()
    try:
        c = ClientCommandant("127.0.0.1", port, "bleu", tls=TLS_CLIENT)
        assert c.connecter()[0]
        c.envoyer_ordres([Ordre("b1", "mouvement", ids[Axial(1, 0)])])
        assert _attendre(lambda: "b1" in partie.ordres)
        assert partie.ordres["b1"].cible_hex == ids[Axial(1, 0)]
        c.fermer()
    finally:
        s.arreter()


def test_filtrage_etat_percu_cache_l_ennemi_non_detecte():
    s, partie, ids, port = _serveur()
    try:
        c = ClientCommandant("127.0.0.1", port, "bleu", tls=TLS_CLIENT)
        assert c.connecter()[0]
        assert _attendre(lambda: c.dernier_etat is not None)
        ids_vus = {u["id"] for u in c.dernier_etat["unites"]}
        assert ids_vus == {"b1"}                      # r1 est hors de portée de détection : jamais transmis
        assert c.dernier_etat["contacts"] == []
        c.fermer()
    finally:
        s.arreter()


def test_anticheat_un_camp_ne_peut_pas_ordonner_les_unites_adverses():
    s, partie, ids, port = _serveur()
    try:
        c = ClientCommandant("127.0.0.1", port, "bleu", tls=TLS_CLIENT)
        assert c.connecter()[0]
        c.envoyer_ordres([Ordre("r1", "mouvement", ids[Axial(4, 0)])])   # r1 appartient au camp Rouge
        time.sleep(0.2)
        assert "r1" not in partie.ordres
        c.fermer()
    finally:
        s.arreter()


def test_resolution_wego_quand_les_deux_camps_ont_transmis():
    s, partie, ids, port = _serveur()
    try:
        bleu = ClientCommandant("127.0.0.1", port, "bleu", tls=TLS_CLIENT)
        rouge = ClientCommandant("127.0.0.1", port, "rouge", tls=TLS_CLIENT)
        assert bleu.connecter()[0]
        assert rouge.connecter()[0]
        bleu.envoyer_ordres([])
        assert partie.tour == 1
        rouge.envoyer_ordres([])
        assert _attendre(lambda: partie.tour == 2)
        assert _attendre(lambda: bleu.dernier_etat is not None and bleu.dernier_etat["tour"] == 2)
        assert _attendre(lambda: rouge.dernier_etat is not None and rouge.dernier_etat["tour"] == 2)
        bleu.fermer()
        rouge.fermer()
    finally:
        s.arreter()
