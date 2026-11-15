"""Feedbacks audio : le gestionnaire doit réagir aux bons événements du journal sans jamais
planter, même sans périphérique audio (environnement « headless »/offscreen des tests)."""
from wargame.moteur.journal import Evenement, TypeEvt
from wargame.moteur.unites import Camp, Unite
from wargame.ui.audio import ASSETS_SFX, GestionnaireAudio


def test_les_cinq_fichiers_son_du_prototype_sont_presents():
    for nom in ("tank_gun.wav", "howitzer.wav", "missile.wav", "crunch.wav", "explosion_large.wav"):
        assert (ASSETS_SFX / nom).exists(), f"fichier son manquant : {nom}"


def test_jouer_un_son_absent_ne_plante_pas():
    g = GestionnaireAudio()
    g.jouer("inexistant.wav", 0.5)          # ne doit lever aucune exception


def test_gestionnaire_inactif_ne_joue_rien(monkeypatch):
    g = GestionnaireAudio(actif=False)
    appele = []
    monkeypatch.setattr(g, "_effet", lambda *a: appele.append(a) or None)
    g.son_destruction()
    assert appele == []


class _PartieFactice:
    def __init__(self, unites):
        self.unites = unites


def test_engagement_declenche_le_son_selon_le_type_d_attaquant(monkeypatch):
    g = GestionnaireAudio()
    joues = []
    monkeypatch.setattr(g, "jouer", lambda fichier, volume: joues.append(fichier))
    att = Unite("b1", "Char", Camp.BLEU, "tank", 0)
    partie = _PartieFactice({"b1": att})
    evt = Evenement(1, "combat", TypeEvt.ENGAGEMENT, "blue", "Char attaque", {"attaquant": "b1"})
    g.sur_evenements([evt], partie)
    assert joues == ["tank_gun.wav"]


def test_perte_declenche_le_son_de_destruction(monkeypatch):
    g = GestionnaireAudio()
    joues = []
    monkeypatch.setattr(g, "jouer", lambda fichier, volume: joues.append(fichier))
    evt = Evenement(1, "combat", TypeEvt.PERTE, "red", "Char rouge détruit", {"unite": "r1"})
    g.sur_evenements([evt], _PartieFactice({}))
    assert joues == ["explosion_large.wav"]


def test_nouveau_tour_declenche_le_son_de_fin_de_tour(monkeypatch):
    g = GestionnaireAudio()
    joues = []
    monkeypatch.setattr(g, "jouer", lambda fichier, volume: joues.append(fichier))
    evt = Evenement(2, "ordres", TypeEvt.SYSTEME, None, "Tour 2 (J+0 00h30)", {})
    g.sur_evenements([evt], _PartieFactice({}))
    assert joues == ["crunch.wav"]


def test_mouvement_ne_declenche_aucun_son(monkeypatch):
    g = GestionnaireAudio()
    joues = []
    monkeypatch.setattr(g, "jouer", lambda fichier, volume: joues.append(fichier))
    evt = Evenement(1, "mouvement", TypeEvt.MOUVEMENT, "blue", "Char : 2 cellules", {"unite": "b1"})
    g.sur_evenements([evt], _PartieFactice({}))
    assert joues == []
