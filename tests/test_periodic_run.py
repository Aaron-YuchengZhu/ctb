"""定时目录模式外壳最小校验（非业务：定位规则 + 交付副本覆盖）。"""
from __future__ import annotations

import tempfile
from pathlib import Path

from interfaces.workbuddy import periodic_run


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
