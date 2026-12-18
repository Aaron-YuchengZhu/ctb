# CTB Processor v1.11 规则规格（唯一实现与验证依据）

- 状态：已定稿（分析产物，不改代码）；**v1.12（2026-12-18）已取代本文首周公式**（改为 `Input[F]+Input[F+7]`、等值不写、要货人行纳入），现行规则见 `API_CONTRACTS.md` v1.12 与 `BUSINESS_RULES.md`
- 日期：2026-12-17
- 适用模块：`demand_roll_forward`
- 输入依据：用户确认的 v1.11 新规则（2026-12-17）

---

## 1. 目标与范围

v1.11 把「首周」的语义从「已发货、不可写」改为「新表首周 = 前一周现值 + 首周 + 下一周」的堆叠周，并把锁边界从「按今天推导」改为「按新表首周固定」。

本规格只约束：

- `Demand` 行（由 `excel.demand_marker` 定位，`value: "Demand"`，`group_size: 3`）；
- `SP`、`Balance` 行**不读不写**；
- 出现在 Input（要货）中的物料；不在 Input 中的物料整块不动（沿用 `scope: input_present_only`）；
- 周粒度计算，周一为周起点。

不在本规格内：SP/Balance 的任何重算、排产逻辑、Excel 样式、交付副本策略之外的文件管理。

---

## 2. 术语与输入定义

| 符号 | 定义 |
|---|---|
| `F` | first week。新收到的「要货计划回复表」日粒度网格第一天日期所在周的周一，即现有 `derive_period()` 得到的 `period`。`F` 必须是周一。 |
| `CTB[W]` | CTB 表中周列为 `W` 的一列（`W` 为周一日期）；`CTB[W].Demand(m)` 指物料 `m` 的 Demand 行在该列的现值。 |
| `Input[S]` | 要货计划回复表中类型为 `要货` 的行，在周 `S`（周一至周日 7 天）的日值求和；没有记录的 (物料, 周) 在求和公式中按 **0** 计入；物料整体未出现时不参与任何计算。 |
| `Prev(m)` | `CTB[F - 7].Demand(m)` 的当前值；空单元格、公式无缓存值、非数值等解析为空时按 **0** 计。 |
| `I(m, S)` | `Input` 中物料 `m` 在周 `S` 的合计值；无记录 = 0。 |
| 现值 `cur(m, W)` | 本次运行读取基线（`base_path`，没有则为 `ctb_path`）中 `CTB[W].Demand(m)` 的值，空按 0。 |
| 可写区 | `W >= F` 的周列。 |
| 锁定区 | `W < F` 的周列，整列锁死，一格不写。 |

关键事实（真实 12.7 数据）：

- `Input` 首日 = `2026-12-07`（周一），故 `F = 2026-12-07`；
- `period = 2026-12-07`，`period_source = "day_grid_first_col"`；
- 最后一天 = `2028-05-29`；
- 要货记录覆盖的周从 `2026-12-14` 开始，`2026-12-07` 周没有要货记录（`Input[F] = 0`）。

---

## 3. 公式化规则（规范性）

### 3.1 周划分

所有日期按 `_monday(date)` 归到周一。对周一日期 `W`：

```
W < F        -> 锁定区（整周整列不写）
W == F       -> 首周，执行规则 3.2 堆叠
W >= F + 7   -> 其余周，执行规则 3.3 前移
```

### 3.2 首周堆叠：仅 `W == F`

对每个出现在 Input 中的物料 `m`：

```
target_F(m) = Prev(m) + I(m, F) + I(m, F + 7)
```

- `Prev(m) = CTB[F - 7].Demand(m)` 的现值；`F - 7` 列不存在时按 `0`。
- `I(m, F)`、`I(m, F + 7)` 无记录时按 `0`。
- 目标格：`CTB[F].Demand(m)`，**允许覆盖现值**（包括现值非零）。
- 该物料在 `F` 周的值**只由本公式产生一次**；不得再把 `Input[F]` 或 `Input[F + 7]` 前移到 `F - 7` 或 `F` 写入第二次。
- `Input` 中周 `F`、`F + 7` 的记录**只**进入本公式，不产生任何向 `F - 7` 的前移写入，也不因此产生 `LOCKED_WEEK_TARGET` 冲突。

### 3.3 其余周：`W >= F + 7`

```
对每个出现在 Input 中的物料 m，以及每个 Input 中存在的 (m, S) 且 S >= F + 14：
    目标周 W = S - 7            # 必然 >= F + 7
    目标值   = I(m, S)          # 即 Input 该周合计
    写入 CTB[W].Demand(m)
```

- 只处理 Input 中实际存在的 `(物料, 周)` 对；Input 未给出的周**不参与、不写入**（不是按 0 清零）。
- 显式写 0：`I(m, S) == 0` 且记录存在时，是一个真实目标值 0，按 3.5 的零值/清零规则处理。
- 锁定区 `W < F` 不写。

> **口径确认点 A（已确认：队长，2026-12-17）**：任务描述里把「其余周保持原样」写成括号「`W >= first week + 14 天`」，那是笔误。用户规则原文是「剩下的向前推进」，即源周 `S >= F + 14` 的 Input 周合计写进 `CTB[S - 7]`（目标周 `W >= F + 7`）。字面读会漏掉 `W = F + 7`（`Input[F + 14]` 被丢弃）。本规格按下面口径执行，实现以此为准：
>
> - 目标周范围：`W >= F + 7`；
> - 等价的源周条件：`S = W + 7 >= F + 14`。
>
> 即 `+ 14` 是**源周 `S`** 的下界，不是目标周 `W` 的下界。

### 3.4 行与物料范围

- 只读、只写 `Demand` 行；`SP`、`Balance` 不读不写。
- 物料集合：`ctb_materials & input_materials`。
- 物料整体未出现在 Input：不产生 `WriteOp`、`ZeroCell`、任何冲突，只进入 `untouched_materials`。
- 物料出现在 Input 中但某周无记录：该周在堆叠公式内按 0；在其余周规则下不产生目标格。
- 同一物料在 CTB 中有多个 Demand 行或行号无法唯一确定时，沿用 `MATERIAL_AMBIGUOUS`，不写。

### 3.5 写入判定与零值策略

对每个算出的目标格 `(m, W)`，`cur = 现值`、`target = 目标值`：

```
若 W < F:
    不写。若该 (m, W) 是因异常输入（S < F）产生的目标且 target != cur，记 LOCKED_WEEK_TARGET；
    否则静默跳过。          # 正常 F、F+7 堆叠输入不产生锁定冲突
否则若 W 不在 CTB 周列范围:
    记 WEEK_OUT_OF_RANGE，不写
否则若 target == 0 且 cur == 0:
    若 allow_zero_write == True: 生成 WriteOp(0)
    否则: 记 ZeroCell，不写
否则:
    生成 WriteOp(target)     # 包括 target == cur 的保值写
```

- `allow_zero_write` 当前配置为 `false`。
- `target == 0 且 cur != 0` 必须生成 `WriteOp(0)`（清零），不得跳过。
- `target != 0` 且 `cur == target` 仍生成 `WriteOp`（沿用 v1.10 实到 220 条写入的既有行为）。
- 目标值必须是整数（沿用 `require_integer`）；Input 求和出现非整数按 `INVALID_INPUT_ROW` 处理。

### 3.6 锁定边界与结构守卫

- 锁定边界由 `F` 决定：`writable_from = F`，`locked_through = F - 7`。
- 是否锁定只看周列 `W < F`，**不再看 `today`**。
- 结构守卫保持原样：

```
structural_boundary = max(每个 Demand 行第一个非公式非空周列的周一)
若 writable_from < structural_boundary:
    InvalidInputError("writable_from ... < structural_boundary ...")
    零写入、不产出交付文件
```

- 真实数据校验：`structural_boundary = 2026-12-07`（30 个物料首个字面量在 12-07，8 个在 10-12），`F = 2026-12-07`，`writable_from >= structural_boundary` 成立（相等），守卫通过。
- 结构守卫不因新模式而放宽或跳过。

---

## 4. 锁模式设计

### 4.1 结论：新增模式，不改 `derive_from_today`

新增 `excel.lock_rule.mode = "period_first_week"`，与既有两个模式并存：

| mode | 边界来源 | `today` 是否参与 | 配置日期要求 |
|---|---|---|---|
| `config_date_with_structural_guard` | 配置的 `locked_through` / `writable_from` | 否 | 两者必填且 `writable_from > locked_through` |
| `derive_from_today` | `max(period + 7, today 所在周周一)` | 是 | 两者必须为 `null` |
| `period_first_week`（新增） | `writable_from = period`，`locked_through = period - 7` | **否** | 两者必须为 `null` |

理由：

1. `derive_from_today` 的名字、既有契约 §1.8.4 和大量测试都锁定「按今天推导」的语义；改成不读 `today` 会让模式名与行为矛盾，也会静默改变旧调用方的结果。
2. 新增模式可以保持旧模式和旧测试原样，回归面最小。
3. 本模式是「按新表首周锁」，与日期时钟无关，语义独立。

### 4.2 `_lock_dates` 伪代码

```python
def _lock_dates(config: CtbParseConfig, today: str | None = None) -> tuple[date, date]:
    mode = config.lock_rule.mode
    if mode == "config_date_with_structural_guard":
        ...  # 原逻辑不变
    if mode == "derive_from_today":
        ...  # 原逻辑不变，仍使用 today
    if mode == "period_first_week":
        if config.period is None:
            raise InvalidInputError("period_first_week 需要明确 period")
        if config.lock_rule.locked_through is not None or config.lock_rule.writable_from is not None:
            raise InvalidInputError("period_first_week 下 locked_through/writable_from 必须为 null")
        f = _parse_date(config.period)          # 必须周一
        return (f - timedelta(days=7), f)       # (locked_through, writable_from)
    raise InvalidInputError(f"unsupported lock mode: {mode!r}")
```

- `load_ctb(path, config, *, today=None)` 签名不变；新模式接受 `today` 但忽略它。
- `period` 仍来自 `CtbParseConfig.period`（processor 已把 `eff_period` 注入），不新增位置参数。
- `derive_from_today` / `config_date_with_structural_guard` 行为逐字不变。

### 4.3 配置变更

`config/config.yaml`：

```yaml
excel:
  lock_rule:
    mode: period_first_week
    locked_through: null
    writable_from: null
    on_missing: reject
```

需要同步的枚举/注释：

- `core/config_loader.py`：`_LOCK_MODES` 增加 `"period_first_week"`；
- `core/ctb_validator.py`：允许模式元组增加 `"period_first_week"`；
- `core/models.py`：`LockBoundaryRule` / `CtbModel` 注释补充第三个模式；字段不变。

---

## 5. 算法实现边界（供实现任务使用）

- 保持 `plan_roll_forward(ctb, records, rules)` 签名不变；算法通过 `ctb.lock_mode == "period_first_week"` 判断是否启用首周堆叠，并取 `F = date.fromisoformat(ctb.writable_from)`（新模式里 `writable_from` 就是 `F`）。
- 旧模式（`config_date_with_structural_guard`、`derive_from_today`）走 v1.10 原逻辑，一字不改。
- 新模式处理顺序：
  1. 按 3.4 确定物料集合与输入聚合 `week_sum[(m, S)]`；
  2. 对每个参与物料计算 `F` 堆叠目标并按 3.5 发射；
  3. 对 `S >= F + 14` 的 Input 记录计算 `W = S - 7` 并按 3.5 发射；
  4. `S == F`、`S == F + 7` 的记录只进入第 2 步，不再进入第 3 步；
  5. 缺席物料只进 `untouched_materials`。
- `WEEK_OUT_OF_RANGE`：目标周 `W` 不在 CTB 周列范围时记冲突，`week_key = W`，不写；首周 `F` 不在 CTB 周列时同样记 `WEEK_OUT_OF_RANGE`（`week_key = F`）并跳过该物料的堆叠写。真实数据输入最晚 `2028-05-29` → 目标 `2028-05-22`，CTB 末周 `2028-05-29`，左右边界均无溢出。

---

## 6. 真实数据算例（2026-12-17 实测）

### 6.1 基线 A：当前交付副本（与验收口径「11-30 列 Demand 全空」一致）

文件：`ctb-processor/output/交付副本/CTB_最新已更新.xlsx`，sheet `CTB 12.3`，38 个 Demand 行。

| 项 | 值 |
|---|---|
| `F` | `2026-12-07` |
| `CTB[F - 7] = CTB[2026-11-30].Demand` | 38 个物料全部解析为 0（30 个公式格缓存为 `None`，8 个字面量 `0`） |
| `CTB[F]` 现值非零 | 仅 `303030700115 = 300`、`303030700112 = 400` |
| Input 物料数 | 28（10 个缺席） |
| `I(m, F)` | 全部 0（12-07 周无要货记录） |

首周堆叠结果：

- `303030700115`：`Prev(0) + I(F)=0 + I(2026-12-14)=300 = 300`；现值 300 → `WriteOp`（保值写）；
- `303030700112`：`Prev(0) + 0 + 400 = 400`；现值 400 → `WriteOp`（保值写）；
- 其余 26 个在 Input 中的物料：`Prev(0) + 0 + 0 = 0`，现值 0 → `ZeroCell`；
- 其余周（`W >= 2026-12-14`）：沿用 v1.10 前移，218 个 `WriteOp`（全部旧值 = 新值）；
- 缺席物料 10 个：只进 `untouched`。

预期汇总（基线 A）：

| 指标 | 值 |
|---|---|
| `changes`（WriteOp） | **220** = 2（首周）+ 218（其余周） |
| 其中首周 `WriteOp` | 2 |
| 其中首周因 `Prev` 改变值的写入 | 0 |
| `zero_skipped_count` / `ZeroCell` | **26**（全部在首周） |
| 冲突 | 0 |
| `untouched` | 10 |

### 6.2 基线 B：源母本（说明「同一公式、不同基线」会得到不同首周值）

文件：`CTB更新收件箱/Conant CTB Reveiw --20260828-Conant12.9.xlsx`，sheet `CTB 12.3`。

该文件 `2026-11-30` 列缓存值非零，38 个 Demand 行中 12 个物料 `Prev != 0`（其中 `303030700113`、`303030700119` 缺席 Input，不参与计算）。因此：

- 参与计算的 28 个物料中，10 个 `Prev != 0` → 首周产生 10 个 `WriteOp`，其中：
  - `303030700115`：`50 + 0 + 300 = 350`（现值 300，旧≠新）；
  - `303030700112`：`37 + 0 + 400 = 437`（现值 400，旧≠新）；
  - 其余 8 个物料在 `F + 7` 周无 Input 记录，目标值 = `Prev`（如 129、100、250、50、533、530、2、1），现值 0，旧≠新；
- 其余 18 个参与物料 `Prev = 0` → 首周 `ZeroCell`；
- 其余周 218 个 `WriteOp`。

预期汇总（基线 B）：`changes = 228`（10 + 218）、`ZeroCell = 18`、冲突 0、`untouched = 10`。

**结论**：验收断言必须绑定基线文件。v1.11 上线按基线 A（交付副本）口径：220 写入 / 26 零跳过 / 0 冲突 / 10 未更新；直接跑源母本则是 228 / 18 / 0 / 10。同一公式在基线上「覆盖首周现值」的行为在基线 B 可见（115: 300→350，112: 400→437），是规则 3 的预期结果，不是回归。

> 附：若按口径确认点 A 的**字面** `W >= F + 14`，基线 A 会少掉 `2026-12-14` 列的 2 个 `WriteOp`（`303030700117/118` 各 100）及对应的 2 个 Input 记录，总数变为 218 写入 / 26 零跳过；本规格不采用该口径。

---

## 7. 边界情况清单（必须逐条有测试）

| 编号 | 情况 | 规定行为 |
|---|---|---|
| E1 | 锁模式表达 | 新增 `period_first_week`；不改 `derive_from_today` 语义；两者并存，默认配置切到新模式。 |
| E2 | 锁边界是否看 `today` | 新模式完全不看 `today`；传入任意 `today`（包括更晚日期 2027-01-11）边界仍为 `F`、`F-7`。 |
| E3 | 结构守卫 | `writable_from >= structural_boundary` 保留。`F = 2026-12-07`、边界 `2026-12-07` 通过；若 `F` 早于首个 Demand 字面量周则 `InvalidInputError`、零写入。 |
| E4 | `period` 缺失 | 新模式 `period is None` → `InvalidInputError`（与 `derive_from_today` 相同）。 |
| E5 | 配置日期非空 | 新模式配置了 `locked_through` 或 `writable_from` → `InvalidInputError`（不读配置日期）。 |
| E6 | 首周现值覆盖 | `CTB[F].Demand` 可被覆盖，即使现值非零；不得跳过、不得保留旧值。基线 B 的 115/112 必须测到 350/437。 |
| E7 | 首周 `Prev` 为空 | `F-7` 列单元格为空或公式缓存 `None` → `Prev = 0`；`F-7` 列不在 CTB → 同样按 0。 |
| E8 | 零值/清零 | `target=0, cur=0` → `ZeroCell`（`allow_zero_write=false`）；`target=0, cur!=0` → 必须 `WriteOp(0)`；`target!=0` → 总是 `WriteOp`。首周和其余周同规则。 |
| E9 | 显式 Input 0 | `I(m, F)` 或 `I(m, F+7)` 显式 0 与缺省同值，参与堆叠；`S >= F+14` 显式 0 是存在记录，产物按清零/零值规则处理。 |
| E10 | 物料缺席 | 不在 Input 的物料：首周与其后所有周都不写、不读其值、不产生冲突，只进 `untouched`；即使其可写区/首周有非零历史值也不动。 |
| E11 | Input 只有首周/次周记录 | 例如仅 `S = F+7`：只产生首周堆叠写；其余周不写（未给出的 (m, W) 不参与）。 |
| E12 | 每个参与物料都算首周 | 参与物料即使 `F`、`F+7` 均无记录，也计算 `target = Prev`；基线 A 下产 26 个 `ZeroCell`，不得跳过不记。 |
| E13 | `WEEK_OUT_OF_RANGE` | 其余周 `W = S-7` 不在 CTB 周列 → 记 `WEEK_OUT_OF_RANGE`，不写；首周 `F` 不在 CTB 周列 → 同样记 `WEEK_OUT_OF_RANGE` 且该物料堆叠不写。真实数据无溢出。 |
| E14 | 锁定区冲突 | 正常 `S=F`、`S=F+7` 不产生 `LOCKED_WEEK_TARGET`；锁定区保持只读，任何锁定区单元格输出与基线逐格相等。 |
| E15 | SP / Balance 行 | 不读不写；输出中这两类行与基线逐格相等（审计白名单也不包含它们）。 |
| E16 | 幂等 | 幂等键仍由「Input SHA256 + 源 CTB SHA256 + period + module」组成，不含 `base_path`、不含版本号。同一批再次运行默认 `REJECTED`；`force_rerun` 可重跑；`PARTIAL/FAILED` 可重试。v1.10 已 `SUCCESS` 的同一批，升级 v1.11 后需 `force_rerun=true` 才重算。 |
| E17 | 交付副本作基线 | 读 `base_path`（若存在），写新产物；源母本只读不变；审计比对 `base_path` 与新产物。 |
| E18 | 报告字段 | `RunReport.writable_from` 新模式 = `F`（`"2026-12-07"`），不再是 `2026-12-14`；`lock_mode = "period_first_week"`；`period`、`period_source`、`changes`、`zero_skipped_count`、`conflicts`、`untouched`、`base_path_used` 语义与字段名不变；adapter dict 的 `writable_from` 同步为 `F`。 |
| E19 | 首周与其余周不重复写 | `CTB[F]` 只由堆叠写一次；`Input[F]`、`Input[F+7]` 不产生 `F-7` 或 `F` 的前移写；`S >= F+14` 只写 `S-7`。 |
| E20 | 旧模式兼容 | `config_date_with_structural_guard` 与 `derive_from_today` 行为、测试、报告值不变；旧模式仍按 v1.10 前移，不做首周堆叠。 |

---

## 8. 幂等与报告字段（细化）

- 幂等键（不变）：`sha256(input_path)` + `sha256(ctb_path)` + `period` + `module`。`base_path` 不参与；v1.11 不修改键算法。
- 同一批 `SUCCESS` 后重复运行 → `REJECTED`，不写文件、保留旧产物；`force_rerun=True` 且提供 `force_reason` → 重新计算并输出新 run。
- `RunReport`：
  - `writable_from`: 新模式为 `F.isoformat()`（`2026-12-07`）；
  - `lock_mode`: `"period_first_week"`；
  - `period` / `period_source`: 不变；
  - `changes`: 每个 `WriteOp` 记录 `material_id, row, col, week_key, old_value, new_value, reason`；首周与其余周统一 `reason="roll_forward"`（不新增 reason 枚举，避免下游解析变化）；
  - `zero_cells` / `zero_skipped_count`: 包含首周 26 个零跳过；
  - `conflicts`: 真实数据预期 0 条；非法输入/越界按既有 kind；
  - `untouched`: 10 个缺席物料；
  - `base_path_used`: 实际读取的基线路径。
- WorkBuddy adapter（`interfaces/workbuddy_adapter.py`）：字段名不变；SUCCESS/PARTIAL 话术中 `writable_from` 将展示 `2026-12-07`，SKILL 文档需说明它表示「首周（可写起点）」，锁定截止为前一周 `2026-11-30`。

---

## 9. 受影响文件清单

### 9.1 必须修改（实现任务）

| 文件 | 变更点 |
|---|---|
| `core/models.py` | 模式注释更新；如实现需要，可在 `CtbModel` 增加只读辅助属性（非必须，优先不加字段）。 |
| `core/config_loader.py` | `_LOCK_MODES` 加入 `"period_first_week"`。 |
| `core/ctb_validator.py` | 模式枚举校验加入 `"period_first_week"`。 |
| `core/ctb_parser.py` | `_lock_dates` 增加 `period_first_week` 分支；`load_ctb` 结构守卫保持；周列 `is_locked` 已为 `monday < writable_from`，无需改动；必要时更新模块/函数 docstring。 |
| `modules/demand_roll_forward/algorithm.py` | `plan_roll_forward` 增加首周堆叠分支与 `S >= F+14` 前移分支；旧模式保持原逻辑。 |
| `config/config.yaml` | `lock_rule.mode: period_first_week`，两个日期设 `null`。 |
| `interfaces/workbuddy/skills/ctb-processor/SKILL.md` | 规则说明、`writable_from` 含义、验收数字更新。 |
| `README.md` | 规则、配置示例、写入/零跳过/冲突/未更新数字、测试数更新。 |
| `docs/BUSINESS_RULES.md` | 规则 1–5 中锁边界与前移语义改为 v1.11；首周堆叠新增说明。 |
| `docs/API_CONTRACTS.md` | §1.8 锁模式、§1.8.2 算法、§1.8.4 推导、验收计数口径更新为 v1.11（旧模式 legacy 说明保留）。 |

### 9.2 可能需要同步（文档/交付）

- `docs/USER_GUIDE.md`、`docs/TEST_REPORT.md`、`docs/E2E_REPORT.md`、`docs/ARCHITECTURE.md`、`docs/QUALITY_REPORT.md`（若含 v1.10 计数、模式图或示例输出，需随实现更新）；
- `interfaces/manual/config.yaml`（只有路径与 period，通常不改；确认启动说明不涉及锁模式）；
- 交付包 `ctb-processor-交付/ctb-processor-skill.zip`（实现与测试完成后重打包）；
- `CHANGELOG.md`（若有）。

### 9.3 测试文件

| 测试文件 | 影响 |
|---|---|
| `tests/test_config_loader.py` | `lock_rule` 期望值改为 `period_first_week`；新增 enum 接受与拒绝断言。 |
| `tests/test_parser.py` | 新增 `period_first_week` 派生（`locked_through=F-7`、`writable_from=F`、忽略 `today`、日期非空/period 缺失报错、结构守卫通过/失败）；更新 `derive_from_today` 保留测试。 |
| `tests/test_validator.py` | 模式枚举接受 `period_first_week`。 |
| `tests/test_algorithm.py` | 新增首周堆叠、覆盖、零/清零、缺席、越界、旧模式兼容测试；更新真实数据快照（基线 A/B 数字）。 |
| `tests/test_processor.py` | 更新 `period_and_today_flow_to_report`（`writable_from=2026-12-07`，`today` 变化不再移动边界）；更新全量成功计数与报告断言。 |
| `tests/test_periodic_run.py` | 交付副本基线下的写入/幂等/报告断言按 v1.11 更新。 |
| `tests/test_workbuddy_adapter.py` | `writable_from` 期望改为 `2026-12-07`，话术断言更新。 |
| `tests/test_skeleton.py` / `tests/test_e2e.py`（若有） | 端到端数字与报告字段更新。 |
| `qa/` 下用例（若存在） | 按实现任务补充首周堆叠与锁边界用例。 |

---

## 10. 需新增/修改的测试用例（可执行断言）

### 10.1 解析与配置

1. `test_lock_mode_period_first_week_derives_from_period`：`period="2026-12-07"` → `writable_from="2026-12-07"`、`locked_through="2026-11-30"`，`is_locked` 对 `2026-11-30` 为真、对 `2026-12-07` 为假。
2. `test_period_first_week_ignores_today`：同一输入分别传 `today="2026-12-07"` 与 `today="2027-01-11"`，边界与计划完全相同。
3. `test_period_first_week_requires_period`：`period=None` → `InvalidInputError`。
4. `test_period_first_week_rejects_configured_dates`：任一配置日期非空 → `InvalidInputError`。
5. `test_period_first_week_structural_guard`：真实 CTB 首周 `2026-12-07` 通过；构造首个 Demand 字面量在 `2026-12-14` 的表 + `F=2026-12-07` → `InvalidInputError` 且零写入。
6. `test_config_mode_period_first_week`：`load_config` 返回 `lock_mode == "period_first_week"`，未知模式仍拒绝。

### 10.2 算法（合成 fixture，手算断言）

7. `test_first_week_stack_formula`：`Prev=50`、`Input[F]=10`、`Input[F+7]=300`、`F` 现值 400 → 目标 `360`，`WriteOp(old=400, new=360)`。
8. `test_first_week_prev_empty_is_zero`：`F-7` 格为空/公式缓存 `None` → `Prev=0`，`target = 0 + I(F) + I(F+7)`。
9. `test_first_week_missing_prev_column_is_zero`：CTB 无 `F-7` 周列 → 按 0，不报越界。
10. `test_first_week_overwrites_nonzero_current`：即使当前值与目标不同（或相同），首周都产生 `WriteOp`；不得保留旧值。
11. `test_other_weeks_shift_from_f_plus_14`：`Input[F+14]=77` → 写入 `CTB[F+7]=77`；`Input[F+7]` 不再前移写 `CTB[F]`；`Input[F]` 不写 `CTB[F-7]` 且不产生 `LOCKED_WEEK_TARGET`。
12. `test_locked_weeks_untouched`：锁定区（含 `F-7`）非零历史值逐格不变，无写入、无冲突。
13. `test_first_week_zero_and_clear`：`Prev=0`、无 Input → `ZeroCell`；`Prev=0`、`Input[F]=0` 显式 → `ZeroCell`；`Prev=5`、无 Input、`F` 现值 0 → `WriteOp(5)`；`target=0`、`F` 现值 9 → `WriteOp(0)`。
14. `test_absent_material_untouched`：缺席物料首周/可写区有非零值 → 零写入、零冲突、进 `untouched`。
15. `test_material_with_only_f_plus_7_input`：`Input` 仅含 `(m, F+7)=20` → 首周写 `20`（`Prev=0`），其余周零写入。
16. `test_week_out_of_range_stack_and_shift`：`F` 不在 CTB 周列 → 记 `WEEK_OUT_OF_RANGE` 不写；`S=F+14` 但 `S-7` 不在 CTB 周列 → 记 `WEEK_OUT_OF_RANGE` 不写。
17. `test_old_modes_unchanged`：同一数据在 `derive_from_today`（`today=F+7`）下仍按 v1.10 前移，无首周堆叠；`config_date_with_structural_guard` 不变。
18. `test_sp_balance_untouched`：构造带 SP/Balance 行的表，输出中它们与基线逐格相等。

### 10.3 真实数据与端到端

19. `test_real_data_delivery_baseline_v1_11`（基线 A）：`changes=220`（首周 2 + 其余 218）、`zero_skipped_count=26`、冲突 0、`untouched=10`；`115` 首周 300、`112` 首周 400。
20. `test_real_data_source_baseline_v1_11`（基线 B）：`changes=228`（首周 10 + 其余 218）、`zero_skipped_count=18`、冲突 0、`untouched=10`；`115` 首周 350、`112` 首周 437。
21. `test_report_writable_from_and_lock_mode`：报告 `writable_from="2026-12-07"`、`lock_mode="period_first_week"`；adapter dict 同值。
22. `test_idempotency_v1_11`：同一批第二次运行 `REJECTED`；`force_rerun` 通过；`base_path` 变化不改变幂等键；`PARTIAL/FAILED` 可重试。
23. `test_audit_whitelist_only_demand_writable_cells`：审计只允许 `Demand` 行可写区单元格差异；锁定区、SP/Balance 差异为 0。
24. 测试命令：`/c/Users/Administrator/miniconda3/python.exe -m pytest tests -q`；全部通过后再跑 `bash qa/run-all.sh`（若存在）。

---

## 11. 验收对照

| 验收项 | 本规格位置 |
|---|---|
| 存在规格文件、公式化规则 | §3 |
| 真实数据算例：`F=2026-12-07`、11-30 列全空、303030700115 在 12-14 周合计 300、112 为 400 | §6.1、§6.2 |
| 锁模式如何表达 | §4.1（新增 `period_first_week`） |
| 锁边界是否还看 `today` | §4.2、E2（不看） |
| 结构守卫 `writable_from >= structural_boundary` | §3.6、E3（2026-12-07 通过） |
| 零值/清零 | §3.5、E8 |
| first week 列现值覆盖 | §3.2、E6、§6.2 |
| 物料缺席 | §3.4、E10 |
| `WEEK_OUT_OF_RANGE` | §3.6、§5、E13 |
| 幂等与 report 字段 | §8、E16、E18 |
| 受影响文件与测试清单 | §9、§10 |
| 没有改动代码文件 | 本任务只写本文件 |
