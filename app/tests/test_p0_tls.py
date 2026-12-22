"""Lot P0 — chiffrement TLS (exigence Q8) : serveur TCP, serveur HTTPS, clients, certificats, erreurs.

Toutes les connexions de test VALIDENT les certificats : aucun test ne désactive la vérification ; les cas
d'échec (autorité inconnue, nom d'hôte non couvert, client non chiffré) sont vérifiés comme des refus."""
import os
import socket
import ssl
import urllib.error
import urllib.request

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from tests.outils_p0 import ClientHttp, attendre, comptes_de_test, tls_de_test
from tests.test_partie import nouvelle
from wargame.reseau.client import ClientCommandant
from wargame.reseau.protocole import encoder
from wargame.reseau.serveur import ServeurArbitre
from wargame.reseau.tls import (FICHIER_CA, FICHIER_CA_IMPORTEE, FICHIER_CERT, FICHIER_CLE, FICHIER_CLE_CA,
                                ErreurTLS, assurer_autorite, assurer_certificat_serveur, ca_client_par_defaut,
                                contexte_client, contexte_serveur, empreinte_sha256, importer_autorite,
                                verifier_pem_autorite)

TLS_SERVEUR, TLS_CLIENT, DOSSIER = tls_de_test()


def _serveur_hello(tls=TLS_SERVEUR):
    p, _ = nouvelle(1)
    s = ServeurArbitre(p, host="127.0.0.1", port=0, tls=tls)
    return s, s.demarrer()


# ---------------------------------------------------------------- TLS obligatoire
def test_tls_obligatoire_pour_les_serveurs(tmp_path):
    from wargame.reseau.web_joueur import ServeurWebJoueur
    with pytest.raises(RuntimeError, match="TLS obligatoire"):
        ServeurArbitre(None, host="127.0.0.1", port=0).demarrer()
    g, _ = comptes_de_test(tmp_path)
    s = ServeurArbitre(None, host="127.0.0.1", port=0, comptes=g)
    with pytest.raises(RuntimeError, match="TLS obligatoire"):
        ServeurWebJoueur(s, host="127.0.0.1", port=0).demarrer()


def test_client_sans_contexte_tls_ne_tente_aucune_connexion():
    s, port = _serveur_hello()
    try:
        ok, err = ClientCommandant("127.0.0.1", port, "bleu").connecter()
        assert not ok and "certificat" in err
        assert s.nb_clients_connectes() == 0
    finally:
        s.arreter()


def test_contexte_client_verifie_toujours_chaine_et_nom():
    assert TLS_CLIENT.verify_mode == ssl.CERT_REQUIRED and TLS_CLIENT.check_hostname
    assert TLS_CLIENT.minimum_version >= ssl.TLSVersion.TLSv1_2


# ---------------------------------------------------------------- refus en cas d'échec TLS
def test_client_non_chiffre_refuse_par_le_serveur_tcp():
    s, port = _serveur_hello()
    try:
        c = socket.create_connection(("127.0.0.1", port), timeout=3)
        c.sendall(encoder({"type": "hello", "role": "bleu"}))
        c.settimeout(3)
        try:
            recu = c.recv(4096)
        except (ConnectionResetError, socket.timeout, OSError):
            recu = b""
        assert b"hello_ok" not in recu and b"perceived_state" not in recu
        c.close()
        assert s.nb_clients_connectes() == 0
    finally:
        s.arreter()


def test_autorite_inconnue_refusee(tmp_path):
    autre = contexte_serveur(["127.0.0.1"], tmp_path / "autre_ac")          # serveur d'une AUTRE autorité
    s, port = _serveur_hello(autre)
    try:
        ok, err = ClientCommandant("127.0.0.1", port, "bleu", tls=TLS_CLIENT).connecter(timeout=3)
        assert not ok and "non reconnu" in err
        assert s.nb_clients_connectes() == 0
    finally:
        s.arreter()


def test_nom_d_hote_non_couvert_refuse(tmp_path):
    # même AC de confiance, mais certificat émis pour une autre adresse : refus (vérification du nom active)
    import shutil
    d = tmp_path / "ac"
    d.mkdir()
    for f in (FICHIER_CA, FICHIER_CLE_CA):
        shutil.copy(DOSSIER / f, d / f)
    ctx = contexte_serveur(["10.9.9.9"], d)
    s, port = _serveur_hello(ctx)
    try:
        ok, err = ClientCommandant("127.0.0.1", port, "bleu", tls=TLS_CLIENT).connecter(timeout=3)
        assert not ok and "non reconnu" in err
    finally:
        s.arreter()


def test_connexion_tls_valide_et_flux_chiffre():
    s, port = _serveur_hello()
    try:
        c = ClientCommandant("127.0.0.1", port, "bleu", tls=TLS_CLIENT)
        ok, err = c.connecter(timeout=3)
        assert ok, err
        assert isinstance(c._sock, ssl.SSLSocket) and c._sock.version() in ("TLSv1.2", "TLSv1.3")
        assert attendre(lambda: c.dernier_etat is not None)
        c.fermer()
    finally:
        s.arreter()


# ---------------------------------------------------------------- HTTPS joueurs et page d'amorçage
def test_https_joueurs_valide_et_http_clair_refuse(tmp_path):
    from wargame.reseau.web_joueur import ServeurWebJoueur
    g, mdps = comptes_de_test(tmp_path)
    s = ServeurArbitre(None, host="127.0.0.1", port=0, comptes=g, tls=TLS_SERVEUR)
    s.demarrer()
    w = ServeurWebJoueur(s, carte_path=tmp_path / "x.gpkg", host="127.0.0.1", port=0, tls=TLS_SERVEUR)
    port = w.demarrer()
    try:
        code, html = ClientHttp(port).get("/")
        assert code == 200 and "Al Qarar" in html
        with pytest.raises((urllib.error.URLError, ConnectionError, OSError)):
            urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=3).read()       # HTTP en clair : échec
        autre = contexte_client(_ac_etrangere(tmp_path))               # client faisant confiance à une autre AC
        with pytest.raises(urllib.error.URLError) as exc:
            urllib.request.urlopen(f"https://127.0.0.1:{port}/", timeout=3, context=autre).read()
        assert isinstance(exc.value.reason, ssl.SSLCertVerificationError)
        assert ClientHttp(port).get("/")[0] == 200                         # le serveur reste opérationnel
    finally:
        w.arreter()
        s.arreter()


def _ac_etrangere(tmp_path):
    return assurer_autorite(tmp_path / "etrangere")


def test_page_d_amorcage_ne_sert_que_l_ac_publique():
    from wargame.reseau.web_joueur import ServeurAmorce
    a = ServeurAmorce(DOSSIER / FICHIER_CA, "https://127.0.0.1:8443", host="127.0.0.1", port=0)
    port = a.demarrer()
    try:
        page = urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=3).read().decode("utf-8")
        assert empreinte_sha256(DOSSIER / FICHIER_CA) in page and "ne forcez pas" in page
        ca = urllib.request.urlopen(f"http://127.0.0.1:{port}/ca.crt", timeout=3).read()
        assert ca == (DOSSIER / FICHIER_CA).read_bytes() and b"PRIVATE KEY" not in ca
        for chemin in ("/ca.key", "/serveur.key", "/api/poll", "/../config/comptes.json", "/serveur.crt"):
            with pytest.raises(urllib.error.HTTPError) as exc:
                urllib.request.urlopen(f"http://127.0.0.1:{port}{chemin}", timeout=3)
            assert exc.value.code == 404
    finally:
        a.arreter()


# ---------------------------------------------------------------- certificats
def test_certificat_serveur_renouvele_si_adresse_change_et_ac_stable(tmp_path):
    cert1, _ = assurer_certificat_serveur(["127.0.0.1"], tmp_path)
    ac = (tmp_path / FICHIER_CA).read_bytes()
    contenu1 = cert1.read_bytes()
    assurer_certificat_serveur(["127.0.0.1"], tmp_path)
    assert cert1.read_bytes() == contenu1                                 # inchangé si toujours valide
    assurer_certificat_serveur(["127.0.0.1", "192.168.50.7"], tmp_path)
    assert cert1.read_bytes() != contenu1                                 # nouvelle adresse : régénéré
    assert (tmp_path / FICHIER_CA).read_bytes() == ac                     # l'AC ne change pas
    assert (tmp_path / FICHIER_CLE).exists()


def test_autorite_incomplete_jamais_regeneree_silencieusement(tmp_path):
    assurer_autorite(tmp_path)
    (tmp_path / FICHIER_CLE_CA).unlink()
    with pytest.raises(ErreurTLS):
        assurer_autorite(tmp_path)


def test_import_d_ac_refuse_un_certificat_non_ac_et_privilegie_l_ac_importee(tmp_path):
    with pytest.raises(ErreurTLS):
        verifier_pem_autorite((DOSSIER / FICHIER_CERT).read_bytes().split(b"-----END CERTIFICATE-----")[0]
                              + b"-----END CERTIFICATE-----\n")
    with pytest.raises(ErreurTLS):
        verifier_pem_autorite(b"pas un certificat")
    importer_autorite((DOSSIER / FICHIER_CA).read_bytes(), tmp_path)
    assert ca_client_par_defaut(tmp_path) == tmp_path / FICHIER_CA_IMPORTEE


# ---------------------------------------------------------------- page de connexion (client Qt)
def test_login_joueur_sans_certificat_ne_se_connecte_pas(tmp_path):
    from PySide6.QtWidgets import QApplication
    from wargame.ui.login_dialog import LoginDialog
    QApplication.instance() or QApplication([])
    g, mdps = comptes_de_test(tmp_path)
    dlg = LoginDialog(comptes=g, dossier_tls=tmp_path / "tls_vide")
    dlg.cb_arbitres.setEditText("127.0.0.1:1")
    dlg.ed_user.setText("joueur1")
    dlg.ed_pass.setText(mdps["joueur1"])
    dlg._valider()
    assert dlg.client_connecte is None and "non importé" in dlg.lbl_err.text()
    dlg.close()


def test_login_import_du_certificat_soumis_a_la_verification_d_empreinte(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication
    from wargame.ui.login_dialog import LoginDialog
    QApplication.instance() or QApplication([])
    g, _ = comptes_de_test(tmp_path)
    dossier = tmp_path / "tls_joueur"
    dlg = LoginDialog(comptes=g, dossier_tls=dossier)
    dlg.cb_arbitres.setEditText("127.0.0.1:8765")
    pem = (DOSSIER / FICHIER_CA).read_bytes()
    vues = []
    monkeypatch.setattr(dlg, "_telecharger_ca", lambda host: pem)
    monkeypatch.setattr(dlg, "_confirmer_empreinte", lambda e: vues.append(e) or False)    # l'utilisateur refuse
    assert not dlg.importer_certificat() and not (dossier / FICHIER_CA_IMPORTEE).exists()
    assert vues == [empreinte_sha256(DOSSIER / FICHIER_CA)]
    monkeypatch.setattr(dlg, "_confirmer_empreinte", lambda e: True)
    assert dlg.importer_certificat() and (dossier / FICHIER_CA_IMPORTEE).read_bytes() == pem
    dlg.close()


def test_login_joueur_bout_en_bout_en_tls(tmp_path, monkeypatch):
    """Page de connexion -> certificat importé et vérifié -> authentification TLS auprès d'un Arbitre lobby."""
    import shutil
    from PySide6.QtWidgets import QApplication
    from wargame.ui.login_dialog import LoginDialog
    QApplication.instance() or QApplication([])
    g, mdps = comptes_de_test(tmp_path)
    s = ServeurArbitre(None, host="127.0.0.1", port=0, comptes=g, tls=TLS_SERVEUR)
    port = s.demarrer()
    dossier = tmp_path / "tls_joueur"
    dossier.mkdir()
    shutil.copy(DOSSIER / FICHIER_CA, dossier / FICHIER_CA_IMPORTEE)
    try:
        dlg = LoginDialog(comptes=g, dossier_tls=dossier)
        dlg.cb_arbitres.setEditText(f"127.0.0.1:{port}")
        dlg.ed_user.setText("joueur1")
        dlg.ed_pass.setText(mdps["joueur1"])
        dlg._valider()
        assert dlg.resultat_role == "joueur" and dlg.client_connecte is not None
        assert isinstance(dlg.client_connecte._sock, ssl.SSLSocket)
        assert attendre(lambda: len(s.lobby_clients()) == 1)
        dlg.client_connecte.fermer()
        dlg.close()
    finally:
        s.arreter()


def test_dossier_des_cles_tls_jamais_versionne():
    """Les clés privées (config/tls) sont ignorées par git : elles ne peuvent pas être commitées par erreur."""
    import subprocess
    from wargame.config import APP_DIR
    for f in ("ca.key", "serveur.key", "ca.crt"):
        r = subprocess.run(["git", "check-ignore", "-q", str(APP_DIR / "config" / "tls" / f)], cwd=APP_DIR)
        assert r.returncode == 0, f
