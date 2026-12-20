from datetime import datetime
from time import sleep, monotonic

from backend.api import live_city_search as live
from backend.directions import Filters
from backend.preferences import Preferences
from test_system import app


def test_seeker_sector_alternatives(app):
    client = app.test_client()
    q = "аналитик данных, финансы/банки"
    result = client.get("/navigator/recognize", query_string=dict(q=q, seeker=1)).json
    assert result["choices"] == [dict(job="156", sector=k) for k in ("43", "43.647")]
    assert "partial" in client.get("/navigator/recognize", query_string=dict(q=q)).json


def test_seeker_missing_format_and_salary(monkeypatch):
    def page(*args, **kwargs):
        rows = [dict(id=str(i), area={"name": "Москва"}, name="Программист",
                     professional_roles=[{"id": "96"}], work_format=[{"id": fmt}] if fmt else [],
                     salary_range=dict(currency="RUR", gross=i==0, mode={"id":"MONTH"}, **{"from":80000}))
                for i, fmt in enumerate(["ON_SITE", "HYBRID", "REMOTE", None])]
        if kwargs.get("conditions"):
            rows = rows[:1]
        return rows, len(rows), False, datetime.now()

    monkeypatch.setattr(live.hh_client, "vacancy_page", page)
    f = Filters("96", preferences=Preferences(("ON_SITE",)))
    r = live.rating_rows([live.market_and_matches(f,"Москва",False)])[0]
    assert r["diagnostics"] == {"Формат":[1,2,1]}
    assert r["preference_rate"] == 1 / 3
    assert r["unknown"] == 1 and r["preference_count"] == 1
    assert r["salary_count"] == 3 and r["salary_listed"] == 4 and not r["preferred_pay"]


def test_seeker_deadline_retains_page(monkeypatch):
    def page(keyword, city, index, **kwargs):
        if index:
            sleep(.6)
        return [dict(id=str(index), area={"name": city}, name="Сварщик",
                     professional_roles=[{"id":"109"}])], 2, not index, datetime.now()

    monkeypatch.setattr(live.hh_client, "vacancy_page", page)
    monkeypatch.setattr(live.superjob_api, "secret_key", lambda: "")
    monkeypatch.setattr(live, "SEARCH_SECONDS", .12)
    start = monotonic()
    r = live.compare_cities(Filters("109"), ["Москва"])[0]
    assert monotonic() - start < .5
    assert r.count == 1 and not r.hh_complete and "время" in r.hh_note


def test_extended_search_reuses_pages_and_deduplicates(monkeypatch):
    calls = []
    employers = ["Альфа", "Технопарк", "Север"]

    def hh_page(keyword, city, page, **kwargs):
        calls.append(("hh", page))
        return [dict(id="hh-" + str(i), area={"name": city}, name="Программист",
                     employer={"name": employers[i]}, professional_roles=[{"id": "96"}])
                for i in ([0] if not page else [0, 1])], 2, not page, datetime.now()

    def sj_page(keyword, city, page, **kwargs):
        calls.append(("sj", page))
        return [dict(id=str(i), profession="Программист", firm_name=employers[i],
                     town={"title": city}) for i in (0, 2)], 2, False

    monkeypatch.setattr(live.hh_client, "vacancy_page", hh_page)
    monkeypatch.setattr(live.superjob_api, "vacancy_page", sj_page)
    monkeypatch.setattr(live.superjob_api, "secret_key", lambda: "test")
    monkeypatch.setattr(live, "search_terms", lambda filters: ["Программист"])
    monkeypatch.setattr(live, "HH_PAGES", 1)
    filters = Filters("96")
    pages = {}
    before = live.compare_cities(filters, ["Москва"], pages=pages)[0]
    assert before.count == 2 and not before.hh_complete
    monkeypatch.setattr(live, "HH_PAGES", 2)
    after = live.compare_cities(filters, ["Москва"], pages=pages, extended=True)[0]
    assert after.count == 3 and after.duplicates == 1
    assert calls.count(("hh", 0)) == calls.count(("sj", 0)) == 1
    assert calls.count(("hh", 1)) == 1
