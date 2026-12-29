from chatbi.fewshot.proper_nouns import _format_alias_match


def test_jiang_zhe_hu_alias_expands_to_region_values():
    result = _format_alias_match("江浙沪")

    assert result is not None
    assert "浙江, 江苏, 上海" in result
    assert "`customers`.`province` IN ('浙江', '江苏', '上海')" in result
    assert (
        "`orders`.`shipping_province` IN ('浙江', '江苏', '上海')"
        in result
    )


def test_unknown_proper_noun_falls_back_to_vector_search():
    assert _format_alias_match("华威") is None
