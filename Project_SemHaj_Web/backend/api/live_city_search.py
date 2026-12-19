"""Сравнение городов по свежим объявлениям hh.ru и SuperJob."""

import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import datetime
from difflib import SequenceMatcher
from functools import lru_cache
from statistics import median
from urllib.error import URLError

from .. import hh_client
from ..preferences import Preferences, skill_match, matches_conditions, condition_text
from ..directions import Filters, jobs, sectors, INDUSTRIES, SECTOR_NAMES, job_phrases
from ..rotation_salary import rotation_monthly_salary
from ..showcase import EXPERIENCE
from . import superjob_api

PAGE_SIZE = 100
HH_PAGES = hh_client.MAX_RESULTS // PAGE_SIZE
SUPERJOB_PAGES = superjob_api.MAX_RESULTS // PAGE_SIZE
MIN_SALARIES = 5
ROTATION_DETAIL_LIMIT = 4
HH_EXPERIENCE = dict(zip(EXPERIENCE, ("noExperience", "between1And3", "between3And6", "moreThan6")))
SJ_EXPERIENCE = dict(zip(EXPERIENCE, (1, 2, 3, 4)))
LEGAL_FORMS = {"ооо", "оао", "зао", "пао", "ао", "ип", "нко"}


@lru_cache(maxsize=16384)
def words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.casefold().replace("ё", "е"))


@lru_cache(maxsize=8192)
def employer_key(text: str) -> str:
    return " ".join(word for word in words(text) if word not in LEGAL_FORMS)


@dataclass(frozen=True)
class Vacancy:
    source: str
    title: str
    employer: str
    city: str
    link: str | None
    salary_label: str
    monthly_net: float | None = None
    remote: bool | None = None
    identifier: str = ""
    salary_details: str = ""
    salary_estimated: bool = False
    terms: str = ""
    only_remote: bool = False
    attributes: tuple = ()
    monthly_gross: float | None = None
    evidence: str = ""


@dataclass
class CityResult:
    city: str
    vacancies: list[Vacancy]
    hh_count: int = 0
    hh_total: int | None = None
    hh_complete: bool = False
    extra: int = 0
    duplicates: int = 0
    unchecked: int = 0
    salary: int | None = None
    salary_count: int = 0
    received_at: datetime | None = None
    hh_note: str = ""
    sj_note: str = ""
    preferences: Preferences = Preferences()
    skill_sample: int = 0
    skill_hits: int = 0
    remote_only: int = 0
    market: "CityResult | None" = None
    fit_rate: float | None = None
    sj_received: bool = False

    @property
    def count(self) -> int:
        return self.hh_count + self.extra


def same_opening(first: Vacancy, second: Vacancy) -> bool:
    if words(first.city) != words(second.city):
        return False
    first_employer, second_employer = employer_key(first.employer), employer_key(second.employer)
    if not first_employer or not second_employer:
        return False
    first_title = set(words(first.title)) - {"по", "и", "в", "на", "для"}
    second_title = set(words(second.title)) - {"по", "и", "в", "на", "для"}
    if not first_title or not second_title:
        return False
    employer_matches = first_employer.replace(" ", "") == second_employer.replace(" ", "")
    overlap = len(first_title & second_title) / len(first_title | second_title)
    if not employer_matches:
        return overlap >= .8 and min(len(first_employer), len(second_employer)) >= 5 and (
            first_employer in second_employer or second_employer in first_employer
            or SequenceMatcher(None, first_employer, second_employer).ratio() >= .85
        )
    shorter, longer = sorted((first_title, second_title), key=len)
    return overlap >= .6 or shorter <= longer or SequenceMatcher(
        None, " ".join(sorted(first_title)), " ".join(sorted(second_title))
    ).ratio() >= .85


def monthly_salary(item: dict, *, gross=False) -> float | None:
    salary = item.get("salary_range") or {}
    if (salary.get("currency") not in {"RUR", "RUB"} or salary.get("gross") is not gross
            or (salary.get("mode") or {}).get("id") != "MONTH"):
        return None
    amounts = [value for value in (salary.get("from"), salary.get("to"))
               if isinstance(value, (int, float)) and value > 0]
    return sum(amounts) / len(amounts) if amounts else None


def rotation_candidate(item: dict) -> bool:
    salary = item.get("salary_range") or {}
    return ((salary.get("mode") or {}).get("id") == "FLY_IN_FLY_OUT"
            and salary.get("currency") in {"RUR", "RUB"} and salary.get("gross") is False
            and bool(salary.get("from") or salary.get("to")))


def work_format(item):
    formats = {f.get("id") for f in item.get("work_format") or []}
    if formats:
        return "REMOTE" in formats
    schedule = (item.get("schedule") or {}).get("id")
    return True if schedule == "remote" else None


def swimming_title(title: str) -> bool:
    tokens = set(words(title))
    return (not tokens.intersection({"помощник", "ассистент", "стажер"})
            and bool(tokens & {"тренер", "инструктор", "преподаватель"})
            and any(word.startswith("плаван") for word in tokens))


def aircraft_designer_title(title: str) -> bool:
    tokens = set(words(title))
    if tokens & {"помощник", "ассистент", "стажер"}:
        return False
    return "авиаконструктор" in tokens or (
        "конструктор" in tokens and any(word.startswith(
            ("авиа", "самолет", "вертолет", "летательн")
        ) for word in tokens)
    )


TITLE_MATCHERS = {"swimming": swimming_title, "aircraft-designer": aircraft_designer_title}


def load_hh(filters: Filters, city: str, result: CityResult, *, preview=False, hiring_query=None) -> None:
    job = jobs.get(filters.job)
    sector = sectors.get(filters.sector)
    keyword = job.title if job else filters.job_text
    if filters.job_text:
        # Убираем синтаксис операторов, сохраняя технические названия вроде C++ и .NET.
        keyword = re.sub(r'[":!\\*~]', " ", keyword)
        keyword = " ".join(keyword.split())
        keyword = f'"{keyword}"'
    if hiring_query:
        keyword = hiring_query
    if filters.job == "swimming":
        # Работодатель может отнести инструктора по плаванию к роли «Другое».
        keyword = "(тренер OR инструктор OR преподаватель) AND плаванию"
    title_matcher = TITLE_MATCHERS.get(filters.job)
    roles = job.ids if job and not title_matcher else ()
    experience = HH_EXPERIENCE.get(filters.experience, "")
    seen = set()
    more = False
    rotation_details_left = ROTATION_DETAIL_LIMIT
    prefs = result.preferences = filters.preferences
    detail_budget = 8 if prefs.skills and not preview else 0
    # Для сочетания стажировок с другими типами нужны два независимых запроса.
    branches = list(prefs.queries())
    complete = True
    for conditions in branches:
        branch_ids = set()
        totals = set()
        branch_complete = False
        for page in range(1 if preview else HH_PAGES):
            try:
                items, total, more, timestamp = hh_client.vacancy_page(
                    keyword, city, page, page_size=PAGE_SIZE, title_only=True,
                    roles=roles, industries=sector.ids if sector else (), experience=experience,
                    **({"conditions": conditions} if conditions else {})
                )
            except hh_client.HeadHunterError as error:
                result.hh_note = str(error)
                break
            totals.add(total)
            result.hh_total = total
            result.received_at = min(result.received_at, timestamp) if result.received_at else timestamp
            for item in items:
                identifier = item.get("id")
                if identifier:
                    branch_ids.add(identifier)
                if not identifier or identifier in seen:
                    continue
                if not matches_conditions(item, conditions):
                    continue
                seen.add(identifier)
                if title_matcher and not title_matcher(item.get("name") or ""):
                    continue
                if roles and not any(str(role.get("id")) in roles for role in item.get("professional_roles") or []):
                    continue
                if experience and (item.get("experience") or {}).get("id") != experience:
                    continue
                row = hh_client.vacancy_row(item)
                if words(row["city"]) != words(city):
                    continue
                amount = monthly_salary(item)
                estimated = False
                detailed = None
                if rotation_candidate(item):
                    amount = rotation_monthly_salary(item)
                    if amount is None and rotation_details_left and not item.get("description"):
                        rotation_details_left -= 1
                        try:
                            detailed = hh_client.vacancy_details(str(identifier))
                        except hh_client.HeadHunterError:
                            rotation_details_left = 0
                        else:
                            original, updated = item["salary_range"], detailed.get("salary_range") or {}
                            if all(original.get(key) == updated.get(key) for key in ("from", "to", "currency", "gross")):
                                amount = rotation_monthly_salary(detailed)
                    estimated = amount is not None
                only_remote = {x.get("id") for x in item.get("work_format") or []} == {"REMOTE"}
                if only_remote:
                    result.remote_only += 1
                if prefs.skills:
                    if detailed is None and not item.get("key_skills") and detail_budget:
                        detail_budget -= 1
                        try:
                            detailed = hh_client.vacancy_details(str(identifier))
                        except hh_client.HeadHunterError:
                            detail_budget = 0
                    match = skill_match(detailed or item, prefs.skills)
                    if match is not None:
                        result.skill_sample += 1
                        result.skill_hits += int(match)
                snippet = item.get("snippet") or {}
                evidence = " ".join([snippet.get("requirement") or "", snippet.get("responsibility") or "",
                                     *(tag.get("name") or "" for tag in item.get("key_skills") or [])])
                result.vacancies.append(Vacancy(
                    "hh.ru", row["name"], (item.get("employer") or {}).get("name") or "",
                    row["city"], row["link"], row["salary"], amount, work_format(item), str(identifier),
                    row["salary_details"], estimated, condition_text(item), only_remote,
                    (tuple(x["id"] for x in item.get("work_format") or [] if x.get("id")),
                     (item.get("employment_form") or {}).get("id"), item.get("internship"),
                     tuple(x["id"] for x in item.get("working_hours") or [] if x.get("id"))),
                    monthly_gross=monthly_salary(item, gross=True), evidence=evidence,
                ))
            if not more:
                branch_complete = len(totals) == 1 and len(branch_ids) == total
                break
        complete &= branch_complete
        if result.hh_note:
            break
    result.hh_complete = complete
    if len(branches) > 1 and result.hh_total is not None:
        result.hh_total = len(seen)
    result.hh_count = len(result.vacancies)
    amounts = [vacancy.monthly_net for vacancy in result.vacancies if vacancy.monthly_net is not None]
    result.salary_count = len(amounts)
    if len(amounts) >= MIN_SALARIES:
        result.salary = round(median(amounts))
    if not result.hh_complete and not result.hh_note:
        result.hh_note = "Получена часть выдачи hh.ru."


@lru_cache(maxsize=512)
def sector_names(sector):
    """Сопоставляем названия отраслей, цифровые коды у площадок разные."""
    targets = sectors[sector].ids
    names = {employer_key(label) for key, label in INDUSTRIES.items()
             if key in targets or key.split(".")[0] in targets}
    names.add(employer_key(sectors[sector].label))
    names.update(employer_key(alias) for alias in SECTOR_NAMES.get(sector, "").split("|") if alias)
    return names


def confirmed_industry(item, sector):
    # catalogues описывает вакансию. Здесь принимаем только отрасль самого работодателя.
    if not sector:
        return True
    return any(employer_key(entry.get("title") or "") in sector_names(sector)
               for entry in (item.get("client") or {}).get("industry") or [] if isinstance(entry, dict))


def confirmed_job(item, job):
    if not job:
        return True
    title = set(words(item.get("profession") or ""))
    if title.intersection({"помощник", "ассистент"}) and job not in {"110", "15", "184"} and not any(
            words(jobs[job].label)[0] == token for token in ("ассистент", "помощник")):
        return False
    phrases = job_phrases(job)
    if job in TITLE_MATCHERS:
        return TITLE_MATCHERS[job](item.get("profession") or "")
    return any(set(words(phrase)) <= title for phrase in phrases if phrase)


def search_terms(filters):
    if not filters.job:
        return [filters.job_text]
    if filters.job in TITLE_MATCHERS:
        return ["плаванию" if filters.job == "swimming" else "конструктор"]
    primary = jobs[filters.job].label.split(", ")[0]
    terms = [primary]
    for phrase in job_phrases(filters.job):
        if not any(set(words(term)) <= set(words(phrase)) for term in terms):
            terms.append(phrase)
        if len(terms) == 3:
            break
    return terms


def sj_attributes(item):
    """Только явные условия. Полный день сам по себе не означает работу в офисе."""
    place = ((item.get("place_of_work") or {}).get("title") or "").strip().casefold()
    schedule = ((item.get("type_of_work") or {}).get("title") or "").strip().casefold()
    fmt = {"на территории работодателя": "ON_SITE", "на дому": "REMOTE",
           "разъездного характера": "FIELD_WORK"}.get(place)
    if "гибрид" in schedule:
        fmt = "HYBRID"
    elif "удал" in schedule or "удал" in place:
        fmt = "REMOTE"
    form = {"полный рабочий день": "FULL", "неполный рабочий день": "PART",
            "частичная занятость": "PART", "вахтовым методом": "FLY_IN_FLY_OUT",
            "вахта": "FLY_IN_FLY_OUT", "подработка": "PROJECT"}.get(schedule)
    return ((fmt,) if fmt else (), form, True if "стажиров" in schedule else None, ())


def add_superjob(filters: Filters, city: str, result: CityResult, configured: bool,
                 *, page_size=PAGE_SIZE, before_page=None, accept=None, terms=None) -> None:
    if not configured:
        result.sj_note = "Ключ SuperJob не настроен."
        return
    experience = SJ_EXPERIENCE.get(filters.experience, 0)
    seen = set()
    for keyword in terms or search_terms(filters):
        received_ids = set()
        for page in range(superjob_api.MAX_RESULTS // page_size):
            try:
                if before_page:
                    before_page()
                items, total, more = superjob_api.vacancy_page(
                    keyword, city, page, page_size=page_size, title_only=True, experience=experience
                )
            except (URLError, OSError, ValueError) as error:
                result.sj_note = superjob_api.superjob_error(error)
                return
            result.sj_received = True
            for item in items:
                identifier = item.get("id")
                if identifier:
                    received_ids.add(identifier)
                if not identifier or identifier in seen or item.get("is_closed"):
                    continue
                seen.add(identifier)
                town = (item.get("town") or {}).get("title") or ""
                if words(town) != words(city):
                    continue
                if (not confirmed_industry(item, filters.sector) or not confirmed_job(item, filters.job)
                        or (experience and (item.get("experience") or {}).get("id") != experience)):
                    result.unchecked += 1
                    continue
                row = Vacancy("SuperJob", item.get("profession") or "", item.get("firm_name") or (item.get("client") or {}).get("title") or "",
                              town, superjob_api.source_link(item), superjob_api.salary_label(item),
                              identifier=str(identifier), attributes=sj_attributes(item),
                              evidence=" ".join(str(item.get(k) or "") for k in ("work", "candidat", "professionalSkills")))
                if (not words(row.title) or not employer_key(row.employer)
                        or (accept is not None and not accept(row))):
                    result.unchecked += 1
                elif any(same_opening(row, existing) for existing in result.vacancies):
                    result.duplicates += 1
                else:
                    result.vacancies.append(row)
                    result.extra += 1
            if not more:
                if total > superjob_api.MAX_RESULTS:
                    result.sj_note = "Получена часть выдачи SuperJob: проверено до 500 объявлений на запрос."
                elif page_size != PAGE_SIZE and len(received_ids) < total:
                    result.sj_note = "SuperJob вернул только часть объявлений."
                break
        else:
            result.sj_note = "Проверена часть выдачи SuperJob."


def compare_city(filters: Filters, city: str, use_superjob: bool) -> CityResult:
    result = CityResult(city, [])
    load_hh(filters, city, result)
    add_superjob(filters, city, result, use_superjob)
    return result


def preview_cities(filters, cities):
    def check(city):
        result = CityResult(city, [])
        load_hh(filters, city, result, preview=True)
        return result
    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(check, cities))


def market_and_matches(filters, city, use_superjob):
    """Сохраняем точную выдачу для рекомендаций и общую для рейтинга."""
    p = filters.preferences
    if not (p.formats or p.employment or p.hours or p.education):
        return compare_city(filters, city, use_superjob)
    market = CityResult(city, [])
    load_hh(replace(filters, preferences=Preferences(skills=p.skills)), city, market)
    market.preferences = p
    # Сверяем с полной выдачей по условиям: в кратких карточках часть полей пуста.
    exact = CityResult(city, [])
    if market.hh_count:
        load_hh(replace(filters, preferences=replace(p, skills=())), city, exact)
    add_superjob(filters, city, market, use_superjob)
    confirmed = {(v.source, v.identifier) for v in exact.vacancies}
    selected, others, ratios = [], [], []
    hours = set(next(p.queries()).get("working_hours", ()))
    unknown = 0
    # Не подмешиваем в общий знаменатель объявления из целевой выдачи:
    # при лимите страниц это искусственно повышало долю совпадений.
    for v in market.vacancies:
        verified = (v.source, v.identifier) in confirmed
        formats, form, internship, durations = v.attributes
        checks = []
        if p.formats:
            checks.append(bool(set(formats).intersection(p.formats)) if formats else None)
        if p.employment:
            options = []
            if "internship" in p.employment:
                options.append(internship)
            if set(p.employment) - {"internship"}:
                options.append(("PROJECT" if form == "SIDE_JOB" else form) in p.employment if form else None)
            checks.append(True if any(options) else None if None in options else False)
        if hours:
            checks.append(bool(hours.intersection(durations)) if durations else None)
        if verified:
            checks = [True] * len(checks)
        if p.education and False not in checks:
            checks.append(True if verified else False if v.source == "hh.ru" and exact.hh_complete else None)
        scored = [c for c in checks if c is not None]
        if scored:
            ratios.append(sum(scored) / len(scored))
        if all(checks) or verified:
            selected.append(v)
        else:
            others.append(v)
            if False not in checks:
                unknown += 1
    market.vacancies = selected + others
    market.fit_rate = sum(ratios) / len(ratios) if ratios else None
    if unknown:
        market.hh_complete = False
        market.hh_note += f" Не все условия удалось проверить у {unknown} объявлений."
    if market.hh_count and (exact.hh_total is None or (p.education and not exact.hh_complete)):
        market.hh_complete = False
        market.hh_note += " Часть условий hh.ru не удалось подтвердить."
    hh_selected = sum(v.source == "hh.ru" for v in selected)
    return replace(market, vacancies=selected, hh_count=hh_selected,
                   extra=len(selected) - hh_selected, market=market)


def compare_cities(filters: Filters, cities: list[str]) -> list[CityResult]:
    use_superjob = bool(superjob_api.secret_key())
    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(lambda city: market_and_matches(filters, city, use_superjob), cities))
    return sorted(results, key=lambda city: (not (city.market or city).count, -city.count, city.city))


def rating_rows(results: list[CityResult]) -> list[dict]:
    """Тот же формат, что у rating_data. Неизвестные значения остаются пустыми."""
    rows = []
    for index, matches in enumerate(results):
        result = matches.market or matches
        if not result.count:
            continue
        salaries = [v.monthly_net for v in result.vacancies if v.monthly_net is not None]
        remote = [v.remote for v in result.vacancies if v.remote is not None]
        rows.append({
            "city": result.city, "count": result.count, "salary": result.salary,
            "salary_count": result.salary_count,
            "preference_count": matches.count if matches.market else None,
            "preference_rate": result.fit_rate,
            "preferred_pay": [v.monthly_net for v in matches.vacancies if v.monthly_net is not None]
                             if matches.market else [],
            "distribution": salaries if len(salaries) >= MIN_SALARIES else [],
            "competition": None, "week": None,
            "remote": round(100 * sum(remote) / len(remote), 1) if remote else None,
            "partial": not result.hh_complete or bool(result.sj_note),
            "partial_reason": " ".join(note.strip() for note in (result.hh_note, result.sj_note) if note),
            "anchor": index,
            **({"format_filtered": bool(result.preferences.formats),
                "remote_only": result.remote_only,
                "remote_search": result.preferences.formats == ("REMOTE",),
                "exclude_remote": result.remote_only if "REMOTE" in result.preferences.formats
                and len(result.preferences.formats) > 1 else 0, "skill_sample": result.skill_sample,
                "skills_requested": bool(result.preferences.skills),
                "skill_percent": round(100 * result.skill_hits / result.skill_sample)
                if result.skill_sample >= 5 else None} if result.preferences != Preferences() else {}),
        })
    return rows
