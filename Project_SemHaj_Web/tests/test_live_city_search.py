"""Сравнение городов и исключение повторов между площадками."""

from datetime import datetime

from backend.api import live_city_search, showcase_api, superjob_api
from backend import hh_client
from backend.directions import Filters
from test_system import app, browser_login


def hh_item(identifier, employer="Аква Клуб"):
    return {"id": identifier, "professional_roles": [{"id": "138"}], "name": "Тренер по плаванию", "employer": {"name": employer},
            "area": {"name": "Казань"}}


def sj_item(identifier, employer, title="Тренер-инструктор по плаванию"):
    return {"id": identifier, "profession": title, "firm_name": employer, "town": {"title": "Казань"}}


def test_superjob_checks_against_every_received_hh_page(monkeypatch):
    timestamp = datetime.now().astimezone()
    pages = [([hh_item("1", "Дельфин")], 2, True, timestamp),
             ([hh_item("2")], 2, False, timestamp)]
    monkeypatch.setattr(hh_client, "vacancy_page", lambda keyword, city, page, **kwargs: pages[page])
    monkeypatch.setattr(superjob_api, "vacancy_page", lambda *args, **kwargs: ([
        sj_item(4, "ООО «Аква-Клуб»"), sj_item(5, "Речной центр"), sj_item(5, "Речной центр"),
        sj_item(6, "Речной центр"), sj_item(7, ""),
    ], 5, False))
    result = live_city_search.compare_city(Filters("swimming"), "Казань", True)
    assert result.hh_complete
    assert (result.hh_count, result.extra, result.duplicates, result.unchecked) == (2, 1, 2, 1)
    assert result.count == 3


def test_incomplete_hh_results_never_get_unverified_superjob_additions(monkeypatch):
    monkeypatch.setattr(live_city_search, "HH_PAGES", 1)
    monkeypatch.setattr(hh_client, "vacancy_page", lambda *args, **kwargs: (
        [hh_item("1")], 300, True, datetime.now().astimezone()
    ))

    def unexpected_request(*args, **kwargs):
        raise AssertionError("SuperJob must wait for a complete hh.ru result")

    monkeypatch.setattr(superjob_api, "vacancy_page", unexpected_request)
    result = live_city_search.compare_city(Filters("swimming"), "Казань", True)
    assert not result.hh_complete and result.hh_total == 300
    assert result.extra == 0 and result.count == 1


def test_navigator_does_not_search_while_typing_or_in_business(app, monkeypatch):
    def unexpected_request(*args):
        raise AssertionError("Поиск запускается только кнопкой")
    monkeypatch.setattr(showcase_api, "compare_cities", unexpected_request)
    with app.test_client() as client:
        browser_login(client)
        page = client.get("/navigator?mode=business&category=IT&keyword=юрист&source=live")
        assert 'id="category-field"' in page.text and "<option selected>IT</option>" in page.text
        assert 'data-mode="business"' in page.text and 'nv-field-source' not in page.text
        assert client.get("/navigator/recognize?q=юрист").json == {"job": "146", "sector": ""}
        monkeypatch.setattr(showcase_api, "recognize", lambda _: 1 / 0)
        assert client.get("/navigator/recognize?q=юрист").status_code == 503
        with client.session_transaction() as session:
            csrf = session["csrf"]
        for invalid in [{}, {"job": "nonsense"}, {"sector": "12345"}, {"job": "146", "experience": "7"}]:
            assert client.post("/navigator/search", data={"csrf_token": csrf, **invalid}).status_code == 400


def test_filters_and_ranking_inputs(app, monkeypatch):
    calls = []

    def hh_page(keyword, city, page, **args):
        calls.append(args)
        items = [{"id": str(i), "name": "Юрист", "area": {"name": city},
                  "employer": {"name": "Банк"}, "professional_roles": [{"id": "146"}],
                  "experience": {"id": "between1And3"}, "work_format": [{"id": "REMOTE" if i < 2 else "ON_SITE"}],
                  "salary_range": {"from": 60000 + i * 10000, "currency": "RUR", "gross": False,
                                   "mode": {"id": "MONTH"}}} for i in range(5)]
        items.append({**items[0], "id": "wrong", "professional_roles": [{"id": "18"}]})
        return items, len(items), False, datetime.now().astimezone()

    def sj_page(keyword, city, page, **args):
        assert keyword == "Юрист" and args["experience"] == 2
        items = [{"id": i, "profession": title, "firm_name": firm, "town": {"title": city},
                  "client": {"industry": [{"title": industry}] if industry else []},
                  "catalogues": [{"title": "Банк"}], "experience": {"id": exp}}
                 for i, (title, firm, industry, exp) in enumerate([
                     ("Юрист", "Банк", "Банк", 2), ("Юрист", "Новый", "Банк", 2),
                     ("Юрист", "Без отрасли", "", 2), ("Юрист", "Подрядчик", "Строительство", 2),
                     ("Бухгалтер", "Другой", "Банк", 2), ("Юрист", "Без опыта", "Банк", 1)
                 ], 1)]
        return items, len(items), False

    monkeypatch.setattr(hh_client, "vacancy_page", hh_page)
    monkeypatch.setattr(superjob_api, "vacancy_page", sj_page)
    monkeypatch.setattr(superjob_api, "secret_key", lambda: "test")
    with app.test_client() as client:
        client.get("/navigator")
        with client.session_transaction() as session:
            csrf = session["csrf"]
        response = client.post("/navigator/search", data={"job": "146", "sector": "43.647",
                                                         "experience": "1-3 года", "csrf_token": csrf})
        assert response.status_code == 200 and "+1 после сверки" in response.json["details"]
        assert len(calls) == 2
        for args in calls:
            assert args["roles"] == ("146",) and args["industries"] == ("43.647",)
            assert args["experience"] == "between1And3"
        for row in response.json["rows"]:
            assert row["count"] == 6 and row["salary"] == 80000 and row["remote"] == 40
            assert row["competition"] is None and len(row["distribution"]) == 5


def test_hh_parameters(monkeypatch):
    from urllib.parse import parse_qs, urlsplit
    monkeypatch.setattr(hh_client, "application_token", lambda: "test")
    monkeypatch.setattr(hh_client, "area_id", lambda *args: "1")
    requests = []

    def capture(path, token):
        requests.append(parse_qs(urlsplit(path).query))
        return {"found": 0, "pages": 0, "items": []}, datetime.now().astimezone()
    monkeypatch.setattr(hh_client, "cached_request", capture)
    for filters in [Filters("146"), Filters(sector="43.647"), Filters("18", "construction"), Filters("web", "11.459")]:
        live_city_search.compare_city(filters, "Москва", False)
    assert requests[0]["professional_role"] == ["146"] and "industry" not in requests[0]
    assert requests[1]["industry"] == ["43.647"] and "professional_role" not in requests[1]
    assert requests[2]["professional_role"] == ["18"] and len(requests[2]["industry"]) == 8
    assert requests[3]["search_field"] == ["name"] and requests[3]["industry"] == ["11.459"]


def test_swim_search_accepts_other_role_and_rechecks_titles(monkeypatch):
    vacancy = {**hh_item("1"), "professional_roles": [{"id": "40"}],
               "name": "Инструктор раннего плавания"}

    def hh_page(keyword, city, page, **params):
        assert "инструктор" in keyword and not params["roles"]
        return [vacancy, {**vacancy, "id": "2", "name": "Администратор школы плавания"}], 2, False, datetime.now().astimezone()

    def sj_page(keyword, city, page, **params):
        assert keyword == "плаванию"
        return [sj_item(1, "Аква Клуб", vacancy["name"]),
                sj_item(2, "Дельфин", "Преподаватель плавания"),
                sj_item(3, "Дельфин", "Помощник тренера по плаванию")], 3, False

    monkeypatch.setattr(hh_client, "vacancy_page", hh_page)
    monkeypatch.setattr(superjob_api, "vacancy_page", sj_page)
    result = live_city_search.compare_city(Filters("swimming"), "Казань", True)
    assert result.hh_complete and result.hh_count == 1
    assert (result.extra, result.duplicates, result.unchecked) == (1, 1, 1)
