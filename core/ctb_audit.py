"""P1-6 — write-time audit (contract v1.8, §2.5).

Read-only: verifies that an output workbook differs from its source only inside
the declared whitelist, and serialises a RunReport into four audit files.
"""
from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.formula import ArrayFormula

from core.models import RunReport


def _cell_equal(a, b) -> bool:
    """Compare (value, data_type) with ArrayFormula semantic equality.

    openpyxl's ArrayFormula has no __eq__, so two identical formulas compare
    unequal by identity. Compare .text/.ref instead (plus data_type).
    """
    va, vb = a.value, b.value
    if isinstance(va, ArrayFormula) and isinstance(vb, ArrayFormula):
        return (
            va.text == vb.text
            and tuple(va.ref) == tuple(vb.ref)
            and a.data_type == b.data_type
        )
    return (va, a.data_type) == (vb, b.data_type)


def verify_output(
    src_path: str | Path,
    dest_path: str | Path,
    allowed_cells: frozenset[tuple[str, int, int]],
) -> tuple[bool, list[str]]:
    """Compare src/dest cell by cell; only (sheet, row, col) in allowed_cells may differ.

    Returns (ok, diffs). Values *and* cell types are compared so a formula
    replaced by a literal of the same value is still reported.
    """
    diffs: list[str] = []
    wb_src = load_workbook(src_path, data_only=False)
    wb_dst = load_workbook(dest_path, data_only=False)
    try:
        src_sheets, dst_sheets = set(wb_src.sheetnames), set(wb_dst.sheetnames)
        diffs.extend(f"sheet missing in dest: {n}" for n in sorted(src_sheets - dst_sheets))
        diffs.extend(f"sheet present only in dest: {n}" for n in sorted(dst_sheets - src_sheets))

        for name in sorted(src_sheets & dst_sheets):
            ws_src, ws_dst = wb_src[name], wb_dst[name]
            max_row = max(ws_src.max_row, ws_dst.max_row)
            max_col = max(ws_src.max_column, ws_dst.max_column)
            for row in range(1, max_row + 1):
                for col in range(1, max_col + 1):
                    if (name, row, col) in allowed_cells:
                        continue
                    a, b = ws_src.cell(row, col), ws_dst.cell(row, col)
                    if _cell_equal(a, b):
                        continue
                    coord = f"{name}!{get_column_letter(col)}{row}"
                    detail = (
                        f"src={a.value!r} dest={b.value!r}"
                        if a.value != b.value
                        else f"src_type={a.data_type} dest_type={b.data_type}"
                    )
                    diffs.append(f"{coord}: {detail}")
    finally:
        wb_src.close()
        wb_dst.close()
    # ponytail: values + formula-ness only; styles/merged ranges are out of scope
    # (writer never touches them) — add comparison if that ever changes.
    return (not diffs, diffs)


def build_report(report: RunReport, dest_dir: Path) -> Path:
    """Write changes.csv / conflicts.csv / untouched.csv / report.md; return report.md path."""
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)

    def write_csv(name: str, header: tuple[str, ...], rows) -> None:
        with (dest_dir / name).open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(header)
            writer.writerows(rows)

    write_csv(
        "changes.csv",
        ("material_id", "row", "col", "week_key", "old_value", "new_value", "reason"),
        (
            (c.material_id, c.row, c.col, c.week_key, c.old_value, c.new_value, c.reason)
            for c in report.changes
        ),
    )
    write_csv(
        "conflicts.csv",
        ("material_id", "kind", "week_key", "detail", "source_row"),
        (
            (
                c.material_id,
                c.kind,
                c.week_key or "",
                c.detail,
                "" if c.source_row is None else c.source_row,
            )
            for c in report.conflicts
        ),
    )
    write_csv("untouched.csv", ("material_id",), ((m,) for m in report.untouched))

    by_kind = Counter(c.kind for c in report.conflicts)
    lines = [
        f"# 运行报告 {report.run_id}",
        "",
        f"- 状态: {report.status}",
        f"- 期次: {report.period}",
        f"- 期次来源: {report.period_source}",
        f"- 输入: {report.input_path}",
        f"- CTB: {report.ctb_path}",
        f"- 输出: {report.output_path or '(无)'}",
        f"- 报告目录: {report.report_dir or '(无)'}",
        f"- 开始时间: {report.started_at}",
        f"- 结束时间: {report.finished_at}",
        f"- 写入格数: {len(report.changes)}",
        f"- 零值跳过格数: {report.zero_skipped_count}（算过且为 0，非漏算）",
        f"- 冲突数: {len(report.conflicts)}",
        f"- 未更新物料数: {len(report.untouched)}",
        "",
        "## 冲突分类",
        "",
    ]
    lines += [f"- {kind}: {n}" for kind, n in sorted(by_kind.items())] or ["- (无)"]
    lines += ["", "## 校验错误", ""]
    lines += [f"- {e}" for e in report.validation_errors] or ["- (无)"]
    (dest_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return dest_dir / "report.md"
