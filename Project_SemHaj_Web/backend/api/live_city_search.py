"""Сравнение городов по свежим объявлениям hh.ru и SuperJob."""

import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from difflib import SequenceMatcher
from functools import lru_cache
from statistics import median
from urllib.error import URLError

from .. import hh_client
from ..directions import Filters, jobs, sectors, INDUSTRIES, SECTOR_NAMES, JOB_NAMES
from ..rotation_salary import rotation_monthly_salary
from ..showcase import EXPERIENCE
from . import superjob_api

PAGE_SIZE = 100
HH_PAGES = 5
SUPERJOB_PAGES = 2
MIN_SALARIES = 5
ROTATION_DETAIL_LIMIT = 4
HH_EXPERIENCE = dict(zip(EXPERIENCE, ("noExperience", "between1And3", "between3And6", "moreThan6")))
SJ_EXPERIENCE = dict(zip(EXPERIENCE, (1, 2, 3, 4)))
LEGAL_FORMS = {"ооо", "оао", "зао", "пао", "ао", "ип", "нко"}


def words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.casefold().replace("ё", "е"))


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
    similar_employers = min(len(first_employer), len(second_employer)) >= 5 and (
        SequenceMatcher(None, first_employer, second_employer).ratio() >= .85
        or first_employer in second_employer or second_employer in first_employer
    )
    overlap = len(first_title & second_title) / len(first_title | second_title)
    shorter, longer = sorted((first_title, second_title), key=len)
    titles_match = overlap >= .6 or shorter <= longer or SequenceMatcher(
        None, " ".join(sorted(first_title)), " ".join(sorted(second_title))
    ).ratio() >= .85
    return (employer_matches and titles_match) or (similar_employers and overlap >= .8)


def monthly_salary(item: dict) -> float | None:
    salary = item.get("salary_range") or {}
    if (salary.get("currency") not in {"RUR", "RUB"} or salary.get("gross") is not False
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


def load_hh(filters: Filters, city: str, result: CityResult) -> None:
    job = jobs.get(filters.job)
    sector = sectors.get(filters.sector)
    keyword = job.title if job else filters.job_text
    if filters.job_text:
        # Убираем синтаксис операторов, сохраняя технические названия вроде C++ и .NET.
        keyword = re.sub(r'[":!\\*~]', " ", keyword)
        keyword = " ".join(keyword.split())
        keyword = f'"{keyword}"'
    if filters.job == "swimming":
        # Работодатель может отнести инструктора по плаванию к роли «Другое».
        keyword = "(тренер OR инструктор OR преподаватель) AND плаванию"
    title_matcher = TITLE_MATCHERS.get(filters.job)
    roles = job.ids if job and not title_matcher else ()
    experience = HH_EXPERIENCE.get(filters.experience, "")
    seen = set()
    more = False
    totals = set()
    rotation_details_left = ROTATION_DETAIL_LIMIT
    for page in range(HH_PAGES):
        try:
            items, total, more, timestamp = hh_client.vacancy_page(
                keyword, city, page, page_size=PAGE_SIZE, title_only=True,
                roles=roles, industries=sector.ids if sector else (), experience=experience
            )
        except hh_client.HeadHunterError as error:
            result.hh_note = str(error)
            break
        totals.add(total)
        result.hh_total = total
        result.received_at = min(result.received_at, timestamp) if result.received_at else timestamp
        for item in items:
            identifier = item.get("id")
            if not identifier or identifier in seen:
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
            result.vacancies.append(Vacancy(
                "hh.ru", row["name"], (item.get("employer") or {}).get("name") or "",
                row["city"], row["link"], row["salary"], amount, work_format(item), str(identifier),
                row["salary_details"], estimated,
            ))
        if not more:
            result.hh_complete = len(totals) == 1 and len(seen) == total
            break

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
    if title.intersection({"помощник", "ассистент"}) and job not in {"110", "15", "184"}:
        return False
    phrases = jobs[job].label.split(", ") + JOB_NAMES.get(job, "").split("|")
    if job in TITLE_MATCHERS:
        return TITLE_MATCHERS[job](item.get("profession") or "")
    return any(set(words(phrase)) <= title for phrase in phrases if phrase)


def add_superjob(filters: Filters, city: str, result: CityResult, configured: bool) -> None:
    if not configured:
        result.sj_note = "Ключ SuperJob не настроен."
        return
    if result.hh_total is None:
        return
    if not result.hh_complete:
        result.sj_note = "Для сверки добавлений нужна полная выдача hh.ru."
        return

    keyword = jobs[filters.job].label.split(", ")[0] if filters.job else filters.job_text
    if filters.job == "swimming":
        keyword = "плаванию"
    if filters.job == "aircraft-designer":
        keyword = "конструктор"
    experience = SJ_EXPERIENCE.get(filters.experience, 0)
    seen = set()
    # При отсутствии имени работодателя в hh.ru сверка всех дополнений невозможна.
    missing_hh_details = any(
        not employer_key(row.employer) or row.title == "Вакансия без названия" for row in result.vacancies
    )
    for page in range(SUPERJOB_PAGES):
        try:
            items, _, more = superjob_api.vacancy_page(
                keyword, city, page, page_size=PAGE_SIZE, title_only=True, experience=experience
            )
        except (URLError, OSError, ValueError) as error:
            result.sj_note = superjob_api.superjob_error(error)
            return
        for item in items:
            identifier = item.get("id")
            if not identifier or identifier in seen:
                continue
            seen.add(identifier)
            town = (item.get("town") or {}).get("title") or ""
            if words(town) != words(city):
                continue
            if (not confirmed_industry(item, filters.sector) or not confirmed_job(item, filters.job)
                    or (experience and (item.get("experience") or {}).get("id") != experience)):
                result.unchecked += 1
                continue
            row = Vacancy("SuperJob", item.get("profession") or "", item.get("firm_name") or "",
                          town, superjob_api.source_link(item), superjob_api.salary_label(item), identifier=str(identifier))
            if missing_hh_details or not words(row.title) or not employer_key(row.employer):
                result.unchecked += 1
            elif any(same_opening(row, existing) for existing in result.vacancies):
                result.duplicates += 1
            else:
                result.vacancies.append(row)
                result.extra += 1
        if not more:
            return
    result.sj_note = "Проверена часть выдачи SuperJob."


def compare_city(filters: Filters, city: str, use_superjob: bool) -> CityResult:
    result = CityResult(city, [])
    load_hh(filters, city, result)
    add_superjob(filters, city, result, use_superjob)
    return result


def compare_cities(filters: Filters, cities: list[str]) -> list[CityResult]:
    use_superjob = bool(superjob_api.secret_key())
    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(lambda city: compare_city(filters, city, use_superjob), cities))
    return sorted(results, key=lambda city: (city.hh_total is None, -city.count, city.city))


def rating_rows(results: list[CityResult]) -> list[dict]:
    """Тот же формат, что у rating_data. Неизвестные значения остаются пустыми."""
    rows = []
    for index, result in enumerate(results):
        if not result.count:
            continue
        salaries = [v.monthly_net for v in result.vacancies if v.monthly_net is not None]
        remote = [v.remote for v in result.vacancies if v.remote is not None]
        rows.append({
            "city": result.city, "count": result.count, "salary": result.salary,
            "salary_count": result.salary_count,
            "distribution": salaries if len(salaries) >= MIN_SALARIES else [],
            "competition": None, "week": None,
            "remote": round(100 * sum(remote) / len(remote), 1) if remote else None,
            "partial": not result.hh_complete, "anchor": index,
        })
    return rows
