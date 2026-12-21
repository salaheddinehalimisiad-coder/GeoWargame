"""Rapport de RETour d'EXpérience (REX / After Action Review) au format HTML autonome et imprimable.

Contenu : métadonnées (scénario, date, durée), bilan des pertes, contrôle des objectifs,
courbe de Charge Décisionnelle Abstraite (CDA) par camp (SVG en ligne), chronologie des décisions
clés. Aucun fichier externe : le rapport s'ouvre dans n'importe quel navigateur et s'imprime en PDF.
"""
from __future__ import annotations

import html
from datetime import datetime
from pathlib import Path

from wargame.moteur.bilan import COMPOSANTES_CDA, LIBELLES_CDA, indicateurs, parametres_cda
from wargame.moteur.decisions import liste_decisions
from wargame.moteur.journal import TypeEvt

COULEURS = {"blue": "#1d4ed8", "red": "#b91c1c"}
NOMS = {"blue": "Bleu", "red": "Rouge", None: "Système"}
TYPES_CLES = (TypeEvt.ORDRE, TypeEvt.DECISION, TypeEvt.EVENEMENT, TypeEvt.ENGAGEMENT, TypeEvt.PERTE)


def _image_base64(chemin) -> str:
    """Image intégrée au HTML (data URI) pour que le rapport reste un fichier unique ; vide si absente."""
    import base64
    try:
        return "data:image/png;base64," + base64.b64encode(Path(chemin).read_bytes()).decode("ascii")
    except OSError:
        return ""


def _e(x) -> str:
    return html.escape(str(x))


def _svg_cda(series: dict[str, list[dict]], largeur: int = 720, hauteur: int = 260) -> str:
    """Courbe CDA(t) des deux camps, échelle fixe 0–100."""
    mg, md, mh, mb = 44, 16, 14, 34
    tours = sorted({s["tour"] for serie in series.values() for s in serie}) or [1]
    t0, t1 = tours[0], max(tours[-1], tours[0] + 1)
    lx = lambda t: mg + (t - t0) / (t1 - t0) * (largeur - mg - md)
    ly = lambda v: mh + (1 - v / 100) * (hauteur - mh - mb)
    out = [f'<svg viewBox="0 0 {largeur} {hauteur}" width="100%" role="img" '
           f'aria-label="Courbe de Charge Décisionnelle Abstraite par tour">']
    for v in (0, 25, 50, 75, 100):
        y = ly(v)
        out.append(f'<line x1="{mg}" x2="{largeur - md}" y1="{y:.1f}" y2="{y:.1f}" stroke="#e5e7eb"/>'
                   f'<text x="{mg - 6}" y="{y + 4:.1f}" text-anchor="end" class="ax">{v}</text>')
    pas = max(1, len(tours) // 12)
    for t in tours[::pas]:
        out.append(f'<text x="{lx(t):.1f}" y="{hauteur - mb + 16}" text-anchor="middle" class="ax">T{t}</text>')
    out.append(f'<text x="{(largeur + mg) / 2:.0f}" y="{hauteur - 4}" text-anchor="middle" class="ax">Tour</text>')
    for camp, serie in series.items():
        if not serie:
            continue
        pts = " ".join(f"{lx(s['tour']):.1f},{ly(s['cda']):.1f}" for s in serie)
        c = COULEURS[camp]
        out.append(f'<polyline points="{pts}" fill="none" stroke="{c}" stroke-width="2.2" stroke-linejoin="round"/>')
        for s in serie:
            out.append(f'<circle cx="{lx(s["tour"]):.1f}" cy="{ly(s["cda"]):.1f}" r="3" fill="{c}">'
                       f'<title>{NOMS[camp]} · T{s["tour"]} : CDA {s["cda"]}</title></circle>')
    out.append("</svg>")
    return "".join(out)


def _chronologie(partie, max_lignes: int = 400) -> list:
    evts = [e for e in partie.journal.evenements
            if e.type in TYPES_CLES or (e.type == TypeEvt.SYSTEME and ("Objectif" in e.message or "Arbitre" in e.message))]
    return evts[:max_lignes], max(0, len(evts) - max_lignes)


def generer_rapport_rex(partie, chemin_fichier_html, nom_scenario: str | None = None,
                        date: datetime | None = None, objectifs_pedagogiques: list | None = None) -> Path:
    """Écrit le rapport REX HTML et renvoie son chemin."""
    chemin = Path(chemin_fichier_html)
    date = date or datetime.now()
    ind = indicateurs(partie)
    tours_joues = max(0, partie.tour - 1 if partie.phase.value == "ordres" else partie.tour)
    duree_min = tours_joues * partie.minutes_par_tour
    controle = partie.controle_objectifs()
    vainqueur = partie.objectif_rempli()
    titre = nom_scenario or getattr(partie, "nom_scenario", None) or "Scénario"

    # --- pertes
    lignes_pertes = []
    for camp in ("blue", "red"):
        d = ind[camp]
        lignes_pertes.append(
            f"<tr><th style='color:{COULEURS[camp]}'>{NOMS[camp]}</th><td>{d['unites_initiales']}</td>"
            f"<td>{d['unites_detruites']}</td><td>{d['sante_moyenne']} %</td><td>{d['engagements']}</td>"
            f"<td>{d['detections']}</td><td>{d['ordres']}</td><td>{d['cda']}</td><td>{d['cda_max']}</td></tr>")
    detail = []
    for u in sorted(partie.unites.values(), key=lambda u: (u.camp.value, u.nom)):
        s = u.stats
        etat = "Détruite" if s.get("Santé", 100) <= 0 else "Active"
        ss = ", ".join(k for k, v in u.sous_systemes.items() if v < 50) if u.motorisee else ""
        detail.append(f"<tr class='{ 'kia' if etat == 'Détruite' else ''}'><td style='color:{COULEURS[u.camp.value]}'>"
                      f"{_e(u.nom)}</td><td>{_e(u.type)}</td><td>{etat}</td><td>{s.get('Santé', 100):.0f}</td>"
                      f"<td>{s.get('Morale', 100):.0f}</td><td>{s.get('Munitions', 100):.0f}</td>"
                      f"<td>{s.get('Carburant', 100):.0f}</td><td>{_e(ss) or '—'}</td></tr>")

    # --- objectifs
    obj = []
    for hid, val in partie.objectifs.items():
        det = controle.get(hid)
        req = partie.tours_requis.get(hid, 0)
        obj.append(f"<tr><td>Cellule {hid}</td><td>{val}</td>"
                   f"<td style='color:{COULEURS.get(det, '#6b7280')}'>{NOMS.get(det, 'Neutre') if det else 'Non tenu'}</td>"
                   f"<td>{_e(partie.camp_objectif.get(hid, '—'))}</td>"
                   f"<td>{f'{partie.tenue.get(hid, 0)}/{req}' if req else '—'}</td></tr>")

    # --- CDA détaillée
    cda_rows = []
    for camp in ("blue", "red"):
        for s in ind[camp]["cda_serie"]:
            cda_rows.append(f"<tr><td style='color:{COULEURS[camp]}'>{NOMS[camp]}</td><td>T{s['tour']}</td>"
                            + "".join(f"<td>{s[k]:.2f}</td>" for k in COMPOSANTES_CDA)
                            + f"<td><b>{s['cda']}</b></td></tr>")

    # --- chronologie
    evts, tronques = _chronologie(partie)
    chrono = []
    for e in evts:
        chrono.append(f"<tr class='t-{e.type.value}'><td>T{e.tour:02d}</td><td>{_e(e.phase)}</td>"
                      f"<td style='color:{COULEURS.get(e.camp, '#374151')}'>{NOMS.get(e.camp, e.camp)}</td>"
                      f"<td>{_e(e.type.value)}</td><td>{_e(e.message)}</td></tr>")

    issue = (f"Victoire {NOMS.get(vainqueur, vainqueur)} (tenue d'objectif)" if vainqueur else
             "Partie terminée" if partie.terminee() else "Partie en cours")
    res = getattr(partie, "resultat_final", None)
    if res is not None:                    # forfait : prime sur toute lecture militaire (indépendant du rapport de force)
        issue = ("DOUBLE FORFAIT — AUCUN VAINQUEUR" if res.type == "double_forfait" else
                 f"Victoire {NOMS.get(res.vainqueur, res.vainqueur)} par forfait — {res.motif}")
    # --- délais de décision : expirations, avertissements, double expiration, forfait (journal Arbitre complet)
    delais_rows = []
    for e in partie.journal.evenements:
        d = e.donnees
        if not (d.get("delai_depasse") or d.get("avertissement_expiration") or d.get("double_expiration")
                or d.get("resultat_final") or d.get("reconnaissance_expiration") or d.get("reconnaissance_resultat")):
            continue
        heure = d.get("expiree_a") or d.get("fin_a") or d.get("reconnue_a") or d.get("reconnu_a") or ""
        delais_rows.append(f"<tr><td>T{e.tour:02d}</td><td>{_e(e.phase)}</td>"
                           f"<td style='color:{COULEURS.get(e.camp, '#374151')}'>{NOMS.get(e.camp, e.camp or '—')}</td>"
                           f"<td>{_e(heure)}</td><td>{_e(d.get('expirations', ''))}</td><td>{_e(e.message)}</td></tr>")
    w, sat = parametres_cda(partie)
    from wargame.moteur.pedagogie import analyser_ecarts, taux_atteinte
    objs = objectifs_pedagogiques if objectifs_pedagogiques is not None else getattr(partie, 'objectifs_pedagogiques', [])
    ecarts = analyser_ecarts(partie, objs) if objs else []
    def _mesure(r):                     # valeur mesurée, ou contexte explicite (ex. « 0 dépassement sur 14 phases »)
        return _e(r["contexte"]) if r["contexte"] else f"{r['valeur']:g}{_e(r['unite'])}"

    def _etat(r):                       # provisoire : la partie n'est pas terminée, le résultat peut encore changer
        if r.get("non_evaluable"):      # aucune donnée : ni atteint ni manqué (raison dans la colonne Mesuré)
            return ("◌", "#6b7280")
        return ("⏳", "#6b7280") if r["provisoire"] else (("✔", "#047857") if r["atteint"] else ("✘", "#b91c1c"))

    def _ecart(r):
        return "—" if r["ecart"] is None else f"{r['ecart']:+g}"
    evaluables = [r for r in ecarts if not r.get("non_evaluable")]
    n_non_eval = len(ecarts) - len(evaluables)
    peda_rows = ''.join(
        f"<tr><td>{_etat(r)[0]}</td><td>{_e(r['intitule'])}<br><span class='note'>{_e(r['definition'])} "
        f"Période : {_e(r['libelle_periode'])}{' — résultat provisoire (partie en cours)' if r['provisoire'] else ''}.</span></td>"
        f"<td>{_mesure(r)}</td>"
        f"<td>{_e(r['comparateur'])} {r['seuil']:g}{_e(r['unite'])}</td>"
        f"<td style='color:{_etat(r)[1]}'><b>{_ecart(r)}</b></td>"
        f"<td class='note'>{_e(r['statut'])}</td></tr>" for r in ecarts)
    dec_rows = []
    for d in liste_decisions(partie):
        opts = ", ".join(f"{o.get('libelle', o.get('code'))}" + (f" ({o['score']:.0f})" if o.get('score') is not None else "")
                         for o in d['options']) or '—'
        sit = d['situation']
        dec_rows.append(f"<tr><td>T{d['tour']:02d}</td><td style='color:{COULEURS.get(d['camp'], '#374151')}'>"
                        f"{NOMS.get(d['camp'], d['camp'])}</td><td>{_e(d['acteur'] or '—')}</td>"
                        f"<td>{_e(d['heure_debut'])} → {_e(d['heure_validation'])}"
                        + (f"<br><span class='note'>{d['duree_s']:.0f} s de réflexion</span>" if d['duree_s'] is not None else "")
                        + f"</td><td>{_e(sit.get('unites_amies_actives', '—'))} unités · {_e(sit.get('contacts', '—'))} contacts</td>"
                        f"<td>{_e(opts)}</td><td><b>{_e(d['choix'] or '—')}</b></td><td>{_e(d['resultat'])}</td></tr>")
    from wargame.config import INSIGNE_ANP, LOGO_PNG
    src_insigne, src_logo = _image_base64(INSIGNE_ANP), _image_base64(LOGO_PNG)
    img_insigne = f'<img src="{src_insigne}" alt="Insigne de l&#39;ANP">' if src_insigne else ""
    img_logo = f'<img src="{src_logo}" alt="Logo Al Qarar">' if src_logo else ""
    doc = f"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>REX — {_e(titre)}</title>
<style>
:root {{ --ink:#111827; --muted:#6b7280; --line:#e5e7eb; --bleu:#1d4ed8; --rouge:#b91c1c; --or:#b45309; }}
body {{ font-family:'Segoe UI',Inter,Arial,sans-serif; color:var(--ink); background:#fff; margin:0; padding:24px 32px; max-width:1100px; }}
header {{ border-bottom:3px solid var(--ink); padding-bottom:10px; margin-bottom:18px;
  display:flex; align-items:center; gap:18px; }}
header .titres {{ flex:1; text-align:center; }}
header img {{ height:92px; width:auto; object-fit:contain; }}
.classif {{ font-family:Consolas,monospace; font-size:11px; letter-spacing:2px; color:var(--or); }}
h1 {{ margin:4px 0; font-size:24px; }} h2 {{ font-size:16px; text-transform:uppercase; letter-spacing:1px;
  border-bottom:1px solid var(--line); padding-bottom:4px; margin-top:28px; }}
.meta {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:8px 18px; font-size:13px; }}
.meta b {{ display:block; color:var(--muted); font-weight:600; font-size:11px; text-transform:uppercase; }}
.meta span {{ font-family:Consolas,monospace; }}
table {{ border-collapse:collapse; width:100%; font-size:12.5px; margin-top:6px; }}
th, td {{ border-bottom:1px solid var(--line); padding:5px 8px; text-align:left; vertical-align:top; }}
thead th {{ background:#f3f4f6; font-size:11px; text-transform:uppercase; letter-spacing:.5px; }}
td {{ font-variant-numeric:tabular-nums; }} tr.kia td {{ color:var(--muted); text-decoration:line-through; }}
tr.t-perte td {{ background:#fef2f2; }} tr.t-engagement td:nth-child(4) {{ color:var(--rouge); }}
.ax {{ font-size:11px; fill:#6b7280; font-family:Consolas,monospace; }}
.legende span {{ display:inline-block; margin-right:16px; font-size:12px; }}
.legende i {{ display:inline-block; width:18px; height:3px; vertical-align:middle; margin-right:6px; }}
.note {{ color:var(--muted); font-size:12px; }}
footer {{ margin-top:30px; border-top:1px solid var(--line); padding-top:8px; font-size:11px; color:var(--muted); }}
@media print {{ body {{ padding:0; }} h2 {{ break-after:avoid; }} tr {{ break-inside:avoid; }} }}
</style></head><body>
<header>{img_insigne}<div class="titres"><div class="classif">EXERCICE — DIFFUSION RESTREINTE À LA FORMATION</div>
<h1>Rapport de retour d'expérience (REX / AAR)</h1>
<div class="note">Al Qarar — système tactique d'aide à la décision — {_e(titre)}</div></div>{img_logo}</header>
<section class="meta">
<div><b>Scénario</b><span>{_e(titre)}</span></div>
<div><b>Date du rapport</b><span>{date:%d/%m/%Y %H:%M}</span></div>
<div><b>Tours joués</b><span>{tours_joues} / {partie.tour_max}</span></div>
<div><b>Durée simulée</b><span>{duree_min // 60} h {duree_min % 60:02d}</span></div>
<div><b>Horloge finale</b><span>{_e(partie.heure)}</span></div>
<div><b>Issue</b><span>{_e(issue)}</span></div>
<div><b>Événements journalisés</b><span>{len(partie.journal.evenements)}</span></div>
<div><b>Intégrité du scénario (SHA-256)</b><span style="font-size:10px">{_e(next((e.donnees['empreinte_sha256'] for e in partie.journal.evenements if 'empreinte_sha256' in e.donnees), '—'))}</span></div>
</section>

<h2>1. Bilan des pertes et de l'activité</h2>
<table><thead><tr><th>Camp</th><th>Unités engagées</th><th>Détruites</th><th>Santé moy.</th><th>Engagements</th>
<th>Détections</th><th>Ordres</th><th>CDA moy.</th><th>CDA pic</th></tr></thead><tbody>{''.join(lignes_pertes)}</tbody></table>
<details open><summary class="note">État final détaillé des unités</summary>
<table><thead><tr><th>Unité</th><th>Type</th><th>État</th><th>Santé</th><th>Moral</th><th>Mun.</th><th>Carb.</th>
<th>Sous-systèmes touchés</th></tr></thead><tbody>{''.join(detail)}</tbody></table></details>

<h2>2. Contrôle des objectifs</h2>
{f"<table><thead><tr><th>Objectif</th><th>Valeur</th><th>Détenteur final</th><th>Camp requis</th><th>Tenue</th></tr></thead><tbody>{''.join(obj)}</tbody></table>" if obj else '<p class="note">Aucun objectif défini dans ce scénario.</p>'}

<h2>3. Charge Décisionnelle Abstraite (CDA)</h2>
<p class="note">CDA(t) = 100 · [ {' + '.join(f"{w[k]:.2f}·{LIBELLES_CDA[k]}" for k in COMPOSANTES_CDA)} ] —
composantes normalisées sur [0,1] (saturations : {', '.join(f'{k} {v:g}' for k, v in sat.items())}) ; indicateur de
simulation, non clinique (CdC § 9.1).</p>
<div class="legende"><span><i style="background:var(--bleu)"></i>Bleu</span><span><i style="background:var(--rouge)"></i>Rouge</span></div>
{_svg_cda({c: ind[c]['cda_serie'] for c in ('blue', 'red')})}
<details><summary class="note">Composantes par tour</summary>
<table><thead><tr><th>Camp</th><th>Tour</th>{''.join(f'<th>{LIBELLES_CDA[k]}</th>' for k in COMPOSANTES_CDA)}<th>CDA</th></tr></thead>
<tbody>{''.join(cda_rows)}</tbody></table></details>

<h2>4. Analyse des écarts par rapport aux objectifs pédagogiques (CdC § 14)</h2>
{f'''<p class="note">{f'Objectifs atteints définitivement : <b>{taux_atteinte(ecarts):.0f} %</b> ({sum(r["atteint"] and not r["provisoire"] for r in evaluables)}/{len(evaluables)} objectif(s) évaluable(s))' if evaluables else "Aucun objectif évaluable"}{f" ; {n_non_eval} non évaluable(s), faute de données (raison indiquée), exclu(s) du taux" if n_non_eval else ""}{f" ; {sum(r['provisoire'] for r in ecarts)} en cours d'évaluation (partie non terminée)" if any(r["provisoire"] for r in ecarts) else ""}. Chaque valeur est mesurée sur les traces de la session.</p>
<table><thead><tr><th></th><th>Objectif</th><th>Mesuré</th><th>Attendu</th><th>Écart</th><th>Statut du seuil</th></tr></thead><tbody>{peda_rows}</tbody></table>''' if ecarts else '<p class="note">Aucun objectif pédagogique défini dans ce scénario.</p>'}

<h2>5. Décisions principales (CdC § 9)</h2>
<table><thead><tr><th>Tour</th><th>Camp</th><th>Acteur</th><th>Début → validation</th><th>Situation perçue</th>
<th>Options envisagées (score)</th><th>Option retenue</th><th>Résultat observé</th></tr></thead>
<tbody>{''.join(dec_rows) or '<tr><td colspan="8" class="note">Aucune décision validée au cours de la session.</td></tr>'}</tbody></table>

<h2>6. Délais de décision et forfait</h2>
{f"<p class='note'><b>{_e(issue)}</b></p>" if res is not None else ''}
{f"<table><thead><tr><th>Tour</th><th>Phase</th><th>Camp</th><th>Heure serveur</th><th>Expirations</th><th>Événement</th></tr></thead><tbody>{''.join(delais_rows)}</tbody></table>" if delais_rows else '<p class="note">Aucun délai de décision expiré au cours de la session.</p>'}

<h2>7. Chronologie des événements clés</h2>
<table><thead><tr><th>Tour</th><th>Phase</th><th>Camp</th><th>Type</th><th>Événement</th></tr></thead>
<tbody>{''.join(chrono) or '<tr><td colspan="5" class="note">Aucune décision enregistrée.</td></tr>'}</tbody></table>
{f'<p class="note">… {tronques} événement(s) supplémentaire(s) non affiché(s) — voir l’export JSON du journal.</p>' if tronques else ''}

<footer>Généré automatiquement le {date:%d/%m/%Y à %H:%M} par le module REX du wargame (SIAD).</footer>
</body></html>
"""
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(doc, encoding="utf-8")
    return chemin
