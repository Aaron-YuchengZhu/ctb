---
name: ctb-processor
description: 当用户要按最新「要货计划」更新 CTB 的周需求（Demand 首周取 Input 首周+次周、其余周前移）时使用本 Skill；负责收集路径、调用后台适配器并如实转述运行结果。
---

# CTB 周需求前移（ctb-processor）

本 Skill 只负责收集路径、调用后台适配器、转述结果。所有数字与结论均由适配器给出，使用者与模型都不参与任何数值处理。

## 何时触发

当用户要按最新「要货计划」更新 CTB 的周需求（v1.12：新表首周列 = 要货计划首周 + 次周，其余周 Demand 前移；首周之前整周锁死；要货人列有值的行也算要货，不看是谁、同料号相加）时，触发本 Skill。

## 需要收集的参数

向使用者收集以下信息：

1. **CTB 文件路径**：待更新的 CTB 文件位置。
2. **Input（要货计划）文件路径**：作为需求来源的要货计划文件位置。
3. **可选期次**：格式为 `YYYY-MM-DD`，可以留空；留空时由系统从 Input 推导，无需使用者提供。

只收集这两条路径与可留空的期次，其余信息一律不要向使用者索取，也不要自行补齐。

期次留空并不代表"期次不重要"：**转述结果时一律把返回值里实际的 `period` 念出来**，并说明它来自 `period_source`（`cli` = 使用者指定，`derived` = 由 Input 推导）。这样操作员能确认这一批算的是哪一周，不会和上一批混淆。

## 如何调用 adapter

唯一入口如下（照此调用，不要改写）：

```python
from interfaces.workbuddy_adapter import run_demand_roll_forward
result = run_demand_roll_forward(ctb_path, input_path, period=None)  # period 可省略/None → 自动推导
```

- `ctb_path` 与 `input_path` 就是收集到的两个文件路径；`period` 传使用者提供的期次，或留空（`None`）。
- **调用方只传路径、不清洗不改写**：拿到什么路径就原样传入，不要清洗、规范化或改写文件内容，也不要对路径本身做任何加工。
- 该调用不会抛异常、不会打印堆栈；无论成功还是失败，结果都在 `result` 字典中，直接读取即可。
- `result` 的可用字段：`status` / `run_id` / `period` / `period_source` / `output_path` / `report_dir` / `changes_count` / `zero_skipped_count` / `conflicts` / `message` / `errors` / `base_path_used` / `writable_from`。

## 如何转述结果

按 `result['status']` 分支转述；`message` 是唯一的结论话术，原样转述，不要自行改写结论：

- **`SUCCESS`**：直接转述 `message`，并报告输出文件 `output_path` 与报告目录 `report_dir`。
- **`PARTIAL`**：转述 `message`；必须提示查看 `conflicts`，或报告目录里的 conflicts.csv 中的冲突明细。不得说“全部完成”。
- **`REJECTED`**：转述 `message`（幂等拒绝），说明未生成新输出，不要重复执行。
- **`INVALID_INPUT`**：转述 `message`，并列出 `errors` 里的原因，提示使用者检查输入后重试。
- **`FAILED`**：转述 `message` 与 `errors`，明确说明未生成有效输出。

## 定时目录模式（自动化触发）

当由定时任务触发、且给出的是**输入目录**而非两个文件时，走本模式，不再向使用者索取路径：

- 唯一入口：`python -m interfaces.workbuddy.periodic_run <输入目录> [期次] [today]`（期次可省略，留空自动推导；v1.11 默认锁模式 `period_first_week` 下锁边界由期次首周决定、不看 today，today 仅为兼容旧模式保留）。
- 外壳在目录里确定性地各取一份 CTB（文件名含 `ctb`）与要货计划（文件名含「要货计划回复」）；两类必须各恰好一份，含糊即报 `INVALID_INPUT`，不猜测、不读文件内容。
- 外壳只调 adapter、不改任何返回字段；成功或部分成功后，把本次产物覆盖到固定交付副本 `output/交付副本/CTB_最新已更新.xlsx`，历史留档（按 run_id）保存在 `output/processed/` 不删；交付副本存在时即作为下一批基线，不存在则回退源母本。
- 定时触发同样按上面五状态分支转述；转述时**必须念出 `period`（含 `period_source`）**，让用户核对"这批数据落在哪一周"；`SUCCESS`/`PARTIAL` 还必须念出 `writable_from`（本次可写起点），`REJECTED`/`INVALID_INPUT`/`FAILED` 时该字段为空串，**不要念、也不要补**（这三种状态没有"本次可写起点"）；`PARTIAL` 必须提示核对 conflicts.csv；`REJECTED` 不重复执行。
- v1.12 规则要点（仅用于转述，不得由模型自行计算）：首周（= 期次）之前整周锁死；首周列 = 要货计划首周 + 要货计划次周（不再加前一周现值）；其余周仍前移一周；只改 Demand 行，SP/Balance 行不动；要货计划中「类型=要货」或「要货人列有值」的行都算要货（不看要货人是谁，同料号相加）；新值与现值相同则不写（保留原公式）。

## 硬禁止条款

以下条款为硬性约束，任何情况下都不得违反：

- 禁止让模型自行计算任何需求数量、日期、周次、推移结果；
- 禁止模型修改 adapter 返回的 `changes_count` / `conflicts` / `period` 等任何字段；
- 禁止在 adapter 之外另写 Excel 处理逻辑；
- 数字与结论只能来自 adapter 返回值。

## 失败即失败

若 `result['status'] != 'SUCCESS'` 时不得表述为成功。`PARTIAL` 也不是完全成功，必须如实说明存在冲突；`REJECTED`、`INVALID_INPUT`、`FAILED` 均表示本次未产出新的有效输出，不得含糊带过。
