"""P1-4 — whitelist-only CTB writer (contract v1.8, §2.4).

No parsing, validation or roll-forward arithmetic lives here. The caller hands
us an explicit ``allowed_cells`` whitelist of (sheet, row, col) triples; this
module writes exactly the cells listed in ``plan.write_ops`` and nothing else.

The whole plan is validated before a single cell is touched: any out-of-whitelist
coordinate or any formula target rejects the plan with zero bytes written.
"""
from __future__ import annotations

import os
from pathlib import Path

from openpyxl import load_workbook

from core.models import RollForwardPlan, WriteOp


class CTBError(Exception):
    """Base class for business errors raised by core modules (Constraints §7)."""


class WriteNotAllowedError(CTBError):
    """A write target is outside the (sheet, row, col) whitelist."""


class FormulaWriteError(CTBError):
    """A write target is a formula cell — writing it would destroy a derived value."""


class WriteVerificationError(CTBError):
    """A written cell did not read back the expected value."""


def output_path(output_root: str | Path, period: str, run_id: str) -> Path:
    """Build the §3 filename CTB_{period}_{run_id}.xlsx under output/processed/."""
    return Path(output_root) / "processed" / f"CTB_{period}_{run_id}.xlsx"


def _resolve_sheet(wb, allowed_cells: frozenset[tuple[str, int, int]]) -> str:
    """Pick the sheet a WriteOp targets.

    ponytail: WriteOp (§1.5) carries no sheet field, so infer it from the
    whitelist — the real CTB has one data sheet. Upgrade path: add `sheet` to
    WriteOp in a contract major bump and read it here directly.
    """
    sheets = {name for name, _, _ in allowed_cells}
    name = next(iter(sheets)) if len(sheets) == 1 else wb.active.title
    if name not in wb.sheetnames:
        raise WriteNotAllowedError(f"白名单引用的 sheet 不存在: {name!r}")
    return name


def _validate_plan(
    wb,
    sheet: str,
    ops: tuple[WriteOp, ...],
    allowed_cells: frozenset[tuple[str, int, int]],
) -> None:
    """Full pre-flight check; called before any cell is mutated or saved."""
    # Pass 1 — whitelist: reject the entire plan if ANY coordinate is illegal.
    for op in ops:
        if (sheet, op.row, op.col) not in allowed_cells:
            raise WriteNotAllowedError(
                f"写入坐标不在白名单: {sheet}!R{op.row}C{op.col} (物料 {op.material_id})"
            )
    # Pass 2 — formula guard. data_only=False so cached values cannot mask a formula.
    ws = wb[sheet]
    for op in ops:
        if ws.cell(op.row, op.col).data_type == "f":
            raise FormulaWriteError(
                f"拒绝写入公式单元格: {sheet}!R{op.row}C{op.col} (物料 {op.material_id})"
            )


def _verify_written(
    path: str | Path,
    sheet: str,
    ops: tuple[WriteOp, ...],
) -> None:
    """Re-open the saved file and read back every written cell."""
    # openpyxl refuses unknown suffixes; pass a file object so a ".tmp" name is fine.
    handle = open(path, "rb")
    wb = load_workbook(handle, data_only=False)
    try:
        ws = wb[sheet]
        for op in ops:
            actual = ws.cell(op.row, op.col).value
            if actual != op.new_value:
                raise WriteVerificationError(
                    f"写后校验失败: {sheet}!R{op.row}C{op.col} "
                    f"期望 {op.new_value!r}, 实读 {actual!r}"
                )
    finally:
        wb.close()
        handle.close()


def apply_plan(
    src_path: str | Path,
    plan: RollForwardPlan,
    dest_path: str | Path,
    allowed_cells: frozenset[tuple[str, int, int]],
) -> None:
    """Apply ``plan.write_ops`` to a new workbook at ``dest_path``.

    ``src_path`` is opened read-only and never saved back to; writes hit a
    ``.tmp`` sibling that is atomically renamed into place only after a clean
    read-back. Zero-value handling is the algorithm's job: every op in
    ``write_ops`` is written verbatim (including ``new_value == 0``), and
    ``zero_cells`` are never touched.
    """
    wb = load_workbook(src_path, data_only=False)
    try:
        sheet = _resolve_sheet(wb, allowed_cells)
        _validate_plan(wb, sheet, plan.write_ops, allowed_cells)

        ws = wb[sheet]
        for op in plan.write_ops:
            ws.cell(op.row, op.col).value = op.new_value

        dest = Path(dest_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".tmp")
        try:
            wb.save(tmp)
            _verify_written(tmp, sheet, plan.write_ops)
            os.replace(tmp, dest)
        finally:
            if tmp.exists():
                tmp.unlink()
    finally:
        wb.close()
