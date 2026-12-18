"""v1.11 rules: first-week lock boundary (period_first_week) and first-week stacking.

Spec: docs/V1_11_RULE_SPEC.md.
- lock: writable_from = F (period), locked_through = F - 7, today ignored.
- F:      CTB[F].Demand = CTB[F-7].Demand (current) + I(F) + I(F+7)
- S>=F+14: CTB[S-7].Demand = I(S)
- W < F:   locked, never written (abnormal S<F that would change it -> conflict).
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from core.ctb_parser import InvalidInputError, _lock_dates, load_ctb, load_input
from core.models import (
    CtbModel,
    CtbParseConfig,
    DemandMarker,
    InputParseConfig,
    InputRecord,
    LockBoundaryRule,
    MaterialBlock,
    RollForwardRules,
    WeekColumn,
)
from modules.demand_roll_forward.algorithm import plan_roll_forward

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures"

F = "2026-12-07"
FM7 = "2026-11-30"
FP7 = "2026-12-14"
FP14 = "2026-12-21"
FP21 = "2026-12-28"

PERIOD_RULE = LockBoundaryRule("period_first_week", None, None, "reject")

TAKE_TYPES = frozenset({"要货"})
RULES = RollForwardRules(
    direction="backward",
    week_start="monday",
    boundary_overflow="next_writable_week",
    allow_zero_write=False,
    require_integer=True,
    take_type="要货",
)


def _ctb_config(**overrides):
    rule = overrides.pop("lock_rule", PERIOD_RULE)
    defaults = dict(
        sheet_name=None,
        header_row=2,
        material_col=5,
        week_header_format="%Y-%m-%d",
        demand_marker=DemandMarker(-1, "Demand", 3),
        lock_rule=rule,
    )
    defaults.update(overrides)
    return CtbParseConfig(**defaults)


def _input_config():
    return InputParseConfig(
        sheet_name=None,
        material_col=9,
        type_col=28,
        total_col=29,
        day_col_start=35,
        day_col_end=164,
        day_header_format="%Y-%m-%d",
        take_types=TAKE_TYPES,
        period_from="day_grid_first_col",
    )


# ------------------------------ lock boundary ------------------------------


def test_lock_dates_period_first_week():
    cfg = _ctb_config(period=F)
    assert _lock_dates(cfg) == (date(2026, 11, 30), date(2026, 12, 7))
    # today must not move the boundary (unlike derive_from_today)
    assert _lock_dates(cfg, today="2027-06-01") == (date(2026, 11, 30), date(2026, 12, 7))


def test_lock_dates_period_first_week_requires_period():
    with pytest.raises(InvalidInputError, match="period"):
        _lock_dates(_ctb_config())


def test_lock_dates_period_first_week_rejects_non_null_dates():
    for rule in (
        LockBoundaryRule("period_first_week", "2026-11-30", None, "reject"),
        LockBoundaryRule("period_first_week", None, "2026-12-07", "reject"),
    ):
        with pytest.raises(InvalidInputError, match="None"):
            _lock_dates(_ctb_config(lock_rule=rule, period=F))


def test_lock_dates_period_first_week_rejects_non_monday():
    with pytest.raises(InvalidInputError, match="Monday"):
        _lock_dates(_ctb_config(period="2026-12-08"))


def test_load_ctb_period_first_week_marks_weeks_and_boundary():
    ctb = load_ctb(FIX / "ctb_sample.xlsx", _ctb_config(period=F), today="2027-01-11")
    assert ctb.lock_mode == "period_first_week"
    assert ctb.writable_from == F
    locked = {w.week_key for w in ctb.weeks if w.is_locked}
    assert FM7 in locked and "2026-11-23" in locked
    assert F not in locked and FP7 not in locked


def test_structural_guard_still_active_in_period_first_week():
    """writable_from < structural_boundary must still be INVALID_INPUT (zero writes)."""
    # fixture structural boundary is 2026-12-07; an earlier period is rejected.
    with pytest.raises(InvalidInputError, match="structural_boundary"):
        load_ctb(FIX / "ctb_sample.xlsx", _ctb_config(period="2026-11-30"))


# ------------------------------ stacking (synthetic) ------------------------------


def _weeks():
    return [
        WeekColumn(index=10, week_key=FM7, raw_header=FM7, is_locked=True),
        WeekColumn(index=11, week_key=F, raw_header=F, is_locked=False),
        WeekColumn(index=12, week_key=FP7, raw_header=FP7, is_locked=False),
        WeekColumn(index=13, week_key=FP14, raw_header=FP14, is_locked=False),
        WeekColumn(index=14, week_key=FP21, raw_header=FP21, is_locked=False),
    ]


def _model(materials: dict[str, dict[str, float]]) -> CtbModel:
    blocks = {
        mid: MaterialBlock(mid, 10 + i, dict(values), False)
        for i, (mid, values) in enumerate(materials.items())
    }
    return CtbModel(
        sheet_name="CTB",
        weeks=_weeks(),
        materials=blocks,
        header_row=2,
        material_col=5,
        warnings=[],
        writable_from=F,
        lock_mode="period_first_week",
    )


def _rec(mid: str, week: str, qty: float) -> InputRecord:
    return InputRecord(mid, week, qty, F, 2)


def _plan(materials, records, rules=RULES):
    return plan_roll_forward(_model(materials), records, rules)


def _writes(plan, mid):
    return {w.week_key: w for w in plan.write_ops if w.material_id == mid}


def test_first_week_replaces_and_rolls_forward():
    """v1.12: F = I(F) + I(F+7); later weeks take the next week's value; locked weeks never written."""
    materials = {
        "M1": {FM7: 10.0, F: 5.0, FP7: 0.0, FP14: 7.0, FP21: 0.0},
        "M2": {FM7: 99.0, F: 0.0},  # absent from Input -> untouched
    }
    records = [
        _rec("M1", F, 1.0),
        _rec("M1", FP7, 2.0),
        _rec("M1", FP14, 3.0),   # -> FP7
        _rec("M1", FP21, 0.0),   # -> FP14 clear (current 7)
    ]
    plan = _plan(materials, records)
    w = _writes(plan, "M1")
    assert set(w) == {F, FP7, FP14}
    assert w[F].new_value == 3.0 and w[F].old_value == 5.0  # I(F) 1 + I(F+7) 2
    assert w[FP7].new_value == 3.0 and w[FP7].old_value == 0.0
    assert w[FP14].new_value == 0.0 and w[FP14].old_value == 7.0
    # locked column F-7 never written, and M2 untouched
    assert all(op.week_key >= F for op in plan.write_ops if op.material_id == "M1")
    assert not any(op.material_id == "M2" for op in plan.write_ops)
    assert "M2" in plan.untouched_materials
    assert not plan.conflicts


def test_first_week_prev_zero_when_old_column_empty_or_missing():
    """v1.12: the previous week no longer takes part; F is I(F) + I(F+7)."""
    plan = _plan({"M1": {F: 0.0}}, [_rec("M1", F, 4.0)])
    w = _writes(plan, "M1")
    assert w[F].new_value == 4.0
    # F-7 column not in the model at all -> still the same answer.
    ctb = _model({"M1": {F: 0.0}})
    ctb.weeks = [wk for wk in ctb.weeks if wk.week_key != FM7]
    plan2 = plan_roll_forward(ctb, [_rec("M1", F, 6.0)], RULES)
    assert _writes(plan2, "M1")[F].new_value == 6.0


def test_first_week_zero_target_zero_current_is_zero_cell():
    plan = _plan({"M1": {FM7: 0.0, F: 0.0}}, [_rec("M1", F, 0.0)])
    assert any(z.material == "M1" and z.week == F for z in plan.zero_cells)
    assert F not in _writes(plan, "M1")


def test_locked_week_is_not_rewritten():
    """v1.12: the locked week F-7 keeps its 20 forever; F only takes Input."""
    plan = _plan({"M1": {FM7: 20.0, F: 0.0}}, [_rec("M1", FP7, 0.0)])
    w = _writes(plan, "M1")
    assert FM7 not in w
    assert F not in w  # I(F)+I(F+7)=0, current 0 -> zero cell, not a write
    assert any(z.material == "M1" and z.week == F for z in plan.zero_cells)


def test_first_week_replaces_with_input_number():
    """v1.12: CTB[F] is replaced by I(F)+I(F+7); same value -> no write."""
    plan = _plan({"M1": {FM7: 50.0, F: 300.0}}, [_rec("M1", FP7, 300.0)])
    assert F not in _writes(plan, "M1")
    plan2 = _plan({"M1": {FM7: 50.0, F: 300.0}}, [_rec("M1", FP7, 320.0)])
    w = _writes(plan2, "M1")
    assert w[F].old_value == 300.0
    assert w[F].new_value == 320.0
    assert FM7 not in w


def test_period_first_week_rejects_all_ctb_weeks_scope():
    rules = RollForwardRules(
        direction="backward",
        week_start="monday",
        boundary_overflow="next_writable_week",
        allow_zero_write=False,
        require_integer=True,
        take_type="要货",
        scope="all_ctb_weeks",
    )
    with pytest.raises(ValueError, match="all_ctb_weeks"):
        _plan({"M1": {F: 0.0}}, [_rec("M1", F, 1.0)], rules=rules)


def test_shift_target_out_of_range_conflicts_without_invalid_row():
    """E13: S>=F+14 with target outside CTB weeks -> WEEK_OUT_OF_RANGE only."""
    plan = _plan(
        {"M1": {FM7: 0.0, F: 0.0}},
        [
            _rec("M1", FP14, 3.0),        # -> FP7 (in range, still written)
            _rec("M1", "2027-01-11", 5.0),  # -> 2027-01-04 (out of range)
        ],
    )
    assert {c.kind for c in plan.conflicts} == {"WEEK_OUT_OF_RANGE"}
    assert [(c.material_id, c.kind, c.week_key) for c in plan.conflicts] == [
        ("M1", "WEEK_OUT_OF_RANGE", "2027-01-11")
    ]
    assert _writes(plan, "M1")[FP7].new_value == 3.0


def test_first_week_absent_from_weeks_skips_stack_only():
    """E13: F not in CTB week columns -> stack skipped, later shifts continue."""
    ctb = _model({"M1": {FM7: 0.0, FP7: 0.0}})
    ctb.weeks = [wk for wk in ctb.weeks if wk.week_key != F]
    plan = plan_roll_forward(ctb, [_rec("M1", FP14, 3.0)], RULES)
    assert {c.kind for c in plan.conflicts} == {"WEEK_OUT_OF_RANGE"}
    assert [(c.material_id, c.kind, c.week_key) for c in plan.conflicts] == [
        ("M1", "WEEK_OUT_OF_RANGE", F)
    ]
    w = _writes(plan, "M1")
    assert set(w) == {FP7}
    assert w[FP7].new_value == 3.0


def test_abnormal_input_before_first_week_conflicts_not_written():
    plan = _plan({"M1": {FM7: 0.0, F: 0.0}}, [_rec("M1", FM7, 9.0)])
    assert not any(op.week_key < F for op in plan.write_ops)
    kinds = [(c.material_id, c.kind, c.week_key) for c in plan.conflicts]
    assert ("M1", "LOCKED_WEEK_TARGET", "2026-11-30") in kinds


# ------------------------------ real fixture (v1.11 numbers) ------------------------------


def test_fixture_v1_12_baseline_numbers():
    """v1.12 on the real fixture: already up to date -> 0 writes, 1964 zero cells, 0 conflicts."""
    cfg = _ctb_config(period=F)
    ctb = load_ctb(FIX / "ctb_sample.xlsx", cfg, today="2026-12-14")
    records = load_input(FIX / "input_sample.xlsx", _input_config())
    plan = plan_roll_forward(ctb, records, RULES)
    assert len(plan.write_ops) == 0
    assert len(plan.zero_cells) == 1964
    assert plan.conflicts == ()
    assert not any(z.week < F for z in plan.zero_cells)
