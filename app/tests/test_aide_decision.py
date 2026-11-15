"""Moteur d'aide à la décision (SIAD) : options de déplacement Alpha/Bravo, What-If combat, CDA."""
import copy

from tests.test_partie import nouvelle
from wargame.moteur.aide_decision import (evaluer_options_deplacement, evaluer_prediction_combat, poids_ahp)
from wargame.moteur.bilan import POIDS_CDA, cda, indicateurs, rapport_de_force, serie_cda
from wargame.moteur.deplacement import calculer_carte_menace
from wargame.moteur.partie import Ordre
from wargame.moteur.unites import Camp, Unite
from wargame.sig.hexgrid import Axial


def test_poids_ahp_coherents():
    w, cr = poids_ahp()
    assert abs(sum(w.values()) - 1.0) < 1e-3
    assert w["securite"] > w["rapidite"] > w["economie"]
    assert cr < 0.10                                     # jugements cohérents au sens de Saaty


def test_options_alpha_bravo_sans_menace_identiques():
    p, ids = nouvelle()
    u = p.unites["b1"]
    a = evaluer_options_deplacement(u, ids[Axial(3, 0)], p.graphe, {})
    assert a.alpha.trouve and a.bravo.trouve
    assert a.alpha.cellules[0] == u.hex_id and a.alpha.cellules[-1] == ids[Axial(3, 0)]
    assert a.alpha.exposition == 0.0 and a.bravo.exposition == 0.0
    assert a.recommandee == "alpha"                      # même itinéraire : pas de détour utile
    assert a.alpha.carburant > 0 and a.alpha.cout_pm > 0
    assert 0 <= a.alpha.score <= 100


def test_option_bravo_contourne_la_menace_et_est_recommandee():
    p, ids = nouvelle()
    u = p.unites["b1"]
    # menace artificielle forte sur l'axe direct (q = 1..2, r = 0)
    menace = {hid: 0.0 for hid in p.graphe.cells}
    for q in (1, 2):
        if Axial(q, 0) in ids:
            menace[ids[Axial(q, 0)]] = 40.0
    a = evaluer_options_deplacement(u, ids[Axial(3, 0)], p.graphe, menace)
    assert a.bravo.cellules != a.alpha.cellules          # la grille 6×6 offre un contournement
    assert a.bravo.exposition < a.alpha.exposition
    assert a.bravo.cout_pm >= a.alpha.cout_pm
    assert a.recommandee == "bravo"
    assert a.alpha.niveau_risque in ("MODÉRÉ", "ÉLEVÉ")
    d = a.en_dict()
    assert set(d["options"]) == {"alpha", "bravo"} and d["recommandee"] in ("alpha", "bravo")


def test_options_destination_inaccessible():
    p, ids = nouvelle()
    u = p.unites["b1"]
    a = evaluer_options_deplacement(u, 10 ** 9 if 10 ** 9 in p.graphe.cells else u.hex_id, p.graphe, {})
    assert a.recommandee in ("alpha", None)


def test_prediction_combat_sans_effet_de_bord():
    p, ids = nouvelle()
    att, dfd = p.unites["b1"], p.unites["r1"]
    avant = (copy.deepcopy(att.stats), copy.deepcopy(dfd.stats), copy.deepcopy(dfd.sous_systemes),
             p.rng.getstate())
    pred = evaluer_prediction_combat(att, dfd, p.graphe.cells[dfd.hex_id])
    assert (att.stats, dfd.stats, dfd.sous_systemes, p.rng.getstate()) == avant
    assert pred.rapport > 1.0                            # un blindé contre de l'infanterie en terrain nu
    assert pred.probabilite_succes == round(min(95.0, max(5.0, 50.0 * pred.rapport)), 1)
    assert pred.pertes_defenseur[0] <= pred.pertes_defenseur[1]
    assert pred.pertes_attaquant[0] <= pred.pertes_attaquant[1]
    assert pred.niveau in ("FAVORABLE", "INCERTAIN")
    assert pred.risque_sous_systemes["attaquant"]["niveau"] in ("FAIBLE", "MODÉRÉ", "ÉLEVÉ")


def test_prediction_combat_inverse_et_portee():
    p, ids = nouvelle()
    att, dfd = p.unites["r1"], p.unites["b1"]            # infanterie contre blindé
    pred = evaluer_prediction_combat(att, dfd, {"couvert": 1.0})
    assert pred.rapport < 0.8 and pred.niveau == "DÉFAVORABLE"
    assert pred.probabilite_succes >= 5.0
    assert set(pred.risque_sous_systemes["defenseur"]) == {"chenilles", "armement", "optique"}
    # avec le terrain : la cible est à 5 cellules, hors de portée de l'infanterie
    pred2 = evaluer_prediction_combat(att, dfd, {}, p.terrain)
    assert not pred2.faisable and pred2.probabilite_succes == 0.0 and pred2.niveau == "IMPOSSIBLE"


def test_cda_formule_et_bornes():
    """CdC § 9.1 : cinq composantes (événements, informations, incertitude, options, temps)."""
    from wargame.moteur.bilan import COMPOSANTES_CDA
    assert COMPOSANTES_CDA == ("evenements", "informations", "incertitude", "options", "temps")
    zero = {k: 0 for k in COMPOSANTES_CDA}
    plein = {k: 1 for k in COMPOSANTES_CDA}
    assert cda(zero) == 0.0 and cda(plein) == 100.0
    assert abs(sum(POIDS_CDA.values()) - 1.0) < 1e-9
    assert cda(zero | {"options": 1}) == 100 * POIDS_CDA["options"]


def test_cda_parametrable_par_le_scenario():
    """La formule est paramétrable (poids et saturations) — CdC § 9.1."""
    from wargame.moteur.bilan import parametres_cda
    p, ids = nouvelle()
    p.donner_ordre(Ordre("b1", "mouvement", ids[Axial(2, 0)]))
    defaut = serie_cda(p, "blue")[0]
    p.parametres_cda = {"poids": {"evenements": 0, "informations": 0, "incertitude": 0, "options": 1, "temps": 0}}
    poids, _ = parametres_cda(p)
    assert poids["options"] == 1.0
    assert serie_cda(p, "blue")[0]["cda"] == 100 * defaut["options"]
    p.parametres_cda = {"saturations": {"options": 4.0}}
    assert serie_cda(p, "blue")[0]["options"] == defaut["options"] / 2


def test_cda_dans_indicateurs():
    p, ids = nouvelle()
    p.donner_ordre(Ordre("b1", "mouvement", ids[Axial(2, 0)]))
    p.jouer_tour()
    ind = indicateurs(p)
    for camp in ("blue", "red"):
        assert 0.0 <= ind[camp]["cda"] <= 100.0
        assert ind[camp]["cda_max"] >= ind[camp]["cda"]
        assert [s["tour"] for s in ind[camp]["cda_serie"]] == [1, 2]
    s1, s2 = serie_cda(p, "blue")
    assert s1["options"] == 0.5                          # 1 ordre / (2 × 1 unité)
    assert s1["incertitude"] == 1.0                      # aucun contact au départ
    assert s1["temps"] == 0.0 and s2["temps"] > 0         # contrainte temporelle croissante


def test_cda_decision_compte_ses_options():
    """Une décision analysée compte toutes ses options envisagées (et non un seul ordre)."""
    p, ids = nouvelle()
    p.donner_ordre(Ordre("b1", "mouvement", ids[Axial(2, 0)]))
    p.journaliser_decision(Camp.BLEU, "B1 — Option Alpha", unite="b1", type_ordre="mouvement",
                           options=[{"code": "alpha"}, {"code": "bravo"}], choix="Option Alpha")
    assert serie_cda(p, "blue")[0]["options"] == 1.0     # 2 options / (2 × 1 unité)


def test_cda_evenements_et_informations():
    from wargame.moteur.journal import TypeEvt
    from wargame.moteur.visibilite import Contact
    p, ids = nouvelle()
    base = serie_cda(p, "blue")[0]
    p._log(TypeEvt.DETECTION, Camp.BLEU, "Contact", unite="r1", hex=ids[Axial(5, 0)], precision=0)
    p.percu[Camp.BLEU].contacts["r1"] = Contact("r1", ids[Axial(5, 0)], 1, 0)
    p.historique.clear()
    p._instantane()
    apres = serie_cda(p, "blue")[0]
    assert apres["evenements"] > base["evenements"]
    assert apres["informations"] > base["informations"]
    assert apres["incertitude"] < base["incertitude"]


def test_rapport_de_force():
    p, _ = nouvelle()
    r = rapport_de_force(p)
    assert r["blue"] > r["red"] > 0
    p.unites["r1"].stats["Santé"] = 0
    assert rapport_de_force(p)["red"] == 0.0


def test_carte_menace_compatible():
    p, ids = nouvelle()
    m = calculer_carte_menace(p.vivantes(Camp.ROUGE), p.graphe)
    a = evaluer_options_deplacement(p.unites["b1"], ids[Axial(4, 0)], p.graphe, m)
    assert a.option_recommandee is not None and a.option_recommandee.trouve


def test_rapport_rex_html(tmp_path):
    from wargame.moteur.rapport_rex import generer_rapport_rex
    p, ids = nouvelle()
    p.donner_ordre(Ordre("b1", "mouvement", ids[Axial(2, 0)]))
    p.jouer_tour()
    p.jouer_tour()
    f = generer_rapport_rex(p, tmp_path / "rex" / "rapport.html", nom_scenario="Test <REX>")
    txt = f.read_text(encoding="utf-8")
    assert txt.startswith("<!doctype html>")
    assert "Test &lt;REX&gt;" in txt                              # échappement HTML
    for rubrique in ("Bilan des pertes", "Contrôle des objectifs", "Charge Décisionnelle Abstraite",
                     "Décisions principales", "Chronologie des événements", "<svg", "<polyline"):
        assert rubrique in txt
    assert "Bataillon bleu : mouvement vers" in txt              # décision clé présente


def test_ordre_avec_itineraire_impose():
    p, ids = nouvelle()
    menace = {h: 0.0 for h in p.graphe.cells}
    for q in (1, 2):
        menace[ids[Axial(q, 0)]] = 40.0
    p.unites["b1"].points_mouvement = 100.0
    a = evaluer_options_deplacement(p.unites["b1"], ids[Axial(3, 0)], p.graphe, menace)
    p.donner_ordre(Ordre("b1", "mouvement", ids[Axial(3, 0)], itineraire=a.bravo.cellules))
    p.jouer_tour()
    mvt = [e for e in p.journal.evenements if e.donnees.get("parcours")]
    assert mvt[0].donnees["parcours"] == a.bravo.cellules         # l'itinéraire Bravo est suivi
    # un itinéraire incohérent est ignoré au profit de l'A* standard
    p2, ids2 = nouvelle()
    p2.donner_ordre(Ordre("b1", "mouvement", ids2[Axial(2, 0)], itineraire=[ids2[Axial(5, 5)], ids2[Axial(2, 0)]]))
    p2.jouer_tour()
    assert p2.unites["b1"].hex_id == ids2[Axial(2, 0)]


def test_protocole_transporte_l_itineraire():
    from wargame.reseau.protocole import dict_vers_ordre, ordre_vers_dict
    o = Ordre("b1", "mouvement", 7, itineraire=[1, 4, 7])
    assert dict_vers_ordre(ordre_vers_dict(o)).itineraire == [1, 4, 7]
    assert "itineraire" not in ordre_vers_dict(Ordre("b1", "mouvement", 7))
