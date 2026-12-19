"""Présentation de soutenance v7 — Al Qarar (thème C4ISR sombre, or & vert ANP).
Même structure que la v6 (43 diapositives, même ordre) : les notes de l'orateur sont reprises.
Usage : python presentation/build/construire_v7.py"""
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
TOTAL = 42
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


