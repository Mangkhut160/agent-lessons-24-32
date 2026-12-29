from decimal import Decimal

from chatbi.evaluation.runner import execution_match, normalize_rows


def test_normalize_rows_ignores_column_aliases_and_order():
    rows = [
        {"sales": Decimal("10.00"), "category": "A"},
        {"sales": Decimal("20.00"), "category": "B"},
    ]
    reordered = [
        {"label": "B", "value": 20.0},
        {"label": "A", "value": 10},
    ]
    assert normalize_rows(rows) == normalize_rows(reordered)
    assert execution_match(rows, reordered)


def test_execution_match_rejects_different_values():
    assert not execution_match(
        [{"value": 10}],
        [{"value": 11}],
    )


def test_execution_match_allows_extra_requested_metrics():
    assert execution_match(
        [{"total": Decimal("941075.06")}],
        [{"gmv": Decimal("941075.06"), "order_count": 479}],
    )
