# CTB Processor

企业内部供应链 Excel 自动化处理工具。第一期功能：**Demand Roll Forward**（需求提前发货前移）。

## 项目用途

读取每周 CTB（需求）表与 Input（要货计划）表，按已定稿的业务规则计算每周需求，将结果写回 CTB 的一份**新副本**。原始业务表永不改动。第一期只实现 `demand_roll_forward` 一个业务模块。

契约版本：v1.12（2026-12-18，首周写法改为「Input 首周 + Input 次周」替换写入、不再加前一周现值；其余周仍前移一周；写入值未变则跳过以保住 Demand 行公式；Input 行按「类型=要货」或「要货人列有值」纳入（不看要货人是谁，同一料号相加）；v1.11 锁边界按新表首周锁死 `period_first_week`；v1.10 写入范围收窄为 Input 已覆盖的 (物料,周)；v1.9 Input 中完全缺席的物料整块跳过）。

## 三条运行路径（互相独立）

三条入口路径**互不 import**，只依赖同一份 `modules/` 公共入口与 `core/` 源码；可在不同机器分别部署，不共享运行环境。

- **路径 A — Windows BAT（人工双击）**：`interfaces/manual/run_ctb.bat`（Phase 2 实现）。检测 Python 与依赖 → 读 `manual/config.yaml` 参数 → 调用 `interfaces/cli.py` → 窗口停留显示结果。无 WorkBuddy 也能运行，离线可用。路径含中文/空格须可用（参数加引号）。
- **路径 B — WorkBuddy Skill**：`interfaces/workbuddy/`（Phase 3 实现）。Skill 只描述触发条件、参数收集、如何调用 `workbuddy_adapter.py`、如何转述结果；**禁止让大模型参与任何需求数量/日期/推移结果的计算**，adapter 只做参数转换与结果转述，零业务逻辑。
- **路径 C — 定期更新（目录模式）**：`interfaces/workbuddy/periodic_run.py`（v1.10）。每周由定时任务触发，不需要人给路径，见下节。

命令行调用形态（Phase 2 完成后可用）：

```bat
python -m interfaces.cli --ctb <CTB.xlsx> --input <Input.xlsx> [--period <YYYY-MM-DD>]
```

## 第三条路径 — 定期更新（目录模式）

每周由定时任务触发，不需要人给路径：把本期的 CTB 与要货计划回复放进同一个收件箱目录，脚本自己找。

```bat
python -m interfaces.workbuddy.periodic_run "F:\WorkSpace\XR项目部\CTB更新收件箱"
```

- 目录内文件名含 `ctb` 的 xlsx 与含「要货计划回复」的 xlsx 必须**各恰好一份**，含糊即 `INVALID_INPUT`（退出码 3），不猜测、不读内容。
- 一次只处理**这一批覆盖的周**：发来 1 周只更新 1 周，发来 10 周只更新 10 周，未给出的周一律不动（v1.10 之前会把未覆盖周当 0 清零，已修正）。
- 锁边界按**新表首周**固定（`mode: period_first_week`）：`writable_from = period`（首周），`locked_through = period - 7`；首周之前整周锁死，**不看运行当日**（`today` 参数不再影响边界）。
- 首周赋值（v1.12）：`CTB[首周].Demand = Input[首周] + Input[首周 + 7]`（不再加前一周现值），其余周（源周 `S >= 首周 + 14`）仍前移到 `S - 7`。写入前若新值等于该格现值则跳过（保住 Demand 行公式）；前一周及更早的锁定周一律不动。
- 按人需求（v1.12）：Input 中「类型=要货」的行，加上「要货人」列（`input.person_header_keywords`，默认 `要货人`）有值的行也算要货，不看要货人是谁，一律按 `(物料,周)` 汇总相加。
- 产物：本次结果写 `output/processed/`（按 run_id 留档，不删），成功或部分成功后**覆盖**固定交付副本 `output/交付副本/CTB_最新已更新.xlsx`；该副本存在时即作为下一批的读取基线（`base_path`），不存在则回退源母本。这样逐周累积到同一个 CTB，而不是每批从母本重算。
- 幂等键仍用**源母本**的 SHA256，不因交付副本被覆盖而失效；同一批重复触发会被拒绝（退出码 2），PARTIAL/FAILED 允许重跑并记 `retry_of`。
- 输出一行 JSON（`adapter_result` + `delivery_path`），供自动化按五状态转述；转述必须念出 `period` 与 `period_source`，PARTIAL 提示核对 `conflicts.csv`。

配置在 `config/config.yaml`：`excel.lock_rule.mode: period_first_week`（不写死两个日期，也不看 today）、`roll_forward.scope: input_present_only`、`output.delivery_dir` / `output.delivery_name`。

## 数据流向（一次运行）

```
原始表（只读）──► core.ctb_parser 解析 ──► modules/…/algorithm 纯计算
                                                   │
原始表（只读）◄── 写后审计逐格比对 ◄── core.ctb_writer 白名单写入
                                                   │
                                        output/processed/<name>_<run_id>.xlsx（新文件）
                                        output/reports/<run_id>/（变更/冲突/未更新/报告）
                                        runtime/state/idempotency.json（幂等记录）
```

要点：

- 输入文件**只读打开**，结果一律写到 `output/processed/`，文件名含期次或 run_id；原始文件字节级不变。
- 写入采用**白名单**：只允许写 `Demand 行 × 周需求数字列` 的交集，集合外坐标直接拒绝；公式单元格（`cell.data_type == 'f'`）即使在白名单内也拒绝写入。
- **只写 Demand 行，不写 SP 行与 Balance 行（SP/Balance 含派生公式，必须原样保留）。**
- 零值跳过：`target == 0` 且 `原值 == 0` 时跳过写入，但记入 `plan.zero_cells` 留证据；`target == 0` 但 `原值 != 0`（需清零）必须写。
- **物料整体缺席（Input 中一行都没有）整块跳过**：不产生 `WriteOp`/`ZeroCell`/`Conflict`，只进 `untouched_materials`。缺席表示"本次不涉及"，不是"需求归零"。
- 期次（period）以前置推导为准：`--period` 可选，显式给出且与 Input 推导值不一致 → `INVALID_INPUT`，退出码 3，零落盘。
- 幂等键 = `SHA256(Input) + SHA256(CTB) + 期次 + 模块名`；命中成功记录时拒绝重复执行（exit 2）。
- **禁止联网调用**，所有依赖离线可用。

## 实现者须知（踩坑红线）

- **判断"某格是不是公式"必须用 `data_only=False`**：`data_only=True` 读到的是公式缓存值，看起来像字面量，会得出"可写区无公式"的错误结论。判断"当前显示什么值"才用 `data_only=True`。
- Demand 标签列 = 第一个周日期列 − 1；CTB 9.x 为第 24 列、11.2/12.3 为第 29 列，**必须动态推导，禁止硬编码**。物料唯一键 = E 列 `GTK P/N`；每物料连续 3 行 `Demand/SP/Balance`。
- 锁定边界由 `lock_rule.mode` 决定（v1.11 默认 `period_first_week`：`writable_from = period`、`locked_through = period - 7`；旧模式 `derive_from_today` / `config_date_with_structural_guard` 保留），表结构只做启动期兜底守卫：`writable_from < max(各物料 first_literal)` → `INVALID_INPUT`。不得按物料各算边界（8 个定型 `N` 物料 first_literal 为 2026-10-12，按各自边界会覆盖已发货周）。
- 依赖分层：`interfaces/ → modules/ → core/ → stdlib + openpyxl + PyYAML`，禁止反向 import；`modules/*/algorithm.py` 必须是纯函数，不碰文件、不碰 openpyxl。

## 目录

```
core/            通用 CTB 能力（解析/校验/写入/审计/幂等，纯数据结构与 IO）
modules/         业务功能（demand_roll_forward：algorithm / processor / config.yaml）
interfaces/      运行入口适配（cli / workbuddy_adapter）
interfaces/workbuddy/  WorkBuddy Skill
interfaces/manual/     Windows BAT 与 manual/config.yaml
tests/           自动化测试（tests/fixtures/ 下为脱敏样例表）
config/          全局配置
runtime/state/   幂等状态 JSON
logs/            运行日志
output/          结果（processed / reports / archive）
docs/            纲领文档副本（只读来源，逐字复制）
```

原始业务表（只读）：`F:\WorkSpace\XR项目部\要货计划回复 12.7.xlsx\` 目录内。项目代码与所有输出都在 `F:\WorkSpace\XR项目部\ctb-processor\`，不向原始目录写入任何文件。

## 环境

Python 3.11+，依赖见 `requirements.txt`（全部精确版本锁定）。安装：`pip install -r requirements.txt`。本任务（Phase 0 P0-1）只建骨架，不安装依赖、不实现业务代码。

## 开发状态

**一期已交付（2026-12-11）。** Phase 0–4 全部完成：骨架、core 能力层、demand_roll_forward 模块、CLI/BAT/WorkBuddy 三条入口、双路径真实样例端到端、Code Auditor 两轮独立审计（均无 P0/P1）。

- 测试：`/c/Users/Administrator/miniconda3/python.exe -m pytest tests -q -p no:cacheprovider` 全绿（含 v1.11 新规则用例）
- 真实样例结果（v1.12，period=2026-12-07）：当前 CTB 已符合规则，重跑写 0 格（值相等跳过）/ 零值格 1964 / 冲突 0 / 未更新 10
- 文档：`docs/INSTALL.md`（安装运行）、`docs/USER_GUIDE.md`（操作）、`docs/BUSINESS_RULES.md`（业务规则）、`docs/TEST_REPORT.md`（测试报告）、`docs/E2E_REPORT.md`（端到端验收）
