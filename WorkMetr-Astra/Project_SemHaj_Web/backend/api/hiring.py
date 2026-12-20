"""Рынок одной должности в городе. Бюджет меняется без новых запросов к площадкам."""

from collections import Counter, OrderedDict
from concurrent.futures import Future
from dataclasses import replace
from html import unescape
import re
from statistics import median, quantiles
from threading import Lock
from time import monotonic, sleep

from ..directions import Filters
from ..preferences import EMPLOYMENT, FORMATS, Preferences, ALIASES, skill_key
from ..showcase import EXPERIENCE
from . import live_city_search as live
from . import superjob_api

# На больших страницах SuperJob может пропускать часть результатов.
SJ_PAGE_SIZE = 25
CACHE_TTL = 300
_cache = OrderedDict()
_pending = {}
_lock = Lock()
_sj_lock = Lock()
_next_request = 0.0


def parse_filters(form):
    work_format = form.get("format", "")
    employment = form.get("employment", "")
    experience = form.get("experience", "")
    if (not (form.get("job") or form.get("job_text"))
            or experience and experience not in EXPERIENCE
            or work_format and work_format not in FORMATS
            or employment and employment not in EMPLOYMENT):
        raise ValueError("Уточните должность и условия")
    skills = tuple(dict.fromkeys(skill_key(x) for x in form.get("skills", "").split(",") if x.strip()))
    if len(skills) > 8 or any(len(skill) > 60 for skill in skills):
        raise ValueError("Уточните навыки")
    prefs = Preferences(skills=skills, formats=(work_format,) if work_format else (),
                        employment=(employment,) if employment else ())
    return Filters(job=form.get("job", ""), job_text=form.get("job_text", ""),
                   sector=form.get("sector", ""), experience=experience, preferences=prefs)


def pace_superjob():
    """Ограничиваем общую частоту запросов при параллельной проверке городов."""
    global _next_request
    with _sj_lock:
        delay = _next_request - monotonic()
        if delay > 0:
            sleep(delay)
        _next_request = monotonic() + 0.55


def matches_superjob(vacancy, prefs):
    formats, form, internship, _ = vacancy.attributes
    if prefs.formats and prefs.formats[0] not in formats:
        return False
    if not prefs.employment:
        return True
    if prefs.employment == ("internship",):
        return bool(internship)
    return ("PROJECT" if form == "SIDE_JOB" else form) in prefs.employment


def title_search(text):
    """Расширяем варианты написания должности, сохраняя уровень специалиста."""
    value = text.casefold().strip()
    level = re.match(r"^(ведущий|старший|senior|lead|middle|junior|младший)[ -]+", value)
    levels = {"ведущий": ("ведущий", "lead"), "старший": ("старший", "senior"),
              "младший": ("младший", "junior"), "middle": ("middle", "мидл")}
    if level:
        value = value[level.end():]
    match = re.fullmatch(r"([a-z0-9.+# -]+|андроид|фулстек)[ -]+(разработчик|developer|программист|инженер)", value)
    if not match:
        return None, None, None
    technology = match[1].strip()
    if not re.search("[a-zа-я]", technology):
        return None, None, None
    variants = {"android": ("android", "андроид"), "fullstack": ("fullstack", "full stack", "full-stack", "фулстек")}
    key = re.sub("[ -]", "", technology).replace("андроид", "android").replace("фулстек", "fullstack")
    terms = variants.get(key, (technology,))
    professions = ("разработчик", "developer", "программист", "engineer")
    if match[2] == "инженер":
        professions += ("инженер",)
    groups = [terms, professions]
    if level:
        token = level[1]
        groups.append(next((v for v in levels.values() if token in v), (token,)))
    query = " AND ".join("(" + " OR ".join(f'"{t}"' for t in group) + ")" for group in groups)
    def matches(title):
        if re.search(r"\b(ремонт\w*|repair|qa|sdet|тестировщик\w*|тестирован\w*|tester|тест)\b", title, re.I):
            return False
        return all(any(mentions(title, term) for term in group) for group in groups)
    return query, terms[:3], matches


def mentions(text, term):
    text = unescape(re.sub(r"<[^>]*>", " ", text))
    return bool(re.search(r"(?<![\w+#])" + re.escape(term) + r"(?![\w+#])", text, re.I))


def mentions_skill(text, skill):
    key = skill_key(skill)
    return mentions(text, key) or any(
        name == key and mentions(text, alias) for alias, name in ALIASES.items()
    )


def collect(filters, city):
    skills = filters.preferences.skills
    filters = replace(filters, preferences=replace(filters.preferences, skills=()))
    query, terms, matches = title_search(filters.job_text)
    result = live.CityResult(city, [])
    if query:
        live.load_hh(filters, city, result, hiring_query=query)
        result.vacancies = [v for v in result.vacancies if matches(v.title)]
        result.hh_count = len(result.vacancies)
    else:
        live.load_hh(filters, city, result)
    live.add_superjob(filters, city, result, bool(superjob_api.secret_key()),
                      page_size=SJ_PAGE_SIZE, before_page=pace_superjob, terms=terms, deduplicate=False,
                      accept=lambda row: matches_superjob(row, filters.preferences)
                      and (not matches or matches(row.title)))
    def unique(rows):
        hh_rows = [v for v in rows if v.source == "hh.ru"]
        extra, duplicates = live.separate_sources(hh_rows, [v for v in rows if v.source == "SuperJob"])
        return hh_rows + extra, duplicates

    all_openings, _ = unique(result.vacancies)
    candidates = result.vacancies
    checked_details = 0
    if skills:
        candidates = []
        for vacancy in result.vacancies:
            evidence = vacancy.title + " " + vacancy.evidence
            fits = all(mentions_skill(evidence, skill) for skill in skills)
            if not fits and vacancy.source == "hh.ru" and vacancy.identifier and checked_details < 6:
                checked_details += 1
                try:
                    detail = live.hh_client.vacancy_details(vacancy.identifier)
                except live.hh_client.HeadHunterError:
                    checked_details = 6
                else:
                    evidence += " " + (detail.get("description") or "")
                    evidence += " " + " ".join(tag.get("name") or "" for tag in detail.get("key_skills") or [])
                    fits = all(mentions_skill(evidence, skill) for skill in skills)
            if fits:
                candidates.append(vacancy)
    selected, duplicates = unique(candidates)
    hh_count = sum(v.source == "hh.ru" for v in selected)
    gross = sorted(v.monthly_gross for v in selected if v.monthly_gross is not None)
    employers = Counter()
    names = {}
    for vacancy in selected:
        key = live.employer_key(vacancy.employer).replace(" ", "")
        if key:
            employers[key] += 1
            names.setdefault(key, vacancy.employer)
    pay = sorted(v.monthly_net for v in selected if v.monthly_net is not None)
    typical = round(median(pay)) if len(pay) >= live.MIN_SALARIES else None
    band = quantiles(pay, n=4, method="inclusive") if typical is not None else []
    examples = []
    for source in ("hh.ru", "SuperJob"):
        linked = [v for v in selected if v.source == source and v.link]
        linked.sort(key=lambda v: v.monthly_net is None)
        for v in linked[:3]:
            examples.append(dict(title=v.title, employer=v.employer, url=v.link,
                                 source=source, salary=v.salary_label, details=v.salary_details))
    return dict(
        hh=hh_count if result.hh_total is not None else None,
        sj=len(selected) - hh_count if result.sj_received else None,
        notes=[s for s in (result.hh_note, result.sj_note) if s],
        duplicates=duplicates, excluded=result.unchecked,
        employers=len(employers), leaders=[names[key] for key, _ in employers.most_common(3)],
        before_skills=len(all_openings), gross=gross, band=band,
        pay=pay, typical=typical, estimated=sum(v.salary_estimated for v in selected),
        examples=examples,
    )


def market(filters, city):
    """Два одновременных расчёта одной позиции разделяют один запрос к рынку."""
    key = (filters, city)
    with _lock:
        cached = _cache.get(key)
        if cached and cached[0] > monotonic():
            return cached[1]
        future = _pending.get(key)
        if future is None:
            _pending[key] = future = Future()
            owner = True
        else:
            owner = False
    if not owner:
        return future.result()
    try:
        data = collect(filters, city)
        if data["hh"] is not None and data["sj"] is not None:
            with _lock:
                _cache[key] = (monotonic() + CACHE_TTL, data)
                _cache.move_to_end(key)
                if len(_cache) > 128:
                    _cache.popitem(last=False)
        future.set_result(data)
        return data
    except Exception as error:
        future.set_exception(error)
        raise
    finally:
        with _lock:
            del _pending[key]
