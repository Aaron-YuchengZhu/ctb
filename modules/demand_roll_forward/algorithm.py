"""P1-5: pure roll-forward planner (contract v1.8 §1.8.2 / §2.3).

Pure function: no file IO, no openpyxl, no env, no network; deterministic.

Semantics (§1.8.2): each CTB target week T is fed by the Input week T+7
("backward" shift: this week's demand is written to the previous week's
column). Iterating CTB weeks (not input weeks) is what makes the zero-cell
audit complete: every writable CTB cell is either a WriteOp or a ZeroCell.
Lock state is carried by ``WeekColumn.is_locked`` (parser derives it from
config ``writable_from``), so this module needs no config.
"""
from __future__ import annotations

from datetime import date, timedelta

from core.models import (
    CtbModel,
    Conflict,
    InputRecord,
    RollForwardPlan,
    RollForwardRules,
    WriteOp,
    ZeroCell,
)

_SHIFT_DAYS = 7  # direction == "backward": source week = target week + 7 days


def _week_plus(days: int, week_key: str) -> str:
    """Return the Monday ``week_key`` shifted by whole ``days``."""
    return (date.fromisoformat(week_key) + timedelta(days=days)).isoformat()


def plan_roll_forward(
    ctb: CtbModel,
    records: list[InputRecord],
    rules: RollForwardRules,
) -> RollForwardPlan:
    """Compute the write plan for all CTB materials/weeks from Input records.

    ``records`` are aggregated per (material, Monday week) by the parser;
    duplicate weeks for a material are summed here too. Every CTB material is
    visited so zero cells stay auditable, but a material with no Input row at
    all is never cleared: absence means "no data", not "zero demand"
    (owner ruling, 2026-12-11). A bad material yields a Conflict, never an abort.
    """
    week_sum: dict[tuple[str, str], float] = {}
    source_row: dict[tuple[str, str], int] = {}
    bad_records: list[InputRecord] = []
    for rec in records:
        try:
            # validate week_key now so one malformed record cannot abort the batch
            date.fromisoformat(rec.week_key)
        except (ValueError, TypeError):
            bad_records.append(rec)
            continue
        key = (rec.material_id, rec.week_key)
        week_sum[key] = week_sum.get(key, 0.0) + rec.qty
        source_row.setdefault(key, rec.source_row)

    input_materials = {r.material_id for r in records}
    ctb_materials = set(ctb.materials)
    week_by_key = {w.week_key: w for w in ctb.weeks}

    write_ops: list[WriteOp] = []
    zero_cells: list[ZeroCell] = []
    conflicts: list[Conflict] = []

    for rec in bad_records:
        conflicts.append(
            Conflict(
                material_id=rec.material_id,
                kind="INVALID_INPUT_ROW",
                week_key=None,
                detail=f"Input 周键 {rec.week_key!r} 不是合法的 YYYY-MM-DD，跳过该记录",
                source_row=rec.source_row,
            )
        )

    # Input materials with no Demand row -> one conflict each, processing continues.
    for mid in sorted(input_materials - ctb_materials):
        conflicts.append(
            Conflict(
                material_id=mid,
                kind="MATERIAL_NOT_FOUND",
                week_key=None,
                detail=f"Input 物料 {mid} 在 CTB 中找不到 Demand 行，未产生任何写入",
                source_row=next(
                    (r.source_row for r in records if r.material_id == mid), None
                ),
            )
        )

    # Target weeks outside the CTB header range -> WEEK_OUT_OF_RANGE (never written).
    for key in sorted(week_sum):
        mid, source_week = key
        if mid not in ctb_materials:
            continue
        target_key = _week_plus(-_SHIFT_DAYS, source_week)
        if target_key not in week_by_key:
            conflicts.append(
                Conflict(
                    material_id=mid,
                    kind="WEEK_OUT_OF_RANGE",
                    week_key=target_key,
                    detail=(
                        f"Input 周 {source_week} 前移目标 {target_key} "
                        "超出 CTB 周列范围，未写入"
                    ),
                    source_row=source_row[key],
                )
            )

    for mid in sorted(ctb_materials):
        block = ctb.materials[mid]
        if block.is_ambiguous:
            conflicts.append(
                Conflict(
                    material_id=mid,
                    kind="MATERIAL_AMBIGUOUS",
                    week_key=None,
                    detail=f"物料 {mid} 存在多条 Demand 行，无法确定唯一写入行，整块跳过",
                    source_row=None,
                )
            )
            continue
        try:
            for target in ctb.weeks:
                t_key = target.week_key
                source_week = _week_plus(_SHIFT_DAYS, t_key)
                target_value = week_sum.get((mid, source_week), 0.0)
                current_value = block.week_values.get(t_key, 0.0)

                if target.is_locked:
                    # G-E: only warn when the run would actually change history.
                    if target_value != current_value:
                        conflicts.append(
                            Conflict(
                                material_id=mid,
                                kind="LOCKED_WEEK_TARGET",
                                week_key=t_key,
                                detail=(
                                    f"目标周 {t_key} 属于锁定周（已发货），"
                                    f"目标值 {target_value:g} 与现值 {current_value:g} 不同，已阻止写入"
                                ),
                                source_row=source_row.get((mid, source_week)),
                            )
                        )
                    # Same value (or both 0) -> silent skip; locked cells never written.
                    continue

                if target_value == 0 and current_value == 0:
                    if rules.allow_zero_write:
                        write_ops.append(
                            WriteOp(
                                material_id=mid,
                                row=block.demand_row,
                                col=target.index,
                                week_key=t_key,
                                old_value=current_value,
                                new_value=0.0,
                                reason="roll_forward",
                            )
                        )
                    else:
                        zero_cells.append(
                            ZeroCell(
                                sheet=ctb.sheet_name,
                                row=block.demand_row,
                                col=target.index,
                                material=mid,
                                week=t_key,
                            )
                        )
                elif mid not in input_materials:
                    # 本次 Input 完全没有该物料的行：缺席表示「无数据」，不是
                    # 「显式零需求」，不得把它在可写区的历史值清零。
                    # (owner 裁决 2026-12-11，item 35)
                    continue
                else:
                    # target != 0, or target == 0 but current != 0 (a clear):
                    # both must produce a WriteOp, never a skip.
                    write_ops.append(
                        WriteOp(
                            material_id=mid,
                            row=block.demand_row,
                            col=target.index,
                            week_key=t_key,
                            old_value=current_value,
                            new_value=target_value,
                            reason="roll_forward",
                        )
                    )
        except Exception as exc:  # one bad material must not abort the batch
            conflicts.append(
                Conflict(
                    material_id=mid,
                    kind="INVALID_INPUT_ROW",
                    week_key=None,
                    detail=f"物料 {mid} 在 roll forward 计算中出错：{exc}",
                    source_row=None,
                )
            )

    return RollForwardPlan(
        write_ops=tuple(write_ops),
        zero_cells=tuple(zero_cells),
        conflicts=tuple(conflicts),
        untouched_materials=tuple(sorted(ctb_materials - input_materials)),
        processed_materials=tuple(sorted(ctb_materials & input_materials)),
        notes=(),
    )
