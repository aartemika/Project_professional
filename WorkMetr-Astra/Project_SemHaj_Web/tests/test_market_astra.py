from types import SimpleNamespace

import pandas as pd

from backend import market
from backend.api.live_city_search import CityResult, Vacancy


def sample():
    return {
        "vacancy_id": 1,
        "name": "Кассир",
        "area_name": "Москва",
        "collected_area_id": 1,
        "salary_mode": "MONTH",
        "salary_from": 100,
        "salary_to": 200,
        "gross": False,
        "currency": "RUR",
        "category": "Торговля",
        "experience": "Без опыта",
        "employment_form": "Полная занятость",
        "work_formats": "REMOTE,HYBRID",
        "snapshot_date": "2026-07-13",
        "salary_shown": True,
    }


def test_archive_pay():
    raw = pd.DataFrame(
        [
            {**sample(), "vacancy_id": i, **changes}
            for i, changes in enumerate(
                [
                    {},
                    {"gross": True},
                    {"salary_mode": "SHIFT"},
                    {"salary_mode": "FLY_IN_FLY_OUT"},
                    {"currency": "USD"},
                    {"gross": None},
                    {"salary_from": None},
                    {"salary_to": None},
                    {"area_name": "Казань"},
                    {"vacancy_id": 0},
                    {"salary_to": 20},
                ]
            )
        ]
    )
    data = market.prepare(raw)
    assert len(data) == 9
    assert sorted(data.pay.dropna()) == [100, 150, 200]
    assert market.stats(data)["median"] is None
    assert not market.summarize(data, ["Москва"])["hist"]


def test_filters_and_denominators():
    raw = pd.DataFrame(
        [
            {
                **sample(),
                "vacancy_id": i,
                "salary_from": i * 50000,
                "salary_to": None,
                "work_formats": "" if i == 1 else "REMOTE,HYBRID",
            }
            for i in range(1, 7)
        ]
    )
    data = market.prepare(raw)
    result = market.summarize(data, ["Москва", "Казань"])
    assert result["rows"][1]["median"] is None
    assert result["summary"]["median"] == 175000
    assert result["summary"]["known"] == result["summary"]["remote"] == 5
    assert sum(result["hist"]) == 6 and result["hist"][-1] == 1
    assert (
        len(market.select(data, {"q": "КАСС", "fmt": "REMOTE", "field": "Торговля"}))
        == 5
    )
    assert market.select(data, {"q": "кассир", "exp": "1-3 года"}).empty
    assert market.summarize(data.iloc[:0], ["Москва"])["summary"]["n"] == 0


def test_ratio_uses_all_cities():
    data = market.prepare(
        pd.DataFrame([{**sample(), "vacancy_id": i} for i in range(60)])
    )
    data.loc[data.index[:30], ["city", "field"]] = ["Казань", "Услуги"]
    assert (
        market.summarize(data, ["Москва"])["rows"][0]["fields"]["Торговля"]["ratio"]
        == 2
    )


def test_current_uses_matches_and_separates_sources():
    v = Vacancy("hh.ru", "Кассир", "", "Москва", None, "", 100000)
    sj = Vacancy("SuperJob", "Кассир", "", "Москва", None, "", 200000)
    city = CityResult(
        "Москва", [v] * 5 + [sj], hh_total=5, hh_count=5, extra=1, sj_received=True
    )
    matches = CityResult("Москва", [v] * 4 + [sj], market=city)
    snapshot = SimpleNamespace(
        results=[matches], filters=SimpleNamespace(label="Кассир")
    )
    result = market.current(snapshot)
    assert result["summary"]["count"] == 5 and result["summary"]["n"] == 4
    assert result["summary"]["median"] is None and result["sources"][0]["partial"]
    matches.vacancies = []
    assert market.current(snapshot)["summary"]["count"] == 0


def test_missing_dates_and_zero_response_baseline():
    from backend.services import competition_rows

    data = pd.DataFrame(
        {
            "city": ["Москва"] * 3,
            "responses": [0, 25, 42],
            "salary": [None] * 3,
            "publication_time": ["2026-07-12", "bad", "2026-08-03"],
            "snapshot_date": ["2026-07-13"] * 3,
        }
    )
    assert competition_rows(data)["rows"] == []
    data.loc[0, "responses"] = 2
    result = competition_rows(data)
    assert result["rows"][0]["count"] == 1 and result["rows"][0]["index"] == 100
