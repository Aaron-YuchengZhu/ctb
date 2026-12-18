"""Shared data structures for CTB Processor (contract v1.10, §1.1–§1.9).

Pure data carriers only: no methods, no @property, no validation, no derived
logic. Field names, order and annotations mirror API_CONTRACTS.md verbatim.
All classes are frozen except CtbModel, which needs mutable containers.

v1.10 fields frozen in one shot by PD (G1): new fields carry defaults and sit
at the end of each field list so existing positional construction stays valid.
RollForwardRules has NO lock_mode field (G2): lock mode has one source of
truth, LockBoundaryRule.mode -> CtbModel.lock_mode -> RunReport.lock_mode.
"""

from __future__ import annotations

from dataclasses import dataclass


# §1.1 周列
@dataclass(frozen=True)
class WeekColumn:
    index: int
    week_key: str
    raw_header: str
    is_locked: bool


# §1.2 物料块
@dataclass(frozen=True)
class MaterialBlock:
    material_id: str
    demand_row: int
    week_values: dict[str, float]
    is_ambiguous: bool


# §1.3 CTB 模型（唯一可变的例外）
@dataclass
class CtbModel:
    sheet_name: str
    weeks: list[WeekColumn]
    materials: dict[str, MaterialBlock]
    header_row: int
    material_col: int
    warnings: list[str]
    writable_from: str = ""   # v1.10 §2.6.1：本次生效可写起点；parser 带入
    lock_mode: str = ""       # v1.10 §2.6.1：LockBoundaryRule.mode 唯一真值的载体


# §1.4 Input 记录
@dataclass(frozen=True)
class InputRecord:
    material_id: str
    week_key: str
    qty: float
    period: str
    source_row: int


# §1.5 写入操作
@dataclass(frozen=True)
class WriteOp:
    material_id: str
    row: int
    col: int
    week_key: str
    old_value: float
    new_value: float
    reason: str


# §1.6 冲突
@dataclass(frozen=True)
class Conflict:
    material_id: str
    kind: str
    week_key: str | None
    detail: str
    source_row: int | None


# §1.7 计划与报告
@dataclass(frozen=True)
class ZeroCell:
    sheet: str
    row: int
    col: int
    material: str
    week: str


@dataclass(frozen=True)
class RollForwardPlan:
    write_ops: tuple[WriteOp, ...]
    zero_cells: tuple[ZeroCell, ...]
    conflicts: tuple[Conflict, ...]
    untouched_materials: tuple[str, ...]
    processed_materials: tuple[str, ...]
    notes: tuple[str, ...]


@dataclass(frozen=True)
class RunReport:
    run_id: str
    status: str
    input_path: str
    ctb_path: str
    output_path: str | None
    report_dir: str | None
    period: str
    period_source: str
    changes: list[WriteOp]
    zero_skipped_count: int
    conflicts: list[Conflict]
    untouched: list[str]
    validation_errors: list[str]
    started_at: str
    finished_at: str
    writable_from: str = ""             # v1.10 §2.6.1：本次生效可写起点（ISO 周一）
    lock_mode: str = ""                 # v1.10 §2.6.1：来自 LockBoundaryRule.mode（唯一真值）
    base_path_used: str | None = None   # v1.10 §2.6.1：实际读取的 CTB 基线；None=源母本


# §1.8 配置与规则对象
@dataclass(frozen=True)
class CtbParseConfig:
    sheet_name: str | None
    header_row: int
    material_col: int
    week_header_format: str
    demand_marker: DemandMarker
    lock_rule: LockBoundaryRule
    period: str | None = None   # v1.10 G3：本期期次（ISO 周一）；derive_from_today 必需，默认 None 不破坏两参构造


@dataclass(frozen=True)
class DemandMarker:
    label_col_offset: int
    value: str
    group_size: int


@dataclass(frozen=True)
class LockBoundaryRule:
    # mode 权威取值（v1.11 扩为三个）：
    #   "config_date_with_structural_guard"（默认，一期行为）
    #   "derive_from_today"（定期更新；日期由 parser 依 period+today 推导）
    #   "period_first_week"（v1.11；writable_from = period，locked_through = period - 7）
    # 无默认值、无别名，由配置层显式构造并校验。
    mode: str
    locked_through: str | None   # v1.10：config_date_* 下必填；derive_from_today/period_first_week 下为 None
    writable_from: str | None    # v1.10：同上
    on_missing: str


@dataclass(frozen=True)
class InputParseConfig:
    sheet_name: str | None
    material_col: int
    type_col: int
    total_col: int
    day_col_start: int
    day_col_end: int
    day_header_format: str
    take_types: frozenset[str]
    period_from: str
    # v1.12 按人需求：表头含这些关键字的那一列有值 -> 该行也算一条要货（不看是谁）
    person_header_keywords: tuple[str, ...] = ("要货人",)


@dataclass(frozen=True)
class RollForwardRules:
    direction: str
    week_start: str
    boundary_overflow: str
    allow_zero_write: bool
    require_integer: bool
    take_type: str
    scope: str = "input_present_only"   # v1.10：只算 Input 存在的 (物料,周)；旧值 all_ctb_weeks 保留可配
    # v1.10 G2：不新增 lock_mode 字段。锁边界唯一真值=LockBoundaryRule.mode，
    # 经 CtbModel.lock_mode -> RunReport.lock_mode -> adapter 透出，全仓一处判定。


# §1.9 幂等记录
@dataclass(frozen=True)
class RunRecord:
    key: str
    run_id: str
    input_sha256: str
    ctb_sha256: str
    period: str
    module: str
    module_version: str
    status: str
    started_at: str
    finished_at: str
    output_path: str | None
    report_dir: str | None
    forced: bool
    force_reason: str | None
    retry_of: str | None
    period_source: str
