from dataclasses import replace
import pytest
from backend.api import hiring, live_city_search as live
from backend.selection_pdf import make_pdf
from test_system import app


@pytest.mark.parametrize("text,skill,ok", [
    ("JavaScript", "js", True), ("JavaScript", "Java", False),
    ("1С:Бухгалтерия", "1c", True), ("Python", "питон", True),
    ("C++", "C", False), ("Postgres", "PostgreSQL", True), ("MySQL", "SQL", False),
])
def test_business_skill(text, skill, ok):
    assert hiring.mentions_skill(text, skill) is ok


@pytest.mark.parametrize("hours,intern,low,expected", [
    ("8", False, 90000, True), ("6", False, 90000, False),
    ("8", True, 90000, False), ("8", False, 101000, False),
])
def test_distinct_jobs(hours, intern, low, expected):
    a = live.Vacancy("hh.ru", "Повар", "Кафе Луна", "Москва", None, "",
                     attributes=((), None, False, ("8",)), pay_band=("RUB", None, 100000, None))
    b = replace(a, source="SuperJob", attributes=((), None, intern, (hours,)),
                pay_band=("RUB", low, None, None))
    assert live.same_opening(a, b) is expected
    assert live.same_opening(b, a) is expected


def test_business_pdf_order(monkeypatch):
    from backend import selection_pdf as pdf
    seen = []
    original = pdf.SimpleDocTemplate.build
    def track(self, story, **kwargs):
        for item in story:
            key = getattr(item, "text", type(item).__name__)
            item._audit = key
        return original(self, story, **kwargs)
    def mark(self, item):
        if hasattr(item, "_audit"):
            seen.append((self.page, item._audit))
    monkeypatch.setattr(pdf.SimpleDocTemplate, "build", track)
    monkeypatch.setattr(pdf.SimpleDocTemplate, "afterFlowable", mark)
    rows = [["Нижний Новгород *", "2 из 2", "100", "300 000 ₽"] for _ in range(9)]
    charts = [dict(title=name, note="Итог", rows=[[r[0], 300000] for r in rows])
              for name in ("Количество", "Бюджет")]
    result = make_pdf(dict(mode="team", sections=[["План","Повар"],["Вывод", *(["Данные " * 16]*5)]],
                           cities=rows, charts=charts))
    assert result.read(4) == b"%PDF"
    assert (1, "Drawing") in seen and (2, "Повар") in seen
    assert (1, "Количество") not in seen and (1, "Бюджет") in seen
    with pytest.raises(ValueError):
        make_pdf(dict(mode="team", sections=[["А","а"],["Б","б"]], cities=[[1]]))


@pytest.mark.parametrize("title,expected", [
    ("C# разработчик", False), ("C разработчик", False), ("C++ разработчик", True),
])
def test_technology_in_job_title(title, expected):
    a = live.Vacancy("hh.ru", "C++ разработчик", "Студия", "Москва", None, "")
    assert live.same_opening(a, replace(a, source="SuperJob", title=title)) is expected


def test_seeker_report_endpoint(app):
    import json
    client = app.test_client()
    client.get("/navigator")
    with client.session_transaction() as state:
        csrf = state["csrf"]
    payload = dict(mode="seeker", sections=[["Параметры", "Повар"], ["Вывод", "Москва"]],
                   charts=[dict(title="Число подходящих объявлений", note="Из проверенных",
                                rows=[["Москва (5 из 16)", 5], ["Казань", None]])])
    response = client.post("/navigator/report.pdf", data=dict(csrf_token=csrf, snapshot=json.dumps(payload)))
    assert response.status_code == 200 and response.data.startswith(b"%PDF")
