"""Выгрузка снимка подбора, включая локальные настройки и сортировку."""
import re
from datetime import datetime
from io import BytesIO
from pathlib import Path
from threading import Lock
from xml.etree import ElementTree
from xml.sax.saxutils import escape

from matplotlib import get_data_path
from reportlab.graphics import renderPDF
from reportlab.graphics.svgpath import SvgPath
from reportlab.graphics.shapes import Drawing, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

_fonts = Path(get_data_path()) / "fonts" / "ttf"
for name in ("DejaVuSans", "DejaVuSans-Bold"):
    pdfmetrics.registerFont(TTFont(name, str(_fonts / (name + ".ttf"))))

_lock = Lock()
TITLES = {"seeker": "Подбор города для работы", "team": "Где собрать команду", "archive": "Анализ архивных вакансий"}


_sign = ElementTree.parse(Path(__file__).resolve().parents[1] / "static/img/workmetr-sign.svg").getroot()
_mark_path = _sign.find(".//{*}path").attrib["d"]
_sign_color = colors.HexColor(_sign.find("{*}rect").attrib["fill"])


def draw_header(canvas):
    width, height = A4
    bottom = height - 49
    canvas.saveState()
    clip = canvas.beginPath()
    clip.rect(0, bottom, width, 49)
    canvas.clipPath(clip, stroke=0, fill=0)
    canvas.linearGradient(0, height, width, bottom,
                          [colors.HexColor(c) for c in ("#102f50", "#113b67", "#11335e")],
                          positions=[0, .6, 1], extend=True)
    for cx, cy, rx, ry in [(-57, bottom - 10, 124, 94), (width + 62, height + 10, 134, 105)]:
        for fraction, opacity in [(.605, .21), (.695, .19), (.785, .14)]:
            canvas.setStrokeColor(colors.HexColor("#79ccff"))
            canvas.setStrokeAlpha(opacity)
            canvas.setLineWidth(.65)
            x, y = rx * fraction, ry * fraction
            canvas.ellipse(cx - x, cy - y, cx + x, cy + y, stroke=1, fill=0)
    canvas.restoreState()

    def mark(x, y, scale, angle, color):
        art = Drawing(56, 48)
        art.add(SvgPath(_mark_path, fillColor=None, strokeColor=color, strokeWidth=4.7,
                        strokeLineCap=1, strokeLineJoin=1))
        canvas.saveState()
        canvas.translate(x, y)
        canvas.scale(scale, scale)
        canvas.rotate(angle)
        renderPDF.draw(art, canvas, 0, 0)
        canvas.restoreState()

    canvas.setFillColor(_sign_color)
    canvas.roundRect(42, bottom + 10.5, 28, 28, 6, stroke=0, fill=1)
    canvas.saveState()
    canvas.translate(42, bottom + 35)
    canvas.scale(.5, -.5)
    mark(0, 0, 1, 0, colors.white)
    canvas.restoreState()
    font = "DejaVuSans-Bold"
    canvas.setFillColor(colors.white)
    canvas.setFont(font, 15)
    canvas.drawString(73, bottom + 19, "ork")
    middle = 73 + pdfmetrics.stringWidth("ork", font, 15)
    canvas.saveState()
    canvas.translate(middle - 2, bottom + 19 + 37 * .35)
    canvas.scale(.35, -.35)
    mark(56, 40, 1, 180, colors.HexColor("#8edbff"))
    canvas.restoreState()
    canvas.drawString(middle + 15, bottom + 19, "etr")


def paragraph(text, size=10, color="#24435E", bold=False, keep=False):
    style = ParagraphStyle("line", fontName="DejaVuSans-Bold" if bold else "DejaVuSans",
                           fontSize=size, leading=size * 1.45, textColor=colors.HexColor(color),
                           spaceAfter=5, keepWithNext=keep)
    text = re.sub(r"[\x00-\x08\x0b-\x1f]", "", text).replace("—", "-").replace("–", "-")
    text = re.sub(r"(?<=\d) (?=\d{3}\b|₽)", "\u00a0", text)
    return Paragraph(escape(text), style)


def city_table(rows, headers=("Город", "Оценено ролей", "Объявлений", "На руки в месяц"),
               widths=(155, 100, 100, 150)):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 80:
        raise ValueError
    data = [[paragraph(s, 9, "#FFFFFF", True) for s in headers]]
    for row in rows:
        if not isinstance(row, list) or len(row) != len(headers) or any(
                not isinstance(s, str) or len(s) > 100 for s in row):
            raise ValueError
        data.append([paragraph(s, 9, bold=i == len(headers) - 1) for i, s in enumerate(row)])
    table = Table(data, colWidths=widths, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#153A60")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#EFF6FC"), colors.white]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    return table


def ranked_city_blocks(cities):
    if not isinstance(cities, list) or len(cities) > 80:
        raise ValueError
    if not cities:
        return
    width = A4[0] - 84
    rows = [
        [paragraph("Рейтинг городов", 12, "#104C80", True), "", ""],
        [paragraph(label, 9, "#FFFFFF", True) for label in
         ("Место · Город", "Что показала выборка", "Оценка")],
    ]
    for place, result in enumerate(cities, 1):
        if not isinstance(result, dict):
            raise ValueError
        city, score, note, metrics = (result.get(key) for key in ("city", "score", "note", "metrics"))
        if any(not isinstance(value, str) or len(value) > 250 for value in (city, score, note)):
            raise ValueError
        if not isinstance(metrics, list) or len(metrics) > 3 or any(
                not isinstance(metric, list) or len(metric) != 3 or any(
                    not isinstance(value, str) or len(value) > 250 for value in metric)
                for metric in metrics):
            raise ValueError
        city_cell = [paragraph(f"{place}. {city}", 10.5, "#103B64", True)]
        if note:
            city_cell.append(paragraph(note[:1].upper() + note[1:], 8, "#415D75"))

        metrics_cell = []
        for value, label, detail in metrics:
            if label == "Вакансий по запросу":
                metrics_cell.append(paragraph(f"Вакансий в выборке — {value}", 9))
            else:
                metrics_cell.append(paragraph(f"{label} — {value}", 9))
                if detail:
                    metrics_cell.append(paragraph(detail, 8, "#415D75"))
        if not metrics_cell:
            metrics_cell = [paragraph("Показатели недоступны", 9, "#415D75")]

        volume_prefix = "Только объём · "
        if score.startswith(volume_prefix):
            score_cell = [paragraph(score.removeprefix(volume_prefix), 10.5, "#2F4D67", True),
                          paragraph("По числу вакансий", 8, "#415D75")]
        else:
            score_cell = [paragraph(score, 10.5, "#165E9B", True)]
        rows.append([city_cell, metrics_cell, score_cell])

    table = Table(rows, colWidths=[151, width - 266, 115], repeatRows=2)
    table.setStyle(TableStyle([
        ("SPAN", (0, 0), (-1, 0)),
        ("LEFTPADDING", (0, 0), (-1, 0), 0),
        ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#153A60")),
        ("ROWBACKGROUNDS", (0, 2), (-1, -1), [colors.white, colors.HexColor("#F6FAFD")]),
        ("BACKGROUND", (0, 2), (-1, 2), colors.HexColor("#E5F2FB")),
        ("LINEBELOW", (0, 1), (-1, -1), .45, colors.HexColor("#D7E5F0")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 1), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    yield table
    yield Spacer(1, 9)


def chart_blocks(charts, budget_only=False):
    if not isinstance(charts, list) or len(charts) > 4:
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
        unit = chart.get("unit", " ₽" if index else "")
        if unit not in ("", " ₽", "%") or (unit == "%" and any((v or 0) > 100 for _, v in rows)):
            raise ValueError
        if budget_only and unit != " ₽":
            continue
        maximum = 100 if unit == "%" else max(value or 0 for _, value in rows) or 1
        color = colors.HexColor("#17829A" if index else "#1468AC")
        for start in range(0, len(rows), 12):
            if not any(v is not None for _, v in rows):
                yield paragraph(title + " - недостаточно данных.", 10, bold=True)
                break
            yield Spacer(1, 8)
            yield paragraph(title, 12, "#103B64", True, True)
            if note:
                yield paragraph(note, 9, keep=True)
            group = rows[start:start + 12]
            plot = Drawing(505, len(group) * (15 if len(charts) > 2 else 18))
            for i, (name, value) in enumerate(group):
                y = plot.height - 12 - (15 if len(charts) > 2 else 18) * i
                size = min(9, 11200 / max(1, pdfmetrics.stringWidth(name, "DejaVuSans", 100)))
                plot.add(String(0, y, name, fontName="DejaVuSans", fontSize=size))
                plot.add(Rect(120, y, 250, 7, fillColor=colors.HexColor("#E8F1FA"), strokeColor=None))
                if value:
                    plot.add(Rect(120, y, 250 * value / maximum, 7, fillColor=color, strokeColor=None))
                amount = "нет данных" if value is None else (f"{value:,.2f}".rstrip("0").rstrip(".").replace(",", " ").replace(".", ",")) + unit
                plot.add(String(505, y, amount, fontName="DejaVuSans-Bold", fontSize=min(9, 13000 / max(1, pdfmetrics.stringWidth(amount, "DejaVuSans-Bold", 100))), textAnchor="end"))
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
        draw_header(canvas)
        canvas.setFillColor(colors.white)
        canvas.setFont("DejaVuSans", 9)
        canvas.drawRightString(A4[0] - 42, A4[1] - 30, "Сформировано   " + stamp)
        canvas.setFillColorRGB(.25, .36, .46)
        source = "Архив вакансий hh.ru" if mode == "archive" else "Поиск вакансий   /   hh.ru и SuperJob"
        canvas.drawString(42, 27, source)
        canvas.drawRightString(A4[0] - 42, 27, str(document.page))
        canvas.restoreState()

    story = [paragraph(TITLES[mode], 20, "#113A60", True)]
    ranking_story = []
    ranking_position = len(story)
    if mode == "seeker" and "rankedCities" in snapshot:
        cities = snapshot["rankedCities"]
        ranking_story.extend(ranked_city_blocks(cities))
        ranking_story.extend([
            paragraph("Как читать оценку", 11, "#104C80", True, True),
            paragraph("Оценка до 100 показывает, насколько вакансии подходят вам по условиям, "
                      "зарплате и навыкам. Если известен только объём выборки, город получает "
                      "до 5 баллов за число вакансий."),
        ])
    if mode == "seeker" and snapshot.get("ranking"):
        if (isinstance(sections[0], list) and len(sections[0]) > 1 and
            isinstance(sections[0][1], str) and len(sections[0][1]) < 120):
            story.append(paragraph(sections[0][1], 12, "#165E9B", True))
        story.append(paragraph("Рейтинг городов", 12, "#104C80", True, True))
        story.append(city_table(snapshot["ranking"],
            ("Город", "Оценка", "В выборке", "По условиям", "Медиана"),
            (132, 97, 71, 97, 108)))
        story.append(Spacer(1, 6))
        story.append(paragraph("По условиям - совпадения из проверяемых вакансий. "
            "Медиана - по всей выборке города при наличии хотя бы пяти месячных сумм на руки на hh.ru.", 9))
    if mode == "archive" and "summary" in snapshot:
        story.append(city_table(snapshot["summary"],
            ("Город", "Объявлений", "Медиана", "Сумм", "Отклики¹", "Удалённо"),
            (116, 84, 98, 55, 74, 78)))
        story.append(Spacer(1, 5))
        story.append(paragraph("¹ Среднее число откликов по объявлениям с известными данными.", 9))
    overview = mode == "team" and "cities" in snapshot
    if overview:
        if len(sections) < 2:
            raise ValueError
        sections = [sections[1], sections[0], *sections[2:]]
    for position, section in enumerate(sections):
        if overview and position == 1:
            story.append(city_table(snapshot["cities"]))
            if any("*" in row[0] for row in snapshot["cities"]):
                story.append(paragraph("* Часть данных по городу недоступна.", 9))

            if len(snapshot["cities"]) >= 8:
                story.append(PageBreak())
        elif mode != "seeker" and not overview and not snapshot.get("summary") and position == min(2, len(sections) - 1):
            story.extend(chart_blocks(snapshot.get("charts", [])))
        if (not isinstance(section, list) or not 2 <= len(section) <= 100
                or any(not isinstance(line, str) or len(line) > 5000 for line in section)):
            raise ValueError
        title, *lines = section
        if not title.strip() or len(title) > 500:
            raise ValueError
        if mode == "seeker" and snapshot.get("ranking") and not position and len(lines[0]) < 120:
            lines = lines[1:]
        if not any(line.strip() for line in lines):
            continue
        group_start = len(story)
        story.append(Spacer(1, 5))
        heading = Table([[paragraph(title, 11, "#104C80", True)]], colWidths=[doc.width - 12])
        heading.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#E6F3FF")),
                                     ("LEFTPADDING", (0, 0), (-1, -1), 10),
                                     ("TOPPADDING", (0, 0), (-1, -1), 6),
                                     ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
        heading.keepWithNext = True
        heading.spaceAfter = 7
        story.append(heading)
        if overview and position == 0 and len(lines) >= 2 and lines[0].startswith("Минимальный бюджет") and lines[1].startswith("Максимальный бюджет"):
            cells = []
            for line, color in zip(lines[:2], ("#075C50", "#104C80")):
                label, _, value = line.partition(" · ")
                city, _, amount = value.partition(" — ")
                cells.append([paragraph(label, 9, color), paragraph(amount.removesuffix(" на руки в месяц."), 15, color, True),
                              paragraph("на руки в месяц", 9, color), paragraph(city, 10, color, True)])
            pair = Table([cells], colWidths=[(doc.width - 12) / 2] * 2)
            pair.setStyle(TableStyle([("BACKGROUND",(0,0),(0,0),colors.HexColor("#DFF5EF")),
                                      ("BACKGROUND",(1,0),(1,0),colors.HexColor("#E2F1FF")),
                                      ("VALIGN",(0,0),(-1,-1),"TOP"), ("LEFTPADDING",(0,0),(-1,-1),10)]))
            story.extend([pair, Spacer(1,8)])
            lines = lines[2:]
        compact = title.startswith("Как читать") or title == "Данные об откликах"
        for index, line in enumerate(lines):
            if not line.strip():
                continue
            keep = index == 0 and len(lines) > 1 and len(line) < 150
            story.append(paragraph(line, size=9 if compact or (overview and not position) else 9.5, keep=keep,
                                   bold=(" × " in line and "Медиана" in line) or (title == "Вывод" and index == 0)))
        if (compact or (overview and position >= 2) or re.match(r"^\d+\.", title)) and sum(map(len, lines)) < 2200:
            story[group_start:] = [KeepTogether(story[group_start:])]
        if ranking_story and title in {"Параметры подбора", "Вывод"}:
            ranking_position = len(story)
    story[ranking_position:ranking_position] = ranking_story
    if mode == "archive" and snapshot.get("summary") and snapshot.get("charts"):
        story.append(PageBreak())
        story.extend(chart_blocks(snapshot["charts"]))
    with _lock:
        doc.build(story, onFirstPage=frame, onLaterPages=frame)
    stream.seek(0)
    return stream
