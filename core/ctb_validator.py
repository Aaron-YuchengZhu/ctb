"""P1-3: pre-flight structural validation of parsed CTB + Input.

Pure function (contract v1.8 §2.2): no IO, no exceptions for bad rows, and no
mutation of ``ctb`` / ``records`` / ``config``. It returns a ``ValidationResult``;
the orchestration layer owns fail-fast on ``ok=False``.

``ValidationResult`` lives here, not in ``core.models``: the frozen model module
covers §1.1–§1.9 only, and §2.2 is outside that set.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from core.models import CtbModel, InputRecord


@dataclass(frozen=True)
class ValidationResult:
    ok: bool
    errors: tuple[str, ...]
    warnings: tuple[str, ...]


def _get(obj, key: str, default=None):
    """Read a config field from a mapping or an object; never write to it."""
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _is_date(value) -> bool:
    if not isinstance(value, str) or not value:
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _is_nonneg_int(value) -> bool:
    """Q8: quantity is a non-negative integer (bool is not a quantity)."""
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return value >= 0
    if isinstance(value, float):
        return value.is_integer() and value >= 0
    return False


def validate(ctb: CtbModel, records: list[InputRecord], config) -> ValidationResult:
    """Validate preconditions; collect every issue instead of raising.

    Checks: material keys exist, periods agree, quantities are non-negative
    integers, the lock boundary is legal, and ``writable_from`` is not earlier
    than the CTB's structural boundary. Single-material problems are warnings
    (the algorithm handles them as conflicts); unsafe preconditions are errors.
    """
    errors: list[str] = []
    warnings: list[str] = []

    # Parser warnings already carried by the model stay in the same channel.
    warnings.extend(f"CTB 解析警告: {w}" for w in ctb.warnings)

    if not ctb.weeks:
        errors.append("CTB 无周列，无法定位可写区域，拒绝执行")

    # §1.8 / §3 / checklist G-D: lock boundary is authoritative config + guard.
    lock = _get(config, "lock_rule")
    if lock is None:
        excel = _get(config, "excel")
        lock = _get(excel, "lock_rule") if excel is not None else None

    if lock is None:
        errors.append("缺少锁定边界规则 lock_rule，无法判定可写区域，拒绝执行")
    else:
        mode = _get(lock, "mode")
        locked_through = _get(lock, "locked_through")
        writable_from = _get(lock, "writable_from")

        # Static enum check only; the parser's _lock_dates is the single place
        # that resolves boundaries. No legacy alias such as "config_date".
        if mode not in ("config_date_with_structural_guard", "derive_from_today", "period_first_week"):
            errors.append(f"锁定边界模式非法: {mode!r}，必须为三个枚举值之一")

        # In derive_from_today the configured dates are None — the parser owns
        # derivation and the structural guard, so skip date checks when absent.
        dates_ok = True
        for label, value in (
            ("locked_through", locked_through),
            ("writable_from", writable_from),
        ):
            if value is not None and not _is_date(value):
                errors.append(f"锁定边界 {label} 非法: {value!r}，必须为 YYYY-MM-DD 日期")
                dates_ok = False

        if dates_ok and locked_through is not None and writable_from is not None:
            if writable_from <= locked_through:
                errors.append(
                    f"writable_from ({writable_from}) 必须晚于 locked_through ({locked_through})"
                )

            # structural_boundary = 最靠右的锁定周（parser 依据 Demand 行结构填充 is_locked）。
            # 契约 §1.8：writable_from < structural_boundary → INVALID_INPUT。
            structural_boundary = max(
                (w.week_key for w in ctb.weeks if w.is_locked), default=None
            )
            if structural_boundary is not None and writable_from < structural_boundary:
                errors.append(
                    f"writable_from ({writable_from}) 早于结构边界 "
                    f"structural_boundary ({structural_boundary})，拒绝执行"
                )

    # Period consistency: one run has exactly one period, matching config.
    periods = {r.period for r in records}
    if len(periods) > 1:
        errors.append(f"Input 期次不一致: {sorted(periods)}")
    cfg_period = _get(config, "period")
    if cfg_period:
        mismatched = sorted(p for p in periods if p != cfg_period)
        if mismatched:
            errors.append(
                f"Input 期次 {mismatched} 与配置期次 {cfg_period!r} 不一致 (INVALID_INPUT)"
            )

    material_ids = set(ctb.materials)
    for r in records:
        if not r.period:
            errors.append(f"Input 第 {r.source_row} 行期次为空")
        if not _is_nonneg_int(r.qty):
            errors.append(
                f"Input 第 {r.source_row} 行数量非法: {r.qty!r}，必须是非负整数"
            )
        if r.material_id not in material_ids:
            warnings.append(
                f"Input 第 {r.source_row} 行物料 {r.material_id!r} 在 CTB 中不存在 "
                "(MATERIAL_NOT_FOUND)，算法将跳过该物料"
            )

    return ValidationResult(
        ok=not errors,
        errors=tuple(errors),
        warnings=tuple(warnings),
    )
