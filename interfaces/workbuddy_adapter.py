"""P3-1 — WorkBuddy Skill adapter (contract v1.8 §2.9, ARCHITECTURE §2.3 / §4).

Zero business logic: this module only forwards arguments to
``modules.demand_roll_forward.processor.run`` and maps the resulting
``RunReport`` onto a Skill-friendly dict. No quantity/date/period computation
happens here; ``period`` is passed through verbatim (``None`` included) and
the processor owns derivation and validation.
"""
from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

from core.ctb_parser import InvalidInputError
from core.models import RunReport
from modules.demand_roll_forward import processor

# project root = parent of interfaces/
_OUTPUT_ROOT = Path(__file__).resolve().parents[1] / "output"
# 必须与 interfaces/cli.py 的 DEFAULT_STATE_PATH 指向同一文件（两条入口互不 import，
# 但幂等状态必须共享一份，否则 Skill 与 CLI 的幂等记录互相看不见）。ARCHITECTURE §5。
_STATE_PATH = Path(__file__).resolve().parents[1] / "runtime" / "state" / "idempotency.json"

# 五状态话术唯一来源在 core.status_messages（ARCHITECTURE §4 三处一致），
# 与 CLI 同源同字，Skill 原样转述即可。
from core.status_messages import STATUS_MESSAGES as _MESSAGES

_REQUIRED_KEYS = (
    "status", "run_id", "period", "period_source", "output_path",
    "report_dir", "changes_count", "zero_skipped_count", "conflicts", "message",
    "errors", "base_path_used", "writable_from",
)


def _conflicts_to_list(conflicts) -> list:
    """Mechanical dataclass -> dict conversion; no business meaning added."""
    return [c if isinstance(c, dict) else asdict(c) for c in conflicts]


def _from_report(report: RunReport) -> dict:
    status = report.status if report.status in _MESSAGES else "FAILED"
    return {
        "status": status,
        "run_id": report.run_id,
        "period": report.period,
        "period_source": report.period_source,
        "output_path": report.output_path,
        "report_dir": report.report_dir,
        "changes_count": len(report.changes),
        "zero_skipped_count": report.zero_skipped_count,
        "conflicts": _conflicts_to_list(report.conflicts),
        "message": _MESSAGES[status],
        "errors": list(report.validation_errors),
        "base_path_used": report.base_path_used,
        "writable_from": report.writable_from,
    }


def _failure(status: str, period: str | None, errors: list[str]) -> dict:
    """Build a never-lie result when the processor could not produce a report."""
    return {
        "status": status,
        "run_id": None,
        "period": period,
        "period_source": None,
        "output_path": None,
        "report_dir": None,
        "changes_count": 0,
        "zero_skipped_count": 0,
        "conflicts": [],
        "message": _MESSAGES[status],
        "errors": errors,
        "base_path_used": None,
        "writable_from": "",
    }


def run_demand_roll_forward(
    ctb_path: str | Path,
    input_path: str | Path,
    period: str | None = None,
    base_path: str | None = None,   # v1.10
    today: str | None = None,       # v1.10
    **kwargs,
) -> dict:
    """Run the demand roll-forward and return a Skill-friendly dict.

    No exception is propagated to the Skill and no traceback is printed here.
    """
    try:
        report = processor.run(
            ctb_path,
            input_path,
            period,
            base_path=base_path,
            today=today,
            output_root=_OUTPUT_ROOT,
            state_path=_STATE_PATH,
        )
    except InvalidInputError as exc:
        return _failure("INVALID_INPUT", period, [str(exc)])
    except Exception as exc:  # noqa: BLE001 - contract §2.9: never leak to Skill
        return _failure("FAILED", period, [str(exc)])

    return _from_report(report)
