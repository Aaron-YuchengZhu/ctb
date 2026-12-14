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
    """Explicit qty=0 targeting a currently-zero writable cell -> ZeroCell."""
    ctb, records = counter
    # v1.10: Input must explicitly contain (ZERO_M, 2026-12-21 -> target 2026-12-14).
    records = records + [InputRecord("ZERO_M", "2026-12-21", 0.0, "2026-12-07", 24)]
    plan = plan_roll_forward(ctb, records, RULES)
    assert any(z.material == "ZERO_M" and z.week == "2026-12-14" for z in plan.zero_cells)
    assert _write_for(plan, "ZERO_M", "2026-12-14") is None


def test_allow_zero_write_emits_write_instead_of_zero_cell(counter):
    ctb, records = counter
    records = records + [InputRecord("ZERO_M", "2026-12-21", 0.0, "2026-12-07", 24)]
    allow = RollForwardRules(**{**RULES.__dict__, "allow_zero_write": True})
    plan = plan_roll_forward(ctb, records, allow)
    w = _write_for(plan, "ZERO_M", "2026-12-14")
    assert w is not None and w.new_value == 0.0
    assert not any(z.material == "ZERO_M" and z.week == "2026-12-14" for z in plan.zero_cells)


def test_locked_target_difference_conflict_and_no_write(counter):
    """Locked 2026-11-30 with current=50, explicit target=0 -> one conflict, zero writes."""
    ctb, records = counter
    # v1.10: the counter example's LOCK_DIFF_M already has an explicit zero row
    # at 2026-12-07 (target 2026-11-30), so no extra record is needed.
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
    # v1.10: source 2026-12-07 -> target 2026-11-30 (locked); explicit value 7 != 42.
    records = [InputRecord("ZERO_M", "2026-12-07", 7.0, "2026-12-07", 99)]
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
    # v1.10: 218 writes identical to v1.9; zero skipped / conflicts are 0 because
    # uncovered weeks no longer participate (v1.9 produced 1938/138 as side effects).
    assert len(plan.write_ops) == 218
    assert len(plan.zero_cells) == 0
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

    week_idx = {w.week_key: w.index for w in ctb.weeks}
    actual = {(w.material_id, w.week_key): w.new_value for w in plan.write_ops}
    input_mats = {r.material_id for r in records}
    # v1.10: only Input-present (material, week) pairs are visited.
    for (mid, source_week), target in expected.items():
        wk = _monday_shift(source_week, -7)
        block = ctb.materials.get(mid)
        if mid not in input_mats or block is None or wk not in week_idx:
            continue
        if week_idx and next(w for w in ctb.weeks if w.week_key == wk).is_locked:
            continue  # locked: no write; conflict covered elsewhere
        if target == 0 and block.week_values.get(wk, 0.0) == 0:
            assert any(
                z.material == mid and z.week == wk and z.col == week_idx[wk]
                for z in plan.zero_cells
            ), (mid, wk)
        else:
            assert actual.get((mid, wk)) == target, (mid, wk, actual.get((mid, wk)), target)


# ---- LOCKED_WEEK_TARGET count semantics (real-data pattern) -------------------


def test_locked_conflict_count_is_exact_not_inclusive(snapshot):
    """v1.10: conflicts only for Input-present pairs targeting locked, value != current.

    Build exactly 138 Input records whose source week maps into a locked target
    and whose target value differs from current; another 42 present pairs target
    locked weeks with target == current (silent). No locked cell is written.
    """
    blob = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    ctb = _model_from_dict(blob)  # fresh copy; do not mutate the shared module fixture
    locked = [w for w in ctb.weeks if w.is_locked]
    assert len(locked) == 15  # 15 locked weeks x 28 materials = 420

    # Pick 280 (material, locked-week) pairs: 138 differ, 142 same.
    pairs = []
    for mid in list(ctb.materials)[:28]:
        for w in locked:
            pairs.append((mid, w))
    assert len(pairs) == 420

    diff_pairs = pairs[:138]
    same_pairs = pairs[138:280]

    # Normalise all locked current values to 0, then set the 138 "diff" pairs to
    # 1.0 so target(0) != current(1) yields exactly 138 conflicts.
    diff_by_mat = defaultdict(list)
    for mid, w in diff_pairs:
        diff_by_mat[mid].append(w.week_key)
    for mid in list(ctb.materials)[:28]:
        block = ctb.materials[mid]
        new_values = dict(block.week_values)
        for w in locked:
            new_values[w.week_key] = 0.0
        for wk in diff_by_mat[mid]:
            new_values[wk] = 1.0
        ctb.materials[mid] = MaterialBlock(
            material_id=block.material_id, demand_row=block.demand_row,
            week_values=new_values, is_ambiguous=block.is_ambiguous,
        )

    # Each Input record: source = locked target + 7 days; qty=0 targets a value of 0.
    # For "diff" pairs current=1 -> conflict; for "same" pairs current=0 -> silent.
    records = []
    row = 1000
    for mid, w in diff_pairs + same_pairs:
        records.append(InputRecord(mid, _monday_shift(w.week_key, 7), 0.0, "2026-12-07", row))
        row += 1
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
    """ACCEPTANCE (C2): v1.10 — 218 triples, same as v1.9, via load_ctb/load_input."""
    pytest.importorskip("openpyxl")
    import core.ctb_parser as parser

    ctb = parser.load_ctb(FIX / "ctb_sample.xlsx", CTB_CFG)
    records = parser.load_input(FIX / "input_sample.xlsx", INPUT_CFG)
    plan = plan_roll_forward(ctb, records, RULES)

    expected = defaultdict(float)
    for r in records:
        expected[(r.material_id, r.week_key)] += r.qty
    input_mats = {r.material_id for r in records}

    covered = defaultdict(list)
    for w in plan.write_ops:
        covered[(w.material_id, w.week_key)].append(w.new_value)
    for z in plan.zero_cells:
        covered[(z.material, z.week)].append(0.0)

    # v1.10: only Input-present (material, week) pairs -> 218 write triples;
    # no ZeroCell (no uncovered-week zeros), no conflicts, 10 untouched materials.
    assert len(covered) == 218
    assert len(plan.zero_cells) == 0
    assert plan.conflicts == ()
    assert len(plan.untouched_materials) == 10
    for (mid, source), target in expected.items():
        wk = _monday_shift(source, -7)
        if mid not in input_mats:
            continue
        wcol = next((w for w in ctb.weeks if w.week_key == wk), None)
        if wcol is None or wcol.is_locked:
            continue
        assert covered.get((mid, wk)) == [target], (mid, wk, target)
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


# ---- v1.10 反例护栏（scope=input_present_only）---------------------------------


def test_short_input_does_not_clear_uncovered_weeks(snapshot):
    """Input 截断到 5 周：未覆盖的可写周零 WriteOp（v1.9 会写 51 条清零）。"""
    ctb, records = snapshot
    first5 = sorted({r.week_key for r in records})[:5]
    short = [r for r in records if r.week_key in first5]
    writable = {w.week_key for w in ctb.weeks if not w.is_locked}
    covered_targets = {_monday_shift(r.week_key, -7) for r in short}

    plan = plan_roll_forward(ctb, short, RULES)
    # Every write must target an Input-covered week; no clear on uncovered weeks.
    uncovered_clears = [
        w for w in plan.write_ops
        if w.week_key in writable
        and w.week_key not in covered_targets
        and w.new_value == 0.0 and w.old_value != 0.0
    ]
    assert uncovered_clears == []
    assert len(plan.zero_cells) == 0
    # Contrast: legacy all_ctb_weeks reproduces the 51-clear bug.
    legacy_rules = RollForwardRules(**{**RULES.__dict__, "scope": "all_ctb_weeks"})
    legacy = plan_roll_forward(ctb, short, legacy_rules)
    legacy_clears = [
        w for w in legacy.write_ops
        if w.new_value == 0.0 and w.old_value != 0.0
    ]
    assert len(legacy_clears) == 51


def test_explicit_zero_with_nonzero_current_is_a_clear_write():
    """显式 qty=0、目标现值非 0 -> 一条 WriteOp 写 0。"""
    ctb = _model_from_dict({
        "ctb": {
            "sheet_name": "S", "header_row": 2, "material_col": 5, "warnings": [],
            "weeks": [
                {"index": 1, "week_key": "2026-12-07", "raw_header": "2026-12-07", "is_locked": False},
                {"index": 2, "week_key": "2026-12-14", "raw_header": "2026-12-14", "is_locked": False},
            ],
        },
        "materials": {
            "M": {
                "material_id": "M", "demand_row": 3, "is_ambiguous": False,
                "week_values": {"2026-12-07": 500.0, "2026-12-14": 0.0},
            }
        },
    })
    records = [InputRecord("M", "2026-12-14", 0.0, "2026-12-07", 1)]
    plan = plan_roll_forward(ctb, records, RULES)
    assert [w.new_value for w in plan.write_ops] == [0.0]
    assert plan.write_ops[0].old_value == 500.0
    assert plan.zero_cells == ()


def test_unmentioned_week_with_nonzero_current_has_no_write():
    """Input 无该 (物料,周) 记录、目标现值非 0 -> 无 WriteOp。"""
    ctb = _model_from_dict({
        "ctb": {
            "sheet_name": "S", "header_row": 2, "material_col": 5, "warnings": [],
            "weeks": [
                {"index": 1, "week_key": "2026-12-07", "raw_header": "2026-12-07", "is_locked": False},
                {"index": 2, "week_key": "2026-12-14", "raw_header": "2026-12-14", "is_locked": False},
            ],
        },
        "materials": {
            "M": {
                "material_id": "M", "demand_row": 3, "is_ambiguous": False,
                "week_values": {"2026-12-07": 500.0, "2026-12-14": 0.0},
            }
        },
    })
    # Input mentions M but only at a week whose target (2026-12-14) is currently 0.
    # Week 2026-12-07 (current=500) is never mentioned -> must stay untouched.
    records = [InputRecord("M", "2026-12-21", 7.0, "2026-12-07", 1)]
    plan = plan_roll_forward(ctb, records, RULES)
    # Only 2026-12-14 is written; 2026-12-07 (current=500, unmentioned) untouched.
    assert [(w.week_key, w.new_value) for w in plan.write_ops] == [("2026-12-14", 7.0)]
    assert not any(z.week == "2026-12-07" for z in plan.zero_cells)
    # Truly absent material with nonzero history -> whole block untouched.
    ctb.materials["ABS"] = MaterialBlock("ABS", 4, {"2026-12-07": 999.0}, False)
    empty = plan_roll_forward(ctb, [InputRecord("M", "2026-12-21", 7.0, "2026-12-07", 2)], RULES)
    assert not any(w.material_id == "ABS" for w in empty.write_ops)
    assert "ABS" in empty.untouched_materials
    assert not any(c.material_id == "ABS" for c in empty.conflicts)


def test_locked_target_explicit_conflict_is_exactly_one():
    """Input 记录其前移目标落锁定周且值 != 现值 -> 恰好 1 条 LOCKED_WEEK_TARGET。"""
    ctb = _model_from_dict({
        "ctb": {
            "sheet_name": "S", "header_row": 2, "material_col": 5, "warnings": [],
            "weeks": [
                {"index": 1, "week_key": "2026-11-30", "raw_header": "2026-11-30", "is_locked": True},
                {"index": 2, "week_key": "2026-12-07", "raw_header": "2026-12-07", "is_locked": False},
            ],
        },
        "materials": {
            "M": {
                "material_id": "M", "demand_row": 3, "is_ambiguous": False,
                "week_values": {"2026-11-30": 100.0, "2026-12-07": 0.0},
            }
        },
    })
    records = [InputRecord("M", "2026-12-07", 0.0, "2026-12-07", 1)]  # target 2026-11-30, 0 != 100
    plan = plan_roll_forward(ctb, records, RULES)
    locks = [c for c in plan.conflicts if c.kind == "LOCKED_WEEK_TARGET"]
    assert [(c.material_id, c.week_key) for c in locks] == [("M", "2026-11-30")]
    assert plan.write_ops == ()
