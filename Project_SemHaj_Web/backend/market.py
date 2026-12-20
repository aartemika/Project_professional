"""Агрегаты для карты и исследования. Архив и поиск никогда не объединяются."""

from datetime import datetime
from functools import lru_cache
from pathlib import Path

import pandas as pd

from . import preferences as prefs

AREAS = {
    1: "Москва",
    2: "Санкт-Петербург",
    3: "Екатеринбург",
    4: "Новосибирск",
    22: "Владивосток",
    53: "Краснодар",
    66: "Нижний Новгород",
    76: "Ростов-на-Дону",
    88: "Казань",
}
FORMATS = {
    "REMOTE": "Удалённо",
    "ON_SITE": "На месте",
    "HYBRID": "Гибрид",
    "FIELD_WORK": "Разъездная работа",
}
MIN_PAY = 5
FILE = "hh_vacancies_2026_07.csv"


def prepare(raw: pd.DataFrame) -> pd.DataFrame:
    raw = raw.dropna(subset=["vacancy_id", "area_name", "snapshot_date"]).copy()
    # Не приписываем центру города пригороды и объявления из чужой выдачи.
    raw = raw.loc[raw.area_name.eq(raw.collected_area_id.map(AREAS))]
    raw = raw.sort_values("snapshot_date").drop_duplicates("vacancy_id", keep="last")
    amounts = raw[["salary_from", "salary_to"]].apply(pd.to_numeric, errors="coerce")
    valid = (
        raw.salary_mode.eq("MONTH")
        & raw.gross.eq(False)
        & raw.currency.isin(["RUR", "RUB"])
        & ~amounts.salary_from.gt(amounts.salary_to)
    )
    pay = (
        amounts.where((amounts > 0) & (amounts < float("inf")))
        .mean(axis=1)
        .where(valid)
    )
    return pd.DataFrame(
        {
            "city": raw.area_name,
            "title": raw.name.fillna("").str.lower().str.replace("ё", "е"),
            "field": raw.category.fillna("Без сферы"),
            "exp": raw.experience.fillna("Не указан"),
            "kind": raw.employment_form.fillna("Не указан"),
            "formats": raw.work_formats.fillna(""),
            "date": raw.snapshot_date,
            "pay": pay,
            "shown": raw.salary_shown.eq(True),
        }
    )


@lru_cache(maxsize=1)
def archive(path: Path, version: int) -> pd.DataFrame:
    columns = "vacancy_id area_name collected_area_id snapshot_date salary_from salary_to salary_mode gross currency name category experience employment_form work_formats salary_shown"
    return prepare(pd.read_csv(path, usecols=columns.split(), low_memory=False))


def read(folder: str) -> pd.DataFrame:
    path = Path(folder) / FILE
    return archive(path, path.stat().st_mtime_ns)


def select(data: pd.DataFrame, args: dict) -> pd.DataFrame:
    for key in ["field", "exp", "kind"]:
        if args.get(key):
            data = data[data[key] == args[key]]
    if args.get("fmt"):
        data = data[data.formats.str.contains(args["fmt"], regex=False)]
    for word in args.get("q", "").lower().replace("ё", "е").split():
        data = data[data.title.str.contains(word, regex=False)]
    return data


def stats(group: pd.DataFrame) -> dict:
    pay = group.pay.dropna()
    known = group[group.formats.ne("")]
    quant = (
        [round(v) for v in pay.quantile([0.25, 0.5, 0.75])]
        if len(pay) >= MIN_PAY
        else [None] * 3
    )
    return {
        "count": len(group),
        "n": len(pay),
        "low": quant[0],
        "median": quant[1],
        "high": quant[2],
        "known": len(known),
        "remote": int(known.formats.str.contains("REMOTE", regex=False).sum()),
        "shown": int(group.shown.sum()) if "shown" in group else None,
    }


def summarize(data: pd.DataFrame, cities: list[str], live: bool = False) -> dict:
    # База специализации не меняется при выборе столбцов сравнения.
    totals = data.field.value_counts() if not live else {}
    subset = data[data.city.isin(cities)]
    groups = {city: g for city, g in subset.groupby("city")}
    rows = []
    for city in cities:
        g = groups.get(city, data.iloc[:0])
        row = dict(city=city, **stats(g))
        row["dates"] = sorted(g.date.dropna().unique().tolist()) if len(g) else []
        row["fields"] = {}
        if not live:
            for field, num in g.field.value_counts().items():
                ratio = (
                    (num / len(g)) / (totals[field] / len(data))
                    if num >= 10 and len(g) >= 30
                    else None
                )
                row["fields"][field] = {
                    "num": int(num),
                    "ratio": round(ratio, 2) if ratio is not None else None,
                }
        rows.append(row)
    summary = stats(subset)
    pay = subset.pay.dropna()
    bins = [0, 50000, 75000, 100000, 125000, 150000, 200000, 300000, float("inf")]
    hist = (
        pd.cut(pay, bins, right=False).value_counts(sort=False).tolist()
        if len(pay) >= MIN_PAY
        else []
    )
    return {
        "rows": rows,
        "summary": summary,
        "hist": hist,
        "fields": subset.field.value_counts().head(8).index.tolist()
        if not live
        else [],
        "formats": [
            (label, int(subset.formats.str.contains(key, regex=False).sum()))
            for key, label in FORMATS.items()
        ],
        "experience": [(e, stats(g)) for e, g in subset.groupby("exp", sort=True)]
        if not live
        else [],
    }


def current(snapshot) -> dict:
    records = []
    filters = snapshot.filters
    conditions = getattr(filters, "preferences", prefs.Preferences())
    labels = [filters.label, getattr(filters, "experience", "")]
    labels.extend(prefs.FORMATS[f] for f in conditions.formats)
    labels.extend(prefs.EMPLOYMENT[f] for f in conditions.employment)
    labels.extend(conditions.hours)
    labels.append(prefs.EDUCATION.get(conditions.education, ""))
    skills = []
    sources = []
    for result in snapshot.results:
        city = result.market or result
        when = city.received_at.strftime("%d.%m.%Y %H:%M") if city.received_at else ""
        sources.append(
            {
                "city": city.city,
                "hh": city.hh_count if city.hh_total is not None else None,
                "sj": city.extra if city.sj_received else None,
                "when": when,
                "partial": not city.hh_complete or bool(city.sj_note or city.unchecked),
            }
        )
        if conditions.skills:
            hits = [v.skill_hit for v in result.vacancies if v.skill_hit is not None]
            skills.append(
                {
                    "city": city.city,
                    "checked": len(hits),
                    "hits": sum(hits),
                    "count": len(result.vacancies),
                }
            )
        for v in result.vacancies:
            records.append(
                {
                    "city": city.city,
                    "pay": v.monthly_net if v.source == "hh.ru" else None,
                    "formats": ",".join(v.attributes[0]) if v.attributes else "",
                    "date": None,
                }
            )
    data = pd.DataFrame(records, columns=["city", "pay", "formats", "date"])
    return dict(
        **summarize(data, list(dict.fromkeys(data.city)), True),
        sources=sources,
        checked=datetime.now().strftime("%d.%m.%Y %H:%M"),
        label=" · ".join(filter(None, labels)),
        skills=skills,
        requested=list(conditions.skills),
    )
