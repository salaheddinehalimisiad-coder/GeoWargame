"""Identité Al Qarar, annonces vocales (françaises uniquement) et découverte réseau de l'Arbitre."""
import json
import socket
import threading
import time

from wargame.config import LOGO_ICO, LOGO_PNG, NOM_SYSTEME
from wargame.moteur.journal import TypeEvt
from wargame.ui import catalogue_sonore as cat
from wargame.ui.audio import PRIORITES_VOIX, annonce_pour, meilleure_annonce
from tests.outils_p0 import connexion_tls_brute, tls_de_test

TLS_SERVEUR, TLS_CLIENT, _ = tls_de_test()


def test_identite_et_logo():
    assert NOM_SYSTEME == "Al Qarar"
    assert LOGO_PNG.exists() and LOGO_ICO.exists()


def test_toutes_les_annonces_sont_francaises():
    for cle in PRIORITES_VOIX:                            # chaque événement a une annonce française au catalogue
        a = cat.ANNONCES_FR[cat.nom_fichier_voix(cle)]
        assert a.langue == "fr-FR" and a.texte, cle
        f = cat.chemin_voix(cle)
        if f is not None:                                 # fichier présent (les synthèses ne sont pas versionnées)
            assert f.parent in (cat.VOIX_HUMAINES, cat.VOIX_PROVISOIRES) and f.stat().st_size > 20_000, cle


def test_aucune_voix_arabe_ne_peut_etre_chargee():
    dossier_ancien = cat.ASSETS / "voix"
    assert not list(dossier_ancien.glob("*.wav"))         # les 15 anciennes voix arabes sont retirées
    assert not hasattr(cat, "VOIX_HISTORIQUES")
    for cle in PRIORITES_VOIX + list(cat.ANNONCES_FR):    # aucun repli possible hors des dossiers français
        f = cat.chemin_voix(cle)
        assert f is None or f.parent in (cat.VOIX_HUMAINES, cat.VOIX_PROVISOIRES), cle
        assert cat.origine_voix(cle) in ("humain", "provisoire (synthèse)", "absent")


def test_annonces_par_evenement():
    O, P, S, D, E = (TypeEvt.ORDRE.value, TypeEvt.PERTE.value, TypeEvt.SYSTEME.value,
                     TypeEvt.DETECTION.value, TypeEvt.ENGAGEMENT.value)
    assert annonce_pour(O, "blue", "T-90 : mouvement vers 12", {}, "blue") == "ordre_mouvement"
    assert annonce_pour(O, "blue", "T-90 : attaque vers 12", {}, "blue") == "ordre_attaque"
    assert annonce_pour(O, "red", "T-72 : attaque vers 12", {}, "blue") is None        # pas la radio adverse
    assert annonce_pour(P, "blue", "T-90 est détruite", {}, "blue") == "perte_amie"
    assert annonce_pour(P, "red", "T-72 est détruite", {}, "blue") == "cible_detruite"
    assert annonce_pour(D, "blue", "Contact : unité adverse près de 4", {}, "blue") == "contact"
    assert annonce_pour(D, "blue", "Contact précisé", {"persistant": True}, "blue") is None
    assert annonce_pour(E, "blue", "x attaque y", {}, "blue") == "engagement"
    assert annonce_pour(S, "blue", "SIAD/ROE : ordre de tir refusé — ...", {"roe": "RESTRICTION_ROE_1"}, "blue") == "roe_refus"
    assert annonce_pour(S, "blue", "SIAD/ROE : ordre de tir refusé — ...", {"roe": "ALERTE_LAD"}, "blue") == "roe_alerte"
    assert annonce_pour(S, None, "Tour 3 (J+0 07h00)", {}, "blue") == "nouveau_tour"
    assert meilleure_annonce(["nouveau_tour", "contact", "perte_amie"]) == "perte_amie"
    assert meilleure_annonce([]) is None


def test_balise_et_decouverte():
    from wargame.reseau.decouverte import Balise, chercher_arbitres
    port = 18766
    b = Balise(8765, lambda: {"scenario": "Test", "places": {"bleu": True, "rouge": False}}, periode=0.2,
               port_balise=port)
    assert json.loads(b.message())["service"] == "al-qarar"
    # simulation du broadcast par un envoi local direct (le broadcast réel dépend de la carte réseau)
    res = {}

    def ecouter():
        res["t"] = chercher_arbitres(1.5, port_balise=port)
    th = threading.Thread(target=ecouter); th.start(); time.sleep(0.3)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    for _ in range(3):
        s.sendto(b.message(), ("127.0.0.1", port)); time.sleep(0.1)
    s.sendto(b"pas du json", ("127.0.0.1", port))
    s.close(); th.join()
    assert len(res["t"]) == 1
    a = res["t"][0]
    assert a["port"] == 8765 and a["scenario"] == "Test" and a["places"] == {"bleu": True, "rouge": False}


def test_places_libres():
    from tests.test_partie import nouvelle
    from wargame.reseau.serveur import ServeurArbitre
    p, _ = nouvelle()
    s = ServeurArbitre(p, "127.0.0.1", 0, tls=TLS_SERVEUR)
    port = s.demarrer()
    try:
        assert s.places_libres() == {"bleu": True, "rouge": True}
        c = connexion_tls_brute(port)
        c.sendall(b'{"type":"hello","role":"bleu"}\n')
        time.sleep(0.4)
        assert s.places_libres() == {"bleu": False, "rouge": True}
        c.close()
    finally:
        s.arreter()


def test_rapport_rex_insigne_et_logo(tmp_path):
    from tests.test_partie import nouvelle
    from wargame.config import INSIGNE_ANP
    from wargame.moteur.rapport_rex import generer_rapport_rex
    assert INSIGNE_ANP.exists()
    p, _ = nouvelle()
    html = generer_rapport_rex(p, tmp_path / "rex.html", "Test").read_text(encoding="utf-8")
    entete = html[html.index("<header>"):html.index("</header>")]
    assert entete.count('src="data:image/png;base64,') == 2
