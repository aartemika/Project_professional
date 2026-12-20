"""Аналитические страницы и экспорт графиков."""
from io import BytesIO
import json
from ..selection_pdf import make_pdf
from threading import Lock
from typing import Any
from flask import Blueprint, render_template, request, send_file, abort


from ..charts import make_chart, COORDINATES
from .auth_api import browsing_allowed
from ..services import summary, references, recommendation, frame, map_metrics, competition, competition_text
from ..database.models import db, ImportLog

bp = Blueprint("pages", __name__)
plot_lock = Lock()

def selection() -> tuple[str, list[str]]:
    """Прочитать и проверить параметры аналитического запроса."""
    category = request.args.get("category", "")
    cities = request.args.getlist("city")
    refs = references()
    if category and category not in refs["categories"]:
        abort(400, description="Неизвестная профессиональная область")
    if any(city not in refs["cities"] for city in cities):
        abort(400, description="Неизвестный город")
    return category, cities

def map_points(rows: list[dict], cities: list[str], category: str) -> list[dict]:
    """Подготовить для карты все города с координатами, включая города без вакансий."""
    metrics = map_metrics(rows, category)
    empty = {"count": 0, "share": 0, "coefficient": 0 if category else None}
    return [{"city": city, "lon": COORDINATES[city][0], "lat": COORDINATES[city][1], **metrics.get(city, empty)}
            for city in cities if city in COORDINATES]

@bp.get("/analytics")
@browsing_allowed
def index() -> str:
    """Показать метрики выбранного среза и фильтры сравнения."""
    category, cities = selection()
    all_rows = summary(category)
    rows = [r for r in all_rows if not cities or r["city"] in cities]
    cluster = request.args.get("cluster", "")
    if cluster:
        rows = [r for r in rows if r["cluster"] == cluster]
    compare_error = "Для сравнения выберите от двух до трёх городов." if request.args.get("compare") and not 2 <= len(cities) <= 3 else ""
    refs = references()
    return render_template("index.html", rows=rows, refs=refs, category=category, cities=cities,
        points=map_points(all_rows, refs["cities"], category), recommendation=recommendation(rows), cluster=cluster, compare_error=compare_error,
        source=db.session.scalar(db.select(ImportLog).order_by(ImportLog.id.desc()).limit(1)))

@bp.get("/competition")
@browsing_allowed
def competition_page() -> str:
    """Показать индекс конкуренции соискателей по городам."""
    category, _ = selection()
    result = competition(category)
    return render_template("competition.html", rows=result["rows"], overall=result["overall"], category=category,
        refs=references(), text=competition_text(result))

@bp.get("/chart.png")
@browsing_allowed
def chart() -> Any:
    """Сформировать PNG средствами matplotlib без внешних ресурсов."""
    category, cities = selection()
    kind = request.args.get("kind", "vacancies")
    if kind not in {"vacancies", "salary", "responses", "remote", "indicator", "map"}:
        abort(400, description="Неизвестный график")
    rows = summary(category, cities)
    if request.args.get("cluster"):
        rows = [r for r in rows if r["cluster"] == request.args["cluster"]]
    stream = BytesIO()
    with plot_lock:
        figure = make_chart(rows, kind)
        figure.savefig(stream, format="png", dpi=120)
        figure.clear()
    stream.seek(0)
    return send_file(stream, mimetype="image/png")

@bp.post("/navigator/report.pdf")
@browsing_allowed
def selection_report():
    raw = request.form.get("snapshot", "")
    if len(raw) > 160000:
        abort(413)
    try:
        snapshot = json.loads(raw)
        stream = make_pdf(snapshot)
    except (ValueError, RecursionError):
        abort(400, description="Проверьте результаты подбора")
    return send_file(stream, mimetype="application/pdf", as_attachment=True,
                     download_name=f"WorkMetr-{snapshot['mode']}.pdf", max_age=0)


@bp.get("/report.pdf")
@browsing_allowed
def report() -> Any:
    """Экспортировать графики и текстовую рекомендацию в PDF."""
    category, cities = selection()
    rows = summary(category, cities)
    if not rows:
        abort(400, description="Нет данных для отчёта")
    rows.sort(key=lambda r: -r["count"])
    def number(value):
        return "Нет данных" if value is None else f"{value:,.2f}".rstrip("0").rstrip(".").replace(",", " ").replace(".", ",")

    source = db.session.scalar(db.select(ImportLog).order_by(ImportLog.id.desc()).limit(1))
    scope = ["Выборка", category or "Все профессиональные сферы",
             f"Объявлений в выбранных городах: {sum(r['count'] for r in rows):,}".replace(",", " ")]
    if source:
        scope.append(f"Источник: {source.filename}. Во всём файле {source.rows} объявлений.")
    if len(rows) > 1:
        leaders = ", ".join(r["city"] for r in rows if r["count"] == rows[0]["count"])
        scope.append(f"Больше всего объявлений: {leaders} ({number(rows[0]['count'])}).")
    table = [[r["city"], number(r["count"]), number(r["salary"]) + (" ₽" if r["salary"] is not None else ""),
              str(r["salary_known"]), number(r["responses"]), number(r["remote"]) + "%"] for r in rows]
    charts = [dict(title=title, note="", unit=unit,
                   rows=[[r["city"], r[key]] for r in rows])
              for key, title, unit in [
                  ("count", "Число объявлений", ""), ("salary", "Медиана предлагаемой оплаты", " ₽"),
                  ("responses", "Среднее число откликов на объявление", ""),
                  ("remote", "Доля вакансий с удалённой работой", "%")]]
    method = ["Как читать показатели",
              "Индекс спроса - число объявлений города в процентах от максимума среди всех городов выбранной сферы.",
              "Медиана рассчитана по известным суммам. В архиве не разделены суммы до и после налогов.",
              "У одного объявления может быть несколько форматов работы. Отклики могут поступать от одного человека несколько раз."]
    stream = make_pdf(dict(mode="archive", summary=table, charts=charts, sections=[
        scope, method, ["Спрос и полнота данных", *[
            f"{r['city']} · индекс {number(r['indicator'])} · данные об откликах у {r['responses_known']} из {r['count']}"
            for r in rows]]]))
    return send_file(stream, mimetype="application/pdf", as_attachment=True, download_name="navigator_report.pdf")


@bp.get("/vacancies")
@browsing_allowed
def vacancies() -> str:
    """Показать постраничный список вакансий выбранного среза."""
    category, cities = selection()
    data = frame(category, cities)
    try:
        page = max(1, int(request.args.get("page", 1)))
    except ValueError:
        abort(400, description="Номер страницы должен быть целым")
    search = request.args.get("q", "").strip()
    if search:
        data = data[data.name.str.contains(search, case=False, regex=False)]
    pages = max(1, (len(data) + 49) // 50)
    page = min(page, pages)
    records = data.iloc[(page - 1) * 50:page * 50].where(data.notna(), None).to_dict("records")
    return render_template("vacancies.html", records=records, page=page, pages=pages, count=len(data),
        category=category, cities=cities, search=search)

@bp.get("/help")
def help_page() -> str:
    """Показать инструкцию и методику расчётов."""
    return render_template("help.html")

@bp.get("/contacts")
def contacts() -> str:
    """Показать контакты сопровождения учебного проекта."""
    return render_template("contacts.html")
