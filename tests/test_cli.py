"""P2-1: 完整 CLI 参数 / processor 调用 / 退出码 / 中文输出。

不跑真实 Excel：用 monkeypatch 替换 processor.run 返回伪造 RunReport。
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from core.models import RunReport
from interfaces import cli
from modules.demand_roll_forward import processor

REPO = Path(__file__).resolve().parent.parent
CTB = "ctb.xlsx"
INPUT = "input.xlsx"


def _report(status: str, **kw) -> RunReport:
    defaults = dict(
        run_id="r1", status=status, input_path=INPUT, ctb_path=CTB,
        output_path=None, report_dir="reports/r1", period="2026-12-07",
        period_source="derived", changes=[], zero_skipped_count=0,
        conflicts=[], untouched=[], validation_errors=[],
        started_at="s", finished_at="f",
    )
    defaults.update(kw)
    return RunReport(**defaults)


# 1. 参数缺失 -> 退出码 2（保留 argparse 默认语义）
@pytest.mark.parametrize("argv", [
    ["--input", INPUT],
    ["--ctb", CTB],
    [],
])
def test_missing_required_args_exit2(argv, capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(argv)
    assert exc.value.code == 2
    assert "--ctb" in capsys.readouterr().err


# 2. --force-rerun 无 --reason -> 退出码 3 + 中文提示，且不调用 processor
def test_force_rerun_without_reason_exit3(capsys, monkeypatch):
    def forbidden(*a, **k):
        raise AssertionError("processor.run must not be called")
    monkeypatch.setattr(processor, "run", forbidden)
    code = cli.main(["--ctb", CTB, "--input", INPUT, "--force-rerun"])
    assert code == 3
    out = capsys.readouterr()
    assert "输入非法" in out.out + out.err
    assert "Traceback" not in out.out + out.err


# 3. --reason 无 --force-rerun -> 同样退出码 3
def test_reason_without_force_rerun_exit3(capsys, monkeypatch):
    monkeypatch.setattr(processor, "run", lambda *a, **k: pytest.fail("must not run"))
    assert cli.main(["--ctb", CTB, "--input", INPUT, "--reason", "x"]) == 3
    out = capsys.readouterr()
    assert "输入非法" in out.out + out.err


# 4. 五种状态 -> 退出码 + 中文关键词
@pytest.mark.parametrize("status,code,keyword", [
    ("SUCCESS", 0, "全部物料处理成功"),
    ("PARTIAL", 1, "部分成功"),
    ("REJECTED", 2, "幂等拒绝"),
    ("INVALID_INPUT", 3, "输入非法"),
    ("FAILED", 4, "处理失败"),
])
def test_status_exit_codes_and_chinese(status, code, keyword, capsys, monkeypatch):
    rep = _report(
        status,
        output_path="processed/out.xlsx" if status in ("SUCCESS", "PARTIAL") else None,
        validation_errors=["示例错误"] if status == "INVALID_INPUT" else [],
    )
    monkeypatch.setattr(processor, "run", lambda *a, **k: rep)
    assert cli.main(["--ctb", CTB, "--input", INPUT]) == code
    out = capsys.readouterr().out
    assert keyword in out
    assert "报告目录" in out
    assert "Traceback" not in out


# 5. REJECTED 必须打印既有输出路径
def test_rejected_prints_existing_output_path(capsys, monkeypatch):
    rep = _report("REJECTED", output_path="processed/original.xlsx")
    monkeypatch.setattr(processor, "run", lambda *a, **k: rep)
    assert cli.main(["--ctb", CTB, "--input", INPUT]) == 2
    assert "processed/original.xlsx" in capsys.readouterr().out


# 6. period 原样透传（None / 显式值），output_root / state_path 作为 keyword-only 传入
@pytest.mark.parametrize("period", [None, "2026-12-07"])
def test_period_and_paths_passthrough(period, monkeypatch):
    captured = {}

    def fake_run(ctb, inp, per, *, output_root, state_path, force_rerun=False, force_reason=None):
        captured.update(
            ctb=ctb, inp=inp, per=per, output_root=output_root,
            state_path=state_path, force_rerun=force_rerun, force_reason=force_reason,
        )
        return _report("SUCCESS")

    monkeypatch.setattr(processor, "run", fake_run)
    argv = ["--ctb", CTB, "--input", INPUT]
    if period is not None:
        argv += ["--period", period]
    argv += ["--output-root", "myout", "--state-path", "mystate.json"]
    assert cli.main(argv) == 0
    assert captured["ctb"] == CTB and captured["inp"] == INPUT
    assert captured["per"] == period
    assert captured["output_root"] == "myout"
    assert captured["state_path"] == "mystate.json"
    assert captured["force_rerun"] is False and captured["force_reason"] is None


# 7. 合法强制重跑：reason 原文透传
def test_force_reason_passthrough(monkeypatch):
    captured = {}

    def fake_run(ctb, inp, per, *, output_root, state_path, force_rerun=False, force_reason=None):
        captured.update(force_rerun=force_rerun, force_reason=force_reason)
        return _report("SUCCESS")

    monkeypatch.setattr(processor, "run", fake_run)
    reason = "客户改单：" + "细节" * 100
    assert cli.main([
        "--ctb", CTB, "--input", INPUT, "--force-rerun", "--reason", reason,
    ]) == 0
    assert captured["force_rerun"] is True
    assert captured["force_reason"] == reason  # verbatim


# 8. core.InvalidInputError -> 退出码 3 + 中文，无 traceback
def test_core_invalid_input_error_to_exit3(capsys, monkeypatch):
    from core.ctb_parser import InvalidInputError as CoreInvalidInputError

    def boom(*a, **k):
        raise CoreInvalidInputError("表头缺失")

    monkeypatch.setattr(processor, "run", boom)
    assert cli.main(["--ctb", CTB, "--input", INPUT]) == 3
    captured = capsys.readouterr()
    out = captured.out + captured.err
    assert "输入非法" in out and "表头缺失" in out
    assert "Traceback" not in out


# 9. 未预期异常 -> 退出码 4 + 中文，无 traceback
def test_unexpected_exception_to_exit4(capsys, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr(processor, "run", boom)
    assert cli.main(["--ctb", CTB, "--input", INPUT]) == 4
    captured = capsys.readouterr()
    out = captured.out + captured.err
    assert "处理失败" in out and "boom" in out
    assert "Traceback" not in out


# 10. --help 正常打印
def test_help(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["--help"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    for token in ("--ctb", "--input", "--period", "--force-rerun", "--reason"):
        assert token in out


# 11. 子进程也不打印 traceback（force-rerun 无 reason 路径）
def test_cli_no_traceback_subprocess():
    proc = subprocess.run(
        [sys.executable, "-m", "interfaces.cli", "--ctb", CTB, "--input", INPUT, "--force-rerun"],
        cwd=REPO, capture_output=True, text=True,
    )
    assert proc.returncode == 3
    assert "Traceback" not in proc.stdout + proc.stderr
    assert "输入非法" in proc.stdout + proc.stderr
