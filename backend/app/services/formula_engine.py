from __future__ import annotations

import ast
import math
import operator
import re
from typing import Any

from app.services.errors import FormulaError

ALLOWED_FUNCTIONS = {
    "IF",
    "IFS",
    "IFERROR",
    "AND",
    "OR",
    "NOT",
    "ABS",
    "ROUND",
    "ROUNDUP",
    "ROUNDDOWN",
    "CEILING",
    "FLOOR",
    "MAX",
    "MIN",
    "SQRT",
    "POWER",
    "INT",
    "TRUNC",
    "MOD",
    "SIGN",
    "SUM",
    "AVERAGE",
    "PRODUCT",
    "QUOTIENT",
    "EVEN",
    "ODD",
    "PI",
    "SIN",
    "COS",
    "TAN",
    "LN",
    "LOG",
    "LOG10",
    "EXP",
    "TRIM",
    "UPPER",
    "LOWER",
    "LEFT",
    "RIGHT",
    "MID",
    "LEN",
    "VALUE",
    "CONCAT",
    "CONCATENATE",
    "SUBSTITUTE",
    "REPLACE",
    "FIND",
    "SEARCH",
    "EXACT",
    "ISNUMBER",
    "ISTEXT",
    "ISBLANK",
    "TRUE",
    "FALSE",
}

_FORBIDDEN = re.compile(
    r"\b(INDIRECT|OFFSET|VLOOKUP|XLOOKUP|IMPORT|EXEC|EVAL|OPEN|__)\b",
    re.IGNORECASE,
)

_FUNC_CALL = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_IDENT = re.compile(r"[A-Za-z_\u4e00-\u9fff][A-Za-z0-9_\u4e00-\u9fff]*")


def _excel_round(number: float, digits: int = 0) -> float:
    # Excel-like ROUND half away from zero is complex; use banker's alternative via decimal-ish
    factor = 10 ** digits
    return math.floor(number * factor + 0.5) / factor if number >= 0 else math.ceil(number * factor - 0.5) / factor


def _roundup(number: float, digits: int = 0) -> float:
    factor = 10 ** digits
    return math.ceil(number * factor) / factor if number >= 0 else math.floor(number * factor) / factor


def _rounddown(number: float, digits: int = 0) -> float:
    factor = 10 ** digits
    return math.floor(number * factor) / factor if number >= 0 else math.ceil(number * factor) / factor


def _ceiling(number: float, significance: float = 1.0) -> float:
    if significance == 0:
        raise FormulaError("FORMULA_DIV_BY_ZERO", "CEILING significance 不能为 0")
    return math.ceil(number / significance) * significance


def _floor(number: float, significance: float = 1.0) -> float:
    if significance == 0:
        raise FormulaError("FORMULA_DIV_BY_ZERO", "FLOOR significance 不能为 0")
    return math.floor(number / significance) * significance


def _to_number(value: Any) -> float:
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    if value is None or value == "":
        raise FormulaError("FORMULA_TYPE_MISMATCH", "空值无法转为数值")
    try:
        return float(str(value).strip())
    except ValueError as exc:
        raise FormulaError("FORMULA_TYPE_MISMATCH", f"无法转为数值: {value}") from exc


def _truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if value is None or value == "":
        return False
    if isinstance(value, str):
        upper = value.strip().upper()
        if upper == "TRUE":
            return True
        if upper == "FALSE":
            return False
        try:
            return float(value) != 0
        except ValueError:
            return len(value) > 0
    return bool(value)


class _SafeEvaluator(ast.NodeVisitor):
    def __init__(self, variables: dict[str, Any]):
        self.variables = {k.casefold(): v for k, v in variables.items()}

    def visit(self, node: ast.AST) -> Any:  # type: ignore[override]
        method = "visit_" + node.__class__.__name__
        visitor = getattr(self, method, None)
        if visitor is None:
            raise FormulaError("FORMULA_INVALID", f"不支持的表达式结构: {node.__class__.__name__}")
        return visitor(node)

    def visit_Expression(self, node: ast.Expression) -> Any:
        return self.visit(node.body)

    def visit_Constant(self, node: ast.Constant) -> Any:
        return node.value

    def visit_Name(self, node: ast.Name) -> Any:
        key = node.id.casefold()
        if key == "true":
            return True
        if key == "false":
            return False
        if key not in self.variables:
            raise FormulaError("PARAM_MISSING", f"参数缺失或不存在: {node.id}")
        return self.variables[key]

    def visit_UnaryOp(self, node: ast.UnaryOp) -> Any:
        operand = self.visit(node.operand)
        if isinstance(node.op, ast.UAdd):
            return +_to_number(operand)
        if isinstance(node.op, ast.USub):
            return -_to_number(operand)
        if isinstance(node.op, ast.Not):
            return not _truthy(operand)
        raise FormulaError("FORMULA_INVALID", "不支持的一元运算")

    def visit_BinOp(self, node: ast.BinOp) -> Any:
        left = self.visit(node.left)
        right = self.visit(node.right)
        ops = {
            ast.Add: operator.add,
            ast.Sub: operator.sub,
            ast.Mult: operator.mul,
            ast.Div: operator.truediv,
            ast.Pow: operator.pow,
        }
        op_type = type(node.op)
        if op_type is ast.BitAnd:
            return f"{left}{right}"
        if op_type not in ops:
            raise FormulaError("FORMULA_INVALID", "不支持的二元运算")
        try:
            if op_type is ast.Div and _to_number(right) == 0:
                raise FormulaError("FORMULA_DIV_BY_ZERO", "除零错误")
            return ops[op_type](_to_number(left), _to_number(right))
        except FormulaError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise FormulaError("FORMULA_TYPE_MISMATCH", str(exc)) from exc

    def visit_Compare(self, node: ast.Compare) -> Any:
        left = self.visit(node.left)
        result = True
        for op, comparator in zip(node.ops, node.comparators):
            right = self.visit(comparator)
            if isinstance(op, ast.Eq):
                ok = self._eq(left, right)
            elif isinstance(op, ast.NotEq):
                ok = not self._eq(left, right)
            elif isinstance(op, ast.Gt):
                ok = _to_number(left) > _to_number(right)
            elif isinstance(op, ast.GtE):
                ok = _to_number(left) >= _to_number(right)
            elif isinstance(op, ast.Lt):
                ok = _to_number(left) < _to_number(right)
            elif isinstance(op, ast.LtE):
                ok = _to_number(left) <= _to_number(right)
            else:
                raise FormulaError("FORMULA_INVALID", "不支持的比较运算")
            if not ok:
                result = False
                break
            left = right
        return result

    def _eq(self, left: Any, right: Any) -> bool:
        try:
            return _to_number(left) == _to_number(right)
        except FormulaError:
            return str(left).casefold() == str(right).casefold()

    def visit_BoolOp(self, node: ast.BoolOp) -> Any:
        if isinstance(node.op, ast.And):
            return all(_truthy(self.visit(v)) for v in node.values)
        if isinstance(node.op, ast.Or):
            return any(_truthy(self.visit(v)) for v in node.values)
        raise FormulaError("FORMULA_INVALID", "不支持的逻辑运算")

    def visit_Call(self, node: ast.Call) -> Any:
        if not isinstance(node.func, ast.Name):
            raise FormulaError("FORMULA_INVALID", "仅支持白名单函数调用")
        name = node.func.id.upper()
        if name not in ALLOWED_FUNCTIONS:
            raise FormulaError("FORMULA_INVALID", f"函数不在白名单: {name}")
        if name == "IF":
            if len(node.args) < 2:
                raise FormulaError("FORMULA_INVALID", "IF 参数不足")
            cond = _truthy(self.visit(node.args[0]))
            if cond:
                return self.visit(node.args[1])
            return self.visit(node.args[2]) if len(node.args) > 2 else False
        if name == "IFS":
            if len(node.args) < 2 or len(node.args) % 2:
                raise FormulaError("FORMULA_INVALID", "IFS 需要成对的条件和结果")
            for idx in range(0, len(node.args), 2):
                if _truthy(self.visit(node.args[idx])):
                    return self.visit(node.args[idx + 1])
            raise FormulaError("FORMULA_INVALID", "IFS 没有满足的条件")
        if name == "IFERROR":
            if not node.args:
                raise FormulaError("FORMULA_INVALID", "IFERROR 参数不足")
            try:
                return self.visit(node.args[0])
            except FormulaError:
                return self.visit(node.args[1]) if len(node.args) > 1 else ""
        if name == "TRUE":
            return True
        if name == "FALSE":
            return False
        if name == "PI":
            return math.pi
        args = [self.visit(a) for a in node.args]
        return self._call(name, args)

    def _call(self, name: str, args: list[Any]) -> Any:
        if name == "IF":
            if len(args) < 2:
                raise FormulaError("FORMULA_INVALID", "IF 参数不足")
            cond = _truthy(args[0])
            return args[1] if cond else (args[2] if len(args) > 2 else False)
        if name == "AND":
            return all(_truthy(a) for a in args)
        if name == "OR":
            return any(_truthy(a) for a in args)
        if name == "NOT":
            return not _truthy(args[0] if args else False)
        if name == "ABS":
            return abs(_to_number(args[0]))
        if name == "ROUND":
            digits = int(_to_number(args[1])) if len(args) > 1 else 0
            return _excel_round(_to_number(args[0]), digits)
        if name == "ROUNDUP":
            digits = int(_to_number(args[1])) if len(args) > 1 else 0
            return _roundup(_to_number(args[0]), digits)
        if name == "ROUNDDOWN":
            digits = int(_to_number(args[1])) if len(args) > 1 else 0
            return _rounddown(_to_number(args[0]), digits)
        if name == "CEILING":
            sig = _to_number(args[1]) if len(args) > 1 else 1.0
            return _ceiling(_to_number(args[0]), sig)
        if name == "FLOOR":
            sig = _to_number(args[1]) if len(args) > 1 else 1.0
            return _floor(_to_number(args[0]), sig)
        if name == "MAX":
            return max(_to_number(a) for a in args)
        if name == "MIN":
            return min(_to_number(a) for a in args)
        if name == "SQRT":
            n = _to_number(args[0])
            if n < 0:
                raise FormulaError("FORMULA_TYPE_MISMATCH", "SQRT 参数不能为负")
            return math.sqrt(n)
        if name == "POWER":
            return _to_number(args[0]) ** _to_number(args[1])
        if name == "TRIM":
            return str(args[0]).strip()
        if name == "UPPER":
            return str(args[0]).upper()
        if name == "LOWER":
            return str(args[0]).lower()
        if name == "LEFT":
            text = str(args[0])
            n = int(_to_number(args[1])) if len(args) > 1 else 1
            return text[:n]
        if name == "RIGHT":
            text = str(args[0])
            n = int(_to_number(args[1])) if len(args) > 1 else 1
            return text[-n:] if n else ""
        if name == "MID":
            text = str(args[0])
            start = int(_to_number(args[1])) - 1
            length = int(_to_number(args[2])) if len(args) > 2 else len(text)
            return text[max(start, 0) : max(start, 0) + length]
        if name == "LEN":
            return len(str(args[0]))
        if name == "VALUE":
            return _to_number(args[0])
        if name == "INT":
            return math.floor(_to_number(args[0]))
        if name == "TRUNC":
            number = _to_number(args[0])
            digits = int(_to_number(args[1])) if len(args) > 1 else 0
            factor = 10 ** digits
            truncated = math.trunc(number * factor) / factor
            return truncated
        if name == "MOD":
            divisor = _to_number(args[1])
            if divisor == 0:
                raise FormulaError("FORMULA_DIV_BY_ZERO", "MOD 除数不能为 0")
            return _to_number(args[0]) % divisor
        if name == "SIGN":
            number = _to_number(args[0])
            return 0 if number == 0 else (1 if number > 0 else -1)
        if name == "SUM":
            return sum(_to_number(a) for a in args)
        if name == "AVERAGE":
            if not args:
                raise FormulaError("FORMULA_INVALID", "AVERAGE 参数不足")
            return sum(_to_number(a) for a in args) / len(args)
        if name == "PRODUCT":
            result = 1.0
            for a in args:
                result *= _to_number(a)
            return result
        if name == "QUOTIENT":
            divisor = _to_number(args[1])
            if divisor == 0:
                raise FormulaError("FORMULA_DIV_BY_ZERO", "QUOTIENT 除数不能为 0")
            return math.trunc(_to_number(args[0]) / divisor)
        if name == "EVEN":
            number = _to_number(args[0])
            sign = -1 if number < 0 else 1
            value = math.ceil(abs(number))
            if value % 2:
                value += 1
            return sign * value
        if name == "ODD":
            number = _to_number(args[0])
            sign = -1 if number < 0 else 1
            value = math.ceil(abs(number))
            if value % 2 == 0:
                value += 1
            return sign * value
        if name == "SIN":
            return math.sin(_to_number(args[0]))
        if name == "COS":
            return math.cos(_to_number(args[0]))
        if name == "TAN":
            return math.tan(_to_number(args[0]))
        if name == "LN":
            number = _to_number(args[0])
            if number <= 0:
                raise FormulaError("FORMULA_TYPE_MISMATCH", "LN 参数必须大于 0")
            return math.log(number)
        if name == "LOG10":
            number = _to_number(args[0])
            if number <= 0:
                raise FormulaError("FORMULA_TYPE_MISMATCH", "LOG10 参数必须大于 0")
            return math.log10(number)
        if name == "LOG":
            number = _to_number(args[0])
            base = _to_number(args[1]) if len(args) > 1 else 10.0
            if number <= 0 or base <= 0 or base == 1:
                raise FormulaError("FORMULA_TYPE_MISMATCH", "LOG 参数无效")
            return math.log(number, base)
        if name == "EXP":
            return math.exp(_to_number(args[0]))
        if name in {"CONCAT", "CONCATENATE"}:
            return "".join("" if a is None else str(a) for a in args)
        if name == "SUBSTITUTE":
            text = str(args[0])
            old = str(args[1])
            new = str(args[2])
            if len(args) > 3:
                instance = int(_to_number(args[3]))
                start = 0
                found = 0
                while True:
                    pos = text.find(old, start)
                    if pos < 0:
                        return text
                    found += 1
                    if found == instance:
                        return text[:pos] + new + text[pos + len(old) :]
                    start = pos + max(len(old), 1)
            return text.replace(old, new)
        if name == "REPLACE":
            text = str(args[0])
            start = max(int(_to_number(args[1])) - 1, 0)
            count = int(_to_number(args[2]))
            return text[:start] + str(args[3]) + text[start + count :]
        if name == "FIND":
            pos = str(args[1]).find(str(args[0]), int(_to_number(args[2])) - 1 if len(args) > 2 else 0)
            if pos < 0:
                raise FormulaError("FORMULA_INVALID", "FIND 未找到文本")
            return pos + 1
        if name == "SEARCH":
            haystack = str(args[1]).casefold()
            needle = str(args[0]).casefold()
            start = int(_to_number(args[2])) - 1 if len(args) > 2 else 0
            pos = haystack.find(needle, start)
            if pos < 0:
                raise FormulaError("FORMULA_INVALID", "SEARCH 未找到文本")
            return pos + 1
        if name == "EXACT":
            return str(args[0]) == str(args[1])
        if name == "ISNUMBER":
            try:
                _to_number(args[0])
                return not isinstance(args[0], bool)
            except FormulaError:
                return False
        if name == "ISTEXT":
            return isinstance(args[0], str)
        if name == "ISBLANK":
            return args[0] is None or args[0] == ""
        raise FormulaError("FORMULA_INVALID", f"未实现函数: {name}")


def validate_formula_whitelist(formula: str) -> None:
    if not formula or not str(formula).strip():
        return
    text = str(formula).strip()
    if text.startswith("="):
        text = text[1:]
    if _FORBIDDEN.search(text):
        raise FormulaError("FORMULA_INVALID", "公式包含禁止函数或不安全标识")
    for match in _FUNC_CALL.finditer(text):
        name = match.group(1).upper()
        if name not in ALLOWED_FUNCTIONS:
            raise FormulaError("FORMULA_INVALID", f"函数不在白名单: {name}")


def _preprocess_excel_formula(formula: str) -> str:
    text = formula.strip()
    if text.startswith("="):
        text = text[1:]
    # Excel <> to !=
    text = text.replace("<>", "!=")
    # Excel power ^ → Python **
    text = text.replace("^", "**")
    # Excel equality = → Python == (avoid touching != <= >= ==)
    text = re.sub(r"(?<![!<>=])=(?![=])", "==", text)
    return text


def _coerce_param_values(params: dict[str, Any]) -> dict[str, Any]:
    coerced: dict[str, Any] = {}
    for key, value in params.items():
        if isinstance(value, (int, float, bool)):
            coerced[key] = value
            continue
        if value is None:
            coerced[key] = ""
            continue
        s = str(value).strip()
        if s.upper() == "TRUE":
            coerced[key] = True
        elif s.upper() == "FALSE":
            coerced[key] = False
        else:
            try:
                if re.fullmatch(r"-?\d+", s):
                    coerced[key] = int(s)
                elif re.fullmatch(r"-?\d+\.\d+", s):
                    coerced[key] = float(s)
                else:
                    coerced[key] = s
            except ValueError:
                coerced[key] = s
    return coerced


def evaluate_formula(formula: str, params: dict[str, Any]) -> Any:
    validate_formula_whitelist(formula)
    text = _preprocess_excel_formula(formula)
    if text == "":
        return None
    variables = _coerce_param_values(params)
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as exc:
        raise FormulaError("FORMULA_INVALID", f"公式语法错误: {exc}") from exc
    return _SafeEvaluator(variables).visit(tree)


def evaluate_enable_condition(formula: str | None, params: dict[str, Any]) -> bool:
    """PRD: TRUE/nonzero => enable; FALSE/0/empty => skip; error => raise."""
    if formula is None or str(formula).strip() == "":
        return True
    value = evaluate_formula(formula, params)
    if value is None or value == "":
        return False
    return _truthy(value)


def evaluate_qty_formula(formula: str, params: dict[str, Any]) -> float:
    value = evaluate_formula(formula, params)
    try:
        qty = _to_number(value)
    except FormulaError as exc:
        raise FormulaError("QTY_INVALID", f"用量结果非法: {value}") from exc
    if qty < 0:
        raise FormulaError("QTY_INVALID", f"用量不能为负数: {qty}")
    return qty