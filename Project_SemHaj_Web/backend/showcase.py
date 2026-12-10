"""Данные для главной витрины и подбора города: лидеры, рейтинг и профили городов."""
from functools import wraps
from typing import Callable, Any
import numpy as np
import pandas as pd
from .database.models import db, ImportLog, Vacancy
from .services import frame, summary, competition_rows

EXPERIENCE = ["Без опыта", "1-3 года", "3-6 лет", "Более 6 лет"]
MIN_RELIABLE = 30

_cache: dict = {}

def data_version() -> tuple:
    """Определить версию данных: последний импорт и число вакансий."""
    from .live_data import source, active_snapshot
    if source()=="superjob": return ("superjob",active_snapshot())
    return ("hh", db.session.scalar(db.select(db.func.max(ImportLog.id))), db.session.scalar(db.select(db.func.count(Vacancy.id))))

def cached(function: Callable) -> Callable:
    """Запомнить результат расчёта, пока данные не изменились, чтобы страницы открывались быстро."""
    @wraps(function)
    def wrapper(*args: Any) -> Any:
        """Вернуть сохранённый результат или рассчитать заново при новой версии данных."""
        version = data_version()
        key = (version[0], function.__name__, args)
        if key not in _cache or _cache[key][0] != version:
            _cache[key] = (version, function(*args))
        return _cache[key][1]
    return wrapper

def money(value: float) -> str:
    """Записать сумму по-русски: 120 000 ₽."""
    return f"{round(value):,}".replace(",", " ") + " ₽"

def plural(number: int, one: str, few: str, many: str) -> str:
    """Подобрать форму слова к числу: 1 вакансия, 2 вакансии, 5 вакансий."""
    tail = number % 100
    word = many if 11 <= tail <= 14 else one if tail % 10 == 1 else few if 2 <= tail % 10 <= 4 else many
    return f"{number:,}".replace(",", " ") + " " + word

def percent(value: float) -> str:
    """Записать долю в процентах: 4,5%."""
    return f"{value:.1f}".replace(".", ",") + "%"

@cached
def base_frame() -> pd.DataFrame:
    """Запомнить все вакансии, чтобы фильтры по профессии и опыту срабатывали сразу."""
    return frame()

@cached
def cached_summary(category: str = "") -> list[dict]:
    """Запомнить сводку по городам выбранной области."""
    return summary(category)

@cached
def rating_data(category: str = "", experience: str = "") -> list[dict]:
    """Собрать показатели городов для выбранной области и опыта."""
    population = base_frame()
    if experience:
        population = population[population.experience == experience]
    data = population[population.category == category] if category else population
    if data.empty:
        return []
    totals, total = population.groupby("city").size(), len(population)
    competition = {r["city"]: r for r in competition_rows(data)["rows"]}
    rows = []
    for city, group in data.groupby("city", sort=True):
        salary = group.salary.dropna()
        comp = competition.get(city)
        city_population = population[population.city == city]
        category_counts = city_population.category.value_counts()
        largest_count = int(category_counts.max())
        largest_categories = sorted(category_counts[category_counts == largest_count].index.tolist())
        example_counts = city_population[city_population.category.isin(largest_categories)].name.value_counts()
        examples = sorted(example_counts.items(), key=lambda item: (-item[1], item[0]))[:3]
        snapshot_dates = pd.to_datetime(group.snapshot_date, errors="coerce").dropna()
        row = {"city": city, "count": len(group), "remote": round(float(group.remote.mean()) * 100, 1),
            "no_experience_count": int(group.experience.eq("Без опыта").sum()),
            "no_experience_share": round(100 * float(group.experience.eq("Без опыта").mean()), 1),
            "overview": city_overview().get(city, {}),
            "largest_categories": largest_categories,
            "leading_examples": [str(name) for name, _ in examples],
            "largest_category_count": largest_count,
            "largest_category_share": round(100 * largest_count / len(city_population), 1),
            "snapshot_start": snapshot_dates.min().strftime("%d.%m.%Y") if len(snapshot_dates) else None,
            "snapshot_end": snapshot_dates.max().strftime("%d.%m.%Y") if len(snapshot_dates) else None,
            "salary": round(float(salary.median())) if len(salary) else None, "salary_count": len(salary),
            "distribution": [round(float(v)) for v in np.percentile(salary, range(101))] if len(salary) else [],
            "competition": comp["index"] if comp else None, "week": round(comp["rate"] * 7) if comp else None,
            "share": round(100 * len(group) / int(totals[city]), 2) if category else round(100 * len(group) / total, 2),
            "coefficient": round(len(group) / int(totals[city]) / (len(data) / total), 2) if category else None}
        rows.append(row)
    return rows

@cached
def city_overview() -> dict[str, dict]:
    """Сводка спроса, опыта и форматов по всем вакансиям каждого города."""
    result = {}
    for city, group in base_frame().groupby("city", sort=True):
        total = len(group)
        demand = []
        counts = group.category.value_counts()
        for category, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:5]:
            names = group[group.category == category].name.value_counts()
            examples = sorted(names.items(), key=lambda item: (-item[1], item[0]))[:3]
            demand.append({"category": str(category), "count": int(count),
                "share": round(100 * count / total, 1),
                "examples": [str(name) for name, _ in examples]})
        from .live_data import experience_options, source
        options = experience_options()
        experience = group.experience.fillna("").where(group.experience.isin(options), "Не указан")
        experience_counts = experience.value_counts()
        experience_rows = [{"label": label, "count": int(experience_counts.get(label, 0)),
            "share": round(100 * int(experience_counts.get(label, 0)) / total, 1)}
            for label in [*options, "Не указан"]]
        flags = group[["on_site", "hybrid", "remote"]].fillna(False).astype(bool)
        formats = [{"label": label, "count": int(flags[key].sum()),
            "share": round(100 * int(flags[key].sum()) / total, 1)}
            for key, label in [("on_site", "Офис / на месте"), ("hybrid", "Гибрид"), ("remote", "Удалённо")]]
        if source()=="superjob":
            formats=[r for r in formats if r["label"]!="Гибрид"]
            formats[1]["label"]="На дому / удалённо"
            field_count=int(group.field_work.sum()) if "field_work" in group else 0
            formats.append({"label":"Разъездная работа","count":field_count,"share":round(100*field_count/total,1)})
        unknown = int((~flags.any(axis=1)).sum()) if source()!="superjob" else int((~group.format_known).sum())
        if unknown:
            formats.append({"label": "Не указан", "count": unknown, "share": round(100 * unknown / total, 1)})
        result[city] = {"demand": demand, "experience": experience_rows,
            "formats": formats, "formats_overlap": bool(flags.sum(axis=1).gt(1).any())}
    return result


def leaders(rows: list[dict]) -> list[dict]:
    """Выбрать три города с самыми заметными показателями."""
    reliable = [r for r in rows if r["count"] >= MIN_RELIABLE]
    if not reliable:
        return []
    result = []
    active = max(reliable, key=lambda r: r["count"])
    result.append({"title": "Самый активный рынок", "city": active["city"], "value": plural(active["count"], "вакансия", "вакансии", "вакансий")})
    paid = [r for r in reliable if r["salary"]]
    if paid:
        best = max(paid, key=lambda r: r["salary"])
        result.append({"title": "Выше всего зарплаты", "city": best["city"], "value": "обычно " + money(best["salary"])})
    known = [r for r in reliable if r["week"] is not None]
    if known:
        calm = min(known, key=lambda r: r["week"])
        result.append({"title": "Меньше всего откликов", "city": calm["city"], "value": "≈ " + plural(calm["week"], "отклик", "отклика", "откликов") + " в неделю на вакансию"})
    return result

@cached
def city_profiles(min_count: int = 150, top: int = 3) -> dict[str, dict]:
    """Для каждого города найти, что он ищет чаще других и какие профессии оплачиваются лучше всего."""
    data = base_frame()
    total = len(data)
    by_category = data.category.value_counts()
    profiles = {}
    for city, group in data.groupby("city", sort=True):
        counts = group.category.value_counts()
        famous = []
        for category, count in counts.items():
            coefficient = float((count / len(group)) / (by_category[category] / total))
            if count >= min_count and coefficient >= 1.1 and category != "Другое":
                famous.append({"category": category, "coefficient": round(coefficient, 2), "share": percent(100 * count / len(group)),
                    "average": percent(100 * by_category[category] / total), "average_width": round(100 / coefficient)})
        famous.sort(key=lambda i: i["coefficient"], reverse=True)
        paid = []
        for category, part in group.groupby("category"):
            salary = part.salary.dropna()
            if len(salary) >= 100:
                paid.append({"category": category, "salary": round(float(salary.median()), -3), "top": round(float(salary.quantile(.9)), -3),
                    "mean_salary": round(float(salary.mean())), "salary_count": len(salary)})
        paid.sort(key=lambda i: i["salary"], reverse=True)
        highest_paid = sorted(paid, key=lambda item: (-item["mean_salary"], item["category"]))[:top]
        profiles[city] = {"famous": famous[:top], "paid": paid[:top], "highest_paid": highest_paid}
    return profiles

@cached
def city_notes() -> dict[str, dict]:
    """Составить для карточки города короткие факты без общих оценок."""
    rows = rating_data("")
    profiles = city_profiles()
    most = max(rows, key=lambda r: r["count"])["city"] if rows else None
    least = min(rows, key=lambda r: r["count"])["city"] if rows else None
    notes = {}
    for r in rows:
        p = profiles.get(r["city"], {"famous": [], "paid": []})
        badge = "Самый активный рынок" if r["city"] == most else "Самый спокойный рынок" if r["city"] == least else ""
        notes[r["city"]] = {"badge": badge, "famous": p["famous"][:2], "paid": [
            {"category": i["category"], "salary": money(i["salary"]), "top": money(i["top"])} for i in p["paid"][:2]]}
    return notes

@cached
def showcase_data(category: str = "") -> dict:
    """Собрать данные главной страницы."""
    rows = rating_data(category)
    profiles = city_profiles()
    cities = sorted(rating_data(""), key=lambda r: r["count"], reverse=True)
    return {"leaders": leaders(rows),
            "specialties": [{"city": r["city"], "items": profiles[r["city"]]["famous"]} for r in cities if r["city"] in profiles]}

def source_comparison(city: str = "") -> dict:
    """Собрать профиль города из архива HH и проверить его по снимку SuperJob."""
    from .database.models import City, Category, Vacancy
    from .live_data import live_frame, store

    query = db.select(City.name.label("city"), Category.name.label("category"), Vacancy.name,
        Vacancy.salary, Vacancy.responses, Vacancy.remote, Vacancy.publication_time, Vacancy.snapshot_date)
    query = query.join(Vacancy, Vacancy.city_id == City.id).join(Category, Vacancy.category_id == Category.id)
    historical = pd.read_sql(query, db.session.connection())
    current = live_frame()
    cities = sorted(set(historical.city.astype(str)) | (set(current.city.astype(str)) if not current.empty else set()))
    if not city or city not in cities:
        city = "Владивосток" if "Владивосток" in cities else (cities[0] if cities else "")

    hh_city = historical[historical.city == city] if city and not historical.empty else historical.iloc[0:0]
    sj_city = current[current.city == city] if city and not current.empty else current.iloc[0:0]
    hh_total = len(hh_city)
    hh_categories = historical.category.value_counts() if not historical.empty else pd.Series(dtype=int)
    hh_profile = []
    if hh_total:
        city_counts = hh_city.category.value_counts()
        for category_name, count in city_counts.items():
            overall_count = int(hh_categories.get(category_name, 0))
            coefficient = (count / hh_total) / (overall_count / len(historical)) if overall_count else 0
            if count < 30 or coefficient < 1.1 or category_name == "Другое":
                continue
            part = hh_city[hh_city.category == category_name]
            salaries = part.salary.dropna()
            roles = part.name.value_counts().head(2).index.astype(str).tolist()
            hh_profile.append({"category": str(category_name), "count": int(count),
                "share": round(100 * count / hh_total, 1), "coefficient": round(float(coefficient), 2),
                "salary": round(float(salaries.median())) if len(salaries) >= 30 else None,
                "competition": None, "responses_week": None, "roles": roles})
        hh_profile.sort(key=lambda item: (-item["coefficient"], -item["count"]))
        for item in hh_profile[:5]:
            try:
                result = competition_rows(historical[historical.category == item["category"]])
                competition = next((row for row in result["rows"] if row["city"] == city), None)
                if competition:
                    item["competition"] = competition["index"]
                    item["responses_week"] = round(competition["rate"] * 7)
            except (TypeError, ValueError, KeyError):
                pass
    hh_profile = hh_profile[:5]

    sj_total = len(sj_city)
    sj_profile = []
    if sj_total:
        for category_name, part in sj_city.groupby("category", sort=False):
            salaries = part.salary.dropna()
            experience = part.experience.replace("Не указан", "").value_counts()
            roles = part.name.value_counts().head(2).index.astype(str).tolist()
            sj_profile.append({"category": str(category_name), "count": len(part),
                "share": round(100 * len(part) / sj_total, 1),
                "salary": round(float(salaries.median())) if len(salaries) >= 5 else None,
                "experience": str(experience.index[0]) if len(experience) else "Не указан",
                "remote": round(100 * float(part.remote.mean()), 1), "roles": roles})
        sj_profile.sort(key=lambda item: (-item["count"], item["category"]))
    live_by_category = {item["category"]: item for item in sj_profile}
    matched = [item["category"] for item in hh_profile if item["category"] in live_by_category]
    state = store().status()
    if not hh_total:
        conclusion = "В архивной выборке нет данных по этому городу."
    elif state["active_snapshot"] is None:
        conclusion = "Снимок SuperJob ещё не загружен, поэтому проверить актуальные объявления пока нельзя."
    elif city not in state["cities"]:
        conclusion = "Этот город не вошёл в последний снимок SuperJob."
    elif not sj_total:
        conclusion = "В последнем снимке SuperJob нет вакансий по этому городу. Это не означает, что их нет на всей площадке."
    elif not hh_profile:
        conclusion = "Архив не выделяет выраженную специализацию по принятому порогу. Ниже показаны наиболее частые актуальные направления."
    elif matched:
        conclusion = "Актуальные объявления SuperJob содержат направления, выделенные архивом: " + ", ".join(matched[:3]) + "."
    else:
        conclusion = "В свежем снимке не нашлось точных совпадений с архивными специализациями. Проверьте различия в классификации и охвате площадок."

    snapshot_dates = pd.to_datetime(hh_city.snapshot_date, errors="coerce").dropna() if hh_total else pd.Series(dtype="datetime64[ns]")
    return {"city": city, "cities": cities, "hh_total": hh_total, "superjob_total": sj_total,
        "hh_city_salary": round(float(hh_city.salary.dropna().median())) if hh_total and hh_city.salary.notna().sum() >= 30 else None,
        "hh_first_date": snapshot_dates.min().strftime("%d.%m.%Y") if len(snapshot_dates) else None,
        "hh_last_date": snapshot_dates.max().strftime("%d.%m.%Y") if len(snapshot_dates) else None,
        "superjob_updated_at": state["updated_at"], "superjob_available": state["active_snapshot"] is not None,
        "superjob_city_available": city in state["cities"],
        "hh_profile": hh_profile, "superjob_profile": sj_profile[:5],
        "superjob_by_category": live_by_category, "conclusion": conclusion}
