"""P1-8 — processor.run orchestration (contract v1.8 §2.7 / ARCHITECTURE §3).

Uses the desensitized fixtures to exercise all five statuses plus period
consistency, the idempotency last-record defect, force reruns, and
unwritable-output handling.
"""
from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

import pytest

from core import ctb_audit, ctb_parser, ctb_writer, idempotency
from core.models import Conflict, RunRecord
from modules.demand_roll_forward import processor

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures"
CTB = FIX / "ctb_sample.xlsx"
INPUT = FIX / "input_sample.xlsx"
PERIOD = "2026-12-07"


@pytest.fixture
def tmp_path():
    # 不写进 output/（那是真实产物目录）；mkdtemp 用默认权限，
    # 因为 pytest 自带 tmp_path 建的是 0o700 目录，部分沙箱会拒绝写入。
    d = Path(tempfile.mkdtemp(prefix="ctb_proc_"))
    yield d
    shutil.rmtree(d, ignore_errors=True)


def _run(tmp_path, **kw):
    defaults = dict(
        ctb_path=CTB,
        input_path=INPUT,
        output_root=tmp_path / "out",
        state_path=tmp_path / "state" / "idempotency.json",
        # 生产配置是 derive_from_today：不注入 today 会用 date.today()，测试随时间漂移。
        # 钉死当天；时间前移用例显式覆盖。
        today="2026-12-14",
    )
    defaults.update(kw)
    return processor.run(**defaults)


def _report_files(report_dir) -> set[str]:
    return {p.name for p in Path(report_dir).iterdir()} if Path(report_dir).exists() else set()


def _read_state(state_path) -> list[dict]:
    p = Path(state_path)
    return json.loads(p.read_text(encoding="utf-8"))["runs"] if p.exists() else []


# 1. Full success
def test_full_success(tmp_path):
    rep = _run(tmp_path)
    assert rep.status == "SUCCESS"
    assert rep.period == PERIOD and rep.period_source == "derived"
    assert rep.output_path and Path(rep.output_path).is_file()
    assert _report_files(rep.report_dir) == {
        "changes.csv", "conflicts.csv", "untouched.csv", "report.md"
    }
    assert rep.validation_errors == []
    recs = _read_state(tmp_path / "state" / "idempotency.json")
    assert len(recs) == 1 and recs[0]["status"] == "SUCCESS"


# 2. Partial conflict (monkeypatch the planner to inject one unknown material)
def test_partial_conflict(tmp_path, monkeypatch):
    from core.models import RollForwardPlan
    from modules.demand_roll_forward import algorithm

    real = algorithm.plan_roll_forward

    def with_conflict(ctb, records, rules):
        plan = real(ctb, records, rules)
        conflict = Conflict("UNKNOWN", "MATERIAL_NOT_FOUND", None, "未知物料", 1)
        return RollForwardPlan(
            write_ops=plan.write_ops, zero_cells=plan.zero_cells,
            conflicts=plan.conflicts + (conflict,),
            untouched_materials=plan.untouched_materials,
            processed_materials=plan.processed_materials, notes=plan.notes,
        )

    # A5 对照基线：先在不注入冲突时跑一遍，取正常物料应有的写入
    baseline = _run(tmp_path / "baseline",
                    state_path=tmp_path / "baseline" / "state" / "idem.json")
    monkeypatch.setattr(processor, "plan_roll_forward", with_conflict)
    rep = _run(tmp_path, state_path=tmp_path / "state" / "idem.json")
    assert rep.status == "PARTIAL"
    assert rep.conflicts and any(c.material_id == "UNKNOWN" for c in rep.conflicts)
    assert rep.output_path and Path(rep.output_path).is_file()
    # A5：单个冲突不影响正常物料——写入格与无冲突时完全相同
    assert baseline.status == "SUCCESS", baseline.validation_errors
    assert len(rep.changes) == len(baseline.changes) > 0
    assert [(c.material_id, c.week_key, c.new_value) for c in rep.changes] == [
        (c.material_id, c.week_key, c.new_value) for c in baseline.changes
    ]


# 3. Idempotent rejection
def test_idempotent_rejection(tmp_path):
    first = _run(tmp_path)
    outs_before = set(Path(tmp_path / "out" / "processed").glob("*.xlsx"))
    second = _run(tmp_path)
    assert second.status == "REJECTED"
    assert second.output_path == first.output_path
    assert set(Path(tmp_path / "out" / "processed").glob("*.xlsx")) == outs_before
    assert len(_read_state(tmp_path / "state" / "idempotency.json")) == 1


# 3b. A4b: PARTIAL is not a lock — rerun allowed, exit 1 (not 2), retry_of chained
def test_partial_then_rerun_allowed_a4b(tmp_path, monkeypatch):
    """ACCEPTANCE A4b / ARCHITECTURE §4: PARTIAL 允许重跑（charter 规则：
    失败与部分成功必须有恢复机制），第二次仍是 PARTIAL 并记 retry_of。"""
    from core.models import RollForwardPlan
    from modules.demand_roll_forward import algorithm

    real = algorithm.plan_roll_forward

    def with_conflict(ctb, records, rules):
        plan = real(ctb, records, rules)
        conflict = Conflict("UNKNOWN", "MATERIAL_NOT_FOUND", None, "未知物料", 1)
        return RollForwardPlan(
            write_ops=plan.write_ops, zero_cells=plan.zero_cells,
            conflicts=plan.conflicts + (conflict,),
            untouched_materials=plan.untouched_materials,
            processed_materials=plan.processed_materials, notes=plan.notes,
        )

    monkeypatch.setattr(processor, "plan_roll_forward", with_conflict)
    first = _run(tmp_path)
    assert first.status == "PARTIAL"

    second = _run(tmp_path)
    assert second.status == "PARTIAL", "PARTIAL 不得被幂等拒绝锁死"
    assert second.run_id != first.run_id
    assert second.output_path and Path(second.output_path).is_file()

    recs = _read_state(tmp_path / "state" / "idempotency.json")
    assert len(recs) == 2
    assert recs[1]["retry_of"] == recs[0]["run_id"]
    assert recs[1]["status"] == "PARTIAL"


# 4. Validation failure (negative qty input fixture)
def test_invalid_input(tmp_path, monkeypatch):
    bad_input = tmp_path / "bad_input.xlsx"
    from openpyxl import load_workbook, Workbook

    wb = load_workbook(INPUT)
    ws = wb.active
    ws.cell(2, 35).value = -5
    wb.save(bad_input)
    wb.close()
    rep = _run(tmp_path, input_path=bad_input)
    assert rep.status == "INVALID_INPUT"
    assert rep.validation_errors
    assert not (tmp_path / "out" / "processed").exists()
    assert not (tmp_path / "state" / "idempotency.json").exists()


# 5. Write-verification failure → FAILED + isolation
def test_write_verify_failure_isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(processor.ctb_audit, "verify_output", lambda *a: (False, ["单元格不一致"]))
    rep = _run(tmp_path)
    assert rep.status == "FAILED"
    assert rep.output_path is None
    assert "单元格不一致" in rep.validation_errors
    processed = tmp_path / "out" / "processed"
    assert not processed.exists() or not list(processed.glob("*.xlsx"))
    archives = list((tmp_path / "out" / "archive").glob("failed_*"))
    assert len(archives) == 1
    assert list(archives[0].glob("*.xlsx"))


# 6. Period consistency
def test_period_consistency(tmp_path):
    bad = _run(tmp_path, period="WRONG-PERIOD")
    assert bad.status == "INVALID_INPUT"
    assert any("期次" in e for e in bad.validation_errors)
    assert not (tmp_path / "out" / "processed").exists()

    ok = _run(tmp_path, period=PERIOD)
    assert ok.status == "SUCCESS" and ok.period_source == "cli"


# 7. Idempotency defect regression: SUCCESS then FAILED must still reject
def test_success_then_failed_still_rejected(tmp_path):
    first = _run(tmp_path)
    key = idempotency.make_key(
        idempotency.file_sha256(INPUT),
        idempotency.file_sha256(CTB),
        PERIOD,
        "demand_roll_forward",
    )
    state = tmp_path / "state" / "idempotency.json"
    runs = _read_state(state)
    runs.append(dict(runs[0], run_id="later_failed", status="FAILED"))
    state.write_text(json.dumps({"version": 1, "runs": runs}), encoding="utf-8")
    assert idempotency.lookup(state, key).run_id == "later_failed"  # last is FAILED

    rep = _run(tmp_path)
    assert rep.status == "REJECTED"
    assert any("later_failed" in e or first.run_id in e for e in rep.validation_errors)


# 9. C8-6 累积不丢：第二批以上一批的交付副本为基线，已写入的格不会被回退
def test_second_batch_keeps_first_batch_writes(tmp_path):
    """C8-6：base_path 指向上一批产物时，已写入的格保持不动。

    反例对照：base_path=None（回到源 CTB）时同一格退回旧值，证明是基线在承载累积。
    用「第二批 Input 里没有该物料」来模拟下一批只覆盖部分物料——按 v1.9 缺席物料整块
    跳过，若没有基线，CTB 里那一格会停在旧值。
    """
    from openpyxl import load_workbook

    MARK = 111
    probe = _run(tmp_path / "probe", state_path=tmp_path / "probe" / "state" / "idem.json")
    op = probe.changes[0]
    row, col, expected = op.row, op.col, op.new_value
    assert expected != MARK

    # 上一批还没写过这一格：旧文件里该格是 MARK
    older = tmp_path / "older.xlsx"
    shutil.copy(CTB, older)
    wb = load_workbook(older)
    wb.worksheets[0].cell(row=row, column=col).value = MARK
    wb.save(older)
    wb.close()

    # 第一批：以 older 为源，写下 expected
    b1 = _run(tmp_path / "b1", ctb_path=older,
              state_path=tmp_path / "b1" / "state" / "idem.json")
    assert b1.status == "SUCCESS", b1.validation_errors
    wb = load_workbook(b1.output_path)
    assert wb.worksheets[0].cell(row=row, column=col).value == expected
    wb.close()

    # 第二批 Input：把该物料整行删掉 → 本批不涉及它
    narrow = tmp_path / "input_narrow.xlsx"
    shutil.copy(INPUT, narrow)
    wb = load_workbook(narrow)
    ws = wb.worksheets[0]
    mat_col = 9
    for r in range(ws.max_row, 0, -1):
        if str(ws.cell(row=r, column=mat_col).value or "").strip() == op.material_id:
            ws.delete_rows(r)
    wb.save(narrow)
    wb.close()

    # 接基线：该格保持第一批写入的值（累积不丢）
    b2 = _run(tmp_path / "b2", ctb_path=older, input_path=narrow,
              base_path=b1.output_path,
              state_path=tmp_path / "b2" / "state" / "idem.json")
    assert b2.status == "SUCCESS", b2.validation_errors
    assert b2.base_path_used == str(b1.output_path)
    wb = load_workbook(b2.output_path)
    assert wb.worksheets[0].cell(row=row, column=col).value == expected
    wb.close()

    # 反例对照：不接基线 → 退回 older 里的 MARK，证明累积确实来自 base_path
    b3 = _run(tmp_path / "b3", ctb_path=older, input_path=narrow,
              state_path=tmp_path / "b3" / "state" / "idem.json")
    assert b3.status == "SUCCESS", b3.validation_errors
    wb = load_workbook(b3.output_path)
    assert wb.worksheets[0].cell(row=row, column=col).value == MARK
    wb.close()


# 10. Force rerun
def test_force_rerun(tmp_path):
    first = _run(tmp_path)
    with pytest.raises(ValueError):
        _run(tmp_path, force_rerun=True, force_reason=None)

    rep = _run(tmp_path, force_rerun=True, force_reason="修正")
    assert rep.status == "SUCCESS"
    recs = _read_state(tmp_path / "state" / "idempotency.json")
    forced = [r for r in recs if r.get("forced")]
    assert len(forced) == 1
    assert forced[0]["force_reason"] == "修正"
    assert forced[0]["retry_of"] == first.run_id


# Additional: unwritable output → FAILED, no half artifact
def test_unwritable_output(tmp_path):
    blocker = tmp_path / "blocker.xlsx"
    blocker.write_text("not a directory", encoding="utf-8")
    rep = _run(tmp_path, output_root=blocker / "nested")
    assert rep.status == "FAILED"
    assert rep.output_path is None
    assert rep.validation_errors
    assert all("Traceback" not in e for e in rep.validation_errors)


# Additional: user report never contains a Python stack trace
def test_user_report_has_no_traceback(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("kaboom")

    monkeypatch.setattr(processor.ctb_audit, "verify_output", boom)
    rep = _run(tmp_path)
    assert rep.status == "FAILED"
    assert all("Traceback" not in e and "File \"" not in e for e in rep.validation_errors)
    assert any("kaboom" in e for e in rep.validation_errors)


# --- v1.10 T3: base_path / today / RunReport fields (contract §2.6.1, §2.7) ---

def _mark_a1(src: Path, dst: Path, value: str) -> Path:
    """Copy a CTB and stamp a cell outside the whitelist (A1)."""
    from openpyxl import load_workbook

    shutil.copy(src, dst)
    wb = load_workbook(dst)
    wb.worksheets[0]["A1"] = value
    wb.save(dst)
    wb.close()
    return dst


def test_base_path_used_for_read_and_audit(tmp_path):
    base = _mark_a1(CTB, tmp_path / "base.xlsx", "BASE_MARK")
    src_sha_before = idempotency.file_sha256(CTB)

    rep = _run(tmp_path, base_path=base)

    assert rep.status == "SUCCESS", rep.validation_errors
    assert rep.base_path_used == str(base)
    from openpyxl import load_workbook

    wb = load_workbook(rep.output_path)
    assert wb.worksheets[0]["A1"].value == "BASE_MARK"
    wb.close()
    assert idempotency.file_sha256(CTB) == src_sha_before  # A1: source untouched


def test_base_path_used_none_when_no_base(tmp_path):
    """base_path 未指定时 base_path_used 必须是 None（不是 ""，也不是假值）。"""
    rep = _run(tmp_path)
    assert rep.base_path_used is None


def test_base_path_missing_is_invalid_input(tmp_path):
    rep = _run(tmp_path, base_path=tmp_path / "nope.xlsx")
    assert rep.status == "INVALID_INPUT"
    assert rep.validation_errors
    assert rep.output_path is None
    assert not (tmp_path / "out" / "processed").exists()
    assert not (tmp_path / "state" / "idempotency.json").exists()


def test_period_and_today_flow_to_report(tmp_path):
    # 生产配置为 derive_from_today（v1.10）：锁边界由 period + today 推导。
    rep = _run(tmp_path, today="2026-12-14")
    assert rep.writable_from == "2026-12-14"
    assert rep.lock_mode == "derive_from_today"
    # base_path=None means "read the source CTB" — must be None, not "".
    assert rep.base_path_used is None

    # 时间前移：today 往后推，writable_from 随之前移（C8）。
    other = _run(tmp_path / "other", today="2027-01-11")
    assert other.writable_from == "2027-01-11"
    assert other.lock_mode == "derive_from_today"


def test_idempotency_key_uses_ctb_path_not_base(tmp_path):
    base1 = _mark_a1(CTB, tmp_path / "base1.xlsx", "BASE_ONE")
    base2 = _mark_a1(CTB, tmp_path / "base2.xlsx", "BASE_TWO")

    first = _run(tmp_path, base_path=base1)
    assert first.status == "SUCCESS"
    second = _run(tmp_path, base_path=base2)
    assert second.status == "REJECTED"
    assert second.output_path == first.output_path
