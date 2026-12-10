"""Главная страница с картой и раздел «Подбор города»."""
from typing import Any
from flask import Blueprint, render_template, request, jsonify, abort, redirect, url_for
from .auth_api import browsing_allowed
from .pages_api import selection, map_points
from ..live_data import experience_options
from ..services import references
from ..showcase import showcase_data, rating_data, city_profiles, city_notes, cached_summary, money, plural, source_comparison, EXPERIENCE

bp = Blueprint("showcase", __name__)

def chosen_experience() -> str:
    """Прочитать и проверить выбранный опыт работы."""
    experience = request.args.get("experience", "")
    if experience and experience not in experience_options():
        abort(400, description="Неизвестный опыт работы")
    return experience

@bp.get("/")
@bp.get("/panorama")
@browsing_allowed
def panorama() -> str:
    """Показать главную страницу: карту с карточками городов и яркие факты."""
    category, _ = selection()
    refs = references()
    notes = city_notes()
    rows = cached_summary(category)
    salary = {r["city"]: r["salary"] for r in rows}
    map_rows = {r["city"]: r for r in rows}
    points = []
    for point in map_points(rows, refs["cities"], category):
        value = salary.get(point["city"])
        points.append({**point, **notes.get(point["city"], {"badge": "", "famous": [], "paid": []}),
            "vacancies": plural(point["count"], "вакансия", "вакансии", "вакансий"),
            "salary": round(value) if value is not None else None, "salary_known": map_rows.get(point["city"], {}).get("salary_known", 0),
            "typical": money(value) if value else ""})
    return render_template("showcase.html", category=category, refs=refs, points=points, **showcase_data(category))

@bp.get("/navigator")
@browsing_allowed
def navigator_page() -> str:
    """Показать подбор города: режимы соискателя и бизнеса, анализ рынка и сравнение."""
    if request.args.get("mode") == "overview":
        return redirect(url_for("showcase.analysis_page", **request.args.to_dict()))
    category, _ = selection()
    experience = chosen_experience()
    return render_template("navigator.html", data=rating_data(category, experience), profiles=city_profiles(),
        category=category, experience=experience, experience_options=experience_options(), refs=references(), analysis=False)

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
    category, _ = selection()
    if request.args.get("view") != "profession":
        category = ""
    return render_template("navigator.html", data=rating_data(category), profiles=city_profiles(),
        category=category, experience="", experience_options=experience_options(), refs=references(), analysis=True)

@bp.get("/analysis/source-comparison")
@browsing_allowed
def analysis_source_comparison() -> Any:
    """Профиль выбранного города в архиве и текущих объявлениях."""
    city = request.args.get("city", "").strip()
    return jsonify(source_comparison(city))
