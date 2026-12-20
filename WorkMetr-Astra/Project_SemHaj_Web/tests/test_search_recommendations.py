from dataclasses import replace

from backend.api import showcase_api
from backend.api.live_city_search import CityResult, Vacancy
from backend.api.search_recommendations import SearchSnapshot, industry_option, salary_options
from backend.directions import Filters
from test_system import app


def city(name, amounts, *, complete=True, note=""):
    vacancies = [Vacancy("hh.ru", "Юрист", "Компания", name, None, "", amount, identifier=str(i))
                 for i, amount in enumerate(amounts)]
    return CityResult(name, vacancies, hh_count=len(vacancies), hh_total=len(vacancies),
                      hh_complete=complete, sj_note=note)


def test_tolerance_counts_known_salary_and_has_no_upper_limit():
    result = city("Москва", [120000, 96000, 90000, 91000, 92000, None])
    options = salary_options([result], 100000, 5000)
    assert options == [dict(kind="tolerance", current=5000, proposed=10000,
                            before=2, after=5, gain=3, percent=150)]


def test_salary_uses_observed_threshold_and_omits_percentage_from_zero():
    results = [city("Москва", [94000, 94000, 94000, 94000, None])]
    options = salary_options(results, 100000, 5000)
    assert options == [dict(kind="salary", current=100000, proposed=99000,
                            before=0, after=4, gain=4, percent=None)]
    assert salary_options([city("Москва", [None] * 25)], 100000, 5000) == []
    assert salary_options(results, 0, 5000) == []


def test_industry_requires_comparable_results_and_preserves_filters():
    filters = Filters("146", "43.647", "1-3 года")
    baseline = [city("Москва", [100000]), city("Казань", [])]
    broader = [city("Москва", [100000, 91000, 95000]), city("Казань", [95000, None])]
    calls = []

    def search(actual, cities):
        calls.append((actual, cities))
        return broader

    snapshot = SearchSnapshot(filters, baseline)
    for _ in range(2):
        result = industry_option(snapshot, 100000, 10000, search)
        assert result["gain"] == 3 and result["before"] == 1
    assert calls == [(replace(filters, sector=""), ["Москва", "Казань"])]
    snapshot.alternative = [broader[0], replace(broader[1], sj_note="Нет связи")]
    assert industry_option(snapshot, 0, 5000, search) is None
    snapshot.alternative = [broader[0], replace(broader[1], hh_complete=False)]
    assert industry_option(snapshot, 0, 5000, search) is None
    snapshot.alternative = [city("Москва", [None] * 7), broader[1]]
    assert industry_option(snapshot, 100000, 10000, search) is None


def test_suggestions_use_private_snapshot_and_reuse_checked_search(app, monkeypatch):
    filters = Filters("146", "43.647", "1-3 года")
    expected = {"job": filters.job, "sector": filters.sector, "experience": filters.experience}
    calls = []

    def search(actual, cities):
        calls.append(actual)
        return [city("Москва", [94000] * (4 if actual.sector else 10))]

    monkeypatch.setattr(showcase_api, "compare_cities", search)
    client = app.test_client()
    page = client.get("/navigator").text
    assert "Анализируем рынок труда" in page and 'id="seeker-recommendations"' in page
    assert 'id="seeker-feedback" hidden' in client.get("/navigator?mode=business").text
    assert 'id="seeker-feedback"' not in client.get("/analysis").text
    with client.session_transaction() as session:
        csrf = session["csrf"]
    main = client.post("/navigator/search", data={**expected, "csrf_token": csrf}).json
    body = {"snapshot": main["snapshot"], "salary": 100000, "tolerance": 5000, "csrf_token": csrf}
    assert client.post("/navigator/recommendations", data=body).json["items"][0]["gain"] == 4
    body.update(salary=0, industry=1)
    assert client.post("/navigator/recommendations", data=body).json["items"][0]["gain"] == 6
    applied = client.post("/navigator/search", data={**expected, "sector": "", "csrf_token": csrf,
                                                      "snapshot": main["snapshot"]}).json
    assert applied["rows"][0]["count"] == 10
    restored = client.post("/navigator/search", data={**expected, "csrf_token": csrf,
                                                       "snapshot": main["snapshot"]}).json
    assert restored["rows"][0]["count"] == 4
    assert calls == [filters, replace(filters, sector="")]

    other = app.test_client()
    other.get("/navigator")
    with other.session_transaction() as session:
        body["csrf_token"] = session["csrf"]
    assert other.post("/navigator/recommendations", data=body).status_code == 404


def test_missing_api_data_is_distinguished_from_empty_result(app, monkeypatch):
    client = app.test_client()
    client.get("/navigator")
    with client.session_transaction() as session:
        payload = {"job": "146", "csrf_token": session["csrf"]}
    for result, unavailable, limited in [
        (CityResult("Москва", [], hh_note="Не удалось связаться"), True, True),
        (city("Москва", []), False, False),
        (CityResult("Москва", [], hh_note="offline", sj_received=True), False, True),
        (city("Москва", [95000], note="SuperJob не отвечает"), False, True),
    ]:
        monkeypatch.setattr(showcase_api, "compare_cities", lambda *args: [result])
        response = client.post("/navigator/search", data=payload).json
        assert response["unavailable"] is unavailable and response["limited"] is limited
        assert bool(response["rows"]) is bool(result.vacancies)


def test_industry_recommendation_keeps_free_title_and_experience():
    filters = Filters(sector="47", experience="1-3 года", job_text="инженер по аэродинамике")
    snapshot = SearchSnapshot(filters, [city("Москва", [])])

    def search(actual, cities):
        assert actual == Filters(experience="1-3 года", job_text=filters.job_text)
        assert cities == ["Москва"]
        return [city("Москва", [100000] * 4)]

    assert industry_option(snapshot, 0, 5000, search)["gain"] == 4
