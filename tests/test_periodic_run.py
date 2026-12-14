"""定时目录模式外壳最小校验（非业务：定位规则 + 交付副本覆盖）。"""
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from interfaces.workbuddy import periodic_run

FIX = Path(__file__).resolve().parents[1] / "tests" / "fixtures"


def _touch(d: Path, name: str) -> Path:
    p = d / name
    p.write_bytes(b"x")
    return p


def test_locate_inputs_picks_exactly_one_ctb_and_one_input():
    with tempfile.TemporaryDirectory(prefix="ctb_periodic_") as td:
        d = Path(td)
        ctb = _touch(d, "Conant CTB Reveiw --20260828-Conant12.9.xlsx")
        inp = _touch(d, "要货计划回复 12.7.xlsx")
        _touch(d, "要货计划统计.xlsx")
        _touch(d, "~$临时.xlsx")
        assert periodic_run.locate_inputs(d) == (ctb, inp)


def test_locate_inputs_rejects_ambiguous_directory():
    with tempfile.TemporaryDirectory(prefix="ctb_periodic_") as td:
        d = Path(td)
        _touch(d, "CTB 12.3.xlsx")
        _touch(d, "CTB 11.2.xlsx")
        _touch(d, "要货计划回复 12.7.xlsx")
        try:
            periodic_run.locate_inputs(d)
        except ValueError:
            return
        raise AssertionError("ambiguous CTB should raise ValueError")


def test_deliver_copies_only_success_and_partial(tmp_path):
    src = tmp_path / "run.xlsx"
    src.write_bytes(b"result")
    ok = tmp_path / "deliver" / "CTB_最新已更新.xlsx"

    assert periodic_run.deliver({"status": "REJECTED", "output_path": str(src)}, ok) is None
    assert not ok.exists()

    assert periodic_run.deliver({"status": "PARTIAL", "output_path": str(src)}, ok) == str(ok)
    assert ok.read_bytes() == b"result"

    src.write_bytes(b"newer")
    periodic_run.deliver({"status": "SUCCESS", "output_path": str(src)}, ok)
    assert ok.read_bytes() == b"newer"


def test_resolve_base_present_and_absent(tmp_path):
    root = tmp_path / "output"
    root.mkdir()
    assert periodic_run.resolve_base(root) is None

    delivery = root / "交付副本" / "CTB_最新已更新.xlsx"
    delivery.parent.mkdir(parents=True)
    delivery.write_bytes(b"fake delivery copy")
    assert periodic_run.resolve_base(root) == delivery


def test_main_forwards_base_and_today(tmp_path, monkeypatch):
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    shutil.copy2(FIX / "ctb_sample.xlsx", inbox / "Conant CTB Reveiw.xlsx")
    shutil.copy2(FIX / "input_sample.xlsx", inbox / "要货计划回复 12.7.xlsx")

    proj = tmp_path / "proj"
    delivery = proj / "output" / "交付副本" / "CTB_最新已更新.xlsx"
    delivery.parent.mkdir(parents=True)
    delivery.write_bytes(b"existing baseline")
    monkeypatch.setattr(periodic_run, "_project_root", lambda: proj)
    # 交付副本规格来自 config.yaml；测试不落真实配置，直接给等价两键。
    monkeypatch.setattr(periodic_run, "load_config", lambda _p: {
        "delivery_dir": "output/交付副本",
        "delivery_name": "CTB_最新已更新.xlsx",
    })

    captured = {}

    def fake_adapter(ctb, inp, period, *, base_path, today, **kwargs):
        captured.update(ctb=ctb, inp=inp, period=period, base_path=base_path, today=today)
        return {
            "status": "SUCCESS", "run_id": "r1", "period": period,
            "period_source": "cli", "output_path": str(ctb), "report_dir": None,
            "changes_count": 0, "zero_skipped_count": 0, "conflicts": [],
            "message": "ok", "errors": [],
            "base_path_used": str(base_path) if base_path else None,
            "writable_from": "2026-12-07",
        }

    monkeypatch.setattr(periodic_run, "run_demand_roll_forward", fake_adapter)
    periodic_run.main([str(inbox), "2026-12-07", "2027-01-11"])

    assert captured["base_path"] == delivery
    assert captured["today"] == "2027-01-11"
    assert captured["period"] == "2026-12-07"
