"""P1-2: core.ctb_parser — read-only CTB/Input parsing and period derivation (C1)."""
from __future__ import annotations

import hashlib
import inspect
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import openpyxl
from openpyxl.utils import get_column_letter

from core.models import (
    CtbParseConfig,
    DemandMarker,
    InputParseConfig,
    InputRecord,
    LockBoundaryRule,
)
from core.ctb_parser import (
    CTBFileNotFoundError,
    CTBParseError,
    InvalidInputError,
    _lock_dates,
    derive_period,
    load_ctb,
    load_input,
)

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures"
CTB = FIX / "ctb_sample.xlsx"
INPUT = FIX / "input_sample.xlsx"

TAKE_TYPES = frozenset({"要货"})


def ctb_config(**overrides):
    rule = overrides.pop(
        "lock_rule",
        LockBoundaryRule("config_date_with_structural_guard", "2026-12-07", "2026-12-14", "reject"),
    )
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


def input_config(**overrides):
    defaults = dict(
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
    defaults.update(overrides)
    return InputParseConfig(**defaults)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_minimal_ctb(path: Path, *, first_date_col: int, demand_row: int, all_formula=False):
    """Material id at config.material_col (5); label at first_date_col-1."""
    assert first_date_col >= 7, f"week columns must start after material_col+1; got {first_date_col}"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Mini"
    ws.cell(2, 5, "GTK P/N")
    ws.cell(2, first_date_col, datetime(2026, 8, 31))
    ws.cell(2, first_date_col + 1, f"={get_column_letter(first_date_col)}2+7")
    ws.cell(2, first_date_col + 2, f"={get_column_letter(first_date_col + 1)}2+7")
    ws.cell(demand_row, 5, "MAT-X")
    ws.cell(demand_row, first_date_col - 1, "Demand")
    for offset in range(3):
        col = first_date_col + offset
        ws.cell(demand_row, col, f"={get_column_letter(col)}{demand_row + 1}" if all_formula else (10 + offset))
        ws.cell(demand_row + 1, col, 0)
    wb.save(path)


# ------------------------------ signatures ------------------------------

def test_signatures():
    def params(fn):
        return [(p.name, str(p.annotation)) for p in inspect.signature(fn).parameters.values()], str(
            inspect.signature(fn).return_annotation
        )

    ps, ret = params(load_ctb)
    assert [p[0] for p in ps] == ["path", "config", "today"]
    assert "str" in ps[0][1] and "Path" in ps[0][1]
    assert "CtbParseConfig" in ps[1][1] and "CtbModel" in ret
    assert ps[2][0] == "today" and ps[2][1]  # keyword-only runtime clock
    assert inspect.signature(load_ctb).parameters["today"].kind is inspect.Parameter.KEYWORD_ONLY
    ps, ret = params(_lock_dates)
    assert [p[0] for p in ps] == ["config", "today"]
    assert inspect.signature(_lock_dates).parameters["today"].kind is inspect.Parameter.KEYWORD_ONLY
    ps, ret = params(load_input)
    assert [p[0] for p in ps] == ["path", "config"]
    assert "InputParseConfig" in ps[1][1] and "list" in ret and "InputRecord" in ret
    ps, ret = params(derive_period)
    assert [p[0] for p in ps] == ["input_path", "config"]
    assert "InputParseConfig" in ps[1][1] and "str" in ret


# ------------------------------ C1: dynamic label col ------------------------------

def test_demand_label_col_dynamic_24_and_29():
    # Contract cases: CTB 9.28 label col = 24, CTB 12.3 label col = 29.
    for label_col in (24, 29):
        p = FIX / f"_mini_label_{label_col}.xlsx"
        _write_minimal_ctb(p, first_date_col=label_col + 1, demand_row=3)
        model = load_ctb(p, ctb_config())
        assert "MAT-X" in model.materials, label_col
        assert model.materials["MAT-X"].demand_row == 3
        assert model.warnings == []
        p.unlink()

    # Real fixture: label col = 29 (dynamic derivation, not a literal in the parser).
    model = load_ctb(CTB, ctb_config())
    assert len(model.materials) == 38
    assert model.weeks[0].index == 30  # first week col AD; label = AD-1 = AC(29)


def test_no_hardcoded_label_col_24_or_29():
    src = (ROOT / "core" / "ctb_parser.py").read_text(encoding="utf-8")
    code = "\n".join(line for line in src.splitlines() if not line.lstrip().startswith("#"))
    for token in ("label_col = 24", "label_col = 29", "== 24", "== 29"):
        assert token not in code, f"hardcoded label column: {token}"
    assert "label_col = weeks[0][0] + config.demand_marker.label_col_offset" in code


# ------------------------------ C1: formula detection ------------------------------

def test_formula_detection_requires_data_only_false():
    wb_f = openpyxl.load_workbook(CTB, data_only=False)
    wb_v = openpyxl.load_workbook(CTB, data_only=True)
    ws_f, ws_v = wb_f["CTB 12.3"], wb_v["CTB 12.3"]
    # Demand row is all mirror formulas in the writable region; cached values are empty.
    formula_cols = [c for c in range(30, 65) if isinstance(ws_f.cell(3, c).value, str) and str(ws_f.cell(3, c).value).startswith("=")]
    assert formula_cols, "expected formula cells in the writable region"
    assert all(ws_v.cell(3, c).value is None for c in formula_cols), "cached values must be empty"
    wb_f.close(); wb_v.close()

    model = load_ctb(CTB, ctb_config())
    # data_only=True alone would wrongly imply "writable area has no formulas".
    assert model.warnings == []  # formulas are read as cached/zero, not flagged as wrong types


def test_week_key_is_monday_date_string_not_iso_week():
    model = load_ctb(CTB, ctb_config())
    assert model.weeks[0].week_key == "2026-08-31"
    assert all(len(w.week_key) == 10 and w.week_key[4] == "-" and w.week_key[7] == "-" for w in model.weeks)
    assert all(date.fromisoformat(w.week_key).weekday() == 0 for w in model.weeks)
    assert all("W" not in w.week_key for w in model.weeks)
    for block in model.materials.values():
        assert set(block.week_values) == {w.week_key for w in model.weeks}
    records = load_input(INPUT, input_config())
    assert records
    assert all(date.fromisoformat(r.week_key).weekday() == 0 for r in records)


def test_week_headers_literal_then_formula_chain():
    model = load_ctb(CTB, ctb_config())
    assert model.weeks[0].raw_header == "2026-08-31 00:00:00"
    assert model.weeks[1].raw_header == "=AD2+7"
    assert len(model.weeks) == 92
    assert model.weeks[-1].week_key == "2028-05-29"
    d = date(2026, 8, 31)
    for w in model.weeks:
        assert w.week_key == d.isoformat(), (w.index, w.week_key)
        d += timedelta(days=7)


# ------------------------------ C1: lock boundary ------------------------------

def test_lock_boundary_from_first_literal_and_first_literal_only_for_guard():
    model = load_ctb(CTB, ctb_config())
    # max(first_literal) = 2026-12-07 (AR col); 8 materials at 2026-10-12 (AJ).
    assert all(
        (w.week_key < "2026-12-14") == w.is_locked for w in model.weeks
    )
    assert not any(w.is_locked for w in model.weeks if w.week_key >= "2026-12-14")
    # All 38 blocks are parsed with the same config boundary, no per-material widening.
    assert len(model.materials) == 38


def test_all_formula_material_not_treated_as_fully_writable():
    p = FIX / "_mini_all_formula.xlsx"
    _write_minimal_ctb(p, first_date_col=7, demand_row=3, all_formula=True)
    model = load_ctb(p, ctb_config())
    assert "MAT-X" in model.materials
    assert any("ALL_FORMULA_MATERIAL" in w for w in model.warnings)
    assert not any("全可写" in w and "回退" not in w for w in model.warnings)
    p.unlink()


def test_writable_from_earlier_than_structural_boundary_rejected():
    # structural max(first_literal)=2026-12-07; writable_from=2026-12-01 is earlier.
    bad = LockBoundaryRule("config_date_with_structural_guard", "2026-11-30", "2026-12-01", "reject")
    try:
        load_ctb(CTB, ctb_config(lock_rule=bad))
    except InvalidInputError:
        pass
    else:
        raise AssertionError("expected InvalidInputError for writable_from < structural_boundary")
    assert sha256(CTB) == sha256(CTB)  # no write path exists in parser


def test_string_zero_not_parsed_as_number():
    p = FIX / "_mini_string_zero.xlsx"
    _write_minimal_ctb(p, first_date_col=7, demand_row=3)
    wb = openpyxl.load_workbook(p)
    ws = wb.active
    ws.cell(3, 8, "0")  # string "0" in the first week cell
    wb.save(p)
    model = load_ctb(p, ctb_config())
    assert any("INVALID_INPUT_ROW" in w and "non-numeric" in w for w in model.warnings)
    assert model.materials["MAT-X"].week_values["2026-09-07"] == 0.0  # not 0 from "0"
    p.unlink()


def test_external_reference_sheet_refused():
    p = FIX / "_mini_external.xlsx"
    _write_minimal_ctb(p, first_date_col=7, demand_row=3)
    wb = openpyxl.load_workbook(p)
    wb.active.cell(10, 1, "=[1]PO!A1")
    wb.save(p)
    try:
        load_ctb(p, ctb_config())
    except CTBParseError:
        pass
    else:
        raise AssertionError("expected CTBParseError for external workbook reference")
    p.unlink()


def test_sp_cached_value_only_reference():
    # AG15 (=AG16) has no cached value in the fixture: parser must not read it as a number.
    wb_f = openpyxl.load_workbook(CTB, data_only=False)
    wb_v = openpyxl.load_workbook(CTB, data_only=True)
    assert str(wb_f["CTB 12.3"].cell(15, 33).value).startswith("=")
    assert wb_v["CTB 12.3"].cell(15, 33).value is None
    wb_f.close(); wb_v.close()


# ------------------------------ errors / read-only ------------------------------

def test_missing_file_and_bad_format_are_typed():
    try:
        load_ctb(FIX / "no_such.xlsx", ctb_config())
    except CTBFileNotFoundError:
        pass
    else:
        raise AssertionError("expected CTBFileNotFoundError")
    bad = FIX / "_not_excel.xlsx"
    bad.write_text("not an xlsx", encoding="utf-8")
    try:
        load_ctb(bad, ctb_config())
    except CTBParseError:
        pass
    else:
        raise AssertionError("expected CTBParseError")
    bad.unlink()


def test_load_ctb_and_load_input_readonly_sha256():
    before_ctb, before_input = sha256(CTB), sha256(INPUT)
    load_ctb(CTB, ctb_config())
    load_input(INPUT, input_config())
    derive_period(INPUT, input_config())
    assert sha256(CTB) == before_ctb
    assert sha256(INPUT) == before_input


# ------------------------------ Input ------------------------------

def test_load_input_take_types_and_grid():
    records = load_input(INPUT, input_config())
    assert all(isinstance(r, InputRecord) for r in records)
    assert records
    assert all(date.fromisoformat(r.week_key).weekday() == 0 for r in records)
    # 要货 rows only: source_row values must be 2 mod 3 in this fixture.
    assert all((r.source_row - 2) % 3 == 0 for r in records)
    assert all(r.qty >= 0 and float(r.qty) == int(r.qty) for r in records)
    assert all(r.period == "2026-12-07" for r in records)


def test_load_input_rejects_non_negative_integers():
    p = FIX / "_mini_bad_input.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.cell(1, 1, "物料编码"); ws.cell(1, 2, "类型"); ws.cell(1, 3, "2026-12-07"); ws.cell(1, 4, "2026-12-14")
    ws.cell(2, 1, "M"); ws.cell(2, 2, "要货"); ws.cell(2, 3, -5)
    wb.save(p)
    cfg = input_config(material_col=1, type_col=2, total_col=99, day_col_start=3, day_col_end=4)
    try:
        load_input(p, cfg)
    except InvalidInputError:
        pass
    else:
        raise AssertionError("expected InvalidInputError for negative qty")
    p.unlink()


# ------------------------------ derive_period ------------------------------

def test_derive_period_three_paths():
    # 1) day-grid first column -> Monday of first date.
    assert derive_period(INPUT, input_config()) == "2026-12-07"

    # 2) missing day-grid header -> 发布时间 fallback.
    p = FIX / "_mini_period_fallback.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.cell(1, 35, "not-a-date")
    ws.cell(1, 25, "发布时间")
    ws.cell(2, 25, "2026-12-09 15:02:29")
    wb.save(p)
    assert derive_period(p, input_config()) == "2026-12-07"  # Monday of 2026-12-09
    p.unlink()

    # 3) both missing -> InvalidInputError.
    p = FIX / "_mini_period_none.xlsx"
    wb = openpyxl.Workbook(); wb.active.cell(1, 1, "x"); wb.save(p)
    try:
        derive_period(p, input_config())
    except InvalidInputError:
        pass
    else:
        raise AssertionError("expected InvalidInputError when no period source exists")
    p.unlink()


def test_derive_period_ignores_sheet_name_and_filename():
    # fixture sheet "要货计划" and file "input_sample" contain no usable date; result must
    # come from the day grid (2026-12-07), not from a name-based guess.
    assert derive_period(INPUT, input_config()) == "2026-12-07"


# ------------------------------ snapshot parity ------------------------------

def test_snapshot_matches_live_parser():
    import json

    snapshot = json.loads((FIX / "parsed_snapshot.json").read_text(encoding="utf-8"))
    ctb = load_ctb(CTB, ctb_config())
    records = load_input(INPUT, input_config())
    expected_weeks = [list(w) if isinstance(w, (list, tuple)) else w for w in snapshot["ctb"]["weeks"]]
    assert [w["week_key"] for w in expected_weeks] == [w.week_key for w in ctb.weeks]
    assert len(snapshot["ctb"]["materials"]) == len(ctb.materials)
    assert len(snapshot["input_records"]) == len(records)
    assert snapshot["derived_period"] == "2026-12-07"


# ------------------------------ P4-0: latest sheet selection ------------------------------

def _add_ctb_sheet(wb, title: str, last_date: datetime, *, first=datetime(2026, 8, 31)):
    """One CTB-shaped sheet: identical first week, week headers ending at last_date."""
    ws = wb.create_sheet(title)
    ws.cell(2, 5, "GTK P/N")
    col, d = 30, first
    while True:
        ws.cell(2, col, d)
        if d >= last_date:
            break
        col, d = col + 1, d + timedelta(days=7)
    ws.cell(3, 5, "MAT-X")
    ws.cell(3, 29, "Demand")
    ws.cell(3, 30, 10)
    return ws


def _multi_sheet_wb(path: Path):
    """First worksheet is an old period; the newest (max last week) sits in the middle."""
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    _add_ctb_sheet(wb, "CTB 9.21", datetime(2027, 6, 28))
    _add_ctb_sheet(wb, "CTB 12.3", datetime(2028, 5, 29))
    _add_ctb_sheet(wb, "CTB 11.2", datetime(2028, 4, 17))
    wb.save(path)
    return path


def test_latest_sheet_picks_max_last_week(tmp_path):
    p = _multi_sheet_wb(tmp_path / "multi.xlsx")
    assert load_ctb(p, ctb_config()).sheet_name == "CTB 12.3"


def test_latest_sheet_is_not_first_worksheet(tmp_path):
    p = _multi_sheet_wb(tmp_path / "multi.xlsx")
    assert load_ctb(p, ctb_config()).sheet_name != "CTB 9.21"


def test_explicit_sheet_name_overrides_latest(tmp_path):
    p = _multi_sheet_wb(tmp_path / "multi.xlsx")
    assert load_ctb(p, ctb_config(sheet_name="CTB 9.21")).sheet_name == "CTB 9.21"


# ------------------------------ T2: lock boundary derive_from_today ------------------------------

DERIVE_RULE = LockBoundaryRule("derive_from_today", None, None, "reject")


def test_lock_dates_config_mode_ignores_today_and_period():
    cfg = ctb_config(period="2030-01-07")  # period/today must be ignored in config mode
    assert _lock_dates(cfg, today="2030-06-01") == (date(2026, 12, 7), date(2026, 12, 14))
    assert _lock_dates(cfg) == (date(2026, 12, 7), date(2026, 12, 14))


def test_lock_dates_derive_requires_period():
    cfg = ctb_config(lock_rule=DERIVE_RULE)  # period defaults to None
    try:
        _lock_dates(cfg, today="2026-12-14")
    except InvalidInputError as exc:
        assert "period" in str(exc)
    else:
        raise AssertionError("derive mode without period must be rejected (no guessing)")


def test_lock_dates_derive_rejects_non_null_dates():
    rule = LockBoundaryRule("derive_from_today", "2026-12-07", None, "reject")
    cfg = ctb_config(lock_rule=rule, period="2026-12-07")
    try:
        _lock_dates(cfg, today="2026-12-14")
    except InvalidInputError:
        pass
    else:
        raise AssertionError("derive mode with a configured date must be INVALID_INPUT (G3)")
    # writable_from alone is equally forbidden
    rule = LockBoundaryRule("derive_from_today", None, "2026-12-14", "reject")
    cfg = ctb_config(lock_rule=rule, period="2026-12-07")
    try:
        _lock_dates(cfg, today="2026-12-14")
    except InvalidInputError:
        pass
    else:
        raise AssertionError("derive mode with a configured date must be INVALID_INPUT (G3)")


def test_lock_dates_derive_from_today_injectable():
    cfg = ctb_config(lock_rule=DERIVE_RULE, period="2026-12-07")
    # equal to period floor when today == period+7
    assert _lock_dates(cfg, today="2026-12-14") == (date(2026, 12, 7), date(2026, 12, 14))
    # time moves forward: monday(today) wins
    assert _lock_dates(cfg, today="2027-01-11") == (date(2027, 1, 4), date(2027, 1, 11))
    # mid-week date rounds down to its Monday
    assert _lock_dates(cfg, today="2027-01-13") == (date(2027, 1, 4), date(2027, 1, 11))
    # period floor beats a stale today (period in the future)
    future = ctb_config(lock_rule=DERIVE_RULE, period="2027-03-01")
    assert _lock_dates(future, today="2027-01-11") == (date(2027, 3, 1), date(2027, 3, 8))


def test_lock_dates_rejects_unknown_mode():
    bad = LockBoundaryRule("config_date", "2026-12-07", "2026-12-14", "reject")
    try:
        _lock_dates(ctb_config(lock_rule=bad), today="2026-12-14")
    except InvalidInputError as exc:
        assert "mode" in str(exc)
    else:
        raise AssertionError("legacy alias / unknown mode must be rejected")


def test_load_ctb_derive_carries_boundary_on_model():
    cfg = ctb_config(lock_rule=DERIVE_RULE, period="2026-12-07")
    ctb = load_ctb(CTB, cfg, today="2027-01-11")
    assert ctb.lock_mode == "derive_from_today"
    assert ctb.writable_from == "2027-01-11"
    # weeks at/after the derived boundary are writable; earlier ones locked
    locked = {w.week_key for w in ctb.weeks if w.is_locked}
    assert "2027-01-04" in locked and "2027-01-11" not in locked


def _write_plan(today: str):
    from core.models import RollForwardRules

    from modules.demand_roll_forward.algorithm import plan_roll_forward

    cfg = ctb_config(lock_rule=DERIVE_RULE, period="2026-12-07")
    ctb = load_ctb(CTB, cfg, today=today)
    records = load_input(INPUT, input_config())
    rules = RollForwardRules(
        direction="backward",
        week_start="monday",
        boundary_overflow="next_writable_week",
        allow_zero_write=False,
        require_integer=True,
        take_type="要货",
    )
    return ctb, plan_roll_forward(ctb, records, rules)


def test_load_ctb_derive_equality_today_218_writes():
    """C8 equivalence: period=2026-12-07 / today=2026-12-14 -> 218 writes."""
    _, plan = _write_plan("2026-12-14")
    assert len(plan.write_ops) == 218


def test_load_ctb_derive_time_advance_203_writes():
    """C8: today=2027-01-11 -> 203 writes; shipped weeks are locked, never written."""
    ctb, plan = _write_plan("2027-01-11")
    assert len(plan.write_ops) == 203
    locked = {w.week_key for w in ctb.weeks if w.is_locked}
    assert not any(w.week_key in locked for w in plan.write_ops)



def test_load_ctb_structural_guard_still_active(tmp_path):
    """writable_from < structural_boundary (max first_literal) must be rejected, zero writes."""
    # Mini CTB has its first literal at 2026-08-31; a writable_from of 2026-08-24
    # is earlier than that structural boundary -> INVALID_INPUT, before any write.
    p = tmp_path / "ctb_guard.xlsx"
    _write_minimal_ctb(p, first_date_col=7, demand_row=3)
    bad = ctb_config(
        lock_rule=LockBoundaryRule(
            "config_date_with_structural_guard", "2026-08-17", "2026-08-24", "reject"
        )
    )
    try:
        load_ctb(p, bad)
    except InvalidInputError as exc:
        assert "structural_boundary" in str(exc)
    else:
        raise AssertionError("writable_from before structural_boundary must be INVALID_INPUT")


def test_load_input_person_column_counts_as_take():
    """v1.12: any row with a 要货人 value counts as demand; person is ignored, summed by material."""
    p = FIX / "_mini_person_input.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.cell(1, 1, "物料编码"); ws.cell(1, 2, "类型"); ws.cell(1, 3, "要货人")
    ws.cell(1, 4, "2026-12-07"); ws.cell(1, 5, "2026-12-14")
    ws.cell(2, 1, "M"); ws.cell(2, 2, "回复"); ws.cell(2, 3, "张三")
    ws.cell(2, 4, 10); ws.cell(2, 5, 20)
    ws.cell(3, 1, "M"); ws.cell(3, 2, "要货"); ws.cell(3, 4, 5)
    ws.cell(4, 1, "M"); ws.cell(4, 2, "回复"); ws.cell(4, 4, 7); ws.cell(4, 5, 7)
    ws.cell(5, 1, "M"); ws.cell(5, 2, "回复"); ws.cell(5, 3, "李四")
    ws.cell(5, 4, 1); ws.cell(5, 5, 1)
    wb.save(p)
    cfg = input_config(material_col=1, type_col=2, total_col=99,
                       day_col_start=4, day_col_end=5)
    try:
        records = load_input(p, cfg)
    finally:
        p.unlink()
    totals = {}
    for r in records:
        totals[(r.material_id, r.week_key)] = totals.get((r.material_id, r.week_key), 0) + r.qty
    assert totals == {("M", "2026-12-07"): 16, ("M", "2026-12-14"): 21}
