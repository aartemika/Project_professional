"""Сравнение городов и исключение повторов между площадками."""

from datetime import datetime

from backend.api import live_city_search, showcase_api, superjob_api
from backend import hh_client
from backend.directions import Filters
from backend.rotation_salary import rotation_monthly_salary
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
        sj_item(4, "ООО «Аква-Клуб»", "Тренер по плаванию"), sj_item(5, "Речной центр"), sj_item(5, "Речной центр"),
        sj_item(6, "Речной центр"), sj_item(7, ""),
    ], 5, False))
    result = live_city_search.compare_city(Filters("swimming"), "Казань", True)
    assert result.hh_complete
    assert (result.hh_count, result.extra, result.duplicates, result.unchecked) == (2, 2, 1, 1)
    assert result.count == 4


def test_partial_hh_still_checked_against_superjob(monkeypatch):
    monkeypatch.setattr(live_city_search, "HH_PAGES", 1)
    monkeypatch.setattr(hh_client, "vacancy_page", lambda *args, **kwargs: (
        [hh_item("1")], 300, True, datetime.now().astimezone()
    ))
    monkeypatch.setattr(superjob_api, "vacancy_page", lambda *args, **kwargs: (
        [sj_item(1, "Аква Клуб", "Тренер по плаванию"), sj_item(2, "Речной центр")], 2, False))
    result = live_city_search.compare_city(Filters("swimming"), "Казань", True)
    assert not result.hh_complete and result.hh_total == 300
    assert (result.extra, result.count, result.duplicates) == (1, 2, 1)


def test_superjob_checks_later_pages_and_deduplicates(monkeypatch):
    seen_pages = []

    def vacancy_page(keyword, city, page, **kwargs):
        seen_pages.append(page)
        if page == 4:
            return [sj_item(1, "Аква Клуб", "Тренер по плаванию"), sj_item(2, "Речной центр")], 620, False
        return [sj_item(1, "Аква Клуб", "Тренер по плаванию")], 620, True

    monkeypatch.setattr(superjob_api, "vacancy_page", vacancy_page)
    city = "Казань"
    hh_vacancy = live_city_search.Vacancy("hh.ru", "Тренер по плаванию", "Аква Клуб", city, None, "")
    result = live_city_search.CityResult(city, [hh_vacancy], hh_count=1)

    live_city_search.add_superjob(Filters("swimming"), city, result, True)

    assert seen_pages == [0, 1, 2, 3, 4]
    assert (result.count, result.extra, result.duplicates) == (2, 1, 1)
    assert result.sj_note


def test_sj_only_city_with_preferences(monkeypatch):
    from backend.preferences import Preferences
    monkeypatch.setattr(hh_client, "vacancy_page", lambda *a, **k: ([], 0, False, datetime.now()))
    remote = dict(sj_item(1, "Клуб"), place_of_work={"title": "Удалённо"})
    monkeypatch.setattr(superjob_api, "vacancy_page", lambda *a, **k: (
        [remote, sj_item(2, "Центр"), dict(sj_item(3, "Закрыта"), is_closed=True)], 3, False))
    f = Filters("swimming", preferences=Preferences(formats=("REMOTE",)))
    r = live_city_search.market_and_matches(f, "Казань", True)
    assert r.market.count == 2 and r.count == r.extra == 1 and not r.hh_count
    row = live_city_search.rating_rows([r])[0]
    assert row["count"] == 2 and row["preference_count"] == 1


def test_sj_when_hh_unavailable(monkeypatch):
    def offline(*a, **k):
        raise hh_client.HeadHunterError("offline")
    monkeypatch.setattr(hh_client, "vacancy_page", offline)
    monkeypatch.setattr(superjob_api, "vacancy_page", lambda *a, **k: ([sj_item(1, "Клуб")], 1, False))
    r = live_city_search.compare_city(Filters("swimming"), "Казань", True)
    assert r.hh_total is None and r.count == 1 and live_city_search.rating_rows([r])[0]["partial"]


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
        assert keyword in ("Юрист", "юрисконсульт") and args["experience"] == 2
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
        assert response.status_code == 200 and "+2 после сверки" in response.json["details"]
        assert len(calls) == 2
        for args in calls:
            assert args["roles"] == ("146", "145") and args["industries"] == ("43.647",)
            assert args["experience"] == "between1And3"
        for row in response.json["rows"]:
            assert row["count"] == 7 and row["salary"] == 80000 and row["remote"] == 40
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
    assert requests[0]["professional_role"] == ["146", "145"] and "industry" not in requests[0]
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


def test_unknown_title_passes_through_to_source_filters(app, monkeypatch):
    from urllib.parse import parse_qs, urlsplit

    calls = []
    seen_by_superjob = []
    monkeypatch.setattr(hh_client, "application_token", lambda: "test")
    monkeypatch.setattr(hh_client, "area_id", lambda city, token: city)
    monkeypatch.setattr(superjob_api, "secret_key", lambda: "test")

    def hh_response(path, token):
        params = parse_qs(urlsplit(path).query)
        calls.append(params)
        city = params["area"][0]
        item = {**hh_item("1"), "name": "Ведущий инженер (по аэродинамике)",
                "professional_roles": [{"id": "40"}], "area": {"name": city},
                "experience": {"id": "between1And3"}}
        return {"found": 1, "pages": 1, "items": [item]}, datetime.now().astimezone()

    def sj_response(keyword, city, page, **params):
        seen_by_superjob.append((keyword, city, params["experience"]))
        item = {**sj_item(1, "Авиапром", "Аэродинамик"), "town": {"title": city},
                "client": {"industry": [{"title": "Авиационная, вертолетная, аэрокосмическая промышленность"}]},
                "experience": {"id": 2}}
        return [item, {**item, "id": 2, "client": {}}], 2, False

    monkeypatch.setattr(hh_client, "cached_request", hh_response)
    monkeypatch.setattr(superjob_api, "vacancy_page", sj_response)
    with app.test_client() as client:
        client.get("/navigator")
        with client.session_transaction() as session:
            csrf = session["csrf"]
        parsed = client.get("/navigator/recognize", query_string={"q": "аэродинамик авиастроение"}).json
        assert parsed == {"job": "", "job_text": "аэродинамик", "sector": "33.428"}
        response = client.post("/navigator/search", data={**parsed, "experience": "1-3 года", "csrf_token": csrf})
        assert response.status_code == 200 and all(row["count"] == 2 for row in response.json["rows"])
        assert calls and len(calls) == len(seen_by_superjob)
        for params in calls:
            assert params["text"] == ['"аэродинамик"']
            assert params["search_field"] == ["name"] and "professional_role" not in params
            assert params["industry"] == ["33.428"] and params["experience"] == ["between1And3"]
        assert all(keyword == "аэродинамик" and experience == 2 for keyword, _, experience in seen_by_superjob)
        assert client.post("/navigator/search", data={**parsed, "job": "48", "csrf_token": csrf}).status_code == 400


def test_rotation_pay_uses_full_cycle_and_keeps_source_salary(app, monkeypatch):
    salary = {"from": 841500, "to": None, "currency": "RUR", "gross": False,
              "mode": {"id": "FLY_IN_FLY_OUT"}, "frequency": {"id": "TWICE_PER_MONTH"}}
    rotation = {**hh_item("1"), "salary_range": salary,
                "fly_in_fly_out_duration": [{"id": "DAYS_90"}, {"id": "DAYS_120"}]}
    full = {**rotation, "description": "<p>Вахта <strong>90/30</strong></p><p>График 9/1</p>"}
    assert round(rotation_monthly_salary(full)) == 213443
    for data in [
        rotation,
        {**full, "description": "Вахта 60/30"},
        {**full, "description": "Вахта 90/30 или вахта 120/60"},
        {**full, "salary_range": {**salary, "gross": True}},
        {**full, "salary_range": {**salary, "mode": {"id": "SHIFT"}}},
    ]:
        assert rotation_monthly_salary(data) is None

    items = [rotation, {**rotation, "id": "2"}]
    items.extend({**hh_item(str(index)), "salary_range": {**salary, "from": 200000, "mode": {"id": "MONTH"}}}
                 for index in range(3, 7))
    monkeypatch.setattr(hh_client, "vacancy_page", lambda *args, **kwargs: (
        items, len(items), False, datetime.now().astimezone()
    ))
    monkeypatch.setattr(hh_client, "vacancy_details", lambda key: full if key == "1" else rotation)
    result = live_city_search.compare_city(Filters("swimming"), "Казань", False)
    assert result.count == 6 and result.salary_count == 5 and result.salary == 200000
    assert round(max(live_city_search.rating_rows([result])[0]["distribution"])) == 213443

    from flask import render_template
    with app.test_request_context():
        html = render_template("live_navigator.html", keyword="Тренер", results=[result])
    assert "841 500 ₽ · за вахту · на руки" in html and "213 443 ₽" in html

def test_extended_jobs_and_specializations():
    from backend.directions import jobs
    for key, job in jobs.items():
        assert live_city_search.search_terms(Filters(key))
        assert live_city_search.confirmed_job({"profession": job.label}, key), key
    for key, title in [("96", "Backend-разработчик"), ("96", "Backend developer"), ("146", "Юрисконсульт"),
                       ("builder", "Каменщик"), ("engineer", "Инженер-механик"),
                       ("124", "QA engineer"), ("64-0", "Медсестра")]:
        assert live_city_search.confirmed_job({"profession": title}, key)
    assert not live_city_search.confirmed_job({"profession": "Java-разработчик"}, "python")
    assert not live_city_search.confirmed_job({"profession": "Помощник юриста"}, "146")


def test_city_search_checks_all_1758_hh_matches(monkeypatch):
    def page(keyword, city, page, **args):
        assert not keyword and args["roles"] == ("96",)
        rows = [dict(hh_item(str(i)), name="Backend-разработчик", professional_roles=[{"id": "96"}])
                for i in range(page * 100, min(1758, (page + 1) * 100))]
        return rows, 1758, page < 17, datetime.now().astimezone()
    monkeypatch.setattr(hh_client, "vacancy_page", page)
    result = live_city_search.compare_city(Filters("96"), "Казань", False)
    assert result.hh_complete and result.count == 1758


def test_cross_source_pairs_keep_distinct_positions():
    from dataclasses import replace

    vacancy = live_city_search.Vacancy("hh.ru", "Программист", "ООО Маяк", "Москва",
                                      None, "", address="Лесная 1")
    twin = replace(vacancy, source="SuperJob", employer="Маяк")
    senior = replace(twin, title="Ведущий программист")
    other_branch = replace(twin, address="Лесная 2")
    assert live_city_search.separate_sources([vacancy], [twin, senior, other_branch]) == (
        [senior, other_branch], 1)
    assert live_city_search.separate_sources([vacancy, replace(vacancy, identifier="2")], [twin]) == ([twin], 0)


def test_free_title_requires_profession_and_specialization():
    match = live_city_search.occupation_matches
    assert match("Старший реставратор редких книг", ("реставратор книг",))
    assert match("Настройщик фортепиано и роялей", ("фортепиано настройщик",))
    assert not match("Гардеробщик в музей", ("таксидермист",))
    assert not match("Реставратор мебели", ("реставратор книг",))
    assert not match("Преподаватель игры на фортепиано", ("настройщик фортепиано",))
    assert not match("C# разработчик", ("C++ разработчик",))
