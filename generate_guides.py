"""Generate Legacy Keeper PDF guides from the Markdown source documents."""

from html import escape
from pathlib import Path
import re

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Indenter,
    Paragraph,
    Preformatted,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


ROOT = Path(__file__).resolve().parent
STATIC_DIR = ROOT / "static"


def _inline(text: str) -> str:
    text = escape(text)
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)


def _add_page_number(canvas, document):
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(colors.HexColor("#666666"))
    canvas.drawRightString(document.width + document.leftMargin, 0.35 * inch, str(canvas.getPageNumber()))
    canvas.restoreState()


def generate_pdf(source_name: str, output_name: str) -> Path:
    source_path = ROOT / source_name
    STATIC_DIR.mkdir(parents=True, exist_ok=True)
    output_path = STATIC_DIR / output_name

    styles = getSampleStyleSheet()
    styles["Title"].textColor = colors.HexColor("#241E6A")
    styles["Heading1"].textColor = colors.HexColor("#383392")
    styles["Heading2"].textColor = colors.HexColor("#241E6A")
    styles["BodyText"].fontName = "Helvetica"
    styles["BodyText"].leading = 14
    styles["Code"].fontName = "Courier"
    styles["Code"].fontSize = 8
    styles["Code"].leading = 10
    styles["Code"].leftIndent = 12

    story = []
    lines = source_path.read_text(encoding="utf-8").splitlines()
    code_lines = []
    table_lines = []
    in_code = False

    def flush_code():
        if code_lines:
            story.append(Preformatted("\n".join(code_lines), styles["Code"]))
            code_lines.clear()

    def flush_table():
        if not table_lines:
            return
        rows = []
        for line in table_lines:
            if set(line.replace("|", "").strip()) == {"-"}:
                continue
            rows.append([Paragraph(_inline(cell.strip()), styles["BodyText"]) for cell in line.strip("|").split("|")])
        if rows:
            table = Table(rows, repeatRows=1, hAlign="LEFT")
            table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#383392")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#999999")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]))
            story.append(table)
            story.append(Spacer(1, 8))
        table_lines.clear()

    for line in lines:
        if line.startswith("```"):
            if in_code:
                flush_code()
                in_code = False
            else:
                flush_table()
                in_code = True
            continue
        if in_code:
            code_lines.append(line)
            continue
        if line.startswith("    ") and not table_lines:
            code_lines.append(line[4:] if line.startswith("    ") else line)
            continue
        if "|" in line:
            flush_code()
            table_lines.append(line)
            continue
        flush_table()
        if not line.strip():
            story.append(Spacer(1, 5))
        elif line.startswith("# "):
            story.append(Paragraph(escape(line[2:].strip()), styles["Title"]))
            story.append(Spacer(1, 8))
        elif line.startswith("## "):
            story.append(Paragraph(escape(line[3:].strip()), styles["Heading1"]))
        elif line.startswith("### "):
            story.append(Paragraph(escape(line[4:].strip()), styles["Heading2"]))
        elif line.startswith("- "):
            story.append(Paragraph(_inline("&#8226; " + line[2:].strip()), styles["BodyText"]))
        elif line[:1].isdigit() and ". " in line[:4]:
            story.append(Indenter(left=12))
            story.append(Paragraph(_inline(line), styles["BodyText"]))
        else:
            story.append(Paragraph(_inline(line), styles["BodyText"]))

    flush_code()
    flush_table()

    document = SimpleDocTemplate(
        str(output_path),
        pagesize=letter,
        rightMargin=0.65 * inch,
        leftMargin=0.65 * inch,
        topMargin=0.65 * inch,
        bottomMargin=0.55 * inch,
        title=source_name.replace("_", " ").replace(".md", "").title(),
    )
    document.build(story, onFirstPage=_add_page_number, onLaterPages=_add_page_number)
    return output_path


if __name__ == "__main__":
    print(generate_pdf("USER_GUIDE.md", "user_guide.pdf"))
    print(generate_pdf("TECHNICAL_GUIDE.md", "technical_guide.pdf"))
