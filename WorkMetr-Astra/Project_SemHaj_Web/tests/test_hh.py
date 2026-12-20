"""Проверка кэша и перехода на следующую страницу поиска hh.ru."""

from urllib.parse import parse_qs, urlsplit

from backend import hh_client
from test_system import app, browser_login


def test_hh_search_caches_by_city_and_page(app, monkeypatch):
    requests = []
    now = [1000.0]
    monkeypatch.setattr(hh_client, "_cache", {})
    monkeypatch.setattr(hh_client, "_retry_after", 0.0)
    monkeypatch.setattr(hh_client, "monotonic", lambda: now[0])
    monkeypatch.setattr(hh_client, "application_token", lambda: "test-hh-secret")

    def fake_request(path, *, token):
        requests.append(path)
        assert token == "test-hh-secret"
        if path == "/areas/113":
            return {"areas": [{"name": "Казань", "id": "88", "areas": []}]}
        params = parse_qs(urlsplit(path).query)
        assert params["area"] == ["88"]
        assert params["text"] == ["Welder"]
        assert params["order_by"] == ["salary_desc"]
        page = params["page"][0]
        return {"found": 25, "pages": 2, "items": [{
            "name": f"Welder {page}",
            "area": {"name": "Казань"},
            "alternate_url": "https://hh.ru/vacancy/123",
            "salary_range": {"from": 90000, "currency": "RUR", "gross": False},
        }]}

    monkeypatch.setattr(hh_client, "request_json", fake_request)
    client = app.test_client()
    browser_login(client)
    search_url = "/live-vacancies?search=1&source=hh&keyword=Welder&town=Казань"
    first = client.get(search_url)
    assert first.status_code == 200
    assert "Welder 0" in first.text and "от 90 000 ₽" in first.text
    assert "test-hh-secret" not in first.text
    assert client.get(search_url).status_code == 200
    assert len(requests) == 2  # Справочник городов и первая страница.

    second = client.get("/live-vacancies/more?source=hh&keyword=Welder&town=Казань&page=1")
    assert second.status_code == 200
    assert "Welder 1" in second.json["html"]
    assert second.json["has_more"] is False
    assert len(requests) == 3

    now[0] += hh_client.CACHE_SECONDS
    assert client.get(search_url).status_code == 200
    assert len(requests) == 4  # Выдача устарела, справочник ещё действует.
