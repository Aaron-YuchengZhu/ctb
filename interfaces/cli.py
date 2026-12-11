"""命令行入口（契约 v1.8 §2.8 / ARCHITECTURE §2.3、§4）。

只做三件事：解析参数、调用 ``processor.run``、按状态打印中文摘要并设置退出码。
零业务逻辑 —— period 推导、幂等、校验、写入、审计全部在 processor / core。
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path

from core.models import RunRecord, RunReport

# ARCHITECTURE.md §4: 状态 -> 退出码；INVALID_INPUT = 3（无正式输出文件）。
EXIT_BY_STATUS: dict[str, int] = {
    "SUCCESS": 0,
    "PARTIAL": 1,
    "REJECTED": 2,
    "INVALID_INPUT": 3,
    "FAILED": 4,
}
EXIT_INVALID_INPUT = 3

# 项目根目录 / 默认路径（ARCHITECTURE §5：runtime/state/idempotency.json）。
_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_ROOT = _ROOT / "output"
DEFAULT_STATE_PATH = _ROOT / "runtime" / "state" / "idempotency.json"

# 五状态话术唯一来源在 core.status_messages（ARCHITECTURE §4 三处一致）。
from core.status_messages import STATUS_MESSAGES as _STATUS_MESSAGE


class InvalidInputError(ValueError):
    """Force-rerun validation failure -> INVALID_INPUT / exit 3."""


def add_force_rerun_args(parser: argparse.ArgumentParser) -> None:
    """Register only the two force-rerun arguments on an existing parser."""
    parser.add_argument(
        "--force-rerun",
        action="store_true",
        help="强制重跑：命中成功幂等键仍执行；须同时给出非空 --reason",
    )
    parser.add_argument(
        "--reason",
        type=str,
        default=None,
        metavar="TEXT",
        help="强制重跑原因（原文写入审计/报告，不截断）",
    )


def validate_force_rerun(force_rerun: bool, reason: str | None) -> str | None:
    """Validate the force-rerun pair; return the verbatim reason when allowed.

    Q9 default (API_CONTRACTS §2.7/§2.8, ACCEPTANCE C5):
      * force_rerun=True + blank/whitespace reason -> InvalidInputError
      * force_rerun=False + any reason -> InvalidInputError (contract silent;
        reject chosen so a stray --reason cannot silently vanish)
      * force_rerun=True + non-blank reason -> returned exactly as given
    """
    has_reason = reason is not None and bool(reason.strip())
    if force_rerun:
        if not has_reason:
            raise InvalidInputError("--force-rerun 必须同时提供非空 --reason")
        return reason
    if has_reason:
        raise InvalidInputError("--reason 仅在 --force-rerun 时允许")
    return None


def force_overrides_success_key(force_rerun: bool, matched_success: bool) -> bool:
    """Whether execution may proceed given a matched SUCCESS idempotency key."""
    return not (matched_success and not force_rerun)


def mark_force_rerun(record: RunRecord, reason: str, original_run_id: str) -> RunRecord:
    """Return a copy of record marked as a force rerun (audit traceable).

    Frozen model field is `forced` (contract §1.9); CLI --force-rerun /
    processor force_rerun maps to it. reason stored verbatim.
    """
    return replace(record, forced=True, force_reason=reason, retry_of=original_run_id)


def force_audit_fields(record: RunRecord) -> dict[str, str | bool | None]:
    """Force fields for audit log / report; reason carried verbatim."""
    return {
        "forced": record.forced,
        "force_reason": record.force_reason,
        "retry_of": record.retry_of,
    }


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m interfaces.cli", add_help=True)
    # Not `required=True`: legacy P1-1b callers invoke --force-rerun alone to
    # exercise validation. Missing paths are rejected in main() -> exit 2.
    p.add_argument("--ctb", help="CTB 工作簿路径（必填）")
    p.add_argument("--input", help="Input 要货计划路径（必填）")
    p.add_argument(
        "--period",
        default=None,
        metavar="TEXT",
        help="期次（可选；缺省由 Input 推导，显式给出须与推导一致）",
    )
    p.add_argument(
        "--output-root",
        default=str(DEFAULT_OUTPUT_ROOT),
        metavar="DIR",
        help=f"输出根目录（默认 {DEFAULT_OUTPUT_ROOT}）",
    )
    p.add_argument(
        "--state-path",
        default=str(DEFAULT_STATE_PATH),
        metavar="PATH",
        help=f"幂等状态文件路径（默认 {DEFAULT_STATE_PATH}）",
    )
    add_force_rerun_args(p)
    return p


def _print_report(rep: RunReport) -> None:
    """Print a user-safe Chinese summary; never leaks stack traces."""
    status = str(rep.status).upper()
    print(f"运行状态: {status}")
    print(_STATUS_MESSAGE.get(status, f"未知状态: {status}"))
    if rep.output_path:
        print(f"输出文件: {rep.output_path}")
    if status == "REJECTED" and rep.output_path:
        print(f"已有输出: {rep.output_path}")
    if rep.report_dir:
        print(f"报告目录: {rep.report_dir}")
    for err in rep.validation_errors:
        print(f"错误: {err}")


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    # 强制重跑校验：原文 reason 只在此取得，随后原样透传给 processor。
    # 先于路径校验：legacy P1-1b 调用只给 --force-rerun，应得到 3 而非 2。
    try:
        reason = validate_force_rerun(args.force_rerun, args.reason)
    except InvalidInputError as exc:
        print(f"INVALID_INPUT 输入非法：{exc}", file=sys.stderr)
        return EXIT_INVALID_INPUT

    # --ctb / --input 必填校验（保留 argparse 默认退出码 2 / 用法提示）。
    missing = [name for name in ("ctb", "input") if not getattr(args, name)]
    if missing:
        parser.error("the following arguments are required: " + ", ".join("--" + n for n in missing))

    # 延迟导入：仅 force 校验失败时无需加载 processor / core 依赖。
    from core.ctb_parser import InvalidInputError as CoreInvalidInputError
    from modules.demand_roll_forward import processor

    try:
        rep = processor.run(
            args.ctb,
            args.input,
            args.period,
            output_root=args.output_root,
            state_path=args.state_path,
            force_rerun=args.force_rerun,
            force_reason=reason,
        )
    except CoreInvalidInputError as exc:
        print(f"输入非法：{exc}", file=sys.stderr)
        return EXIT_INVALID_INPUT
    except Exception as exc:  # 不向用户暴露堆栈
        print(f"处理失败：{type(exc).__name__}: {exc}", file=sys.stderr)
        return EXIT_BY_STATUS["FAILED"]

    _print_report(rep)
    return EXIT_BY_STATUS.get(str(rep.status).upper(), EXIT_BY_STATUS["FAILED"])


if __name__ == "__main__":
    raise SystemExit(main())
