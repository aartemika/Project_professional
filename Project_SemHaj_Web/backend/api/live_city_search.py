"""Сравнение городов по свежим объявлениям hh.ru и SuperJob."""

import re
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from threading import local
from time import monotonic, sleep
from collections import Counter, OrderedDict
from dataclasses import dataclass, replace
from datetime import datetime
from functools import lru_cache
from statistics import median
from urllib.error import URLError

from .. import hh_client
from ..preferences import Preferences, skill_match, matches_conditions, condition_text
from ..directions import Filters, jobs, sectors, INDUSTRIES, SECTOR_NAMES, job_phrases
from ..rotation_salary import rotation_monthly_salary
from ..showcase import EXPERIENCE
from . import superjob_api

# Клиент hh сериализует запросы. Одна очередь на источник даёт городам
# по очереди получать страницы. Просроченный ответ не меняет готовый рейтинг.
SEARCH_SECONDS = 24
MORE_SEARCH_SECONDS = 32
HH_TIME_LIMIT_NOTE = "Истекло время поиска. Показаны только полученные данные."
SJ_TIME_LIMIT_NOTE = "SuperJob · достигнут лимит времени поиска."
_budget = local()
_hh_pool = ThreadPoolExecutor(1)
_sj_pool = ThreadPoolExecutor(1)
_next_sj = 0.0
_sj_cache = OrderedDict()  # Только поля расчёта без контактов, доступ из одного потока.
_SJ_FIELDS = ("id", "profession", "firm_name", "town", "is_closed", "link", "experience",
              "payment_from", "payment_to", "currency", "place_of_work", "type_of_work", "address")


class SearchDeadline(TimeoutError):
    pass


def fetch_page(func, *args, **kwargs):
    deadline = getattr(_budget, "deadline", None)
    if deadline is None:
        return func(*args, **kwargs)
    sj = func is superjob_api.vacancy_page
    pages = getattr(_budget, "pages", None)
    is_page = sj or func is hh_client.vacancy_page
    key = (func, args, repr(kwargs))
    if is_page and pages is not None and key in pages:
        return pages[key]
    message = HH_TIME_LIMIT_NOTE
    if monotonic() >= deadline:
        if sj:
            raise SearchDeadline(message)
        raise hh_client.HeadHunterError(message)

    def call():
        global _next_sj
        if sj and key in _sj_cache:
            expires, cached = _sj_cache[key]
            if expires > monotonic():
                return cached
        if sj and _next_sj > monotonic():
            sleep(max(0, _next_sj - monotonic()))
        if monotonic() >= deadline:
            raise TimeoutError(message)
        if sj:
            _next_sj = monotonic() + 0.55
        if not sj:
            return func(*args, **kwargs)
        items, total, more = func(*args, **kwargs)
        rows = []
        for item in items:
            row = {k: item[k] for k in _SJ_FIELDS if k in item}
            client = item.get("client") or {}
            row["client"] = {k: client.get(k) for k in ("title", "industry")}
            rows.append(row)
        if len(_sj_cache) >= 256:
            _sj_cache.popitem(last=False)
        _sj_cache[key] = monotonic() + 300, (rows, total, more)
        return rows, total, more

    future = (_sj_pool if sj else _hh_pool).submit(call)
    try:
        payload = future.result(timeout=max(0, deadline - monotonic()))
        if is_page and pages is not None:
            pages[key] = payload
        return payload
    except FutureTimeout:
        future.cancel()
        if sj:
            raise SearchDeadline(message) from None
        raise hh_client.HeadHunterError(message) from None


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
    skill_hit: bool | None = None
    excluded_pay: str = ""
    address: str = ""
    pay_band: tuple = ()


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
    diagnostics: dict | None = None
    unknown: int = 0

    @property
    def visible_hh_note(self) -> str:
        return self.hh_note.replace(HH_TIME_LIMIT_NOTE, "").strip()

    @property
    def count(self) -> int:
        return self.hh_count + self.extra


def company_key(name):
    return employer_key(name).replace(" ", "")


def pay_band(currency, low, high, period=None):
    if not currency or not (low or high):
        return ()
    currency = currency.upper()
    if currency == "RUR":
        currency = "RUB"
    return currency, low or None, high or None, period


def title_key(title):
    # Знаки в названиях технологий различают профессии.
    return re.findall(r"(?<!\w)\.net\b|[^\W_]+(?:\+\+|#)?", title.casefold().replace("ё", "е"))


@lru_cache(maxsize=16384)
def occupation_tokens(title):
    from ..recognition import model

    return frozenset(model().lemma(word) if word.isalpha() else word
                     for word in title_key(title) if word not in {"по", "для", "в", "на", "и", "с"})


def occupation_matches(title, phrases):
    if not title:
        return False
    actual = occupation_tokens(title)
    return any(required and required <= actual for required in map(occupation_tokens, phrases))


def matches_title(title, filters):
    if filters.job_text:
        return occupation_matches(title, (filters.job_text,))
    if filters.job in TITLE_MATCHERS:
        return TITLE_MATCHERS[filters.job](title)
    if filters.job:
        return confirmed_job({"profession": title}, filters.job)
    return True


def same_opening(first: Vacancy, second: Vacancy) -> bool:
    if first.source == second.source or words(first.city) != words(second.city):
        return False
    employer = company_key(first.employer)
    if not employer or employer != company_key(second.employer):
        return False
    # Сохраняем слова уровня и специализации. Junior и Senior — разные объявления.
    if not title_key(first.title) or title_key(first.title) != title_key(second.title):
        return False
    if first.address and second.address and words(first.address) != words(second.address):
        return False
    if first.attributes and second.attributes:
        formats_a, form_a, intern_a, hours_a = first.attributes
        formats_b, form_b, intern_b, hours_b = second.attributes
        if intern_a is not None and intern_b is not None and intern_a != intern_b:
            return False
        if hours_a and hours_b and set(hours_a).isdisjoint(hours_b):
            return False
        if formats_a and formats_b and set(formats_a).isdisjoint(formats_b):
            return False
        if form_a and form_b and form_a != form_b:
            return False
    if first.pay_band and second.pay_band:
        cur_a, low_a, high_a, period_a = first.pay_band
        cur_b, low_b, high_b, period_b = second.pay_band
        if cur_a != cur_b or (period_a and period_b and period_a != period_b):
            return False
        if (high_a and low_b and high_a < low_b) or (high_b and low_a and high_b < low_a):
            return False
        for left, right in ((low_a, low_b), (high_a, high_b)):
            if left and right and min(left, right) < .75 * max(left, right):
                return False
    return True


def separate_sources(hh_rows, sj_rows):
    """Исключаем только однозначные пары. Разные ID одной площадки остаются."""
    by_company = {}
    for index, row in enumerate(hh_rows):
        by_company.setdefault(company_key(row.employer), []).append((index, row))
    pairs = [
        [index for index, candidate in by_company.get(company_key(row.employer), ())
         if same_opening(candidate, row)]
        for row in sj_rows
    ]
    uses = Counter(index for group in pairs for index in group)
    extra = [row for row, group in zip(sj_rows, pairs)
             if len(group) != 1 or uses[group[0]] != 1]
    return extra, len(sj_rows) - len(extra)


def monthly_salary(item: dict, *, gross=False) -> float | None:
    salary = item.get("salary_range") or {}
    if (salary.get("currency") not in {"RUR", "RUB"} or salary.get("gross") is not gross
            or (salary.get("mode") or {}).get("id") != "MONTH"):
        return None
    amounts = [value for value in (salary.get("from"), salary.get("to"))
               if isinstance(value, (int, float)) and value > 0]
    return sum(amounts) / len(amounts) if amounts else None


def pay_exclusion(item):
    salary = item.get("salary_range") or item.get("salary") or {}
    if salary.get("currency") not in {"RUR", "RUB"}:
        return "валюта отличается или неизвестна"
    if salary.get("gross") is True:
        return "до налогов"
    if salary.get("gross") is not False:
        return "налоги не уточнены"
    return "нет сопоставимой суммы за месяц"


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
                items, total, more, timestamp = fetch_page(hh_client.vacancy_page,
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
                if not hiring_query and not matches_title(item.get("name") or "", filters):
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
                            detailed = fetch_page(hh_client.vacancy_details, str(identifier))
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
                match = None
                if prefs.skills:
                    if detailed is None and not item.get("key_skills") and detail_budget:
                        if not getattr(_budget, "deadline", None):
                            detail_budget -= 1
                            try:
                                detailed = fetch_page(hh_client.vacancy_details, str(identifier))
                            except hh_client.HeadHunterError:
                                detail_budget = 0
                    match = skill_match(detailed or item, prefs.skills)
                    if match is not None:
                        result.skill_sample += 1
                        result.skill_hits += int(match)
                snippet = item.get("snippet") or {}
                evidence = " ".join([snippet.get("requirement") or "", snippet.get("responsibility") or "",
                                     *(tag.get("name") or "" for tag in item.get("key_skills") or [])])
                salary = item.get("salary_range") or item.get("salary") or {}
                address = item.get("address") or {}
                result.vacancies.append(Vacancy(
                    "hh.ru", row["name"], (item.get("employer") or {}).get("name") or "",
                    row["city"], row["link"], row["salary"], amount, work_format(item), str(identifier),
                    row["salary_details"], estimated, condition_text(item), only_remote,
                    (tuple(x["id"] for x in item.get("work_format") or [] if x.get("id")),
                     (item.get("employment_form") or {}).get("id"), item.get("internship"),
                     tuple(x["id"] for x in item.get("working_hours") or [] if x.get("id"))),
                    monthly_gross=monthly_salary(item, gross=True), evidence=evidence, skill_hit=match,
                    address=address.get("raw") or "",
                    pay_band=pay_band(salary.get("currency"), salary.get("from"), salary.get("to"),
                                      (salary.get("mode") or {}).get("id")),
                    excluded_pay=pay_exclusion(item) if row["has_salary"] and amount is None else "",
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
    if job == "109" and getattr(_budget, "deadline", None) and title & {
            "электрогазосварщик", "газосварщик", "электросварщик", "газоэлектросварщик"}:
        return True
    phrases = job_phrases(job)
    if job in TITLE_MATCHERS:
        return TITLE_MATCHERS[job](item.get("profession") or "")
    return occupation_matches(item.get("profession") or "", phrases)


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
                 *, page_size=PAGE_SIZE, before_page=None, accept=None, terms=None, deduplicate=True) -> None:
    if not configured:
        result.sj_note = "Ключ SuperJob не настроен."
        return
    experience = SJ_EXPERIENCE.get(filters.experience, 0)
    seen = set()
    hh_rows = list(result.vacancies)
    added = []

    def finish():
        extra, duplicates = separate_sources(hh_rows, added) if deduplicate else (added, 0)
        result.vacancies.extend(extra)
        result.extra += len(extra)
        result.duplicates += duplicates
    seeker = getattr(_budget, "deadline", None) is not None
    if seeker:
        page_size = 25
    keywords = terms or search_terms(filters)
    if seeker and filters.job == "109":
        keywords += ["электрогазосварщик", "газосварщик"]
    for keyword in keywords:
        received_ids = set()
        for page in range(superjob_api.MAX_RESULTS // page_size):
            try:
                if before_page:
                    before_page()
                items, total, more = fetch_page(superjob_api.vacancy_page,
                    keyword, city, page, page_size=page_size, title_only=True, experience=experience
                )
            except SearchDeadline:
                result.sj_note = SJ_TIME_LIMIT_NOTE
                finish()
                return
            except (URLError, OSError, ValueError) as error:
                result.sj_note = superjob_api.superjob_error(error)
                finish()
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
                if (not confirmed_industry(item, filters.sector) or (not terms and not matches_title(item.get("profession") or "", filters))
                        or (experience and (item.get("experience") or {}).get("id") != experience)):
                    result.unchecked += 1
                    continue
                row = Vacancy("SuperJob", item.get("profession") or "", item.get("firm_name") or (item.get("client") or {}).get("title") or "",
                              town, superjob_api.source_link(item), superjob_api.salary_label(item),
                              identifier=str(identifier), attributes=sj_attributes(item),
                              address=item.get("address") if isinstance(item.get("address"), str) else "",
                              pay_band=pay_band(item.get("currency", "rub"), item.get("payment_from"), item.get("payment_to")),
                              excluded_pay="SuperJob · сумма на руки за месяц не подтверждена"
                              if item.get("payment_from") or item.get("payment_to") else "",
                              evidence=" ".join(str(item.get(k) or "") for k in ("work", "candidat", "professionalSkills")))
                if (not words(row.title) or not employer_key(row.employer)
                        or (accept is not None and not accept(row))):
                    result.unchecked += 1
                else:
                    added.append(row)
            if not more:
                if total > superjob_api.MAX_RESULTS:
                    result.sj_note = "Получена часть выдачи SuperJob: проверено до 500 объявлений на запрос."
                elif page_size != PAGE_SIZE and len(received_ids) < total:
                    result.sj_note = "SuperJob вернул только часть объявлений."
                break
        else:
            result.sj_note = "Проверена часть выдачи SuperJob."
    finish()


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
    if not (p.formats or p.employment or p.hours or p.education) and not getattr(_budget, "sj", None):
        return compare_city(filters, city, use_superjob)
    market = CityResult(city, [])
    load_hh(replace(filters, preferences=Preferences(skills=p.skills)), city, market)
    market.preferences = p
    # Сверяем с полной выдачей по условиям: в кратких карточках часть полей пуста.
    exact = CityResult(city, [])
    def needs_check(v):
        formats, form, internship, durations = v.attributes
        return (p.education or (p.formats and not formats) or (p.hours and not durations)
                or ("internship" in p.employment and internship is None)
                or (set(p.employment) - {"internship"} and not form))

    targeted = any(needs_check(v) for v in market.vacancies)
    if targeted and (not getattr(_budget, "deadline", None) or monotonic() < _budget.deadline):
        load_hh(replace(filters, preferences=replace(p, skills=())), city, exact)
    extra = getattr(_budget, "sj", None)
    if extra is None:
        add_superjob(filters, city, market, use_superjob)
    else:
        sj = extra.result()
        market.sj_note, market.sj_received = sj.sj_note, sj.sj_received
        market.duplicates, market.unchecked = sj.duplicates, sj.unchecked
        extra_rows, duplicates = separate_sources(market.vacancies, sj.vacancies)
        market.vacancies.extend(extra_rows)
        market.extra += len(extra_rows)
        market.duplicates += duplicates
    if not (p.formats or p.employment or p.hours or p.education):
        return market
    confirmed = {(v.source, v.identifier) for v in exact.vacancies}
    selected, others = [], []
    hours = set(next(p.queries()).get("working_hours", ()))
    unknown = 0
    fields = [label for label, active in zip(
        ("Формат", "Занятость", "Часы", "Образование"),
        (p.formats, p.employment, p.hours, p.education)) if active]
    market.diagnostics = {name: [0, 0, 0] for name in fields}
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
        if p.education:
            checks.append(True if verified else False if all(checks) and v.source == "hh.ru" and exact.hh_complete else None)
        for name, check in zip(fields, checks):
            market.diagnostics[name][0 if check else 1 if check is False else 2] += 1
        if all(checks) or verified:
            selected.append(v)
        else:
            others.append(v)
            if False not in checks:
                unknown += 1
    market.vacancies = selected + others
    known = len(selected) + len(others) - unknown
    market.fit_rate = len(selected) / known if known else None
    market.unknown = unknown
    if unknown:
        market.hh_complete = False
        market.hh_note += f" Объявлений с непроверенными условиями — {unknown}."
    if targeted and HH_TIME_LIMIT_NOTE in exact.hh_note and HH_TIME_LIMIT_NOTE not in market.hh_note:
        market.hh_note += " " + exact.hh_note
    if targeted and (exact.hh_total is None or (p.education and not exact.hh_complete)):
        market.hh_complete = False
        market.hh_note += " Часть условий hh.ru не удалось подтвердить."
    hh_selected = sum(v.source == "hh.ru" for v in selected)
    return replace(market, vacancies=selected, hh_count=hh_selected,
                   extra=len(selected) - hh_selected, market=market)


def compare_cities(filters: Filters, cities: list[str], *, pages=None, extended=False) -> list[CityResult]:
    use_superjob = bool(superjob_api.secret_key())
    deadline = monotonic() + (MORE_SEARCH_SECONDS if extended else SEARCH_SECONDS)

    market_deadline = deadline - (min(4, SEARCH_SECONDS / 3) if filters.preferences.skills else 0)

    def collect_sj(city):
        _budget.pages = pages
        _budget.deadline = market_deadline
        result = CityResult(city, [])
        add_superjob(filters, city, result, use_superjob)
        return result

    def search(city):
        _budget.sj = sj_executor.submit(collect_sj, city)
        _budget.pages = pages
        _budget.deadline = market_deadline
        try:
            return market_and_matches(filters, city, use_superjob)
        finally:
            del _budget.deadline

    with ThreadPoolExecutor(9) as sj_executor, ThreadPoolExecutor(9) as executor:
        results = list(executor.map(search, cities))
    if filters.preferences.skills:
        enrich_skills(results, filters.preferences.skills, deadline)
    return sorted(results, key=lambda city: (not (city.market or city).count, -city.count, city.city))


def enrich_skills(results, skills, deadline):
    # Берём теги только у подтверждённых совпадений, по очереди у трёх городов.
    queues = []
    for city in sorted(results, key=lambda r: (-r.hh_count, r.city)):
        candidates = [i for i, v in enumerate(city.vacancies) if v.source == "hh.ru" and v.skill_hit is None]
        known = sum(v.skill_hit is not None for v in city.vacancies)
        if known < 5 and candidates:
            queues.append([city, iter(candidates[:8]), known])
        if len(queues) == 3:
            break
    _budget.deadline = deadline
    try:
        for _ in range(8):
            for entry in queues:
                city, indices, known = entry
                index = next(indices, None)
                if known >= 5 or index is None:
                    continue
                v = city.vacancies[index]
                try:
                    detail = fetch_page(hh_client.vacancy_details, v.identifier)
                except hh_client.HeadHunterError:
                    return
                hit = skill_match(detail, skills)
                if hit is not None:
                    city.vacancies[index] = replace(v, skill_hit=hit)
                    entry[2] += 1
    finally:
        del _budget.deadline


def rating_rows(results: list[CityResult]) -> list[dict]:
    """Тот же формат, что у rating_data. Неизвестные значения остаются пустыми."""
    rows = []
    for index, matches in enumerate(results):
        result = matches.market or matches
        if not result.count:
            continue
        salaries = [v.monthly_net for v in result.vacancies if v.monthly_net is not None]
        remote = [v.remote for v in result.vacancies if v.remote is not None]
        formats = Counter()
        for v in result.vacancies:
            if v.attributes:
                formats.update(set(v.attributes[0]))
                if v.attributes[1] == "FLY_IN_FLY_OUT":
                    formats["FLY_IN_FLY_OUT"] += 1
        hits = [v.skill_hit for v in matches.vacancies if v.skill_hit is not None]
        exclusions = Counter(v.excluded_pay for v in result.vacancies if v.excluded_pay)
        rows.append({
            "pay_exclusions": dict(exclusions),
            "diagnostics": result.diagnostics or {}, "unknown": result.unknown,
            "formats": dict(formats), "remote_total": len(remote),
            "salary_listed": len(salaries) + sum(exclusions.values()),
            "skill_hits": sum(hits),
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
            "partial_reason": result.visible_hh_note,
            "anchor": index,
            **({"format_filtered": bool(result.preferences.formats),
                "remote_only": result.remote_only,
                "remote_search": result.preferences.formats == ("REMOTE",),
                "exclude_remote": result.remote_only if "REMOTE" in result.preferences.formats
                and len(result.preferences.formats) > 1 else 0, "skill_sample": len(hits),
                "skills_requested": bool(result.preferences.skills),
                "skill_percent": round(100 * sum(hits) / len(hits))
                if len(hits) >= 5 else None} if result.preferences != Preferences() else {}),
        })
    return rows
