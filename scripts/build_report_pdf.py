"""Generation du rapport PDF a partir de ``reports/RAPPORT.md``.

Le Markdown genere par :mod:`src.report` est converti en document Word mis en
page (page de garde, sommaire automatique, tableaux, figures, blocs de code),
puis exporte en PDF par Microsoft Word (automation COM). Aucune dependance
payante ni service en ligne : tout reste local.

Execution :

    python scripts/build_report_pdf.py
    python scripts/build_report_pdf.py --md reports/RAPPORT.md --pdf report.pdf
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"

NAVY = RGBColor(0x1F, 0x38, 0x64)
BLUE = RGBColor(0x2E, 0x75, 0xB6)
GREY = RGBColor(0x59, 0x59, 0x59)
GOLD = RGBColor(0xB8, 0x86, 0x00)

BADGE = "1F3864"
ZEBRA = "EEF2F8"
CODE_BG = "F4F4F4"

INLINE = re.compile(r"(\*\*[^*]+\*\*|\*[^*]+\*)")
CODE = re.compile(r"(`[^`]+`)")


# --------------------------------------------------------------------------- #
# 1. Lecture du Markdown
# --------------------------------------------------------------------------- #
def lire_markdown(chemin: Path) -> tuple[list[dict], list[str]]:
    """Decoupe le Markdown en blocs structures.

    Types de blocs : ``h1``, ``h2``, ``h3``, ``para``, ``liste`` (puce),
    ``numero``, ``table``, ``image``, ``code``, ``hr``.
    """
    lignes = chemin.read_text(encoding="utf-8").splitlines()
    blocs: list[dict] = []
    meta: list[str] = []
    i = 0

    while i < len(lignes):
        ligne = lignes[i]
        brute = ligne.rstrip()

        if not brute:
            i += 1
            continue

        # blocs de code
        if brute.startswith("```"):
            langue = brute[3:].strip()
            i += 1
            contenu: list[str] = []
            while i < len(lignes) and not lignes[i].startswith("```"):
                contenu.append(lignes[i].rstrip("\n"))
                i += 1
            i += 1
            blocs.append({"type": "code", "langue": langue, "lignes": contenu})
            continue

        # titres
        if brute.startswith("### "):
            blocs.append({"type": "h3", "texte": brute[4:].strip()})
            i += 1
            continue
        if brute.startswith("## "):
            blocs.append({"type": "h2", "texte": brute[3:].strip()})
            i += 1
            continue
        if brute.startswith("# "):
            blocs.append({"type": "h1", "texte": brute[2:].strip()})
            i += 1
            continue

        # separateur
        if brute.strip() == "---":
            blocs.append({"type": "hr"})
            i += 1
            continue

        # image
        m = re.match(r"!\[([^\]]*)\]\(([^)]+)\)", brute)
        if m:
            blocs.append({"type": "image", "alt": m.group(1), "chemin": m.group(2)})
            i += 1
            continue

        # tableau
        if brute.startswith("|"):
            lignes_table: list[str] = []
            while i < len(lignes) and lignes[i].strip().startswith("|"):
                lignes_table.append(lignes[i].strip())
                i += 1
            blocs.append(_parse_table(lignes_table))
            continue

        # listes
        if re.match(r"^\s*[-*] ", brute):
            items: list[str] = []
            courant = re.sub(r"^\s*[-*] ", "", brute)
            i += 1
            while i < len(lignes):
                suite = lignes[i]
                if not suite.strip():
                    if i + 1 < len(lignes) and re.match(r"^\s{2,}\S", lignes[i + 1]):
                        i += 1
                        continue
                    break
                if re.match(r"^\s*[-*] ", suite):
                    items.append(courant)
                    courant = re.sub(r"^\s*[-*] ", "", suite.strip())
                    i += 1
                    continue
                if ligne_est_nouveau_bloc(suite):
                    break
                courant += " " + suite.strip()
                i += 1
            items.append(courant)
            blocs.append({"type": "liste", "items": items})
            continue

        if re.match(r"^\s*\d+\. ", brute):
            items = []
            courant = re.sub(r"^\s*\d+\. ", "", brute)
            i += 1
            while i < len(lignes):
                suite = lignes[i]
                if re.match(r"^\s*\d+\. ", suite):
                    items.append(courant)
                    courant = re.sub(r"^\s*\d+\. ", "", suite.strip())
                    i += 1
                    continue
                if not suite.strip():
                    if i + 1 < len(lignes) and re.match(r"^\s{2,}\S", lignes[i + 1]):
                        i += 1
                        continue
                    break
                if ligne_est_nouveau_bloc(suite):
                    break
                courant += " " + suite.strip()
                i += 1
            items.append(courant)
            blocs.append({"type": "numero", "items": items})
            continue

        # paragraphe (les lignes sont repliees par le generateur Markdown)
        morceaux: list[str] = []
        while i < len(lignes) and lignes[i].strip() and not ligne_est_nouveau_bloc(lignes[i]):
            brute_ligne = lignes[i]
            morceaux.append(brute_ligne.strip())
            i += 1
            if brute_ligne.endswith("  "):  # saut de ligne Markdown explicite
                break
        blocs.append({"type": "para", "texte": " ".join(morceaux)})

    # le preambule (titre, sous-titres, date) sert a la page de garde
    if blocs and blocs[0]["type"] == "h1":
        meta.append(blocs.pop(0)["texte"])
    while blocs and blocs[0]["type"] in {"para", "hr"}:
        bloc = blocs.pop(0)
        if bloc["type"] == "para":
            meta.append(bloc["texte"])
    return blocs, meta


def ligne_est_nouveau_bloc(ligne: str) -> bool:
    t = ligne.strip()
    return (
        t.startswith("#")
        or t.startswith("|")
        or t.startswith("```")
        or t == "---"
        or t.startswith("![")
        or re.match(r"^[-*] ", t) is not None
        or re.match(r"^\d+\. ", t) is not None
    )


def _parse_table(lignes: list[str]) -> dict:
    def cellules(ligne: str) -> list[str]:
        return [c.strip() for c in ligne.strip().strip("|").split("|")]

    entetes = cellules(lignes[0])
    corps = [cellules(l) for l in lignes[2:]]  # lignes[1] = alignement
    return {"type": "table", "entetes": entetes, "corps": corps}


# --------------------------------------------------------------------------- #
# 2. Mise en page Word
# --------------------------------------------------------------------------- #
def _champ(paragraphe, instruction: str, valeur: str = "1") -> None:
    """Insere un champ Word (numerotation, sommaire)."""
    run = paragraphe.add_run()
    debut = OxmlElement("w:fldChar")
    debut.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = instruction
    sep = OxmlElement("w:fldChar")
    sep.set(qn("w:fldCharType"), "separate")
    texte = OxmlElement("w:t")
    texte.text = valeur
    fin = OxmlElement("w:fldChar")
    fin.set(qn("w:fldCharType"), "end")
    for element in (debut, instr, sep, texte, fin):
        run._r.append(element)


def _ombrage(element, couleur: str) -> None:
    if hasattr(element, "_tc"):
        cible = element._tc.get_or_add_tcPr()
    else:
        cible = element._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), couleur)
    cible.append(shd)


def _bordures_table(table) -> None:
    tbl = table._tbl
    pr = tbl.tblPr
    bordures = OxmlElement("w:tblBorders")
    for cote in ("top", "left", "bottom", "right", "insideH", "insideV"):
        bord = OxmlElement(f"w:{cote}")
        bord.set(qn("w:val"), "single")
        bord.set(qn("w:sz"), "4")
        bord.set(qn("w:space"), "0")
        bord.set(qn("w:color"), "BFBFBF")
        bordures.append(bord)
    pr.append(bordures)


def _style_document(doc: Document) -> None:
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.15

    for nom, taille, couleur, avant, apres in (
        ("Heading 1", 18, NAVY, 20, 10),
        ("Heading 2", 14, NAVY, 16, 8),
        ("Heading 3", 12, BLUE, 12, 6),
    ):
        style = doc.styles[nom]
        style.font.name = "Calibri"
        style.font.size = Pt(taille)
        style.font.bold = True
        style.font.color.rgb = couleur
        style.paragraph_format.space_before = Pt(avant)
        style.paragraph_format.space_after = Pt(apres)
        style.paragraph_format.keep_with_next = True

    section = doc.sections[0]
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    section.left_margin = Cm(2.2)
    section.right_margin = Cm(2.2)
    section.top_margin = Cm(2.0)
    section.bottom_margin = Cm(2.0)


def _entete_pied(doc: Document) -> None:
    section = doc.sections[0]
    entete = section.header.paragraphs[0]
    entete.text = "Prédiction du trafic I-94 - rapport de projet PySpark"
    entete.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    for run in entete.runs:
        run.font.size = Pt(8)
        run.font.color.rgb = GREY

    pied = section.footer.paragraphs[0]
    pied.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = pied.add_run("Page ")
    run.font.size = Pt(8)
    _champ(pied, "PAGE")
    run = pied.add_run(" / ")
    run.font.size = Pt(8)
    _champ(pied, "NUMPAGES")
    for run in pied.runs:
        run.font.size = Pt(8)
        run.font.color.rgb = GREY


def _page_de_garde(doc: Document, meta: list[str]) -> None:
    titre = meta[0] if meta else "Rapport de projet"
    sous_titres = [m for m in meta[1:]]

    for _ in range(4):
        doc.add_paragraph()

    paragraphe = doc.add_paragraph()
    paragraphe.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraphe.add_run("PROJET BIG DATA - PYSPARK")
    run.font.size = Pt(11)
    run.font.bold = True
    run.font.color.rgb = GOLD

    paragraphe = doc.add_paragraph()
    paragraphe.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraphe.paragraph_format.space_before = Pt(18)
    run = paragraphe.add_run(titre)
    run.font.size = Pt(26)
    run.font.bold = True
    run.font.color.rgb = NAVY

    for texte in sous_titres:
        paragraphe = doc.add_paragraph()
        paragraphe.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraphe.paragraph_format.space_before = Pt(6)
        _ecrire_inline(paragraphe, texte, taille=11, couleur=GREY, italique=True)

    for _ in range(3):
        doc.add_paragraph()

    infos = [
        ("Jeu de données", "UCI #492 - Metro Interstate Traffic Volume"),
        ("Périmètre", "Prédiction du volume horaire et détection de la congestion"),
        ("Technologies", "PySpark, Spark ML, Structured Streaming"),
        ("Livrables", "Carnets d'analyse, modèles, rapport, présentation"),
    ]
    table = doc.add_table(rows=0, cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for etiquette, valeur in infos:
        cells = table.add_row().cells
        cells[0].width = Cm(4.2)
        cells[1].width = Cm(11.0)
        p = cells[0].paragraphs[0]
        run = p.add_run(etiquette)
        run.font.bold = True
        run.font.size = Pt(9.5)
        run.font.color.rgb = NAVY
        p = cells[1].paragraphs[0]
        run = p.add_run(valeur)
        run.font.size = Pt(9.5)

    for _ in range(4):
        doc.add_paragraph()

    paragraphe = doc.add_paragraph()
    paragraphe.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraphe.add_run("Document généré automatiquement à partir des métriques du pipeline")
    run.font.size = Pt(8.5)
    run.font.italic = True
    run.font.color.rgb = GREY

    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


def _sommaire(doc: Document) -> None:
    paragraphe = doc.add_paragraph()
    run = paragraphe.add_run("Sommaire")
    run.font.size = Pt(18)
    run.font.bold = True
    run.font.color.rgb = NAVY

    paragraphe = doc.add_paragraph()
    _champ(paragraphe, 'TOC \\o "1-3" \\h \\z \\u', "Mettre a jour le sommaire (F9)")
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


def _ecrire_inline(
    paragraphe,
    texte: str,
    taille: float | None = None,
    couleur: RGBColor | None = None,
    italique: bool = False,
) -> None:
    """Ecrit un texte Markdown inline (gras, italique puis code) dans un paragraphe."""
    for morceau in INLINE.split(texte):
        if not morceau:
            continue
        if morceau.startswith("**") and morceau.endswith("**") and len(morceau) > 4:
            _ecrire_runs(paragraphe, morceau[2:-2], taille, couleur, italique, gras=True)
        elif morceau.startswith("*") and morceau.endswith("*") and len(morceau) > 2:
            _ecrire_runs(paragraphe, morceau[1:-1], taille, couleur, True)
        else:
            _ecrire_runs(paragraphe, morceau, taille, couleur, italique)


def _ecrire_runs(
    paragraphe,
    texte: str,
    taille: float | None,
    couleur: RGBColor | None,
    italique: bool,
    gras: bool = False,
) -> None:
    for morceau in CODE.split(texte):
        if not morceau:
            continue
        if morceau.startswith("`") and morceau.endswith("`") and len(morceau) > 2:
            run = paragraphe.add_run(morceau[1:-1])
            run.font.name = "Consolas"
            run.font.size = Pt((taille or 10.5) - 1)
        else:
            run = paragraphe.add_run(morceau)
            if taille:
                run.font.size = Pt(taille)
        if gras:
            run.bold = True
        if italique:
            run.italic = True
        if couleur is not None:
            run.font.color.rgb = couleur


def construire_docx(blocs: list[dict], meta: list[str], sortie: Path) -> Path:
    doc = Document()
    _style_document(doc)
    _entete_pied(doc)
    _page_de_garde(doc, meta)
    _sommaire(doc)

    for bloc in blocs:
        genre = bloc["type"]

        if genre == "h1":
            paragraphe = doc.add_paragraph(style="Heading 1")
            _ecrire_inline(paragraphe, bloc["texte"])

        elif genre == "h2":
            paragraphe = doc.add_paragraph(style="Heading 2")
            _ecrire_inline(paragraphe, bloc["texte"])

        elif genre == "h3":
            paragraphe = doc.add_paragraph(style="Heading 3")
            _ecrire_inline(paragraphe, bloc["texte"])

        elif genre == "para":
            paragraphe = doc.add_paragraph()
            paragraphe.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            _ecrire_inline(paragraphe, bloc["texte"])

        elif genre in {"liste", "numero"}:
            for index, item in enumerate(bloc["items"], 1):
                if genre == "numero":
                    # numerotation manuelle : "List Number" partagerait un
                    # compteur unique entre toutes les listes du document.
                    paragraphe = doc.add_paragraph()
                    format_paragraphe = paragraphe.paragraph_format
                    format_paragraphe.left_indent = Cm(0.85)
                    format_paragraphe.first_line_indent = Cm(-0.85)
                    format_paragraphe.space_after = Pt(3)
                    paragraphe.add_run(f"{index}.\t")
                else:
                    paragraphe = doc.add_paragraph(style="List Bullet")
                    paragraphe.paragraph_format.space_after = Pt(3)
                _ecrire_inline(paragraphe, item)

        elif genre == "hr":
            paragraphe = doc.add_paragraph()
            paragraphe.paragraph_format.space_before = Pt(2)
            paragraphe.paragraph_format.space_after = Pt(2)
            pPr = paragraphe._p.get_or_add_pPr()
            bordures = OxmlElement("w:pBdr")
            bas = OxmlElement("w:bottom")
            bas.set(qn("w:val"), "single")
            bas.set(qn("w:sz"), "6")
            bas.set(qn("w:space"), "1")
            bas.set(qn("w:color"), "D9D9D9")
            bordures.append(bas)
            pPr.append(bordures)

        elif genre == "image":
            chemin = (REPORTS / bloc["chemin"]).resolve()
            if chemin.exists():
                paragraphe = doc.add_paragraph()
                paragraphe.alignment = WD_ALIGN_PARAGRAPH.CENTER
                paragraphe.paragraph_format.space_before = Pt(8)
                paragraphe.paragraph_format.keep_with_next = True
                paragraphe.add_run().add_picture(str(chemin), width=Cm(15.4))

        elif genre == "table":
            _coller_au_suivant(doc)
            _table(doc, bloc)

        elif genre == "code":
            # evite un titre orphelin en bas de page
            _coller_au_suivant(doc)
            _code(doc, bloc["lignes"])

    sortie.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(sortie))
    return sortie


def _table(doc: Document, bloc: dict) -> None:
    entetes = bloc["entetes"]
    corps = bloc["corps"]
    colonnes = max([len(entetes)] + [len(l) for l in corps])
    table = doc.add_table(rows=1, cols=colonnes)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True
    _bordures_table(table)
    entete = table.rows[0]
    entete.cells[0].paragraphs[0].text = ""
    for index in range(colonnes):
        cellule = entete.cells[index]
        _ombrage(cellule, BADGE)
        paragraphe = cellule.paragraphs[0]
        paragraphe.text = ""
        valeur = entetes[index] if index < len(entetes) else ""
        _ecrire_inline(paragraphe, valeur, taille=9)
        for run in paragraphe.runs:
            run.font.bold = True
            run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    _repet_entete(entete)

    for numero, ligne in enumerate(corps):
        cells = table.add_row().cells
        for index in range(colonnes):
            paragraphe = cells[index].paragraphs[0]
            paragraphe.paragraph_format.space_after = Pt(2)
            valeur = ligne[index] if index < len(ligne) else ""
            _ecrire_inline(paragraphe, valeur, taille=9)
            if numero % 2 == 1:
                _ombrage(cells[index], ZEBRA)

    for ligne_table in table.rows:
        _ligne_insecable(ligne_table)
    # un petit tableau ne doit pas etre coupe entre deux pages ; un tableau
    # long se coupe proprement (en-tete repete, lignes insecables)
    if len(table.rows) <= 9:
        for ligne_table in table.rows[:-1]:
            for cellule in ligne_table.cells:
                for paragraphe in cellule.paragraphs:
                    paragraphe.paragraph_format.keep_with_next = True
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def _repet_entete(ligne) -> None:
    trPr = ligne._tr.get_or_add_trPr()
    entete = OxmlElement("w:tblHeader")
    entete.set(qn("w:val"), "true")
    trPr.append(entete)


def _coller_au_suivant(doc: Document) -> None:
    """Empeche un paragraphe d'introduction de rester seul en bas de page."""
    if doc.paragraphs:
        doc.paragraphs[-1].paragraph_format.keep_with_next = True


def _ligne_insecable(ligne) -> None:
    trPr = ligne._tr.get_or_add_trPr()
    garde = OxmlElement("w:cantSplit")
    garde.set(qn("w:val"), "true")
    trPr.append(garde)


def _code(doc: Document, lignes: list[str]) -> None:
    paragraphe = doc.add_paragraph()
    paragraphe.paragraph_format.space_before = Pt(6)
    paragraphe.paragraph_format.space_after = Pt(10)
    paragraphe.paragraph_format.line_spacing = 1.0
    paragraphe.paragraph_format.left_indent = Cm(0.3)
    paragraphe.paragraph_format.keep_together = True
    _ombrage(paragraphe, CODE_BG)
    for index, ligne in enumerate(lignes):
        run = paragraphe.add_run(ligne)
        run.font.name = "Consolas"
        run.font.size = Pt(8.0)
        if index < len(lignes) - 1:
            run.add_break()


# --------------------------------------------------------------------------- #
# 3. Export PDF (Word)
# --------------------------------------------------------------------------- #
SCRIPT_WORD = r"""
param([string]$Docx, [string]$Pdf)
$ErrorActionPreference = "Stop"
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0
try {
    $doc = $word.Documents.Open($Docx, $false, $true)
    $doc.Fields.Update() | Out-Null
    foreach ($toc in $doc.TablesOfContents) { $toc.Update() | Out-Null }
    $doc.Repaginate()
    $doc.ExportAsFixedFormat($Pdf, 17)
    $pages = $doc.ComputeStatistics(2)
    $doc.Close($false)
    Write-Output "pages=$pages"
} finally {
    $word.Quit()
    [System.Runtime.Interopservices.Marshal]::ReleaseComObject($word) | Out-Null
}
"""


def exporter_pdf(docx: Path, pdf: Path) -> int:
    """Convertit le document Word en PDF et renvoie le nombre de pages."""
    with tempfile.TemporaryDirectory() as tmp:
        script = Path(tmp) / "export_pdf.ps1"
        script.write_text(SCRIPT_WORD, encoding="utf-8")
        resultat = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script),
                "-Docx",
                str(docx),
                "-Pdf",
                str(pdf),
            ],
            capture_output=True,
            text=True,
            timeout=600,
        )
    if resultat.returncode != 0 or not pdf.exists():
        raise RuntimeError(
            "Export PDF impossible :\n" + (resultat.stdout or "") + (resultat.stderr or "")
        )
    return _pages_pdf(pdf, resultat.stdout or "")


def _pages_pdf(pdf: Path, sortie_word: str) -> int:
    """Nombre de pages du PDF (PyMuPDF si disponible, sinon Word)."""
    try:
        import pymupdf  # dependance optionnelle, utilisee pour le controle qualite
    except ImportError:
        trouve = re.search(r"pages=(\d+)", sortie_word)
        return int(trouve.group(1)) if trouve else 0
    with pymupdf.open(pdf) as document:
        return document.page_count


def main() -> None:
    parseur = argparse.ArgumentParser(description=__doc__)
    parseur.add_argument("--md", default=str(REPORTS / "RAPPORT.md"))
    parseur.add_argument("--docx", default=str(REPORTS / "RAPPORT.docx"))
    parseur.add_argument("--pdf", default=str(ROOT / "report.pdf"))
    args = parseur.parse_args()

    markdown = Path(args.md)
    if not markdown.exists():
        sys.exit(f"Rapport Markdown introuvable : {markdown} (executer src.report)")

    blocs, meta = lire_markdown(markdown)
    docx = construire_docx(blocs, meta, Path(args.docx))
    print(f"Word  : {docx} ({len(blocs)} blocs)")

    pdf = Path(args.pdf)
    pages = exporter_pdf(docx, pdf)
    taille = pdf.stat().st_size / 1024
    print(f"PDF   : {pdf} ({pages} pages, {taille:.0f} Ko)")


if __name__ == "__main__":
    main()
