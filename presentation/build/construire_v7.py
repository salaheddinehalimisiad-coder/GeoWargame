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
SORTIE = ICI / "Al_Qarar_soutenance_v7.pptx"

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
TOTAL = 43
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


def nouvelle(fond=A7 / "fond.png"):
    sl = prs.slides.add_slide(VIDE)
    num[0] += 1
    image(sl, fond, 0, 0, W, H, mode="remplir", nom="!!fond" if fond == A7 / "fond.png" else "fond_photo")
    note = notes_v6[num[0] - 1] if num[0] - 1 < len(notes_v6) else ""
    note = note.replace("216 tests", "222 tests").replace("216", "222").replace("Bouclier · SIAD", "Al Qarar")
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


def diviseur(sec, fond, programme):
    sl = nouvelle(fond)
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


# ================================================================ 1. COUVERTURE
sl = nouvelle(A7 / "div_couverture.jpg")
image(sl, ICI / "assets" / "mdn-embleme.png", 0.6, 0.45, 0.85, 0.85)
texte(sl, 1.6, 0.52, 7, 0.8, ["MINISTÈRE DE LA DÉFENSE NATIONALE", "ÉCOLE MILITAIRE POLYTECHNIQUE"], taille=12,
      couleur=BLANC, police=TITRE_FC, espacement=3, interligne=1.15)
image(sl, ICI / "assets" / "emp-embleme.png", W - 1.45, 0.45, 0.85, 0.85)
t1 = texte(sl, 0.75, 1.75, 8, 0.35, "PROJET DE FIN D'ÉTUDES  ·  2026-2027", taille=13, couleur=OR, police=TITRE_FC,
           espacement=5)
t2 = texte(sl, 0.7, 2.15, 8, 1.3, "AL QARAR", taille=88, couleur=BLANC, police=TITRE_FC, espacement=6, nom="!!titre")
lueur_texte(t2.text_frame.paragraphs[0].runs[0], rayon=14, a=35)
t3 = texte(sl, 0.75, 3.55, 7.6, 1.1, [[("Développement d'un ", {}), ("Wargame", {"couleur": OR_CLAIR})],
                                      "pour l'entraînement à la prise de décision"], taille=26, couleur=BLANC,
           police=TITRE_F, interligne=1.0)
rect(sl, 0.78, 4.85, 0.9, 0.05, couleur=OR, nom="!!trait")
t4 = texte(sl, 0.75, 5.05, 7.5, 0.6, [[("Génie Informatique  ·  Option SIAD ", {}),
                                       ("(Système d'Information et Aide à la Décision)", {"couleur": GRIS})],
                                      [("Module : SIG / IHM", {"couleur": GRIS})]], taille=12, couleur=TEXTE,
           interligne=1.2)
t5 = texte(sl, 0.75, 5.95, 4.2, 1.0, [[("RÉALISÉ PAR", {"police": TITRE_FC, "couleur": OR, "espacement": 2, "taille": 10})],
                                      "EOC. Halimi Mohamed Salah Eddine", "EOC. Mehalaien Souha Djihane"],
           taille=13, couleur=BLANC, police=CORPS_FS, interligne=1.15)
t6 = texte(sl, 5.1, 5.95, 3.5, 1.0, [[("ENCADRÉ PAR", {"police": TITRE_FC, "couleur": OR, "espacement": 2, "taille": 10})],
                                     "Col. Yacine Amara"], taille=13, couleur=BLANC, police=CORPS_FS, interligne=1.15)
lg = image(sl, LOGO, 8.75, 1.55, 4.0, 4.0, nom="!!logo_pied")
texte(sl, 8.55, 5.7, 4.4, 0.4, "Système tactique de décision militaire", taille=13, couleur=OR_CLAIR,
      police=TITRE_F, align=PP_ALIGN.CENTER, espacement=1)
transition(sl, 1200)
animer(sl, [t1, t2, t3, t4, lg, t5, t6], debut=200, pas=170, duree=650)

# ================================================================ 2. VIDÉO
sl = nouvelle(A7 / "fond.png")
film = sl.shapes.add_movie(str(RACINE / "Montage_Al_Qarar_v2.mp4"), 0, 0, prs.slide_width, prs.slide_height,
                           poster_frame_image=str(A7 / "poster_montage.jpg"), mime_type="video/mp4")
film.name = "Montage Al Qarar"
transition(sl, 900)
VIDEO_SID = film.shape_id

# ================================================================ 3. PLAN
sl = nouvelle()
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

# ================================================================ 4. DIVISEUR 01
diviseur(1, A7 / "div_s1_reunion.jpg", ["Préparation au combat", "Apport d'un outil informatique", "Problématique",
                                         "Objectifs"])

# ================================================================ 5. PRÉPARATION AU COMBAT
sl = nouvelle(); entete(sl, 1, "La préparation au combat : planifier, puis conduire")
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
    t_ = texte(sl, 7.8, yy, 4.9, 1.0, [[(a, {"police": TITRE_FC, "couleur": BLANC, "taille": 18})], b], taille=13,
               interligne=1.05)
    anim.append(groupe(sl, [h_, t_]))
fin_contenu(sl, anim)

# ================================================================ 6. APPORT D'UN OUTIL
sl = nouvelle(); entete(sl, 1, "Planifier hors ligne : l'apport d'un outil informatique")
anim = grille_cartes(sl, [
    ("Théâtre géospatial", "Une représentation numérique fidèle du terrain réel des opérations."),
    ("Forces en présence", "Les ressources des forces amies et ennemies, et leur état.", BLEU),
    ("Contraintes intégrées", "Relief, occupation du sol, mobilité des moyens, règles d'engagement.", VERT),
    ("Gain en ressources", "On teste une manœuvre sans engager carburant, munitions ni matériels."),
    ("Décision rejouable", "Chaque choix est tracé, rejoué et analysé au débriefing.", VERT)],
    0.85, 2.05, 11.65, 4.5, cols=3, taille_t=19, taille_c=14)
fin_contenu(sl, anim)

# ================================================================ 7. PROBLÉMATIQUE
sl = nouvelle(A7 / "div_problematique.jpg")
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
sl = nouvelle(); entete(sl, 1, "Objectifs du projet")
obj = [("Modéliser", "le terrain réel en une grille hexagonale à partir de données SIG."),
       ("Représenter", "le bataillon : son état, son potentiel et le rapport de forces."),
       ("Simuler", "l'engagement avec un moteur déterministe et le brouillard de guerre."),
       ("Aider", "la décision dans le respect des règles d'engagement de l'ANP."),
       ("Rejouer", "chaque décision pour le débriefing.")]
anim = []
for k, (a, b) in enumerate(obj):
    yy = 2.0 + k * 0.9
    c, ac = carte(sl, 0.85, yy, 6.9, 0.74, accent=VERT if k % 2 else OR)
    t_ = texte(sl, 1.15, yy + 0.06, 6.4, 0.62, [[(a + "  ", {"police": TITRE_FC, "couleur": OR_CLAIR, "taille": 18}),
                                                 (b, {})]], taille=14, ancre=MSO_ANCHOR.MIDDLE)
    anim.append(groupe(sl, [c, ac, t_]))
anim.append(groupe(sl, panneau_image(sl, V6M / "image160.jpg", 8.25, 2.05, 4.3, 4.3, clair=True)))
fin_contenu(sl, anim)

# ================================================================ 9. DIVISEUR 02
diviseur(2, A7 / "div_s2_terrain.jpg", ["SIG", "MNT", "Couches vectorielles", "Systèmes de coordonnées",
                                         "Représentation hétérogène"])

# ================================================================ 10. SIG
sl = nouvelle(); entete(sl, 2, "Le Système d'Information Géographique (SIG)")
d1 = texte(sl, 0.85, 1.95, 11.6, 1.0, [[("Un SIG ", {"police": CORPS_FS, "couleur": BLANC}),
                                        ("acquiert, stocke, analyse et affiche des données localisées ; il superpose des "
                                         "couches thématiques sur un même référentiel et calcule sur l'espace : pentes, "
                                         "distances, intersections.", {})]], taille=16, interligne=1.15)
p_ = panneau_image(sl, V6M / "image161.png", 0.85, 3.2, 11.65, 3.1, clair=True,
                   legende="Quatre couches issues de nos données réelles : relief, pente, couvert végétal, routes")
fin_contenu(sl, [d1, groupe(sl, p_)])

# ================================================================ 11. MNT
sl = nouvelle(); entete(sl, 2, "Le MNT : décrire le relief du théâtre des opérations")
anim = puces_hex(sl, [("Matrice d'altitudes :", "une grille régulière, chaque pixel porte une altitude."),
                      ("Sol nu simplifié :", "sans bâti ni végétation, seul le relief est représenté."),
                      ("Représentation univoque :", "une seule altitude par position (x, y)."),
                      ("Notre MNT :", "pixels de 30 m, d'où l'on dérive la pente."),
                      ("Usage :", "coût du mouvement, ligne de vue, couvert du défenseur.")], 0.85, 2.0, 6.6, pas=0.88)
anim.append(groupe(sl, panneau_image(sl, V6M / "image162.png", 7.75, 2.1, 4.8, 3.9, clair=True)))
fin_contenu(sl, anim)

# ================================================================ 12. VECTEURS
sl = nouvelle(); entete(sl, 2, "Les couches vectorielles : points, polylignes, polygones")
anim = grille_cartes(sl, [("Points", "Objets ponctuels : localités, objectifs, postes d'observation."),
                          ("Polylignes", "Objets linéaires : routes, pistes, cours d'eau.", BLEU),
                          ("Polygones", "Surfaces : occupation du sol, forêts, zones urbaines, frontière.", VERT),
                          ("Attributs", "Chaque objet porte ses propriétés : catégorie de route, classe de sol.")],
                     0.85, 2.0, 6.5, 3.75, cols=2, taille_t=17, taille_c=13)
anim.append(groupe(sl, panneau_image(sl, V6M / "image163.png", 7.7, 2.05, 4.85, 3.7, clair=True)))
anim.append(texte(sl, 0.85, 6.05, 11.7, 0.5, [[("Nos vecteurs : ", {"police": CORPS_FS, "couleur": OR_CLAIR}),
                                               ("routes, cours d'eau et occupation du sol issus d'OpenStreetMap.", {})]],
                  taille=14))
fin_contenu(sl, anim)

# ================================================================ 13. COORDONNÉES
sl = nouvelle(); entete(sl, 2, "Systèmes de coordonnées : de WGS 84 à UTM 30N")
p_ = panneau_image(sl, V6M / "image164.png", 0.85, 2.0, 11.65, 3.35, clair=True,
                   legende="La même zone en degrés (WGS 84) puis en mètres (UTM 30N)")
c1, a1 = carte(sl, 0.85, 5.85, 5.7, 0.85, accent=ROUGE)
t1 = texte(sl, 1.15, 5.9, 5.3, 0.75, [[("WGS 84 (degrés)  ", {"police": TITRE_FC, "couleur": BLANC}),
                                       ("format des données ouvertes : inadapté aux distances et surfaces.", {})]],
           taille=12.5, ancre=MSO_ANCHOR.MIDDLE)
c2, a2 = carte(sl, 6.8, 5.85, 5.7, 0.85, accent=VERT)
t2 = texte(sl, 7.1, 5.9, 5.3, 0.75, [[("UTM 30N — EPSG:32630  ", {"police": TITRE_FC, "couleur": BLANC}),
                                      ("tout est projeté en mètres : une même surface par cellule.", {})]],
           taille=12.5, ancre=MSO_ANCHOR.MIDDLE)
fin_contenu(sl, [groupe(sl, p_), groupe(sl, [c1, a1, t1]), groupe(sl, [c2, a2, t2])])

# ================================================================ 14. HÉTÉROGÈNE
sl = nouvelle(); entete(sl, 2, "Une représentation hétérogène, à unifier")
tb = tableau(sl, ["SOURCE", "NATURE / FORMAT", "GÉOMÉTRIE", "AGRÉGATION (CELLULE)"],
             [["MNT", "Raster / GeoTIFF", "Pixels de 30 m", "Altitude moyenne, min, max"],
              ["Pente", "Raster dérivé", "Pixels de 30 m", "Pente moyenne et maximale"],
              ["Masque d'eau", "Raster / GeoTIFF", "Pixels de 30 m", "Part de surface en eau"],
              ["Occupation du sol", "Vecteur / GeoPackage", "Polygones", "Part de surface par classe"],
              ["Hydrographie", "Vecteur / GeoPackage", "Polylignes", "Longueur de cours d'eau"],
              ["Routes", "Vecteur / GeoPackage", "Polylignes", "Longueur par catégorie"]],
             0.85, 2.0, 11.65, 3.6, largeurs=[2.4, 2.9, 2.6, 3.75], taille=13)
c, a = carte(sl, 0.85, 5.9, 11.65, 0.8, accent=OR)
t_ = texte(sl, 1.15, 5.95, 11.2, 0.7, [[("Six sources, deux natures, trois géométries : ", {"police": CORPS_FS, "couleur": BLANC}),
                                        ("inexploitables telles quelles dans une simulation interactive. ", {}),
                                        ("Il faut unifier la représentation.", {"couleur": OR_CLAIR, "police": CORPS_FS})]],
           taille=14, ancre=MSO_ANCHOR.MIDDLE)
fin_contenu(sl, [tb, groupe(sl, [c, a, t_])])

# ================================================================ 15. DIVISEUR 03
diviseur(3, A7 / "div_s3_chars.jpg", ["Discrétisation", "Cellule hexagonale", "1 275 hexagones", "Chaîne SIG",
                                       "Coût de mouvement", "Carte de jeu"])

# ================================================================ 16. DISCRÉTISER
sl = nouvelle(); entete(sl, 3, "Discrétiser le champ de bataille : triangle, carré ou hexagone ?")
d1 = texte(sl, 0.85, 1.95, 11.6, 0.9, [[("Discrétiser, c'est simplifier et unifier : ", {"police": CORPS_FS, "couleur": BLANC}),
                                        ("une grille régulière où chaque cellule agrège les données SIG, pour des "
                                         "traitements rapides et homogènes.", {})]], taille=16, interligne=1.15)
p_ = panneau_image(sl, V6M / "image165.png", 1.6, 2.95, 10.1, 3.3, clair=True,
                   legende="L'hexagone : 6 voisins, tous à la même distance — le seul pavage régulier isotrope")
fin_contenu(sl, [d1, groupe(sl, p_)])

# ================================================================ 17. CELLULE
sl = nouvelle(); entete(sl, 3, "Choix de la cellule et de sa taille")
anim = puces_hex(sl, [("Côté a = 2 887 m :", "5 km entre les centres de deux cellules voisines."),
                      ("Aire ≈ 21,7 km² :", "environ 24 000 pixels du MNT agrégés par cellule."),
                      ("Le bataillon,", "plus petite unité autonome, occupe une cellule."),
                      ("Coordonnées axiales (q, r) :", "distance = max(|Δq|, |Δr|, |Δq + Δr|)."),
                      ("Même pas", "que le prototype WarGameQt dont nous sommes partis.")], 0.85, 2.0, 6.9, pas=0.88)
anim.append(groupe(sl, panneau_image(sl, V6M / "image166.png", 8.2, 2.0, 4.3, 4.2, clair=True)))
fin_contenu(sl, anim)

# ================================================================ 18. 1 275 HEXAGONES
sl = nouvelle(); entete(sl, 3, "Notre théâtre, discrétisé en 1 275 hexagones")
stats = [("1 275", "hexagones calculables"), ("2 887 m", "de côté — 5 km entre centres"), ("21,7 km²", "par cellule"),
         ("7 348", "arêtes de voisinage pour l'A*"), ("UTM 30N", "EPSG:32630")]
anim = []
for k, (v, l) in enumerate(stats):
    col, row = k % 2, k // 2
    xx = 0.85 + col * 3.05; yy = 2.0 + row * 1.5
    if k == 4:
        xx = 0.85
    c, a = carte(sl, xx, yy, 2.85 if k < 4 else 5.9, 1.3, accent=OR if k != 3 else VERT)
    t_ = texte(sl, xx + 0.3, yy + 0.15, 5.4, 1.1, [[(v, {"police": TITRE_FC, "couleur": OR_CLAIR, "taille": 30})],
                                                    [(l, {"taille": 12.5})]], taille=12.5, interligne=1.0)
    anim.append(groupe(sl, [c, a, t_]))
anim.append(image(sl, V6M / "image167.png", 6.95, 1.95, 5.9, 4.6))
fin_contenu(sl, anim)

# ================================================================ 19. CHAÎNE SIG
sl = nouvelle(); entete(sl, 3, "La chaîne de traitements SIG",
                        "Des données brutes hétérogènes à une carte de jeu unifiée, calculée une seule fois")
etapes = [("Données sources", "MNT, pente, eau, OSM"), ("Maillage", "grille hexagonale"),
          ("Rasters", "statistiques zonales"), ("Vecteurs", "parts de surface, longueurs"),
          ("Attributs", "coût, graphe de voisinage"), ("GeoPackage", "carte de jeu unique")]
anim = []
for k, (a, b) in enumerate(etapes):
    cx = 1.55 + k * 2.05
    hx = hexagone(sl, cx, 3.45, 0.78, couleur=CARTE, transp=85, bord=OR if k != 5 else VERT, ep=1.75,
                  txt=f"{k + 1:02d}", taille=22, coul_txt=OR if k != 5 else VERT)
    t_ = texte(sl, cx - 0.95, 4.45, 1.9, 0.9, [[(a, {"police": TITRE_FC, "couleur": BLANC, "taille": 15})], b],
               taille=11.5, align=PP_ALIGN.CENTER, couleur=GRIS)
    el = [hx, t_]
    if k < 5:
        fl = sl.shapes.add_shape(MSO_SHAPE.CHEVRON, Inches(cx + 0.86), Inches(3.32), Inches(0.22), Inches(0.26))
        fl.fill.solid(); fl.fill.fore_color.rgb = OR; fl.line.fill.background()
        el.append(fl)
    anim.append(groupe(sl, el))
c, a = carte(sl, 0.85, 5.6, 11.65, 1.05)
t_ = texte(sl, 1.15, 5.65, 11.2, 0.95, "Statistiques zonales pour les rasters, parts de surface et longueurs pour les "
           "vecteurs, puis coût de mouvement et graphe de voisinage : tout est écrit dans un GeoPackage.", taille=14,
           ancre=MSO_ANCHOR.MIDDLE)
anim.append(groupe(sl, [c, a, t_]))
fin_contenu(sl, anim, pas=150)

# ================================================================ 20. COÛT DE MOUVEMENT
sl = nouvelle(); entete(sl, 3, "L'agrégation guidée par la fonction de coût de mouvement")
blocs = [("Le coût de traversée du sol", "C_trafic = Σ partₖ × coûtₖ",
          "route 1 ; plaine 2 ; forêt 3,5 ; urbain 4 ; marécage 6 ; eau : infranchissable.", OR),
         ("Le relief et les moyens en dotation", "C_dépl = C_trafic × f(pente) × bonus route",
          "avec f(pente) = 1 + pente / 25 ; le coût dépend aussi de la mobilité de l'unité : à pied, roues ou chenilles.", BLEU),
         ("Exemple réel — cellule 1742", "C_dépl = 1,44",
          "71 % agricole + 29 % plaine → C_trafic = 2,0 ; pente 2,7° → f = 1,108 ; route principale → × 0,65. "
          "La valeur stockée dans le GeoPackage.", VERT)]
anim = []
for k, (t1_, f_, d_, acc) in enumerate(blocs):
    yy = 2.0 + k * 1.55
    c, a = carte(sl, 0.85, yy, 11.65, 1.38, accent=acc)
    tt = texte(sl, 1.2, yy + 0.18, 4.2, 1.1, [[(t1_, {"police": TITRE_FC, "couleur": BLANC, "taille": 17})]], taille=17)
    ff = texte(sl, 1.2, yy + 0.62, 4.6, 0.6, f_, taille=18, couleur=OR_CLAIR, police="Cambria Math")
    dd = texte(sl, 6.0, yy + 0.18, 6.25, 1.05, d_, taille=13.5, ancre=MSO_ANCHOR.MIDDLE, interligne=1.08)
    anim.append(groupe(sl, [c, a, tt, ff, dd]))
fin_contenu(sl, anim, pas=180)

# ================================================================ 21. CARTE DE JEU
sl = nouvelle(); entete(sl, 3, "La carte de jeu : ce que lit le moteur")
p1 = panneau_image(sl, V6M / "image175.jpg", 0.85, 2.05, 5.7, 3.25, legende="Thème « Altitude » : le relief réel, de 0 à 1 581 m")
p2 = panneau_image(sl, V6M / "image176.jpg", 6.8, 2.05, 5.7, 3.25, legende="Thème « Coût de déplacement » : vert rapide, rouge lent")
n_ = texte(sl, 0.85, 6.15, 11.65, 0.4, "Captures réelles : la même grille que celle produite par la chaîne SIG.",
           taille=13, couleur=OR_CLAIR, align=PP_ALIGN.CENTER)
fin_contenu(sl, [groupe(sl, p1), groupe(sl, p2), n_], pas=220)

# ================================================================ 22. DIVISEUR 04
diviseur(4, A7 / "div_s4_soldats.jpg", ["Le bataillon et son TED", "Potentiel et rapport de forces", "Types d'unités",
                                         "Matériels réels et ORBAT"])

# ================================================================ 23. BATAILLON / TED
sl = nouvelle(); entete(sl, 4, "L'unité : le bataillon et son TED")
anim = puces_hex(sl, [("Unité minimale :", "un pion représente un bataillon entier."),
                      ("TED", "— Tableau d'Effectifs et de Dotation : mission, personnel et matériels autorisés."),
                      ("État :", "santé, moral, munitions, carburant."),
                      ("Sous-systèmes :", "chenilles, moteur, optique, armement, équipage."),
                      ("Données synthétiques", "pour les TED : aucun effectif réel de l'ANP.")], 0.85, 2.0, 6.9, pas=0.88)
anim.append(groupe(sl, panneau_image(sl, V6M / "image177.png", 8.1, 2.3, 4.4, 2.6, clair=True)))
fin_contenu(sl, anim)

# ================================================================ 24. VPC
sl = nouvelle(); entete(sl, 4, "Remplissage, potentiel et rapport de forces")
blocs = [("Remplissage", "Ce qui est réellement présent ÷ ce que le TED autorise, pour le personnel et les matériels.", None, VERT),
         ("Valeur potentielle de combat (VPC)", None,
          "VPC = P_type × Santé × (0,5 + 0,5·Moral) × (0,3 + 0,7·Munitions) × facteurs des sous-systèmes", OR),
         ("Rapport de forces", None,
          "R = VPC_att / (VPC_déf × bonus terrain),   bonus = 1 + 0,5·couvert + min(0,3 ; pente/50) + 0,4·part urbaine", BLEU)]
anim = []
for k, (t1_, d_, f_, acc) in enumerate(blocs):
    yy = 2.0 + k * 1.55
    c, a = carte(sl, 0.85, yy, 11.65, 1.38, accent=acc)
    tt = texte(sl, 1.2, yy + 0.2, 11, 0.45, t1_, taille=18, couleur=BLANC, police=TITRE_FC)
    if d_:
        bb = texte(sl, 1.2, yy + 0.7, 11, 0.6, d_, taille=14.5)
    else:
        bb = texte(sl, 1.2, yy + 0.68, 11, 0.6, f_, taille=16, couleur=OR_CLAIR, police="Cambria Math")
    anim.append(groupe(sl, [c, a, tt, bb]))
fin_contenu(sl, anim, pas=180)

# ================================================================ 25. TYPES D'UNITÉS
sl = nouvelle(); entete(sl, 4, "Les types d'unités et leurs capacités")
tb = tableau(sl, ["TYPE DE BATAILLON", "POTENTIEL P", "MOBILITÉ", "PORTÉE DE TIR"],
             [["Infanterie", "40", "À pied", "1 cellule"], ["Infanterie mécanisée", "60", "Roues", "2 cellules"],
              ["Blindé", "100", "Chenilles", "3 cellules"], ["Artillerie", "70", "Chenilles", "6 cellules (tir indirect)"],
              ["Défense sol-air", "50", "Roues", "4 cellules"], ["Guerre électronique", "20", "Roues", "Brouillage"],
              ["Drone", "80", "Aérien", "4 cellules"]], 0.85, 2.0, 11.65, 3.75, largeurs=[3.4, 2.2, 2.6, 3.45], taille=13)
c, a = carte(sl, 0.85, 6.0, 11.65, 0.72)
t_ = texte(sl, 1.15, 6.03, 11.2, 0.66, "Valeurs paramétrables ; au-delà de 50 % de dégâts, un sous-système est touché : "
           "chenilles → mobilité, optique → détection.", taille=13.5, ancre=MSO_ANCHOR.MIDDLE)
fin_contenu(sl, [tb, groupe(sl, [c, a, t_])])

# ================================================================ 26. MATÉRIELS & ORBAT
sl = nouvelle(); entete(sl, 4, "Des matériels réels et l'ORBAT de l'ANP")
lig = [("Catalogue", "13 matériels réels sourcés : T-90SA, BMP-2M, BM-30 Smerch, Tor-M2…"),
       ("Conversion", "Vitesse → points de mouvement ; autonomie → carburant ; portée → cellules"),
       ("ORBAT", "ANP → 2e Région militaire (Oran) → GTIA « Bouclier »"),
       ("Scénario", "39 bataillons : forces amies (ANP) et force hostile"),
       ("Synthèse", "Potentiel, pertes et logistique suivis tour par tour")]
anim = []
for k, (a_, b_) in enumerate(lig):
    yy = 2.0 + k * 0.86
    c, a = carte(sl, 0.85, yy, 7.0, 0.72, accent=VERT if k % 2 else OR)
    t_ = texte(sl, 1.15, yy + 0.05, 6.5, 0.62, [[(a_.upper() + "   ", {"police": TITRE_FC, "couleur": OR, "taille": 12,
                                                                     "espacement": 2}), (b_, {})]], taille=13.5,
               ancre=MSO_ANCHOR.MIDDLE)
    anim.append(groupe(sl, [c, a, t_]))
anim.append(groupe(sl, panneau_image(sl, A7 / "crop_forces.png", 8.35, 2.0, 4.15, 4.1)))
fin_contenu(sl, anim)

# ================================================================ 27. DIVISEUR 05
diviseur(5, A7 / "div_s5_c4isr.jpg", ["Exigences", "Cas d'utilisation", "Architecture", "Choix techniques",
                                       "Tour de jeu", "ROE", "SIAD", "Multi-postes", "Interface C4ISR", "Qualité"])

# ================================================================ 28. EXIGENCES
sl = nouvelle(); entete(sl, 5, "Les exigences du cahier des charges")
anim = grille_cartes(sl, [("Terrain SIG réel  · § 5", "Relief, couvert, routes et frontière issus de données sourcées."),
                          ("Brouillard de guerre  · § 6", "Chaque camp ne voit que ses contacts : source, capteur, confiance.", BLEU),
                          ("Temps et événements  · § 8", "Horloge, délai de décision, événements planifiés.", VERT),
                          ("Aide à la décision  · § 9", "Options comparées (AHP) et charge décisionnelle mesurée."),
                          ("Multi-postes  · § 11", "Arbitre, Bleu et Rouge en réseau local, sans triche.", BLEU),
                          ("Pédagogie et REX  · § 14", "Objectifs mesurés, rapport de retour d'expérience.", VERT)],
                     0.85, 2.0, 11.65, 4.6, cols=3, taille_t=16.5, taille_c=13.5)
fin_contenu(sl, anim, pas=110)

# ================================================================ 29. CAS D'UTILISATION
sl = nouvelle(); entete(sl, 5, "Les cas d'utilisation : Arbitre, Bleu, Rouge")
p_ = panneau_image(sl, V6M / "image185.png", 1.9, 1.95, 9.55, 4.4, clair=True,
                   legende="Diagramme UML des cas d'utilisation : un même moteur pour les trois rôles")
fin_contenu(sl, [groupe(sl, p_)])

# ================================================================ 30. ARCHITECTURE
sl = nouvelle(); entete(sl, 5, "Architecture logicielle")
blocs = [("SIG et terrain", "Chaîne GeoPandas, Rasterio\nGeoPackage UTM 30N", 0.85, 2.0, VERT),
         ("Moteur de jeu", "Phases, A*, combat, visibilité\nRègles d'engagement, journal", 8.55, 2.0, OR),
         ("Interface C4ISR", "PySide6 : carte, tableau de bord\nAnalyse, rapports, rejeu", 0.85, 4.75, BLEU),
         ("Réseau", "Serveur arbitre : état réel\nPostes Bleu / Rouge : état perçu", 8.55, 4.75, ROUGE)]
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
               d_.split("\n"), taille=12.5, interligne=1.1)
    anim.append(groupe(sl, [c, a, t_]))
anim.append(groupe(sl, lignes))
fin_contenu(sl, anim, pas=160)

# ================================================================ 31. CHOIX TECHNIQUES
sl = nouvelle(); entete(sl, 5, "Choix techniques et leur justification")
tb = tableau(sl, ["CHOIX", "RÔLE", "JUSTIFICATION", "ALTERNATIVE ÉCARTÉE"],
             [["Python 3.10 + PySide6", "Moteur et IHM", "Un seul langage pour SIG, moteur et IHM", "C++ / Qt (prototype)"],
              ["GeoPandas, Rasterio", "Chaîne SIG", "Écosystème SIG ouvert et scriptable", "Calcul à la volée"],
              ["Grille hexagonale axiale", "Terrain de jeu", "Voisinage isotrope, 5 km", "Grille carrée"],
              ["GeoPackage EPSG:32630", "Carte précalculée", "Calcul une fois, ouverture instantanée", "Shapefiles épars"],
              ["Moteur à graine", "Résolution des tours", "Même graine ⇒ même partie : rejeu", "Aléa non contrôlé"],
              ["Sockets TCP + JSON", "Multi-postes", "Protocole lisible et testable", "WebSocket, HTTP"]],
             0.85, 2.0, 11.65, 3.7, largeurs=[3.0, 2.3, 3.7, 2.65], taille=12.5)
c, a = carte(sl, 0.85, 5.95, 11.65, 0.75)
t_ = texte(sl, 1.15, 5.98, 11.2, 0.7, [[("Principe : ", {"police": CORPS_FS, "couleur": OR_CLAIR}),
                                        ("le moteur ne connaît pas l'interface ; tout ce qu'il calcule est testable et rejouable.", {})]],
           taille=14, ancre=MSO_ANCHOR.MIDDLE)
fin_contenu(sl, [tb, groupe(sl, [c, a, t_])])

# ================================================================ 32. TOUR DE JEU
sl = nouvelle(); entete(sl, 5, "Le moteur de jeu : le déroulé d'un tour")
ph = [("Ordres", "Le commandant décide ; le SIAD compare les options et vérifie les ROE.", OR),
      ("Mouvement", "Les ordres s'exécutent simultanément, le long de l'itinéraire A*.", BLEU),
      ("Capteurs", "Chaque camp met à jour ses contacts : le brouillard de guerre.", VERT),
      ("Combat", "Tirs résolus ensemble, pertes, moral, logistique, journal.", ROUGE)]
anim = []
cer = sl.shapes.add_shape(MSO_SHAPE.DONUT, Inches(4.67), Inches(2.25), Inches(4.0), Inches(4.0))
cer.adjustments[0] = 0.012; cer.fill.solid(); cer.fill.fore_color.rgb = BORD; cer.line.fill.background()
centre = texte(sl, 5.17, 3.75, 3.0, 1.0, [[("TOUR", {"police": TITRE_FC, "couleur": OR, "taille": 14, "espacement": 6})],
                                         [("WEGO", {"police": TITRE_FC, "couleur": BLANC, "taille": 30})]],
               align=PP_ALIGN.CENTER)
anim.append(groupe(sl, [cer, centre]))
pos = [(6.67, 2.25, "h"), (8.67, 4.25, "d"), (6.67, 6.25, "b"), (4.67, 4.25, "g")]
bx = [(4.9, 1.75), (9.3, 3.7), (8.4, 5.45), (0.5, 3.7)]
for k, ((a_, b_, acc), (px, py, _), (tx, ty)) in enumerate(zip(ph, pos, bx)):
    hx = hexagone(sl, px, py, 0.42, couleur=NUIT, bord=acc, ep=2, txt=f"{k + 1}", taille=18, coul_txt=acc)
    if k == 0:
        tx, ty = 7.3, 1.75
    if k == 2:
        tx, ty = 7.3, 5.75
    t_ = texte(sl, tx, ty, 3.55, 1.1, [[(a_, {"police": TITRE_FC, "couleur": BLANC, "taille": 18})], b_], taille=12.5,
               interligne=1.05, align=PP_ALIGN.RIGHT if k == 3 else PP_ALIGN.LEFT)
    anim.append(groupe(sl, [hx, t_]))
fin_contenu(sl, anim, pas=200)

# ================================================================ 33. ROE
sl = nouvelle(); entete(sl, 5, "La doctrine de l'ANP : les règles d'engagement")
roe = [("ROE 1", "Surveillance", "Tir offensif interdit, riposte en légitime défense.", VERT),
       ("ROE 2", "Riposte graduée", "Tir si la cible a franchi la LAD et IFF ≥ 80 %.", OR),
       ("ROE 3", "Feu libre", "Toute force hostile à portée est engageable.", ROUGE)]
anim = []
for k, (a_, b_, c_, acc) in enumerate(roe):
    xx = 0.85 + k * 3.95
    c, a = carte(sl, xx, 2.0, 3.75, 2.55, accent=acc)
    t_ = texte(sl, xx + 0.32, 2.2, 3.3, 2.3, [[(a_, {"police": TITRE_FC, "couleur": acc, "taille": 30})],
                                              [(b_, {"police": TITRE_FC, "couleur": BLANC, "taille": 17})], c_],
               taille=13.5, interligne=1.1)
    anim.append(groupe(sl, [c, a, t_]))
c1, a1 = carte(sl, 0.85, 4.85, 7.6, 0.8, accent=OR)
t1 = texte(sl, 1.15, 4.88, 7.2, 0.74, [[("Alerte ROE 2 : ", {"police": CORPS_FS, "couleur": OR_CLAIR}),
                                        ("confirmation du Commandement de Région Militaire.", {})]], taille=13.5,
           ancre=MSO_ANCHOR.MIDDLE)
c2, a2 = carte(sl, 0.85, 5.85, 7.6, 0.8, accent=VERT)
t2 = texte(sl, 1.15, 5.88, 7.2, 0.74, [[("LAD = frontière réelle (OpenStreetMap) : ", {"police": CORPS_FS, "couleur": OR_CLAIR}),
                                        ("726 cellules nationales.", {})]], taille=13.5, ancre=MSO_ANCHOR.MIDDLE)
anim += [groupe(sl, [c1, a1, t1]), groupe(sl, [c2, a2, t2])]
anim.append(groupe(sl, panneau_image(sl, A7 / "crop_lad.png", 8.75, 4.85, 3.75, 1.8)))
fin_contenu(sl, anim)

# ================================================================ 34. SIAD
sl = nouvelle(); entete(sl, 5, "Le système d'aide à la décision (SIAD)")
anim = grille_cartes(sl, [("Options Alpha / Bravo", "Itinéraire rapide ou sécurisé, comparés par une analyse AHP."),
                          ("Analyse pré-tir", "Rapport de forces, probabilité de succès et conformité ROE.", ROUGE),
                          ("Charge décisionnelle", "CDA (§ 9.1) : événements, informations, incertitude, options, temps.", BLEU),
                          ("Délai de décision", "Compte à rebours par phase ; dépassement mesuré.", VERT),
                          ("Registre des décisions", "Situation, options, choix et durée de réflexion.")],
                     0.85, 2.0, 11.65, 4.6, cols=3, taille_t=17, taille_c=13.5)
fin_contenu(sl, anim, pas=120)

# ================================================================ 35. MULTI-POSTES
sl = nouvelle(); entete(sl, 5, "Multi-postes et sécurité")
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
anim.append(groupe(sl, els))
pts = [("Serveur Arbitre", "détient l'état réel, force la résolution du tour et la diffuse."),
       ("Postes Bleu et Rouge", "ne reçoivent que leur état perçu : jamais la position réelle adverse."),
       ("Protocole JSON sur TCP", "ordres validés côté serveur : aucune triche possible."),
       ("Trois PC en réseau local", "découverte automatique de l'Arbitre et reconnexion automatique."),
       ("Sécurité", "rôles, mot de passe arbitre PBKDF2, journal d'audit, empreinte SHA-256.")]
for k, (a_, b_) in enumerate(pts):
    col, row = k % 2, k // 2
    xx = 0.85 + col * 5.9; yy = 4.85 + row * 0.62
    if k == 4:
        xx = 0.85; yy = 4.85 + 2 * 0.62
    t_ = texte(sl, xx, yy, 5.75 if k < 4 else 11.6, 0.55, [[("▸ ", {"couleur": OR}), (a_ + " : ", {"police": CORPS_FS, "couleur": BLANC}),
                                                          (b_, {})]], taille=13)
    anim.append(t_)
fin_contenu(sl, anim, pas=110)

# ================================================================ 36. INTERFACE C4ISR
sl = nouvelle(); entete(sl, 5, "L'interface C4ISR : captures réelles")
p1 = panneau_image(sl, CAP / "01_situation_arbitre.png", 0.85, 2.0, 5.7, 3.13, legende="Vue Arbitre : situation réelle, tour 1")
p2 = panneau_image(sl, CAP / "02_decision_bleu.png", 6.8, 2.0, 5.7, 3.13, legende="Vue Bleu : état perçu et LAD")
n_ = texte(sl, 0.85, 6.0, 11.65, 0.4, "Captures réelles de l'application Al Qarar, scénario Bouclier ANP 2025.", taille=13,
           couleur=OR_CLAIR, align=PP_ALIGN.CENTER)
fin_contenu(sl, [groupe(sl, p1), groupe(sl, p2), n_], pas=220)

# ================================================================ 37. ANALYSE & DÉBRIEFING
sl = nouvelle(); entete(sl, 5, "Analyse et débriefing")
p1 = panneau_image(sl, A7 / "crop_analyse.png", 0.85, 1.95, 5.7, 4.0, legende="Charge décisionnelle et potentiel par tour")
p2 = panneau_image(sl, A7 / "crop_rex.png", 6.8, 1.95, 5.7, 4.0, legende="Rapport REX et objectifs pédagogiques")
n_ = texte(sl, 0.85, 6.45, 11.65, 0.4, "Captures réelles de l'application Al Qarar, scénario Bouclier ANP 2025.", taille=13,
           couleur=OR_CLAIR, align=PP_ALIGN.CENTER)
fin_contenu(sl, [groupe(sl, p1), groupe(sl, p2), n_], pas=220)

# ================================================================ 38. QUALITÉ
sl = nouvelle(); entete(sl, 5, "Qualité et vérification")
kpi = [("222", "tests automatisés, tous verts : moteur, réseau, interface", VERT),
       ("18", "défauts trouvés par un audit, reproduits puis corrigés", OR),
       ("1 742", "cellule de contrôle : coût calculé à la main = valeur du GeoPackage", BLEU),
       ("0", "échec en intégration continue (GitHub Actions)", VERT)]
anim = []
for k, (v, l, acc) in enumerate(kpi):
    col, row = k % 2, k // 2
    xx = 0.85 + col * 5.95; yy = 2.0 + row * 2.1
    c, a = carte(sl, xx, yy, 5.7, 1.85, accent=acc)
    vv = texte(sl, xx + 0.4, yy + 0.12, 2.6, 1.6, v, taille=58, couleur=acc, police=TITRE_FC, ancre=MSO_ANCHOR.MIDDLE)
    lueur_texte(vv.text_frame.paragraphs[0].runs[0], couleur=str(acc), rayon=10, a=30)
    ll = texte(sl, xx + 2.85, yy + 0.2, 2.65, 1.45, l, taille=13.5, ancre=MSO_ANCHOR.MIDDLE, interligne=1.08)
    anim.append(groupe(sl, [c, a, vv, ll]))
anim.append(texte(sl, 0.85, 6.3, 11.65, 0.3, "Sources : suite de tests du projet et rapport d'audit app/docs/AUDIT.md.",
                  taille=10.5, couleur=GRIS, italique=True))
fin_contenu(sl, anim, pas=170)

# ================================================================ 39. DIVISEUR 06
diviseur(6, A7 / "div_s6_jumelles.jpg", ["Bilan", "Limites et perspectives", "Références"])

# ================================================================ 40. BILAN
sl = nouvelle(); entete(sl, 6, "Bilan : ce qui a été réalisé")
bil = [("Un terrain réel :", "1 275 hexagones construits à partir de 6 sources SIG."),
       ("Un modèle du bataillon :", "TED, état, sous-systèmes, VPC et rapport de forces."),
       ("Un moteur déterministe :", "A*, brouillard de guerre, combat, journal."),
       ("Une plateforme complète :", "doctrine ROE, SIAD, trois postes en réseau."),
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

# ================================================================ 41. LIMITES & PERSPECTIVES
sl = nouvelle(); entete(sl, 6, "Limites et perspectives")
anim = grille_cartes(sl, [("Ce qui est acquis", "Un outil jouable de bout en bout, fidèle au terrain réel et à la doctrine, "
                                                "qui trace chaque décision.", VERT),
                          ("Limites assumées", "Définition du remplissage, coefficients de combat et seuils pédagogiques à "
                                               "valider avec des experts ; TED synthétiques.", ROUGE),
                          ("Perspectives", "Valider le modèle avec l'encadrement, enrichir l'IA adverse, étendre le jeu à "
                                           "d'autres régions militaires et à la lutte anti-drones.", OR)],
                     0.85, 2.3, 11.65, 3.3, cols=3, taille_t=21, taille_c=16)
fin_contenu(sl, anim, pas=180)

# ================================================================ 42. RÉFÉRENCES
sl = nouvelle(); entete(sl, 6, "Références")
refs_v6 = Presentation(ICI / "Wargame_soutenance_v6.pptx").slides[41]
refs = []
for sh in refs_v6.shapes:
    if sh.has_text_frame:
        for p in sh.text_frame.paragraphs:
            if re.match(r"^\[\d+\]", p.text.strip()):
                refs.append(p.text.strip())
moitie = math.ceil(len(refs) / 2)
for col, bloc in enumerate((refs[:moitie], refs[moitie:])):
    paras = []
    for r_ in bloc:
        m = re.match(r"^(\[\d+\])\s*(.*)$", r_)
        paras.append([(m.group(1) + "  ", {"police": TITRE_FC, "couleur": OR}), (m.group(2), {})])
    texte(sl, 0.85 + col * 5.95, 2.0, 5.65, 4.7, paras, taille=12.5, interligne=1.05, apres=9)
transition(sl)

# ================================================================ 43. MERCI
sl = nouvelle(A7 / "div_merci.jpg")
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
v = prs.slides[1]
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
