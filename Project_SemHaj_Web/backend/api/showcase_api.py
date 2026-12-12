"""Главная страница с картой и раздел «Подбор города»."""
from typing import Any
from flask import Blueprint, render_template, request, jsonify, abort, redirect, url_for
from .auth_api import browsing_allowed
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
    category, _ = selection()
    refs = references()
    notes = city_notes()
    rows = cached_summary(category)
    salary = {r["city"]: r["salary"] for r in rows}
    points = []
    for point in map_points(rows, refs["cities"], category):
        value = salary.get(point["city"])
        points.append({**point, **notes.get(point["city"], {"badge": "", "famous": [], "paid": []}),
            "vacancies": plural(point["count"], "вакансия", "вакансии", "вакансий"),
            "typical": money(value) if value else ""})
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
    return render_template("navigator.html", data=rating_data(category, experience), profiles=city_profiles(),
        category=category, experience=experience, experience_options=EXPERIENCE, refs=references(), analysis=False)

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
        category=category, experience="", experience_options=EXPERIENCE, refs=references(), analysis=True)
