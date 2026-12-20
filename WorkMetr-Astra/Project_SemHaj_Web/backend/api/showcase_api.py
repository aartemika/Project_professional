"""Главная страница с картой и раздел «Подбор города»."""

from dataclasses import replace
from secrets import token_urlsafe
from typing import Any

from flask import (
    Blueprint,
    abort,
    current_app,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from .. import market
from .. import preferences as prefs
from ..charts import COORDINATES
from ..directions import MAX_DIRECTION_LENGTH, Filters, jobs, sectors
from ..recognition import recognize
from ..services import references
from ..showcase import EXPERIENCE, cached_summary, city_profiles, rating_data
from . import hiring
from . import search_recommendations as recommendations
from .auth_api import browsing_allowed
from .live_city_search import (
    HH_PAGES,
    HH_TIME_LIMIT_NOTE,
    MIN_SALARIES,
    PAGE_SIZE,
    SJ_TIME_LIMIT_NOTE,
    SUPERJOB_PAGES,
    compare_cities,
    preview_cities,
    rating_rows,
)
from .pages_api import map_points, selection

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
    cities = references()["cities"]
    try:
        table = market.read(current_app.config["DATASET_DIR"])
    except FileNotFoundError:
        # Минимальная установка без расширенной выгрузки.
        points = map_points(cached_summary(""), cities, "")
        return render_template(
            "showcase.html", points=points, specialties=[], fallback=True
        )
    data = market.summarize(table, sorted(table.city.unique()))

    coordinates = {
        name: {"lon": xy[0], "lat": xy[1]} for name, xy in COORDINATES.items()
    }
    points = []
    for row in data["rows"]:
        if row["city"] not in coordinates or not row["count"]:
            continue
        fields = sorted(
            [
                (name, v)
                for name, v in row.pop("fields").items()
                if v["ratio"] and v["ratio"] > 1 and v["num"] >= 30
            ],
            key=lambda item: item[1]["ratio"],
            reverse=True,
        )
        points.append({**coordinates[row["city"]], **row, "top": fields[:2]})
    return render_template(
        "showcase.html", points=sorted(points, key=lambda p: -p["count"])
    )


@bp.get("/navigator")
@browsing_allowed
def navigator_page() -> str:
    """Показать подбор города: режимы соискателя и бизнеса, анализ рынка и сравнение."""
    if request.args.get("mode") == "overview":
        return redirect(url_for("showcase.analysis_page", **request.args.to_dict()))
    category, _ = selection()
    experience = chosen_experience()
    business = request.args.get("mode") == "business"
    choices = {
        "job": {key: item.label for key, item in jobs.items()},
        "sector": {key: item.label for key, item in sectors.items()},
    }
    return render_template(
        "navigator.html",
        data=rating_data(category, experience if business else ""),
        profiles=city_profiles(),
        category=category,
        experience=experience,
        experience_options=EXPERIENCE,
        refs=references(),
        analysis=False,
        business=business,
        directions=choices,
        keyword=request.args.get("keyword", "")[:MAX_DIRECTION_LENGTH]
        if not business
        else "",
        prefs=prefs,
        direction_length=MAX_DIRECTION_LENGTH,
    )


@bp.get("/navigator/recognize")
@browsing_allowed
def parse_direction():
    try:
        query = request.args.get("q", "")
        if request.args.get("seeker") and len(query) <= MAX_DIRECTION_LENGTH:
            prefix, sep, suffix = query.rpartition(",")
            if sep and "/" in suffix and suffix.count("/") <= 3:
                choices = [
                    recognize(prefix + ", " + term.strip())
                    for term in suffix.split("/")
                ]
                if all(
                    c.get("sector") and (c.get("job") or c.get("job_text"))
                    for c in choices
                ):
                    return jsonify(
                        message="Какую отрасль учитывать?",
                        choices=list({c["sector"]: c for c in choices}.values()),
                    )
        return jsonify(recognize(query))
    except Exception:
        current_app.logger.exception("Ошибка разбора запроса подбора города")
        # Ручной поиск по названию доступен и без установленной модели.
        return jsonify(
            message="Распознавание недоступно. Задайте название и отрасль через плашки."
        ), 503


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
        filters = Filters(
            preferences=prefs.Preferences.parse(request.form),
            job=request.form.get("job", ""),
            sector=request.form.get("sector", ""),
            experience=request.form.get("experience", ""),
            job_text=request.form.get("job_text", ""),
        )
    except ValueError:
        abort(400, description="Уточните профессию или отрасль")
    if filters.experience and filters.experience not in EXPERIENCE:
        abort(400, description="Неизвестный опыт работы")
    owner = session.setdefault("navigator_owner", token_urlsafe(24))
    previous = recommendations.lookup(owner, request.form.get("snapshot", ""))
    extended = request.form.get("more") == "1"
    if extended and (not previous or filters != previous.filters):
        return jsonify(
            message="Срок хранения поиска истёк. Запустите подбор заново."
        ), 409
    pages = {}
    if extended:
        with previous.lock:
            pages = previous.pages.copy()
        results = compare_cities(
            filters, references()["cities"], pages=pages, extended=True
        )
    elif previous and filters == previous.filters:
        results = previous.results
    elif (
        previous
        and previous.alternative is not None
        and filters == replace(previous.filters, sector="")
    ):
        results = previous.alternative
    else:
        if request.form.get("track_pages") == "1":
            results = compare_cities(filters, references()["cities"], pages=pages)
        else:
            results = compare_cities(filters, references()["cities"])
    details = render_template(
        "live_navigator.html",
        keyword=filters.label,
        by_title=bool(filters.job_text),
        results=results,
        hh_limit=HH_PAGES * PAGE_SIZE,
        sj_limit=SUPERJOB_PAGES * PAGE_SIZE,
        min_salaries=MIN_SALARIES,
    )
    token = (
        request.form["snapshot"]
        if previous and filters == previous.filters and not extended
        else recommendations.remember(
            owner, recommendations.SearchSnapshot(filters, results, pages=pages)
        )
    )
    markets = [city.market or city for city in results]
    missing = [
        c.city
        for c in markets
        if not c.count
        and c.hh_complete
        and c.sj_received
        and not c.sj_note
        and not c.unchecked
    ]
    uncertain = [c.city for c in markets if not c.count and c.city not in missing]
    coverage = []
    if missing:
        coverage.append("По выбранным фильтрам объявлений нет · " + ", ".join(missing))
    if uncertain:
        coverage.append("Полноту выдачи проверить не удалось · " + ", ".join(uncertain))
    notes = list(
        dict.fromkeys(
            c.sj_note for c in markets if c.sj_note and c.sj_note != SJ_TIME_LIMIT_NOTE
        )
    )
    if any(c.sj_note for c in markets):
        coverage.append(
            f"SuperJob · ответ получен для {sum(c.sj_received for c in markets)} из {len(markets)} городов. "
            f"Добавлено после сверки — {sum(c.extra for c in markets)}. "
            + " ".join(notes)
        )
    can_continue = any(
        HH_TIME_LIMIT_NOTE in c.hh_note
        or c.sj_note == SJ_TIME_LIMIT_NOTE
        or "не удалось связаться" in c.hh_note.lower()
        or "не отвечает" in c.sj_note
        for c in markets
    )
    return jsonify(
        rows=rating_rows(results),
        can_continue=can_continue,
        coverage=coverage,
        details=details,
        snapshot=token,
        unavailable=bool(results)
        and all(city.hh_total is None and not city.sj_received for city in results),
        limited=any(
            not city.hh_complete or city.sj_note or city.unchecked for city in results
        ),
    )


@bp.post("/navigator/recommendations")
@browsing_allowed
def recommend_search():
    snapshot = recommendations.lookup(
        session.get("navigator_owner"), request.form.get("snapshot", "")
    )
    if snapshot is None:
        return jsonify(items=[]), 404
    salary = request.form.get("salary", type=int)
    tolerance = request.form.get("tolerance", type=int)
    if (
        salary is None
        or not 0 <= salary <= 10**9
        or tolerance not in recommendations.TOLERANCES
    ):
        abort(400, description="Проверьте зарплату и допуск")
    items = recommendations.salary_options(snapshot.results, salary, tolerance)
    if request.form.get("industry") == "1":
        broader = recommendations.industry_option(
            snapshot, salary, tolerance, compare_cities
        )
        items = recommendations.work_options(
            snapshot, salary, tolerance, preview_cities
        )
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
