from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class ParamParseResult:
    params: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None


_PAIR_SPLIT = re.compile(r"\s*\|\s*")


def parse_param_column(raw: str | None) -> ParamParseResult:
    """Parse `name：value | name:value` into a dict.

    Rules (PRD):
    - Separator between pairs: |
    - Key/value separator: ： or :
    - Duplicate keys: later wins + warning
    - Pipe inside value: not supported in phase 1
    """
    result = ParamParseResult()
    if raw is None:
        return result
    text = str(raw).strip()
    if not text:
        return result

    # Detect ambiguous pipe-in-value: more colons than expected is hard;
    # PRD: value containing | is unsupported — if a segment has no colon, fail.
    parts = _PAIR_SPLIT.split(text)
    for part in parts:
        part = part.strip()
        if not part:
            continue
        if "：" in part:
            key, _, value = part.partition("：")
        elif ":" in part:
            key, _, value = part.partition(":")
        else:
            result.error_code = "PARAM_PARSE_PIPE_IN_VALUE"
            result.error_message = f"参数片段缺少键值分隔符（可能值中含 |）: {part}"
            return result
        key = key.strip()
        value = value.strip()
        if not key:
            result.error_code = "ROW_INVALID"
            result.error_message = f"参数名为空: {part}"
            return result
        # Normalize key case for storage: keep original casing of first wins? PRD: case-insensitive match.
        # Store canonical lower for lookup, but preserve display via original key in warning msgs.
        canon = key.casefold()
        existing = next((k for k in result.params if k.casefold() == canon), None)
        if existing is not None:
            result.warnings.append(f"重复参数名 {key}，后者覆盖前者")
            del result.params[existing]
        result.params[key] = value
    return result


def params_casefold_map(params: dict[str, str]) -> dict[str, str]:
    return {k.casefold(): v for k, v in params.items()}