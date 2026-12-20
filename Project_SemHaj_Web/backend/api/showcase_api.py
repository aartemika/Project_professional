"""Главная страница с картой и раздел «Подбор города»."""
from typing import Any
from dataclasses import replace
from secrets import token_urlsafe
from .. import market
from flask import Blueprint, current_app, render_template, request, jsonify, abort, redirect, url_for, session
from .auth_api import browsing_allowed
from .. import preferences as prefs
from ..directions import Filters, MAX_DIRECTION_LENGTH, jobs, sectors
from ..recognition import recognize
from .live_city_search import compare_cities, preview_cities, rating_rows, HH_PAGES, SUPERJOB_PAGES, PAGE_SIZE, MIN_SALARIES, HH_TIME_LIMIT_NOTE, SJ_TIME_LIMIT_NOTE
from . import search_recommendations as recommendations
from . import hiring
from .pages_api import selection, map_points
from ..services import references
from ..showcase import showcase_data, rating_data, city_profiles, city_notes, cached_summary, money, plural, EXPERIENCE

bp = Blueprint("showcase", __name__)

def chosen_experience() -> str:
    """Прочитать и проверить выбранный опыт работы."""
    experience = request.args.get("experience", "")
    if experience and experience not in EXPERIENCE:
        abort(400, description="Неизвестный опыт работы")
    return experience

@bp.get("/")
@bp.get("/panorama")
@browsing_allowed
def panorama() -> str:
    """Показать главную страницу: карту с карточками городов и яркие факты."""
    category = None
    refs = references()
    notes = city_notes()
    rows = cached_summary(category)
    salary = {r["city"]: r["salary"] for r in rows}
    points = []
    for point in map_points(rows, refs["cities"], category):
        value = salary.get(point["city"])
        points.append({**point, **notes.get(point["city"], {"badge": "", "famous": [], "paid": []}),
            "vacancies": plural(point["count"], "вакансия", "вакансии", "вакансий"),
            "median": value, "typical": money(value) if value else ""})
    insights = []
    total = sum(r['count'] for r in rows)
    if total:
        leader = max(rows, key=lambda r: r['count'])
        share = round(100 * leader['count'] / total, 1)
        insights.append({'city': leader['city'], 'title': 'Самый активный рынок',
            'value': str(share).replace('.', ',') + '%',
            'note': plural(leader['count'], 'вакансия', 'вакансии', 'вакансий') + ' в городе. Доля среди всех предложений выбранной выборки.'})
        paid = [r for r in rows if r['salary'] is not None and r['salary_known'] >= 30]
        if paid:
            best = max(paid, key=lambda r: r['salary'])
            insights.append({'city': best['city'], 'title': 'Выше обычная зарплата', 'value': money(best['salary']),
                'note': 'Лидер по медиане зарплат. В расчёте - города с 30 и более указанными зарплатами.'})
        remote = [r for r in rows if r['count'] >= 30]
        if remote:
            best = max(remote, key=lambda r: r['remote'])
            insights.append({'city': best['city'], 'title': 'Больше удалённой работы',
                'value': str(round(best['remote'], 1)).replace('.', ',') + '%',
                'note': 'Лидер по доле удалённых вакансий среди городов с 30 и более предложениями.'})
    while len(insights) < 3:
        insights.append({'title': 'Данных пока недостаточно', 'value': 'Нет оценки', 'note': 'Выберите другую сферу или источник для сравнения городов.'})
    return render_template("showcase.html", category=category, refs=refs, points=points, map_insights=insights, **showcase_data(category))

@bp.get("/navigator")
@browsing_allowed
def navigator_page() -> str:
    """Показать подбор города: режимы соискателя и бизнеса, анализ рынка и сравнение."""
    if request.args.get("mode") == "overview":
        return redirect(url_for("showcase.analysis_page", **request.args.to_dict()))
    category, _ = selection()
    experience = chosen_experience()
    business = request.args.get("mode") == "business"
    choices = {"job": {key: item.label for key, item in jobs.items()},
               "sector": {key: item.label for key, item in sectors.items()}}
    return render_template("navigator.html", data=rating_data(category, experience if business else ""),
        profiles=city_profiles(), category=category, experience=experience, experience_options=EXPERIENCE,
        refs=references(), analysis=False, business=business, directions=choices,
        keyword=request.args.get("keyword", "")[:MAX_DIRECTION_LENGTH] if not business else "",
        prefs=prefs, direction_length=MAX_DIRECTION_LENGTH)


@bp.get("/navigator/recognize")
@browsing_allowed
def parse_direction():
    try:
        query = request.args.get("q", "")
        if request.args.get("seeker") and len(query) <= MAX_DIRECTION_LENGTH:
            prefix, sep, suffix = query.rpartition(",")
            if sep and "/" in suffix and suffix.count("/") <= 3:
                choices = [recognize(prefix + ", " + term.strip()) for term in suffix.split("/")]
                if all(c.get("sector") and (c.get("job") or c.get("job_text")) for c in choices):
                    return jsonify(message="Какую отрасль учитывать?", choices=list({
                        c["sector"]: c for c in choices}.values()))
        return jsonify(recognize(query))
    except Exception:
        current_app.logger.exception("Ошибка разбора запроса подбора города")
        # Ручной поиск по названию доступен и без установленной модели.
        return jsonify(message="Распознавание недоступно. Задайте название и отрасль через плашки."), 503


@bp.post("/navigator/hiring")
@browsing_allowed
def hiring_market():
    city = request.form.get("city", "")
    if city not in references()["cities"]:
        abort(400, description="Выберите город из списка")
    try:
        filters = hiring.parse_filters(request.form)
    except ValueError:
        abort(400, description="Проверьте должность и условия найма")
    return jsonify(hiring.market(filters, city))


@bp.post("/navigator/search")
@browsing_allowed
def search_direction():
    try:
        filters = Filters(preferences=prefs.Preferences.parse(request.form), job=request.form.get("job", ""), sector=request.form.get("sector", ""),
                          experience=request.form.get("experience", ""), job_text=request.form.get("job_text", ""))
    except ValueError:
        abort(400, description="Уточните профессию или отрасль")
    if filters.experience and filters.experience not in EXPERIENCE:
        abort(400, description="Неизвестный опыт работы")
    owner = session.setdefault("navigator_owner", token_urlsafe(24))
    previous = recommendations.lookup(owner, request.form.get("snapshot", ""))
    extended = request.form.get("more") == "1"
    if extended and (not previous or filters != previous.filters):
        return jsonify(message="Срок хранения поиска истёк. Запустите подбор заново."), 409
    pages = {}
    if extended:
        with previous.lock:
            pages = previous.pages.copy()
        results = compare_cities(filters, references()["cities"], pages=pages, extended=True)
    elif previous and filters == previous.filters:
        results = previous.results
    elif previous and previous.alternative is not None and filters == replace(previous.filters, sector=""):
        results = previous.alternative
    else:
        if request.form.get("track_pages") == "1":
            results = compare_cities(filters, references()["cities"], pages=pages)
        else:
            results = compare_cities(filters, references()["cities"])
    details = render_template("live_navigator.html", keyword=filters.label, by_title=bool(filters.job_text), results=results,
                              hh_limit=HH_PAGES * PAGE_SIZE, sj_limit=SUPERJOB_PAGES * PAGE_SIZE,
                              min_salaries=MIN_SALARIES)
    token = (request.form["snapshot"] if previous and filters == previous.filters and not extended
             else recommendations.remember(owner, recommendations.SearchSnapshot(filters, results, pages=pages)))
    markets = [city.market or city for city in results]
    missing = [c.city for c in markets if not c.count and c.hh_complete and c.sj_received and not c.sj_note and not c.unchecked]
    uncertain = [c.city for c in markets if not c.count and c.city not in missing]
    coverage = []
    if missing:
        coverage.append("По выбранным фильтрам объявлений нет · " + ", ".join(missing))
    if uncertain:
        coverage.append("Полноту выдачи проверить не удалось · " + ", ".join(uncertain))
    notes = list(dict.fromkeys(c.sj_note for c in markets if c.sj_note and c.sj_note != SJ_TIME_LIMIT_NOTE))
    if any(c.sj_note for c in markets):
        coverage.append(f"SuperJob · ответ получен для {sum(c.sj_received for c in markets)} из {len(markets)} городов. "
                        f"Добавлено после сверки — {sum(c.extra for c in markets)}. " + " ".join(notes))
    can_continue = any(HH_TIME_LIMIT_NOTE in c.hh_note or c.sj_note == SJ_TIME_LIMIT_NOTE
                       or "не удалось связаться" in c.hh_note.lower()
                       or "не отвечает" in c.sj_note for c in markets)
    return jsonify(rows=rating_rows(results), can_continue=can_continue, coverage=coverage, details=details, snapshot=token,
                   unavailable=bool(results) and all(city.hh_total is None and not city.sj_received for city in results),
                   limited=any(not city.hh_complete or city.sj_note or city.unchecked for city in results))


@bp.post("/navigator/recommendations")
@browsing_allowed
def recommend_search():
    snapshot = recommendations.lookup(session.get("navigator_owner"), request.form.get("snapshot", ""))
    if snapshot is None:
        return jsonify(items=[]), 404
    salary = request.form.get("salary", type=int)
    tolerance = request.form.get("tolerance", type=int)
    if salary is None or not 0 <= salary <= 10**9 or tolerance not in recommendations.TOLERANCES:
        abort(400, description="Проверьте зарплату и допуск")
    items = recommendations.salary_options(snapshot.results, salary, tolerance)
    if request.form.get("industry") == "1":
        broader = recommendations.industry_option(snapshot, salary, tolerance, compare_cities)
        items = recommendations.work_options(snapshot, salary, tolerance, preview_cities)
        if broader:
            items.append(broader)
    return jsonify(items=items)


@bp.get("/navigator/data")
@browsing_allowed
def navigator_data() -> Any:
    """Вернуть показатели городов при смене профессии или опыта."""
    category, _ = selection()
    return jsonify(rating_data(category, chosen_experience()))

@bp.get("/analysis")
@browsing_allowed
def analysis_page() -> str:
    """Самостоятельный раздел анализа рынка по городу или сфере."""
    if request.args.get("view") not in {"city", "profession"}:
        try:
            data = market.read(current_app.config["DATASET_DIR"])
        except FileNotFoundError:
            return redirect(url_for("showcase.analysis_page", view="city"))
        return render_template(
            "market.html",
            cities=sorted(data.city.unique()),
            choices={
                key: sorted(data[key].unique()) for key in ["field", "kind", "exp"]
            },
            formats=market.FORMATS,
        )
    category, _ = selection()
    if request.args.get("view") != "profession":
        category = ""
    return render_template(
        "navigator.html",
        data=rating_data(category),
        profiles=city_profiles(),
        category=category,
        experience="",
        experience_options=EXPERIENCE,
        refs=references(),
        analysis=True,
    )


@bp.get("/analysis/data")
@browsing_allowed
def archive_stats():
    data = market.read(current_app.config["DATASET_DIR"])
    cities = list(dict.fromkeys(request.args.getlist("city"))) or sorted(
        data.city.unique()
    )
    if not set(cities) <= set(data.city) or len(request.args.get("q", "")) > 80:
        abort(400)
    if request.args.get("fmt") and request.args["fmt"] not in market.FORMATS:
        abort(400)
    return jsonify(
        market.summarize(market.select(data, request.args.to_dict()), cities)
    )


@bp.post("/analysis/current")
@browsing_allowed
def current_stats():
    snapshot = recommendations.lookup(
        session.get("navigator_owner"), request.form.get("snapshot", "")
    )
    if not snapshot:
        return jsonify(
            message="Срок хранения подбора истёк. Запустите поиск ещё раз."
        ), 410
    response = jsonify(market.current(snapshot))
    response.headers["Cache-Control"] = "no-store"
    return response
