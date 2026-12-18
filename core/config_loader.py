"""Load config.yaml into the frozen dataclasses defined in core.models (P1-7a/7b).

Public API::

    load_config(path: str | Path) -> dict[str, object]

Returned dict keys: "ctb", "input", "roll_forward" (plus "raw" for the parsed
YAML mapping, so output/logging/period sections stay accessible to downstream
workers without a second parse). Invalid configuration raises
InvalidInputError -> INVALID_INPUT (exit code 3), never a silent default.

Core may only depend on stdlib + openpyxl + PyYAML, so no project-level error
module is imported here; InvalidInputError is defined locally.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from core.models import (
    CtbParseConfig,
    DemandMarker,
    InputParseConfig,
    LockBoundaryRule,
    RollForwardRules,
)


class CTBError(Exception):
    """Business error base class (contract §DEVELOPMENT_CONSTRAINTS §7)."""


class InvalidInputError(CTBError):
    """Configuration/input rejected at startup -> INVALID_INPUT."""


_LOCK_MODES = ("config_date_with_structural_guard", "derive_from_today", "period_first_week")
_SCOPES = ("input_present_only", "all_ctb_weeks")


def _mapping(value: Any, path: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise InvalidInputError(f"配置段缺失或类型错误: {path}（应为映射）")
    return value


def _section(data: dict[str, Any], key: str) -> dict[str, Any]:
    if key not in data:
        raise InvalidInputError(f"配置段缺失: {key}")
    return _mapping(data[key], key)


def _require(mapping: dict[str, Any], key: str, typ: type, path: str) -> Any:
    if key not in mapping:
        raise InvalidInputError(f"配置缺键: {path}.{key}")
    value = mapping[key]
    # bool is a subclass of int: an int-typed key must reject True/False.
    ok = isinstance(value, typ) and not (typ is int and isinstance(value, bool))
    if typ is str:
        ok = ok and value != ""
    if not ok:
        raise InvalidInputError(
            f"配置类型错误: {path}.{key}，期望 {typ.__name__}，实际 {type(value).__name__}"
        )
    return value


def _nullable_str(mapping: dict[str, Any], key: str, path: str) -> str | None:
    if key not in mapping:
        raise InvalidInputError(f"配置缺键: {path}.{key}")
    value = mapping[key]
    if value is not None and not isinstance(value, str):
        raise InvalidInputError(f"配置类型错误: {path}.{key}，期望 str 或 null")
    return value


def _date(value: str, fmt: str, path: str) -> None:
    try:
        datetime.strptime(value, fmt)
    except ValueError as exc:
        raise InvalidInputError(f"配置日期不符合 {fmt}: {path}={value!r}") from exc


def load_config(path: str | Path) -> dict[str, object]:
    """Parse a contract v1.8 config.yaml and return frozen config objects.

    Raises InvalidInputError on any missing key, wrong type, unsupported lock
    mode, malformed date, or lock boundary ordering violation.
    """
    cfg_path = Path(path)
    try:
        text = cfg_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise InvalidInputError(f"配置文件不可读: {cfg_path}") from exc
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise InvalidInputError(f"配置文件不是合法 YAML: {cfg_path}") from exc
    data = _mapping(data, str(cfg_path))

    excel = _section(data, "excel")
    inp = _section(data, "input")
    roll = _section(data, "roll_forward")
    # period/output/logging are part of §3 and must exist even though their
    # consumers land in other phases.
    _section(data, "period")
    _section(data, "output")
    _section(data, "logging")

    excel_fmt = _require(excel, "week_header_format", str, "excel")
    marker = _mapping(excel.get("demand_marker"), "excel.demand_marker")
    demand_marker = DemandMarker(
        label_col_offset=_require(marker, "label_col_offset", int, "excel.demand_marker"),
        value=_require(marker, "value", str, "excel.demand_marker"),
        group_size=_require(marker, "group_size", int, "excel.demand_marker"),
    )

    lock = _mapping(excel.get("lock_rule"), "excel.lock_rule")
    mode = _require(lock, "mode", str, "excel.lock_rule")
    # Static enum check only: the parser owns the single mode branch that
    # resolves lock boundaries. No alias such as "config_date".
    if mode not in _LOCK_MODES:
        raise InvalidInputError(
            f"excel.lock_rule.mode 必须是 {_LOCK_MODES!r} 之一，实际为 {mode!r}"
        )
    on_missing = _require(lock, "on_missing", str, "excel.lock_rule")
    # Dates are validated generically (shapes + ordering). Only the parser
    # resolves what they mean per mode — including the derive-mode rule that
    # they must be null. This layer never computes a lock boundary.
    locked_through = _nullable_str(lock, "locked_through", "excel.lock_rule")
    writable_from = _nullable_str(lock, "writable_from", "excel.lock_rule")
    for label, value in (
        ("locked_through", locked_through),
        ("writable_from", writable_from),
    ):
        if value is not None:
            _date(value, excel_fmt, f"excel.lock_rule.{label}")
    if (
        locked_through is not None
        and writable_from is not None
        and writable_from <= locked_through
    ):
        raise InvalidInputError("excel.lock_rule.writable_from 必须晚于 locked_through")
    lock_rule = LockBoundaryRule(
        mode=mode,
        locked_through=locked_through,
        writable_from=writable_from,
        on_missing=on_missing,
    )

    ctb_config = CtbParseConfig(
        sheet_name=_nullable_str(excel, "sheet_name", "excel"),
        header_row=_require(excel, "header_row", int, "excel"),
        material_col=_require(excel, "material_col", int, "excel"),
        week_header_format=excel_fmt,
        demand_marker=demand_marker,
        lock_rule=lock_rule,
    )

    input_fmt = _require(inp, "day_header_format", str, "input")
    take_types = _require(inp, "take_types", list, "input")
    if not all(isinstance(t, str) and t for t in take_types):
        raise InvalidInputError("input.take_types 必须为非空字符串列表")
    person_keys = inp.get("person_header_keywords", ["要货人"])
    if not isinstance(person_keys, list) or not all(
        isinstance(t, str) and t for t in person_keys
    ):
        raise InvalidInputError("input.person_header_keywords 必须为非空字符串列表")
    input_config = InputParseConfig(
        sheet_name=_nullable_str(inp, "sheet_name", "input"),
        material_col=_require(inp, "material_col", int, "input"),
        type_col=_require(inp, "type_col", int, "input"),
        total_col=_require(inp, "total_col", int, "input"),
        day_col_start=_require(inp, "day_col_start", int, "input"),
        day_col_end=_require(inp, "day_col_end", int, "input"),
        day_header_format=input_fmt,
        take_types=frozenset(take_types),
        period_from=_require(inp, "period_from", str, "input"),
        person_header_keywords=tuple(person_keys),
    )

    roll_rules = RollForwardRules(
        direction=_require(roll, "direction", str, "roll_forward"),
        week_start=_require(roll, "week_start", str, "roll_forward"),
        boundary_overflow=_require(roll, "boundary_overflow", str, "roll_forward"),
        allow_zero_write=_require(roll, "allow_zero_write", bool, "roll_forward"),
        require_integer=_require(roll, "require_integer", bool, "roll_forward"),
        take_type=_require(roll, "take_type", str, "roll_forward"),
        scope=_require(roll, "scope", str, "roll_forward"),
    )
    if roll_rules.scope not in _SCOPES:
        raise InvalidInputError(
            f"roll_forward.scope 必须是 {_SCOPES!r} 之一，实际为 {roll_rules.scope!r}"
        )

    # v1.10: 固定交付副本的两键（periodic_run 读，不再硬编码中文路径）。
    output = _section(data, "output")
    delivery_dir = _require(output, "delivery_dir", str, "output")
    delivery_name = _require(output, "delivery_name", str, "output")

    return {
        "ctb": ctb_config,
        "input": input_config,
        "roll_forward": roll_rules,
        "delivery_dir": delivery_dir,
        "delivery_name": delivery_name,
        "raw": data,
    }
