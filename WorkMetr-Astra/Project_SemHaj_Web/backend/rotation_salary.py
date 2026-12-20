"""Оценка дохода за календарный месяц по явно указанному циклу вахты."""

import re
from html import unescape
from math import isfinite

MONTH_DAYS = 365.25 / 12
ROTATION_PATTERN = re.compile(
    r"\b(?:вахта|вахты|вахтовый график|график вахты|график работы|график)\s*[:—–-]?\s*"
    r"(\d{2,3})(?:\s*(?:календарных\s+)?дн(?:ей|я))?\s*/\s*"
    r"(\d{1,3})(?![\d/])",
    re.IGNORECASE,
)


def rotation_monthly_salary(item: dict) -> float | None:
    salary = item.get("salary_range") or {}
    if ((salary.get("mode") or {}).get("id") != "FLY_IN_FLY_OUT"
            or salary.get("currency") not in {"RUR", "RUB"} or salary.get("gross") is not False):
        return None

    durations = {str(entry.get("id")) for entry in item.get("fly_in_fly_out_duration") or []}
    description = unescape(re.sub(r"<[^>]*>", " ", item.get("description") or ""))
    cycles = {(int(work), int(rest)) for work, rest in ROTATION_PATTERN.findall(description)}
    cycles = {(work, rest) for work, rest in cycles if 15 <= work <= 180 and 1 <= rest <= 180}
    if len(cycles) != 1:
        return None
    work, rest = next(iter(cycles))
    if durations - {"OTHER"} and f"DAYS_{work}" not in durations:
        return None
    amounts = [value for value in (salary.get("from"), salary.get("to"))
               if type(value) in (int, float) and isfinite(value) and value > 0]
    return sum(amounts) / len(amounts) * MONTH_DAYS / (work + rest) if amounts else None
