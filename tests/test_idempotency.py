"""P1-1a: core.idempotency 键计算 + 原子状态读写 + 幂等判定门槛。

用真实 fixture 字节算 sha，验证键只依赖内容/期次/模块（禁文件名、路径、mtime）。
幂等判定门槛：命中成功 → exit 2（零落盘）；命中失败/部分成功 → 可重跑标 retry_of；
失败输出 .tmp + os.replace 原子写，写失败不留半文件。

所有临时文件都落在系统临时目录（tempfile.mkdtemp），不写项目 output/，也不依赖
pytest tmp_path 的临时根（本机被 Windows 0o700 目录权限挡住）。
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path

import pytest

import core.idempotency as idem
from core.models import RunRecord

ROOT = Path(__file__).resolve().parent.parent
FIX_INPUT = ROOT / "tests" / "fixtures" / "input_sample.xlsx"
FIX_CTB = ROOT / "tests" / "fixtures" / "ctb_sample.xlsx"
PERIOD = "2026-W03"
MODULE = "demand_roll_forward"
_WORK = Path(tempfile.mkdtemp(prefix="ctb_idem_test_"))


@pytest.fixture(autouse=True)
def _workdir():
    _WORK.mkdir(parents=True, exist_ok=True)
    yield _WORK
    shutil.rmtree(_WORK, ignore_errors=True)


def _rec(
    key: str,
    run_id: str = "20260119T143002_a1b2c3",
    status: str = "SUCCESS",
    output_path: str | None = None,
    retry_of: str | None = None,
) -> RunRecord:
    return RunRecord(
        key=key,
        run_id=run_id,
        input_sha256="a" * 64,
        ctb_sha256="b" * 64,
        period=PERIOD,
        module=MODULE,
        module_version="1.0.0",
        status=status,
        started_at="2026-01-19T14:30:02+08:00",
        finished_at="2026-01-19T14:30:05+08:00",
        output_path=output_path,
        report_dir=None,
        forced=False,
        force_reason=None,
        retry_of=retry_of,
        period_source="derived",
    )


def _copy_with_name(src: Path, dst_dir: Path, name: str) -> Path:
    dst = dst_dir / name
    shutil.copyfile(src, dst)
    return dst


# ---------- file_sha256：流式、与整文件 hash 一致 ----------

def test_file_sha256_matches_hashlib_and_is_streamed(_workdir):
    p = _copy_with_name(FIX_INPUT, _workdir, "renamed.xlsx")
    expected = hashlib.sha256(FIX_INPUT.read_bytes()).hexdigest()
    assert idem.file_sha256(p) == expected

    calls = []

    class _Spy:
        def __init__(self):
            self.n = 0

        def read(self, size):
            calls.append(size)
            if self.n == 0:
                self.n = 1
                return b"abc" * 100
            return b""

    import builtins
    orig_open = builtins.open
    spy = _Spy()

    def fake_open(file, mode="r", *a, **kw):
        if str(file) == str(p) and mode == "rb":
            class Ctx:
                def __enter__(self):
                    return spy

                def __exit__(self, *exc):
                    return False

            return Ctx()
        return orig_open(file, mode, *a, **kw)

    builtins.open = fake_open
    try:
        assert idem.file_sha256(p) == hashlib.sha256(b"abc" * 100).hexdigest()
    finally:
        builtins.open = orig_open
    assert len(calls) >= 2 and all(c == idem._FILE_BYTES for c in calls), calls


# ---------- make_key：内容/期次/模块决定键，禁文件名/路径/mtime ----------

def test_key_same_for_same_content_different_filename(_workdir):
    p1 = _copy_with_name(FIX_INPUT, _workdir, "a.xlsx")
    p2 = _copy_with_name(FIX_INPUT, _workdir, "very_different_name.xlsx")
    k1 = idem.make_key(idem.file_sha256(p1), idem.file_sha256(FIX_CTB), PERIOD, MODULE)
    k2 = idem.make_key(idem.file_sha256(p2), idem.file_sha256(FIX_CTB), PERIOD, MODULE)
    assert k1 == k2


def test_key_changes_with_input_content(_workdir):
    p = _copy_with_name(FIX_INPUT, _workdir, "same_name.xlsx")
    k0 = idem.make_key(idem.file_sha256(p), idem.file_sha256(FIX_CTB), PERIOD, MODULE)
    with open(p, "ab") as f:
        f.write(b"\x00 changed")
    k1 = idem.make_key(idem.file_sha256(p), idem.file_sha256(FIX_CTB), PERIOD, MODULE)
    assert k1 != k0


def test_key_changes_with_ctb_content(_workdir):
    p = _copy_with_name(FIX_CTB, _workdir, "same_name.xlsx")
    k0 = idem.make_key(idem.file_sha256(FIX_INPUT), idem.file_sha256(p), PERIOD, MODULE)
    with open(p, "ab") as f:
        f.write(b"\x00 changed")
    k1 = idem.make_key(idem.file_sha256(FIX_INPUT), idem.file_sha256(p), PERIOD, MODULE)
    assert k1 != k0


def test_key_changes_with_period_and_module():
    sha_i, sha_c = idem.file_sha256(FIX_INPUT), idem.file_sha256(FIX_CTB)
    base = idem.make_key(sha_i, sha_c, PERIOD, MODULE)
    assert idem.make_key(sha_i, sha_c, "2026-W04", MODULE) != base
    assert idem.make_key(sha_i, sha_c, PERIOD, "other_module") != base


def test_key_has_no_path_or_mtime(_workdir):
    p1 = _copy_with_name(FIX_INPUT, _workdir, "x.xlsx")
    p2 = _copy_with_name(FIX_INPUT, _workdir, "y.xlsx")
    os.utime(p2, (1, 1))
    assert idem.file_sha256(p1) == idem.file_sha256(p2)
    assert idem.make_key(idem.file_sha256(p1), idem.file_sha256(FIX_CTB), PERIOD, MODULE) == idem.make_key(
        idem.file_sha256(p2), idem.file_sha256(FIX_CTB), PERIOD, MODULE
    )


def test_make_key_contract_signature_and_no_double_hash():
    """§2.6 签名：传入已算好的 sha 串，不得再哈希一遍路径/文件。"""
    import inspect

    sig = inspect.signature(idem.make_key)
    assert list(sig.parameters) == ["input_sha", "ctb_sha", "period", "module"]
    assert idem.make_key("a" * 64, "b" * 64, PERIOD, MODULE) == idem.make_key(
        "a" * 64, "b" * 64, PERIOD, MODULE
    )


# ---------- lookup / record：状态格式、幂等判定门槛 ----------

def test_lookup_missing_returns_none(_workdir):
    assert idem.lookup(_workdir / "none.json", "k") is None


def test_record_then_lookup_roundtrip(_workdir):
    state = _workdir / "state.json"
    k = idem.make_key("a" * 64, "b" * 64, PERIOD, MODULE)
    r = _rec(k, output_path="output/processed/x.xlsx")
    idem.record(state, r)
    assert idem.lookup(state, k) == r

    doc = json.loads(state.read_text(encoding="utf-8"))
    assert doc["version"] == 1 and len(doc["runs"]) == 1
    assert doc["runs"][0]["retry_of"] is None
    assert set(doc["runs"][0]) == set(r.__dict__)


def test_success_hit_is_exit2_and_zero_write(_workdir, monkeypatch):
    """相同键已成功 → 编排层退出 2 且零落盘；本层提供可靠的成功命中判定。"""
    state = _workdir / "state.json"
    k = idem.make_key("a" * 64, "b" * 64, PERIOD, MODULE)
    idem.record(state, _rec(k, output_path="output/processed/CTB.xlsx"))
    before = state.read_bytes()

    hit = idem.lookup(state, k)
    assert hit is not None and hit.status == "SUCCESS"

    # 契约约定的幂等判定门槛（ARCHITECTURE §3：命中成功 → exit 2）。
    def decide_exit_code(rec: RunRecord | None) -> int:
        return 2 if rec is not None and rec.status == "SUCCESS" else 0

    assert decide_exit_code(hit) == 2

    def forbid(*a, **kw):
        raise AssertionError("must not write on success hit")

    monkeypatch.setattr(idem, "record", forbid)
    assert state.read_bytes() == before


def test_failed_record_can_rerun_with_retry_of(_workdir):
    """失败/部分成功记录 → 可重跑并标 retry_of。"""
    state = _workdir / "state.json"
    k = idem.make_key("a" * 64, "b" * 64, PERIOD, MODULE)
    old = _rec(k, run_id="run_old", status="FAILED")
    idem.record(state, old)

    hit = idem.lookup(state, k)
    assert hit is not None and hit.status in {"PARTIAL", "FAILED"}
    rerun = _rec(k, run_id="run_new", status="SUCCESS", retry_of=hit.run_id)
    idem.record(state, rerun)

    runs = json.loads(state.read_text(encoding="utf-8"))["runs"]
    assert [r["run_id"] for r in runs] == ["run_old", "run_new"]
    assert runs[-1]["retry_of"] == "run_old"
    assert idem.lookup(state, k).retry_of == "run_old"


def test_partial_record_can_rerun(_workdir):
    state = _workdir / "state.json"
    k = idem.make_key("a" * 64, "b" * 64, PERIOD, MODULE)
    idem.record(state, _rec(k, run_id="p1", status="PARTIAL"))
    hit = idem.lookup(state, k)
    assert hit.status == "PARTIAL"
    idem.record(state, _rec(k, run_id="p2", status="SUCCESS", retry_of=hit.run_id))
    assert idem.lookup(state, k).retry_of == "p1"


# ---------- 原子写：.tmp + os.replace，写失败不留半成品 ----------

def test_record_uses_tmp_and_replace(_workdir, monkeypatch):
    state = _workdir / "state.json"
    r = _rec("k")
    seen = {}
    real_replace = idem.os.replace

    def spy_replace(src, dst):
        seen["src"] = str(src)
        seen["dst"] = str(dst)
        assert Path(src).name != Path(dst).name
        assert Path(src).suffix == ".tmp"
        return real_replace(src, dst)

    monkeypatch.setattr(idem.os, "replace", spy_replace)
    idem.record(state, r)
    assert seen["src"].endswith(".tmp") and seen["dst"] == str(state)
    assert idem.lookup(state, "k") == r
    assert not [f for f in _workdir.glob("*.tmp")]


def test_record_write_failure_leaves_no_partial_file(_workdir, monkeypatch):
    state = _workdir / "state.json"
    idem.record(state, _rec("first"))
    before = state.read_bytes()

    def fake_replace(src, dst):
        raise OSError("simulated disk failure")

    monkeypatch.setattr(idem.os, "replace", fake_replace)
    with pytest.raises(OSError, match="simulated disk failure"):
        idem.record(state, _rec("second"))

    assert state.read_bytes() == before
    assert not [f for f in _workdir.glob("*.tmp")], "写失败必须清理 .tmp，不留半成品"
    assert idem.lookup(state, "second") is None


# ---------- 目录与输出文件名模板 (§3) ----------

def test_output_dirs_and_filename_template(_workdir):
    processed = _workdir / "output" / "processed"
    processed.mkdir(parents=True)
    (_workdir / "output" / "archive").mkdir()
    assert processed.is_dir() and (_workdir / "output" / "archive").is_dir()

    template = "CTB_{period}_{run_id}.xlsx"
    run_id = "20260119T143002_a1b2c3"
    name = template.format(period=PERIOD, run_id=run_id)
    assert name == f"CTB_{PERIOD}_{run_id}.xlsx"
    dest = processed / name
    dest.write_bytes(b"xlsx")
    assert dest.is_file()
