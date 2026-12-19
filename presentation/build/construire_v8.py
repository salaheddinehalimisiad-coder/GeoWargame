"""Présentation de soutenance v8 — Al Qarar, selon le plan imposé, contenu tiré du code.
Généré par assemblage : _socle_v8.py (graphisme) + contenu_v8.py (diapositives).
Usage : python presentation/build/construire_v8.py"""

import copy, math, re
from pathlib import Path
from lxml import etree
from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.oxml.ns import qn
from pptx.enum.dml import MSO_LINE

ICI = Path(__file__).resolve().parents[1]
RACINE = ICI.parent
A7 = ICI / "assets_v7"
CAP = ICI / "captures_v7"
V6M = Path(r"C:\Users\salah\AppData\Local\Temp\claude\v6x\ppt\media")
LOGO = RACINE / "app" / "wargame" / "assets" / "logo" / "al_qarar_512.png"
SORTIE = ICI / "Al_Qarar_soutenance_v8.pptx"
FIG = ICI / "figures_v8"

# ---------------------------------------------------------------- palette & polices
NUIT = RGBColor(0x07, 0x0B, 0x12)
CARTE = RGBColor(0x0F, 0x18, 0x26)
CARTE2 = RGBColor(0x13, 0x1F, 0x31)
BORD = RGBColor(0x26, 0x37, 0x50)
OR = RGBColor(0xC9, 0xA2, 0x4B)
OR_CLAIR = RGBColor(0xE6, 0xC7, 0x7A)
VERT = RGBColor(0x2F, 0xBF, 0x71)
VERT_F = RGBColor(0x1F, 0x7A, 0x4D)
BLEU = RGBColor(0x4C, 0x9A, 0xFF)
ROUGE = RGBColor(0xEF, 0x4B, 0x4B)
BLANC = RGBColor(0xF2, 0xF5, 0xFA)
TEXTE = RGBColor(0xC9, 0xD3, 0xE0)
GRIS = RGBColor(0x8A, 0x9B, 0xB2)
TITRE_F = "Bahnschrift"
TITRE_FC = "Bahnschrift SemiBold"
CORPS_F = "Segoe UI"
CORPS_FS = "Segoe UI Semibold"

SECTIONS = ["Contexte et problématique", "Concepts et définitions", "Modélisation numérique du champ de bataille",
            "Modélisation des formations militaires", "Conception de la plateforme de jeu", "Conclusion et perspectives"]

prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
VIDE = prs.slide_layouts[6]
W, H = 13.333, 7.5
TOTAL = 48
notes_v6 = [s.notes_slide.notes_text_frame.text if s.has_notes_slide else ""
            for s in Presentation(ICI / "Wargame_soutenance_v6.pptx").slides]


# ---------------------------------------------------------------- utilitaires bas niveau
def alpha(forme, valeur):
    sf = forme.fill._xPr.find(qn("a:solidFill"))
    clr = sf[0]
    for a in clr.findall(qn("a:alpha")):
        clr.remove(a)
    etree.SubElement(clr, qn("a:alpha")).set("val", str(int(valeur * 1000)))


def rect(sl, x, y, w, h, couleur=CARTE, transp=None, bord=None, ep=0.75, arrondi=None, nom=None, forme=None):
    f = sl.shapes.add_shape(forme or (MSO_SHAPE.ROUNDED_RECTANGLE if arrondi else MSO_SHAPE.RECTANGLE),
                            Inches(x), Inches(y), Inches(w), Inches(h))
    if arrondi is not None and (forme is None):
        f.adjustments[0] = arrondi
    if couleur is None:
        f.fill.background()
    else:
        f.fill.solid(); f.fill.fore_color.rgb = couleur
        if transp is not None:
            alpha(f, transp)
    if bord is None:
        f.line.fill.background()
    else:
        f.line.color.rgb = bord; f.line.width = Pt(ep)
    f.shadow.inherit = False
    if nom:
        f.name = nom
    f.text_frame.text = ""
    return f


def degrade(forme, c1, c2, angle=90):
    forme.fill.gradient(); forme.fill.gradient_angle = angle
    st = forme.fill.gradient_stops
    st[0].color.rgb = c1; st[0].position = 0
    st[1].color.rgb = c2; st[1].position = 1.0


def lueur_texte(run, couleur="C9A24B", rayon=8, a=45):
    rPr = run._r.get_or_add_rPr()
    eff = etree.Element(qn("a:effectLst"))
    latin = rPr.find(qn("a:latin"))
    (latin.addprevious(eff) if latin is not None else rPr.append(eff))
    g = etree.SubElement(eff, qn("a:glow")); g.set("rad", str(int(rayon * 12700)))
    c = etree.SubElement(g, qn("a:srgbClr")); c.set("val", couleur)
    etree.SubElement(c, qn("a:alpha")).set("val", str(a * 1000))


def contour_texte(run, couleur="C9A24B", ep=1.25):
    rPr = run._r.get_or_add_rPr()
    ln = etree.Element(qn("a:ln")); ln.set("w", str(int(ep * 12700)))
    sf = etree.SubElement(ln, qn("a:solidFill")); etree.SubElement(sf, qn("a:srgbClr")).set("val", couleur)
    rPr.insert(0, ln)
    for el in rPr.findall(qn("a:solidFill")):
        rPr.remove(el)
    nf = etree.Element(qn("a:noFill")); rPr.insert(1, nf)


def texte(sl, x, y, w, h, contenu, taille=14, couleur=TEXTE, police=CORPS_F, gras=False, align=PP_ALIGN.LEFT,
          ancre=MSO_ANCHOR.TOP, espacement=None, interligne=None, nom=None, apres=0, italique=False):
    """contenu : str, ou liste de paragraphes ; un paragraphe = str ou liste de segments (texte, {options})."""
    b = sl.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    if nom:
        b.name = nom
    tf = b.text_frame; tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = ancre
    paras = contenu if isinstance(contenu, list) else [contenu]
    for i, p in enumerate(paras):
        par = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        par.alignment = align
        if interligne:
            par.line_spacing = interligne
        par.space_after = Pt(apres)
        segs = p if isinstance(p, list) else [(p, {})]
        for seg in segs:
            t, o = (seg, {}) if isinstance(seg, str) else seg
            r = par.add_run(); r.text = t
            f = r.font
            f.size = Pt(o.get("taille", taille)); f.name = o.get("police", police)
            f.bold = o.get("gras", gras); f.italic = o.get("italique", italique)
            f.color.rgb = o.get("couleur", couleur)
            esp = o.get("espacement", espacement)
            if esp is not None:
                r._r.get_or_add_rPr().set("spc", str(int(esp * 100)))
    return b


def image(sl, chemin, x, y, w, h, mode="contenir", nom=None):
    from PIL import Image as PI
    iw, ih = PI.open(chemin).size
    if mode == "contenir":
        s = min(w / iw, h / ih); ww, hh = iw * s, ih * s
        p = sl.shapes.add_picture(str(chemin), Inches(x + (w - ww) / 2), Inches(y + (h - hh) / 2), Inches(ww), Inches(hh))
    else:  # remplir (recadrage)
        p = sl.shapes.add_picture(str(chemin), Inches(x), Inches(y), Inches(w), Inches(h))
        r_img, r_box = iw / ih, w / h
        if r_img > r_box:
            c = (1 - r_box / r_img) / 2; p.crop_left = p.crop_right = c
        else:
            c = (1 - r_img / r_box) / 2; p.crop_top = p.crop_bottom = c
    if nom:
        p.name = nom
    return p


def hexagone(sl, cx, cy, r, couleur=None, bord=OR, ep=1.25, transp=None, nom=None, txt=None, taille=14, coul_txt=OR,
             police=TITRE_FC):
    f = rect(sl, cx - r, cy - r * 0.866, 2 * r, 2 * r * 0.866, couleur=couleur, transp=transp, bord=bord, ep=ep,
             forme=MSO_SHAPE.HEXAGON, nom=nom)
    f.adjustments[0] = 0.25
    if txt is not None:
        tf = f.text_frame; tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = tf.paragraphs[0]; p.alignment = PP_ALIGN.CENTER
        r_ = p.add_run(); r_.text = txt
        r_.font.size = Pt(taille); r_.font.name = police; r_.font.color.rgb = coul_txt; r_.font.bold = False
    return f


# ---------------------------------------------------------------- transitions & animations
NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
TRANS = ('<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
         'xmlns:p159="http://schemas.microsoft.com/office/powerpoint/2015/09/main"><mc:Choice Requires="p159">'
         '<p:transition xmlns:p="%s" xmlns:p14="http://schemas.microsoft.com/office/powerpoint/2010/main" '
         'spd="slow" p14:dur="%d"><p159:morph option="byObject"/></p:transition></mc:Choice><mc:Fallback>'
         '<p:transition xmlns:p="%s" spd="slow"><p:fade/></p:transition></mc:Fallback></mc:AlternateContent>')


def transition(sl, duree=900):
    el = etree.fromstring(TRANS % (NS_P, duree, NS_P))
    sld = sl._element
    clr = sld.find(qn("p:clrMapOvr"))
    clr.addnext(el)


def animer(sl, formes, debut=250, pas=140, duree=450):
    """Apparition automatique (fondu) des formes, l'une après l'autre, juste après la transition."""
    if not formes:
        return
    ids = iter(range(5, 10000))
    effets = []
    for k, f in enumerate(formes):
        sid = f.shape_id
        a, b, c = next(ids), next(ids), next(ids)
        effets.append(
            f'<p:par><p:cTn id="{a}" presetID="10" presetClass="entr" presetSubtype="0" fill="hold" nodeType="withEffect">'
            f'<p:stCondLst><p:cond delay="{debut + k * pas}"/></p:stCondLst><p:childTnLst>'
            f'<p:set><p:cBhvr><p:cTn id="{b}" dur="1" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst></p:cTn>'
            f'<p:tgtEl><p:spTgt spid="{sid}"/></p:tgtEl><p:attrNameLst><p:attrName>style.visibility</p:attrName></p:attrNameLst>'
            f'</p:cBhvr><p:to><p:strVal val="visible"/></p:to></p:set>'
            f'<p:animEffect transition="in" filter="fade"><p:cBhvr><p:cTn id="{c}" dur="{duree}"/>'
            f'<p:tgtEl><p:spTgt spid="{sid}"/></p:tgtEl></p:cBhvr></p:animEffect></p:childTnLst></p:cTn></p:par>')
    xml = (f'<p:timing xmlns:p="{NS_P}"><p:tnLst><p:par><p:cTn id="1" dur="indefinite" restart="never" nodeType="tmRoot"><p:childTnLst>'
           '<p:seq concurrent="1" nextAc="seek"><p:cTn id="2" dur="indefinite" nodeType="mainSeq"><p:childTnLst>'
           '<p:par><p:cTn id="3" fill="hold"><p:stCondLst><p:cond delay="indefinite"/><p:cond evt="onBegin" delay="0"><p:tn val="2"/></p:cond></p:stCondLst><p:childTnLst>'
           '<p:par><p:cTn id="4" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst>'
           + "".join(effets) +
           '</p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn>'
           '<p:prevCondLst><p:cond evt="onPrev" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:prevCondLst>'
           '<p:nextCondLst><p:cond evt="onNext" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:nextCondLst></p:seq>'
           '</p:childTnLst></p:cTn></p:par></p:tnLst></p:timing>')
    sl._element.append(etree.fromstring(xml))


# ---------------------------------------------------------------- gabarits
num = [0]


def nouvelle(fond=A7 / "fond.png", note=""):
    sl = prs.slides.add_slide(VIDE)
    num[0] += 1
    image(sl, fond, 0, 0, W, H, mode="remplir", nom="!!fond" if fond == A7 / "fond.png" else "fond_photo")
    sl.notes_slide.notes_text_frame.text = note
    return sl


def pied(sl):
    image(sl, LOGO, 0.42, 6.93, 0.36, 0.36, nom="!!logo_pied")
    texte(sl, 0.86, 7.0, 6, 0.25, [[("AL QARAR", {"police": TITRE_FC, "couleur": OR, "espacement": 2, "taille": 9}),
                                    ("   ·   Wargame d'entraînement à la prise de décision   ·   EMP 2026-2027",
                                     {"couleur": GRIS, "taille": 9})]], nom="!!pied")
    texte(sl, W - 1.6, 6.98, 1.15, 0.3, [[(f"{num[0]:02d}", {"police": TITRE_FC, "couleur": BLANC, "taille": 12}),
                                          (f" / {TOTAL}", {"police": TITRE_F, "couleur": GRIS, "taille": 10})]],
          align=PP_ALIGN.RIGHT, nom="!!page")


def entete(sl, sec, titre, sous=None):
    hexagone(sl, 0.78, 0.66, 0.30, couleur=NUIT, transp=None, bord=OR, ep=1.5, nom="!!sec_hex",
             txt=f"{sec:02d}", taille=13)
    texte(sl, 1.22, 0.44, 9, 0.3, SECTIONS[sec - 1].upper(), taille=10.5, couleur=OR, police=TITRE_FC,
          espacement=3, nom="!!sec_tag")
    texte(sl, 1.22, 0.70, 11.4, 0.7, titre, taille=29, couleur=BLANC, police=TITRE_FC, nom="!!titre")
    rect(sl, 1.24, 1.42, 0.9, 0.045, couleur=OR, nom="!!trait")
    rect(sl, 2.2, 1.43, 10.6, 0.012, couleur=BORD, nom="!!trait2")
    if sous:
        texte(sl, 1.22, 1.55, 11.4, 0.4, sous, taille=14, couleur=GRIS)
    pied(sl)


def carte(sl, x, y, w, h, accent=OR, transp=78):
    c = rect(sl, x, y, w, h, couleur=CARTE, transp=transp, bord=BORD, ep=0.75, arrondi=0.06)
    a = rect(sl, x, y + 0.18, 0.05, h - 0.36, couleur=accent)
    return c, a


def groupe(sl, formes):
    """Regroupe des formes pour les animer ensemble."""
    g = sl.shapes.add_group_shape(formes)
    return g


def panneau_image(sl, chemin, x, y, w, h, clair=False, legende=None):
    if clair:
        fond = rect(sl, x, y, w, h, couleur=RGBColor(0xEE, 0xF2, 0xF7), bord=OR, ep=1, arrondi=0.03)
        pad = 0.15
        im = image(sl, chemin, x + pad, y + pad, w - 2 * pad, h - 2 * pad)
    else:
        fond = rect(sl, x - 0.06, y - 0.06, w + 0.12, h + 0.12, couleur=CARTE, bord=BORD, ep=0.75, arrondi=0.03)
        im = image(sl, chemin, x, y, w, h)
    el = [fond, im]
    if legende:
        el.append(texte(sl, x, y + h + 0.12, w, 0.3, legende, taille=11, couleur=GRIS, align=PP_ALIGN.CENTER,
                        italique=True))
    return el


def puces_hex(sl, items, x, y, w, pas=0.82, taille=15):
    """Liste à badges hexagonaux numérotés ; item = (gras, suite) ou str."""
    out = []
    for k, it in enumerate(items):
        yy = y + k * pas
        h_ = hexagone(sl, x + 0.26, yy + 0.24, 0.24, couleur=NUIT, bord=OR, ep=1.25, txt=f"{k + 1}", taille=12)
        if isinstance(it, tuple):
            contenu = [[(it[0] + " ", {"police": CORPS_FS, "couleur": BLANC}), (it[1], {})]]
        else:
            contenu = it
        t = texte(sl, x + 0.72, yy + 0.02, w - 0.72, pas, contenu, taille=taille, couleur=TEXTE, interligne=1.05)
        out.append(groupe(sl, [h_, t]))
    return out


def grille_cartes(sl, items, x, y, w, h, cols, accent=OR, taille_t=16, taille_c=12.5, gap=0.22):
    rows = math.ceil(len(items) / cols)
    cw = (w - gap * (cols - 1)) / cols; ch = (h - gap * (rows - 1)) / rows
    out = []
    for k, it in enumerate(items):
        titre, corps = it[0], it[1]
        acc = it[2] if len(it) > 2 else accent
        r, c = divmod(k, cols)
        if r == rows - 1 and len(items) % cols:
            dec = (cols - len(items) % cols) * (cw + gap) / 2
        else:
            dec = 0
        xx = x + c * (cw + gap) + dec; yy = y + r * (ch + gap)
        fond, barre = carte(sl, xx, yy, cw, ch, accent=acc)
        t1 = texte(sl, xx + 0.28, yy + 0.22, cw - 0.45, 0.45, titre, taille=taille_t, couleur=BLANC, police=TITRE_FC)
        t2 = texte(sl, xx + 0.28, yy + 0.22 + taille_t / 72 * 1.55, cw - 0.45, ch - 0.7, corps, taille=taille_c,
                   couleur=TEXTE, interligne=1.08)
        out.append(groupe(sl, [fond, barre, t1, t2]))
    return out


def tableau(sl, entetes, lignes, x, y, w, h, largeurs=None, taille=12):
    t = sl.shapes.add_table(len(lignes) + 1, len(entetes), Inches(x), Inches(y), Inches(w), Inches(h))
    tbl = t.table
    tbl._tbl.tblPr.find(qn("a:tableStyleId")).text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"
    if largeurs:
        for i, lw in enumerate(largeurs):
            tbl.columns[i].width = Inches(lw)
    for r in range(len(lignes) + 1):
        for c in range(len(entetes)):
            cell = tbl.cell(r, c)
            val = entetes[c] if r == 0 else lignes[r - 1][c]
            cell.fill.solid()
            cell.fill.fore_color.rgb = RGBColor(0x1A, 0x16, 0x0C) if r == 0 else (CARTE if r % 2 else CARTE2)
            cell.margin_left = cell.margin_right = Inches(0.12)
            cell.margin_top = cell.margin_bottom = Inches(0.05)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            tf = cell.text_frame; tf.word_wrap = True
            p = tf.paragraphs[0]; p.text = ""
            run = p.add_run(); run.text = val
            run.font.size = Pt(taille if r else taille - 0.5)
            run.font.name = TITRE_FC if r == 0 else (CORPS_FS if c == 0 else CORPS_F)
            run.font.color.rgb = OR if r == 0 else (BLANC if c == 0 else TEXTE)
            if r == 0:
                run._r.get_or_add_rPr().set("spc", "100")
    return t


def diviseur(sec, fond, programme, note=""):
    sl = nouvelle(fond, note)
    image(sl, LOGO, 0.6, 0.5, 0.5, 0.5, nom="!!logo_pied")
    texte(sl, 1.25, 0.6, 6, 0.3, "AL QARAR", taille=12, couleur=OR, police=TITRE_FC, espacement=4)
    grand = texte(sl, 0.55, 1.35, 6, 2.6, [[(f"{sec:02d}", {})]], taille=190, couleur=OR, police=TITRE_F, nom="!!sec_num")
    contour_texte(grand.text_frame.paragraphs[0].runs[0], ep=2)
    tag = texte(sl, 0.75, 4.05, 8, 0.4, f"PARTIE {sec:02d} / 06", taille=13, couleur=OR, police=TITRE_FC, espacement=6,
                nom="!!sec_tag")
    titre = texte(sl, 0.72, 4.45, 7.8, 1.4, SECTIONS[sec - 1], taille=40, couleur=BLANC, police=TITRE_FC,
                  interligne=0.95, nom="!!titre")
    trait = rect(sl, 0.75, 5.95, 0.9, 0.05, couleur=OR, nom="!!trait")
    prog = texte(sl, 0.75, 6.15, 7.5, 1.0,
                 [[("AU PROGRAMME   ", {"police": TITRE_FC, "couleur": OR, "espacement": 2, "taille": 10}),
                   ("  ·  ".join(programme), {"couleur": TEXTE, "taille": 11})]], interligne=1.2)
    pg = texte(sl, W - 1.6, 6.98, 1.15, 0.3, [[(f"{num[0]:02d}", {"police": TITRE_FC, "couleur": BLANC, "taille": 12}),
                                              (f" / {TOTAL}", {"police": TITRE_F, "couleur": GRIS, "taille": 10})]],
               align=PP_ALIGN.RIGHT, nom="!!page")
    transition(sl, 1100)
    animer(sl, [tag, titre, prog], debut=350, pas=180, duree=600)
    return sl


def fin_contenu(sl, formes, debut=300, pas=130):
    transition(sl)
    animer(sl, formes, debut=debut, pas=pas)


# ===================================================================================================
# CONTENU v8 — respecte le plan imposé (D:\Plan de la présentation.pptx) ; chaque chiffre, formule et
# figure provient du code (app/wargame) ou des données réelles du projet (GeoPackage, MNT, OSM).
# Ce fichier est concaténé au socle graphique (_socle_v8.py) par construire_v8.py.
# ===================================================================================================
VIDEO_IDX = None


def carte_titre(sl, x, y, w, h, titre, corps, acc=OR, tt=17, tc=13):
    c, a = carte(sl, x, y, w, h, accent=acc)
    t1 = texte(sl, x + 0.28, y + 0.2, w - 0.45, 0.45, titre, taille=tt, couleur=BLANC, police=TITRE_FC)
    t2 = texte(sl, x + 0.28, y + 0.2 + tt / 72 * 1.6, w - 0.45, h - 0.6, corps, taille=tc, interligne=1.08)
    return groupe(sl, [c, a, t1, t2])


def bandeau(sl, y, contenu, acc=OR, h=0.72, taille=14):
    c, a = carte(sl, 0.85, y, 11.65, h, accent=acc)
    t = texte(sl, 1.15, y + 0.04, 11.2, h - 0.08, contenu, taille=taille, ancre=MSO_ANCHOR.MIDDLE, interligne=1.05)
    return groupe(sl, [c, a, t])


def code(t):
    return (t, {"police": "Consolas", "couleur": OR_CLAIR, "taille": 11})


def fleche(sl, x, y, w=0.45, h=0.34, coul=OR):
    f = sl.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(x), Inches(y), Inches(w), Inches(h))
    f.fill.solid(); f.fill.fore_color.rgb = coul; f.line.fill.background()
    return f


# ================================================================ 1. COUVERTURE
sl = nouvelle(A7 / "div_couverture.jpg", "Présentation du projet de fin d'études : le système Al Qarar, un wargame "
              "géospatial destiné à l'entraînement à la prise de décision tactique.")
image(sl, ICI / "assets" / "mdn-embleme.png", 0.6, 0.45, 0.85, 0.85)
texte(sl, 1.6, 0.52, 7, 0.8, ["MINISTÈRE DE LA DÉFENSE NATIONALE", "ÉCOLE MILITAIRE POLYTECHNIQUE"], taille=12,
      couleur=BLANC, police=TITRE_FC, espacement=3, interligne=1.15)
image(sl, ICI / "assets" / "emp-embleme.png", W - 1.45, 0.45, 0.85, 0.85)
t1 = texte(sl, 0.75, 1.75, 8, 0.35, "PROJET DE FIN D'ÉTUDES  ·  2026-2027", taille=13, couleur=OR, police=TITRE_FC, espacement=5)
t2 = texte(sl, 0.7, 2.15, 8, 1.3, "AL QARAR", taille=88, couleur=BLANC, police=TITRE_FC, espacement=6, nom="!!titre")
lueur_texte(t2.text_frame.paragraphs[0].runs[0], rayon=14, a=35)
t3 = texte(sl, 0.75, 3.55, 7.6, 1.1, [[("Développement d'un ", {}), ("wargame", {"couleur": OR_CLAIR})],
                                      "pour l'entraînement à la prise de décision"], taille=26, couleur=BLANC,
           police=TITRE_F, interligne=1.0)
rect(sl, 0.78, 4.85, 0.9, 0.05, couleur=OR, nom="!!trait")
t4 = texte(sl, 0.75, 5.05, 7.5, 0.6, [[("Génie Informatique  ·  Option SIAD ", {}),
                                       ("(Système d'Information et Aide à la Décision)", {"couleur": GRIS})],
                                      [("Module : SIG / IHM", {"couleur": GRIS})]], taille=12, couleur=TEXTE, interligne=1.2)
t5 = texte(sl, 0.75, 5.95, 4.2, 1.0, [[("RÉALISÉ PAR", {"police": TITRE_FC, "couleur": OR, "espacement": 2, "taille": 10})],
                                      "EOC. Halimi Mohamed Salah Eddine", "EOC. Mehalaien Souha Djihane"],
           taille=13, couleur=BLANC, police=CORPS_FS, interligne=1.15)
t6 = texte(sl, 5.1, 5.95, 3.5, 1.0, [[("ENCADRÉ PAR", {"police": TITRE_FC, "couleur": OR, "espacement": 2, "taille": 10})],
                                     "Col. Yacine Amara"], taille=13, couleur=BLANC, police=CORPS_FS, interligne=1.15)
lg = image(sl, LOGO, 8.75, 1.55, 4.0, 4.0, nom="!!logo_pied")
texte(sl, 8.55, 5.7, 4.4, 0.4, "Système tactique de décision militaire", taille=13, couleur=OR_CLAIR, police=TITRE_F,
      align=PP_ALIGN.CENTER, espacement=1)
transition(sl, 1200)
animer(sl, [t1, t2, t3, t4, lg, t5, t6], debut=200, pas=170, duree=650)

# ================================================================ 2. PLAN
sl = nouvelle(note="Le plan suit six parties : le contexte, les concepts géographiques, la modélisation du champ de "
              "bataille, celle des formations, la conception de la plateforme, puis la conclusion.")
texte(sl, 0.75, 0.55, 6, 0.3, "SOMMAIRE", taille=11, couleur=OR, police=TITRE_FC, espacement=5, nom="!!sec_tag")
texte(sl, 0.72, 0.85, 6, 0.8, "Plan de la présentation", taille=32, couleur=BLANC, police=TITRE_FC, nom="!!titre")
rect(sl, 0.75, 1.62, 0.9, 0.045, couleur=OR, nom="!!trait")
pied(sl)
anim = []
R = 1.02
centres = [(2.05 + k * 1.85, 3.95 if k % 2 == 0 else 5.15) for k in range(6)]
for k, ((cx, cy), titre_s) in enumerate(zip(centres, SECTIONS)):
    hx = hexagone(sl, cx, cy, R, couleur=CARTE, transp=85, bord=OR if k % 2 == 0 else VERT, ep=1.5)
    n_ = texte(sl, cx - 0.9, cy - 0.68, 1.8, 0.5, f"{k + 1:02d}", taille=26, couleur=OR if k % 2 == 0 else VERT,
               police=TITRE_FC, align=PP_ALIGN.CENTER)
    t_ = texte(sl, cx - 0.82, cy - 0.12, 1.64, 0.9, titre_s, taille=12, couleur=BLANC, police=CORPS_FS,
               align=PP_ALIGN.CENTER, interligne=1.0)
    anim.append(groupe(sl, [hx, n_, t_]))
fin_contenu(sl, anim, pas=150)

# ================================================================ 3. DIVISEUR 01
diviseur(1, A7 / "div_s1_reunion.jpg", ["Finalité", "Préparation au combat en vidéo", "Planifier hors ligne",
                                         "Problématique", "Objectifs"])

# ================================================================ 4. FINALITÉ
sl = nouvelle(note="La finalité du projet est l'entraînement à la prise de décision. Le cycle de commandement "
              "enchaîne planification, décision et conduite ; ces exercices se préparent encore sur carte papier.")
entete(sl, 1, "Finalité : s'entraîner à la prise de décision")
im = panneau_image(sl, A7 / "s1_reunion.jpg", 0.85, 2.05, 5.6, 3.15)
leg = texte(sl, 0.85, 5.35, 5.6, 0.6, "Exercice d'état-major : étude du terrain sur maquette avant la conduite de la manœuvre.",
            taille=11, couleur=GRIS, italique=True)
items = [("Planifier", "L'état-major étudie le terrain, l'ennemi, ses propres moyens et les contraintes."),
         ("Décider", "Le chef choisit une manœuvre, sous la pression du temps et de l'incertitude."),
         ("Conduire", "La manœuvre s'exécute ; le chef adapte ses ordres à la situation perçue."),
         ("S'entraîner", "Ces exercices se préparent encore sur carte papier, signes posés à la main.")]
anim = [groupe(sl, im + [leg])]
for k, (a, b) in enumerate(items):
    yy = 2.0 + k * 1.12
    h_ = hexagone(sl, 7.25, yy + 0.38, 0.32, couleur=NUIT, bord=OR if k < 3 else VERT, ep=1.5, txt=f"{k + 1}",
                  taille=15, coul_txt=OR if k < 3 else VERT)
    t_ = texte(sl, 7.8, yy, 4.9, 1.0, [[(a, {"police": TITRE_FC, "couleur": BLANC, "taille": 18})], b], taille=13, interligne=1.05)
    anim.append(groupe(sl, [h_, t_]))
fin_contenu(sl, anim)

# ================================================================ 5. VIDÉO
sl = nouvelle(note="Support vidéo : préparation au combat — réunions d'état-major et planification, puis conduite "
              "de la manœuvre sur le terrain (images MDN). La vidéo démarre automatiquement ; un clic la met en pause.")
film = sl.shapes.add_movie(str(RACINE / "Montage_Al_Qarar_v2.mp4"), 0, 0, prs.slide_width, prs.slide_height,
                           poster_frame_image=str(A7 / "poster_montage.jpg"), mime_type="video/mp4")
film.name = "Montage : préparation et conduite du combat"
transition(sl, 900)
VIDEO_SID, VIDEO_IDX = film.shape_id, num[0] - 1

# ================================================================ 6. PLANIFIER HORS LIGNE
sl = nouvelle(note="Un outil informatique permet de planifier hors ligne : il s'appuie sur une représentation "
              "géospatiale du théâtre, sur les ressources amies et ennemies et sur les contraintes. On teste la "
              "manœuvre sans engager de ressources : c'est un gain logistique.")
entete(sl, 1, "Planifier hors ligne : l'apport d'un outil informatique")
entrees = [("Représentation géospatiale", "Le théâtre des opérations réel : relief, occupation du sol, routes, frontière.", VERT),
           ("Forces amies et ennemies", "Les ressources de chaque camp, leur état et leur potentiel.", BLEU),
           ("Contraintes", "Mobilité selon le terrain, logistique, temps, règles d'engagement.", ROUGE)]
anim = []
for k, (a_, b_, acc) in enumerate(entrees):
    anim.append(carte_titre(sl, 0.85, 2.0 + k * 1.5, 4.3, 1.32, a_, b_, acc, tt=16, tc=12.5))
f1 = fleche(sl, 5.35, 3.95)
hx = hexagone(sl, 6.95, 4.12, 1.05, couleur=NUIT, bord=OR, ep=2)
ht = texte(sl, 6.0, 3.72, 1.9, 0.9, [[("PLANIFICATION", {"police": TITRE_FC, "couleur": OR, "taille": 13, "espacement": 1})],
                                     [("hors ligne", {"taille": 13})]], align=PP_ALIGN.CENTER, couleur=BLANC)
f2 = fleche(sl, 8.2, 3.95)
anim.append(groupe(sl, [f1, hx, ht, f2]))
res = carte_titre(sl, 8.85, 2.85, 3.65, 2.55, "Gain logistique",
                  "Ressources épargnées : on compare des manœuvres sans engager carburant, munitions ni matériels ; chaque décision est "
                  "tracée et rejouée au débriefing.", VERT, tt=16, tc=12.5)
anim.append(res)
fin_contenu(sl, anim, pas=160)

# ================================================================ 7. PROBLÉMATIQUE
sl = nouvelle(A7 / "div_problematique.jpg", "D'où la problématique : comment modéliser numériquement le champ de "
              "bataille et les formations pour un entraînement reproductible, traçable et fidèle au terrain réel ?")
texte(sl, 0.75, 0.55, 6, 0.3, "01  ·  CONTEXTE ET PROBLÉMATIQUE", taille=11, couleur=OR, police=TITRE_FC, espacement=4,
      nom="!!sec_tag")
pied(sl)
q1 = texte(sl, 0.55, 2.35, 1.2, 1.6, "“", taille=120, couleur=OR, police="Georgia")
tag = texte(sl, 1.62, 2.0, 10, 0.4, "PROBLÉMATIQUE", taille=14, couleur=OR, police=TITRE_FC, espacement=8)
q = texte(sl, 1.6, 2.7, 10.4, 2.6, [[("Comment ", {}), ("modéliser numériquement", {"couleur": OR_CLAIR}),
                                     (" le champ de bataille et les formations militaires pour offrir un entraînement "
                                      "à la décision tactique ", {}),
                                     ("reproductible, traçable", {"couleur": OR_CLAIR}), (" et ", {}),
                                     ("fidèle au terrain réel", {"couleur": OR_CLAIR}), (" ?", {})]],
          taille=30, couleur=BLANC, police=TITRE_F, interligne=1.12, nom="!!titre")
tr = rect(sl, 1.62, 5.55, 1.2, 0.05, couleur=OR, nom="!!trait")
transition(sl, 1100)
animer(sl, [q1, tag, q, tr], debut=300, pas=220, duree=700)

# ================================================================ 8. OBJECTIFS
sl = nouvelle(note="Cinq objectifs, chacun réalisé par un module précis du code : la chaîne SIG, le modèle d'unité "
              "et de combat, le moteur de tours, l'aide à la décision et le journal de rejeu.")
entete(sl, 1, "Objectifs du projet — et où ils vivent dans le code")
obj = [("Modéliser", "le terrain réel en une grille hexagonale à partir de données SIG.", "wargame/sig/pipeline.py"),
       ("Représenter", "le bataillon : son état, son potentiel et le rapport de forces.", "moteur/unites.py · combat.py"),
       ("Simuler", "l'engagement avec un moteur déterministe et le brouillard de guerre.", "moteur/partie.py · visibilite.py"),
       ("Aider", "la décision dans le respect des règles d'engagement de l'ANP.", "moteur/aide_decision.py · roe.py"),
       ("Rejouer", "chaque décision pour le débriefing.", "moteur/journal.py · rapport_rex.py")]
anim = []
for k, (a, b, m) in enumerate(obj):
    yy = 2.0 + k * 0.9
    c, ac = carte(sl, 0.85, yy, 11.65, 0.74, accent=VERT if k % 2 else OR)
    t_ = texte(sl, 1.15, yy + 0.06, 7.6, 0.62, [[(a + "  ", {"police": TITRE_FC, "couleur": OR_CLAIR, "taille": 18}), (b, {})]],
               taille=14, ancre=MSO_ANCHOR.MIDDLE)
    m_ = texte(sl, 8.9, yy + 0.06, 3.45, 0.62, [[code(m)]], align=PP_ALIGN.RIGHT, ancre=MSO_ANCHOR.MIDDLE)
    anim.append(groupe(sl, [c, ac, t_, m_]))
fin_contenu(sl, anim)

# ================================================================ 9. DIVISEUR 02
diviseur(2, A7 / "div_s2_terrain.jpg", ["SIG", "MNT", "Couches vectorielles", "WGS 84 et UTM", "Représentation hétérogène"])

# ================================================================ 10. SIG
sl = nouvelle(note="Le SIG décrit le théâtre des opérations. Nous exploitons six sources réelles : trois rasters "
              "(MNT, pente, masque d'eau) et trois couches vectorielles OpenStreetMap.")
entete(sl, 2, "Le SIG : décrire le théâtre des opérations")
d1 = texte(sl, 0.85, 1.95, 11.6, 0.9, [[("Un SIG ", {"police": CORPS_FS, "couleur": BLANC}),
                                        ("acquiert, stocke, analyse et affiche des données localisées ; il superpose des "
                                         "couches thématiques sur un même référentiel et calcule sur l'espace : pentes, "
                                         "distances, intersections.", {})]], taille=15.5, interligne=1.15)
anim = [d1]
srcs = [("MNT", "Altitudes, pixels de 30 m", VERT), ("Pente", "Dérivée du MNT (degrés)", VERT),
        ("Masque d'eau", "Part en eau de chaque pixel", VERT), ("Occupation du sol", "Polygones OpenStreetMap", OR),
        ("Hydrographie", "Cours et plans d'eau OSM", OR), ("Routes", "Tronçons OSM classés", OR)]
for k, (a_, b_, acc) in enumerate(srcs):
    xx = 0.85 + (k % 3) * 3.95; yy = 3.05 + (k // 3) * 1.45
    anim.append(carte_titre(sl, xx, yy, 3.75, 1.25, a_, b_, acc, tt=16, tc=12.5))
anim.append(texte(sl, 0.85, 6.05, 11.65, 0.4, [[("■ ", {"couleur": VERT}), ("Rasters    ", {}), ("■ ", {"couleur": OR}),
                                                ("Vecteurs    ", {}), ("Sources : MNT 30 m, extractions OpenStreetMap (Geofabrik).",
                                                                       {"couleur": GRIS, "italique": True})]], taille=12))
fin_contenu(sl, anim, pas=110)

# ================================================================ 11. MNT
sl = nouvelle(note="Le MNT est une matrice d'altitudes : une grille régulière où chaque pixel porte une altitude. "
              "Il représente le sol nu, sans bâti ni végétation, avec une seule altitude par position. Le nôtre a des "
              "pixels de 30 m ; sur la zone de jeu, l'altitude va de 0 à 1 581 m.")
entete(sl, 2, "Le MNT : modèle numérique de terrain")
anim = puces_hex(sl, [("Matrice d'altitudes :", "une grille régulière, chaque pixel porte une altitude."),
                      ("Sol nu simplifié :", "sans bâti ni végétation, seul le relief est représenté."),
                      ("Représentation univoque :", "une seule altitude z par position (x, y)."),
                      ("Notre MNT :", "pixels de 30 m · 10 910 × 16 783 pixels · EPSG:32630."),
                      ("Usage :", "pente, coût du mouvement, ligne de vue, point haut.")], 0.85, 2.0, 5.1, pas=0.9, taille=14)
anim.append(groupe(sl, panneau_image(sl, FIG / "mnt.png", 6.2, 2.05, 6.3, 3.75,
                                     legende="MNT réel de la zone de jeu (ombrage), grille hexagonale superposée")))
fin_contenu(sl, anim)

# ================================================================ 12. VECTEURS
sl = nouvelle(note="Les couches vectorielles décrivent les objets : points pour les objectifs, polylignes pour les "
              "routes et cours d'eau, polygones pour l'occupation du sol. Sur notre zone : près de 23 000 polygones, "
              "2 350 cours d'eau et plus de 230 000 tronçons routiers.")
entete(sl, 2, "Les couches vectorielles : points, polylignes, polygones")
anim = []
vx = [("Points", "Objectifs, localités, postes d'observation.", ROUGE, "1 objectif (cellule 1742)"),
      ("Polylignes", "Routes, pistes, cours d'eau.", BLEU, "231 655 tronçons · 2 350 cours d'eau"),
      ("Polygones", "Occupation du sol : forêt, agricole, urbain…", VERT, "22 861 polygones")]
for k, (a_, b_, acc, n_) in enumerate(vx):
    yy = 2.0 + k * 1.32
    c, a = carte(sl, 0.85, yy, 5.0, 1.16, accent=acc)
    t_ = texte(sl, 1.15, yy + 0.14, 4.6, 1.0, [[(a_, {"police": TITRE_FC, "couleur": BLANC, "taille": 17})], b_,
                                              [(n_, {"couleur": OR_CLAIR, "police": CORPS_FS, "taille": 12})]],
               taille=12.5, interligne=1.05)
    anim.append(groupe(sl, [c, a, t_]))
anim.append(texte(sl, 0.85, 6.0, 5.0, 0.6, [[("Attributs : ", {"police": CORPS_FS, "couleur": BLANC}),
                                             ("chaque objet porte ses propriétés (classe de route, type de sol).", {})]],
                  taille=12.5))
anim.append(groupe(sl, panneau_image(sl, FIG / "vecteurs.png", 6.2, 2.05, 6.3, 3.75,
                                     legende="Couches OpenStreetMap réelles de la zone de jeu")))
fin_contenu(sl, anim)

# ================================================================ 13. COORDONNÉES
sl = nouvelle(note="Les données ouvertes arrivent en WGS 84, en degrés : une distance en degrés n'a pas la même "
              "longueur partout. Tout est projeté en UTM zone 30N, en mètres. La chaîne refuse d'ailleurs tout raster "
              "qui ne serait pas en EPSG:32630.")
entete(sl, 2, "Systèmes de coordonnées : de WGS 84 à UTM 30N")
p_ = panneau_image(sl, V6M / "image164.png", 0.85, 2.0, 11.65, 3.2, clair=True,
                   legende="La même zone en degrés (WGS 84), puis en mètres (UTM 30N)")
c1 = carte_titre(sl, 0.85, 5.75, 3.75, 1.0, "WGS 84 — EPSG:4326", "Degrés : inadapté aux distances et aux surfaces.",
                 ROUGE, tt=14, tc=12)
c2 = carte_titre(sl, 4.8, 5.75, 3.75, 1.0, "UTM 30N — EPSG:32630", "Mètres : une même surface pour chaque cellule.",
                 VERT, tt=14, tc=12)
c3 = carte_titre(sl, 8.75, 5.75, 3.75, 1.0, "Contrôle dans le code", "Un raster hors EPSG:32630 est rejeté.", OR,
                 tt=14, tc=12)
fin_contenu(sl, [groupe(sl, p_), c1, c2, c3])

# ================================================================ 14. HÉTÉROGÈNE
sl = nouvelle(note="Six sources, deux natures et trois géométries : telles quelles, elles sont inexploitables dans "
              "une simulation interactive. Il faut unifier la représentation.")
entete(sl, 2, "Une représentation hétérogène, à unifier")
tb = tableau(sl, ["SOURCE", "NATURE / FORMAT", "GÉOMÉTRIE", "CE QUE LA CELLULE EN RETIENT"],
             [["MNT", "Raster / GeoTIFF", "Pixels de 30 m", "Altitude moyenne, min, max, écart-type"],
              ["Pente", "Raster dérivé", "Pixels de 30 m", "Pente moyenne et maximale"],
              ["Masque d'eau", "Raster / GeoTIFF", "Pixels de 30 m", "Part de surface en eau"],
              ["Occupation du sol", "Vecteur / GeoPackage", "Polygones", "Part de surface par classe, couvert"],
              ["Hydrographie", "Vecteur / GeoPackage", "Polylignes, polygones", "Longueur de cours d'eau, part en eau"],
              ["Routes", "Vecteur / GeoPackage", "Polylignes", "Longueur par classe de route"]],
             0.85, 2.0, 11.65, 3.6, largeurs=[2.3, 2.6, 2.5, 4.25], taille=13)
b_ = bandeau(sl, 5.9, [[("Six sources, deux natures, trois géométries : ", {"police": CORPS_FS, "couleur": BLANC}),
                        ("inexploitables telles quelles en simulation interactive. ", {}),
                        ("Il faut unifier la représentation.", {"couleur": OR_CLAIR, "police": CORPS_FS})]])
fin_contenu(sl, [tb, b_])

# ================================================================ 15. DIVISEUR 03
diviseur(3, A7 / "div_s3_chars.jpg", ["Discrétisation", "Triangle, carré, hexagone", "Agrégation", "Taille de la cellule",
                                       "Chaîne SIG", "Fonction de coût de mouvement"])

# ================================================================ 16. POURQUOI DISCRÉTISER
sl = nouvelle(note="Discrétiser le champ de bataille apporte trois choses : la performance, puisque tout est calculé "
              "une fois ; la simplification, avec une valeur par attribut et par cellule ; et l'unification des "
              "rasters et des vecteurs sur les mêmes cellules.")
entete(sl, 3, "Discrétiser le champ de bataille : pourquoi ?")
anim = grille_cartes(sl, [("Performance", "Les calculs SIG sont faits une seule fois et stockés : le jeu lit 1 275 "
                                          "cellules au lieu de millions de pixels et d'objets.", VERT),
                          ("Simplification", "Une valeur par attribut et par cellule : environ 24 000 pixels du MNT "
                                             "résumés en quelques statistiques.", OR),
                          ("Unification", "Rasters et vecteurs, quelle que soit leur géométrie, deviennent les "
                                          "attributs des mêmes cellules, dans le même SCR.", BLEU)],
                     0.85, 2.05, 11.65, 2.6, cols=3, taille_t=20, taille_c=14.5)
anim.append(bandeau(sl, 5.0, [[("Le principe : ", {"police": CORPS_FS, "couleur": OR_CLAIR}),
                               ("une représentation régulière du terrain, où chaque cellule agrège les données SIG "
                                "qui la recouvrent.", {})]], h=0.9, taille=15))
fin_contenu(sl, anim, pas=160)

# ================================================================ 17. TRIANGLE CARRÉ HEXAGONE
sl = nouvelle(note="Parmi les pavages réguliers, l'hexagone est le seul où les six voisins sont tous à la même "
              "distance : les déplacements ne dépendent pas de la direction.")
entete(sl, 3, "Triangle, carré ou hexagone ?")
p_ = panneau_image(sl, V6M / "image165.png", 0.85, 2.0, 6.7, 3.0, clair=True)
tb = tableau(sl, ["PAVAGE", "VOISINS", "DISTANCES"],
             [["Triangle", "3 par côté", "Variables"], ["Carré", "4 ou 8", "Deux : 1 et √2"],
              ["Hexagone", "6", "Une seule : isotrope"]], 7.85, 2.0, 4.65, 2.0, largeurs=[1.55, 1.45, 1.65], taille=13)
b_ = bandeau(sl, 5.5, [[("Choix : l'hexagone. ", {"police": CORPS_FS, "couleur": OR_CLAIR}),
                        ("Six voisins équidistants : un mouvement ou une portée a la même valeur dans toutes les directions.",
                         {})]], h=0.85, taille=14.5)
fin_contenu(sl, [groupe(sl, p_), tb, b_])

# ================================================================ 18. AGRÉGATION
sl = nouvelle(note="Chaque cellule agrège les données SIG qui la recouvrent : statistiques zonales pour les rasters, "
              "parts de surface pour les polygones, longueurs pour les polylignes. On en dérive le coût de "
              "déplacement, le type de terrain et le point haut.")
entete(sl, 3, "Une représentation régulière : ce que porte une cellule")
fam = [("Relief", "Altitude moyenne, min, max, écart-type ; pente moyenne et max ; point haut (écart aux 6 voisins).",
        "statistiques zonales", VERT),
       ("Occupation du sol", "Part de surface par classe (agricole, forêt, urbain…) ; couvert végétal.",
        "parts de surface", OR),
       ("Hydrographie", "Longueur de cours d'eau ; part de la cellule en eau.", "longueurs + surfaces", BLEU),
       ("Réseau routier", "Longueur de routes principales, secondaires et de pistes.", "longueurs", OR_CLAIR),
       ("Attributs dérivés", "C_trafic, coût de déplacement, % d'obstacle, type de terrain dominant.", "calcul", ROUGE)]
anim = []
for k, (a_, b_, m_, acc) in enumerate(fam):
    yy = 2.0 + k * 0.9
    c, a = carte(sl, 0.85, yy, 8.0, 0.76, accent=acc)
    t_ = texte(sl, 1.15, yy + 0.05, 5.9, 0.66, [[(a_ + "   ", {"police": TITRE_FC, "couleur": BLANC, "taille": 15}),
                                                (b_, {"taille": 12})]], ancre=MSO_ANCHOR.MIDDLE, interligne=1.0)
    mm = texte(sl, 7.05, yy + 0.05, 1.65, 0.66, m_, taille=10.5, couleur=acc, police=CORPS_FS, align=PP_ALIGN.RIGHT,
               ancre=MSO_ANCHOR.MIDDLE)
    anim.append(groupe(sl, [c, a, t_, mm]))
anim.append(image(sl, V6M / "image167.png", 9.0, 2.2, 3.7, 3.4))
fin_contenu(sl, anim, pas=120)

# ================================================================ 19. TAILLE DE LA CELLULE
sl = nouvelle(note="La cellule a la taille du bataillon, plus petite unité autonome : un pion, une cellule. Le pas "
              "entre deux centres voisins est de 5 km, donc un côté de 2 887 m et une aire de 21,65 km². La grille "
              "compte 51 colonnes sur 25 lignes, soit 1 275 cellules.")
entete(sl, 3, "Choix de la cellule et de sa taille")
anim = []
st = [("5 km", "entre les centres de deux cellules voisines"), ("2 887 m", "de côté : a = 5 000 / √3"),
      ("21,65 km²", "par cellule : A = (3√3/2)·a²"), ("1 275", "cellules : grille de 51 × 25")]
for k, (v, l) in enumerate(st):
    xx = 0.85 + (k % 2) * 3.55; yy = 2.0 + (k // 2) * 1.5
    c, a = carte(sl, xx, yy, 3.35, 1.32, accent=OR if k != 3 else VERT)
    t_ = texte(sl, xx + 0.3, yy + 0.14, 3.0, 1.1, [[(v, {"police": TITRE_FC, "couleur": OR_CLAIR, "taille": 30})],
                                                   [(l, {"taille": 12})]], interligne=1.0)
    anim.append(groupe(sl, [c, a, t_]))
c, a = carte(sl, 0.85, 5.1, 6.9, 1.55, accent=BLEU)
t_ = texte(sl, 1.15, 5.2, 6.5, 1.4, [[("Le bataillon, plus petite unité autonome, occupe une cellule.",
                                       {"police": CORPS_FS, "couleur": BLANC})],
                                     [("Coordonnées axiales (q, r) : distance = max(|Δq|, |Δr|, |Δq + Δr|)", {})]],
           taille=13.5, interligne=1.25, ancre=MSO_ANCHOR.MIDDLE)
anim.append(groupe(sl, [c, a, t_]))
anim.append(groupe(sl, panneau_image(sl, V6M / "image166.png", 8.2, 2.0, 4.3, 4.3, clair=True)))
fin_contenu(sl, anim)

# ================================================================ 20. CHAÎNE SIG
sl = nouvelle(note="La chaîne de traitements tient en six étapes, chacune mise en cache : maillage, rasters, "
              "occupation du sol, hydrographie, routes, puis assemblage. Le résultat est un GeoPackage de 1 275 "
              "cellules et 7 348 arêtes de voisinage, plus 5 308 liaisons routières.")
entete(sl, 3, "La chaîne de traitements SIG", "wargame/sig/pipeline.py — calculée une seule fois, chaque étape mise en cache")
etapes = [("grid", "Maillage", "1 275 hexagones UTM"), ("raster", "Rasters", "statistiques zonales"),
          ("landuse", "Occupation", "parts de surface"), ("hydro", "Hydrographie", "longueurs, surfaces"),
          ("roads", "Routes", "longueurs par classe"), ("assemble", "Assemblage", "coût, graphe, GeoPackage")]
anim = []
for k, (cle, a, b) in enumerate(etapes):
    cx = 1.55 + k * 2.05
    hx = hexagone(sl, cx, 3.45, 0.78, couleur=CARTE, transp=85, bord=OR if k != 5 else VERT, ep=1.75,
                  txt=f"{k + 1:02d}", taille=22, coul_txt=OR if k != 5 else VERT)
    t_ = texte(sl, cx - 0.98, 4.42, 1.96, 1.0, [[(a, {"police": TITRE_FC, "couleur": BLANC, "taille": 15})], b,
                                                [code(cle)]], taille=11.5, align=PP_ALIGN.CENTER, couleur=GRIS)
    el = [hx, t_]
    if k < 5:
        fl = sl.shapes.add_shape(MSO_SHAPE.CHEVRON, Inches(cx + 0.86), Inches(3.32), Inches(0.22), Inches(0.26))
        fl.fill.solid(); fl.fill.fore_color.rgb = OR; fl.line.fill.background()
        el.append(fl)
    anim.append(groupe(sl, el))
kp = [("1 275", "cellules"), ("7 348", "arêtes de voisinage"), ("5 308", "liaisons routières")]
for k, (v, l) in enumerate(kp):
    xx = 0.85 + k * 3.95
    c, a = carte(sl, xx, 5.7, 3.75, 0.95, accent=VERT)
    t_ = texte(sl, xx + 0.3, 5.75, 3.4, 0.85, [[(v + "  ", {"police": TITRE_FC, "couleur": OR_CLAIR, "taille": 24}),
                                               (l, {"taille": 13})]], ancre=MSO_ANCHOR.MIDDLE)
    anim.append(groupe(sl, [c, a, t_]))
fin_contenu(sl, anim, pas=130)

# ================================================================ 21. COÛT (1) TERRAIN ET RELIEF
sl = nouvelle(note="L'agrégation est guidée par la fonction de coût de mouvement. Premier facteur, le sol : chaque "
              "classe a un coût de traversée, pondéré par sa part de surface. Puis le relief, avec f(pente) = 1 + "
              "pente / 25 ; la route réduit le coût ; l'eau l'augmente.")
entete(sl, 3, "L'agrégation guidée par la fonction de coût de mouvement (1/2)", "Le terrain et le relief — wargame/config.py, sig/pipeline.py")
tb = tableau(sl, ["CLASSE DE SOL", "COÛT"], [["Route", "1"], ["Piste", "1,5"], ["Plaine, agricole, steppe", "2"],
                                             ["Forêt", "3,5"], ["Urbain", "4"], ["Marécage", "6"], ["Eau", "∞ (infranchissable)"]],
             0.85, 2.05, 4.6, 3.7, largeurs=[2.9, 1.7], taille=13)
anim = [tb]
f1 = carte_titre(sl, 5.75, 2.05, 6.75, 1.1, "Coût de traversée du sol",
                 [[("C_trafic = Σ partₖ × coûtₖ", {"police": "Cambria Math", "couleur": OR_CLAIR, "taille": 17})]], OR, tt=15)
f2 = carte_titre(sl, 5.75, 3.35, 6.75, 1.1, "Facteur de relief",
                 [[("f(pente) = 1 + pente / 25", {"police": "Cambria Math", "couleur": OR_CLAIR, "taille": 17})]], VERT, tt=15)
f3 = carte_titre(sl, 5.75, 4.65, 6.75, 1.1, "Coût de déplacement stocké",
                 [[("C_dépl = C_trafic × f(pente) × k_route + 3,5 × part_eau", {"police": "Cambria Math",
                                                                               "couleur": OR_CLAIR, "taille": 15.5})]],
                 BLEU, tt=15)
anim += [f1, f2, f3]
anim.append(texte(sl, 5.75, 5.95, 6.75, 0.5, [[("k_route", {"police": CORPS_FS, "couleur": BLANC}),
                                               (" = 0,65 si route principale · 0,8 si secondaire · 1 sinon", {})]], taille=12.5))
fin_contenu(sl, anim, pas=150)

# ================================================================ 22. COÛT (2) MOYENS EN DOTATION
sl = nouvelle(note="Deuxième facteur, les moyens en dotation : le coût dépend de la mobilité de l'unité. L'infanterie "
              "à pied, les chenillés et les véhicules à roues n'ont ni la même sensibilité au terrain, ni la même "
              "pente maximale : au-delà de 18 degrés, une cellule est infranchissable pour un véhicule à roues.")
entete(sl, 3, "L'agrégation guidée par la fonction de coût de mouvement (2/2)", "Les moyens en dotation — moteur/unites.py, cout_cellule()")
tb = tableau(sl, ["MOBILITÉ", "PENTE MAX", "k_pente", "k_trafic", "ROUTE"],
             [["À pied", "35°", "1/30", "0,7", "× 0,9"], ["Chenilles", "30°", "1/25", "0,9", "× 0,75"],
              ["Roues", "18°", "1/15", "1,2", "× 0,55"]], 0.85, 2.05, 5.75, 1.75, largeurs=[1.45, 1.15, 1.0, 1.05, 1.1], taille=13)
fo = carte_titre(sl, 0.85, 4.05, 5.75, 2.6, "Coût pour entrer dans une cellule",
                 [[("c = 2 + (C_trafic − 2) · k_trafic", {"police": "Cambria Math", "couleur": OR_CLAIR, "taille": 14})],
                  [("c ← c · (1 + pente · k_pente) · bonus route", {"police": "Cambria Math", "couleur": OR_CLAIR, "taille": 14})],
                  [("c ← c + 3 · part_eau + 1 si cours d'eau", {"police": "Cambria Math", "couleur": OR_CLAIR, "taille": 14})],
                  [("∞ si pente > pente max ou eau > 50 %", {"taille": 12.5})]], OR, tt=15)
p_ = panneau_image(sl, FIG / "mobilite.png", 6.95, 2.05, 5.55, 3.95,
                   legende="Coût selon la pente, calculé avec la fonction du moteur (sol de coût 2)")
fin_contenu(sl, [tb, fo, groupe(sl, p_)], pas=170)

# ================================================================ 23. EXEMPLE 1742
sl = nouvelle(note="Exemple réel, la cellule 1742 : 71 % de terres agricoles et 28 % de plaine, donc C_trafic = 2. "
              "La pente moyenne est de 2,7 degrés, d'où f = 1,108. Une route principale la traverse : facteur 0,65. "
              "On obtient 1,44, exactement la valeur stockée dans le GeoPackage.")
entete(sl, 3, "Exemple réel : la cellule 1742")
anim = [image(sl, FIG / "cellule_1742.png", 0.95, 2.05, 3.7, 3.7)]
et = [("Occupation du sol", "71 % agricole + 28 % plaine", "C_trafic = 2,0"),
      ("Relief", "pente moyenne 2,7°", "f = 1 + 2,7 / 25 = 1,108"),
      ("Réseau routier", "13,3 km de route principale", "k_route = 0,65"),
      ("Coût de déplacement", "2,0 × 1,108 × 0,65 (+ eau ≈ 0)", "C_dépl = 1,44")]
for k, (a_, b_, r_) in enumerate(et):
    yy = 2.0 + k * 1.12
    c, a = carte(sl, 5.0, yy, 7.5, 0.95, accent=VERT if k == 3 else OR)
    t_ = texte(sl, 5.3, yy + 0.06, 4.2, 0.85, [[(a_, {"police": TITRE_FC, "couleur": BLANC, "taille": 15})], b_],
               taille=12.5, ancre=MSO_ANCHOR.MIDDLE)
    r2 = texte(sl, 9.3, yy + 0.06, 3.0, 0.85, r_, taille=17 if k == 3 else 15, couleur=OR_CLAIR if k < 3 else VERT,
               police="Cambria Math", align=PP_ALIGN.RIGHT, ancre=MSO_ANCHOR.MIDDLE)
    anim.append(groupe(sl, [c, a, t_, r2]))
anim.append(texte(sl, 5.0, 6.55, 7.5, 0.35, "Valeur calculée à la main = valeur stockée dans le GeoPackage (move_cost = 1,441).",
                  taille=11.5, couleur=GRIS, italique=True))
fin_contenu(sl, anim, pas=170)

# ================================================================ 24. CARTES RÉSULTANTES
sl = nouvelle(note="Le résultat : à gauche le type de terrain dominant de chaque cellule, avec la frontière réelle "
              "en rouge ; à droite le coût de déplacement, du vert rapide au rouge lent.")
entete(sl, 3, "Le résultat : la carte de jeu unifiée")
p1 = panneau_image(sl, FIG / "terrain.png", 0.85, 2.0, 5.7, 3.55, legende="Type de terrain dominant · LAD en rouge")
p2 = panneau_image(sl, FIG / "cout.png", 6.8, 2.0, 5.7, 3.55, legende="Coût de déplacement par cellule")
fin_contenu(sl, [groupe(sl, p1), groupe(sl, p2)], pas=220)

# ================================================================ 25. DIVISEUR 04
diviseur(4, A7 / "div_s4_soldats.jpg", ["L'unité", "TED et dotation", "Remplissage", "Types d'unités",
                                         "Potentiel et rapport de forces", "Scénario"])

# ================================================================ 26. L'UNITÉ
sl = nouvelle(note="L'unité modélisée est le bataillon. Un pion porte son identité, ses états en pourcentage, cinq "
              "sous-systèmes pour les unités motorisées, et les capacités issues de son matériel réel.")
entete(sl, 4, "L'unité : le bataillon", "moteur/unites.py — classe Unite")
blocs = [("Identité", "Camp (Bleu / Rouge), type, cellule occupée, nom.", BLEU),
         ("États (en %)", "Santé, moral, munitions, carburant : 100 % = dotation complète.", VERT),
         ("Sous-systèmes", "Chenilles, moteur, optique, armement, équipage (unités motorisées).", OR),
         ("Capacités", "Points de mouvement, portées de tir et de capteur, consommation : issus du matériel.", ROUGE)]
anim = []
for k, (a_, b_, acc) in enumerate(blocs):
    xx = 0.85 + (k % 2) * 4.05; yy = 2.05 + (k // 2) * 2.2
    anim.append(carte_titre(sl, xx, yy, 3.85, 2.0, a_, b_, acc, tt=17, tc=13.5))
anim.append(groupe(sl, panneau_image(sl, V6M / "image177.png", 9.2, 2.3, 3.3, 2.0, clair=True)))
anim.append(texte(sl, 9.2, 4.6, 3.3, 1.2, "Un pion = un bataillon = une cellule.", taille=15, couleur=OR_CLAIR,
                  police=TITRE_FC, align=PP_ALIGN.CENTER))
fin_contenu(sl, anim)

# ================================================================ 27. TED / DOTATION
sl = nouvelle(note="Le TED fixe la dotation d'une unité. Dans la plateforme, la dotation est portée par le matériel "
              "réel du bataillon : treize matériels, dont les grandeurs publiées sont converties en capacités du "
              "moteur. Par exemple, le T-90SA à 60 km/h sur route parcourt 9 points de mouvement par tour de 30 minutes.")
entete(sl, 4, "L'unité et son TED : la dotation en matériel", "moteur/materiels.py — catalogue sourcé de 13 matériels")
conv = [("Portée de tir", "⌊ portée_km / 5 ⌋ cellules"), ("Portée minimale", "⌈ portée_min_km / 5 ⌉"),
        ("Points de mouvement", "vitesse_route × durée du tour / 5 × coût route"),
        ("Consommation", "100 × 5 / autonomie_km  (% par cellule)"), ("Endurance drone", "endurance_h × 60 / 30 tours")]
anim = []
for k, (a_, b_) in enumerate(conv):
    yy = 2.0 + k * 0.74
    c, a = carte(sl, 0.85, yy, 6.2, 0.62, accent=OR)
    t_ = texte(sl, 1.12, yy + 0.04, 5.8, 0.54, [[(a_ + "   ", {"police": TITRE_FC, "couleur": BLANC, "taille": 13.5}),
                                                (b_, {"police": "Cambria Math", "couleur": OR_CLAIR, "taille": 13})]],
               ancre=MSO_ANCHOR.MIDDLE)
    anim.append(groupe(sl, [c, a, t_]))
tb = tableau(sl, ["MATÉRIEL", "PUBLIÉ", "MOTEUR"],
             [["T-90SA (char)", "60 km/h · 550 km · 6 km", "9 PM · 0,91 %/cell. · 1 cell."],
              ["BM-30 Smerch", "60 km/h · 850 km · 70 km", "6,6 PM · 14 cell. (min 4)"],
              ["PLZ-45 (obusier)", "56 km/h · 450 km · 40 km", "8,4 PM · 8 cellules"]],
             7.35, 2.0, 5.15, 2.0, largeurs=[1.55, 1.8, 1.8], taille=11)
anim.append(tb)
anim.append(carte_titre(sl, 7.35, 4.3, 5.15, 1.7, "Sources",
                        "Chaque grandeur du catalogue est rattachée à une source publique ; un champ absent laisse la "
                        "valeur générique du type d'unité.", VERT, tt=14, tc=12))
anim.append(texte(sl, 0.85, 5.85, 6.2, 0.75, [[("Pas de la grille 5 km · tour de 30 min. ", {"police": CORPS_FS, "couleur": BLANC}),
                                               ("Le TED détaillé (effectifs par emploi) n'est pas modélisé : la dotation "
                                                "est portée par le matériel.", {"couleur": GRIS})]], taille=12, interligne=1.1))
fin_contenu(sl, anim, pas=120)

# ================================================================ 28. REMPLISSAGE
sl = nouvelle(note="Le remplissage compare le réel au nominal. Chaque état est exprimé en pourcentage de la dotation "
              "complète. Sous 50 %, un sous-système est touché et a un effet précis. Au niveau d'une formation, on "
              "suit le potentiel restant, la disponibilité et la logistique.")
entete(sl, 4, "Le remplissage : niveau réel ÷ niveau nominal")
tb = tableau(sl, ["SOUS-SYSTÈME TOUCHÉ (< 50 %)", "EFFET DANS LE MOTEUR"],
             [["Carburant à 0 ou chenilles détruites", "Unité immobilisée"], ["Chenilles endommagées", "Points de mouvement ÷ 2"],
              ["Moteur", "Consommation × 2"], ["Optique", "Portée de détection ÷ 2"], ["Armement", "Puissance de feu × 0,4"],
              ["Équipage", "Moral − 40 points"]], 0.85, 2.0, 6.3, 3.6, largeurs=[3.4, 2.9], taille=12.5)
ag = [("Potentiel restant", "Σ P × santé ÷ Σ P", VERT), ("Disponibilité", "unités actives ÷ unités", BLEU),
      ("Logistique", "moyenne (carburant + munitions) / 2", OR), ("Mobilité relative", "PM effectifs ÷ PM nominaux", ROUGE)]
anim = [tb]
for k, (a_, f_, acc) in enumerate(ag):
    yy = 2.0 + k * 0.92
    c, a = carte(sl, 7.45, yy, 5.05, 0.8, accent=acc)
    t_ = texte(sl, 7.72, yy + 0.05, 4.7, 0.7, [[(a_, {"police": TITRE_FC, "couleur": BLANC, "taille": 14})],
                                               [(f_, {"police": "Cambria Math", "couleur": OR_CLAIR, "taille": 13})]],
               ancre=MSO_ANCHOR.MIDDLE, interligne=1.0)
    anim.append(groupe(sl, [c, a, t_]))
anim.append(bandeau(sl, 5.95, [[("Tous les états sont en % de la dotation : ", {"police": CORPS_FS, "couleur": BLANC}),
                                ("100 % = unité complète ; le tableau de bord agrège ces taux par catégorie d'armes et par formation.", {})]],
                    taille=13))
fin_contenu(sl, anim, pas=120)

# ================================================================ 29. TYPES D'UNITÉS
sl = nouvelle(note="Dix types d'unités, chacun avec un potentiel, une mobilité, une portée de tir et un capteur. "
              "Ce sont des valeurs paramétrables ; le matériel réel les remplace quand il est sourcé.")
entete(sl, 4, "Les types d'unités et leurs capacités", "moteur/combat.py · unites.py · visibilite.py")
tb = tableau(sl, ["TYPE", "POTENTIEL P", "MOBILITÉ", "PORTÉE DE TIR", "CAPTEUR"],
             [["Blindé", "100", "Chenilles", "3 cellules", "2 cellules"],
              ["Drone", "80", "Profil roues", "4 cellules", "5 cellules (vue haute)"],
              ["Artillerie", "70", "Chenilles", "6 cellules (indirect)", "2 cellules"],
              ["Infanterie mécanisée", "60", "Roues", "2 cellules", "2 cellules"],
              ["Position fortifiée", "60", "À pied", "3 cellules", "2 cellules"],
              ["Défense sol-air", "50", "Roues", "4 cellules", "Radar : 7 cellules"],
              ["Infanterie", "40", "À pied", "1 cellule", "2 cellules"],
              ["Guerre électronique", "20", "Roues", "Brouillage", "8 cellules (émissions)"],
              ["Observation", "15", "Roues", "1 cellule", "4 cellules"], ["Soutien logistique", "10", "Roues", "Ravitaille à 3 cell.", "2 cellules"]],
             0.85, 2.0, 11.65, 4.45, largeurs=[2.9, 1.65, 1.7, 2.6, 2.8], taille=12)
fin_contenu(sl, [tb])

# ================================================================ 30. POTENTIEL ET RAPPORT DE FORCES
sl = nouvelle(note="La valeur potentielle de combat combine le potentiel du type, la santé, le moral, les munitions "
              "et l'état des sous-systèmes. Le rapport de forces divise la VPC de l'attaquant par celle du défenseur, "
              "majorée par le terrain. Les pertes en découlent, avec un aléa borné.")
entete(sl, 4, "Potentiel de combat et rapport de forces", "moteur/combat.py — vpc(), bonus_defense(), resoudre()")
blocs = [("Valeur potentielle de combat (VPC)", "VPC = P × Santé × (0,5 + 0,5·Moral) × (0,3 + 0,7·Munitions) × k_arm × k_opt × k_éq", OR),
         ("Bonus du défenseur (terrain)", "bonus = 1 + 0,5·couvert + min(0,3 ; pente/50) + 0,4·part urbaine", VERT),
         ("Rapport de forces et pertes", "R = VPC_att / (VPC_déf × bonus)   ·   pertes_déf = min(40, 12·R·a),  a ∈ [0,8 ; 1,2]", BLEU)]
anim = []
for k, (t1_, f_, acc) in enumerate(blocs):
    yy = 2.0 + k * 1.5
    c, a = carte(sl, 0.85, yy, 11.65, 1.32, accent=acc)
    tt = texte(sl, 1.2, yy + 0.2, 11, 0.45, t1_, taille=17, couleur=BLANC, police=TITRE_FC)
    ff = texte(sl, 1.2, yy + 0.7, 11, 0.5, f_, taille=15.5, couleur=OR_CLAIR, police="Cambria Math")
    anim.append(groupe(sl, [c, a, tt, ff]))
anim.append(texte(sl, 0.85, 6.5, 11.65, 0.3, "k_arm = 0,3 + 0,7·armement · k_opt = 0,7 + 0,3·optique · k_éq = 0,6 + 0,4·équipage "
                  "(sous-systèmes en fraction de 1).", taille=11, couleur=GRIS, italique=True))
fin_contenu(sl, anim, pas=170)

# ================================================================ 31. SCÉNARIO / ORBAT
sl = nouvelle(note="Le scénario Bouclier ANP 2025 met en présence 17 bataillons de l'ANP et 22 de la force hostile, "
              "rattachés à un ORBAT : ANP, 2e Région militaire, groupement tactique interarmes. L'exercice dure 15 "
              "tours de 30 minutes à partir de 6 h.")
entete(sl, 4, "Le scénario « Bouclier ANP 2025 » et son ORBAT")
p_ = panneau_image(sl, FIG / "scenario.png", 0.85, 2.0, 6.3, 3.4)
orb = ["Armée nationale populaire", "2e Région militaire (Oran)", "Groupement tactique interarmes « Bouclier »",
       "Sous-groupements → 17 bataillons"]
anim = [groupe(sl, p_)]
for k, n_ in enumerate(orb):
    yy = 2.0 + k * 0.82
    c = rect(sl, 7.55 + k * 0.3, yy, 4.95 - k * 0.3, 0.62, couleur=CARTE, transp=80, bord=OR if k < 2 else VERT, ep=1,
             arrondi=0.15)
    t_ = texte(sl, 7.75 + k * 0.3, yy + 0.04, 4.6 - k * 0.3, 0.54, n_, taille=13, couleur=BLANC, police=CORPS_FS,
               ancre=MSO_ANCHOR.MIDDLE)
    anim.append(groupe(sl, [c, t_]))
anim.append(bandeau(sl, 5.75, [[("39 bataillons", {"police": CORPS_FS, "couleur": OR_CLAIR}),
                                (" · 15 tours de 30 min dès 06h00 · 13 matériels réels · LAD sur la frontière réelle : "
                                 "726 cellules nationales", {})]], h=0.8, taille=14))
fin_contenu(sl, anim, pas=140)

# ================================================================ 32. DIVISEUR 05
diviseur(5, A7 / "div_s5_c4isr.jpg", ["Architecture", "Cas d'utilisation", "Tour WEGO", "Brouillard de guerre", "ROE",
                                       "SIAD", "CDA", "Réseau", "Interface", "Qualité"])

# ================================================================ 33. ARCHITECTURE
sl = nouvelle(note="L'architecture sépare quatre blocs : la chaîne SIG, le moteur de jeu, l'interface C4ISR et le "
              "réseau. Le moteur ne connaît pas l'interface : tout ce qu'il calcule est testable et rejouable.")
entete(sl, 5, "Architecture logicielle", "Python 3.10 · PySide6 · GeoPandas · Rasterio · 14 000 lignes")
blocs = [("SIG et terrain", "sig/pipeline.py, hexgrid.py\nGeoPackage UTM 30N", 0.85, 2.0, VERT),
         ("Moteur de jeu", "partie, deplacement (A*), combat,\nvisibilite, roe, aide_decision, bilan", 8.55, 2.0, OR),
         ("Interface C4ISR", "ui/ : carte, tableau de bord,\nanalyse, rapports, rejeu, 3D", 0.85, 4.75, BLEU),
         ("Réseau", "reseau/ : serveur Arbitre (TCP),\nclients Bleu/Rouge, découverte UDP", 8.55, 4.75, ROUGE)]
anim = []
cx, cy = 6.67, 4.15
lignes = []
for (t1_, d_, x_, y_, acc) in blocs:
    bx = x_ + (3.95 if x_ < 5 else 0); by = y_ + 0.72
    ln = sl.shapes.add_connector(1, Inches(bx), Inches(by), Inches(cx + (-1.1 if x_ < 5 else 1.1)), Inches(cy))
    ln.line.color.rgb = acc; ln.line.width = Pt(1.5)
    lignes.append(ln)
hx = hexagone(sl, cx, cy, 1.3, couleur=NUIT, bord=OR, ep=2)
lg = image(sl, LOGO, cx - 0.85, cy - 0.85, 1.7, 1.7)
anim.append(groupe(sl, [hx, lg]))
for (t1_, d_, x_, y_, acc) in blocs:
    c, a = carte(sl, x_, y_, 3.95, 1.45, accent=acc)
    t_ = texte(sl, x_ + 0.3, y_ + 0.18, 3.5, 1.2, [[(t1_, {"police": TITRE_FC, "couleur": BLANC, "taille": 17})]] +
               d_.split("\n"), taille=12, interligne=1.1)
    anim.append(groupe(sl, [c, a, t_]))
anim.append(groupe(sl, lignes))
fin_contenu(sl, anim, pas=160)

# ================================================================ 34. CAS D'UTILISATION
sl = nouvelle(note="Trois acteurs utilisent le même moteur : l'Arbitre voit l'état réel, les joueurs Bleu et Rouge "
              "ne voient que leur état perçu.")
entete(sl, 5, "Les cas d'utilisation : Arbitre, Bleu, Rouge")
p_ = panneau_image(sl, V6M / "image185.png", 1.9, 1.95, 9.55, 4.4, clair=True,
                   legende="Diagramme UML des cas d'utilisation : un même moteur pour les trois rôles")
fin_contenu(sl, [groupe(sl, p_)])

# ================================================================ 35. TOUR WEGO
sl = nouvelle(note="Un tour suit cinq phases. Les ordres sont donnés, puis exécutés simultanément le long de "
              "l'itinéraire A*. Les capteurs mettent à jour les contacts. Les tirs sont résolus ensemble sur l'état "
              "du début de phase. En fin de tour : moral, ravitaillement et objectifs.")
entete(sl, 5, "Le moteur de jeu : le déroulé d'un tour (WEGO)", "moteur/partie.py — 15 tours de 30 minutes")
ph = [("Ordres", "Le commandant décide ; le SIAD compare les options et vérifie les ROE.", OR),
      ("Mouvement", "Exécution simultanée le long de l'itinéraire A* ; carburant consommé.", BLEU),
      ("Capteurs", "Ligne de vue et détection : le brouillard de guerre de chaque camp.", VERT),
      ("Combat", "Tous les tirs calculés sur l'état de début de phase, puis appliqués ensemble.", ROUGE)]
anim = []
cer = sl.shapes.add_shape(MSO_SHAPE.DONUT, Inches(4.67), Inches(2.25), Inches(4.0), Inches(4.0))
cer.adjustments[0] = 0.012; cer.fill.solid(); cer.fill.fore_color.rgb = BORD; cer.line.fill.background()
centre = texte(sl, 5.17, 3.6, 3.0, 1.3, [[("TOUR", {"police": TITRE_FC, "couleur": OR, "taille": 14, "espacement": 6})],
                                        [("WEGO", {"police": TITRE_FC, "couleur": BLANC, "taille": 30})],
                                        [("puis fin de tour :", {"taille": 10, "couleur": GRIS})],
                                        [("moral · ravitaillement · objectifs", {"taille": 10, "couleur": GRIS})]],
               align=PP_ALIGN.CENTER)
anim.append(groupe(sl, [cer, centre]))
pos = [(6.67, 2.25), (8.67, 4.25), (6.67, 6.25), (4.67, 4.25)]
bx = [(7.3, 1.75), (9.3, 3.7), (7.3, 5.75), (0.5, 3.7)]
for k, ((a_, b_, acc), (px, py), (tx, ty)) in enumerate(zip(ph, pos, bx)):
    hx = hexagone(sl, px, py, 0.42, couleur=NUIT, bord=acc, ep=2, txt=f"{k + 1}", taille=18, coul_txt=acc)
    t_ = texte(sl, tx, ty, 3.55, 1.1, [[(a_, {"police": TITRE_FC, "couleur": BLANC, "taille": 18})], b_], taille=12.5,
               interligne=1.05, align=PP_ALIGN.RIGHT if k == 3 else PP_ALIGN.LEFT)
    anim.append(groupe(sl, [hx, t_]))
fin_contenu(sl, anim, pas=200)

# ================================================================ 36. BROUILLARD DE GUERRE
sl = nouvelle(note="Le brouillard de guerre repose sur la ligne de vue : un relief, une forêt ou du bâti masquent la "
              "cible. La probabilité de détection baisse avec le couvert et la distance. Chaque camp ne garde que des "
              "contacts, à position estimée.")
entete(sl, 5, "Le brouillard de guerre : ligne de vue et détection", "moteur/visibilite.py")
c1 = carte_titre(sl, 0.85, 2.0, 5.75, 1.75, "Ligne de vue",
                 "Ligne hexagonale entre les deux cellules ; un obstacle masque la cible s'il dépasse la droite œil → "
                 "cible. Masque ajouté : forêt 12 m × couvert, bâti 8 m × part urbaine.", VERT, tt=16, tc=12.5)
c2 = carte_titre(sl, 0.85, 3.95, 5.75, 1.3, "Probabilité de détection",
                 [[("p = p_base × (1 − 0,6·couvert) × (1 − 0,5·d / portée)", {"police": "Cambria Math", "couleur": OR_CLAIR,
                                                                              "taille": 14})]], OR, tt=16)
c3 = carte_titre(sl, 0.85, 5.45, 5.75, 1.2, "Contacts et persistance",
                 "Position estimée, précision, ancienneté ; une cellule vue reste « récente » 2 tours.", BLEU, tt=16, tc=12.5)
tb = tableau(sl, ["CAPTEUR", "PORTÉE", "HAUTEUR", "p_base"],
             [["Par défaut", "2", "3 m", "0,80"], ["Observation", "4", "10 m", "0,90"], ["Radar sol-air", "7", "15 m", "0,85"],
              ["Guerre électronique", "8", "8 m", "0,75"], ["Drone", "5", "1 500 m", "0,75"]],
             6.95, 2.0, 5.55, 2.6, largeurs=[2.25, 1.0, 1.15, 1.15], taille=12)
b_ = carte_titre(sl, 6.95, 4.85, 5.55, 1.8, "Guerre électronique",
                 "Un capteur ami sous brouillage adverse voit sa détection dégradée ; le brouillage du Krasukha-4 est "
                 "tiré de son matériel.", ROUGE, tt=16, tc=12.5)
fin_contenu(sl, [c1, c2, c3, tb, b_], pas=130)

# ================================================================ 37. ROE
sl = nouvelle(note="Les règles d'engagement de l'ANP sont vérifiées avant chaque tir. En ROE 2, le tir n'est permis "
              "que si la cible a franchi la LAD, ici la frontière réelle, et si son identification atteint 80 %. "
              "Sinon, le SIAD demande la confirmation du commandement de région.")
entete(sl, 5, "La doctrine de l'ANP : les règles d'engagement", "moteur/roe.py — evaluer_roe()")
roe = [("ROE 1", "Surveillance", "Tir offensif interdit ; riposte seulement en légitime défense.", VERT),
       ("ROE 2", "Riposte graduée", "Tir si la cible a franchi la LAD et IFF ≥ 80 %.", OR),
       ("ROE 3", "Feu libre", "Toute force hostile à portée est engageable.", ROUGE)]
anim = []
for k, (a_, b_, c_, acc) in enumerate(roe):
    xx = 0.85 + k * 3.95
    c, a = carte(sl, xx, 2.0, 3.75, 2.4, accent=acc)
    t_ = texte(sl, xx + 0.32, 2.2, 3.3, 2.1, [[(a_, {"police": TITRE_FC, "couleur": acc, "taille": 30})],
                                              [(b_, {"police": TITRE_FC, "couleur": BLANC, "taille": 17})], c_],
               taille=13.5, interligne=1.1)
    anim.append(groupe(sl, [c, a, t_]))
anim.append(carte_titre(sl, 0.85, 4.65, 7.6, 2.0, "IFF et autorisation",
                        "Confiance d'identification : contact précis 95 %, imprécis 70 %, −10 % par tour d'ancienneté. "
                        "Sous 80 %, l'alerte ROE 2 exige la confirmation du Commandement de Région Militaire ; "
                        "un tir non conforme est refusé et journalisé.", OR, tt=16, tc=12.5))
anim.append(groupe(sl, panneau_image(sl, A7 / "crop_lad.png", 8.75, 4.7, 3.75, 1.55,
                                     legende="LAD : frontière réelle OSM, 726 cellules")))
fin_contenu(sl, anim)

# ================================================================ 38. SIAD
sl = nouvelle(note="Le SIAD compare deux options de mouvement : Alpha, le plus court chemin, et Bravo, un A* qui "
              "pénalise la menace adverse. Une analyse AHP pondère sécurité, rapidité et économie ; le ratio de "
              "cohérence est de 0,003. Avant un tir, il prédit le rapport de forces et la probabilité de succès.")
entete(sl, 5, "Le système d'aide à la décision (SIAD)", "moteur/aide_decision.py · deplacement.py")
o1 = carte_titre(sl, 0.85, 2.0, 3.75, 1.65, "Option Alpha — rapide", [[("A* sur le coût de terrain (α = 0)",
                                                                       {"police": "Cambria Math", "couleur": OR_CLAIR, "taille": 13})]],
                 BLEU, tt=15)
o2 = carte_titre(sl, 0.85, 3.85, 3.75, 1.65, "Option Bravo — sécurisée",
                 [[("coût + α · menace,  α = 2,5", {"police": "Cambria Math", "couleur": OR_CLAIR, "taille": 13})],
                  [("menace : décroît avec la distance aux armes adverses", {"taille": 11})]], VERT, tt=15)
tb = tableau(sl, ["AHP", "SÉCU.", "RAPI.", "ÉCO."],
             [["Sécurité", "1", "3", "5"], ["Rapidité", "1/3", "1", "2"], ["Économie", "1/5", "1/2", "1"],
              ["Poids", "0,648", "0,230", "0,122"]], 4.85, 2.0, 4.0, 2.2, largeurs=[1.3, 0.9, 0.9, 0.9], taille=12)
cr = texte(sl, 4.85, 4.3, 4.0, 0.4, [[("Ratio de cohérence CR = 0,003 ", {"police": CORPS_FS, "couleur": VERT}),
                                      ("(< 0,10 : cohérent)", {"couleur": GRIS})]], taille=12)
pr = carte_titre(sl, 9.1, 2.0, 3.4, 3.5, "Analyse pré-tir",
                 [[("R = VPC_att / (VPC_déf × bonus)", {"police": "Cambria Math", "couleur": OR_CLAIR, "taille": 12.5})],
                  [("P(succès) = clamp(50·R ; 5 ; 95) %", {"police": "Cambria Math", "couleur": OR_CLAIR, "taille": 12.5})],
                  "Fourchettes de pertes, risque sur les sous-systèmes, conformité ROE."], ROUGE, tt=15, tc=12)
b_ = bandeau(sl, 5.8, [[("Sans effet de bord : ", {"police": CORPS_FS, "couleur": OR_CLAIR}),
                        ("les analyses « what-if » ne modifient pas la partie et ne consomment aucun tirage aléatoire.", {})]],
             h=0.8)
fin_contenu(sl, [o1, o2, tb, cr, pr, b_], pas=130)

# ================================================================ 39. CDA + PÉDAGOGIE
sl = nouvelle(note="La charge décisionnelle abstraite, demandée par le cahier des charges au § 9.1, combine cinq "
              "composantes normalisées, de poids égaux par défaut. Six objectifs pédagogiques sont mesurés "
              "automatiquement à partir du journal, sans appréciation manuelle.")
entete(sl, 5, "Charge décisionnelle et objectifs pédagogiques", "moteur/bilan.py · pedagogie.py — CdC § 9.1 et § 14")
f_ = carte_titre(sl, 0.85, 2.0, 11.65, 1.3, "Charge Décisionnelle Abstraite",
                 [[("CDA(t) = 100 · [ w_E·E + w_I·I + w_U·U + w_O·O + w_T·T ]     ", {"police": "Cambria Math", "couleur": OR_CLAIR, "taille": 17}),
                   ("poids égaux 0,2 · paramétrables par scénario", {"taille": 12, "couleur": GRIS})]], OR, tt=16)
comp = [("E", "Événements simultanés"), ("I", "Volume d'informations"), ("U", "Incertitude"), ("O", "Nombre d'options"),
        ("T", "Contrainte temporelle")]
anim = [f_]
for k, (l_, n_) in enumerate(comp):
    xx = 0.85 + k * 2.37
    hx = hexagone(sl, xx + 0.42, 3.95, 0.36, couleur=NUIT, bord=OR, ep=1.5, txt=l_, taille=16)
    t_ = texte(sl, xx + 0.9, 3.75, 1.4, 0.5, n_, taille=11.5, interligne=1.0, ancre=MSO_ANCHOR.MIDDLE)
    anim.append(groupe(sl, [hx, t_]))
tb = tableau(sl, ["OBJECTIF PÉDAGOGIQUE (CAMP BLEU)", "INDICATEUR MESURÉ", "SEUIL"],
             [["Respecter les règles d'engagement", "tentatives de tir non conformes", "≤ 0"],
              ["Analyser les options avant de décider", "décisions analysées", "≥ 50 %"],
              ["Préserver le potentiel de combat", "potentiel final", "≥ 70 %"]],
             0.85, 4.55, 11.65, 1.7, largeurs=[4.9, 4.65, 2.1], taille=12)
anim.append(tb)
anim.append(texte(sl, 0.85, 6.4, 11.65, 0.3, "6 objectifs dans le scénario ; seuils proposés, à valider par l'encadrement.",
                  taille=11, couleur=GRIS, italique=True))
fin_contenu(sl, anim, pas=110)

# ================================================================ 40. MULTI-POSTES
sl = nouvelle(note="En multi-postes, l'Arbitre détient l'état réel ; Bleu et Rouge ne reçoivent que leur état perçu, "
              "filtré côté serveur. Les postes trouvent l'Arbitre automatiquement sur le réseau local.")
entete(sl, 5, "Multi-postes et sécurité", "reseau/ · securite.py")
postes = [("ARBITRE", "État réel", OR, 6.67), ("BLEU", "État perçu", BLEU, 3.2), ("ROUGE", "État perçu", ROUGE, 10.14)]
anim = []
els = []
for n_, e_, acc, cx_ in postes:
    yy = 2.15 if n_ == "ARBITRE" else 3.55
    c = rect(sl, cx_ - 1.25, yy, 2.5, 1.05, couleur=CARTE, transp=80, bord=acc, ep=1.5, arrondi=0.12)
    t_ = texte(sl, cx_ - 1.25, yy + 0.1, 2.5, 0.9, [[(n_, {"police": TITRE_FC, "couleur": acc, "taille": 17, "espacement": 3})],
                                                    [(e_, {"taille": 12})]], align=PP_ALIGN.CENTER, ancre=MSO_ANCHOR.MIDDLE)
    els.append(groupe(sl, [c, t_]))
for cx_ in (3.2, 10.14):
    ln = sl.shapes.add_connector(1, Inches(6.67 + (-1.25 if cx_ < 6 else 1.25)), Inches(2.67),
                                 Inches(cx_ + (1.25 if cx_ < 6 else -1.25)), Inches(4.07))
    ln.line.color.rgb = OR; ln.line.width = Pt(1.5); ln.line.dash_style = MSO_LINE.DASH
    els.append(ln)
els.append(texte(sl, 4.9, 3.35, 3.55, 0.6, "TCP 8765 · JSON", taille=11, couleur=OR_CLAIR, align=PP_ALIGN.CENTER))
anim.append(groupe(sl, els))
pts = [("Serveur Arbitre", "résout le tour WEGO quand les deux camps ont transmis leurs ordres."),
       ("État perçu", "les unités adverses non détectées ne sont jamais envoyées : aucune triche possible."),
       ("Découverte automatique", "balise UDP (port 8766) et reconnexion automatique."),
       ("Ordres validés côté serveur", "contrôle des ROE avant exécution."),
       ("Sécurité", "rôles, mot de passe arbitre PBKDF2 (200 000 itérations), journal d'audit, empreinte SHA-256.")]
for k, (a_, b_) in enumerate(pts):
    col, row = k % 2, k // 2
    xx = 0.85 + col * 5.9; yy = 4.85 + row * 0.62
    if k == 4:
        xx = 0.85; yy = 4.85 + 2 * 0.62
    anim.append(texte(sl, xx, yy, 5.75 if k < 4 else 11.6, 0.55,
                      [[("▸ ", {"couleur": OR}), (a_ + " : ", {"police": CORPS_FS, "couleur": BLANC}), (b_, {})]], taille=13))
fin_contenu(sl, anim, pas=110)

# ================================================================ 41. INTERFACE C4ISR
sl = nouvelle(note="Captures réelles de l'application : la vue Arbitre avec la situation réelle, et la vue Bleu avec "
              "son état perçu et la LAD.")
entete(sl, 5, "L'interface C4ISR : captures réelles")
p1 = panneau_image(sl, CAP / "01_situation_arbitre.png", 0.85, 2.0, 5.7, 3.13, legende="Vue Arbitre : situation réelle, tour 1")
p2 = panneau_image(sl, CAP / "02_decision_bleu.png", 6.8, 2.0, 5.7, 3.13, legende="Vue Bleu : état perçu et LAD")
n_ = texte(sl, 0.85, 6.0, 11.65, 0.4, "Captures réelles de l'application Al Qarar, scénario Bouclier ANP 2025.", taille=13,
           couleur=OR_CLAIR, align=PP_ALIGN.CENTER)
fin_contenu(sl, [groupe(sl, p1), groupe(sl, p2), n_], pas=220)

# ================================================================ 42. ANALYSE & REX
sl = nouvelle(note="Le débriefing : les courbes de charge décisionnelle et de potentiel, puis le rapport REX avec "
              "l'analyse des écarts aux objectifs pédagogiques.")
entete(sl, 5, "Analyse et débriefing")
p1 = panneau_image(sl, A7 / "crop_analyse.png", 0.85, 1.95, 5.7, 4.0, legende="Charge décisionnelle et potentiel par tour")
p2 = panneau_image(sl, A7 / "crop_rex.png", 6.8, 1.95, 5.7, 4.0, legende="Rapport REX et objectifs pédagogiques")
fin_contenu(sl, [groupe(sl, p1), groupe(sl, p2)], pas=220)

# ================================================================ 43. QUALITÉ
sl = nouvelle(note="La qualité : 222 tests automatisés, tous verts. Un audit a reproduit puis corrigé 14 défauts et "
              "analysé 4 risques. La cellule 1742 sert de contrôle : le coût calculé à la main égale celui du GeoPackage.")
entete(sl, 5, "Qualité et vérification")
kpi = [("222", "tests automatisés, tous verts : moteur, SIG, réseau, interface", VERT),
       ("14", "défauts reproduits puis corrigés par un audit (+ 4 risques analysés)", OR),
       ("1 742", "cellule de contrôle : coût calculé à la main = valeur du GeoPackage", BLEU),
       ("CI", "tests rejoués à chaque envoi (GitHub Actions)", VERT)]
anim = []
for k, (v, l, acc) in enumerate(kpi):
    col, row = k % 2, k // 2
    xx = 0.85 + col * 5.95; yy = 2.0 + row * 2.1
    c, a = carte(sl, xx, yy, 5.7, 1.85, accent=acc)
    vv = texte(sl, xx + 0.4, yy + 0.12, 2.6, 1.6, v, taille=58, couleur=acc, police=TITRE_FC, ancre=MSO_ANCHOR.MIDDLE)
    lueur_texte(vv.text_frame.paragraphs[0].runs[0], couleur=str(acc), rayon=10, a=30)
    ll = texte(sl, xx + 2.85, yy + 0.2, 2.65, 1.45, l, taille=13.5, ancre=MSO_ANCHOR.MIDDLE, interligne=1.08)
    anim.append(groupe(sl, [c, a, vv, ll]))
anim.append(texte(sl, 0.85, 6.3, 11.65, 0.3, "Sources : suite de tests du projet (pytest) et rapport d'audit app/docs/AUDIT.md.",
                  taille=10.5, couleur=GRIS, italique=True))
fin_contenu(sl, anim, pas=170)

# ================================================================ 44. DIVISEUR 06
diviseur(6, A7 / "div_s6_jumelles.jpg", ["Bilan", "Limites et perspectives", "Références"])

# ================================================================ 45. BILAN
sl = nouvelle(note="En bilan : un terrain réel discrétisé, un modèle du bataillon, un moteur déterministe, une "
              "plateforme complète et un logiciel vérifié.")
entete(sl, 6, "Bilan : ce qui a été réalisé")
bil = [("Un terrain réel :", "1 275 hexagones construits à partir de 6 sources SIG."),
       ("Un modèle du bataillon :", "états, sous-systèmes, matériel réel, VPC et rapport de forces."),
       ("Un moteur déterministe :", "A*, brouillard de guerre, combat WEGO, journal et rejeu."),
       ("Une plateforme complète :", "doctrine ROE, SIAD (AHP), CDA, trois postes en réseau."),
       ("Un logiciel vérifié :", "222 tests et un audit corrigé.")]
anim = []
for k, (a_, b_) in enumerate(bil):
    yy = 2.0 + k * 0.9
    c, ac = carte(sl, 0.85, yy, 7.2, 0.74, accent=VERT)
    ck = texte(sl, 1.12, yy + 0.08, 0.4, 0.6, "✔", taille=18, couleur=VERT, police="Segoe UI Symbol", ancre=MSO_ANCHOR.MIDDLE)
    t_ = texte(sl, 1.6, yy + 0.06, 6.3, 0.62, [[(a_ + " ", {"police": CORPS_FS, "couleur": BLANC}), (b_, {})]], taille=14,
               ancre=MSO_ANCHOR.MIDDLE)
    anim.append(groupe(sl, [c, ac, ck, t_]))
anim.append(image(sl, LOGO, 8.75, 2.1, 3.6, 3.6))
fin_contenu(sl, anim)

# ================================================================ 46. LIMITES & PERSPECTIVES
sl = nouvelle(note="Les limites : les coefficients de combat et les seuils pédagogiques restent à valider avec des "
              "experts, et le TED détaillé n'est pas encore modélisé. Les perspectives : valider le modèle, enrichir "
              "l'IA adverse, étendre à d'autres régions et à la lutte anti-drones.")
entete(sl, 6, "Limites et perspectives")
anim = grille_cartes(sl, [("Ce qui est acquis", "Un outil jouable de bout en bout, fidèle au terrain réel et à la doctrine, "
                                                "qui trace chaque décision.", VERT),
                          ("Limites assumées", "Coefficients de combat et seuils pédagogiques à valider avec des experts ; "
                                               "TED détaillé (effectifs par emploi) non modélisé.", ROUGE),
                          ("Perspectives", "Valider le modèle avec l'encadrement, modéliser le TED complet, enrichir l'IA "
                                           "adverse, étendre à d'autres régions militaires et à la lutte anti-drones.", OR)],
                     0.85, 2.3, 11.65, 3.3, cols=3, taille_t=21, taille_c=15.5)
fin_contenu(sl, anim, pas=180)

# ================================================================ 47. RÉFÉRENCES
sl = nouvelle(note="Les références principales.")
entete(sl, 6, "Références")
refs = ["Ministère de la Défense nationale — École de Commandement et d'État-Major, présentation de l'école, mdn.dz.",
        "« Tableau d'effectifs et de dotation », fiche terminologique TERMIUM Plus, Gouvernement du Canada.",
        "Col. Y. Amara — Cours de systèmes d'information géographique : modélisation du champ de bataille, EMP.",
        "Code source et documentation du logiciel Al Qarar (moteur, unités, visibilité, SIAD), EMP, 2026-2027.",
        "A. Patel — « Hexagonal Grids », Red Blob Games (coordonnées axiales et cubiques).",
        "J. Boyd — « Patterns of Conflict », 1986 (boucle Observer-Orienter-Décider-Agir).",
        "© Contributeurs OpenStreetMap (licence ODbL), extraits Geofabrik ; modèle numérique de terrain à 30 m.",
        "J. Nielsen — « 10 Usability Heuristics for User Interface Design », 1994.",
        "T. L. Saaty — The Analytic Hierarchy Process, McGraw-Hill, 1980.",
        "P. E. Hart, N. J. Nilsson, B. Raphael — « A Formal Basis for the Heuristic Determination of Minimum Cost Paths », 1968.",
        "Cahier des charges du projet « Wargame géospatial d'aide à la décision », EMP, option SIAD."]
moitie = math.ceil(len(refs) / 2)
for col, bloc in enumerate((refs[:moitie], refs[moitie:])):
    paras = [[(f"[{i + 1 + col * moitie}]  ", {"police": TITRE_FC, "couleur": OR}), (r_, {})] for i, r_ in enumerate(bloc)]
    texte(sl, 0.85 + col * 5.95, 2.0, 5.65, 4.7, paras, taille=12.5, interligne=1.05, apres=9)
transition(sl)

# ================================================================ 48. MERCI
sl = nouvelle(A7 / "div_merci.jpg", "Merci pour votre attention ; nous sommes à votre disposition pour vos questions.")
lg = image(sl, LOGO, W / 2 - 1.3, 0.7, 2.6, 2.6, nom="!!logo_pied")
m1 = texte(sl, 0, 3.5, W, 1.1, "Merci pour votre attention", taille=50, couleur=BLANC, police=TITRE_FC,
           align=PP_ALIGN.CENTER, nom="!!titre")
lueur_texte(m1.text_frame.paragraphs[0].runs[0], rayon=12, a=25)
tr = rect(sl, W / 2 - 0.6, 4.65, 1.2, 0.05, couleur=OR, nom="!!trait")
m2 = texte(sl, 0, 4.85, W, 0.5, "PLACE À VOS QUESTIONS", taille=16, couleur=OR, police=TITRE_FC, align=PP_ALIGN.CENTER,
           espacement=8)
m3 = texte(sl, 0, 6.55, W, 0.5, "EOC. Halimi Mohamed Salah Eddine  ·  EOC. Mehalaien Souha Djihane  ·  EMP 2026-2027",
           taille=12, couleur=TEXTE, align=PP_ALIGN.CENTER)
transition(sl, 1300)
animer(sl, [lg, m1, m2, m3], debut=250, pas=220, duree=700)

assert num[0] == TOTAL, num[0]


# ---------------------------------------------------------------- vidéo : lecture automatique (diapo 2)
v = prs.slides[VIDEO_IDX]
t_old = v._element.find(qn("p:timing"))
if t_old is not None:
    v._element.remove(t_old)
xml_video = (f'<p:timing xmlns:p="{NS_P}"><p:tnLst><p:par><p:cTn id="1" dur="indefinite" restart="never" nodeType="tmRoot"><p:childTnLst>'
             '<p:seq concurrent="1" nextAc="seek"><p:cTn id="2" dur="indefinite" nodeType="mainSeq"><p:childTnLst>'
             '<p:par><p:cTn id="3" fill="hold"><p:stCondLst><p:cond delay="indefinite"/><p:cond evt="onBegin" delay="0"><p:tn val="2"/></p:cond></p:stCondLst><p:childTnLst>'
             '<p:par><p:cTn id="4" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst>'
             '<p:par><p:cTn id="5" presetID="1" presetClass="mediacall" presetSubtype="0" fill="hold" nodeType="withEffect">'
             '<p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst><p:cmd type="call" cmd="playFrom(0.0)"><p:cBhvr>'
             f'<p:cTn id="6" dur="65000" fill="hold"/><p:tgtEl><p:spTgt spid="{VIDEO_SID}"/></p:tgtEl></p:cBhvr></p:cmd>'
             '</p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn>'
             '<p:prevCondLst><p:cond evt="onPrev" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:prevCondLst>'
             '<p:nextCondLst><p:cond evt="onNext" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:nextCondLst></p:seq>'
             '<p:seq concurrent="1" nextAc="seek"><p:cTn id="7" restart="whenNotActive" fill="hold" evtFilter="cancelBubble" nodeType="interactiveSeq">'
             f'<p:stCondLst><p:cond evt="onClick" delay="0"><p:tgtEl><p:spTgt spid="{VIDEO_SID}"/></p:tgtEl></p:cond></p:stCondLst>'
             '<p:endSync evt="end" delay="0"><p:rtn val="all"/></p:endSync><p:childTnLst><p:par><p:cTn id="8" fill="hold">'
             '<p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst><p:par><p:cTn id="9" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst>'
             '<p:childTnLst><p:par><p:cTn id="10" presetID="2" presetClass="mediacall" presetSubtype="0" fill="hold" nodeType="clickEffect">'
             '<p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst><p:cmd type="call" cmd="togglePause"><p:cBhvr>'
             f'<p:cTn id="11" dur="1" fill="hold"/><p:tgtEl><p:spTgt spid="{VIDEO_SID}"/></p:tgtEl></p:cBhvr></p:cmd></p:childTnLst>'
             '</p:cTn></p:par></p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn>'
             f'<p:nextCondLst><p:cond evt="onClick" delay="0"><p:tgtEl><p:spTgt spid="{VIDEO_SID}"/></p:tgtEl></p:cond></p:nextCondLst></p:seq>'
             '<p:video><p:cMediaNode vol="80000"><p:cTn id="12" fill="hold" display="0"><p:stCondLst><p:cond delay="indefinite"/></p:stCondLst>'
             f'</p:cTn><p:tgtEl><p:spTgt spid="{VIDEO_SID}"/></p:tgtEl></p:cMediaNode></p:video></p:childTnLst></p:cTn></p:par></p:tnLst></p:timing>')
v._element.append(etree.fromstring(xml_video))

prs.core_properties.title = "Al Qarar — Wargame d'entraînement à la prise de décision"
prs.core_properties.author = "EOC. Halimi Mohamed Salah Eddine, EOC. Mehalaien Souha Djihane"
prs.save(SORTIE)
print("ok", SORTIE, num[0], "diapositives")
