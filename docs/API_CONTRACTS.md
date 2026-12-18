# CTB Processor — 接口契约

> 版本：**v1.12**（2026-12-18，首周 = `Input[F] + Input[F+7]` 不再加前一周现值；等值不写；要货人行按「要货人列有值」纳入）｜维护人：Product Architect｜上位：`PROJECT_CHARTER.md`、`ARCHITECTURE.md`
> 规则：本文件是模块间唯一契约来源。任何实现与本文件不符，以实现方为缺陷方。变更须 PA 批准并升版本。
>
> **v1.12 变更（owner 2026-12-18 确认）**：
> - **§1.8.6 首周公式**：`CTB[F].Demand = ΣInput[F]「要货」 + ΣInput[F+7]「要货」`（**不再加 `CTB[F-7]` 现值**）；`S >= F+14` 仍写入 `S-7`；`writable_from = F`、`locked_through = F-7` 不变。
> - **等值不写**：写入目标格「目标值 == 该格现值」时跳过，不产生 `WriteOp`、不记 `ZeroCell`，保留 Demand 行原有公式；其余写入/零值/冲突规则不变。
> - **Input 新增可选键 `input.person_header_keywords`**（默认 `["要货人"]`；`InputParseConfig.person_header_keywords` 默认 `("要货人",)`）：表头含该关键字的列里**有值**的行也计入要货，不看要货人是谁，与 `类型 == "要货"` 的行一起按 `(料号, 周)` 相加（`类型` 列条件对这些行不生效）。
> - 真实样例基线（period=2026-12-07，当前交付副本）：**0 写入 / 1964 零跳过 / 0 冲突 / 10 未更新**。
> - 兼容性：`plan_roll_forward` 签名不变；`InputParseConfig` 只新增带默认值的字段（§4 允许）。
>
> **v1.11 变更（owner 2026-12-17 确认）**：
> - **§1.8.6 新增 锁模式 `period_first_week`（默认）**：`writable_from = period`（新表首周 F）、`locked_through = F - 7`；`locked_through`/`writable_from` 必须为 null，`period` 必须给出；**忽略 `today`**。首周之前整周锁死。旧模式 `derive_from_today` / `config_date_with_structural_guard` 保留。结构守卫 `writable_from >= structural_boundary` 保留。
> - **§1.8.2 首周堆叠**：`CTB[F].Demand = CTB[F-7].Demand 现值（空=0） + Input[F] + Input[F+7]`；其余周不变：源周 `S >= F+14` 的合计写入 `CTB[S-7]`（即目标周 `W >= F+7`）。`Input[F]`、`Input[F+7]` 只进入首周公式，不再前移。只写 Demand 行。
> - `config.yaml` 默认 `lock_rule.mode: period_first_week`；`_LOCK_MODES` 变为三个合法值。
> - 兼容性：`plan_roll_forward` 签名不变；旧模式行为不变；`today` 参数保留（仅旧模式使用）。
>
> **v1.10 变更（owner 2026-12-14 裁决「先改核心，再开定时」）**：
> - **§1.8.2 规则 3 修正（破坏性，必改）**：原「物料出现但某周无数据 → 按 0 计」改为「**Input 未给出该 (物料,周) → 该周不参与计算，不写**」。原规则在 Input 只覆盖 N 周时，会把未覆盖的可写周按 0 写入清零（实测 5 周输入 → 51 格未来周被清零，涉及 18 个周；1 周输入 → 14 个写入全是清零）。owner 定稿：「发来 5 周更新 5 周，发来 1 周更新 1 周」。
> - **§1.8.4 新增 锁边界按当日推导（`derive_from_today`）**：`writable_from = max(period + 7, 今日所在周一)`，`locked_through = writable_from - 7`。原「固定 2026-12-14 即可」只在首次运行当天成立；时间前移后已发货周仍被当可写，会覆盖已发货数据，违反 owner「已发货则不处理」。
> - **§1.8.5 新增 交付副本作基线（累积语义）**：`processor.run` 增可选 `base_path`；定时模式下基线 = 上一批交付副本，源 CTB 只在首次使用。原「每批只读源 CTB」会丢失上周写入。
> - **§2.7 `processor.run` 增 `base_path`**、**§2.9 adapter 增 `base_path`**、**§2.10 新增 `interfaces.workbuddy.periodic_run` 契约**。
> - 兼容性：`plan_roll_forward` 签名不变；`RollForwardRules` 只增 `scope` 一个**带默认值**的字段（§4 允许）。**不新增 `lock_mode`**——锁边界唯一真值源是 `LockBoundaryRule.mode`，经 `CtbModel.lock_mode` → `RunReport.lock_mode` → adapter 透出（G2 裁决，见 §5 核对清单）。
>
> **v1.9 变更**：
> - 新增 §1.8.2.1：区分"物料缺席"（整块跳过，charter 规则三）与"某周无值"（按 0 计）。`plan_roll_forward()` 的循环范围改为 `ctb_materials & input_materials`。
> - `LOCKED_WEEK_TARGET` 实测应为 138；此前 142 的 4 条差额来自缺席物料误参与计算。
>
> **v1.8 变更**：G-D 锁模式统一 / G-E 冲突只记真差异 / G-F 删悬空引用 / G-H `RunReport` frozen / G-I `week_key` 统一为周一日期。
>
> **v1.7 变更**：零值策略定稿 `allow_zero_write=false`；新增 `ZeroCell` 与 `zero_skipped_count`。
>
> **v1.6 变更**：Q3 算法定稿（§1.8.2）；`plan_roll_forward()` 不再抛 `NotImplementedError`。
>
> **v1.5 变更**：G-C 期次推导下沉 core；`--period` 降为可选；新增 `period_source`。
>
> **v1.1 变更**：
> - R1 数据结构全部迁到 `core/models.py`，消除 `core → modules` 反向依赖；`modules/demand_roll_forward/models.py` **不再存在**。
> - R2 补 `RunRecord`、`CtbParseConfig`、`InputParseConfig`、`RollForwardRules` 四个定义。
> - R3 `allowed_cells` 统一为三元组 `(sheet, row, col)`。
> - R5 `--period` 为权威值；Input 内若含期次字段且与之不符 → `INVALID_INPUT`。

---

## 1. 数据结构契约（`core/models.py`）

全部用 `@dataclass(frozen=True)`（除 `CtbModel` 需可变容器）。字段名与类型**不得擅自更改**。
本文件**只放数据结构与枚举，不含任何业务逻辑**，可被 `core/`、`modules/`、`interfaces/` 任意 import，不构成反向依赖。

### 1.1 周列

```python
@dataclass(frozen=True)
class WeekColumn:
    index: int            # 在 Excel 行中的 1-based 列号
    week_key: str         # 该周周一的日期，格式 "YYYY-MM-DD"（如 "2026-08-31"）。v1.8 修正：原写 "2026-W03" 是 v1.0 残留，与 Q7 定稿（周表头即周一日期）矛盾
    raw_header: str       # 原始表头文本，用于回溯
    is_locked: bool       # 是否属于锁定周（由配置/规则判定后填充）
```

### 1.2 物料块

```python
@dataclass(frozen=True)
class MaterialBlock:
    material_id: str      # 物料唯一标识（规范化字符串）
    demand_row: int       # Demand 行的 1-based 行号
    week_values: dict[str, float]   # week_key -> 当前需求值（空单元格按 0.0）
    is_ambiguous: bool    # 同一物料存在多条 Demand 行时为 True
```

### 1.3 CTB 模型

```python
@dataclass
class CtbModel:
    sheet_name: str
    weeks: list[WeekColumn]
    materials: dict[str, MaterialBlock]   # material_id -> block
    header_row: int
    material_col: int
    warnings: list[str]
```

### 1.4 Input 记录

```python
@dataclass(frozen=True)
class InputRecord:
    material_id: str
    week_key: str         # 目标起始周
    qty: float            # 新需求数量，>= 0
    period: str           # 业务期次
    source_row: int       # Input 文件中的行号，用于报错定位
```

### 1.5 写入操作

```python
@dataclass(frozen=True)
class WriteOp:
    material_id: str
    row: int              # 1-based
    col: int              # 1-based
    week_key: str
    old_value: float
    new_value: float
    reason: str           # "roll_forward" | "boundary_overflow"
```

### 1.6 冲突

```python
@dataclass(frozen=True)
class Conflict:
    material_id: str
    kind: str             # 见 §1.8 枚举
    week_key: str | None
    detail: str           # 面向业务人员的中文说明
    source_row: int | None
```

### 1.7 计划与报告

```python
@dataclass(frozen=True)
class ZeroCell:                      # v1.7：算出来是 0 但按策略未写的格
    sheet: str
    row: int
    col: int
    material: str
    week: str                        # 目标周日期（写入列所在周）

@dataclass(frozen=True)
class RollForwardPlan:
    write_ops: tuple[WriteOp, ...]
    zero_cells: tuple[ZeroCell, ...]        # v1.7：零值跳过证据，不进 write_ops
    conflicts: tuple[Conflict, ...]
    untouched_materials: tuple[str, ...]   # Input 中缺失的物料
    processed_materials: tuple[str, ...]
    notes: tuple[str, ...]

@dataclass(frozen=True)
class RunReport:
    run_id: str
    status: str                 # SUCCESS | PARTIAL | REJECTED | INVALID_INPUT | FAILED
    input_path: str
    ctb_path: str
    output_path: str | None
    report_dir: str | None
    period: str
    period_source: str          # "cli" | "derived"（v1.5 G-B）
    changes: list[WriteOp]
    zero_skipped_count: int     # v1.7：跳过写入的零值格数
    conflicts: list[Conflict]
    untouched: list[str]
    validation_errors: list[str]
    started_at: str
    finished_at: str
```

> **v1.8 G-H**：`RunReport` 是 `frozen=True`（原代码块写裸 `@dataclass` 是与 §1 头矛盾的笔误）。注意 `frozen` 只冻结**字段引用**，`changes`/`conflicts` 等 `list` 内容仍可 append —— 约定：**构造后视为只读，构建方在 `run()` 内部拼完再实例化**，不得对外暴露可变句柄。

### 1.8 配置与规则对象（R2 补齐）

> **v1.3**：owner 已提供真实样例，Q1/Q2/Q5/Q6/Q7/Q8 由表结构直接确认（依据见 `SAMPLE_ANALYSIS.md`）。以下为定稿签名，不再是待确认占位。

```python
@dataclass(frozen=True)
class CtbParseConfig:
    sheet_name: str | None              # None = 最新期次 sheet
    header_row: int                     # 默认 2（样例 r1 全空，r2 才是表头）
    material_col: int                   # 默认 5 = E 列 "GTK P/N"
    week_header_format: str             # 默认 "%Y-%m-%d"（周一日期，非 ISO 周号）
    demand_marker: DemandMarker         # 必须显式给出，无默认 None（G-A 裁决）
    lock_rule: LockBoundaryRule         # 必须显式给出（G-A 裁决）
    period: str | None = None           # v1.10 G3：本期期次（ISO 周一）；derive_from_today 与
                                        #   period_first_week（v1.11）必需，None → InvalidInputError
                                        #   有默认值，不破坏既有构造与测试（§4 兼容性）
    # 注意：不再有独立 demand_label 字段，标签值只在 DemandMarker.value 一处定义，
    # 避免两个真值来源。

@dataclass(frozen=True)
class DemandMarker:
    """Demand 行的定位方式：动态推导，不配置列号。"""
    label_col_offset: int               # 相对第一个周日期列的偏移，默认 -1
    value: str                          # 默认 "Demand"
    group_size: int                     # 每物料连续行数，默认 3（Demand/SP/Balance）

@dataclass(frozen=True)
class LockBoundaryRule:
    """Q1：锁定边界 = **配置日期**（权威）+ 表结构守卫（交叉校验）。

    实测事实（CTB 12.3，data_only=False 读公式）：
      · 30 个物料的 Demand 行 first_literal = 2026-12-07（正常物料）
      ·  8 个物料的 Demand 行 first_literal = 2026-10-12（定型 N 且需求为 0 的物料）
    所以 first_literal 本身**是有效的结构信号**，但**不能直接当写入边界**：
    那 8 个物料的边界在 2026-10-12，直接采用会允许写入 10-12 之后的历史周，
    而这些周早已发货 —— 会把历史数据覆盖掉。

    结论：业务事实（已发货到哪天）只有 owner 知道，权威值必须来自配置；
    表结构只用来在启动时兜底，防止配置把边界写得比结构证据更靠左。
    """
    mode: str                           # "config_date_with_structural_guard"（一期行为）
                                        # | "derive_from_today"（v1.10，见 §1.8.4）
                                        # | "period_first_week"（v1.11 默认，见 §1.8.6）
    locked_through: str | None          # config_date_* 下必填；另两种模式必须为 None
    writable_from: str | None           # 同上
    on_missing: str                     # 默认 "reject"：配置缺失/格式错 → INVALID_INPUT
    # v1.10：mode="derive_from_today" 时两个日期由 parser 推导，
    #   writable_from = max(period + 7, today 所在周一)；locked_through = writable_from - 7
    # v1.11：mode="period_first_week" 时 writable_from = period（首周 F），
    #   locked_through = F - 7；忽略 today；period 缺失 → InvalidInputError
    # 启动期守卫（parser 内执行，不是配置项）：
    #   structural_boundary = max(每物料 Demand 行 first_literal)   # 实测 = 2026-12-07
    #   若 writable_from < structural_boundary → INVALID_INPUT，拒绝执行
    #   若 writable_from > structural_boundary → 允许（保守，少写不覆盖）
    #   若某物料 Demand 行全公式（无 first_literal）→ 该物料整行锁定，记 LOCKED_WEEK_TARGET

@dataclass(frozen=True)
class InputParseConfig:
    sheet_name: str | None              # None = 第一个工作表
    material_col: int                   # 默认 9 = I 列 物料编码
    type_col: int                       # 默认 28 = AB 列 类型
    total_col: int                      # 默认 29 = AC 列 总数量
    day_col_start: int                  # 默认 35 = AI 列
    day_col_end: int                    # 默认 164 = FH 列（130 个日粒度列）
    day_header_format: str              # 默认 "%Y-%m-%d"（样例表头是字符串日期）
    take_types: frozenset[str]          # 默认 {"要货"}；"回复" 单独取做对照，"差异" 忽略
    person_header_keywords: tuple[str, ...]  # v1.12 新增，默认 ("要货人",)；表头含此关键字的列有值 → 该行也算要货
    period_from: str                    # 默认 "day_grid_first_col"（Q5）；禁用 sheet 名/文件名

@dataclass(frozen=True)
class RollForwardRules:
    """Q3 已定稿（v1.6），依据 owner 口述 + 真实数据 100% 验证（见 SAMPLE_ANALYSIS.md §9）。"""
    direction: str                      # 固定 "backward"：本周数据写入前一周列
    week_start: str                     # 固定 "monday"：周起点为周一
    boundary_overflow: str              # "next_writable_week"（Q4）
    allow_zero_write: bool              # 定稿 False（v1.7：target==0 且原值==0 时跳过写）
    require_integer: bool               # 默认 True（Q8：实测 3028 格全为 int）
    take_type: str                      # 默认 "要货"：Input 类型列只取该值
    scope: str                          # v1.10 新增，默认 "input_present_only"：
                                        #   只对 Input 里实际存在的 (物料,周) 对计算（§1.8.2）
                                        #   旧值 "all_ctb_weeks" 保留可配，但默认关闭（会清零未覆盖周）
    # v1.10 G2 裁决：**不新增 lock_mode 字段**。锁边界来源只有一处真值：
    #   LockBoundaryRule.mode（已解析值），经 CtbModel 带到 RunReport.lock_mode 供展示。
    #   不在 RollForwardRules 里再存一份，避免双真值源。
```

**`RollForwardRules` 的 Q3 说明（v1.6 已解，不再是占位）**：见下 §1.8.2。`plan_roll_forward()` 从"必须抛 `NotImplementedError`"改为按 §1.8.2 实现。早期 5 个被证伪的候选规则保留在 `SAMPLE_ANALYSIS.md §8` 作为反例档案。

### 1.8.2 Q3 算法定稿（v1.6）—— 链式左移的真实语义

owner 口述（item 8，2026-12-11）与真实数据双向验证后，规则如下。**不是"链式推移"，是"逐周覆盖式前移"**：每周的目标值独立由 Input 同一周决定，与 CTB 原值无关。

**输入规约**

1. Input 只取 `类型 == "要货"` 的行（第 28 列）；`回复` 仅作对照不入写路径；`差异` 忽略。**v1.12 增补**：表头含 `input.person_header_keywords`（默认 `要货人`）关键字的列里有值的行也算要货（如 `要货人 = 张三` 的行，不论 `类型` 列写什么），不看要货人是谁，按 `(料号, 周)` 与其它行相加。
2. 日粒度网格（第 35..164 列，表头为日期）按 **周一为周起点** 聚合：`week_sum[m][W] = Σ 该物料落在 [W, W+6] 的日值`。
3. **v1.10 修正（推翻 v1.6 原规则）**：原「物料出现在 Input 中、但某周没有数据 → 该周按 0 计」**作废**。现规则：**Input 未给出数据的 (物料, 周) 一律不参与计算、不写入**。理由：定期更新场景下 Input 只覆盖若干周（owner：「可能一周也可能多周，不确定」），按 0 计会把未覆盖的未来周清零 —— 实测 5 周输入清零 51 格（涉及 18 个周）、1 周输入 14 个写入全是清零。真正"要求归零"由 Input 里**显式写 0** 表达（产 `qty=0` 记录），与"没提到"（无记录）天然区分。
4. **物料整体未出现在 Input 中** → **整块跳过，不参与任何周的计算**。这是 `PROJECT_CHARTER.md` 规则三的硬约束："CTB 中该物料原有需求全部保持不变，不清零、不调整"。见下方 §1.8.2.1。

**写入规约**

```
对每个 (物料 m, 周 W) 满足 week_sum 中存在该键（v1.10：只有 Input 明确给出数据的
物料-周组合才参与计算；未给出的组合一律不动，不是按 0 算）：
    目标列 = W - 7 天            # 本周数据写到前一周列，因为发货要提前
    目标值 = week_sum[m][W]
    现值   = CTB[demand_row[m], 目标列]

    若 目标列 < writable_from:
        若 目标值 != 现值  → 记冲突 LOCKED_WEEK_TARGET（v1.8 G-E 定稿）
        否则               → 静默跳过，不记冲突
        跳过，不写
    否则若 目标值 == 0 且 现值 == 0:
        → 记 ZeroCell（v1.7 零值跳过），不写
    否则:
        → WriteOp(sheet, demand_row[m], 目标列, 目标值)
```

**v1.12 增补（等值不写）**：`目标值 == 现值` 时跳过，不产生 `WriteOp`，也不记 `ZeroCell`；原单元格（含公式）保留。只有值不同才进入上面的零值 / `WriteOp` 分支。

**v1.10 关键差别**：循环范围从"每个物料 × 每个 CTB 周"收缩为"**Input 记录里实际存在的 (物料, 周) 对**"。这样：
- Input 只给 1 周 → 只写那 1 周前移后的一列，其余周一格不动；
- Input 给 10 周 → 写 10 列，其余不动；
- Input 某物料某周**显式填 0** → 记录存在、值为 0 → 按零值策略（现值非 0 则写入清零，现值 0 则记 ZeroCell）。这是"显式要求归零"与"本次没提到"的唯一区分手段，`load_input` 已天然区分（空格不产记录，写 0 产记录）。
- **数值等价性已验证**：真实样例全量输入下，新循环产生的写入集合与旧实现**逐条相同**（218 条完全一致，见 §1.8.2.2）。所以这是纯收窄，不改变全量输入的正确结果。

### 1.8.2.1 缺失物料 vs 缺失周值（v1.9 定稿，两个不同概念）

这两件事在真实数据里都会出现，语义相反，实现上必须分开处理：

| 情形 | 含义 | 处理 |
|---|---|---|
| 物料在 Input 中**出现过**，某周无数据 | 该周没需求 | 目标值 = 0，按零值策略（v1.7） |
| 物料**整体未出现**在 Input 中 | 本次不涉及该物料 | **整块跳过**，一格不写，进 `untouched_materials` |

**为什么整块跳过（而不是"缺席即清零"）**：

1. `PROJECT_CHARTER.md` 规则三原文："物料未出现在 Input 中，代表本次没有新需求。CTB 中该物料原有需求全部保持不变，不清零、不调整，并输出至未更新物料清单。" 这是 owner 下达的最高纲领，不是实现选择。
2. 风险不对称：漏更新一个物料，操作员在未更新清单里看得见，可以补；误清零一个物料，它的历史需求在可写区被抹掉，操作员**看不到**，只会在后续排产时才发现少了一批货。
3. 可写区不等于"未来一定还没发生" —— 表里有值说明计划已经排进去了。

**实现约束**：

- `plan_roll_forward()` 的物料循环必须是 `for mid in sorted(ctb_materials & input_materials)`，**不是** `sorted(ctb_materials)`。
- 缺席物料**不得**产生 `WriteOp`、`ZeroCell`、任何 `Conflict`，只进 `untouched_materials`。
- 必须有专门测试：构造一个缺席物料、其可写区有非零历史值，断言输出该物料整块逐格未变。

**实测（v1.9 核对）**：真实样例 10 个缺席物料，可写区历史值全为 0，故本次未触发；`write_ops on absent materials = 0` 已在实现中确认。但这是数据巧合，不是设计保证 —— 测试必须构造非零情形。

**副作用说明**：`LOCKED_WEEK_TARGET` 实测 142 条，而契约 §1.8.2 表格写 138。差额 4 条来自两个缺席物料（303030700113 / 303030700119）在锁定周有历史值、按"缺席=0"算出的差异。修成本节语义后，缺席物料不再参与计算，条数应回到 **138**。

### 1.8.2.2 v1.10 收窄的等价性证据（真实样例实测）

| 输入覆盖 | 旧实现写入 | 旧实现其中"清零" | 新实现写入 | 新实现清零 |
|---|---|---|---|---|
| 1 周 | 14 | **14（全清零）** | 0 | 0 |
| 5 周 | 66 | **51（18 个未来周被抹）** | 15 | 0 |
| 10 周 | 169 | **122** | 47 | 0 |
| 35 周全量 | 218 | 0 | 218 | 0 |

- 全量输入下新旧写入集合**逐条相同**（218 条完全一致，`(物料, 周, 值)` 三元组集合相等）——所以这不是行为变更，是**把未覆盖周从"按 0 写"改成"不动"**。
- 1 周输入新实现写 0 条，是因为该周前移目标 2026-11-30 落在锁定区（已发货），符合预期，不是 bug。
- 真实样例里 Input **没有任何显式 0**（0 条 `qty==0` 记录），所以「显式归零」路径只能靠构造 fixture 验证，不能靠真实样例。

**计数口径随之变化（必须写进验收，否则会被误判为回归）**：

| 指标 | v1.9（全 CTB 周） | v1.10（仅 Input 存在对） | 原因 |
|---|---|---|---|
| 写入 | 218 | **218** | 完全相同 |
| `LOCKED_WEEK_TARGET` | 138 | **0** | 138 条全部来自「未覆盖周按 0 ≠ 现值」，那些周现在不参与计算 |
| 零值跳过 | 1938 | **0** | 同上，`target==0 且 cur==0` 的格子全在未覆盖周 |
| 未更新物料 | 10 | **10** | 缺席物料规则不变 |

结论：**v1.9 的 138/1938 不是业务事实，是「未覆盖周按 0 计」的副作用**。v1.10 之后，冲突只在「Input 明确给出了与已发货历史矛盾的值」时出现 —— 这才是 owner 要的语义。验收标准同步改为 218/0/0/10。

**验收必须包含的反例（v1.10 新增）**：
1. 只覆盖 5 周的 Input → 断言未覆盖的可写周**零写入**（旧实现会写 51 条清零，必须测出）。
2. Input 某物料某周**显式写 0** 且 CTB 该目标格现值非 0 → 断言**产生 WriteOp 清零**（显式归零仍生效）。
3. Input 某物料某周**没有记录** 且 CTB 该目标格现值非 0 → 断言**无 WriteOp**（没提到 ≠ 归零）。

**G-E 定稿（v1.8）：锁定区冲突只在"真要改历史数据"时才记。** `LOCKED_WEEK_TARGET` 是给操作员看的告警，含义是"这次运行本会覆盖已发货数据，我拦住了"。若目标值与现值相同（或两者都是 0），拦下来没有任何信息量 —— 记 420 条会把真正危险的 138 条淹掉。**判定依据是"目标值 != 现值"，不是"落在锁定区"。**

因此 `conflicts` 里 `LOCKED_WEEK_TARGET` 的条数 = 实测 138。验收按此口径断言（ACCEPTANCE C2）。若跑出 142，说明缺席物料仍在参与计算（v1.9 §1.8.2.1）。

配套不变式：**锁定区任何格子的现值，在输出文件中必须与输入完全一致** —— 这条由 A1/A2 全局门槛（非目标单元格未改）兜底，且必须有独立测试。

**实测验证（CTB 12.3 + 要货计划回复 12.7）**

| 区域 | 命中 | 未命中 | 命中率 |
|---|---|---|---|
| 可写区 `W > 2026-12-07` | 2156 | **0** | **100.00%** |
| 锁定区 `W <= 2026-12-07` | 282 | 138 | 67.14% |

- 锁定区 138 个未命中**全部**是"CTB 有历史值、Input 该周为 0"，正是不能覆盖的历史发货数据 —— 反向印证锁定边界必须存在。
- 2026-12-07 这一列（列号 44）非零格 2 个，均等于 Input 中 2026-12-14 那周的聚合值，符合"12-07 已发货"的现状；但按 `locked_through=2026-12-07` 它仍不可写（已发货，不得改）。

**零值写入策略（v1.7 定稿：跳过 0）**

- 可写区共 2926 格：`0` 值 2708 格、`>0` 值 218 格、**空单元格 0 个**。
- **owner 定稿（item 8, 2026-12-11）：「开工，零值跳过」。**
- 定稿：`allow_zero_write=False`。`plan_roll_forward()` **只在 `target != 0` 时生成 `WriteOp`**，218 个正数格写入，2708 个零值格不产生写操作。
- **审计不因此丢证据**：`RollForwardPlan` 新增 `zero_cells: tuple[ZeroCell, ...]`，逐条记 `(sheet, row, col, material, week)`，`RunReport` 记 `zero_skipped_count`。审计日志据此可证明"该物料该周算过、结果是 0"，与"漏算"仍可区分。
- 语义约束：因为可写区无空单元格，跳过 0 与写 0 的**文件结果完全相同**；差别只在写操作数量（2926 → 218）与耗时。
- 反例护栏：`target == 0` 但 `原值 != 0`（即需要把旧正数清零）**必须写**，不得跳过。跳过规则仅适用于 `target == 0 且 原值 == 0`。这一点必须有专门测试。

**边界溢出（Q4）**

- 若 `W - 7 < writable_from`（即 Input 最早一周无法前移），该周数据不写，记 `WEEK_OUT_OF_RANGE`。
- 实测 Input 最早日 = 2026-12-07（周一），前移目标 = 2026-11-30，整周落在锁定区 → 全部不写。其中目标值 ≠ CTB 现值的格子记 `LOCKED_WEEK_TARGET`（已含在 138 内），目标值与现值相同的不记。这正是 owner 说的"1207 这个已经发货了"。
- 实测 Input 最晚日 = 2028-05-29，前移目标 2028-05-22；CTB 周列末 = 2028-05-29，**范围内，无右边界溢出**。

**提前发货询问机制（owner 要求）**

owner 明确："之后的要货可能也会有提前发货，需要问用户一句如有提前发货请补充说明然后做对应处理即可"。

- 一期实现：`interactive` 模式下，运行前打印一行提示并等待确认：
  `本次运行是否涉及提前发货？如有请在 Input 表内补充说明，回车继续 / 输入 q 取消。`
- 非交互模式（BAT 双击 / adapter）不得阻塞：改为**运行前检查 Input 是否存在 `备注`/`说明` 列有非空值**，有则写入 `RunReport.warnings` 并在最终摘要里提示；无则正常执行。
- **不做**自动推断提前发货（无可靠数据来源，猜错即污染 CTB）。

### 1.8.3 LockBoundaryRule 为什么不能只用 first_literal（v1.6 修正）

初版 v1.4 设计：`mode="first_literal"` —— Demand 行上第一个非公式非空的周列即锁定边界。

**真实数据（`data_only=False`，即读公式本身而非缓存值）**：

| first_literal 日期 | 物料数 | 说明 |
|---|---|---|
| `2026-12-07` | 30 | 正常物料，与"已发货到 12-07"一致 |
| `2026-10-12` | 8 | `303030700097/102/108/109`、`306000514753/754/758/759`，定型 `N` 且需求全 0 |

- 这 8 个物料的锁定区**有 8 个字面量数字**（不是公式），说明它们的 Demand 行在 10-12 之后就不再是镜像公式了。
- 若直接采信 first_literal 当写入边界，这 8 个物料的边界会落到 `2026-10-12`，程序就会认为 `10-19` 起可写 —— **但那些周早已发货**，等于覆盖历史数据。
- 反过来，`max(first_literal) = 2026-12-07` 与 owner 口述的"12-07 已发货"完全吻合，所以结构信号有价值，只是不能按物料各算各的。

**定稿**：权威边界来自配置 `writable_from`，表结构只做启动期兜底守卫（见 §1.8 的 `LockBoundaryRule`）。

**踩坑记录（写给实现者）**：`openpyxl.load_workbook(data_only=True)` 返回的是公式的**缓存值**，看起来像字面量数字。用 `data_only=True` 统计"哪些格是公式"会得到 `可写区公式 = 0` 的错误结论，因为缓存值把公式全掩盖了。**凡是要判断"这格是不是公式"，必须 `data_only=False`。** 而判断"这格当前显示什么值"才用 `data_only=True`。

### 1.8.4 锁边界按当日推导（v1.10 新增，owner 裁决）

**问题**：`config.yaml` 的 `locked_through: 2026-12-07` / `writable_from: 2026-12-14` 是写死的。定期更新时每周往前跑，但这两值不动 → 已发货的周（12-14、12-21…）仍被判为可写 → 新需求覆盖已发货数据，违反 owner「已发货则不处理」。反过来若手工改配置，就是每次运行都要人改，正是要消灭的人工步骤。

**裁决**：新增锁模式 `derive_from_today`，与既有 `config_date_with_structural_guard` 并存（**默认仍是后者**，保证一期行为不变、旧测试不受影响）。

```yaml
excel:
  lock_rule:
    mode: derive_from_today        # 新增可选值；不写则默认 config_date_with_structural_guard
    locked_through: null           # derive_from_today 下必须为 null（不读配置日期）
    writable_from: null
    on_missing: reject
```

**推导公式（parser 内，`_lock_dates`）**：

```
period_floor  = period + 7 天        # Input 期次所在周的下一周（本期数据最早可落点）
today_monday  = 今天所在周的周一
writable_from = max(period_floor, today_monday)
locked_through = writable_from - 7 天
```

- 为什么是 `max` 而不是只取 `today_monday`：Input 期次可能比今天晚（提前给数），此时 `period_floor` 更晚，取大者既满足"已发货不写"，也满足"期次之后的周才可写"。
- 为什么是 `period + 7` 而不是 `period`：算法是 `目标列 = 源周 - 7`，期次所在周的数据落点是 `period - 7`，已发货；所以本期可写起点必然是 `period + 7`。
- `today` 必须可注入，否则测试无法确定性断言。**签名（v1.10 G3 裁决）**：

```python
def _lock_dates(config: CtbParseConfig, today: str | None = None) -> tuple[date, date]
def load_ctb(path, config: CtbParseConfig, *, today: str | None = None) -> CtbModel
```

  - `period` 来自 `CtbParseConfig.period`（**不新增 load_ctb 位置参数**，保持既有两参调用点与 G-A 契约）。
  - `today` 是运行时钟，不是配置，因此用 `load_ctb` 的 keyword-only 参数，`None` → `date.today()`。
  - `mode=derive_from_today` 且 `config.period is None` → `InvalidInputError`（不猜期次）。
  - `mode=config_date_with_structural_guard` 时 `config.period` 被忽略，`today` 也被忽略。
  - **推导留在 parser 内**（符合 §1.8.4 文字），不搬到 processor。processor 只负责把 `eff_period` 与 `today` 透传进去。
- 结构守卫（`writable_from >= structural_boundary`）**继续生效**：推导值比结构边界更早时拒绝执行，与旧模式一致。

**实测（真实样例，period=2026-12-07，today=2026-12-14）**：`writable_from = max(2026-12-14, 2026-12-14) = 2026-12-14`，与现配置**完全一致** → 全量输入仍是 218 写入、0 清零、0 冲突。**等价性成立**。

**时间前移的验证**：today=2027-01-11 时 `writable_from = 2027-01-11`，全量输入写入从 218 降到 203 —— 15 条落在 2027-01-11 之前的写入被正确拦下（若仍用写死的 2026-12-14，这 15 条会覆盖已发货数据）。

### 1.8.5 交付副本作基线（v1.10 新增，累积语义）

**问题**：每批只读源 CTB。第一周写了 12-14 那列，第二周的源 CTB 还是老母本（没这列），于是第二周输出里 12-14 那列回到母本旧值 —— 累积丢失。

**裁决（owner 选方案 A + 交付副本）**：

- `processor.run` 增可选 `base_path`：**读基线用 `base_path`，写产物仍是新文件**；`base_path is None` 时退化为读 `ctb_path`（一期行为，完全兼容）。
- 定时模式（`periodic_run`）传 `base_path = output/交付副本/CTB_最新已更新.xlsx`，**该文件不存在时**（首次运行）退化为源 CTB。
- 幂等键仍用 **`ctb_path` 的 SHA256**（源母本身份），不是 `base_path` —— 否则每周交付副本一变，键就变，A4 重复执行保护失效。
- 审计（A1/A2/A3）比对的是 **`base_path`（实际读取的基线）与新产物**，不是源母本。这一点必须写清，否则审计会误报"白名单外差异"。
- 源母本 `ctb_path` 始终只读、字节不变（A1 继续对源母本断言）。

**为什么不做 `--base` 链式增量的完整版**：`base_path` 已经实现"以上一批输出为基线"，与完整链式增量的业务效果一致，但不需要改幂等键语义、不需要新的冲突类型。owner 要求"这版本首先是完整实现，优化留后续迭代"，因此只做这一层。

### 1.8.6 锁边界按新表首周锁死 + 首周前移（v1.11 新增，owner 2026-12-17 确认；v1.12 改首周公式）

**裁决**：新增锁模式 `period_first_week` 并设为 `config.yaml` 默认；旧模式保留。

```
F = period（本期首周的周一日期，来自 CtbParseConfig.period）
writable_from  = F          # 首周列可写
locked_through = F - 7      # F-7 及更早整周锁死
today          = 忽略       # 不再影响边界
```

- `period_first_week` 且 `config.period is None` → `InvalidInputError`（不猜期次）。
- `period_first_week` 时 `locked_through`/`writable_from` 任一非 None → `InvalidInputError`。
- 结构守卫保留：`writable_from < structural_boundary` → `InvalidInputError`。
- 算法（只写 Demand 行）：
  - 首周列（v1.12）：`CTB[F].Demand = ΣInput[F]「要货」 + ΣInput[F+7]「要货」`（不再加 `CTB[F-7]` 现值）。
  - 其余周：源周 `S >= F + 14` 的 Input 合计写入 `CTB[S - 7]`（目标周 `W >= F + 7`），与 v1.10 前移规则一致；`Input[F]`、`Input[F+7]` 只进入首周公式。
  - 非 Input 覆盖的物料整块跳过；零值跳过、显式归零、scope=input_present_only 规则沿用。
  - 目标列 < F 的异常 Input 记 `LOCKED_WEEK_TARGET`，不写。
  - 等值不写（v1.12）：`目标值 == 现值` 时跳过，不写、不记 `ZeroCell`，保留原格（含公式）。
  - 真实样例基线（period=2026-12-07，v1.12，当前交付副本）：0 写入 / 1964 零跳过 / 0 冲突 / 10 未更新。（v1.11 历史基线：交付副本 220/26/0/10、源母本 228/18/0/10。）

### 1.8.1 PD 缺口裁决（v1.4）

**G-A（`load_ctb` 缺锁定规则入参）→ 采纳方案①：`CtbParseConfig` 内嵌 `demand_marker` 与 `lock_rule`。**

- 理由：`load_ctb(path, config)` 的两参签名是既定契约，加第三个位置参数会让所有调用点（`processor.run`、测试、adapter）都要改；内嵌进 config 则签名不变、`processor.run` 只需在构造 config 时填入，`parser` 依然不读 YAML。
- **两个字段都不给 `None` 默认值**：`CtbParseConfig` 必须显式构造，缺参数在 dataclass 构造期就 `TypeError`，而不是运行到一半才发现"没配锁定规则"。这正好堵住"没配就当全可写"。
- 同时删掉原 `demand_label` 字段：标签值只在 `DemandMarker.value` 一处定义，避免两个真值来源互相矛盾。
- 归属：`DemandMarker`/`LockBoundaryRule` 定义在 `core/models.py`（P1-0 一并冻结），`CtbParseConfig` 也在 P1-0。P1-2 只消费，不自造规则值。

**G-B（`--period` 去留）→ 采纳读法①：`--period` 降为可选，缺省取 Input 推导值；显式给出且与推导值不一致 → `INVALID_INPUT`。**

- 理由：Q5 已定稿期次唯一权威来源是 Input 日粒度网格首列。若仍强制必填，等于要求操作员每次手工抄一遍日期，抄错就是 `INVALID_INPUT` 白跑一轮 —— 违反"减少人工步骤"的立项初衷。
- 但保留 `--period`：人工核对/补录场景仍需要能覆盖，且覆盖必须被记录，不得静默。
- **两种取值路径都要有测试**：① 不传 `--period` → 用推导值；② 传且一致 → 正常；③ 传且不一致 → `INVALID_INPUT` 退出码 3，不写任何文件。
- 归属：P1-2（推导逻辑）+ P2-1（CLI 参数与退出码）各一半。

### 1.9 幂等记录（R2 补齐）

```python
@dataclass(frozen=True)
class RunRecord:
    key: str                        # make_key() 输出
    run_id: str
    input_sha256: str
    ctb_sha256: str
    period: str
    module: str
    module_version: str
    status: str                     # SUCCESS|PARTIAL|FAILED
    started_at: str                 # ISO 8601
    finished_at: str
    output_path: str | None
    report_dir: str | None
    forced: bool
    force_reason: str | None
    retry_of: str | None            # 重跑时指向原 run_id
    period_source: str              # "cli" | "derived"（v1.4 G-B）
```

### 1.10 冲突类型枚举（固定，不得随意新增）

| `kind` | 含义 |
|---|---|
| `LOCKED_WEEK_TARGET` | 目标位置属于锁定周 |
| `MATERIAL_NOT_FOUND` | Input 有物料，CTB 找不到 Demand 行 |
| `MATERIAL_AMBIGUOUS` | 同一物料多条 Demand 行 |
| `WEEK_OUT_OF_RANGE` | 计算目标周超出表头范围 |
| `FORMULA_CELL` | 目标单元格是公式 |
| `INVALID_INPUT_ROW` | Input 行数据非法（数量为负/周无法识别等） |

新增类型须 PA 批准。

---

## 2. 函数契约

### 2.1 `core.ctb_parser`

```python
def load_ctb(path: str | Path, config: CtbParseConfig) -> CtbModel
def load_input(path: str | Path, config: InputParseConfig) -> list[InputRecord]
```

- 只读打开，**绝不保存回原路径**。
- 文件不存在 → `CTBFileNotFoundError`；格式不可识别 → `CTBParseError`。
- 不抛裸 `Exception`。

### 2.2 `core.ctb_validator`

```python
@dataclass(frozen=True)
class ValidationResult:
    ok: bool
    errors: tuple[str, ...]
    warnings: tuple[str, ...]

def validate(ctb: CtbModel, records: list[InputRecord], config) -> ValidationResult
```

- `ok=False` 时调用方必须 fail-fast，不得继续处理。

### 2.3 `modules.demand_roll_forward.algorithm`（**纯函数，无 IO**）

```python
def plan_roll_forward(
    ctb: CtbModel,
    records: list[InputRecord],
    rules: RollForwardRules,
) -> RollForwardPlan
```

- 不打开文件、不写文件、不读环境变量、不联网。
- 相同输入必须产出相同输出（确定性）。
- 单个物料出错只产生 `Conflict`，不中断其他物料。
- **物料循环范围是 `ctb.materials ∩ input_materials`**，不是全部 `ctb.materials`。缺席物料整块跳过，只进 `untouched_materials`（v1.9 §1.8.2.1）。
- `rules` 来自 `config.yaml`，见 §3。

### 2.4 `core.ctb_writer`

```python
def apply_plan(
    src_path: str | Path,
    plan: RollForwardPlan,
    dest_path: str | Path,
    allowed_cells: frozenset[tuple[str, int, int]],   # (sheet, row, col)，R3 修正
) -> None
```

- 写入 `allowed_cells` 之外的任何坐标 → 抛 `WriteNotAllowedError`。
- `plan.write_ops` 中任一 `(sheet,row,col)` 不在 `allowed_cells` 内 → 整个计划拒绝，不写任何单元格（先全量校验再落盘）。
- 目标单元格 `data_type == 'f'` → 抛 `FormulaWriteError`。
- 保存后 `src_path` 文件字节不得改变（测试断言）。

### 2.5 `core.ctb_audit`

```python
def verify_output(
    src_path, dest_path,
    allowed_cells: frozenset[tuple[str, int, int]],   # (sheet, row, col)
) -> tuple[bool, list[str]]
def build_report(report: RunReport, dest_dir: Path) -> Path
```

- `verify_output` 逐格比对非白名单区域；返回 `(ok, diffs)`。
- `build_report` 产出四个文件：`changes.csv`、`conflicts.csv`、`untouched.csv`、`report.md`。

### 2.6 `core.idempotency`

```python
def file_sha256(path: str | Path) -> str
def make_key(input_sha: str, ctb_sha: str, period: str, module: str) -> str
def lookup(state_path, key) -> RunRecord | None
def record(state_path, record: RunRecord) -> None      # 原子写
```

### 2.6.1 `core.models.RunReport` v1.10 增字段（G2/G3 裁决）

```python
writable_from: str = ""          # 本次生效的可写起点（ISO 周一）；从 CtbModel 带入
                                #   REJECTED/INVALID_INPUT/FAILED 时为 ""（未解析 CTB 即返回，无可写起点）
lock_mode: str = ""              # 实际使用的 LockBoundaryRule.mode（唯一真值，不另存配置）
base_path_used: str | None = None  # 实际读取的 CTB 基线；None = 用的 ctb_path
```

- 三个字段都有默认值，满足 §4「增字段必须有默认值」，不破坏既有构造点。
- **`lock_mode` 的唯一来源是 `LockBoundaryRule.mode`**：parser 解析时把它随 `CtbModel` 带出，processor 写进 `RunReport`，adapter 原样透出。任何地方都不得再自己判断一次 mode。
- `CtbModel` 相应增 `writable_from: str`、`lock_mode: str` 两个字段（同样带默认值）。

### 2.7 `modules.demand_roll_forward.processor`（编排）

```python
def run(
    ctb_path: str | Path,
    input_path: str | Path,
    period: str | None = None,      # None = 由 core 推导（v1.5 G-C）
    *,
    output_root: str | Path,
    state_path: str | Path,
    force_rerun: bool = False,
    force_reason: str | None = None,
    base_path: str | Path | None = None,   # v1.10：读基线；None = 读 ctb_path（一期行为）
    today: str | None = None,              # v1.10：锁边界推导用的"今天"，None = date.today()
) -> RunReport
```

- 唯一对外入口。CLI 与 adapter 都只调它，**都原样透传 `period`（可能是 `None`），不做任何推导**。
- **`base_path`（v1.10，§1.8.5）**：`None` → 读 `ctb_path`；否则读 `base_path` 作为 CTB 基线。**写产物永远是新的 `output/` 文件**，不改基线。幂等键与 A1 审计仍针对 `ctb_path`（源母本）；A2/A3 审计比对 `base_path` 与实际产物。`base_path` 不存在时 → `InvalidInputError`（退出码 3），**不静默回退**（静默回退会掩盖"交付副本被误删"，导致累积丢失）。
- **`today`（v1.10，§1.8.4）**：仅 `lock_rule.mode == "derive_from_today"` 时使用；`None` → `date.today()`。`mode == "period_first_week"`（v1.11，§1.8.6）下忽略 `today`。测试必须显式注入以获得确定性。
- 内部按 `ARCHITECTURE.md` §3 的 10 步执行。
- `force_rerun=True` 时 `force_reason` 必填，否则抛 `ValueError`。

> **v1.5 G-C 裁决**：期次推导放在 **core 层**（`core/ctb_parser.py` 的 `derive_period()`），不放 interfaces，也不放 processor 里内联。
> - `period=None` → `processor` 调 `derive_period()`，`period_source="derived"`。
> - `period` 显式给出 → 仍调 `derive_period()` 做一致性比对：一致则 `period_source="cli"` 继续；不一致 → `InvalidInputError`（退出码 3，**零落盘**）。
> - **无论哪条路径都必然推导一次**，不存在"传了就跳过校验"的捷径 —— 这样 CLI 和 adapter 都不会各自实现一份推导逻辑，`status/message` 天然同源。
> - `derive_period()` 必须纯函数式（只读输入文件），不写任何东西，可单独测试。

### 2.7.1 `core.ctb_parser.derive_period`（v1.5 G-C 新增）

```python
def derive_period(input_path: str | Path, config: InputParseConfig) -> str
```

- 返回 ISO 周一的 `YYYY-MM-DD` 字符串。
- 推导顺序（`SAMPLE_ANALYSIS.md §5`）：Input 日粒度网格首列日期所在周的周一 → `发布时间` 所在周的周一 → 抛 `InvalidInputError`。
- **禁用 sheet 名、禁用文件名**（`CTB 12.3` 的 `12.3` 与 `12-07` 不相等）。
- 只读打开，不修改输入文件。

### 2.8 `interfaces.cli`

```
python -m interfaces.cli --ctb <path> --input <path> [--period <p>]
                          [--output-root <dir>] [--state <path>]
                          [--force-rerun --reason <text>]
                          [--json]
```

- 退出码见 `ARCHITECTURE.md` §4。
- `--json` 时 stdout 只输出一行 JSON（`RunReport` 的 dict），其余信息走 stderr。
- 默认输出人类可读中文摘要到 stdout。
- **`--period` 可选（v1.4 G-B / v1.5 G-C）**：CLI 只做 `args.period` 的透传，**不实现任何推导**。推导与一致性比对全部在 `processor.run` → `core.ctb_parser.derive_period()`。三条路径：不传 → `period_source="derived"`；传且一致 → `"cli"`；传且不一致 → `INVALID_INPUT`（退出码 3），**不写任何文件**。

### 2.9 `interfaces.workbuddy_adapter`

```python
def run_demand_roll_forward(
    ctb_path: str,
    input_path: str,
    period: str | None = None,      # None = 由 processor 推导（v1.5 G-C）
    base_path: str | None = None,   # v1.10：交付副本作基线（§1.8.5）
    today: str | None = None,       # v1.10：锁边界推导用的"今天"
    **kwargs,
) -> dict
```

返回：

```json
{
  "status": "SUCCESS|PARTIAL|REJECTED|INVALID_INPUT|FAILED",
  "message": "面向用户的中文一句话结论",
  "output_file": "...",
  "report_dir": "...",
  "counts": {"changed": 0, "conflicts": 0, "untouched": 0},
  "conflicts": [{"material_id": "...", "kind": "...", "detail": "..."}],
  "errors": ["..."]
}
```

- **绝不抛未捕获异常给 Skill**：全部转成 `status=FAILED` + `errors`。
- **v1.10 字段只增不减**：`base_path_used`（实际读取的基线路径，`str`）与 `writable_from`（本次生效的可写起点，`str`）两个新键。`SUCCESS`/`PARTIAL` 时 Skill 必须念出 `writable_from` 与 `period`，让用户能核对"这批数据落在哪一周"；`REJECTED`/`INVALID_INPUT`/`FAILED` 时 `writable_from` 为空串 `""`（这三种状态在解析 CTB 之前即返回，没有"本次可写起点"），不得念出、也不得补一个值。
- `status` 与 `message` 必须与 CLI 同源（同一个 `RunReport`），不得各自编造。

---

### 2.10 `interfaces.workbuddy.periodic_run`（v1.10 定稿，定时模式入口）

```python
def locate_inputs(directory: str | Path) -> tuple[Path, Path]      # (ctb_path, input_path)
def resolve_base(output_root: str | Path) -> Path | None           # v1.10 新增
def deliver(result: dict, delivery_path: str | Path) -> str | None
def main(argv: list[str]) -> int
```

- `locate_inputs`：目录下文件名含 `ctb`（不分大小写）的 `.xlsx` 恰好一份、含 `要货计划回复` 的恰好一份；排除 `~$` 临时文件。零份或多份 → `ValueError`（main 转 `INVALID_INPUT`，退出码 3），**不猜**。
- `resolve_base`（v1.10）：`output/交付副本/CTB_最新已更新.xlsx` 存在则返回该路径，否则返回 `None`（首次运行，回退源母本）。**存在性只由它判断**，`processor.run` 拿到非 None 的 `base_path` 就不再做回退（见 §2.7）。
- `deliver`：仅 `status in {SUCCESS, PARTIAL}` 时把 `output_file` 复制覆盖到交付副本路径，返回目标路径；其余状态返回 `None`，**不动交付副本**。
- `main`：读目录 → `locate_inputs` → `resolve_base` → `run_demand_roll_forward(..., base_path=base, today=...)` → `deliver` → stdout 输出**恰好一行 JSON**：

```json
{"adapter_result": { ...adapter 的 13 个键... }, "delivery_path": "..." | null}
```

- 退出码沿用 §2.8/§4 五状态表（SUCCESS 0 / PARTIAL 1 / REJECTED 2 / INVALID_INPUT 3 / FAILED 4）。
- 本模块**不实现任何业务逻辑**：不解析 Excel、不判断周、不算数，只做目录发现 + 基线选择 + 复制交付 + 输出转述。这是"不在 adapter 之外写 Excel 逻辑"的落地方式。
- `main` 捕获所有异常转 `status=FAILED`（与 adapter 同约定），绝不把 traceback 抛给调用方。

**目录约定（定时任务）**：

| 路径 | 用途 |
|---|---|
| `<收件箱>/` | 每周放一份新 CTB + 一份要货回复，处理完人工移走 |
| `output/processed/` | 每批产物，按 run_id 留档，**不删** |
| `output/reports/<run_id>/` | changes/conflicts/untouched/report.md |
| `output/交付副本/CTB_最新已更新.xlsx` | 固定交付副本，每次成功覆盖；下一批的基线 |

**为什么产物不删、不在成品上加 tab**：加 tab 会破坏 A2/A3 的逐格比对与 run_id 可追溯；删产物会断掉 `retry_of` 链。交付副本只做"复制覆盖"，历史始终在 `output/processed/`。

---

## 3. 配置契约（`config.yaml`）

```yaml
module: demand_roll_forward
version: "1.0.0"

excel:
  sheet_name: null            # null = 最新期次 sheet（按周表头日期最大者判定）
  header_row: 2               # 样例 r1 全空，r2 才是表头（已确认）
  material_col: 5             # E 列 "GTK P/N"（已确认）
  week_header_format: "%Y-%m-%d"   # 周表头 = 周一日期 datetime（已确认）
  demand_marker:              # → core.models.DemandMarker（v1.4 G-A：内嵌进 CtbParseConfig）
    label_col_offset: -1      # 标签列 = 第一个周日期列 - 1（动态推导）
    value: "Demand"
    group_size: 3             # Demand/SP/Balance
  lock_rule:                  # → core.models.LockBoundaryRule（v1.10 增 derive_from_today）
    mode: period_first_week        # v1.11 默认；实现见 §1.8.6
    locked_through: null           # period_first_week / derive_from_today 下必须为 null
    writable_from: null            # period_first_week：writable_from = period，locked_through = period - 7，忽略 today
    # mode: derive_from_today（v1.10，见 §1.8.4）时上面两键同样必须为 null：
    #   writable_from = max(period + 7, today 所在周一)；locked_through = writable_from - 7
    # mode: config_date_with_structural_guard（一期）时两键为写死日期，例：
    #   locked_through: "2026-12-07"; writable_from: "2026-12-14"
    on_missing: reject        # 缺失/非法 → INVALID_INPUT，绝不"没配就当全可写"

period:
  source: day_grid_first_col  # cli_period 可选，覆盖时须与推导值一致（v1.4 G-B）

input:
  material_col: 9             # I 列（已确认）
  type_col: 28                # AB 列（已确认）
  total_col: 29               # AC 列（已确认）
  day_col_start: 35           # AI 列（已确认）
  day_col_end: 164            # FH 列（已确认）
  take_types: ["要货"]        # "回复" 单独取，"差异" 忽略（已确认）
  person_header_keywords: ["要货人"]   # v1.12：表头含此关键字的列有值 -> 该行也算要货（不看要货人是谁，同料号相加）
  period_from: day_grid_first_col   # 禁用 sheet 名与文件名（已确认）

roll_forward:
  direction: backward         # 固定（v1.6 Q3 已解：本周数据写入前一周列）
  week_start: monday          # 周起点周一（已确认）
  boundary_overflow: next_writable_week   # 已确认（Q4）
  allow_zero_write: false     # owner 定稿 v1.7：零值跳过（target==0 且原值==0 时不写）
  require_integer: true       # 已确认：3028 格全为 int
  take_type: "要货"           # 已确认：只取要货，回复作对照，差异忽略
  scope: input_present_only   # v1.10 新增：只算 Input 里存在的 (物料,周) 对（见 §1.8.2）
                              #   all_ctb_weeks = 旧行为（会清零未覆盖周，仅保留给回归对照）

output:
  processed_dir: output/processed
  reports_dir: output/reports
  archive_dir: output/archive
  filename_template: "CTB_{period}_{run_id}.xlsx"
  delivery_dir: output/交付副本          # v1.10：固定交付副本目录
  delivery_name: "CTB_最新已更新.xlsx"   # v1.10：下一批的基线文件

logging:
  level: INFO
  dir: logs
```

- 所有键必须有默认值或在启动时显式报错，不允许静默使用 `None` 继续跑。
- v1.6 起**不再有"待 Qx 确认"的键**：Q1/Q2/Q3/Q4/Q5/Q6/Q7/Q8 全部定稿。唯一例外是 Q9（force-rerun 授权方式）按默认方案实现，owner 未反对即生效。

---

## 4. 兼容性约定

- `core/models.py` 中 dataclass 增字段必须有默认值；删/改字段视为破坏性变更，升 major 版本。
- `config.yaml` 增键必须有默认值。
- `RunReport` 的 JSON 输出（`--json` 与 adapter）字段只增不减。
- 冲突 `kind` 枚举只增不减。

## 5. 契约核对清单（PD 在每次交接时核对）

- [ ] import 方向：`core/` 不 import `modules/`、`interfaces/`（R1 后 `core/models.py` 为共享结构，不算依赖）
- [ ] `algorithm.py` 无 IO、不 import openpyxl
- [ ] 冲突 `kind` 全部在 §1.10 枚举内
- [ ] 退出码与 §4 状态表一致
- [ ] `--json` 与 adapter 的 status/message 同源
- [ ] 写入白名单为 `frozenset[(sheet,row,col)]` 三元组，且有测试覆盖
- [ ] 原始文件字节未变（测试断言）
- [ ] `config.yaml` 缺必填键时启动显式报错，不静默 None
- [ ] `--period` 显式给出且与 Input 推导值冲突时返回 `INVALID_INPUT`（退出码 3，零落盘）
- [ ] `CtbParseConfig` 构造时缺 `demand_marker` / `lock_rule` 直接 `TypeError`（v1.4 G-A，无 None 默认）
- [ ] `RunRecord.period_source` 只有 `"cli"` / `"derived"` 两个取值（v1.4 G-B）
- [ ] `processor.run(period=None)` 能正常推导；`interfaces/` 内无任何期次推导代码（v1.5 G-C）
- [ ] `LockBoundaryRule.mode == "config_date_with_structural_guard"`，`locked_through`/`writable_from` 均非空且 `writable_from > locked_through`（v1.8 G-D 统一）
- [ ] `first_literal` **只用于启动期守卫**（算 `structural_boundary`），**不得用于逐物料决定写入边界**（v1.6）
- [ ] 代码中无硬编码 `2026-12-07`/`2026-12-14`（必须来自 config）
- [ ] 判断公式一律 `data_only=False`；读当前值才用 `data_only=True`（v1.6）
- [ ] `plan_roll_forward()` 不再抛 `NotImplementedError`，返回真实 `RollForwardPlan`（v1.6 Q3 已解）
- [ ] 周聚合以周一为起点；写入目标列 = 源周 - 7 天（v1.6）
- [ ] 只取 `类型 == "要货"`；`回复`/`差异` 不进写路径（v1.6）
- [ ] Input 缺失的物料（实测 10 个）**整块跳过**：不产生 `WriteOp`/`ZeroCell`/`Conflict`，进 `untouched_materials`；循环范围是 `ctb.materials & input_materials`（v1.9 §1.8.2.1）
- [ ] 缺席物料 + 可写区非零历史值 → 输出逐格未变（专门测试，不能只靠真实样例）
- [ ] 真实样例 `LOCKED_WEEK_TARGET` 条数 = 138（v1.9）
- [ ] **v1.10 收窄**：`plan_roll_forward` 只遍历 `week_sum` 中存在的 `(物料,周)` 键；全量输入下写入集合与 v1.9 逐条相同（218 条）
- [ ] **v1.10 反例三条**：5 周输入不产生未覆盖周清零；显式 0 仍写清零；无记录不动（见 §1.8.2.2）
- [ ] **v1.10 锁边界**：`mode=derive_from_today` 时 `writable_from=max(period+7, today周一)`，`today` 可注入；period=2026-12-07/today=2026-12-14 推出 2026-12-14（与旧配置等价）；today=2027-01-11 时写入从 218 降到 203
- [ ] **v1.10 交付副本**：`base_path` 缺失 → `INVALID_INPUT`（不静默回退）；幂等键仍用 `ctb_path` 的 SHA256；A1 断言源母本字节不变、A2/A3 比对 `base_path` 与产物
- [ ] **v1.10 定时入口**：`periodic_run.main` 只输出一行 JSON；目录零份/多份 → 退出码 3；`deliver` 只在 SUCCESS/PARTIAL 时覆盖交付副本
- [ ] `config.yaml` 中 `lock_rule.mode` 不在枚举内时启动显式报错（v1.11 三个合法值：`config_date_with_structural_guard` / `derive_from_today` / `period_first_week`）
- [ ] **v1.11 默认锁模式**：`config.yaml` 默认 `mode: period_first_week`；`writable_from = period`、`locked_through = period - 7`，忽略 `today`；`period=None` 或两日期非 null → `InvalidInputError`；结构守卫保留
- [ ] **v1.11 首周堆叠**：`CTB[F].Demand = CTB[F-7]现值（空=0）+ Input[F] + Input[F+7]`；源周 `S >= F+14` 仍写入 `S-7`；仅写 Demand 行；目标列 < F 记 `LOCKED_WEEK_TARGET` 不写
- [ ] **v1.11 真实基线**（period=2026-12-07）：交付副本 220 写入 / 26 零跳过 / 0 冲突 / 10 未更新；源母本 228 / 18 / 0 / 10
- [ ] **v1.12 首周公式**：`CTB[F].Demand = ΣInput[F] + ΣInput[F+7]`，不含 `CTB[F-7]` 现值；源周 `S >= F+14` 仍写 `S-7`；仅写 Demand 行
- [ ] **v1.12 等值不写**：`目标值 == 现值` 时跳过，不产生 `WriteOp`/`ZeroCell`，保留原格（含公式）
- [ ] **v1.12 要货人行**：`input.person_header_keywords` 命中列有值的行算要货，忽略要货人身份，按 `(料号, 周)` 相加；`类型` 列条件对这些行不生效
- [ ] **v1.12 真实基线**（period=2026-12-07）：当前交付副本 0 写入 / 1964 零跳过 / 0 冲突 / 10 未更新
- [ ] **G2**：`RollForwardRules` **没有** `lock_mode` 字段；`RunReport.lock_mode` 的值来自 `LockBoundaryRule.mode`，全仓只有一处判定 mode 的代码
- [ ] **G3**：`load_ctb` 仍可两参调用；`period` 来自 `CtbParseConfig.period`；`today` 是 keyword-only；`derive_from_today` + `period=None` → `InvalidInputError`
