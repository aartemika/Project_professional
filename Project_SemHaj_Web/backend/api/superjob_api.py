"""Актуальные вакансии hh.ru и SuperJob."""

import json
import os
import socket
import ssl
import sys
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

from flask import Blueprint, jsonify, render_template, request

from .. import hh_client, windows_key
from ..showcase import plural
from .auth_api import browsing_allowed

bp = Blueprint("superjob", __name__)
KEY_FILE = Path(__file__).resolve().parents[2] / "private" / "superjob.key"
API_URL = "https://api.superjob.ru/2.0/vacancies/"
PAGE_SIZE = 20
MAX_RESULTS = 500
SOURCES = {"hh": "hh.ru", "superjob": "SuperJob"}


def connection_error_message(error: Exception) -> str:
    """Показать понятную причину сбоя связи, не раскрывая ключ API."""
    reason = error.reason if isinstance(error, URLError) else error
    if isinstance(reason, socket.gaierror):
        return "Не удаётся найти адрес API SuperJob. Проверьте интернет и DNS на компьютере, где запущен сайт."
    if isinstance(reason, TimeoutError):
        return "SuperJob слишком долго не отвечает. Повторите поиск позже."
    if isinstance(reason, ssl.SSLCertVerificationError):
        return "Не удалось подтвердить сертификат SuperJob. Проверьте, открывается ли api.superjob.ru в браузере на этом компьютере."
    if isinstance(reason, ssl.SSLError):
        return "Не удалось установить защищённое соединение с SuperJob. Повторите поиск позже."
    return "Не удалось соединиться с SuperJob. Проверьте интернет на компьютере, где запущен сайт, и повторите поиск."


def secret_key() -> str:
    """Ключ задаётся вне Git: переменной окружения или локальным файлом."""
    value = os.getenv("SUPERJOB_API_KEY", "").strip()
    if value:
        return value
    try:
        return KEY_FILE.read_text(encoding="utf-8-sig").strip()
    except FileNotFoundError:
        return windows_key.read_backup()


def backup_local_key():
    """Only back up a local file on desktop startup, never an environment secret."""
    if os.name != "nt" or os.getenv("SUPERJOB_API_KEY", "").strip():
        return
    try:
        if KEY_FILE.is_file():
            windows_key.save_backup(KEY_FILE.read_text(encoding="utf-8-sig").strip())
    except (OSError, UnicodeError):
        print("Не удалось обновить резервную копию ключа SuperJob.")


def source_link(item: dict) -> str | None:
    """Пропускать только ссылки на вакансии SuperJob по HTTPS."""
    link = item.get("link", "")
    if not isinstance(link, str):
        return None
    parsed = urlparse(link)
    if parsed.scheme == "https" and parsed.hostname and (parsed.hostname == "superjob.ru" or parsed.hostname.endswith(".superjob.ru")):
        return link
    return None


def salary_label(item: dict) -> str:
    low = item.get("payment_from") or 0
    high = item.get("payment_to") or 0
    currency = item.get("currency", "rub")
    if currency != "rub":
        return "Уточняйте в вакансии"
    if low and high:
        return f"{low:,}–{high:,} ₽".replace(",", " ")
    if low:
        return f"от {low:,} ₽".replace(",", " ")
    if high:
        return f"до {high:,} ₽".replace(",", " ")
    return "Не указана"


def superjob_tls_context() -> ssl.SSLContext:
    """Проверять сертификат средствами Windows при локальном запуске."""
    if sys.platform == "win32":
        import truststore

        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    return ssl.create_default_context()


def vacancy_page(keyword: str, town: str, page: int, *, page_size: int = PAGE_SIZE,
                 title_only: bool = False, experience: int = 0) -> tuple[list[dict], int, bool]:
    params = {"count": page_size, "page": page, "order_field": "date" if title_only else "payment",
              "order_direction": "desc"}
    if experience:
        params["experience"] = experience
    if keyword:
        if title_only:
            params.update({"keywords[0][srws]": 1, "keywords[0][skwc]": "and", "keywords[0][keys]": keyword})
        else:
            params["keyword"] = keyword
    if town:
        params["town"] = town
    api_request = Request(API_URL + "?" + urlencode(params), headers={
        "X-Api-App-Id": secret_key(), "Accept": "application/json"
    })
    with urlopen(api_request, timeout=12, context=superjob_tls_context()) as response:
        payload = json.load(response)
    if not isinstance(payload, dict) or payload.get("error"):
        raise ValueError("Unexpected SuperJob response")
    total = int(payload.get("total", 0))
    more = bool(payload.get("more", total > (page + 1) * page_size))
    return payload.get("objects", []), total, more and (page + 1) * page_size < MAX_RESULTS


def search_vacancies(keyword: str, town: str, page: int) -> tuple[list[dict], int, bool]:
    items, total, more = vacancy_page(keyword, town, page)
    rows = []
    for item in items:
        city = item.get("town") or {}
        rows.append({
            "name": item.get("profession") or "Вакансия без названия",
            "company": item.get("firm_name") or "Работодатель не указан",
            "city": city.get("title", "") if isinstance(city, dict) else "",
            "has_salary": bool(item.get("payment_from") or item.get("payment_to")),
            "salary": salary_label(item),
            "link": source_link(item),
        })
    return rows, total, more


def selected_source() -> str:
    default = "superjob" if request.path.startswith("/superjob") else "hh"
    source = request.args.get("source", default)
    return source if source in SOURCES else default


def search_source(source: str, keyword: str, town: str, page: int) -> tuple[list[dict], int, bool, datetime | None]:
    received_at = None
    if source == "hh":
        rows, total, has_more, received_at = hh_client.search_vacancies(keyword, town, page)
    else:
        rows, total, has_more = search_vacancies(keyword, town, page)
    rows.sort(key=lambda row: not row["has_salary"])
    return rows, total, has_more, received_at


def superjob_error(exc: Exception) -> str:
    if isinstance(exc, HTTPError):
        if exc.code in {401, 403}:
            return "SuperJob отклонил запрос. Проверьте ключ или повторите поиск позже."
        return "SuperJob временно не отвечает. Повторите поиск позже."
    if isinstance(exc, ValueError):
        return "SuperJob прислал неожиданный ответ. Повторите поиск позже."
    return connection_error_message(exc)


@bp.get("/superjob")
@bp.get("/live-vacancies")
@browsing_allowed
def search_page() -> str:
    source = selected_source()
    max_results = hh_client.MAX_RESULTS if source == "hh" else MAX_RESULTS
    keyword = request.args.get("keyword", "").strip()[:100]
    town = request.args.get("town", "").strip()[:80]
    submitted = "search" in request.args
    rows: list[dict] = []
    error = ""
    total = None
    has_more = False
    received_at = None

    if submitted and source == "superjob" and not secret_key():
        error = "Ключ SuperJob ещё не добавлен. Откройте private/superjob.key и вставьте туда Secret key."
    elif submitted and not (keyword or town):
        error = "Укажите профессию, название вакансии или город."
    elif submitted:
        try:
            rows, total, has_more, received_at = search_source(source, keyword, town, 0)
        except hh_client.HeadHunterError as exc:
            error = str(exc)
        except (OSError, ValueError) as exc:
            error = superjob_error(exc)

    next_count = min(PAGE_SIZE, max(0, min(total or 0, max_results) - len(rows)))
    return render_template("superjob.html", keyword=keyword, town=town,
                           submitted=submitted, sources=SOURCES, source=source,
                           source_name=SOURCES[source], max_results=max_results,
                           page_size=PAGE_SIZE, received_at=received_at,
                           rows=rows, total=total, has_more=has_more and next_count > 0,
                           next_label=plural(next_count, "вакансию", "вакансии", "вакансий").replace("\u00a0", " "),
                           error=error)


@bp.get("/superjob/more")
@bp.get("/live-vacancies/more")
@browsing_allowed
def more_vacancies():
    source = selected_source()
    max_results = hh_client.MAX_RESULTS if source == "hh" else MAX_RESULTS
    keyword = request.args.get("keyword", "").strip()[:100]
    town = request.args.get("town", "").strip()[:80]
    try:
        page = int(request.args.get("page", "1"))
    except ValueError:
        page = -1
    if not (keyword or town) or not 1 <= page < max_results // PAGE_SIZE:
        return jsonify(error="Неверный запрос."), 400
    if source == "superjob" and not secret_key():
        return jsonify(error="Ключ SuperJob не настроен."), 503
    try:
        rows, total, has_more, _ = search_source(source, keyword, town, page)
    except hh_client.HeadHunterError as exc:
        return jsonify(error=str(exc)), 502
    except (OSError, ValueError) as exc:
        return jsonify(error=superjob_error(exc)), 502
    return jsonify(html=render_template("superjob_cards.html", rows=rows, source_name=SOURCES[source]),
                   added=len(rows), total=total, has_more=has_more, next_page=page + 1)
