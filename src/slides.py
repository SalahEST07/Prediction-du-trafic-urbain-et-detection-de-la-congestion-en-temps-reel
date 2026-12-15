"""Generation de la presentation PowerPoint du projet.

Le deck est construit a partir des resultats reellement produits par le
pipeline (``reports/*.json``) et des figures de l'EDA. Il est donc
regenerable a tout moment :

    python -m src.slides
    python -m src.slides --out reports/PRESENTATION.pptx

Prerequis : ``python-pptx`` (voir requirements.txt).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

# --------------------------------------------------------------------------- #
# Chemins et chargement des resultats
# --------------------------------------------------------------------------- #
ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
FIGURES = REPORTS / "figures"
DEFAULT_OUT = REPORTS / "PRESENTATION.pptx"


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# Charte graphique
# --------------------------------------------------------------------------- #
NAVY = RGBColor(0x1F, 0x38, 0x64)
BLUE = RGBColor(0x2E, 0x75, 0xB6)
LIGHT_BLUE = RGBColor(0xDC, 0xE6, 0xF1)
ACCENT = RGBColor(0xE0, 0xA8, 0x00)
INK = RGBColor(0x33, 0x33, 0x33)
MUTED = RGBColor(0x66, 0x66, 0x66)
CARD = RGBColor(0xF3, 0xF6, 0xFA)
LINE = RGBColor(0xD9, 0xDF, 0xE7)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
GREEN = RGBColor(0x2E, 0x7D, 0x32)
RED = RGBColor(0xC0, 0x39, 0x2B)

FONT = "Segoe UI"
SLIDE_W = 13.333
SLIDE_H = 7.5


def nf(value, dec: int = 0) -> str:
    """Nombre au format francais : 48 204 / 755,6."""
    if value is None:
        return "-"
    text = f"{value:,.{dec}f}"
    return text.replace(",", "\u202f").replace(".", ",")


def pct(value: float, dec: int = 1) -> str:
    return f"{nf(value * 100, dec)} %"


# --------------------------------------------------------------------------- #
# Primitives de mise en page
# --------------------------------------------------------------------------- #
def _no_line(shape) -> None:
    shape.line.fill.background()


def _no_shadow(shape) -> None:
    try:
        shape.shadow.inherit = False
    except Exception:  # pragma: no cover - versions anciennes
        pass


def add_rect(slide, x, y, w, h, fill, shape=MSO_SHAPE.RECTANGLE, line=None):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    s.fill.solid()
    s.fill.fore_color.rgb = fill
    if line is None:
        _no_line(s)
    else:
        s.line.color.rgb = line
        s.line.width = Pt(1)
    _no_shadow(s)
    return s


def add_text(
    slide,
    x,
    y,
    w,
    h,
    text,
    size=16,
    bold=False,
    color=INK,
    align=PP_ALIGN.LEFT,
    anchor=MSO_ANCHOR.TOP,
    italic=False,
    font=FONT,
    line_spacing=None,
):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    frame = box.text_frame
    frame.word_wrap = True
    frame.margin_left = 0
    frame.margin_right = 0
    frame.margin_top = 0
    frame.margin_bottom = 0
    frame.vertical_anchor = anchor
    paragraph = frame.paragraphs[0]
    paragraph.alignment = align
    if line_spacing:
        paragraph.line_spacing = line_spacing
    run = paragraph.add_run()
    run.text = text
    font_obj = run.font
    font_obj.name = font
    font_obj.size = Pt(size)
    font_obj.bold = bold
    font_obj.italic = italic
    font_obj.color.rgb = color
    return box


def set_bullet(paragraph, char="•", color=ACCENT, indent=0.22):
    pPr = paragraph._p.get_or_add_pPr()
    pPr.set("marL", str(int(indent * 914400)))
    pPr.set("indent", str(int(-indent * 914400)))
    for tag in ("a:buNone", "a:buChar", "a:buAutoNum", "a:buFont"):
        for element in pPr.findall(qn(tag)):
            pPr.remove(element)
    font = pPr.makeelement(qn("a:buFont"), {"typeface": "Arial"})
    bullet = pPr.makeelement(qn("a:buChar"), {"char": char})
    pPr.append(font)
    pPr.append(bullet)
    # Couleur de puce
    buClr = pPr.makeelement(qn("a:buClr"), {})
    srgb = buClr.makeelement(qn("a:srgbClr"), {"val": str(color)})
    buClr.append(srgb)
    pPr.insert(list(pPr).index(font), buClr)


def add_bullets(
    slide,
    x,
    y,
    w,
    h,
    items,
    size=15,
    color=INK,
    spacing=8,
    bullet=ACCENT,
    line_spacing=1.0,
):
    """items : liste de str ou de tuples (texte_gras, texte_normal)."""
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    frame = box.text_frame
    frame.word_wrap = True
    frame.margin_left = 0
    frame.margin_right = 0
    frame.margin_top = 0
    frame.margin_bottom = 0

    for index, item in enumerate(items):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.space_after = Pt(spacing)
        paragraph.line_spacing = line_spacing
        set_bullet(paragraph, color=bullet)
        if isinstance(item, tuple):
            lead, rest = item
            run = paragraph.add_run()
            run.text = lead
            run.font.name = FONT
            run.font.size = Pt(size)
            run.font.bold = True
            run.font.color.rgb = NAVY
            if rest:
                run2 = paragraph.add_run()
                run2.text = rest
                run2.font.name = FONT
                run2.font.size = Pt(size)
                run2.font.color.rgb = color
        else:
            run = paragraph.add_run()
            run.text = item
            run.font.name = FONT
            run.font.size = Pt(size)
            run.font.color.rgb = color
    return box


def add_table(
    slide,
    data,
    x,
    y,
    w,
    h,
    font_size=13,
    header=True,
    col_widths=None,
    align=None,
    header_fill=NAVY,
    band=True,
):
    rows, cols = len(data), len(data[0])
    shape = slide.shapes.add_table(rows, cols, Inches(x), Inches(y), Inches(w), Inches(h))
    table = shape.table
    table.first_row = False
    table.horz_banding = False
    table.vert_banding = False

    if col_widths:
        total = sum(col_widths)
        for idx, ratio in enumerate(col_widths):
            table.columns[idx].width = Inches(w * ratio / total)

    row_height = h / rows
    for r in range(rows):
        table.rows[r].height = Inches(row_height)

    for r, row in enumerate(data):
        for c, value in enumerate(row):
            cell = table.cell(r, c)
            cell.margin_left = Inches(0.08)
            cell.margin_right = Inches(0.08)
            cell.margin_top = Inches(0.02)
            cell.margin_bottom = Inches(0.02)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE

            is_header = header and r == 0
            if is_header:
                cell.fill.solid()
                cell.fill.fore_color.rgb = header_fill
            else:
                cell.fill.solid()
                cell.fill.fore_color.rgb = WHITE if (r % 2 == 1 or not band) else CARD

            frame = cell.text_frame
            frame.word_wrap = True
            cell.text = ""
            paragraph = frame.paragraphs[0]
            if align and c < len(align):
                paragraph.alignment = align[c]
            elif c > 0:
                paragraph.alignment = PP_ALIGN.RIGHT

            run = paragraph.add_run()
            run.text = str(value)
            run.font.name = FONT
            run.font.size = Pt(font_size)
            run.font.bold = is_header
            run.font.color.rgb = WHITE if is_header else INK
    return table


def add_image_fit(slide, path: Path, x, y, w, h):
    if not path.exists():
        return None
    with Image.open(path) as image:
        iw, ih = image.size
    scale = min(w / iw, h / ih)
    nw, nh = iw * scale, ih * scale
    left = x + (w - nw) / 2
    top = y + (h - nh) / 2
    return slide.shapes.add_picture(
        str(path), Inches(left), Inches(top), Inches(nw), Inches(nh)
    )


def add_stat_card(slide, x, y, w, h, value, label, value_size=34, fill=CARD):
    add_rect(slide, x, y, w, h, fill, MSO_SHAPE.ROUNDED_RECTANGLE)
    add_text(
        slide, x + 0.15, y + 0.12, w - 0.3, 0.75,
        value, size=value_size, bold=True, color=NAVY, align=PP_ALIGN.CENTER,
    )
    add_text(
        slide, x + 0.15, y + h - 0.78, w - 0.3, 0.6,
        label, size=11.5, color=MUTED, align=PP_ALIGN.CENTER,
    )


def add_content_slide(prs, title, kicker=None):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_rect(slide, 0, 0, 0.16, SLIDE_H, ACCENT)
    if kicker:
        add_text(slide, 0.62, 0.28, 10.0, 0.3, kicker.upper(), size=11, bold=True, color=ACCENT)
        title_y = 0.55
    else:
        title_y = 0.45
    add_text(slide, 0.6, title_y, 12.0, 0.75, title, size=28, bold=True, color=NAVY)
    add_rect(slide, 0.62, title_y + 0.78, 1.5, 0.06, ACCENT)
    return slide


def add_notes(slide, text: str) -> None:
    slide.notes_slide.notes_text_frame.text = text


def finalize(prs) -> None:
    total = len(prs.slides)
    for index, slide in enumerate(prs.slides):
        if index == 0:
            continue
        add_rect(slide, 0.62, 7.02, 12.1, 0.012, LINE)
        add_text(
            slide, 0.62, 7.08, 8.0, 0.3,
            "Prédiction du trafic I-94  ·  UCI #492  ·  PySpark / Spark ML",
            size=9, color=MUTED,
        )
        add_text(
            slide, 11.7, 7.08, 1.0, 0.3, f"{index + 1} / {total}",
            size=9, color=MUTED, align=PP_ALIGN.RIGHT,
        )


# --------------------------------------------------------------------------- #
# Slides
# --------------------------------------------------------------------------- #
def slide_title(prs, reg, cong):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_rect(slide, 0, 0, SLIDE_W, SLIDE_H, NAVY)
    add_rect(slide, 0, 0, 0.35, SLIDE_H, ACCENT)
    # Bloc decoratif discret
    add_rect(slide, 9.6, -1.2, 5.0, 5.0, RGBColor(0x28, 0x46, 0x76), MSO_SHAPE.OVAL)
    add_rect(slide, 11.4, 3.6, 3.6, 3.6, RGBColor(0x2A, 0x49, 0x7B), MSO_SHAPE.OVAL)

    add_text(slide, 0.95, 1.25, 8.6, 0.4, "PROJET BIG DATA  ·  PYSPARK",
             size=13, bold=True, color=ACCENT)
    add_text(slide, 0.95, 1.8, 10.4, 1.8,
             "Prédiction du trafic urbain et détection de la congestion en temps réel",
             size=34, bold=True, color=WHITE, line_spacing=1.04)
    add_text(slide, 0.95, 3.9, 9.6, 0.5,
             "Autoroute I-94  ·  Metro Interstate Traffic Volume (UCI #492)",
             size=19, color=RGBColor(0xD6, 0xE0, 0xEE))
    add_rect(slide, 0.97, 4.55, 2.0, 0.05, ACCENT)

    add_text(slide, 0.95, 5.0, 9.0, 0.4,
             "Spark SQL  ·  Spark ML  ·  Structured Streaming  ·  Python",
             size=14, color=RGBColor(0xC9, 0xD6, 0xE8))
    add_text(slide, 0.95, 6.55, 8.0, 0.3, "Décembre 2026",
             size=12, color=RGBColor(0xA9, 0xBA, 0xD2))
    add_notes(
        slide,
        "Présentation du projet : prédiction du volume horaire et détection "
        "de la congestion sur l'autoroute I-94, avec PySpark et Spark ML, "
        "complétée par un traitement en continu.",
    )


def slide_agenda(prs):
    slide = add_content_slide(prs, "Sommaire")
    items = [
        ("01", "Contexte & problématique", "Enjeux, question de recherche, objectifs"),
        ("02", "Jeu de données & qualité", "UCI #492, nettoyage, couverture horaire"),
        ("03", "Analyse exploratoire", "Profils, saisonnalité, météo, corrélations"),
        ("04", "Préparation & protocole", "Features, pipelines, split temporel"),
        ("05", "Modèles & résultats", "Volume, congestion, analyse d'erreurs"),
        ("06", "Streaming & perspectives", "Temps réel, limites, améliorations"),
    ]
    positions = [(0.8, 1.55), (6.9, 1.55), (0.8, 3.0), (6.9, 3.0), (0.8, 4.45), (6.9, 4.45)]
    for (number, title, desc), (x, y) in zip(items, positions):
        add_rect(slide, x, y, 5.6, 1.22, CARD, MSO_SHAPE.ROUNDED_RECTANGLE)
        add_text(slide, x + 0.22, y + 0.22, 0.8, 0.7, number, size=24, bold=True, color=ACCENT)
        add_text(slide, x + 1.0, y + 0.2, 4.4, 0.35, title, size=16, bold=True, color=NAVY)
        add_text(slide, x + 1.0, y + 0.62, 4.4, 0.5, desc, size=11.5, color=MUTED)
    add_notes(slide, "Plan en six parties : du problème métier jusqu'aux perspectives.")


def slide_context(prs):
    slide = add_content_slide(prs, "Contexte & problématique", "01  ·  Pourquoi ce projet")
    add_text(slide, 0.65, 1.45, 5.6, 0.35, "Enjeux", size=17, bold=True, color=NAVY)
    add_bullets(
        slide, 0.65, 1.95, 5.7, 4.4,
        [
            ("Congestion", " : retards, carburant gaspillé, qualité de l'air dégradée."),
            ("Anticipation", " : prévoir le volume permet d'adapter l'exploitation."),
            ("Données horaires", " : 48 204 observations de 2012 à 2018 sur l'I-94."),
            ("Temps réel", " : les nouvelles mesures arrivent en continu."),
        ],
        size=15, spacing=14,
    )
    add_rect(slide, 6.85, 1.45, 5.85, 5.0, CARD, MSO_SHAPE.ROUNDED_RECTANGLE)
    add_text(slide, 7.15, 1.7, 5.3, 0.35, "Problématique", size=17, bold=True, color=NAVY)
    add_text(
        slide, 7.15, 2.15, 5.25, 1.5,
        "Comment prédire le volume de circulation et détecter les situations "
        "de congestion, tout en intégrant l'arrivée continue de nouvelles observations ?",
        size=15, italic=True, color=INK, line_spacing=1.1,
    )
    add_text(slide, 7.15, 3.8, 5.2, 0.3, "Objectifs", size=13, bold=True, color=ACCENT)
    add_bullets(
        slide, 7.15, 4.15, 5.2, 2.2,
        [
            "Prédire le volume horaire",
            "Classer le niveau de congestion",
            "Appliquer les modèles en streaming",
            "Évaluer, discuter limites et perspectives",
        ],
        size=14, spacing=7,
    )
    add_notes(
        slide,
        "Le projet répond à un besoin d'anticipation : prévoir le débit et "
        "signaler la congestion à partir de données ouvertes.",
    )


def slide_dataset(prs, eda):
    q = eda["qualite"]
    slide = add_content_slide(prs, "Le jeu de données", "02  ·  UCI #492")
    add_text(slide, 0.65, 1.4, 6.0, 0.3,
             "Metro Interstate Traffic Volume", size=15, bold=True, color=BLUE)
    data = [
        ["Caractéristique", "Valeur"],
        ["Source", "UCI ML Repository (#492)"],
        ["Période", "10/2012 → 09/2018"],
        ["Lignes brutes", nf(q["lignes_brutes"])],
        ["Horodatages distincts", nf(q["horodatages_distincts"])],
        ["Doublons horaires", nf(q["doublons_horaires"])],
        ["Couverture horaire", f"{nf(q['couverture_horaire_pct'], 1)} %"],
    ]
    add_table(slide, data, 0.65, 1.85, 6.1, 3.6, font_size=13, col_widths=[1.5, 1.4])
    add_text(slide, 7.15, 1.45, 5.4, 0.35, "Ce que contient une ligne", size=15, bold=True, color=NAVY)
    add_bullets(
        slide, 7.15, 1.9, 5.45, 3.4,
        [
            ("Volume horaire", " (véhicules/heure) : la cible."),
            ("Météo", " : température, pluie, neige, nuages, condition."),
            ("Calendrier", " : horodatage et jour férié."),
            ("Une seule station", " : I-94, Minneapolis – Saint Paul."),
        ],
        size=14, spacing=11,
    )
    add_rect(slide, 7.15, 5.15, 5.4, 1.1, LIGHT_BLUE, MSO_SHAPE.ROUNDED_RECTANGLE)
    add_text(
        slide, 7.35, 5.27, 5.0, 0.85,
        "48 204 observations horaires, 9 colonnes, 11 conditions météo : "
        "un volume assez grand pour Spark, assez petit pour tout valider en local.",
        size=12, color=NAVY, italic=True,
    )
    add_notes(
        slide,
        "Jeu de données public, une seule route, granularité horaire. "
        "Les doublons et la couverture incomplète sont les deux points à traiter.",
    )


def slide_quality(prs, eda):
    q = eda["qualite"]
    slide = add_content_slide(prs, "Qualité des données et nettoyage", "02  ·  Préparer sans perdre d'heures")
    data = [
        ["Problème", "Traitement", "Volume"],
        ["Doublons d'horodatage", "1 ligne par heure (tri déterministe)", f"{nf(q['doublons_horaires'])}"],
        ["Températures < 200 K", "Repli 15 °C (valeur neutre)", f"{q['anomalies']['temperatures_kelvin_invalides']}"],
        ["Pluie aberrante", "Plafond 60 mm/h", f"{q['anomalies']['pluies_superieures_au_seuil']}"],
        ["holiday = \"None\"", "Valeur nulle + flag binaire", "-"],
        ["Couverture 77,2 %", "Trou de collecte assumé", f"{nf(q['heures_manquantes'])} h"],
    ]
    add_table(slide, data, 0.65, 1.55, 7.3, 3.9, font_size=12,
              col_widths=[1.55, 2.2, 0.9],
              align=[PP_ALIGN.LEFT, PP_ALIGN.LEFT, PP_ALIGN.RIGHT])
    add_text(slide, 0.65, 5.65, 7.3, 0.9,
             "Résultat : 48 204 lignes brutes → 40 575 observations horaires uniques.",
             size=13, bold=True, color=NAVY)
    add_text(slide, 8.3, 1.5, 4.4, 0.35, "Pourquoi ces choix ?", size=15, bold=True, color=NAVY)
    add_bullets(
        slide, 8.3, 1.95, 4.45, 4.6,
        [
            ("Pas de suppression", " des heures : les trous casseraient les séries."),
            ("Plafonner", " plutôt que jeter : on garde l'information « forte pluie »."),
            ("Doublons", " : deux descriptions météo pour la même heure et le même volume."),
            ("Anti-fuite", " : une heure ne doit pas apparaître dans train et test."),
            ("15 °C", " : la météo est secondaire, une valeur neutre suffit."),
        ],
        size=13, spacing=9,
    )
    add_notes(
        slide,
        "Le nettoyage corrige les valeurs aberrantes sans supprimer de lignes ; "
        "seuls les doublons d'horodatage sont retirés.",
    )


def slide_features(prs):
    slide = add_content_slide(prs, "Variables et pipeline de préparation", "04  ·  Même code en batch et en streaming")
    data = [
        ["Famille", "Variables", "Rôle"],
        ["Calendrier", "hour, dow, month, weekend, rush", "Rythme de la journée"],
        ["Cycliques", "hour_sin/cos, dow_sin/cos", "Continuité 23 h → 0 h"],
        ["Météo", "temp_c, pluie, neige, nuages, flags", "Contexte"],
        ["Férié", "is_holiday (0/1)", "Jours particuliers"],
        ["Historique*", "lags 1 h / 24 h / 168 h, roll 24 h", "Expérience batch"],
    ]
    add_table(slide, data, 0.65, 1.55, 8.6, 3.3, font_size=12.5,
              col_widths=[1.25, 3.2, 2.0],
              align=[PP_ALIGN.LEFT, PP_ALIGN.LEFT, PP_ALIGN.LEFT])
    add_text(slide, 0.65, 5.05, 8.6, 0.4,
             "* non utilisées en production temps réel (nécessitent le passé).",
             size=11, color=MUTED, italic=True)
    add_rect(slide, 9.55, 1.55, 3.15, 3.9, CARD, MSO_SHAPE.ROUNDED_RECTANGLE)
    add_text(slide, 9.75, 1.7, 2.8, 0.35, "Pipeline Spark ML", size=13, bold=True, color=NAVY)
    steps = ["StringIndexer", "OneHotEncoder", "VectorAssembler", "StandardScaler*", "Modèle"]
    y = 2.15
    for step in steps:
        add_rect(slide, 9.8, y, 2.6, 0.42, WHITE, MSO_SHAPE.ROUNDED_RECTANGLE, line=LINE)
        add_text(slide, 9.8, y + 0.06, 2.6, 0.3, step, size=11.5, color=INK, align=PP_ALIGN.CENTER)
        y += 0.56
    add_text(slide, 9.75, 4.95, 2.9, 0.4,
             "* uniquement pour la régression linéaire.", size=10, color=MUTED)
    add_text(slide, 0.65, 5.75, 8.6, 0.9,
             "Le pipeline complet est sauvegardé avec le modèle : les mêmes "
             "transformations sont rejouées à l'identique en streaming.",
             size=12.5, color=NAVY, italic=True)
    add_notes(
        slide,
        "Les features sont construites dans un Pipeline Spark ML, ce qui garantit "
        "qu'aucune transformation n'est oubliée au moment du serving.",
    )


def slide_eda_profile(prs, eda):
    slide = add_content_slide(prs, "Analyse exploratoire : profil horaire", "03  ·  Le calendrier domine")
    add_image_fit(slide, FIGURES / "02_profil_horaire.png", 0.55, 1.4, 8.0, 5.1)

    weekday = [r for r in eda["profil_horaire"] if not r["is_weekend"]]
    peak = max(weekday, key=lambda r: r["volume_moyen"])
    low = min(weekday, key=lambda r: r["volume_moyen"])
    add_text(slide, 8.85, 1.5, 3.9, 0.35, "À retenir", size=15, bold=True, color=NAVY)
    add_bullets(
        slide, 8.85, 1.95, 3.85, 4.4,
        [
            (f"Pic à {peak['hour']} h", f" : {nf(peak['volume_moyen'])} véh./h en semaine."),
            (f"Creux à {low['hour']} h", f" : {nf(low['volume_moyen'])} véh./h."),
            ("Deux pointes", " : matin et fin d'après-midi."),
            ("Week-end", " : profil plat, décalé en milieu de journée."),
        ],
        size=13.5, spacing=12,
    )
    add_notes(
        slide,
        "Le profil horaire justifie l'indicateur heure de pointe et les encodages "
        "cycliques : la relation heure-volume est très non linéaire.",
    )


def slide_eda_distribution(prs, eda):
    slide = add_content_slide(prs, "Analyse exploratoire : distribution et seuils", "03  ·  Une congestion définie objectivement")
    add_image_fit(slide, FIGURES / "01_distribution_volume.png", 0.55, 1.4, 8.0, 5.1)
    thresholds = eda["seuils_congestion"]
    add_text(slide, 8.85, 1.5, 3.9, 0.35, "Seuils appris sur le train", size=15, bold=True, color=NAVY)
    add_bullets(
        slide, 8.85, 1.95, 3.85, 3.0,
        [
            ("Dense", f" ≥ {nf(thresholds['dense_threshold'])} véh./h (q50)"),
            ("Congestionné", f" ≥ {nf(thresholds['congested_threshold'])} véh./h (q85)"),
            ("Distribution", " bimodale : nuit faible, jour chargé."),
        ],
        size=13.5, spacing=12,
    )
    add_rect(slide, 8.85, 4.85, 3.85, 1.5, LIGHT_BLUE, MSO_SHAPE.ROUNDED_RECTANGLE)
    add_text(slide, 9.05, 5.0, 3.45, 1.2,
             "Règle interprétable pour un gestionnaire de trafic, et adaptée à la "
             "distribution du capteur (50 / 35 / 15 %).",
             size=12, color=NAVY, italic=True)
    add_notes(
        slide,
        "Les seuils sont des quantiles calculés uniquement sur le train : "
        "aucune information de la période de test ne fuit dans la définition des classes.",
    )


def slide_eda_weather(prs):
    slide = add_content_slide(prs, "Analyse exploratoire : météo et saisonnalité", "03  ·  Un effet réel mais secondaire")
    add_image_fit(slide, FIGURES / "04_meteo.png", 0.6, 1.45, 5.9, 3.0)
    add_image_fit(slide, FIGURES / "03_saisonnalite.png", 6.85, 1.45, 5.9, 3.0)
    add_rect(slide, 0.65, 4.85, 12.0, 1.25, CARD, MSO_SHAPE.ROUNDED_RECTANGLE)
    add_text(slide, 0.9, 4.98, 11.5, 0.35, "Lecture", size=13, bold=True, color=ACCENT)
    add_bullets(
        slide, 0.9, 5.32, 11.5, 0.95,
        [
            ("Météo", " : brouillard/brume plus faibles, mais pluie et neige proches des jours clairs (confusion avec le calendrier)."),
            ("Saisonnalité", " : amplitude d'environ 13 % entre décembre et juin, bien moindre que l'heure de la journée."),
        ],
        size=12, spacing=4,
    )
    add_notes(
        slide,
        "La météo n'est pas un facteur simple : son effet est partiellement confondu "
        "avec le calendrier, ce qui explique le gain limité des variables météorologiques.",
    )


def slide_protocol(prs):
    slide = add_content_slide(prs, "Protocole : un split temporel, pas aléatoire", "04  ·  Évaluer comme en production")
    # Chronologie
    add_text(slide, 0.65, 1.4, 3.0, 0.3, "2012", size=11, color=MUTED)
    add_text(slide, 6.2, 1.4, 3.0, 0.3, "2017", size=11, color=MUTED, align=PP_ALIGN.CENTER)
    add_text(slide, 11.0, 1.4, 1.6, 0.3, "2018", size=11, color=MUTED, align=PP_ALIGN.RIGHT)
    add_rect(slide, 0.65, 1.75, 8.45, 0.55, BLUE, MSO_SHAPE.ROUNDED_RECTANGLE)
    add_rect(slide, 9.1, 1.75, 3.55, 0.55, ACCENT, MSO_SHAPE.ROUNDED_RECTANGLE)
    add_text(slide, 0.85, 1.84, 8.1, 0.35, "ENTRAÎNEMENT  ·  29 645 lignes  ·  oct. 2012 → juin 2017",
             size=11, bold=True, color=WHITE)
    add_text(slide, 9.2, 1.84, 3.35, 0.35, "TEST  ·  10 930  ·  juil. 2017 → sept. 2018",
             size=10, bold=True, color=NAVY)
    add_text(slide, 0.65, 2.4, 12.0, 0.3,
             "Coupure fixe : 2017-07-01 (constante du projet).", size=10.5, color=MUTED)

    cards = [
        ("Pas de fuite", "10 h et 11 h se ressemblent : un split aléatoire mettrait des heures voisines de part et d'autre. Les scores seraient trop optimistes."),
        ("Seuils sur le train", "Les quantiles de congestion (q50, q85) sont calculés avant la coupure, jamais sur le test."),
        ("Pipeline unique", "Le preprocessing est appris sur le train et sérialisé avec le modèle ; le streaming rejoue les mêmes étapes."),
    ]
    x = 0.65
    for title, text in cards:
        add_rect(slide, x, 3.0, 3.8, 2.25, CARD, MSO_SHAPE.ROUNDED_RECTANGLE)
        add_text(slide, x + 0.25, 3.18, 3.3, 0.35, title, size=14, bold=True, color=NAVY)
        add_text(slide, x + 0.25, 3.6, 3.3, 1.45, text, size=11.5, color=INK)
        x += 4.08

    add_rect(slide, 0.65, 5.6, 12.0, 0.95, LIGHT_BLUE, MSO_SHAPE.ROUNDED_RECTANGLE)
    add_text(
        slide, 0.9, 5.74, 11.6, 0.7,
        "Les modèles sont donc évalués sur une période future jamais vue : "
        "les scores mesurés reflètent une vraie capacité d'anticipation.",
        size=13, color=NAVY, italic=True,
    )
    add_notes(
        slide,
        "Point méthodologique central : la séparation chronologique évite la fuite "
        "d'information et reproduit les conditions d'utilisation réelles.",
    )


def slide_volume_results(prs, reg):
    models = [m for m in reg["models"] if "rmse" in m]
    best = next(m for m in models if m["name"] == reg["best_model"])
    baseline = reg["baseline_moyenne"]

    slide = add_content_slide(prs, "Prédiction du volume : résultats", "05  ·  Test temporel 2017-2018")
    data = [["Modèle", "RMSE", "MAE", "R²"]]
    data.append(["Référence (moyenne)", nf(baseline["rmse"], 1), nf(baseline["mae"], 1), nf(baseline["r2"], 3)])
    for model in models:
        data.append([
            model["name"],
            nf(model["rmse"], 1),
            nf(model["mae"], 1),
            nf(model["r2"], 3),
        ])
    history = reg.get("history_experiment")
    if history:
        data.append([
            "GBT + historique (batch)",
            nf(history["rmse"], 1),
            nf(history["mae"], 1),
            nf(history["r2"], 3),
        ])
    add_table(slide, data, 0.65, 1.55, 6.3, 3.45, font_size=12,
              col_widths=[2.0, 1.0, 1.0, 0.8])

    chart_data = CategoryChartData()
    chart_data.categories = ["Linéaire", "Forêt", "GBT", "GBT + hist."]
    chart_data.add_series("RMSE", [m["rmse"] for m in models] + ([history["rmse"]] if history else []))
    frame = slide.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(7.3), Inches(1.45), Inches(5.35), Inches(3.7), chart_data
    )
    chart = frame.chart
    chart.has_legend = False
    chart.has_title = True
    chart.chart_title.text_frame.text = "RMSE (plus bas = mieux)"
    for run in chart.chart_title.text_frame.paragraphs[0].runs:
        run.font.size = Pt(12)
        run.font.bold = True
        run.font.color.rgb = NAVY
    plot = chart.plots[0]
    plot.gap_width = 55
    plot.has_data_labels = True
    labels = plot.data_labels
    labels.number_format = "0"
    labels.number_format_is_linked = False
    labels.position = XL_LABEL_POSITION.OUTSIDE_END
    labels.font.size = Pt(11)
    labels.font.bold = True
    colors = [MUTED, BLUE, NAVY, ACCENT]
    for index, point in enumerate(plot.series[0].points):
        point.format.fill.solid()
        point.format.fill.fore_color.rgb = colors[index % len(colors)]
    chart.value_axis.has_major_gridlines = True
    chart.value_axis.major_gridlines.format.line.color.rgb = LINE
    chart.category_axis.tick_labels.font.size = Pt(11)
    chart.value_axis.tick_labels.font.size = Pt(10)
    chart.value_axis.maximum_scale = 900

    gain = 100 * (1 - best["rmse"] / baseline["rmse"])
    add_rect(slide, 0.65, 5.35, 12.0, 1.25, CARD, MSO_SHAPE.ROUNDED_RECTANGLE)
    add_text(slide, 0.95, 5.5, 2.2, 0.8, f"-{nf(gain, 1)} %", size=30, bold=True, color=GREEN)
    add_text(slide, 2.95, 5.55, 9.4, 0.9,
             f"de RMSE par rapport à la référence naïve, avec R² = {nf(best['r2'], 3)} "
             f"et une erreur moyenne de {nf(best['mae'])} véh./h.",
             size=13, color=NAVY)
    add_notes(
        slide,
        "Le Gradient Boosting est retenu : meilleur RMSE, sans variables historiques, "
        "donc exploitable en temps réel.",
    )


def slide_errors(prs, reg):
    models = [m for m in reg["models"] if "rmse" in m]
    best = next(m for m in models if m["name"] == reg["best_model"])
    labels = {
        "heures_de_pointe": "Heures de pointe",
        "hors_pointe": "Hors pointe",
        "week_end": "Week-end",
        "semaine": "Semaine",
        "meteo_degradee": "Météo dégradée",
    }
    data = [["Segment", "RMSE", "MAE", "R²"]]
    for key, metrics in best.get("by_segment", {}).items():
        data.append([
            labels.get(key, key.replace("_", " ")),
            nf(metrics["rmse"], 1),
            nf(metrics["mae"], 1),
            nf(metrics["r2"], 3),
        ])
    slide = add_content_slide(prs, "Où le modèle se trompe-t-il ?", "05  ·  Analyse d'erreurs")
    add_table(slide, data, 0.65, 1.55, 7.1, 3.2, font_size=12.5,
              col_widths=[2.0, 1.0, 1.0, 0.8])
    add_text(slide, 8.1, 1.5, 4.6, 0.35, "Interprétation", size=15, bold=True, color=NAVY)
    add_bullets(
        slide, 8.1, 1.95, 4.6, 3.6,
        [
            ("Pointe", " : R² ≈ 0,49, la variabilité non observée (incidents, travaux) domine."),
            ("Hors pointe", " : R² ≈ 0,95, le calendrier explique presque tout."),
            ("Météo dégradée", " : erreur légèrement plus élevée."),
            ("Conséquence", " : fiable pour la tendance horaire, pas pour la minute."),
        ],
        size=13, spacing=10,
    )
    add_rect(slide, 0.65, 5.15, 7.1, 1.15, LIGHT_BLUE, MSO_SHAPE.ROUNDED_RECTANGLE)
    add_text(slide, 0.9, 5.28, 6.6, 0.95,
             "La variante avec retards (RMSE 285,8) montre le plafond atteignable "
             "si l'historique est disponible, mais elle n'est pas compatible avec "
             "un flux sans état.",
             size=12, color=NAVY, italic=True)
    add_notes(
        slide,
        "L'erreur se concentre aux heures de pointe : c'est la limite principale du "
        "modèle sans données d'incidents.",
    )


def _blend(color_a: RGBColor, color_b: RGBColor, t: float) -> RGBColor:
    return RGBColor(
        int(color_a[0] + (color_b[0] - color_a[0]) * t),
        int(color_a[1] + (color_b[1] - color_a[1]) * t),
        int(color_a[2] + (color_b[2] - color_a[2]) * t),
    )


def slide_congestion(prs, cong):
    models = [m for m in cong["models"] if "accuracy" in m]
    best = next(m for m in models if m["name"] == cong["best_model"])
    label_map = cong["label_definition"]["labels"]
    labels = [label_map[str(i)] for i in range(3)]
    matrix = best["confusion_matrix"]

    slide = add_content_slide(prs, "Détection de la congestion : 3 classes", "05  ·  Fluide / Dense / Congestionné")
    data = [["Modèle", "Exactitude", "F1 macro"]]
    for model in models:
        data.append([
            model["name"],
            nf(model["accuracy"], 3),
            nf(model["f1_macro"], 3),
        ])
    add_table(slide, data, 0.65, 1.6, 5.6, 2.4, font_size=12.5,
              col_widths=[2.1, 1.0, 1.0])
    add_text(slide, 0.65, 4.25, 5.6, 1.1,
             f"Seuils : Dense ≥ {nf(cong['label_definition']['thresholds']['dense_threshold'])} "
             f"véh./h ; Congestionné ≥ {nf(cong['label_definition']['thresholds']['congested_threshold'])} véh./h.",
             size=11.5, color=MUTED)
    add_text(slide, 0.65, 5.35, 5.6, 0.9,
             f"Meilleur modèle : {cong['best_model']}, "
             f"{pct(best['accuracy'], 1)} d'exactitude.",
             size=13, bold=True, color=NAVY)

    add_text(slide, 6.75, 1.5, 5.9, 0.35,
             "Matrice de confusion (test)", size=14, bold=True, color=NAVY)
    header = [""] + [f"Prédit : {lab}" for lab in labels]
    data_matrix = [header]
    max_value = max(matrix[str(r)][str(c)] for r in range(3) for c in range(3))
    for r in range(3):
        row = [f"Réel : {labels[r]}"]
        for c in range(3):
            row.append(nf(matrix[str(r)][str(c)]))
        data_matrix.append(row)
    table = add_table(slide, data_matrix, 6.75, 1.95, 6.0, 2.9, font_size=11.5,
                      col_widths=[1.3, 1.0, 1.0, 1.0],
                      align=[PP_ALIGN.LEFT, PP_ALIGN.CENTER, PP_ALIGN.CENTER, PP_ALIGN.CENTER])
    # Coloration par intensite
    for r in range(3):
        for c in range(3):
            value = matrix[str(r)][str(c)]
            intensity = value / max_value
            cell = table.cell(r + 1, c + 1)
            cell.fill.solid()
            cell.fill.fore_color.rgb = _blend(WHITE, BLUE, 0.12 + 0.78 * intensity)
            run = cell.text_frame.paragraphs[0].runs[0]
            run.font.color.rgb = WHITE if intensity > 0.45 else INK
    add_text(slide, 6.75, 5.1, 6.0, 0.9,
             "Confusions surtout entre niveaux voisins ; la classe Congestionné a "
             "la précision la plus faible (0,81) mais un bon rappel (0,93).",
             size=11.5, color=INK)
    add_notes(
        slide,
        "La forêt aléatoire atteint 91,6 % d'exactitude. Les erreurs restent "
        "concentrées sur la frontière Dense / Congestionné.",
    )


def slide_streaming_architecture(prs):
    slide = add_content_slide(prs, "Traitement en continu : architecture", "06  ·  Spark Structured Streaming")
    boxes = [
        ("CSV 2018\nobs. triées", "Rejeu historique", BLUE),
        ("Simulateur\nJSON", "1 lot / 2 s, écriture atomique", BLUE),
        ("Structured\nStreaming", "features + 2 PipelineModels", NAVY),
        ("Console +\nParquet", "détail, fenêtres, alertes", ACCENT),
    ]
    x = 0.7
    width = 2.65
    gap = 0.42
    for index, (title, subtitle, fill) in enumerate(boxes):
        add_rect(slide, x, 1.8, width, 1.25, fill, MSO_SHAPE.ROUNDED_RECTANGLE)
        add_text(slide, x + 0.12, 1.93, width - 0.24, 0.6, title,
                 size=14, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
        add_text(slide, x + 0.12, 2.53, width - 0.24, 0.4, subtitle,
                 size=9.5, color=WHITE, align=PP_ALIGN.CENTER)
        if index < len(boxes) - 1:
            add_rect(slide, x + width + 0.06, 2.27, gap - 0.12, 0.3, ACCENT, MSO_SHAPE.RIGHT_ARROW)
        x += width + gap

    add_bullets(
        slide, 0.75, 3.45, 11.9, 2.5,
        [
            ("Même code de features", " que le batch : aucun décalage apprentissage / production."),
            ("Deux pipelines successifs", " : les colonnes intermédiaires du premier sont supprimées avant le second."),
            ("Watermark 2 h", " et fenêtres d'une heure (pas de 15 min) pour borner l'état."),
            ("Checkpoints", " : reprise après arrêt, sémantique exactement une fois."),
            ("Mode dégradé", " : le job continue même si un modèle est absent."),
        ],
        size=13, spacing=9,
    )
    add_rect(slide, 0.75, 5.55, 11.9, 0.9, LIGHT_BLUE, MSO_SHAPE.ROUNDED_RECTANGLE)
    add_text(
        slide, 0.98, 5.68, 11.45, 0.65,
        "Pourquoi Structured Streaming ? Même API DataFrame qu'en batch, fenêtres "
        "et watermark natifs, reprise après incident grâce aux checkpoints.",
        size=12.5, color=NAVY, italic=True,
    )
    add_notes(
        slide,
        "Le simulateur transforme l'historique en flux ; le job applique exactement "
        "les mêmes modèles que le batch.",
    )


def slide_streaming_results(prs):
    slide = add_content_slide(prs, "Streaming : exécution de référence", "06  ·  Démonstration validée")
    stats = [
        ("62 s", "durée du job"),
        ("30", "lots traités"),
        ("170", "alertes Congestionné"),
        ("60", "observations par lot"),
    ]
    x = 0.75
    for value, label in stats:
        add_stat_card(slide, x, 1.5, 2.85, 1.5, value, label, value_size=30)
        x += 3.05
    add_rect(slide, 0.75, 3.3, 11.9, 1.75, RGBColor(0x1E, 0x1E, 0x1E), MSO_SHAPE.ROUNDED_RECTANGLE)
    add_text(slide, 0.98, 3.42, 11.4, 0.3, "Extrait de sortie console",
             size=9.5, bold=True, color=RGBColor(0xBB, 0xBB, 0xBB))
    add_text(
        slide, 0.98, 3.72, 11.4, 0.3,
        "|2018-01-03 07:00|7|Clouds|6017.0|5731.6|Congestionné|Congestionné|1|",
        size=11, color=RGBColor(0x7F, 0xD1, 0x7F), font="Consolas",
    )
    add_text(
        slide, 0.98, 4.02, 11.4, 0.3,
        "|2018-01-03 08:00|8|Clear |5398.0|5399.0|Dense       |Dense       |0|",
        size=11, color=RGBColor(0x7F, 0xD1, 0x7F), font="Consolas",
    )
    add_text(
        slide, 0.98, 4.38, 11.4, 0.3,
        "1 800 observations rejouées  ·  fichiers lus en une seule fois  ·  0 erreur",
        size=10, color=RGBColor(0x99, 0x99, 0x99), font="Consolas",
    )
    add_bullets(
        slide, 0.8, 5.3, 11.8, 1.3,
        [
            ("Prévisions proches du mesuré", " : 5 732 véh./h prédits pour 6 017 observés."),
            ("Sortie Parquet", " des alertes, relue et vérifiée (170 lignes)."),
        ],
        size=13, spacing=7,
    )
    add_notes(
        slide,
        "La démonstration a été exécutée réellement : 30 lots, 1 800 observations, "
        "170 alertes persistées, sans erreur.",
    )


def slide_technical(prs):
    slide = add_content_slide(prs, "Choix techniques", "06  ·  Justifier les outils")
    cards = [
        ("Spark local", "Volume maîtrisé, chaîne Big Data reproductible et extensible."),
        ("Split temporel", "Aucune fuite du futur ; évaluation réaliste."),
        ("Seuils sur le train", "Classes définies sans information de test."),
        ("Sans retards en prod", "Fonctionne dès l'arrivée d'une observation."),
        ("Arbres", "Relation heure → volume fortement non linéaire."),
        ("Pipeline sérialisé", "Même transformation en batch et en streaming."),
    ]
    positions = [(0.65, 1.55), (4.6, 1.55), (8.55, 1.55), (0.65, 3.1), (4.6, 3.1), (8.55, 3.1)]
    for (title, text), (x, y) in zip(cards, positions):
        add_rect(slide, x, y, 3.75, 1.3, CARD, MSO_SHAPE.ROUNDED_RECTANGLE)
        add_text(slide, x + 0.2, y + 0.15, 3.35, 0.35, title, size=13.5, bold=True, color=NAVY)
        add_text(slide, x + 0.2, y + 0.55, 3.35, 0.65, text, size=10.5, color=INK)
    add_rect(slide, 0.65, 4.75, 12.0, 1.65, LIGHT_BLUE, MSO_SHAPE.ROUNDED_RECTANGLE)
    add_text(slide, 0.9, 4.9, 11.5, 0.35, "Spécificités Windows", size=12.5, bold=True, color=NAVY)
    add_bullets(
        slide, 0.9, 5.25, 11.5, 1.05,
        [
            "JDK 21 embarqué (Spark 4 refuse Java 24+), winutils.exe pour les écritures, venv dans un chemin sans espace.",
            "pandas / matplotlib / PyArrow : uniquement pour les figures et les conversions, jamais pour le calcul distribué.",
        ],
        size=11, spacing=3,
    )
    add_notes(
        slide,
        "Chaque outil complémentaire a un rôle limité et justifié : Spark reste le "
        "moteur unique de calcul.",
    )


def slide_limits(prs):
    slide = add_content_slide(prs, "Limites & perspectives", "06  ·  Ce que le modèle ne sait pas faire")
    add_text(slide, 0.65, 1.45, 5.7, 0.35, "Limites", size=16, bold=True, color=RED)
    add_bullets(
        slide, 0.65, 1.9, 5.8, 3.8,
        [
            "Une seule route, une seule station.",
            "Granularité horaire : pas de micro-événements.",
            "Congestion déduite du débit, pas de la vitesse.",
            "Incidents, travaux et événements absents.",
            "Couverture 77 % (trou sept. 2014 – mai 2015).",
            "Flux simulé : latence réelle non reproduite.",
            "Pas de ré-entraînement automatique.",
        ],
        size=13.5, spacing=10, bullet=RED,
    )
    add_text(slide, 6.85, 1.45, 5.7, 0.35, "Perspectives", size=16, bold=True, color=GREEN)
    add_bullets(
        slide, 6.85, 1.9, 5.8, 3.8,
        [
            "Modèles séquentiels : LSTM, GRU, Prophet.",
            "Enrichissement : calendrier scolaire, travaux, GPS.",
            "Seuil d'alerte calibré sur le coût métier.",
            "Détection d'anomalies et de dérive du modèle.",
            "Kafka en entrée, Delta Lake en stockage.",
            "Dashboard temps réel (Grafana / Streamlit).",
            "MLflow + Airflow pour l'industrialisation.",
        ],
        size=13.5, spacing=10, bullet=GREEN,
    )
    add_rect(slide, 0.65, 5.65, 12.0, 0.85, CARD, MSO_SHAPE.ROUNDED_RECTANGLE)
    add_text(
        slide, 0.9, 5.78, 11.5, 0.6,
        "Ces limites sont assumées et documentées dans le rapport ; les perspectives "
        "décrivent le passage d'un prototype à un service.",
        size=12.5, color=NAVY, italic=True,
    )
    add_notes(
        slide,
        "Les limites sont assumées et documentées dans le rapport ; les perspectives "
        "indiquent comment passer d'un prototype à un service.",
    )


def slide_conclusion(prs, reg, cong):
    models = [m for m in reg["models"] if "rmse" in m]
    best = next(m for m in models if m["name"] == reg["best_model"])
    baseline = reg["baseline_moyenne"]
    gain = 100 * (1 - best["rmse"] / baseline["rmse"])
    best_cong = next(m for m in cong["models"] if m.get("name") == cong["best_model"])

    slide = add_content_slide(prs, "Conclusion", "06  ·  Trois messages")
    stats = [
        (f"-{nf(gain, 1)} %", "de RMSE vs référence", GREEN),
        (nf(best_cong["f1_macro"], 3), "F1 macro (congestion)", NAVY),
        ("170", "alertes en 62 s", ACCENT),
    ]
    x = 0.7
    for value, label, color in stats:
        add_rect(slide, x, 1.5, 3.8, 1.7, CARD, MSO_SHAPE.ROUNDED_RECTANGLE)
        add_text(slide, x + 0.2, 1.68, 3.4, 0.8, value, size=38, bold=True, color=color, align=PP_ALIGN.CENTER)
        add_text(slide, x + 0.2, 2.55, 3.4, 0.4, label, size=12, color=MUTED, align=PP_ALIGN.CENTER)
        x += 4.05

    add_text(slide, 0.7, 3.55, 11.9, 0.35, "Ce qu'il faut retenir", size=15, bold=True, color=NAVY)
    add_bullets(
        slide, 0.7, 4.0, 11.9, 1.7,
        [
            ("Calendrier = signal principal", " ; la météo améliore à la marge."),
            ("Un seul pipeline", " Spark ML, du batch au streaming, sans dérive."),
            ("Évaluation honnête", " sur une période future, avec des limites explicites."),
        ],
        size=14, spacing=7,
    )
    add_rect(slide, 0.7, 6.0, 11.9, 0.7, NAVY, MSO_SHAPE.ROUNDED_RECTANGLE)
    add_text(slide, 0.95, 6.13, 11.4, 0.45,
             "Code source, rapport détaillé, modèles sérialisés et démonstration temps réel sont livrés.",
             size=12.5, color=WHITE, align=PP_ALIGN.CENTER)
    add_notes(
        slide,
        "Trois messages : performance, unification batch/streaming, honnêteté de "
        "l'évaluation. Les livrables sont prêts.",
    )


# --------------------------------------------------------------------------- #
# Assemblage
# --------------------------------------------------------------------------- #
def build_deck(out: Path = DEFAULT_OUT) -> Path:
    reg = load_json(REPORTS / "metrics_regression.json")
    cong = load_json(REPORTS / "metrics_congestion.json")
    eda = load_json(REPORTS / "eda_summary.json")

    prs = Presentation()
    prs.slide_width = Inches(SLIDE_W)
    prs.slide_height = Inches(SLIDE_H)
    prs.core_properties.title = "Prédiction du trafic urbain et détection de la congestion"
    prs.core_properties.author = "Projet Big Data - UCI #492"
    prs.core_properties.subject = "PySpark, Spark ML, Structured Streaming"

    slide_title(prs, reg, cong)
    slide_agenda(prs)
    slide_context(prs)
    slide_dataset(prs, eda)
    slide_quality(prs, eda)
    slide_features(prs)
    slide_eda_profile(prs, eda)
    slide_eda_distribution(prs, eda)
    slide_eda_weather(prs)
    slide_protocol(prs)
    slide_volume_results(prs, reg)
    slide_errors(prs, reg)
    slide_congestion(prs, cong)
    slide_streaming_architecture(prs)
    slide_streaming_results(prs)
    slide_technical(prs)
    slide_limits(prs)
    slide_conclusion(prs, reg, cong)

    finalize(prs)
    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out))
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    path = build_deck(args.out)
    print(f"Presentation ecrite : {path}")


if __name__ == "__main__":
    main()
