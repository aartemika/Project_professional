from datetime import datetime
from dataclasses import replace
from urllib.parse import parse_qs, urlsplit

import pytest
from werkzeug.datastructures import MultiDict

from backend import hh_client
from backend.api import live_city_search as live, search_recommendations as rec
from backend.preferences import Preferences, skill_match
from backend.directions import Filters
from test_system import app


def test_query_codes(monkeypatch):
    queries = []
    def fetch(path, token):
        queries.append(parse_qs(urlsplit(path).query))
        return {"found": 0, "pages": 0, "items": []}, datetime.now()
    monkeypatch.setattr(hh_client, "cached_request", fetch)
    monkeypatch.setattr(hh_client, "application_token", lambda: "test")
    monkeypatch.setattr(hh_client, "area_id", lambda *args: "1")
    p = Preferences(("ON_SITE", "HYBRID"), ("FULL", "PART", "PROJECT", "FLY_IN_FLY_OUT", "internship"),
                    ("2–4 часа",), "master")
    live.compare_city(Filters("96", preferences=p), "Москва", False)
    a, b = queries
    assert a["employment_form"] == ["FULL", "PART", "PROJECT", "FLY_IN_FLY_OUT"]
    assert b["label"] == ["internship"] and "employment_form" not in b
    for q in queries:
        assert q["work_format"] == ["ON_SITE", "HYBRID"]
        assert q["working_hours"] == ["HOURS_2", "HOURS_3", "HOURS_4"]
        assert q["education"] == ["not_required_or_not_specified", "special_secondary", "higher"]
        assert q["professional_role"] == ["96"]
    assert list(Preferences().queries()) == [{}]
    assert list(Preferences(education="secondary").queries())[0]["education"] == ("not_required_or_not_specified",)
    assert list(Preferences(hours=("По договорённости",)).queries())[0]["working_hours"] == ("FLEXIBLE",)
    with pytest.raises(ValueError):
        Preferences.parse(MultiDict({"employment_form": "SIDE_JOB"}))


def test_unique_and_skills(monkeypatch):
    def page(*args, conditions, **kwargs):
        ids = range(5, 12) if "label" in conditions else range(7)
        items = [dict(id=str(i), area={"name": "Москва"}, name="Программист",
                      professional_roles=[{"id": "96"}], work_format=[{"id": "REMOTE"}]) for i in ids]
        return items, len(items), False, datetime.now()
    calls = []
    def detail(key):
        calls.append(key)
        return {"key_skills": [{"name": "Microsoft Excel" if int(key) < 3 else "SQL"}]} if int(key)<6 else {}
    monkeypatch.setattr(hh_client, "vacancy_page", page)
    monkeypatch.setattr(hh_client, "vacancy_details", detail)
    p = Preferences(("REMOTE","ON_SITE"), ("FULL","internship"), skills=("excel",))
    r = live.compare_city(Filters("96", preferences=p), "Москва", False)
    row = live.rating_rows([r])[0]
    assert r.hh_complete and r.count == 12 and len(calls) == 8
    assert row["skill_percent"] == 50 and row["skill_sample"] == 6 and row["exclude_remote"] == 12
    assert skill_match({}, p.skills) is None
    assert skill_match({"key_skills":[{"name":"1С:Предприятие"}]}, ("1c",))


def test_work_options(monkeypatch):
    p = Preferences(("HYBRID",), ("PART",), ("5–7 часов",), "bachelor", ("python",))
    def city(n):
        return live.CityResult("Москва", [live.Vacancy("hh.ru","Программист","А","Москва",None,"",120000,
                                                    identifier=str(i)) for i in range(n)], hh_count=n, hh_complete=True)
    snapshot = rec.SearchSnapshot(Filters("96", preferences=p), [city(2)])
    calls = []
    def search(f, cities):
        calls.append(f)
        assert f.preferences.skills == p.skills and f.preferences.education == p.education
        assert sum(getattr(f.preferences,k)!=getattr(p,k) for k in ("formats","employment","hours")) == 1
        return [city(4)]
    assert [i["gain"] for i in rec.work_options(snapshot,100000,5000,search)] == [2,2,2]
    assert not rec.work_options(snapshot,140000,5000,search)
    assert len(calls) == 3 and snapshot.filters.preferences == p


def test_preferences_endpoint(app, monkeypatch):
    from backend.api import showcase_api
    client = app.test_client()
    client.get("/navigator")
    with client.session_transaction() as session:
        payload = {"csrf_token": session["csrf"], "job":"96", "work_format":["REMOTE","HYBRID"],
                   "employment_form":["FULL","internship"], "skill":["Питон","SQL"]}
    def search(f, cities):
        assert f.preferences == Preferences(("REMOTE","HYBRID"),("FULL","internship"),skills=("python","sql"))
        return [live.CityResult("Москва",[],hh_total=0,hh_complete=True,preferences=f.preferences)]
    monkeypatch.setattr(showcase_api,"compare_cities",search)
    r = client.post("/navigator/search", data=payload)
    assert r.status_code == 200 and not r.json["unavailable"] and not r.json["rows"]
    assert client.post("/navigator/search", data=dict(payload, hours="invalid")).status_code == 400


def test_general_market_kept_and_preferences_verified(monkeypatch):
    def page(*args, **kwargs):
        rows = [dict(id=str(i), area={"name": "Москва"}, name="Программист",
                     professional_roles=[{"id": "96"}], work_format=[{"id": fmt}],
                     working_hours=[{"id": hours}], employment_form={"id": job},
                     internship=intern)
                for i, (fmt, hours, job, intern) in enumerate([
                    ("REMOTE", "HOURS_8", "FULL", False),
                    ("HYBRID", "HOURS_8", "PART", False),
                    ("ON_SITE", "HOURS_8", "PART", False),
                    ("HYBRID", "HOURS_6", "PART", False),
                    ("HYBRID", "HOURS_8", "FULL", True)])]
        return rows, len(rows), False, datetime.now()
    monkeypatch.setattr(hh_client, "vacancy_page", page)
    p = Preferences(("HYBRID","ON_SITE"), ("PART","internship"), ("8 часов",))
    r = live.market_and_matches(Filters("96", preferences=p), "Москва", False)
    assert [v.identifier for v in r.vacancies] == ["1","2","4"]
    row = live.rating_rows([r])[0]
    assert row["count"] == 5 and row["preference_count"] == 3
    assert row["preference_rate"] == pytest.approx(3 / 5)
    alt = live.market_and_matches(Filters("96", preferences=Preferences(("REMOTE",))), "Москва", False)
    assert alt.market.count == 5 and alt.count == 1 and alt.market.fit_rate == .2
    assert live.compare_city(Filters("96"), "Москва", False).count == 5


def test_targeted_page_does_not_inflate_market(monkeypatch):
    def page(*args, **kwargs):
        targeted = bool(kwargs.get("conditions"))
        items = [dict(id=str(i), area={"name": "Москва"}, name="Программист",
                      professional_roles=[{"id": "96"}],
                      work_format=[{"id": "REMOTE" if i != 1 else "ON_SITE"}])
                 for i in ([2,3] if targeted else [1,2])]
        return items, 2 if targeted else 3, False, datetime.now()
    monkeypatch.setattr(hh_client, "vacancy_page", page)
    f = Filters("96", preferences=Preferences(("REMOTE",)))
    row = live.rating_rows([live.market_and_matches(f,"Москва",False)])[0]
    assert row["partial"] and row["count"] == 2 and row["preference_count"] == 1
    assert row["preference_rate"] == .5


def test_targeted_search_checks_second_page_when_card_omits_conditions(monkeypatch):
    rows = [dict(id=str(i), area={"name": "Москва"}, name="Программист",
                 professional_roles=[{"id": "96"}]) for i in range(102)]

    def page(keyword, city, page, **kwargs):
        return rows[page * 100:(page + 1) * 100], len(rows), page == 0, datetime.now()

    monkeypatch.setattr(hh_client, "vacancy_page", page)
    filters = Filters("96", preferences=Preferences(("REMOTE",)))
    monkeypatch.setattr(live, "add_superjob", lambda *args: None)
    row = live.rating_rows([live.market_and_matches(filters, "Москва", False)])[0]
    assert row["count"] == row["preference_count"] == 102
    assert not row["partial"]
