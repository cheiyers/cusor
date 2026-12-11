from app.services.errors import FormulaError
from app.services.formula_engine import evaluate_enable_condition, evaluate_formula, validate_formula_whitelist
from app.services.param_parser import parse_param_column
import pytest


def test_basic_math():
    assert evaluate_formula("长度*宽度*密度", {"长度": 10, "宽度": 2, "密度": 0.5}) == 10.0


def test_if_enable():
    assert evaluate_enable_condition('IF(材质="不锈钢",1,0)', {"材质": "不锈钢"}) is True
    assert evaluate_enable_condition('IF(材质="不锈钢",1,0)', {"材质": "铝合金"}) is False


def test_nested_formulas():
    params = {"长度": 10, "宽度": 2, "密度": 0.5, "材质": "不锈钢"}
    assert evaluate_formula('IF(AND(长度>0, 宽度>0), ROUND(长度*宽度*密度, 2), 0)', params) == 10.0
    assert evaluate_formula('IF(材质="铝合金", 长度/0, MAX(MIN(长度, 宽度), 1))', params) == 2
    assert evaluate_formula('ROUND(SUM(长度, 宽度)*密度, 1)', params) == 6.0
    assert evaluate_formula('材质&"-"&厚度', {**params, "厚度": 3}) == "不锈钢-3"
    assert evaluate_formula('IFERROR(长度/0, AVERAGE(长度, 宽度))', params) == 6.0
    assert evaluate_formula('IFS(长度>20, 1, 长度>5, INT(长度/3), TRUE, 0)', params) == 3


def test_added_functions():
    assert evaluate_formula("MOD(10, 3)", {}) == 1
    assert evaluate_formula("PRODUCT(2, 3, 4)", {}) == 24
    assert evaluate_formula('CONCAT("A", "B", 2)', {}) == "AB2"
    assert evaluate_formula('SEARCH("钢", "不锈钢")', {}) == 3
    assert evaluate_formula("EVEN(3)", {}) == 4
    assert evaluate_formula("ODD(3)", {}) == 3


def test_whitelist_rejects_indirect():
    with pytest.raises(FormulaError) as ei:
        validate_formula_whitelist("INDIRECT(A1)")
    assert ei.value.code == "FORMULA_INVALID"


def test_param_parse():
    r = parse_param_column("长度：10 | 宽度:20 | 密度：0.5")
    assert r.error_code is None
    assert r.params["长度"] == "10"
    assert r.params["宽度"] == "20"


def test_param_pipe_in_value_fails():
    r = parse_param_column("长度：10|20 | 宽度：3")
    # first segment ok length=10, second segment "20" has no colon -> error
    assert r.error_code == "PARAM_PARSE_PIPE_IN_VALUE"