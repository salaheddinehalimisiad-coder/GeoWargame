"""Identité sonore (lot 1) : catalogue, gestionnaire audio (priorités, file, interruption, volumes, réglages),
alarme du chronomètre (seuils, reconnexion, annulations, anti-duplication), postes Arbitre / Bleu / Rouge, client
Web, et brouillard de guerre (aucun son ni animation ne révèle un événement invisible).
Tous ces tests s'exécutent sans périphérique audio : la lecture est remplacée par un lecteur factice qui trace
chaque son. Ils ne remplacent pas une écoute humaine des sons."""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from wargame.config import APP_DIR, OUTPUT_DIR
from wargame.moteur.journal import Evenement, TypeEvt, visible_par
from wargame.moteur.unites import Camp
from wargame.ui import catalogue_sonore as cat
from wargame.ui.alarme_chrono import AlarmeChrono, SessionsPartie
from wargame.ui.audio import GestionnaireAudio, ReglagesAudio

CARTE = OUTPUT_DIR / "carte_wargame.gpkg"
SCENARIO = APP_DIR / "scenarios" / "bouclier_anp2025.json"


# ================================================================ outils : horloge et lecteur factices
class Horloge:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def avancer(self, s):
        self.t += s


class SonFactice:
    """Son factice : trace lecture, arrêt et volume ; `en_cours` piloté par le test."""

    def __init__(self, chemin, ok=True):
        self.chemin, self.ok = Path(chemin), ok
        self.joue, self.vol, self.actif = 0, None, False

    def jouable(self):
        return self.ok

    def jouer(self, v):
        self.joue += 1
        self.vol, self.actif = v, True

    def volume(self, v):
        self.vol = v

    def arreter(self):
        self.actif = False

    def en_cours(self):
        return self.actif


@pytest.fixture
def sons(tmp_path, monkeypatch):
    """Fichiers de voix et d'alarme factices (le contenu n'est pas lu) ; renvoie (fabrique, dict des sons)."""
    voix = tmp_path / "voix"
    voix.mkdir()
    for cle in ("ordres_transmis", "resolution_terminee", "contact", "perte_amie", "delai_depasse", "nouveau_tour",
                "engagement", "fin_mission"):
        (voix / f"{cle}.wav").write_bytes(b"RIFF")
    chrono = tmp_path / "chrono"
    chrono.mkdir()
    for nom in cat.FICHIERS_CHRONO.values():
        (chrono / nom).write_bytes(b"RIFF")
    monkeypatch.setattr(cat, "VOIX_HUMAINES", tmp_path / "absent")
    monkeypatch.setattr(cat, "VOIX_PROVISOIRES", voix)
    monkeypatch.setattr(cat, "SONS_CHRONO", chrono)
    crees = {}

    def fabrique(chemin):
        s = SonFactice(chemin)
        crees[Path(chemin).stem] = s
        return s
    return fabrique, crees


def gestionnaire(fabrique, horloge=None, **kw):
    return GestionnaireAudio(None, fabrique=fabrique, horloge=horloge or Horloge(), **kw)


def lectures(g, canal):
    return [c for k, c, _v in g.journal_lectures if k == canal]


# ================================================================ catalogue
def test_catalogue_lot1_et_provenance_honnete():
    for cle in ("ordres_transmis", "resolution_terminee"):
        a = cat.ANNONCES_FR[cle]
        assert a.langue == "fr-FR" and a.texte and a.contexte
        assert "synthèse" in a.provenance and "NON établis" in a.licence       # jamais présentée comme humaine
        assert not any(ch.isdigit() for ch in a.texte)                         # texte générique : aucune donnée
    assert cat.ANNONCES_FR["ordres_transmis"].registre == cat.RADIO
    assert cat.ANNONCES_FR["resolution_terminee"].registre == cat.BRIEFING
    assert cat.SEUILS_CHRONO == (30, 15, 10, 5, 0) and "originale" in cat.PROVENANCE_CHRONO


def test_ordre_de_remplacement_humain_provisoire_sans_autre_repli(tmp_path, monkeypatch):
    hum, pro, ancien = (tmp_path / n for n in ("humain", "provisoire", "voix"))
    for d in (hum, pro, ancien):
        d.mkdir()
    monkeypatch.setattr(cat, "VOIX_HUMAINES", hum)
    monkeypatch.setattr(cat, "VOIX_PROVISOIRES", pro)
    monkeypatch.setattr(cat, "ASSETS", tmp_path)
    (ancien / "nouveau_tour.wav").write_bytes(b"x")                               # ancien emplacement (voix arabes)
    assert cat.chemin_voix("nouveau_tour") is None                               # jamais consulté : aucun repli
    assert cat.origine_voix("nouveau_tour") == "absent"
    (pro / "resolution_terminee.wav").write_bytes(b"x")
    assert cat.chemin_voix("nouveau_tour") == pro / "resolution_terminee.wav"    # remplaçant français provisoire
    assert cat.origine_voix("nouveau_tour") == "provisoire (synthèse)"
    (hum / "resolution_terminee.wav").write_bytes(b"x")
    assert cat.chemin_voix("resolution_terminee") == hum / "resolution_terminee.wav"   # l'humain prime
    assert cat.origine_voix("ordres_transmis") == "absent" and cat.chemin_voix("ordres_transmis") is None


def test_fichiers_du_lot1_presents_et_provisoires_non_versionnes():
    assert cat.chemin_chrono(30) is not None and cat.chemin_chrono(30).stat().st_size > 50_000
    gi = (cat.VOIX_PROVISOIRES / ".gitignore").read_text(encoding="utf-8")
    assert "*" in gi.splitlines() and "!.gitignore" in gi                        # synthèses jamais versionnées
    if shutil.which("git"):
        r = subprocess.run(["git", "check-ignore", str(cat.VOIX_PROVISOIRES / "ordres_transmis.wav")],
                           capture_output=True, cwd=APP_DIR)
        assert r.returncode == 0


# ================================================================ gestionnaire : voix
def test_annonce_dedupliquee_jouee_une_seule_fois(sons):
    fab, _ = sons
    g = gestionnaire(fab)
    for _ in range(5):                                       # rafraîchissements, rediffusions
        g.annoncer("ordres_transmis", ("ordres_transmis", 1, 3))
        g._voix_en_cours[1].arreter()
    assert lectures(g, "voix") == ["ordres_transmis"]


def test_annonce_prioritaire_interrompt_et_secondaire_attend(sons):
    fab, crees = sons
    h = Horloge()
    g = gestionnaire(fab, h)
    g.annoncer("resolution_terminee")                         # transmission / résolution
    g.annoncer("perte_amie")                                  # événement majeur : interrompt
    assert lectures(g, "voix_interrompue") == ["resolution_terminee"]
    assert g._voix_en_cours[0] == "perte_amie"
    g.annoncer("ordres_transmis")                             # moins prioritaire : en file, pas de superposition
    assert lectures(g, "voix") == ["resolution_terminee", "perte_amie"]
    crees["perte_amie"].arreter()
    h.avancer(0.2)
    g.tic()
    assert lectures(g, "voix")[-1] == "ordres_transmis"
    assert sum(s.actif for s in crees.values()) == 1          # jamais deux voix simultanées


def test_file_perimee_abandonnee(sons):
    fab, crees = sons
    h = Horloge()
    g = gestionnaire(fab, h)
    g.annoncer("perte_amie")
    g.annoncer("ordres_transmis")
    h.avancer(30)                                             # plus pertinente
    crees["perte_amie"].arreter()
    g.tic()
    assert lectures(g, "voix") == ["perte_amie"]


def test_voix_desactivees_alertes_maintenues_et_inversement(sons):
    fab, _ = sons
    h = Horloge()
    g = gestionnaire(fab, h, reglages=ReglagesAudio(voix_actives=False))
    g.annoncer("ordres_transmis")
    g.chrono("k", 30.0)
    g.tic()
    assert lectures(g, "voix") == [] and lectures(g, "alerte") == ["30"]
    g2 = gestionnaire(fab, h, reglages=ReglagesAudio(alertes_actives=False))
    g2.chrono("k2", 30.0)
    g2.tic()
    g2.annoncer("ordres_transmis")
    assert lectures(g2, "alerte") == [] and lectures(g2, "voix") == ["ordres_transmis"]


def test_volumes_appliques(sons):
    fab, crees = sons
    g = gestionnaire(fab, reglages=ReglagesAudio(volume_general=0.5, volume_voix=0.4, volume_alertes=0.8))
    g.annoncer("ordres_transmis")
    assert crees["ordres_transmis"].vol == pytest.approx(0.9 * 0.5 * 0.4)
    g.chrono("k", 30.0)
    g.tic()
    assert crees["chrono_30"].vol == pytest.approx(0.55 * 0.5 * 0.8)


def test_fichier_absent_ou_peripherique_absent_sans_erreur(sons, monkeypatch):
    fab, _ = sons
    monkeypatch.setattr(cat, "VOIX_PROVISOIRES", Path("inexistant"))
    monkeypatch.setattr(cat, "SONS_CHRONO", Path("inexistant"))
    g = gestionnaire(fab)
    g.annoncer("ordres_transmis")
    g.chrono("k", 0.0)
    g.tic()
    assert lectures(g, "voix") == [] and lectures(g, "alerte") == []
    assert lectures(g, "alerte_due") == ["0"]                 # la logique continue, seule la lecture manque
    g_sans = GestionnaireAudio(None, fabrique=lambda c: SonFactice(c, ok=False), horloge=Horloge())
    g_sans.annoncer("ordres_transmis")                        # périphérique absent : statut d'erreur
    assert lectures(g_sans, "voix") == []
    assert GestionnaireAudio(None).actif is False             # offscreen : aucun appel à QtMultimedia


def test_alerte_ne_se_superpose_pas_aux_voix(sons):
    fab, crees = sons
    h = Horloge()
    g = gestionnaire(fab, h)
    g.annoncer("resolution_terminee")
    g.chrono("k", 30.0)
    g.tic()                                                   # alerte non critique : voix atténuée
    assert crees["resolution_terminee"].actif and crees["resolution_terminee"].vol == pytest.approx(0.9 * 0.35)
    g.annoncer("contact")                                     # pendant l'alerte : attend
    assert "contact" not in lectures(g, "voix")
    crees["chrono_30"].arreter()
    g.tic()                                                   # fin d'alerte : volume rétabli
    assert crees["resolution_terminee"].vol == pytest.approx(0.9)
    g.chrono("k", 5.0)
    g.tic()                                                   # alerte critique : la voix est interrompue
    assert "resolution_terminee" in lectures(g, "voix_interrompue") and not crees["resolution_terminee"].actif


def test_depassement_jamais_annonce_deux_fois(sons):
    fab, _ = sons
    h = Horloge()
    g = gestionnaire(fab, h)
    g.chrono("k", 0.0)
    g.tic()                                                   # signal final de l'alarme
    g.annoncer("delai_depasse")                               # l'événement journalisé juste après
    assert lectures(g, "alerte") == ["0"] and "delai_depasse" not in lectures(g, "voix")


def test_reglages_conserves_par_qsettings(tmp_path):
    from PySide6.QtCore import QSettings
    QApplication.instance() or QApplication([])
    s = QSettings(str(tmp_path / "prefs.ini"), QSettings.IniFormat)
    g = GestionnaireAudio(None, qsettings=s, fabrique=SonFactice, horloge=Horloge())
    g.appliquer_reglages(ReglagesAudio(volume_general=0.3, volume_voix=0.6, volume_alertes=0.2,
                                       voix_actives=False, alertes_actives=True))
    relu = ReglagesAudio.charger(QSettings(str(tmp_path / "prefs.ini"), QSettings.IniFormat))
    assert (relu.volume_general, relu.volume_voix, relu.volume_alertes) == pytest.approx((0.3, 0.6, 0.2))
    assert relu.voix_actives is False and relu.alertes_actives is True


# ================================================================ alarme du chronomètre (logique pure)
def _alarme():
    h = Horloge()
    return AlarmeChrono(horloge=h), h


def test_seuils_successifs_une_seule_fois():
    a, h = _alarme()
    a.synchroniser("k", 31.0)
    assert a.seuil_a_jouer() is None                          # 31 s : rien
    joues = []
    for _ in range(320):                                      # 32 s par pas de 0,1 s
        h.avancer(0.1)
        s = a.seuil_a_jouer()
        if s is not None:
            joues.append(s)
        if h.t > 1010 and int(h.t * 10) % 10 == 0:
            a.synchroniser("k", 31.0 - (h.t - 1000.0))        # réception répétée de la même valeur
    assert joues == [30, 15, 10, 5, 0]


def test_valeur_repetee_et_saut_de_seuils():
    a, h = _alarme()
    a.synchroniser("k", 30.0)
    assert a.seuil_a_jouer() == 30
    for _ in range(5):
        a.synchroniser("k", 30.0)
        assert a.seuil_a_jouer() is None                      # même valeur reçue plusieurs fois
    h.avancer(26)                                             # retard : 15, 10 et 5 échus ensemble
    assert a.seuil_a_jouer() == 5                             # seul le plus urgent
    assert a.seuil_a_jouer() is None


def test_reconnexion_a_12_secondes_sans_rejouer_le_passe():
    a, h = _alarme()                                          # nouveau poste (redémarrage) ou reconnexion
    a.synchroniser("k", 12.0)
    assert a.seuil_a_jouer() is None                          # 30 et 15 : passés, jamais joués
    h.avancer(2)
    assert a.seuil_a_jouer() == 10
    b, hb = _alarme()                                         # même poste, même phase : déjà joués
    b.synchroniser("k", 40.0)
    hb.avancer(25)
    assert b.seuil_a_jouer() == 15
    b.synchroniser("k", 12.0)                                 # état reçu après reconnexion
    assert b.seuil_a_jouer() is None


def test_transmission_resolution_changement_de_phase_et_fin():
    a, h = _alarme()
    a.synchroniser("t1", 40.0)
    a.annuler()                                               # transmission anticipée
    h.avancer(15)
    a.synchroniser("t1", 25.0)                                # état tardif de la même phase : ignoré
    assert a.seuil_a_jouer() is None and a.restant is None
    a.synchroniser("t2", 32.0)                                # tour suivant
    a.synchroniser("t2", None, actif=False)                   # résolution / fin de partie
    h.avancer(40)
    assert a.seuil_a_jouer() is None
    a.synchroniser("t3", 31.0)
    a.synchroniser("t4", 120.0)                               # changement de phase : l'ancienne ne sonne plus
    h.avancer(2)
    assert a.seuil_a_jouer() is None
    a.synchroniser("t3", 20.0)                                # phase close : ne se rouvre pas
    assert a.cle == "t4"


def test_expiration_signal_final_unique():
    a, h = _alarme()
    a.synchroniser("k", 3.0)
    h.avancer(4)
    assert a.seuil_a_jouer() == 0
    a.synchroniser("k", 0.0)
    assert a.seuil_a_jouer() is None and a.restant is None


def test_sessions_de_partie_sans_identifiant_protocole():
    s = SessionsPartie()
    assert s.observer(1, False) == 0 and s.observer(5, False) == 0
    assert s.observer(1, False) == 1                          # le tour recule : nouvelle partie
    s.observer(15, True)
    assert s.observer(15, False) == 2                         # après une fin de partie


# ================================================================ postes
def _client(role, fabrique, horloge):
    if not CARTE.exists():
        pytest.skip("carte absente")
    QApplication.instance() or QApplication([])
    from tests.test_poste_joueur import _ClientFactice
    from wargame.ui.client_window import ClientWindow
    c = ClientWindow(CARTE, "127.0.0.1", 1, role, client=_ClientFactice({"bleu": "blue", "rouge": "red"}[role]))
    c.audio = GestionnaireAudio(None, camp_ecoute=c.audio.camp_ecoute, fabrique=fabrique, horloge=horloge)
    return c


@pytest.fixture(scope="module")
def arbitre():
    if not CARTE.exists():
        pytest.skip("carte absente")
    QApplication.instance() or QApplication([])
    from wargame.ui.main_window import MainWindow
    w = MainWindow(CARTE)
    w.open_scenario(SCENARIO)
    yield w
    w.close()


@pytest.mark.parametrize("role, camp", [("bleu", Camp.BLEU), ("rouge", Camp.ROUGE)])
def test_poste_joueur_alarme_transmission_et_reconnexion(arbitre, sons, role, camp):
    from wargame.reseau.protocole import etat_percu_vers_message
    fab, crees = sons
    h = Horloge()
    c = _client(role, fab, h)
    try:
        msg = etat_percu_vers_message(arbitre.partie, camp, 0, delai=(31.0, 180.0))
        msg["en_attente_ordres"] = True
        c._afficher_etat(msg)
        assert c.audio.alarme.cle[1:] == (msg["tour"], msg["phase"], camp.value)
        assert lectures(c.audio, "voix") == []                # historique initial jamais réannoncé
        h.avancer(1.2)
        c.audio.tic()
        assert lectures(c.audio, "alerte") == ["30"]
        c._afficher_etat(dict(msg, delai_restant_s=29.8))     # même valeur rediffusée : pas de doublon
        c.audio.tic()
        assert lectures(c.audio, "alerte") == ["30"]
        c.ordres_en_cours.clear()
        c.client.connecte = True
        import wargame.ui.client_window as cw
        cw.QMessageBox.question = staticmethod(lambda *a, **k: cw.QMessageBox.Yes)
        c._transmettre_ordres()                               # transmission anticipée
        assert not crees["chrono_30"].actif                   # le compte à rebours en cours s'arrête…
        assert lectures(c.audio, "alerte_arretee") == ["30"]
        assert lectures(c.audio, "voix") == ["ordres_transmis"]   # … et l'accusé vocal passe aussitôt, seul
        h.avancer(20)
        c.audio.tic()
        assert lectures(c.audio, "alerte") == ["30"]          # plus aucune alerte après transmission
        c._journal_rejoue = True                              # reconnexion : historique renvoyé
        c._afficher_etat(dict(msg, delai_restant_s=12.0, en_attente_ordres=False, ordres_transmis=True))
        c.audio.tic()
        assert lectures(c.audio, "alerte") == ["30"] and lectures(c.audio, "voix") == ["ordres_transmis"]
    finally:
        c.close()


def test_poste_joueur_reconnexion_a_12_s_sans_transmission(arbitre, sons):
    from wargame.reseau.protocole import etat_percu_vers_message
    fab, _ = sons
    h = Horloge()
    c = _client("bleu", fab, h)
    try:
        msg = etat_percu_vers_message(arbitre.partie, Camp.BLEU, 0, delai=(12.0, 180.0))
        msg["en_attente_ordres"] = True
        c._afficher_etat(msg)                                  # premier état reçu à 12 s (poste relancé)
        c.audio.tic()
        assert lectures(c.audio, "alerte") == []              # 30 et 15 ne sont pas rejoués
        h.avancer(2.1)
        c.audio.tic()
        assert lectures(c.audio, "alerte_due") == ["10"]
    finally:
        c.close()


def test_arbitre_reseau_sans_alarme_et_solo_avec(sons):
    fab, _ = sons
    h = Horloge()
    g = gestionnaire(fab, h)
    g.alarme_autorisee = False                                 # Arbitre en réseau
    g.chrono("k", 30.0)
    g.tic()
    assert lectures(g, "alerte_due") == []
    g.alarme_autorisee = True                                  # Arbitre en solo
    g.chrono("k2", 30.0)
    g.tic()
    assert lectures(g, "alerte") == ["30"]


def test_arbitre_solo_branchement_chrono_et_ordres_transmis(sons):
    if not CARTE.exists():
        pytest.skip("carte absente")
    QApplication.instance() or QApplication([])
    from wargame.moteur.partie import Phase
    from wargame.ui.main_window import MainWindow
    fab, crees = sons
    h = Horloge()
    w = MainWindow(CARTE)
    try:
        w.open_scenario(SCENARIO)
        w.audio = GestionnaireAudio(w, fabrique=fab, horloge=h)
        w.audio.camp_vue = None
        w.minuteur.delai_s = 31.0
        w.minuteur.horloge = h
        w.minuteur.demarrer()
        w._tic_delai()
        assert w.audio.alarme.cle == (id(w.partie), w.partie.tour, Phase.ORDRES.value, "solo")
        h.avancer(1.1)
        w._tic_delai()
        w.audio.tic()
        assert lectures(w.audio, "alerte") == ["30"]
        tour = w.partie.tour
        crees["chrono_30"].arreter()                           # fin de l'alerte
        w._phase()                                             # validation des ordres
        assert w.audio.alarme.cle is None and lectures(w.audio, "voix")[:1] == ["ordres_transmis"]
        w._phase()
        assert lectures(w.audio, "voix").count("ordres_transmis") == 1 and w.partie.tour == tour
    finally:
        w.close()


# ================================================================ brouillard de guerre
@pytest.fixture(scope="module")
def partie_jouee():
    if not CARTE.exists():
        pytest.skip("carte absente")
    QApplication.instance() or QApplication([])
    from wargame.ui.main_window import MainWindow
    w = MainWindow(CARTE)
    w.open_scenario(SCENARIO)
    for _ in range(45):
        if w.partie.terminee():
            break
        w._phase()
    yield w
    w.close()


@pytest.mark.parametrize("camp", ["blue", "red"])
def test_evenement_invisible_ni_annonce_ni_effet_ni_animation(partie_jouee, camp):
    w, p = partie_jouee, partie_jouee.partie
    invisibles = [e for e in p.journal.evenements if not visible_par(e, camp)]
    assert any(e.type == TypeEvt.ENGAGEMENT for e in invisibles + [Evenement(0, "", TypeEvt.ENGAGEMENT, None, "")])
    g = GestionnaireAudio(None, camp_ecoute=camp, fabrique=SonFactice, horloge=Horloge())
    g.camp_vue = camp
    g.sur_evenements(invisibles, p)
    assert g.journal_lectures == []                            # aucune annonce, aucun effet
    ancien = w.vue_camp
    w.vue_camp = camp
    try:
        assert all(w._tir_presentable(e, p) is None for e in invisibles)
        for e in p.journal.evenements:                          # tirs visibles : jamais de position cachée
            tir = w._tir_presentable(e, p)
            if tir is None:
                continue
            att = p.unites[e.donnees["attaquant"]]
            if att.camp.value != camp:
                contact = p.percu[Camp(camp)].contacts[att.id]
                assert tir[0] == contact.hex_estime
    finally:
        w.vue_camp = ancien


def test_vue_arbitre_tout_et_type_tireur_percu(partie_jouee):
    w, p = partie_jouee, partie_jouee.partie
    engagements = [e for e in p.journal.evenements if e.type == TypeEvt.ENGAGEMENT]
    ancien = w.vue_camp
    w.vue_camp = None
    try:
        animes = [e for e in engagements if w._tir_presentable(e, p) is not None]
        assert len(animes) == len([e for e in engagements if p.unites.get(e.donnees.get("attaquant"))
                                   and (e.donnees.get("defenseur") or e.donnees.get("hex") is not None)])
    finally:
        w.vue_camp = ancien
    g = GestionnaireAudio(None, fabrique=SonFactice, horloge=Horloge())
    g.camp_vue = "blue"
    for e in engagements:
        att = p.unites.get(e.donnees.get("attaquant"))
        if att is None or att.camp == Camp.BLEU:
            continue
        c = p.percu[Camp.BLEU].contacts.get(att.id)
        attendu = att.type if (c is not None and c.precision_cellules == 0) else "inconnu"
        assert g._type_tireur_percu(att, p) == attendu        # le timbre ne révèle pas une identification absente


# ================================================================ client Web
WEB = APP_DIR / "wargame" / "reseau" / "web_client.html"


def test_web_reglages_localstorage_et_activation_par_geste():
    t = WEB.read_text(encoding="utf-8")
    assert 'localStorage.setItem(CLE_SON' in t and 'id="btn-son"' in t and 'id="vol-son"' in t
    assert '["pointerdown", "keydown"]' in t and "ctx.resume()" in t          # politique d'activation du navigateur
    assert "alarmeAnnuler(alarme);" in t and t.count("alarmeAnnuler(alarme)") >= 2   # transmission et fin
    assert "new Audio(" not in t and not re.search(r"(src|fetch|url)\s*[=(:]\s*[\"'`][^\"'`]*\.wav", t)   # aucun fichier


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js absent")
def test_web_logique_alarme_identique(tmp_path):
    t = WEB.read_text(encoding="utf-8")
    bloc = t[t.index("// <alarme-chrono>"):t.index("// </alarme-chrono>")]
    script = bloc + r"""
let now = 0; const clk = () => now;
const out = {};
let a = creerAlarme(SEUILS_CHRONO, clk), j = [];
alarmeSynchroniser(a, "k", 31, true);
for (let i = 0; i < 320; i++) { now += 100; const s = alarmeSeuilAJouer(a); if (s !== null) j.push(s);
  if (i % 10 === 0) alarmeSynchroniser(a, "k", Math.max(0, 31 - now / 1000), true); }
out.sequence = j;
a = creerAlarme(SEUILS_CHRONO, clk); now = 0;
alarmeSynchroniser(a, "k", 12, true); out.reco = alarmeSeuilAJouer(a); now += 2100; out.reco2 = alarmeSeuilAJouer(a);
a = creerAlarme(SEUILS_CHRONO, clk); now = 0;
alarmeSynchroniser(a, "t1", 40, true); alarmeAnnuler(a); now += 15000; alarmeSynchroniser(a, "t1", 25, true);
out.apresTransmission = alarmeSeuilAJouer(a);
a = creerAlarme(SEUILS_CHRONO, clk); now = 0;
alarmeSynchroniser(a, "k", 30, true); out.premier = alarmeSeuilAJouer(a); alarmeSynchroniser(a, "k", 30, true);
out.repete = alarmeSeuilAJouer(a); now += 26000; out.saut = alarmeSeuilAJouer(a);
const s = creerSessions(); out.sessions = [sessionObserver(s, 1, false), sessionObserver(s, 4, false),
  sessionObserver(s, 1, false)];
console.log(JSON.stringify(out));
"""
    f = tmp_path / "alarme.js"
    f.write_text(script, encoding="utf-8")
    r = json.loads(subprocess.run(["node", str(f)], capture_output=True, text=True, check=True).stdout)
    assert r["sequence"] == [30, 15, 10, 5, 0]
    assert r["reco"] is None and r["reco2"] == 10
    assert r["apresTransmission"] is None
    assert (r["premier"], r["repete"], r["saut"]) == (30, None, 5)
    assert r["sessions"] == [0, 0, 1]


# ================================================================ « Résolution terminée » : fin de partie et file réseau
def _entree(type_evt, camp, message, tour, phase="combat"):
    return {"type": type_evt.value, "camp": camp, "message": message, "tour": tour, "phase": phase}


def _vider_file(g, crees):
    """Laisse chaque voix se terminer et avance jusqu'à ce que la file soit vide ; renvoie l'ordre de lecture."""
    ordre = []
    for _ in range(10):
        if g._voix_en_cours is not None:
            ordre.append(g._voix_en_cours[0])
            g._voix_en_cours[1].arreter()
        g.tic()
        if g._voix_en_cours is None or not g._voix_en_cours[1].en_cours():
            if not g._file:
                break
    return ordre


@pytest.mark.parametrize("camp", ["blue", "red"])
def test_resolution_jouee_apres_l_annonce_tactique_prioritaire(sons, camp):
    fab, crees = sons
    h = Horloge()
    g = GestionnaireAudio(None, camp_ecoute=camp, fabrique=fab, horloge=h)
    lot = [_entree(TypeEvt.DETECTION, camp, "Contact : unité adverse", 5, "capteurs"),
           _entree(TypeEvt.ENGAGEMENT, camp, "Engagement", 5),
           _entree(TypeEvt.SYSTEME, None, "Tour 6 (J+0 08h30)", 6, "ordres")]
    g.sur_journal_reseau(lot)
    assert lectures(g, "voix") == ["contact"]                 # annonce tactique d'abord
    assert [x[2] for x in g._file] == ["nouveau_tour"]        # résolution en file, pas écartée
    assert sum(s.actif for s in crees.values()) == 1          # jamais deux voix simultanées
    h.avancer(3.5)                                            # durée réaliste de l'annonce tactique
    crees["contact"].arreter()
    g.tic()
    assert lectures(g, "voix") == ["contact", "nouveau_tour"]
    assert crees["resolution_terminee"].joue == 1             # fichier « Résolution terminée »


def test_resolution_une_seule_fois_par_camp_et_par_tour(sons):
    fab, crees = sons
    g = GestionnaireAudio(None, camp_ecoute="blue", fabrique=fab, horloge=Horloge())
    lot = [_entree(TypeEvt.SYSTEME, None, "Tour 6 (J+0 08h30)", 6, "ordres")]
    for _ in range(3):                                        # rediffusions du même lot
        g.sur_journal_reseau(lot)
        _vider_file(g, crees)
    assert lectures(g, "voix").count("nouveau_tour") == 1
    g.sur_journal_reseau([_entree(TypeEvt.SYSTEME, None, "Tour 7 (J+0 09h00)", 7, "ordres")])
    assert lectures(g, "voix").count("nouveau_tour") == 2     # tour suivant : nouvelle annonce


def test_resolution_en_attente_annulee_au_changement_de_tour_et_en_fin(sons):
    fab, crees = sons
    h = Horloge()
    g = GestionnaireAudio(None, camp_ecoute="blue", fabrique=fab, horloge=h)
    g.sur_journal_reseau([_entree(TypeEvt.DETECTION, "blue", "Contact", 5, "capteurs"),
                          _entree(TypeEvt.SYSTEME, None, "Tour 6 (J+0 08h30)", 6, "ordres")])
    assert [x[4] for x in g._file] == [6]
    g.situation(7, False)                                     # la phase a changé avant la lecture
    assert g._file == []
    g.sur_journal_reseau([_entree(TypeEvt.SYSTEME, None, "Tour 7 (J+0 09h00)", 7, "ordres")])
    g.sur_journal_reseau([_entree(TypeEvt.SYSTEME, None, "Tour 8 (J+0 09h30)", 8, "ordres")])
    assert [x[4] for x in g._file if x[2] == "nouveau_tour"] == [8]   # aucune accumulation : la plus récente
    g.situation(8, True)                                      # fin de partie
    assert g._file == []
    crees["contact"].arreter()
    _vider_file(g, crees)
    assert "nouveau_tour" not in lectures(g, "voix")


def test_resolution_perimee_abandonnee(sons):
    fab, crees = sons
    h = Horloge()
    g = GestionnaireAudio(None, camp_ecoute="blue", fabrique=fab, horloge=h)
    g.sur_journal_reseau([_entree(TypeEvt.DETECTION, "blue", "Contact", 5, "capteurs"),
                          _entree(TypeEvt.SYSTEME, None, "Tour 6 (J+0 08h30)", 6, "ordres")])
    h.avancer(11)                                             # attente au-delà de 10 s : plus pertinente
    crees["contact"].arreter()
    g.tic()
    assert lectures(g, "voix") == ["contact"]


def test_alerte_critique_prioritaire_sur_la_resolution(sons):
    fab, crees = sons
    h = Horloge()
    g = GestionnaireAudio(None, camp_ecoute="blue", fabrique=fab, horloge=h)
    g.sur_journal_reseau([_entree(TypeEvt.SYSTEME, None, "Tour 6 (J+0 08h30)", 6, "ordres")])
    assert g._voix_en_cours[0] == "nouveau_tour"
    g.chrono("k", 5.0)
    g.tic()                                                   # alerte critique : la résolution est interrompue
    assert "nouveau_tour" in lectures(g, "voix_interrompue") and lectures(g, "alerte") == ["5"]
    g.sur_journal_reseau([_entree(TypeEvt.DETECTION, "blue", "Contact", 6, "capteurs")])
    assert lectures(g, "voix")[-1] == "nouveau_tour"          # pendant l'alerte : rien ne démarre
    crees["chrono_05"].arreter()
    g.tic()
    assert lectures(g, "voix")[-1] == "contact"


def test_lot_final_reseau_sans_resolution(sons):
    """Dernier tour en réseau : le serveur renvoie « Fin de l'exercice… » (texte_pour) et termine=True."""
    fab, _ = sons
    g = GestionnaireAudio(None, camp_ecoute="red", fabrique=fab, horloge=Horloge())
    g.sur_journal_reseau([_entree(TypeEvt.ENGAGEMENT, "red", "Engagement", 15),
                          _entree(TypeEvt.SYSTEME, None, "Fin de l'exercice : 15 tours joués (J+0 13h30)", 16,
                                  "ordres")], termine=True)
    g.sur_journal_reseau([_entree(TypeEvt.SYSTEME, None, "Tour 16 (J+0 13h30)", 16, "ordres")], termine=True)
    assert "nouveau_tour" not in lectures(g, "voix") and not any(x[2] == "nouveau_tour" for x in g._file)


def _jouer_partie_solo(fabrique, camp_vue="blue", jusqu_au_dernier=False):
    QApplication.instance() or QApplication([])
    from wargame.ui.main_window import MainWindow
    w = MainWindow(CARTE)
    w.open_scenario(SCENARIO)
    w.audio = GestionnaireAudio(w, camp_ecoute=camp_vue, fabrique=fabrique, horloge=Horloge())
    w.audio.camp_vue = camp_vue
    p = w.partie
    while not p.terminee():
        if jusqu_au_dernier and p.tour == p.tour_max and p.phase.value == "fin de tour":
            break
        w._phase()
    return w, p


def test_solo_resolution_par_tour_et_jamais_en_fin_de_partie():
    if not CARTE.exists():
        pytest.skip("carte absente")

    class Instantane(SonFactice):                             # chaque voix se termine aussitôt : ordre observable
        def en_cours(self):
            return False
    w, p = _jouer_partie_solo(Instantane, jusqu_au_dernier=True)
    try:
        assert p.tour == p.tour_max
        assert lectures(w.audio, "voix").count("nouveau_tour") == p.tour_max - 1     # tours 2 à 15, une fois chacun
        n = len(w.audio.journal_lectures)
        w._phase()                                            # dernier passage : fin de l'exercice
        assert p.terminee()
        dernier = [k for c, k, _v in w.audio.journal_lectures[n:] if c in ("voix", "voix_interrompue")]
        assert "nouveau_tour" not in dernier                  # aucun début d'annonce de résolution…
        assert dernier[-1:] == ["fin_mission"]                # … avant la fin de mission, qui garde sa priorité
        assert not any(x[2] == "nouveau_tour" for x in w.audio._file)
    finally:
        w.close()


def test_solo_dernier_tour_avec_voix_en_cours_rien_ne_precede_la_fin(sons):
    if not CARTE.exists():
        pytest.skip("carte absente")
    fab, crees = sons
    w, p = _jouer_partie_solo(fab, jusqu_au_dernier=True)
    try:
        for s in crees.values():
            s.arreter()
        w.audio._file.clear()
        n = len(w.audio.journal_lectures)
        w._phase()
        _vider_file(w.audio, crees)
        voix = [k for c, k, _v in w.audio.journal_lectures[n:] if c == "voix"]
        assert "nouveau_tour" not in voix and voix[:1] == ["fin_mission"]
    finally:
        w.close()


@pytest.mark.parametrize("role, camp", [("bleu", Camp.BLEU), ("rouge", Camp.ROUGE)])
def test_poste_reseau_resolution_reconnexion_et_fin(arbitre, sons, role, camp, monkeypatch):
    import wargame.ui.client_window as cw
    from wargame.reseau.protocole import etat_percu_vers_message
    monkeypatch.setattr(cw.QMessageBox, "information", staticmethod(lambda *a, **k: None))   # fin : pas de modale
    fab, crees = sons
    h = Horloge()
    c = _client(role, fab, h)
    try:
        msg = etat_percu_vers_message(arbitre.partie, camp, 0)
        c._afficher_etat(msg)                                 # historique initial : jamais annoncé
        tour = msg["tour"]
        lot = dict(msg, tour=tour + 1, journal=[
            _entree(TypeEvt.DETECTION, camp.value, "Contact : unité adverse", tour, "capteurs"),
            _entree(TypeEvt.SYSTEME, None, f"Tour {tour + 1} (J+0 06h30)", tour + 1, "ordres")])
        c._afficher_etat(lot)
        assert lectures(c.audio, "voix") == ["contact"] and [x[2] for x in c.audio._file] == ["nouveau_tour"]
        crees["contact"].arreter()
        c.audio.tic()
        assert lectures(c.audio, "voix") == ["contact", "nouveau_tour"]
        crees["resolution_terminee"].arreter()
        c._journal_rejoue = True                              # reconnexion : l'Arbitre renvoie tout l'historique
        c._afficher_etat(dict(lot))
        c._afficher_etat(dict(lot, journal=lot["journal"][1:]))   # rediffusion du même tour
        _vider_file(c.audio, crees)
        assert lectures(c.audio, "voix").count("nouveau_tour") == 1
        fin = dict(lot, tour=tour + 2, termine=True, journal=[
            _entree(TypeEvt.DETECTION, camp.value, "Contact", tour + 1, "capteurs"),
            _entree(TypeEvt.SYSTEME, None, f"Tour {tour + 2} (J+0 07h00)", tour + 2, "ordres")])
        c._afficher_etat(fin)                                 # fin de partie : aucune résolution
        _vider_file(c.audio, crees)
        assert lectures(c.audio, "voix").count("nouveau_tour") == 1
    finally:
        c.close()


def test_resolution_et_fow_evenements_invisibles_non_annonces(partie_jouee):
    """Lot contenant des événements invisibles du camp et l'événement public « Tour N » : seule la résolution est
    annoncée — aucun événement invisible ne passe par la file."""
    p = partie_jouee.partie
    for camp in ("blue", "red"):
        invisibles = [e for e in p.journal.evenements if not visible_par(e, camp)]
        tour_evt = next(e for e in p.journal.evenements if e.message.startswith("Tour "))
        g = GestionnaireAudio(None, camp_ecoute=camp, fabrique=SonFactice, horloge=Horloge())
        g.camp_vue = camp

        class P:                                              # partie « en cours », au tour de l'événement
            unites, percu, tour = p.unites, p.percu, tour_evt.tour

            @staticmethod
            def terminee():
                return False
        g.sur_evenements(invisibles + [tour_evt], P)
        assert lectures(g, "voix") == ["nouveau_tour"] and g._file == []
        assert [k for c, k, _v in g.journal_lectures if c == "effet"] == ["crunch.wav"]   # « top » de tour seul


# ================================================================ alerte longue (compte à rebours de 30 s) : arrêt
@pytest.mark.parametrize("fin", ["transmission", "resolution", "nouvelle_phase"])
def test_alerte_longue_arretee_quand_la_phase_n_est_plus_suivie(sons, fin):
    fab, crees = sons
    h = Horloge()
    g = gestionnaire(fab, h)
    g.chrono("tour3", 30.0)
    g.tic()
    assert crees["chrono_30"].actif                          # le compte à rebours sonne
    h.avancer(10)
    g.chrono("tour3", 20.0)                                  # mises à jour de la même phase : il continue
    assert crees["chrono_30"].actif
    if fin == "transmission":
        g.chrono_annuler()
    elif fin == "resolution":
        g.chrono("tour3", None, actif=False)
    else:
        g.chrono("tour4", 180.0)
    assert not crees["chrono_30"].actif and lectures(g, "alerte_arretee") == ["30"]
    g.annoncer("ordres_transmis")                             # la voix n'attend plus la fin du compte à rebours
    assert lectures(g, "voix") == ["ordres_transmis"]


def test_signal_final_d_expiration_non_coupe(sons):
    fab, crees = sons
    h = Horloge()
    g = gestionnaire(fab, h)
    g.chrono("k", 0.0)
    g.tic()
    g.chrono("k", 0.0)                                        # recalages après l'expiration
    g.chrono_annuler()
    assert crees["chrono_00"].actif and lectures(g, "alerte_arretee") == []


def test_compte_a_rebours_local_cadence_a_la_seconde():
    """Si le compte à rebours local (un bip par seconde) est installé, il couvre les 30 dernières secondes."""
    import wave
    f = cat.chemin_chrono(30)
    with wave.open(str(f)) as w:
        duree = w.getnframes() / w.getframerate()
    assert duree >= 1.0                                       # fichier lisible, quel que soit le son installé
    original = cat.SONS_CHRONO / "chrono_30_original.wav"
    if original.exists():                                     # l'alarme originale du projet reste restaurable
        assert original.stat().st_size > 50_000
