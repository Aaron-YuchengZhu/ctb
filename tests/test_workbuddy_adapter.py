"""P3-1 — WorkBuddy Skill adapter (contract v1.8 §2.9, ARCHITECTURE §2.3).

Monkeypatches ``processor.run`` with a fake RunReport; asserts field搬运 only,
constant message mapping, no exception leakage, no traceback, and period透传.
"""
from __future__ import annotations

import pytest

from core.ctb_parser import InvalidInputError
from core.models import Conflict, RunReport, WriteOp
from interfaces import workbuddy_adapter as adapter
from modules.demand_roll_forward import processor

REQUIRED = {
    "status", "run_id", "period", "period_source", "output_path",
    "report_dir", "changes_count", "zero_skipped_count", "conflicts", "message",
    "errors", "base_path_used", "writable_from",
}


def _report(status, **kw):
    base = dict(
        run_id="rid-123",
        status=status,
        input_path="in.xlsx",
        ctb_path="ctb.xlsx",
        output_path="out/processed/x.xlsx",
        report_dir="out/reports/rid-123",
        period="2026-W50",
        period_source="derived",
        changes=[WriteOp("M1", 1, 2, "2026-W50", 1.0, 2.0, "reason")],
        zero_skipped_count=7,
        conflicts=[Conflict("M1", "LOCKED_WEEK_TARGET", "2026-W01", "detail", 3)],
        untouched=["M2"],
        validation_errors=[],
        started_at="t0",
        finished_at="t1",
    )
    base.update(kw)
    return RunReport(**base)


@pytest.fixture
def fake_run(monkeypatch):
    """Replace processor.run; record the exact kwargs the adapter passed."""
    box = {"report": _report("SUCCESS"), "calls": []}

    def _run(*args, **kwargs):
        box["calls"].append((args, kwargs))
        return box["report"]

    monkeypatch.setattr(processor, "run", _run)
    return box


# 1. Five statuses -> correct status + constant message; required fields present.
@pytest.mark.parametrize("status", ["SUCCESS", "PARTIAL", "REJECTED", "INVALID_INPUT", "FAILED"])
def test_status_and_fields(fake_run, status):
    fake_run["report"] = _report(status)
    result = adapter.run_demand_roll_forward("ctb.xlsx", "in.xlsx", "2026-W50")
    assert REQUIRED.issubset(result), REQUIRED - set(result)
    assert result["status"] == status
    assert result["message"] == adapter._MESSAGES[status]
    assert result["run_id"] == "rid-123"
    assert result["changes_count"] == 1
    assert result["zero_skipped_count"] == 7
    assert len(result["conflicts"]) == 1


# 2. Four relay texts are all mutually distinguishable.
def test_four_relay_texts_distinct():
    relay = {s: adapter._MESSAGES[s] for s in ("SUCCESS", "PARTIAL", "REJECTED", "FAILED")}
    assert len(set(relay.values())) == 4


# 3. Exception -> FAILED, no raise, no traceback printed.
def test_exception_becomes_failed_without_traceback(monkeypatch, capsys):
    def boom(*a, **k):
        raise RuntimeError("kaboom")

    monkeypatch.setattr(processor, "run", boom)
    result = adapter.run_demand_roll_forward("ctb.xlsx", "in.xlsx", "2026-W50")
    assert result["status"] == "FAILED"
    assert result["message"] == adapter._MESSAGES["FAILED"]
    assert "kaboom" in str(result["errors"])
    out = capsys.readouterr()
    assert "Traceback" not in out.out and "Traceback" not in out.err


# 4. InvalidInputError -> INVALID_INPUT.
def test_invalid_input_error(monkeypatch):
    def bad(*a, **k):
        raise InvalidInputError("bad lock rule")

    monkeypatch.setattr(processor, "run", bad)
    result = adapter.run_demand_roll_forward("ctb.xlsx", "in.xlsx")
    assert result["status"] == "INVALID_INPUT"
    assert result["message"] == adapter._MESSAGES["INVALID_INPUT"]


# 5. period=None is forwarded as None (no derivation in adapter).
def test_period_none_passthrough(fake_run):
    adapter.run_demand_roll_forward("ctb.xlsx", "in.xlsx", None)
    args, kwargs = fake_run["calls"][0]
    assert args == ("ctb.xlsx", "in.xlsx", None)


# 6. Defaults for output_root / state_path, no hardcoded business date.
def test_default_paths(fake_run):
    adapter.run_demand_roll_forward("ctb.xlsx", "in.xlsx")
    _, kwargs = fake_run["calls"][0]
    assert kwargs["output_root"] == adapter._OUTPUT_ROOT
    assert kwargs["state_path"] == adapter._STATE_PATH


# 9. state_path 与 CLI 的 DEFAULT_STATE_PATH 指向同一份绝对文件（幂等共享，C5 红线）。
def test_state_path_matches_cli_absolute():
    from pathlib import Path

    from interfaces import cli

    assert Path(adapter._STATE_PATH).is_absolute()
    assert Path(adapter._STATE_PATH).as_posix().endswith("runtime/state/idempotency.json")
    assert Path(adapter._STATE_PATH).resolve() == Path(cli.DEFAULT_STATE_PATH).resolve()


# 7. Message is a pure constant lookup: equal for any numeric content.
def test_message_independent_of_numbers(fake_run):
    for n in (0, 1, 999999):
        fake_run["report"] = _report("SUCCESS", changes=[], zero_skipped_count=n,
                                     validation_errors=[])
        result = adapter.run_demand_roll_forward("ctb.xlsx", "in.xlsx")
        assert result["message"] == adapter._MESSAGES["SUCCESS"]


# 8. No arithmetic helpers used beyond len() for counts (no numeric parameters).
def test_no_numeric_inputs_or_arithmetic(capsys):
    import inspect

    sig = inspect.signature(adapter.run_demand_roll_forward)
    assert set(sig.parameters) == {
        "ctb_path", "input_path", "period", "base_path", "today", "kwargs",
    }
    assert sig.parameters["period"].default is None
    assert sig.parameters["base_path"].default is None
    assert sig.parameters["today"].default is None


# 9. 五状态话术必须与 CLI 同源同字（ARCHITECTURE §4 / ACCEPTANCE C7）。
def test_status_messages_shared_with_cli():
    from interfaces import cli as cli_mod

    assert adapter._MESSAGES is cli_mod._STATUS_MESSAGE
    assert set(adapter._MESSAGES) == {
        "SUCCESS", "PARTIAL", "REJECTED", "INVALID_INPUT", "FAILED",
    }
    assert all(adapter._MESSAGES[k].strip() for k in adapter._MESSAGES)


# v1.10 T4 — success 与 failure 返回键集合完全相同（13 键），v1.10 两字段原样带出。
def test_v110_keys_present_success_and_failure():
    report = _report(
        "SUCCESS",
        base_path_used="X.xlsx",
        writable_from="2026-12-14",
    )
    success = adapter._from_report(report)
    failure = adapter._failure("FAILED", "2026-W50", ["boom"])

    required = set(adapter._REQUIRED_KEYS)
    assert len(required) == 13
    assert set(success) == required
    assert set(failure) == required

    # 值必须来自 report，adapter 不得自行推导。
    assert success["base_path_used"] == "X.xlsx"
    assert success["writable_from"] == "2026-12-14"
    # failure 与 RunReport 默认值一致。
    assert failure["base_path_used"] is None
    assert failure["writable_from"] == ""


# v1.10 T4 — period/base_path/today 三个值原样透传，output_root/state_path 关键字不变。
def test_processor_args_forwarded(monkeypatch):
    calls = []

    def _run(*args, **kwargs):
        calls.append((args, kwargs))
        return _report("SUCCESS")

    monkeypatch.setattr(processor, "run", _run)
    adapter.run_demand_roll_forward(
        "ctb.xlsx", "in.xlsx",
        period="2026-12-07",
        base_path="B.xlsx",
        today="2027-01-11",
    )
    args, kwargs = calls[0]
    assert args == ("ctb.xlsx", "in.xlsx", "2026-12-07")
    assert kwargs["base_path"] == "B.xlsx"
    assert kwargs["today"] == "2027-01-11"
    assert kwargs["output_root"] == adapter._OUTPUT_ROOT
    assert kwargs["state_path"] == adapter._STATE_PATH
