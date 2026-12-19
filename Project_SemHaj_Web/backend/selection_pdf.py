"""Выгрузка снимка подбора, включая локальные настройки и сортировку."""
from datetime import datetime
from io import BytesIO
from pathlib import Path
from threading import Lock
from xml.sax.saxutils import escape

from matplotlib import get_data_path
from reportlab.graphics.shapes import Drawing, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

_fonts = Path(get_data_path()) / "fonts" / "ttf"
for name in ("DejaVuSans", "DejaVuSans-Bold"):
    pdfmetrics.registerFont(TTFont(name, str(_fonts / (name + ".ttf"))))

_lock = Lock()
TITLES = {"seeker": "Подбор города для работы", "team": "Где собрать команду", "archive": "Подбор по архиву вакансий"}


def paragraph(text, size=10, color="#24435E", bold=False, keep=False):
    style = ParagraphStyle("line", fontName="DejaVuSans-Bold" if bold else "DejaVuSans",
                           fontSize=size, leading=size * 1.45, textColor=colors.HexColor(color),
                           spaceAfter=5, keepWithNext=keep)
    return Paragraph(escape(text), style)


def city_table(rows):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 80:
        raise ValueError
    data = [[paragraph(s, 9, "#FFFFFF", True) for s in
             ("Город", "Оценено ролей", "Объявлений", "На руки в месяц")]]
    for row in rows:
        if not isinstance(row, list) or len(row) != 4 or any(
                not isinstance(s, str) or len(s) > 100 for s in row):
            raise ValueError
        data.append([paragraph(s, 9, bold=i == 3) for i, s in enumerate(row)])
    table = Table(data, colWidths=[155, 100, 100, 150], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#153A60")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#EFF6FC"), colors.white]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    return table


def chart_blocks(charts, budget_only=False):
    if not isinstance(charts, list) or len(charts) > 2:
        raise ValueError
    for index, chart in enumerate(charts):
        if not isinstance(chart, dict):
            raise ValueError
        title, note, rows = (chart.get(key) for key in ("title", "note", "rows"))
        if (not isinstance(rows, list) or not 1 <= len(rows) <= 80
                or not isinstance(title, str) or len(title) > 100
                or not isinstance(note, str) or len(note) > 1000):
            raise ValueError
        for row in rows:
            if (not isinstance(row, list) or len(row) != 2 or not isinstance(row[0], str)
                    or len(row[0]) > 120 or (row[1] is not None and
                    (type(row[1]) not in (int, float) or not 0 <= row[1] <= 10**15))):
                raise ValueError
        if budget_only and index == 0:
            continue
        unit = chart.get("unit", " ₽" if index else "")
        if unit not in ("", " ₽", "%") or (unit == "%" and any((v or 0) > 100 for _, v in rows)):
            raise ValueError
        maximum = 100 if unit == "%" else max(value or 0 for _, value in rows) or 1
        color = colors.HexColor("#17829A" if index else "#1468AC")
        for start in range(0, len(rows), 12):
            yield Spacer(1, 10)
            yield paragraph(title, 12, "#103B64", True, True)
            if note:
                yield paragraph(note, 9, keep=True)
            group = rows[start:start + 12]
            plot = Drawing(505, len(group) * 18)
            for i, (name, value) in enumerate(group):
                y = plot.height - 14 - 18 * i
                size = min(9, 11200 / max(1, pdfmetrics.stringWidth(name, "DejaVuSans", 100)))
                plot.add(String(0, y, name, fontName="DejaVuSans", fontSize=size))
                plot.add(Rect(120, y, 250, 7, fillColor=colors.HexColor("#E8F1FA"), strokeColor=None))
                if value:
                    plot.add(Rect(120, y, 250 * value / maximum, 7, fillColor=color, strokeColor=None))
                amount = "—" if value is None else (f"{value:.1f}".replace(".", ",") if unit == "%" else f"{value:,.0f}".replace(",", " ")) + unit
                plot.add(String(505, y, amount, fontName="DejaVuSans-Bold", fontSize=9, textAnchor="end"))
            yield plot


def make_pdf(snapshot):
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("mode"), str):
        raise ValueError
    mode = snapshot["mode"]
    sections = snapshot.get("sections")
    if mode not in TITLES or not isinstance(sections, list) or not 1 <= len(sections) <= 80:
        raise ValueError
    stream = BytesIO()
    doc = SimpleDocTemplate(stream, pagesize=A4, leftMargin=36, rightMargin=36,
                            topMargin=68, bottomMargin=52, title=TITLES[mode], author="WorkMetr")
    stamp = datetime.now().strftime("%d.%m.%Y   %H:%M")

    def frame(canvas, document):
        canvas.saveState()
        canvas.setFillColorRGB(.06, .20, .34)
        canvas.rect(0, A4[1] - 49, A4[0], 49, fill=1, stroke=0)
        canvas.setFillColor(colors.white)
        canvas.setFont("DejaVuSans-Bold", 15)
        canvas.drawString(42, A4[1] - 31, "WorkMetr")
        canvas.setFont("DejaVuSans", 9)
        canvas.drawRightString(A4[0] - 42, A4[1] - 30, "Сформировано   " + stamp)
        canvas.setFillColorRGB(.25, .36, .46)
        source = "Архив вакансий hh.ru" if mode == "archive" else "Поиск вакансий   /   hh.ru и SuperJob"
        canvas.drawString(42, 27, source)
        canvas.drawRightString(A4[0] - 42, 27, str(document.page))
        canvas.restoreState()

    story = [paragraph(TITLES[mode], 20, "#113A60", True)]
    overview = mode == "team" and "cities" in snapshot
    if overview:
        if len(sections) < 2:
            raise ValueError
        sections = [sections[1], sections[0], *sections[2:]]
    for position, section in enumerate(sections):
        if overview and position == 1:
            story.append(city_table(snapshot["cities"]))
            story.extend(chart_blocks(snapshot.get("charts", []), budget_only=True))
            story.append(PageBreak())
        elif not overview and position == min(2, len(sections) - 1):
            story.extend(chart_blocks(snapshot.get("charts", [])))
        if (not isinstance(section, list) or not 2 <= len(section) <= 100
                or any(not isinstance(line, str) or len(line) > 5000 for line in section)):
            raise ValueError
        title, *lines = section
        if not title.strip() or len(title) > 500:
            raise ValueError
        story.append(Spacer(1, 7))
        heading = Table([[paragraph(title, 11, "#104C80", True)]], colWidths=[doc.width - 12])
        heading.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#E6F3FF")),
                                     ("LEFTPADDING", (0, 0), (-1, -1), 10),
                                     ("TOPPADDING", (0, 0), (-1, -1), 6),
                                     ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
        heading.keepWithNext = True
        heading.spaceAfter = 7
        story.append(heading)
        for index, line in enumerate(lines):
            keep = len(lines) <= 3 and index < len(lines) - 1
            story.append(paragraph(line, size=9 if overview and not position else 10, keep=keep))
    with _lock:
        doc.build(story, onFirstPage=frame, onLaterPages=frame)
    stream.seek(0)
    return stream
