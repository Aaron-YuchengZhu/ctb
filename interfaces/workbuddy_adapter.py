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

# Constant mapping: one Chinese sentence per status, for the Skill to relay.
# Five distinct texts; SUCCESS/PARTIAL/REJECTED/FAILED are mutually distinguishable.
_MESSAGES = {
    "SUCCESS": "处理完成，全部物料已成功更新。",
    "PARTIAL": "处理完成，部分物料存在冲突、其余已成功更新，请查看冲突清单。",
    "REJECTED": "该批次此前已成功处理，出于幂等保护未重复执行，未生成新输出。",
    "INVALID_INPUT": "输入校验未通过，未开始处理，请检查输入文件后重试。",
    "FAILED": "处理失败，未生成有效输出，请查看错误信息后重试。",
}

_REQUIRED_KEYS = (
    "status", "run_id", "period", "period_source", "output_path",
    "report_dir", "changes_count", "zero_skipped_count", "conflicts", "message",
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
    }


def run_demand_roll_forward(
    ctb_path: str | Path,
    input_path: str | Path,
    period: str | None = None,
) -> dict:
    """Run the demand roll-forward and return a Skill-friendly dict.

    No exception is propagated to the Skill and no traceback is printed here.
    """
    try:
        report = processor.run(
            ctb_path,
            input_path,
            period,
            output_root=_OUTPUT_ROOT,
            state_path=_STATE_PATH,
        )
    except InvalidInputError as exc:
        return _failure("INVALID_INPUT", period, [str(exc)])
    except Exception as exc:  # noqa: BLE001 - contract §2.9: never leak to Skill
        return _failure("FAILED", period, [str(exc)])

    return _from_report(report)
