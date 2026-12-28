from app.delivery.m24_report.block_assembler import plain_rows


def test_a_chart_shown_as_a_table_is_readable():
    rows = [{"firm": "f3", "score": 0.9999999999999976, "low": 0.15000000000000002, "level": 3, "name": "Synthetic 03"}]
    names = {"name": "Firm", "score": "Cost score", "low": "Low end"}
    assert plain_rows(rows, names) == [{"Firm": "Synthetic 03", "Cost score": "1.00", "Low end": "0.15", "level": 3}]
