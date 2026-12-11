"""P1-1b: --force-rerun / --reason validation (Q9 default).

No processor, no Excel, no business logic: only CLI argument definition,
validation, exit code 3 + zero-disk-write on rejection, and force marking
on a RunRecord.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import pytest

from core.models import RunRecord
from interfaces import cli

REPO = Path(__file__).resolve().parent.parent


def _record() -> RunRecord:
    return RunRecord(
        key="k", run_id="new_run", input_sha256="i", ctb_sha256="c",
        period="p", module="m", module_version="1.0", status="SUCCESS",
        started_at="s", finished_at="f", output_path=None, report_dir=None,
        forced=False, force_reason=None, retry_of=None, period_source="derived",
    )


# --- argument definition ---------------------------------------------------

def test_args_defined():
    p = argparse.ArgumentParser()
    cli.add_force_rerun_args(p)
    a = p.parse_args(["--force-rerun", "--reason", "客户改单"])
    assert a.force_rerun is True
    assert a.reason == "客户改单"
    b = p.parse_args([])
    assert b.force_rerun is False and b.reason is None


def test_force_rerun_is_store_true():
    p = argparse.ArgumentParser()
    cli.add_force_rerun_args(p)
    assert p.parse_args(["--force-rerun"]).force_rerun is True


# --- validation ------------------------------------------------------------

@pytest.mark.parametrize("reason", [None, "", "   ", "\t\n"])
def test_force_rerun_without_reason_rejected(reason):
    with pytest.raises(cli.InvalidInputError):
        cli.validate_force_rerun(True, reason)


def test_reason_without_force_rerun_rejected():
    # Contract silent; chosen behavior = reject (reported to coordinator).
    with pytest.raises(cli.InvalidInputError):
        cli.validate_force_rerun(False, "理由")


def test_valid_force_rerun_returns_verbatim_reason():
    long_reason = "客户改单：" + "详述" * 200 + "。"  # untruncated, long
    assert cli.validate_force_rerun(True, long_reason) == long_reason


# --- CLI exit code 3 + zero disk writes -----------------------------------

def _snapshot_outputs() -> dict[str, bytes]:
    """Snapshot only the run's landing zones (output/ + runtime/state/).

    Scoped deliberately: other P1 tasks own other files in the shared repo.
    """
    snap: dict[str, bytes] = {}
    for sub in ("output", "runtime/state"):
        root = REPO / sub
        for p in root.rglob("*") if root.exists() else []:
            if p.is_file():
                snap[str(p.relative_to(REPO))] = p.read_bytes()
    return snap


def test_cli_no_reason_exit3_zero_disk_writes():
    before = _snapshot_outputs()
    proc = subprocess.run(
        [sys.executable, "-m", "interfaces.cli", "--force-rerun"],
        cwd=REPO, capture_output=True, text=True,
    )
    assert proc.returncode == 3, (proc.returncode, proc.stderr)
    assert "INVALID_INPUT" in proc.stderr
    assert _snapshot_outputs() == before, "rejection must not write output/state files"


# --- force rerun allowed past matched successful idempotency key ----------

def test_force_rerun_overrides_matched_success_key():
    assert cli.force_overrides_success_key(True, matched_success=True) is True
    assert cli.force_overrides_success_key(False, matched_success=True) is False
    assert cli.force_overrides_success_key(False, matched_success=False) is True


def test_mark_force_rerun_sets_audit_fields():
    reason = "客户确认改单\n第二行说明"
    marked = cli.mark_force_rerun(_record(), reason, "orig_20260101")
    assert marked.forced is True
    assert marked.force_reason == reason  # verbatim, no truncation
    assert marked.retry_of == "orig_20260101"
    # frozen: original untouched
    assert _record().forced is False


def test_force_audit_fields_carries_reason_verbatim():
    reason = "理由:" + "x" * 5000
    marked = cli.mark_force_rerun(_record(), reason, "orig")
    fields = cli.force_audit_fields(marked)
    assert fields["force_reason"] == reason
    assert fields["forced"] is True and fields["retry_of"] == "orig"
