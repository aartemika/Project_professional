"""Проверяем расширение условий на уже собранных объявлениях."""
from bisect import bisect_left
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from math import ceil
from secrets import token_urlsafe
from threading import Lock
from time import monotonic

from .live_city_search import CityResult
from ..directions import Filters

TOLERANCES = (5000, 10000, 20000, 30000, 50000)
LIFETIME = 300
CAPACITY = 24


def recommendation(kind, current, proposed, before, after):
    return dict(kind=kind, current=current, proposed=proposed, before=before, after=after,
                gain=after - before, percent=round(100 * (after - before) / before, 1) if before else None)


def meaningful(before, after, cities, sample):
    # Учитываем охват городов и размер выборки по конкретному запросу.
    minimum = max(3, ceil(cities / 2), ceil(min(before, sample / 2) * .10))
    return after - before >= minimum


def salary_options(results, salary, tolerance):
    if not salary:
        return []
    amounts = sorted(row.monthly_net for city in results for row in city.vacancies if row.monthly_net is not None)
    if not amounts:
        return []
    floor = max(0, salary - tolerance)
    before = len(amounts) - bisect_left(amounts, floor)
    candidates = []
    # Проверяем ближайшие доступные допуски и несколько порогов из самой выборки.
    larger = [value for value in TOLERANCES if value > tolerance][:2]
    minimum = max(0, floor - max(5000, round(salary * .15)))
    lower = sorted({int(value) for value in amounts if minimum <= value < floor and value > 0}, reverse=True)
    steps = sorted({lower[(len(lower) - 1) * i // 5] for i in range(6)}) if lower else []
    changes = [("tolerance", tolerance, value, max(0, salary - value)) for value in larger]
    changes += [("salary", salary, value + tolerance, value) for value in steps]
    for kind, current, proposed, threshold in changes:
        after = len(amounts) - bisect_left(amounts, threshold)
        if meaningful(before, after, len(results), len(amounts)):
            cost = max(1, floor - threshold)
            candidates.append(((after - before) / cost ** .5, cost,
                               recommendation(kind, current, proposed, before, after)))
    ranked = sorted(candidates, key=lambda row: (-row[0], row[1]))
    selected = []
    seen_counts = set()
    seen_kinds = set()
    for _, _, item in ranked:
        if item["after"] in seen_counts or item["kind"] in seen_kinds:
            continue
        selected.append(item)
        seen_counts.add(item["after"])
        seen_kinds.add(item["kind"])
    return selected


@dataclass
class SearchSnapshot:
    filters: Filters
    results: list[CityResult]
    alternative: list[CityResult] | None = None
    lock: Lock = field(default_factory=Lock)


_snapshots = OrderedDict()
_lock = Lock()
_alternative_slots = Lock()


def remember(owner, snapshot):
    token = token_urlsafe(24)
    with _lock:
        while len(_snapshots) >= CAPACITY:
            _snapshots.popitem(last=False)
        _snapshots[token] = (monotonic() + LIFETIME, owner, snapshot)
    return token


def lookup(owner, token):
    with _lock:
        record = _snapshots.get(token)
        if record and record[0] > monotonic() and record[1] == owner:
            return record[2]
    return None


def industry_option(snapshot, salary, tolerance, search):
    filters, results = snapshot.filters, snapshot.results
    if not ((filters.job or filters.job_text) and filters.sector and results
            and all(city.hh_complete and not city.sj_note for city in results)):
        return None
    floor = max(0, salary - tolerance)

    def openings(cities):
        return {(v.source, city.city, v.identifier or v.link) for city in cities for v in city.vacancies
                if (not salary or (v.monthly_net is not None and v.monthly_net >= floor))}
    before = openings(results)
    # Не тратим запросы при широком охвате и достаточном числе подходящих вакансий.
    covered = len({key[1] for key in before})
    if covered >= ceil(.8 * len(results)) and len(before) >= len(results) * (8 if salary else 12):
        return None
    with snapshot.lock:
        if snapshot.alternative is None:
            # При нескольких одновременных поисках основной рейтинг имеет приоритет.
            if not _alternative_slots.acquire(blocking=False):
                return None
            try:
                snapshot.alternative = search(replace(filters, sector=""), [city.city for city in results])
            finally:
                _alternative_slots.release()
    alternative = snapshot.alternative
    if ({city.city for city in alternative} != {city.city for city in results}
            or any(not city.hh_complete or city.sj_note for city in results + alternative)):
        return None
    after = openings(alternative)
    if any(not identifier for _, _, identifier in before | after) or not before <= after:
        return None
    if meaningful(len(before), len(after), len(results), len(after)):
        return recommendation("sector", filters.sector, "", len(before), len(after))
    return None
