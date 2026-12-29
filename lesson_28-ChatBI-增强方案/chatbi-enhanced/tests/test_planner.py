import pytest

from chatbi.agent.planner import _align_category, _ground_tables


class _Hit:
    def __init__(self, metadata):
        self.metadata = metadata


class _Bundle:
    def __init__(self, entities):
        self.entities = entities


def test_planner_rejects_plan_with_no_allowed_tables():
    with pytest.raises(ValueError):
        _ground_tables(
            {"tables": ["invented_table"]},
            ["orders", "order_items"],
            fallback_to_allowed=False,
        )


def test_planner_fallback_can_use_allowed_tables():
    plan = _ground_tables(
        {"tables": []},
        ["orders", "order_items"],
    )
    assert plan["tables"] == ["orders", "order_items"]


def test_category_alias_is_not_replaced_by_unrelated_database_value():
    bundle = _Bundle(
        [_Hit({"kind": "db_value", "column": "category_name", "canonical": "电子产品"})]
    )
    assert _align_category({"category": "手机"}, bundle) == "手机"
