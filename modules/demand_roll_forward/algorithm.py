"""P1-5: pure roll-forward planner (contract v1.11 §1.8.2 / §1.8.6 / §2.3).

Pure function: no file IO, no openpyxl, no env, no network; deterministic.

Semantics (§1.8.2 / §1.8.6): in ``period_first_week`` lock mode the first week
F (= ``ctb.writable_from``) is a stacking column:
``CTB[F].Demand = CTB[F-7].Demand 现值（空=0） + Input[F] + Input[F+7]``;
every source week S >= F+14 still shifts back one week (written to S-7).
All legacy modes keep the plain one-week-back rule: each CTB target week T is
fed by the Input week T+7. By default (``rules.scope == "input_present_only"``)
only (material, week) pairs actually present in Input are visited — absence
means "no data", never "zero"; unmentioned weeks are not written. The legacy
``scope == "all_ctb_weeks"`` walks every CTB week and treats uncovered weeks
as 0 (configurable, off by default; rejected with ValueError under
``period_first_week``). Lock state is carried by
``WeekColumn.is_locked`` (parser derives it from config / period), so this
module needs no config.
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
    """Compute the write plan from Input records.

    ``records`` are aggregated per (material, Monday week) by the parser;
    duplicate weeks for a material are summed here too. Only materials present in
    both CTB and Input are visited (v1.9 §1.8.2.1): a material absent from Input
    keeps its history untouched — absence means "no data", not "zero demand".
    With the default ``scope="input_present_only"`` only Input-present (material,
    week) pairs are visited; uncovered weeks are never treated as 0. The legacy
    ``scope="all_ctb_weeks"`` keeps the v1.9 behaviour. A bad material yields a
    Conflict, never an abort.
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
    ordered_weeks = sorted(ctb.weeks, key=lambda w: w.week_key)
    # v1.10 perf: group Input weeks by material once instead of re-scanning the
    # whole week_sum for every material (PA review note).
    by_material: dict[str, list[tuple[str, float]]] = {}
    for (mat, src), val in week_sum.items():
        by_material.setdefault(mat, []).append((src, val))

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

    first_week = ctb.writable_from if ctb.lock_mode == "period_first_week" else None
    if first_week is not None and rules.scope == "all_ctb_weeks":
        raise ValueError(
            "period_first_week does not support scope='all_ctb_weeks' "
            "(only input_present_only is valid)"
        )

    # Target weeks outside the CTB header range -> WEEK_OUT_OF_RANGE (never written).
    for key in sorted(week_sum):
        mid, source_week = key
        if mid not in ctb_materials:
            continue
        if first_week is not None:
            # v1.12: 期次之前（锁定）的 Input 周按规则不写入。
            if source_week < first_week:
                conflicts.append(
                    Conflict(
                        material_id=mid,
                        kind="LOCKED_WEEK_TARGET",
                        week_key=source_week,
                        detail=(
                            f"Input 周 {source_week} 早于首周 {first_week}，"
                            "锁定周不写入"
                        ),
                        source_row=source_row[key],
                    )
                )
            elif source_week not in week_by_key:
                conflicts.append(
                    Conflict(
                        material_id=mid,
                        kind="WEEK_OUT_OF_RANGE",
                        week_key=source_week,
                        detail=f"Input 周 {source_week} 超出 CTB 周列范围，未写入",
                        source_row=source_row[key],
                    )
                )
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

    # v1.9 §1.8.2.1: 物料整体缺席 -> 整块跳过（charter 规则三），
    # 不产 WriteOp/ZeroCell/Conflict，只进 untouched_materials。
    for mid in sorted(ctb_materials & input_materials):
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
            if first_week is not None:
                # v1.12: 替换 + 前滚。
                #   C'[X] = Input[X] (X >= F，无输入=0)；C'[X] = CTB[X] (X < F，锁定不动)
                #   new[Y] = C'[Y+7] (Y >= F)，首周 F 再加一份 C'[F]（已发货）
                if first_week not in week_by_key:
                    conflicts.append(
                        Conflict(
                            material_id=mid,
                            kind="WEEK_OUT_OF_RANGE",
                            week_key=first_week,
                            detail=f"首周 {first_week} 不在 CTB 周列范围，未写入",
                            source_row=None,
                        )
                    )
                in_vals = dict(by_material.get(mid, []))
                cprime = {
                    w.week_key: (
                        in_vals.get(w.week_key, 0.0)
                        if w.week_key >= first_week
                        else block.week_values.get(w.week_key, 0.0)
                    )
                    for w in ordered_weeks
                }
                cells = []
                for i, wk in enumerate(ordered_weeks):
                    if wk.week_key < first_week:
                        continue
                    nxt = (
                        ordered_weeks[i + 1].week_key
                        if i + 1 < len(ordered_weeks)
                        else None
                    )
                    value = cprime[nxt] if nxt is not None else 0.0
                    if wk.week_key == first_week:
                        value += cprime[wk.week_key]
                    cells.append((wk.week_key, wk.week_key, value))
            elif rules.scope == "all_ctb_weeks":
                # v1.9 legacy: every CTB week, uncovered source weeks are 0.
                cells = [
                    (t.week_key, _week_plus(_SHIFT_DAYS, t.week_key),
                     week_sum.get((mid, _week_plus(_SHIFT_DAYS, t.week_key)), 0.0))
                    for t in ctb.weeks
                ]
            else:
                # v1.10 default: only Input-present (material, week) pairs.
                # A missing key means "no data" — never write a 0 for it.
                cells = [
                    (_week_plus(-_SHIFT_DAYS, src), src, val)
                    for src, val in sorted(by_material.get(mid, []))
                    if _week_plus(-_SHIFT_DAYS, src) in week_by_key
                ]

            for t_key, source_week, target_value in cells:
                if first_week is not None and t_key < first_week:
                    # v1.11: anything before the first week is locked; abnormal
                    # input (S < F) that would change it conflicts, same as old modes.
                    current_value = block.week_values.get(t_key, 0.0)
                    if target_value != current_value:
                        conflicts.append(
                            Conflict(
                                material_id=mid,
                                kind="LOCKED_WEEK_TARGET",
                                week_key=t_key,
                                detail=(
                                    f"目标周 {t_key} 属于锁定周（早于首周），"
                                    f"目标值 {target_value:g} 与现值 {current_value:g} 不同，已阻止写入"
                                ),
                                source_row=source_row.get((mid, source_week)),
                            )
                        )
                    continue
                if t_key not in week_by_key:
                    # v1.11: out-of-range targets are already reported by the
                    # pre-scan loop (S >= F+14); never index week_by_key.
                    continue
                target = week_by_key[t_key]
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
                else:
                    # target != 0, or target == 0 but current != 0 (a clear):
                    # both must produce a WriteOp, never a skip.
                    if first_week is not None and target_value == current_value:
                        # v1.12: 值没变就不写，保住 Demand 行原有的公式引用。
                        continue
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
