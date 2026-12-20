"""Поиск российских вакансий hh.ru и кратковременное хранение ответов."""

import json
import os
from datetime import datetime
from pathlib import Path
from threading import Lock
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from dotenv import dotenv_values

PRIVATE_DIR = Path(__file__).resolve().parents[1] / "private"
API = "https://api.hh.ru"
RUSSIA = "113"
PAGE_SIZE = 20
MAX_RESULTS = 2000
CACHE_SECONDS = 300
CACHE_LIMIT = 256
_cache: dict[str, tuple[float, datetime, dict]] = {}
_lock = Lock()
_retry_after = 0.0


class HeadHunterError(Exception):
    """Ошибка с сообщением, пригодным для страницы поиска."""


def settings() -> dict:
    return dotenv_values(PRIVATE_DIR / "hh.env", encoding="utf-8-sig", interpolate=False)


def application_token() -> str:
    token = os.getenv("HH_APP_TOKEN") or settings().get("HH_APP_TOKEN")
    if token and token.strip():
        return token.strip()
    try:
        return (PRIVATE_DIR / "hh.token").read_text(encoding="utf-8-sig").strip()
    except FileNotFoundError:
        return ""


def request_json(path: str, *, token: str = "", form: dict | None = None) -> dict:
    contact = os.getenv("HH_CONTACT_EMAIL") or settings().get("HH_CONTACT_EMAIL")
    user_agent = f"WorkMetr/1.0 ({contact})" if contact else "WorkMetr/1.0"
    headers = {"User-Agent": user_agent, "Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None
    if form is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        data = urlencode(form).encode("ascii")
    with urlopen(Request(API + path, headers=headers, data=data), timeout=12) as response:
        payload = json.load(response)
    if not isinstance(payload, dict):
        raise ValueError("Unexpected hh.ru response")
    return payload


def cached_request(path: str, token: str, lifetime: int = CACHE_SECONDS) -> tuple[dict, datetime]:
    global _retry_after
    with _lock:
        now = monotonic()
        entry = _cache.get(path)
        if entry and entry[0] > now:
            return entry[2], entry[1]
        if now < _retry_after:
            raise HeadHunterError("hh.ru ограничил частоту запросов. Повторите поиск позже.")
        try:
            payload = request_json(path, token=token)
        except HTTPError as exc:
            if exc.code == 429:
                delay = exc.headers.get("Retry-After", "")
                _retry_after = monotonic() + (max(1, int(delay)) if delay.isdecimal() else 60)
                raise HeadHunterError("hh.ru ограничил частоту запросов. Повторите поиск позже.") from exc
            if exc.code in {401, 403}:
                raise HeadHunterError("hh.ru не разрешил поиск. Проверьте токен приложения и доступ к API.") from exc
            raise HeadHunterError("hh.ru не смог обработать запрос. Повторите поиск позже.") from exc
        except (URLError, OSError):
            raise HeadHunterError("Не удалось связаться с hh.ru. Проверьте интернет и повторите поиск.") from None
        except ValueError:
            raise HeadHunterError("hh.ru прислал неожиданный ответ. Повторите поиск позже.") from None
        if len(_cache) >= CACHE_LIMIT:
            oldest = min(_cache, key=lambda key: _cache[key][0])
            del _cache[oldest]
        received_at = datetime.now().astimezone()
        _cache[path] = (monotonic() + lifetime, received_at, payload)
        return payload, received_at


def area_id(town: str, token: str) -> str:
    if not town:
        return RUSSIA
    directory, _ = cached_request(f"/areas/{RUSSIA}", token, lifetime=86400)

    def normalize(name: str) -> str:
        return " ".join(name.casefold().replace("ё", "е").split())

    city, _, region = town.partition(",")
    city, region = normalize(city), normalize(region)
    pending = [(node, "") for node in directory["areas"]]
    matches = set()
    while pending:
        node, parent = pending.pop()
        name = normalize(node["name"])
        if city == name and (not region or region == parent):
            matches.add(node["id"])
        pending.extend((child, parent or name) for child in node["areas"])
    if len(matches) > 1:
        raise HeadHunterError("В справочнике hh.ru несколько таких городов. Укажите город и регион через запятую.")
    if not matches:
        raise HeadHunterError("hh.ru не нашёл такой город. Проверьте название или выполните поиск по всей России.")
    return matches.pop()


def salary_label(item: dict) -> str:
    salary = item.get("salary_range") or item.get("salary") or {}
    low, high = salary.get("from"), salary.get("to")
    currency = salary.get("currency") or ""
    unit = {"RUR": "₽", "RUB": "₽", "USD": "$", "EUR": "€"}.get(currency, currency)
    if low is not None and high is not None:
        amount = f"{low:,}–{high:,}" if low != high else f"{low:,}"
    elif low is not None:
        amount = f"от {low:,}"
    elif high is not None:
        amount = f"до {high:,}"
    else:
        return "Не указана"
    return f"{amount.replace(',', ' ')} {unit}".strip()


def vacancy_row(item: dict) -> dict:
    link = item.get("alternate_url") or ""
    address = urlsplit(link)
    if address.scheme != "https" or not address.hostname or (
        address.hostname != "hh.ru" and not address.hostname.endswith(".hh.ru")
    ):
        link = ""
    salary = item.get("salary_range") or item.get("salary") or {}
    gross = salary.get("gross")
    salary_basis = "до вычета налогов" if gross is True else "на руки" if gross is False else ""
    mode_info = salary.get("mode") or {}
    mode = {
        "MONTH": "за месяц", "FLY_IN_FLY_OUT": "за вахту", "SHIFT": "за смену",
        "HOUR": "за час", "SERVICE": "за услугу",
    }.get(mode_info.get("id"), mode_info.get("name", ""))
    return {
        "name": item.get("name") or "Вакансия без названия",
        "company": (item.get("employer") or {}).get("name") or "Работодатель не указан",
        "city": (item.get("area") or {}).get("name", ""),
        "experience": (item.get("experience") or {}).get("name", ""),
        "has_salary": salary.get("from") is not None or salary.get("to") is not None,
        "salary": salary_label(item),
        "salary_details": " · ".join(part for part in (mode, salary_basis) if part),
        "link": link,
    }


def vacancy_details(identifier: str) -> dict:
    if not identifier.isascii() or not identifier.isdecimal():
        raise HeadHunterError("Некорректный номер вакансии hh.ru.")
    token = application_token()
    if not token:
        raise HeadHunterError("Токен приложения hh.ru ещё не настроен.")
    payload, _ = cached_request(f"/vacancies/{identifier}", token)
    return payload


def vacancy_page(keyword: str, town: str, page: int, *, page_size: int = PAGE_SIZE,
                 title_only: bool = False, roles: tuple[str, ...] = (),
                 industries: tuple[str, ...] = (), experience: str = "", conditions=None) -> tuple[list[dict], int, bool, datetime]:
    token = application_token()
    if not token:
        raise HeadHunterError("Токен приложения hh.ru ещё не настроен.")
    try:
        params = {"area": area_id(town, token), "page": page, "per_page": page_size,
                  "order_by": "publication_time" if title_only else "salary_desc"}
        if conditions:
            params.update(conditions)
        if roles:
            params["professional_role"] = roles
        if industries:
            params["industry"] = industries
        if experience:
            params["experience"] = experience
        if keyword:
            params["text"] = keyword
            if title_only:
                params["search_field"] = "name"
        payload, received_at = cached_request("/vacancies?" + urlencode(params, doseq=True), token)
        total = int(payload["found"])
        more = page + 1 < int(payload["pages"]) and (page + 1) * page_size < MAX_RESULTS
        return payload["items"], total, more, received_at
    except (AttributeError, KeyError, TypeError, ValueError):
        raise HeadHunterError("hh.ru прислал неожиданный ответ. Повторите поиск позже.") from None


def search_vacancies(keyword: str, town: str, page: int) -> tuple[list[dict], int, bool, datetime]:
    items, total, more, received_at = vacancy_page(keyword, town, page)
    try:
        rows = [vacancy_row(item) for item in items]
    except (AttributeError, TypeError, ValueError):
        raise HeadHunterError("hh.ru прислал неожиданный ответ. Повторите поиск позже.") from None
    return rows, total, more, received_at


def save_application_token() -> None:
    """Один раз получить токен для этого компьютера."""
    if application_token():
        print("Токен hh.ru уже настроен.")
        return
    config = settings()
    client_id = (config.get("HH_CLIENT_ID") or "").strip()
    client_secret = (config.get("HH_CLIENT_SECRET") or "").strip()
    if not (client_id and client_secret):
        raise SystemExit("Заполните HH_CLIENT_ID и HH_CLIENT_SECRET в private/hh.env.")
    try:
        payload = request_json("/token", form={
            "grant_type": "client_credentials",
            "client_id": client_id,
            "client_secret": client_secret,
        })
        token = payload.get("access_token")
        if not isinstance(token, str) or not token.strip():
            raise ValueError("Missing application token")
    except HTTPError as exc:
        raise SystemExit(f"hh.ru не выдал токен (HTTP {exc.code}).") from None
    except (ValueError, OSError):
        raise SystemExit("Не удалось получить токен приложения hh.ru.") from None
    with (PRIVATE_DIR / "hh.token").open("x", encoding="utf-8") as file:
        file.write(token.strip() + "\n")
    print("Токен hh.ru сохранён локально.")


if __name__ == "__main__":
    save_application_token()
