"""P1-6: audit = pure comparison + report serialisation (contract v1.8 §2.5, C4).

Test output workbooks are built by hand — apply_plan is never called, so a
writer bug cannot mask an audit bug. Workbooks are built in the system temp
dir, never in output/ (that is the real product directory).
"""
from __future__ import annotations

import csv
import hashlib
import shutil
import tempfile
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.formula import ArrayFormula

from core.ctb_audit import build_report, verify_output
from core.models import Conflict, RunReport, WriteOp

ROOT = Path(__file__).resolve().parent.parent
WORK = Path(tempfile.mkdtemp(prefix="ctb_audit_test_"))


def _case(name: str) -> Path:
    d = WORK / name
    d.mkdir(parents=True, exist_ok=True)
    return d


def _book(path: Path, *, sheet: str, cell="src", white="src", extra_sheet=False) -> Path:
    """Build a tiny workbook by hand; ('B',2) is the only whitelisted cell."""
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    ws["A1"] = cell
    ws["B2"] = white
    ws["A3"] = "=1+1"  # formula must stay byte-equal unless whitelisted
    if extra_sheet:
        wb.create_sheet("Extra")["A1"] = "src"
    wb.save(path)
    wb.close()
    return path


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_verify_output_ok_within_whitelist():
    d = _case("ok")
    src = _book(d / "src.xlsx", sheet="CTB")
    dest = _book(d / "dest.xlsx", sheet="CTB", white=42)
    src_before = _sha(src)

    ok, diffs = verify_output(src, dest, frozenset({("CTB", 2, 2)}))

    assert ok is True and diffs == []
    assert _sha(src) == src_before  # verify never writes to its inputs


def test_verify_output_detects_outside_change_with_coordinates():
    d = _case("outside")
    src = _book(d / "src.xlsx", sheet="CTB")
    dest = _book(d / "dest.xlsx", sheet="CTB", cell="tampered", white=42)

    ok, diffs = verify_output(src, dest, frozenset({("CTB", 2, 2)}))

    assert ok is False
    assert any("CTB!A1" in x and "tampered" in x for x in diffs), diffs


def test_verify_output_detects_formula_replaced_by_literal():
    d = _case("formula")
    src = _book(d / "src.xlsx", sheet="CTB")
    dest = _book(d / "dest.xlsx", sheet="CTB")
    wb = load_workbook(dest)
    wb.active["A3"] = 2  # same displayed value, formula removed
    wb.save(dest)
    wb.close()

    ok, diffs = verify_output(src, dest, frozenset({("CTB", 2, 2)}))

    assert ok is False and any("CTB!A3" in x for x in diffs), diffs


def _array_book(path: Path, *, text: str, ref: str) -> Path:
    """Build a workbook with one array formula outside any whitelist."""
    wb = Workbook()
    ws = wb.active
    ws.title = "CTB"
    ws[ref.split(":")[0]] = ArrayFormula(ref, text)
    wb.save(path)
    wb.close()
    return path


def test_verify_output_identical_array_formula_is_not_a_diff():
    d = _case("array_same")
    src = _array_book(d / "src.xlsx", text="=SUM(B1:B2)", ref="A1:A2")
    dest = _array_book(d / "dest.xlsx", text="=SUM(B1:B2)", ref="A1:A2")

    ok, diffs = verify_output(src, dest, frozenset())

    assert ok is True and diffs == [], diffs


def test_verify_output_different_array_formula_is_a_diff():
    d = _case("array_diff")
    src = _array_book(d / "src.xlsx", text="=SUM(B1:B2)", ref="A1:A2")
    dest = _array_book(d / "dest.xlsx", text="=SUM(C1:C2)", ref="A1:A2")

    ok, diffs = verify_output(src, dest, frozenset())

    assert ok is False and any("CTB!A1" in x for x in diffs), diffs


def test_verify_output_detects_sheet_set_change():
    d = _case("sheet")
    src = _book(d / "src.xlsx", sheet="CTB")
    dest = _book(d / "dest.xlsx", sheet="CTB", extra_sheet=True)

    ok, diffs = verify_output(src, dest, frozenset())

    assert ok is False and any("Extra" in x for x in diffs), diffs


def _report() -> RunReport:
    return RunReport(
        run_id="run-A",
        status="PARTIAL",
        input_path="in.xlsx",
        ctb_path="ctb.xlsx",
        output_path="output/processed/ctb_run-A.xlsx",
        report_dir="output/reports/run-A",
        period="2026-12-14",
        period_source="cli",
        changes=[
            WriteOp("M1", 3, 44, "2026-12-14", 0.0, 8.0, "roll_forward"),
            WriteOp("M2", 6, 45, "2026-12-21", 5.0, 0.0, "boundary_overflow"),
        ],
        zero_skipped_count=2708,
        conflicts=[
            Conflict("M3", "LOCKED_WEEK_TARGET", "2026-11-30", "已发货周，拒绝覆盖", 12),
            Conflict("M4", "MATERIAL_NOT_FOUND", None, "CTB 无该物料", 20),
            Conflict("M5", "LOCKED_WEEK_TARGET", "2026-12-07", "历史数据不可改", 30),
        ],
        untouched=["M9", "M10"],
        validation_errors=["一行数量为负"],
        started_at="2026-12-11T10:00:00",
        finished_at="2026-12-11T10:00:05",
    )


def _read_csv(path: Path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.reader(f))


def test_build_report_writes_four_auditable_files():
    dest_dir = _case("report") / "run-A"

    path = build_report(_report(), dest_dir)

    assert path == dest_dir / "report.md"
    assert {p.name for p in dest_dir.iterdir()} == {
        "changes.csv", "conflicts.csv", "untouched.csv", "report.md"
    }
    assert all(p.stat().st_size > 0 for p in dest_dir.iterdir())

    rows = _read_csv(dest_dir / "changes.csv")
    assert rows[0] == ["material_id", "row", "col", "week_key", "old_value", "new_value", "reason"]
    assert rows[1] == ["M1", "3", "44", "2026-12-14", "0.0", "8.0", "roll_forward"]
    assert len(rows) == 3

    rows = _read_csv(dest_dir / "conflicts.csv")
    assert rows[0] == ["material_id", "kind", "week_key", "detail", "source_row"]
    # Every conflict present, including both LOCKED_WEEK_TARGET; None -> blank.
    assert [r[1] for r in rows[1:]] == [
        "LOCKED_WEEK_TARGET", "MATERIAL_NOT_FOUND", "LOCKED_WEEK_TARGET"
    ]
    assert rows[2][2] == ""

    assert _read_csv(dest_dir / "untouched.csv") == [["material_id"], ["M9"], ["M10"]]

    md = (dest_dir / "report.md").read_text(encoding="utf-8")
    for token in [
        "run-A", "2026-12-14", "cli", "2708", "PARTIAL", "LOCKED_WEEK_TARGET: 2",
        "MATERIAL_NOT_FOUND: 1", "一行数量为负", "且为 0，非漏算",
    ]:
        assert token in md, token


def test_build_report_handles_empty_lists():
    from dataclasses import replace

    r = replace(
        _report(),
        changes=[], conflicts=[], untouched=[], validation_errors=[],
        status="SUCCESS",
    )

    path = build_report(r, _case("report_empty"))

    for name in ["changes.csv", "conflicts.csv", "untouched.csv"]:
        assert len(_read_csv(path.parent / name)) == 1  # header only, file exists
    md = path.read_text(encoding="utf-8")
    assert "- (无)" in md and "零值跳过格数: 2708" in md


def test_build_report_is_idempotent_rewrite():
    d = _case("report") / "run-A"
    build_report(_report(), d)
    build_report(_report(), d)
    assert {p.name for p in d.iterdir()} == {
        "changes.csv", "conflicts.csv", "untouched.csv", "report.md"
    }
