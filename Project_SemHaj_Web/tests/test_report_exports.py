import pytest
from backend.selection_pdf import make_pdf, chart_blocks


def test_seeker_table_and_special_characters():
    report = dict(mode="seeker", sections=[["Параметры", "R&D <Python>"], ["Вывод", "Москва"]],
                  ranking=[["Москва", "80 из 100", "20", "9 из 17", "Нет данных"]])
    assert make_pdf(report).getvalue().startswith(b"%PDF")
    report["ranking"][0].pop()
    with pytest.raises(ValueError):
        make_pdf(report)


def test_single_budget_chart_and_unknown_pay():
    chart = dict(title="Бюджет", note="", unit=" ₽", rows=[["Казань", None], ["Москва", 125000]])
    drawing = list(chart_blocks([chart], budget_only=True))[-1]
    labels = [getattr(item, "text", "") for item in drawing.contents]
    assert "нет данных" in labels and "125 000 ₽" in labels
    chart["rows"] = [["Казань", None]]
    assert "недостаточно" in list(chart_blocks([chart]))[-1].text


def test_archive_four_charts_and_invalid_ratio():
    chart = dict(title="Удалённо", note="", unit="%", rows=[["Казань", 10.15]])
    assert make_pdf(dict(mode="archive", sections=[["Города", "Казань"]], charts=[chart]*4)).read(4) == b"%PDF"
    chart["rows"][0][1] = 101
    with pytest.raises(ValueError):
        list(chart_blocks([chart]))
