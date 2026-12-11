"""P1-5: plan_roll_forward — pure planner (contract v1.8 §1.8.2 / C2).

Coding phase reads tests/fixtures/parsed_snapshot.json (P1-2 output) and the
self-built counter-example fixture. The acceptance test at the bottom uses the
REAL load_ctb/load_input path; run it once P1-2 parser/fixtures are final.
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

import pytest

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
SNAPSHOT = FIX / "parsed_snapshot.json"
COUNTER = FIX / "counter_example.json"

RULES = RollForwardRules(
    direction="backward",
    week_start="monday",
    boundary_overflow="next_writable_week",
    allow_zero_write=False,
    require_integer=True,
    take_type="要货",
)


def _monday_shift(week_key: str, days: int) -> str:
    return (date.fromisoformat(week_key) + timedelta(days=days)).isoformat()


def _model_from_dict(blob: dict) -> CtbModel:
    ctb = blob["ctb"]
    materials = blob.get("materials", ctb.get("materials"))
    return CtbModel(
        sheet_name=ctb["sheet_name"],
        weeks=[WeekColumn(**w) for w in ctb["weeks"]],
        materials={k: MaterialBlock(**v) for k, v in materials.items()},
        header_row=ctb["header_row"],
        material_col=ctb["material_col"],
        warnings=ctb["warnings"],
    )


def _records_from_dict(blob: dict) -> list[InputRecord]:
    return [InputRecord(**r) for r in blob["input_records"]]


@pytest.fixture(scope="module")
def snapshot() -> tuple[CtbModel, list[InputRecord]]:
    blob = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    records = [InputRecord(**r) for r in blob["input_records"]]
    return _model_from_dict(blob), records


@pytest.fixture(scope="module")
def counter() -> tuple[CtbModel, list[InputRecord]]:
    blob = json.loads(COUNTER.read_text(encoding="utf-8"))
    return _model_from_dict(blob), _records_from_dict(blob)


# ---- pure function / signature ------------------------------------------------


def test_signature_and_purity():
    import inspect

    from modules.demand_roll_forward import algorithm

    sig = inspect.signature(plan_roll_forward)
    assert list(sig.parameters) == ["ctb", "records", "rules"]
    assert sig.parameters["ctb"].annotation in ("CtbModel", inspect.Parameter.empty)
    src = Path(algorithm.__file__).read_text(encoding="utf-8")
    tree = __import__("ast").parse(src)
    # no calls to open(), or imports of openpyxl/os/network modules
    for node in __import__("ast").walk(tree):
        if isinstance(node, __import__("ast").Call) and isinstance(node.func, __import__("ast").Name) and node.func.id == "open":
            pytest.fail("algorithm.py must not call open()")
        if isinstance(node, __import__("ast").Import):
            assert all(a.name not in {"openpyxl", "os", "socket", "requests"} for a in node.names)
        if isinstance(node, __import__("ast").ImportFrom):
            assert node.module not in {"openpyxl", "os", "socket", "requests"}


def test_deterministic(snapshot):
    ctb, records = snapshot
    p1 = plan_roll_forward(ctb, records, RULES)
    p2 = plan_roll_forward(ctb, records, RULES)
    assert p1 == p2


# ---- counter-example guardrails ----------------------------------------------


def _write_for(plan, material: str, week: str):
    return next(
        (w for w in plan.write_ops if w.material_id == material and w.week_key == week),
        None,
    )


def test_clear_old_positive_is_a_write_not_a_skip(counter):
    """target == 0 but current == 500 MUST produce a clearing WriteOp."""
    ctb, records = counter
    plan = plan_roll_forward(ctb, records, RULES)
    w = _write_for(plan, "CLEAR_M", "2026-12-14")
    assert w is not None
    assert (w.old_value, w.new_value) == (500.0, 0.0)
    assert not any(z.material == "CLEAR_M" and z.week == "2026-12-14" for z in plan.zero_cells)


def test_material_absent_from_input_keeps_history(counter):
    """Input 完全缺席的物料保留历史值：不得清零写入（owner 裁决 2026-12-11）。"""
    ctb, records = counter
    plan = plan_roll_forward(ctb, records, RULES)
    assert _write_for(plan, "ABSENT_M", "2026-12-14") is None
    assert not any(w.material_id == "ABSENT_M" for w in plan.write_ops)
    assert "ABSENT_M" in plan.untouched_materials


def test_target_zero_current_zero_is_zero_cell(counter):
    ctb, records = counter
    plan = plan_roll_forward(ctb, records, RULES)
    assert any(z.material == "ZERO_M" and z.week == "2026-12-14" for z in plan.zero_cells)
    assert _write_for(plan, "ZERO_M", "2026-12-14") is None


def test_allow_zero_write_emits_write_instead_of_zero_cell(counter):
    ctb, records = counter
    allow = RollForwardRules(**{**RULES.__dict__, "allow_zero_write": True})
    plan = plan_roll_forward(ctb, records, allow)
    w = _write_for(plan, "ZERO_M", "2026-12-14")
    assert w is not None and w.new_value == 0.0
    assert not any(z.material == "ZERO_M" and z.week == "2026-12-14" for z in plan.zero_cells)


def test_locked_target_difference_conflict_and_no_write(counter):
    """Locked 2026-11-30 with current=50, target=0 -> one conflict, zero writes."""
    ctb, records = counter
    plan = plan_roll_forward(ctb, records, RULES)
    locks = [c for c in plan.conflicts if c.kind == "LOCKED_WEEK_TARGET"]
    assert [(c.material_id, c.week_key) for c in locks] == [("LOCK_DIFF_M", "2026-11-30")]
    assert all(w.week_key != "2026-11-30" for w in plan.write_ops)


def test_locked_target_same_value_is_silent(counter):
    ctb, records = counter
    plan = plan_roll_forward(ctb, records, RULES)
    assert not any(
        c.kind == "LOCKED_WEEK_TARGET" and c.material_id == "LOCK_SAME_M"
        for c in plan.conflicts
    )


def test_right_boundary_writes_no_overflow(counter):
    ctb, records = counter
    plan = plan_roll_forward(ctb, records, RULES)
    w = _write_for(plan, "RIGHT_M", "2028-05-22")
    assert w is not None and w.new_value == 7.0
    assert not any(
        c.kind == "WEEK_OUT_OF_RANGE" and c.material_id == "RIGHT_M"
        for c in plan.conflicts
    )


def test_out_of_range_input_is_conflict_not_write(counter):
    ctb, records = counter
    plan = plan_roll_forward(ctb, records, RULES)
    oor = [c for c in plan.conflicts if c.kind == "WEEK_OUT_OF_RANGE"]
    assert [(c.material_id, c.week_key) for c in oor] == [("GOOD_M", "2026-11-16")]
    assert not any(w.week_key == "2026-11-16" for w in plan.write_ops)


def test_nov30_whole_week_no_write_and_conflict():
    """Input week 2026-11-23 -> target 2026-11-30 (locked): conflict if changed, never write."""
    blob = json.loads(COUNTER.read_text(encoding="utf-8"))
    ctb = _model_from_dict(blob)
    block = ctb.materials["ZERO_M"]
    ctb.materials["ZERO_M"] = MaterialBlock(
        material_id=block.material_id,
        demand_row=block.demand_row,
        week_values={**block.week_values, "2026-11-30": 42.0},
        is_ambiguous=block.is_ambiguous,
    )
    records = [InputRecord("ZERO_M", "2026-11-23", 7.0, "2026-12-07", 99)]
    plan = plan_roll_forward(ctb, records, RULES)
    locks = [c for c in plan.conflicts if c.kind == "LOCKED_WEEK_TARGET"]
    assert ("ZERO_M", "2026-11-30") in [(c.material_id, c.week_key) for c in locks]
    assert not any(
        w.week_key == "2026-11-30" and w.material_id == "ZERO_M"
        for w in plan.write_ops
    )
    assert ctb.materials["ZERO_M"].week_values["2026-11-30"] == 42.0  # untouched in-memory


def test_unknown_and_ambiguous_materials_are_isolated(counter):
    ctb, records = counter
    plan = plan_roll_forward(ctb, records, RULES)
    kinds = Counter((c.material_id, c.kind) for c in plan.conflicts)
    assert kinds[("GHOST_M", "MATERIAL_NOT_FOUND")] == 1
    assert kinds[("OOR_M", "MATERIAL_NOT_FOUND")] == 1
    assert kinds[("AMB_M", "MATERIAL_AMBIGUOUS")] == 1
    assert not any(w.material_id == "AMB_M" for w in plan.write_ops)
    # a malformed record does not stop GOOD_M (aggregated 99 + 1 = 100)
    assert kinds[("BADWEEK_M", "INVALID_INPUT_ROW")] == 1
    assert _write_for(plan, "GOOD_M", "2026-12-21").new_value == 100.0


# ---- snapshot-level counts (coding phase) ------------------------------------


def test_snapshot_counts_match_c2(snapshot):
    ctb, records = snapshot
    plan = plan_roll_forward(ctb, records, RULES)
    assert len(plan.write_ops) == 218
    # v1.9: only the 28 materials present in Input are visited -> 28 x 77 = 2156
    # writable cells; the 10 absent materials are skipped whole (770 cells).
    assert len(plan.zero_cells) == 1938
    assert len(plan.write_ops) + len(plan.zero_cells) == 2156
    assert plan.conflicts == ()
    assert len(plan.untouched_materials) == 10

    input_mats = {r.material_id for r in records}
    assert all(w.material_id in input_mats for w in plan.write_ops)
    assert all(z.material in input_mats for z in plan.zero_cells)
    assert not (set(plan.untouched_materials) & input_mats)


def test_snapshot_locked_region_untouched(snapshot):
    ctb, records = snapshot
    plan = plan_roll_forward(ctb, records, RULES)
    locked = {w.week_key for w in ctb.weeks if w.is_locked}
    assert not any(w.week_key in locked for w in plan.write_ops)
    for mid, block in ctb.materials.items():
        original = dict(block.week_values)
        for w in plan.write_ops:
            if w.material_id == mid:
                original[w.week_key] = w.new_value
        for wk in locked:
            assert original[wk] == block.week_values[wk]


def test_snapshot_cell_by_cell_against_input(snapshot):
    ctb, records = snapshot
    plan = plan_roll_forward(ctb, records, RULES)
    expected = defaultdict(float)
    for r in records:
        expected[(r.material_id, r.week_key)] += r.qty

    writable = {w.week_key for w in ctb.weeks if not w.is_locked}
    actual = {(w.material_id, w.week_key): w.new_value for w in plan.write_ops}
    input_mats = {r.material_id for r in records}
    for mid, block in ctb.materials.items():
        if mid not in input_mats:
            continue  # v1.9 §1.8.2.1: absent material -> no WriteOp, no ZeroCell
        for wk in writable:
            target = expected.get((mid, _monday_shift(wk, 7)), 0.0)
            if target == 0 and block.week_values.get(wk, 0.0) == 0:
                assert any(
                    z.material == mid and z.week == wk and z.col == next(
                        c.index for c in ctb.weeks if c.week_key == wk
                    )
                    for z in plan.zero_cells
                ), (mid, wk)
            else:
                assert actual.get((mid, wk)) == target, (mid, wk, actual.get((mid, wk)), target)


# ---- LOCKED_WEEK_TARGET count semantics (real-data pattern) -------------------


def test_locked_conflict_count_is_exact_not_inclusive(snapshot):
    """Reproduce the real 420-cell locked region: 282 same, 138 different.

    The desensitised sample removed historical values from the locked region,
    so inject them here; the algorithm must emit EXACTLY 138 conflicts and
    never write a locked cell.
    """
    blob = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    ctb = _model_from_dict(blob)  # fresh copy; do not mutate the shared module fixture
    locked = [w for w in ctb.weeks if w.is_locked]
    assert len(locked) == 15  # 15 locked weeks x 28 materials = 420
    mats = list(ctb.materials)[:28]

    for i, mid in enumerate(mats):
        block = ctb.materials[mid]
        new_values = dict(block.week_values)
        for j, w in enumerate(locked):
            new_values[w.week_key] = 1.0 if i * len(locked) + j < 138 else 0.0
        ctb.materials[mid] = MaterialBlock(
            material_id=block.material_id,
            demand_row=block.demand_row,
            week_values=new_values,
            is_ambiguous=block.is_ambiguous,
        )

    # every material present but with only a zero Input row -> locked target 0,
    # exactly 138 differ from current (v1.9: `[]` would skip every material)
    records = [InputRecord(mid, "2026-12-07", 0.0, "2026-12-07", 0) for mid in mats]
    plan = plan_roll_forward(ctb, records, RULES)
    locks = [c for c in plan.conflicts if c.kind == "LOCKED_WEEK_TARGET"]
    assert len(locks) == 138
    assert len({(c.material_id, c.week_key) for c in locks}) == 138
    assert not any(w.week_key in {x.week_key for x in locked} for w in plan.write_ops)


# ---- ACCEPTANCE: real parser path (P1-2) -------------------------------------

CTB_CFG = CtbParseConfig(
    sheet_name=None,
    header_row=2,
    material_col=5,
    week_header_format="%Y-%m-%d",
    demand_marker=DemandMarker(-1, "Demand", 3),
    lock_rule=LockBoundaryRule(
        "config_date_with_structural_guard", "2026-12-07", "2026-12-14", "reject"
    ),
)
INPUT_CFG = InputParseConfig(
    sheet_name=None,
    material_col=9,
    type_col=28,
    total_col=29,
    day_col_start=35,
    day_col_end=164,
    day_header_format="%Y-%m-%d",
    take_types=frozenset({"要货"}),
    period_from="day_grid_first_col",
)


def test_acceptance_real_parser_2156_cells_exact():
    """ACCEPTANCE (C2): 2156 writable cells, cell-by-cell, via load_ctb/load_input."""
    pytest.importorskip("openpyxl")
    import core.ctb_parser as parser

    ctb = parser.load_ctb(FIX / "ctb_sample.xlsx", CTB_CFG)
    records = parser.load_input(FIX / "input_sample.xlsx", INPUT_CFG)
    plan = plan_roll_forward(ctb, records, RULES)

    expected = defaultdict(float)
    for r in records:
        expected[(r.material_id, r.week_key)] += r.qty
    writable = {w.week_key: w.index for w in ctb.weeks if not w.is_locked}
    input_mats = {r.material_id for r in records}

    covered = defaultdict(list)
    for w in plan.write_ops:
        covered[(w.material_id, w.week_key)].append(w.new_value)
    for z in plan.zero_cells:
        covered[(z.material, z.week)].append(0.0)

    assert len(covered) == 2156  # v1.9: 28 present materials x 77 writable weeks
    for mid in input_mats:
        for wk, col in writable.items():
            target = expected.get((mid, _monday_shift(wk, 7)), 0.0)
            assert covered.get((mid, wk)) == [target], (mid, wk, target)
            assert all(z.col == col for z in plan.zero_cells if z.material == mid and z.week == wk)

    n_input_cells = sum(1 for k in covered if k[0] in input_mats)
    assert n_input_cells == 2156
    assert sum(1 for w in plan.write_ops if w.material_id in input_mats) == 218


def test_acceptance_real_parser_locked_and_boundary():
    """ACCEPTANCE (C2): locked region untouched, right edge 2028-05-22 written."""
    pytest.importorskip("openpyxl")
    import core.ctb_parser as parser

    ctb = parser.load_ctb(FIX / "ctb_sample.xlsx", CTB_CFG)
    records = parser.load_input(FIX / "input_sample.xlsx", INPUT_CFG)
    plan = plan_roll_forward(ctb, records, RULES)

    locked = {w.week_key for w in ctb.weeks if w.is_locked}
    all_weeks = {w.week_key for w in ctb.weeks}
    assert not any(w.week_key in locked for w in plan.write_ops)
    assert not any(c.kind == "WEEK_OUT_OF_RANGE" for c in plan.conflicts)
    assert all(w.week_key in all_weeks for w in plan.write_ops)
    # 原表最晚 Input 日 2028-05-29 -> 目标 2028-05-22，仍在 CTB 周列内。
    # 脱敏样本 Input 只到 2027-08-09，故该具体写入由 counter_example 的 RIGHT_M 覆盖。
    assert "2028-05-22" in all_weeks
