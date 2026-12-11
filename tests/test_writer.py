"""P1-4 — core.ctb_writer whitelist writer tests (contract v1.8, §2.4 / C3)."""
from __future__ import annotations

import hashlib
import shutil
import tempfile
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from core.ctb_writer import (
    FormulaWriteError,
    WriteNotAllowedError,
    WriteVerificationError,
    apply_plan,
    output_path,
)
from core.models import Conflict, RollForwardPlan, WriteOp, ZeroCell


SHEET = "CTB 12.3"


# Local tmp_path: pytest's built-in creates dirs with mode=0o700, which the
# workspace-write sandbox denies writes into. mkdtemp uses default mode and
# lands in the system temp dir, never in output/ (that is real output).
@pytest.fixture
def tmp_path():
    d = Path(tempfile.mkdtemp(prefix="ctb_writer_"))
    yield d
    shutil.rmtree(d, ignore_errors=True)


def make_plan(ops=(), zeros=()) -> RollForwardPlan:
    return RollForwardPlan(
        write_ops=tuple(ops),
        zero_cells=tuple(zeros),
        conflicts=(),
        untouched_materials=(),
        processed_materials=(),
        notes=(),
    )


def make_op(row: int, col: int, new_value: float, *, material: str = "M1") -> WriteOp:
    return WriteOp(
        material_id=material,
        row=row,
        col=col,
        week_key="2026-W02",
        old_value=0.0,
        new_value=new_value,
        reason="roll_forward",
    )


@pytest.fixture
def src(tmp_path: Path) -> Path:
    """Minimal CTB: Demand row 3, SP row 4, Balance row 5 with the chain formula."""
    wb = Workbook()
    ws = wb.active
    ws.title = SHEET
    ws.cell(3, 30, 10)          # Demand/week cell
    ws.cell(4, 30, 5)           # SP/week cell — must stay untouched
    ws.cell(5, 30, "=AD4+AE5-AE4")  # Balance chain formula — must stay untouched
    ws.cell(3, 10, "=VLOOKUP(E3,X!A:C,3,FALSE)")  # unrelated formula
    path = tmp_path / "ctb_src.xlsx"
    wb.save(path)
    wb.close()
    return path


def test_apply_plan_writes_whitelisted_cells(src: Path, tmp_path: Path):
    """Happy path: only whitelisted Demand×week cells change; verify read-back."""
    allowed = frozenset({(SHEET, 3, 30)})
    dest = tmp_path / "out.xlsx"
    apply_plan(src, make_plan([make_op(3, 30, 42)]), dest, allowed)

    wb = load_workbook(dest, data_only=False)
    try:
        assert wb[SHEET].cell(3, 30).value == 42
        assert wb[SHEET].cell(4, 30).value == 5                    # SP untouched
        assert wb[SHEET].cell(5, 30).value == "=AD4+AE5-AE4"       # Balance intact
        assert wb[SHEET].cell(3, 10).value == "=VLOOKUP(E3,X!A:C,3,FALSE)"
    finally:
        wb.close()


def test_out_of_whitelist_rejects_whole_plan_zero_disk(src: Path, tmp_path: Path):
    """One illegal op anywhere rejects the plan before any cell is written."""
    allowed = frozenset({(SHEET, 3, 30)})
    dest = tmp_path / "out.xlsx"
    plan = make_plan([make_op(3, 30, 42), make_op(4, 30, 99)])  # 4,30 = SP row

    with pytest.raises(WriteNotAllowedError):
        apply_plan(src, plan, dest, allowed)

    assert not dest.exists(), "no formal output on rejection"
    assert not list(tmp_path.glob("*.tmp")), "no leftover temp file"
    src_wb = load_workbook(src, data_only=False)
    try:
        assert src_wb[SHEET].cell(3, 30).value == 10, "source never mutated"
    finally:
        src_wb.close()


def test_sp_row_never_written_even_if_source_has_value(src: Path, tmp_path: Path):
    """Whitelist covering only Demand rows must reject any SP-row write op."""
    allowed = frozenset({(SHEET, 3, 30)})  # no SP/balance rows
    with pytest.raises(WriteNotAllowedError):
        apply_plan(src, make_plan([make_op(4, 30, 99)]), tmp_path / "x.xlsx", allowed)


def test_formula_cell_rejected(src: Path, tmp_path: Path):
    """data_type == 'f' (even when whitelisted) raises FormulaWriteError."""
    wb = load_workbook(src, data_only=False)
    try:
        wb[SHEET].cell(3, 30, "=1+1")  # turn the target into a formula
        wb.save(src)
    finally:
        wb.close()
    allowed = frozenset({(SHEET, 3, 30)})
    dest = tmp_path / "out.xlsx"
    with pytest.raises(FormulaWriteError):
        apply_plan(src, make_plan([make_op(3, 30, 42)]), dest, allowed)
    assert not dest.exists()


def test_src_bytes_unchanged(src: Path, tmp_path: Path):
    before = hashlib.sha256(src.read_bytes()).hexdigest()
    apply_plan(
        src,
        make_plan([make_op(3, 30, 42)]),
        tmp_path / "out.xlsx",
        frozenset({(SHEET, 3, 30)}),
    )
    assert hashlib.sha256(src.read_bytes()).hexdigest() == before


def test_zero_clear_written_and_zero_cells_ignored(src: Path, tmp_path: Path):
    """new_value=0 must be written when present in write_ops; zero_cells never are."""
    wb = load_workbook(src, data_only=False)
    try:
        wb[SHEET].cell(3, 30, 7)
        wb.save(src)
    finally:
        wb.close()

    zero = ZeroCell(SHEET, 3, 31, "M1", "2026-W03")
    plan = make_plan([make_op(3, 30, 0)], zeros=[zero])
    allowed = frozenset({(SHEET, 3, 30)})  # 3,31 (zero cell) NOT allowed
    dest = tmp_path / "out.xlsx"
    apply_plan(src, plan, dest, allowed)

    wb = load_workbook(dest, data_only=False)
    try:
        assert wb[SHEET].cell(3, 30).value == 0
        assert wb[SHEET].cell(3, 31).value is None  # not written
    finally:
        wb.close()


def test_output_filename_contains_run_id_and_lands_in_processed(tmp_path: Path):
    dest = output_path(tmp_path, "2026-12-07", "run-abc123")
    assert dest.parent.name == "processed"
    assert dest.name == "CTB_2026-12-07_run-abc123.xlsx"
    assert dest.parent.is_dir() or not dest.parent.exists()  # created on write
    assert "run-abc123" in dest.name


def test_verification_failure_leaves_no_formal_output(src: Path, tmp_path: Path, monkeypatch):
    """Inject a bad read-back; assert the .tmp is removed and no dest is published."""
    import core.ctb_writer as writer

    original = writer._verify_written

    def bad_verify(path, sheet, ops):
        raise WriteVerificationError("injected")

    monkeypatch.setattr(writer, "_verify_written", bad_verify)
    dest = tmp_path / "out.xlsx"
    with pytest.raises(WriteVerificationError):
        apply_plan(src, make_plan([make_op(3, 30, 42)]), dest, frozenset({(SHEET, 3, 30)}))
    assert not dest.exists()
    assert not list(tmp_path.glob("*.tmp"))
    monkeypatch.setattr(writer, "_verify_written", original)
