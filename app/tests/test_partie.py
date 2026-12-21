from wargame.moteur.journal import Journal, TypeEvt
from wargame.moteur.partie import Ordre, Partie, Phase
from wargame.moteur.unites import Camp, Unite
from tests.test_deplacement import carte
from wargame.sig.hexgrid import Axial


def connaitre(p, camp, uid, precision=0):
    """Donne au camp un contact sur l'unité `uid`, à sa position réelle (lot P0 : un tir direct exige une cible
    connue du camp tireur ; les tests d'engagement partent donc d'une cible détectée)."""
    from wargame.moteur.visibilite import Contact
    u = p.unites[uid]
    p.percu[camp].contacts[uid] = Contact(uid, u.hex_id, p.tour, precision, confiance=95.0)


def nouvelle(graine=1):
    g, ids = carte()
    for c in g.cells.values():
        c.setdefault("z_mean", 100.0); c.setdefault("couvert", 0.0)
    u = {"b1": Unite("b1", "Bataillon bleu", Camp.BLEU, "tank", ids[Axial(0, 0)]),
         "r1": Unite("r1", "Bataillon rouge", Camp.ROUGE, "infantry", ids[Axial(5, 0)])}
    return Partie(g, u, graine=graine, objectifs={ids[Axial(3, 0)]: 20}), ids


def test_cycle_des_phases_et_horloge():
    p, _ = nouvelle()
    assert p.phase == Phase.ORDRES and p.heure == "J+0 00h00"
    p.jouer_tour()
    assert p.tour == 2 and p.phase == Phase.ORDRES and p.heure == "J+0 00h30"


def test_mouvement_limite_par_les_points():
    p, ids = nouvelle()
    p.unites["b1"].points_mouvement = 2.1 * p.graphe.cout(ids[Axial(1, 0)], p.unites["b1"].mobilite)
    p.donner_ordre(Ordre("b1", "mouvement", ids[Axial(4, 0)]))
    p.jouer_tour()
    assert p.unites["b1"].hex_id == ids[Axial(2, 0)]
    assert p.journal.filtrer(TypeEvt.MOUVEMENT)


def test_ordre_hors_phase_refuse():
    p, ids = nouvelle()
    p.phase_suivante()
    try:
        p.donner_ordre(Ordre("b1", "mouvement", ids[Axial(1, 0)]))
        assert False
    except RuntimeError:
        pass


def test_engagement_produit_pertes_et_journal(tmp_path):
    p, ids = nouvelle()
    p.unites["r1"].hex_id = ids[Axial(1, 0)]
    connaitre(p, Camp.BLEU, "r1")                              # lot P0 : un tir exige une cible connue
    p.donner_ordre(Ordre("b1", "attaque", ids[Axial(1, 0)]))
    p.jouer_tour()
    e = p.journal.filtrer(TypeEvt.ENGAGEMENT)
    assert len(e) == 1 and e[0].donnees["pertes_def"] > 0
    assert p.unites["r1"].stats["Santé"] < 100
    p.journal.exporter(tmp_path / "j.json")
    assert len(Journal.importer(tmp_path / "j.json").evenements) == len(p.journal.evenements)


def test_meme_graine_meme_partie():
    def run(g):
        p, ids = nouvelle(g)
        p.unites["r1"].hex_id = ids[Axial(1, 0)]
        connaitre(p, Camp.BLEU, "r1")                              # lot P0 : un tir exige une cible connue
        p.donner_ordre(Ordre("b1", "attaque", ids[Axial(1, 0)]))
        p.jouer_tour()
        return p.unites["r1"].stats["Santé"]
    assert run(7) == run(7)


def test_objectif_controle():
    p, ids = nouvelle()
    p.unites["b1"].hex_id = ids[Axial(3, 0)]
    assert p.controle_objectifs()[ids[Axial(3, 0)]] == "blue"


def test_panne_carburant_immobilise():
    p, ids = nouvelle()
    p.unites["b1"].stats["Carburant"] = 0
    p.donner_ordre(Ordre("b1", "mouvement", ids[Axial(2, 0)]))
    p.jouer_tour()
    assert p.unites["b1"].hex_id == ids[Axial(0, 0)]  # n'a pas bougé
    assert any("panne" in e.message for e in p.journal.filtrer(TypeEvt.MOUVEMENT))


def test_munitions_epuisees_bloquent_attaque():
    p, ids = nouvelle()
    p.unites["r1"].hex_id = ids[Axial(1, 0)]
    p.unites["b1"].stats["Munitions"] = 0
    connaitre(p, Camp.BLEU, "r1")                              # lot P0 : un tir exige une cible connue
    p.donner_ordre(Ordre("b1", "attaque", ids[Axial(1, 0)]))
    p.jouer_tour()
    assert p.unites["r1"].stats["Santé"] == 100  # aucune perte car sans munition
    assert any("munitions épuisées" in e.message for e in p.journal.filtrer(TypeEvt.ENGAGEMENT))


def test_non_superposition_alliee():
    p, ids = nouvelle()
    # Ajout d'une 2e unité bleue en (1, 0)
    p.unites["b2"] = Unite("b2", "Soutien", Camp.BLEU, "tank", ids[Axial(1, 0)])
    p.donner_ordre(Ordre("b1", "mouvement", ids[Axial(1, 0)]))
    p.jouer_tour()
    # b1 a dû s'arrêter avant d'écraser b2
    assert p.unites["b1"].hex_id != p.unites["b2"].hex_id


def test_ravitaillement_supply():
    p, ids = nouvelle()
    p.unites["b1"].stats["Munitions"] = 40
    p.unites["b1"].stats["Carburant"] = 30
    p.unites["sup"] = Unite("sup", "Ravitailleur", Camp.BLEU, "supply", ids[Axial(1, 0)])
    p.phase_suivante(); p.phase_suivante(); p.phase_suivante(); p.phase_suivante()
    p.phase_suivante()  # fin de tour -> ravitaillement
    assert p.unites["b1"].stats["Munitions"] == 65
    assert p.unites["b1"].stats["Carburant"] == 60


def test_portee_tir_direct_blindes():
    p, ids = nouvelle()
    p.unites["r1"].hex_id = ids[Axial(2, 0)]  # à 2 cases de distance (portee tank = 3)
    connaitre(p, Camp.BLEU, "r1")                              # lot P0 : un tir exige une cible connue
    p.donner_ordre(Ordre("b1", "attaque", ids[Axial(2, 0)]))
    p.jouer_tour()
    assert p.unites["r1"].stats["Santé"] < 100  # touché à 2 cases de distance !


def test_morale_dynamique():
    p, ids = nouvelle()
    # Met b1 adjacent à r1 pour déclencher un combat
    p.unites["b1"].hex_id = ids[Axial(4, 0)]
    connaitre(p, Camp.BLEU, "r1")                              # lot P0 : un tir exige une cible connue
    p.donner_ordre(Ordre("b1", "attaque", ids[Axial(5, 0)]))
    p.jouer_tour()
    # Le vainqueur ou le perdant doit avoir vu sa morale évoluer
    assert p.unites["r1"].stats["Morale"] != 100 or p.unites["b1"].stats["Morale"] != 100


def test_fow_persistant_3_etats():
    from wargame.moteur.visibilite import etats_fow
    p, ids = nouvelle()
    # Tour 1 : avancer
    p.jouer_tour()
    etat_bleu = p.percu[Camp.BLEU]
    assert len(etat_bleu.cellules_vues) > 0
    fow = etats_fow(etat_bleu, p.tour)
    assert all(statut in ("visible", "recente") for statut in fow.values())
    assert any(statut == "visible" for statut in fow.values())


def test_arbitre_deplacement_force():
    p, ids = nouvelle()
    cible = ids[Axial(2, 2)]
    assert p.arbitre_deplacer_unite("b1", cible)
    assert p.unites["b1"].hex_id == cible


def test_brouillage_electronique_ew():
    from wargame.moteur.visibilite import est_brouille, capteur_de
    p, ids = nouvelle()
    # Ajoute une unité EW rouge proche de b1
    p.unites["ew_rouge"] = Unite("ew_rouge", "Station EW", Camp.ROUGE, "ew", ids[Axial(1, 0)])
    ennemis_de_bleu = [p.unites["ew_rouge"]]
    assert est_brouille(p.unites["b1"], ennemis_de_bleu, p.terrain)
    cap_normal = capteur_de(p.unites["b1"], brouille=False)
    cap_brouille = capteur_de(p.unites["b1"], brouille=True)
    assert cap_brouille.portee_cellules <= cap_normal.portee_cellules // 2 or cap_brouille.portee_cellules == 1
    assert cap_brouille.proba_base < cap_normal.proba_base


def test_uav_endurance_consommation_et_recharge():
    p, ids = nouvelle()
    p.unites["uav_bleu"] = Unite("uav_bleu", "Drone Recon", Camp.BLEU, "air", ids[Axial(0, 0)],
                                 stats={"Santé": 100, "Endurance": 8, "Munitions": 100, "Carburant": 100})
    p.jouer_tour()
    # L'endurance a diminué d'au moins 1 après un tour complet
    assert p.unites["uav_bleu"].stats["Endurance"] < 8
    # Ravitaillement par une unité supply
    p.unites["camion"] = Unite("camion", "Logistique", Camp.BLEU, "supply", ids[Axial(0, 0)])
    p._ravitaillement()
    assert p.unites["uav_bleu"].stats["Endurance"] == 8


def test_overwatch_interception_mouvement():
    p, ids = nouvelle()
    # b1 est mis en veille (overwatch)
    p.donner_ordre(Ordre("b1", "veille", ids[Axial(2, 0)]))
    # r1 tente de traverser de (5, 0) vers (0, 0)
    p.donner_ordre(Ordre("r1", "mouvement", ids[Axial(0, 0)]))
    p.jouer_tour()
    # r1 a été intercepté par b1 pendant son déplacement (overwatch)
    assert any(e.donnees.get("overwatch") is True for e in p.journal.evenements)


def test_victoire_par_tenue_consecutive_objectif():
    g, ids = carte()
    for c in g.cells.values():
        c.setdefault("z_mean", 100.0); c.setdefault("couvert", 0.0)
    hid = ids[Axial(3, 0)]
    u = {"b1": Unite("b1", "Bataillon bleu", Camp.BLEU, "tank", hid),
         "r1": Unite("r1", "Bataillon rouge", Camp.ROUGE, "infantry", ids[Axial(5, 0)])}
    p = Partie(g, u, graine=1, objectifs={hid: 20}, tours_requis={hid: 2}, camp_objectif={hid: "blue"})

    assert p.objectif_rempli() is None
    p.jouer_tour()                      # tour 1 tenu
    assert p.objectif_rempli() is None
    assert not p.terminee()
    p.jouer_tour()                      # tour 2 tenu consécutivement -> victoire bleue
    assert p.objectif_rempli() == "blue"
    assert p.terminee()


def test_tenue_objectif_remise_a_zero_si_perte_de_controle():
    g, ids = carte()
    for c in g.cells.values():
        c.setdefault("z_mean", 100.0); c.setdefault("couvert", 0.0)
    hid = ids[Axial(3, 0)]
    u = {"b1": Unite("b1", "Bataillon bleu", Camp.BLEU, "tank", hid),
         "r1": Unite("r1", "Bataillon rouge", Camp.ROUGE, "infantry", ids[Axial(5, 0)])}
    p = Partie(g, u, graine=1, objectifs={hid: 20}, tours_requis={hid: 3}, camp_objectif={hid: "blue"})

    p.jouer_tour()
    assert p.tenue[hid] == 1
    p.unites["b1"].hex_id = ids[Axial(4, 0)]   # bleu quitte l'objectif
    p.jouer_tour()
    assert p.tenue[hid] == 0
    assert p.objectif_rempli() is None



