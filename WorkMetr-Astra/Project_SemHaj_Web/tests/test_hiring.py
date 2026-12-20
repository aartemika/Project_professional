"""Подбор команды в бизнес-вкладке."""
from datetime import datetime

from backend import hh_client
from backend.api import hiring, superjob_api
from backend.directions import Filters
from test_live_city_search import hh_item, sj_item
from test_system import app


def test_team_market_pages_duplicates_budget_and_cache(app, monkeypatch):
    hh_pages, sj_pages = [], []
    monkeypatch.setattr(hiring, "_cache", hiring.OrderedDict())
    monkeypatch.setattr(hiring, "pace_superjob", lambda: None)
    monkeypatch.setattr(superjob_api, "secret_key", lambda: "test")

    def hh_page(keyword, city, page, **params):
        hh_pages.append(page)
        assert params["page_size"] == 100
        assert params["conditions"]["work_format"] == ("REMOTE",)
        salary = {"currency": "RUR", "gross": False, "mode": {"id": "MONTH"}, "from": 50000 + page * 1000}
        item = dict(hh_item(str(page)), salary_range=salary)
        if page == 0:
            salary["gross"] = True
        return [item], 2100, page < 19, datetime.now()

    def sj_page(keyword, city, page, **params):
        sj_pages.append(page)
        assert params["page_size"] == 25
        row = sj_item(page + 1, "Аква Клуб" if page < 18 else "Дельфин")
        if page != 18:
            row["place_of_work"] = {"title": "На дому"}
        return [row], 600, page < 19

    monkeypatch.setattr(hh_client, "vacancy_page", hh_page)
    monkeypatch.setattr(superjob_api, "vacancy_page", sj_page)
    with app.test_client() as client:
        client.get("/navigator?mode=business")
        with client.session_transaction() as session:
            csrf = session["csrf"]
        params = dict(csrf_token=csrf, city="Казань", job="swimming", format="REMOTE")
        response = client.post("/navigator/hiring", data=params)
        assert response.status_code == 200
        data = response.json
        assert data["hh"] == 20 and data["typical"] == 60000 and len(data["pay"]) == 19
        assert data["sj"] == 19 and data["employers"] == 2 and data["excluded"] == 1
        assert len(data["notes"]) == 2
        assert client.post("/navigator/hiring", data=params).json == data
        assert hh_pages == sj_pages == list(range(20))
        for bad in [{"city": "Нет"}, {"job": ""}, {"experience": "7"}, {"format": "free"}]:
            assert client.post("/navigator/hiring", data={**params, **bad}).status_code == 400


def test_hiring_missing_hh_and_small_sample(monkeypatch):
    def offline(*args, **kwargs):
        raise hh_client.HeadHunterError("Нет ответа")

    monkeypatch.setattr(hh_client, "vacancy_page", offline)
    monkeypatch.setattr(superjob_api, "secret_key", lambda: "test")
    monkeypatch.setattr(hiring, "pace_superjob", lambda: None)
    monkeypatch.setattr(superjob_api, "vacancy_page", lambda *a, **kw: ([sj_item(1, "Дельфин")], 1, False))
    result = hiring.collect(Filters("swimming"), "Казань")
    assert result["hh"] is None and result["sj"] == 1 and result["typical"] is None
    assert result["notes"] == ["Нет ответа"]
    monkeypatch.setattr(hh_client, "vacancy_page", lambda *a, **kw: (
        [dict(hh_item("1"), salary_range={"from": 100000, "mode": {"id": "MONTH"},
                                          "gross": False, "currency": "RUR"})], 1, False, datetime.now()))
    result = hiring.collect(Filters("swimming"), "Казань")
    assert result["pay"] == [100000] and result["typical"] is None


def test_specialized_titles_and_skills():
    _, _, android = hiring.title_search("Ведущий Android-разработчик")
    assert android("Lead Android Developer")
    assert not android("Android-разработчик")
    _, _, mobile = hiring.title_search("Android-разработчик")
    assert not mobile("Инженер сервисного центра / мастер по ремонту Android")
    _, _, fullstack = hiring.title_search("full stack-разработчик")
    assert fullstack("Senior Fullstack Developer")
    assert not fullstack("Fullstack QA Engineer")
    assert hiring.mentions("Знание <highlighttext>Kotlin</highlighttext>", "kotlin")
    assert not hiring.mentions("JavaScript", "Java")


def test_hiring_checks_skills_in_full_hh_card(monkeypatch):
    monkeypatch.setattr(hh_client, "vacancy_page", lambda *a, **k: (
        [hh_item("1")], 1, False, datetime.now()))
    monkeypatch.setattr(hh_client, "vacancy_details", lambda identifier: {
        "key_skills": [{"name": "Английский язык"}]})
    monkeypatch.setattr(superjob_api, "secret_key", lambda: "")
    from backend.preferences import Preferences
    result = hiring.collect(Filters("swimming", preferences=Preferences(skills=("английский язык",))), "Казань")
    assert result["hh"] == 1
