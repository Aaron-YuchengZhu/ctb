"""P1-8 — the single orchestration entry point (contract v1.8 §2.7, ARCHITECTURE §3).

Every status is returned as a RunReport; only a force-rerun without a reason
raises ValueError (contract §2.7). Expected failures become typed reports with
user-safe messages; unexpected exceptions are logged with a stack trace but
never leak one into the report.
"""
from __future__ import annotations

import dataclasses
import logging
import secrets
import shutil
from datetime import datetime
from pathlib import Path

from core import ctb_audit, ctb_parser, ctb_writer, idempotency
from core.config_loader import load_config
from core.ctb_parser import InvalidInputError
from core.ctb_validator import validate
from core.models import RunRecord, RunReport
from interfaces import cli
from modules.demand_roll_forward.algorithm import plan_roll_forward

logger = logging.getLogger(__name__)

MODULE = "demand_roll_forward"
CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "config.yaml"


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _new_run_id() -> str:
    return datetime.now().strftime("%Y%m%dT%H%M%S") + "_" + secrets.token_hex(3)


def _isolate(dest: Path | None, output_root: str | Path, run_id: str) -> None:
    """Move a rejected output aside; leave no formal artifact behind."""
    if dest is None or not dest.exists():
        return
    archive = Path(output_root) / "archive" / f"failed_{run_id}"
    archive.mkdir(parents=True, exist_ok=True)
    shutil.move(str(dest), str(archive / dest.name))


def run(
    ctb_path: str | Path,
    input_path: str | Path,
    period: str | None = None,
    *,
    output_root: str | Path,
    state_path: str | Path,
    force_rerun: bool = False,
    force_reason: str | None = None,
    base_path: str | Path | None = None,
    today: str | None = None,
) -> RunReport:
    started = _now()
    rid = _new_run_id()
    cpath, ipath = Path(ctb_path), Path(input_path)
    # v1.10 §2.7: read from the delivered baseline when given, else the source
    # CTB. Never fall back silently — a missing delivery copy must be loud.
    read_path = cpath if base_path is None else Path(base_path)
    base_path_used = None if base_path is None else str(base_path)
    eff_period = period or ""
    psource = "derived" if period is None else "cli"
    key = in_sha = ctb_sha = ""
    ctb = plan = None
    allowed: frozenset[tuple[str, int, int]] = frozenset()
    dest: Path | None = None
    report_dir: Path | None = None
    errors: list[str] = []
    retry_of: str | None = None
    reason: str | None = None

    def report(status: str, *, out: str | None = None, rdir: str | None = None,
               errs: list[str] | None = None) -> RunReport:
        return RunReport(
            run_id=rid,
            status=status,
            input_path=str(ipath),
            ctb_path=str(cpath),
            output_path=out,
            report_dir=rdir,
            period=eff_period,
            period_source=psource,
            changes=list(plan.write_ops) if plan else [],
            zero_skipped_count=len(plan.zero_cells) if plan else 0,
            conflicts=list(plan.conflicts) if plan else [],
            untouched=list(plan.untouched_materials) if plan else [],
            validation_errors=list(errors if errs is None else errs),
            writable_from=ctb.writable_from if ctb is not None else "",
            lock_mode=ctb.lock_mode if ctb is not None else "",
            base_path_used=base_path_used,
            started_at=started,
            finished_at=_now(),
        )

    def finish(status: str) -> RunReport:
        rep = report(status, out=str(dest) if dest else None,
                     rdir=str(report_dir) if report_dir else None)
        if report_dir is not None:
            try:
                ctb_audit.build_report(rep, report_dir)
            except OSError:
                logger.exception("build_report failed for run %s", rid)
        rec = RunRecord(
            key=key,
            run_id=rid,
            input_sha256=in_sha,
            ctb_sha256=ctb_sha,
            period=eff_period,
            module=MODULE,
            module_version="1.0.0",
            status=status,
            started_at=started,
            finished_at=_now(),
            output_path=str(dest) if dest else None,
            report_dir=str(report_dir) if report_dir else None,
            forced=False,
            force_reason=None,
            retry_of=retry_of,
            period_source=psource,
        )
        if force_rerun:
            rec = cli.mark_force_rerun(rec, reason or "", retry_of or rid)
        try:
            p = Path(state_path)
            p.parent.mkdir(parents=True, exist_ok=True)
            idempotency.record(p, rec)
        except OSError:
            logger.exception("state record failed for run %s", rid)
        return rep

    # Contract §2.7: the only exception deliberately let through.
    try:
        reason = cli.validate_force_rerun(force_rerun, force_reason)
    except cli.InvalidInputError as exc:
        raise ValueError(str(exc)) from exc

    try:
        # A missing baseline is a delivery error, not a reason to read the
        # source CTB: falling back would silently lose accumulated weeks.
        if not read_path.is_file():
            return report("INVALID_INPUT", errs=[f"基线文件不存在: {read_path}"])

        # Config is a read-only prerequisite: derive_period needs input_config.
        cfg = load_config(CONFIG_PATH)
        derived = ctb_parser.derive_period(ipath, cfg["input"])
        if period is None:
            eff_period, psource = derived, "derived"
        elif period != derived:
            raise InvalidInputError(
                f"期次 {period!r} 与 Input 推导值 {derived!r} 不一致，拒绝执行"
            )
        else:
            eff_period, psource = period, "cli"

        # Step 1: read the whole runs list, not just the last match — a success
        # followed by a forced FAILED must still block a normal rerun.
        in_sha = idempotency.file_sha256(ipath)
        ctb_sha = idempotency.file_sha256(cpath)
        key = idempotency.make_key(in_sha, ctb_sha, eff_period, MODULE)
        matches = [r for r in idempotency._load_all(state_path) if r.get("key") == key]
        success = next(
            (r for r in reversed(matches) if str(r.get("status", "")).upper() == "SUCCESS"),
            None,
        )
        if success and not cli.force_overrides_success_key(force_rerun, True):
            existing = success.get("output_path")
            return report(
                "REJECTED",
                out=existing,
                errs=[f"幂等命中：已有成功运行 {success.get('run_id')}，输出 {existing}"],
            )
        origin = success or (matches[-1] if matches else None)
        retry_of = origin.get("run_id") if origin else None

        # Steps 4-6: parse, validate, plan. The period is injected into the
        # parse config (§2.7 / G3) so derive_from_today can resolve the
        # boundary; config_date mode ignores it.
        ctb_config = dataclasses.replace(cfg["ctb"], period=eff_period)
        ctb = ctb_parser.load_ctb(read_path, ctb_config, today=today)
        records = ctb_parser.load_input(ipath, cfg["input"])
        result = validate(
            ctb,
            records,
            {"lock_rule": cfg["ctb"].lock_rule, "period": eff_period},
        )
        if not result.ok:
            errors.extend(result.errors)
            return report("INVALID_INPUT", errs=list(result.errors))
        plan = plan_roll_forward(ctb, records, cfg["roll_forward"])

        # Step 7: one sheet only — writer infers the target from the whitelist.
        sheet = ctb.sheet_name
        allowed = frozenset(
            {(sheet, op.row, op.col) for op in plan.write_ops}
            | {(sheet, z.row, z.col) for z in plan.zero_cells}
        )

        # Steps 8-9: write then audit — both against the baseline actually read.
        dest = ctb_writer.output_path(output_root, eff_period, rid)
        ctb_writer.apply_plan(read_path, plan, dest, allowed)
        report_dir = Path(output_root) / "reports" / rid
        ok, diffs = ctb_audit.verify_output(read_path, dest, allowed)
        if ok:
            status = "PARTIAL" if (plan.conflicts or result.warnings) else "SUCCESS"
        else:
            status = "FAILED"
            errors.extend(diffs)
            _isolate(dest, output_root, rid)
            dest = None
        return finish(status)

    except (InvalidInputError, ctb_parser.CTBFileNotFoundError, FileNotFoundError) as exc:
        return report("INVALID_INPUT", errs=[str(exc)])
    except ctb_parser.CTBError as exc:
        return report("INVALID_INPUT", errs=[str(exc)])
    except (ctb_writer.WriteNotAllowedError, ctb_writer.FormulaWriteError,
            ctb_writer.WriteVerificationError, OSError) as exc:
        errors.append(str(exc))
        _isolate(dest, output_root, rid)
        dest = None
        if report_dir is None:
            report_dir = Path(output_root) / "reports" / rid
        return finish("FAILED")
    except Exception as exc:
        logger.exception("unexpected failure in processor run %s", rid)
        errors.append(f"未预期异常: {type(exc).__name__}: {exc}")
        _isolate(dest, output_root, rid)
        dest = None
        if report_dir is None:
            report_dir = Path(output_root) / "reports" / rid
        return finish("FAILED")
