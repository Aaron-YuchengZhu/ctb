# CTB Processor — 技术架构

> 版本：v1.12（v1.11 锁边界 `period_first_week`；v1.12 首周公式 = Input[F]+Input[F+7]、等值不写、要货人行纳入）｜维护人：Product Architect｜上位：`PROJECT_CHARTER.md`、`DEVELOPMENT_CONSTRAINTS.md`

---

## 1. 架构总览

```
┌──────────────────────┐         ┌──────────────────────┐
│  路径 A: WorkBuddy   │         │  路径 B: 人工 BAT    │
│  Skill → adapter     │         │  双击 → cli          │
└──────────┬───────────┘         └──────────┬───────────┘
           │                                │
           └───────────┬────────────────────┘
                       ▼
            ┌──────────────────────┐
            │  modules/demand_     │  业务规则层（纯计算）
            │  roll_forward/       │  algorithm.py = 无 IO
            │  processor/algorithm │
            └──────────┬───────────┘
                       ▼
            ┌──────────────────────┐
            │  core/               │  通用能力
            │  parser / validator  │
            │  writer / audit      │
            │  idempotency         │
            └──────────┬───────────┘
                       ▼
              stdlib + openpyxl + PyYAML
```

**关键设计决策**：两条入口路径互不 import。它们都只依赖 `modules/` 的公共入口函数。这样 BAT 路径可以在无 WorkBuddy 的机器上运行，Skill 路径也不需要知道 CLI 的存在。

## 2. 模块职责与边界

### 2.1 `core/` — 通用 CTB 能力（Backend Engineer 负责）

| 文件 | 职责 | 不做什么 |
|---|---|---|
| `models.py` | **全部共享数据结构**：`WeekColumn`、`MaterialBlock`、`CtbModel`、`InputRecord`、`WriteOp`、`Conflict`、`RollForwardPlan`、`RunReport`、`RunRecord`、`CtbParseConfig`、`InputParseConfig`、`RollForwardRules`、冲突枚举。**纯数据结构，无逻辑**。 | 不含任何业务规则、不 import openpyxl、不做 IO |
| `ctb_parser.py` | 打开 xlsx（只读）、定位表头行、解析周日期列 → `WeekColumn` 列表、定位物料行与 Demand 行 → `MaterialBlock`、解析 Input 文件为 `InputRecord` 列表、**`derive_period()` 推导业务期次（v1.5 G-C）** | 不做任何业务规则判断（需求怎么移是算法的事）；不做写入 |
| `ctb_validator.py` | 结构校验：表头可解析、周列连续、Demand 行标记存在、物料列存在；输出 `ValidationResult`（errors/warnings） | 不判断锁定周、不做冲突业务判定 |
| `ctb_writer.py` | 白名单写入：接收 `RollForwardPlan`，构建允许单元格集合 `frozenset[(sheet,row,col)]`，逐格写入，拒绝公式单元格，保存到新路径 | 不决定写什么值（值由算法给） |
| `ctb_audit.py` | 写后校验：重新打开输出文件，逐格比对非目标区域与输入一致；生成变更清单/冲突清单/未更新清单/运行报告 | 不修改任何文件 |
| `idempotency.py` | SHA256 计算、幂等键生成、state JSON 原子读写、运行状态机 | 不执行业务 |

> **v1.1 修订（PD 回执 R1）**：`models.py` 从 `modules/demand_roll_forward/` 上移到 `core/`。原设计让 `core/` 的函数签名引用 `modules/` 的 dataclass，形成 `core → modules` 反向 import，与本节"core 不得 import modules"冲突。数据结构是共享词汇表，放 `core/` 后依赖方向恢复单向：`modules → core`。

> **v1.3 修订（真实样例逆向，见 `SAMPLE_ANALYSIS.md`）；v1.6 修正第 3 条**：`ctb_parser.py` 的三条定位规则已用生产样例验证：
> 1. **周列表头**：CTB 第 2 行是表头（第 1 行全空）。首周列是字面量 `datetime`（周一），其后每列是 `=前一列+7` 公式。**不是 `YYYY-Www` 字符串**；解析须兼容两种形态，用 `data_only=True` 的缓存值读日期。
> 2. **Demand 行**：标签列 = `第一个周日期列 - 1`（CTB 9.x 是 24 列，11.2/12.3 是 29 列，**必须动态推导，禁止硬编码**），取值为 `"Demand"`；物料唯一键 = E 列 `GTK P/N`；每物料连续 3 行 `Demand/SP/Balance`。
> 3. **锁定边界（v1.6 修正；v1.11 默认模式更新）**：边界**以 `lock_rule.mode` 为唯一真值**，`config_date_with_structural_guard` 用配置日期（`locked_through` / `writable_from`），**v1.11 默认 `period_first_week` 由 `period` 推导** —— `writable_from = period`（首周 F）、`locked_through = F - 7`，忽略 `today`，且 F 必须是周一（否则 `INVALID_INPUT`）；`derive_from_today` 仍按 `max(period+7, today 所在周一)` 兼容保留。表结构只做启动期守卫。原 v1.3 的"第一个非公式非空周列即边界"**不能按物料各算**：实测 30 个物料 `first_literal = 2026-12-07`，但 8 个定型 `N` 的物料是 `2026-10-12`，按各自边界会把这些已发货的周判为可写。守卫规则：`structural_boundary = max(各物料 first_literal)`（实测 `2026-12-07`），若 `writable_from < structural_boundary` → `INVALID_INPUT` 拒绝执行；若更晚则允许（保守，少写不覆盖）。
> 4. **判断公式必须 `data_only=False`**：`data_only=True` 返回的是公式缓存值，看起来像字面量，会得出"可写区无公式"的错误结论。见 `SAMPLE_ANALYSIS.md §3` 踩坑记录。
>
> `ctb_parser.py` 必须**同时**返回 `week_columns`、`material_blocks`、每块的 `first_literal` 以及校验后的 `writable_from`；`ctb_validator.py` 据此校验，`algorithm.py` 据此判冲突。三者不得各自重新推导一遍。

### 2.2 `modules/demand_roll_forward/` — 第一期业务功能（Business Application Coder 负责）

| 文件 | 职责 |
|---|---|
| `algorithm.py` | **纯函数**：`plan_roll_forward(ctb_model, input_records, rules) -> RollForwardPlan`。输入数据结构，输出写入计划+冲突列表。不碰文件。 |
| `processor.py` | 编排：调用 core 解析 → 调 algorithm 出计划 → 调 core 写入 → 调 core 审计 → 返回报告 |
| `config.yaml` | 本模块的业务参数（见 `DEVELOPMENT_CONSTRAINTS.md` §8） |

> 本模块**不再有** `models.py`（v1.1 已上移到 `core/models.py`）。

### 2.3 `interfaces/` — 运行入口适配（Automation Engineer 负责）

> **v1.10 新增 `workbuddy/periodic_run.py`（定时模式入口）**：只做四件事 —— 目录里找 CTB 与要货回复（各恰好一份）、选基线（交付副本存在则用它）、调 adapter、成功后覆盖交付副本；输出一行 JSON 给调度方转述。**不含任何 Excel 解析或业务判断**，业务全在 core/modules。详见契约 §2.10。


| 文件 | 职责 |
|---|---|
| `cli.py` | 命令行：`python -m interfaces.cli --ctb <path> --input <path> [--period <p>] [--force-rerun --reason <r>]`。负责参数解析、调用 processor、按约定格式打印结果、设置退出码。**零业务逻辑**。 |
| `workbuddy_adapter.py` | 供 Skill 调用：`run_demand_roll_forward(ctb_path, input_path, period: str \| None = None) -> dict`（v1.5 G-B：period 可选）。把 processor 的报告转成 Skill 友好的 dict。**零业务逻辑**，不得让大模型参与数值计算。 |

### 2.4 `manual/run_ctb.bat`（Automation Engineer）

- 检测 Python、检查依赖、调用 `interfaces.cli`、`pause` 让窗口停留。
- 不内嵌业务参数；参数从 `manual/config.yaml` 读。
- 路径含中文/空格必须可用（引号包裹）。

### 2.5 `workbuddy/skills/ctb-processor/SKILL.md`（Integration & MCP Coder + PA 会签）

- 只描述：何时触发、需要收集哪些参数、如何调用 adapter、如何转述结果。
- **明确禁止**：让模型自行计算需求数量、日期、推移结果。
- 结果转述必须区分：完全成功 / 部分成功 / 失败 / 被幂等拒绝。

## 3. 数据流（一次运行）

```
0. processor: period 为空 → core.ctb_parser.derive_period() 推导；非空 → 仍推导一次做一致性比对
   └─ 不一致 → InvalidInputError，exit 3，零落盘（v1.5 G-C）
0b. processor(v1.10): base_path 非空 → 读 base_path 作 CTB 基线（定时模式=上一批交付副本）；
    lock_rule.mode=period_first_week（v1.11 默认）→ writable_from = period（首周 F）、
      locked_through = F - 7（含 F 的周可写，之前整周锁死；忽略 today）；
    兼容模式 derive_from_today → writable_from = max(period+7, today 所在周一)
1. idempotency: 计算 SHA256(input), SHA256(ctb), 组合期次 → 查 state
   （v1.10：SHA256 始终取 ctb_path 源母本，不取 base_path —— 否则每周键都变，A4 保护失效）
   ├─ 命中成功 → 拒绝，打印原输出路径，exit 2
   └─ 未命中/可重试 → 生成 run_id，继续
2. parser: 解析 CTB → CtbModel(weeks, materials, demand_rows)
3. parser: 解析 Input → [InputRecord(material, week, qty)]
4. validator: 结构校验 → 不通过则 fail-fast（exit 3），原始文件未被触碰
5. algorithm: plan_roll_forward(...) → RollForwardPlan(write_ops, conflicts, untouched)
   （v1.12：首周 F = ΣInput[F] + ΣInput[F+7]，不再加 F-7 现值；目标值 == 现值时跳过不写；
    Input 表头含「要货人」的列有值 → 该行计入要货，忽略要货人身份，按 (料号, 周) 相加）
6. writer: 白名单写入 → output/processed/<name>_<run_id>.xlsx
7. audit: 重开输出文件比对 → 不一致则 FAIL（exit 4），删除/隔离该输出
8. audit: 生成报告 → output/reports/<run_id>/{changes,conflicts,untouched,report}
9. idempotency: 原子写入运行记录（status=success|partial|failed）
10. 返回报告，按状态设退出码
```

> **v1.5 注**：第 0 步必须在第 1 步之前 —— 幂等键包含期次，期次没定就无法算键。期次推导只读输入文件，不写任何东西，因此失败时不会留下半成品。

## 4. 状态与退出码（统一约定）

| 状态 | 含义 | 退出码 | 是否产出正式输出文件 |
|---|---|---|---|
| `SUCCESS` | 全部物料处理成功 | 0 | 是 |
| `PARTIAL` | 有冲突但正常物料已处理 | 1 | 是（冲突单独列出） |
| `REJECTED` | 幂等命中，拒绝重复执行 | 2 | 否（指向已有输出） |
| `INVALID_INPUT` | 结构校验失败，未开始处理 | 3 | 否 |
| `FAILED` | 写后校验失败或未预期异常 | 4 | 输出被隔离到 `output/archive/failed_<run_id>/` |

BAT 与 CLI 与 Skill 三处必须对同一状态给出一致的用户表述。

> **v1.9 注（幂等只拦 SUCCESS）**：`REJECTED` 仅在**已有 SUCCESS 记录**时触发。上次为 `PARTIAL`/`FAILED` 时允许重跑，新记录 `retry_of` 指向首次运行。依据 `PROJECT_CHARTER.md` 第 126 行"对于失败、部分成功和人工处理后的重新执行，必须设计明确的恢复和重试机制"——PARTIAL 意味着还有冲突物料没处理，堵死重跑等于让人无法补救。见 ACCEPTANCE A4/A4b。

## 5. 幂等状态存储

`runtime/state/idempotency.json`：

```json
{
  "version": 1,
  "runs": [
    {
      "run_id": "20260119T143002_a1b2c3",
      "idempotency_key": "<sha256>",
      "input_sha256": "...",
      "ctb_sha256": "...",
      "period": "2026-12-07",
      "period_source": "derived",
      "module": "demand_roll_forward",
      "module_version": "1.0.0",
      "started_at": "2026-01-19T14:30:02+08:00",
      "finished_at": "...",
      "status": "success",
      "output_file": "output/processed/CTB_2026-12-07_20260119T143002_a1b2c3.xlsx",
      "report_dir": "output/reports/20260119T143002_a1b2c3/",
      "forced": false,
      "retry_of": null,
      "reason": null
    }
  ]
}
```

Phase 1 用 JSON 足够；若单文件超过 1 万条运行记录，再迁 SQLite（`ponytail:` 有意留的升级点，不是现在做）。

## 6. 可扩展性设计（为 Phase 4+ 预留，但现在不实现）

- 新业务模块 = `modules/<new_feature>/` + 实现同一组约定：`algorithm.py` / `processor.py` / `config.yaml`，`algorithm.py` 保持纯函数。共享数据结构一律加到 `core/models.py`，**不在模块内另建 models.py**（v1.1）。
- 模块注册：**不做插件系统**。`interfaces/cli.py` 用 `--feature` 参数做简单分支即可；等到真有第三个模块再抽象。
- `core/` 不感知任何具体业务模块（`core/models.py` 是共享词汇表，不算业务依赖）。
- 幂等记录按 `module` 字段隔离，不同模块互不影响。

### 扩展性验证步骤（R6，Phase 4 前执行，可复跑）

1. 新建 `modules/ping/`：`algorithm.py` 提供 `plan_ping(ctb, records, rules) -> RollForwardPlan`（返回空 write_ops + 一条 note）、`processor.py` 提供 `run(...)` 直接调用 core 走完十步、`config.yaml` 复制一份改 `module: ping`。
2. `interfaces/cli.py` 加 `--feature ping` 分支。
3. 跑：`python -m interfaces.cli --feature ping --ctb <样例> --input <样例> --period TEST`。
4. **判定"不影响"**：① `pytest tests/` 全绿，原有测试一条不改；② 原 `--feature demand_roll_forward`（默认）跑同一份样例，输出文件与扩展前**逐字节相同**；③ `core/` 下无任何文件被改动（`git diff --stat core/` 为空）。
5. 验证后删除 `modules/ping/`，不留半成品。

## 6.5 定期更新模式（v1.10）

每周一次的运行形态，与"手动单次"共用同一套 core，只是入口和基线不同：

| 环节 | 手动单次（一期） | 定期更新（v1.10） |
|---|---|---|
| 入口 | `interfaces.cli` / `run_ctb.bat` / Skill | `interfaces.workbuddy.periodic_run` |
| CTB 基线 | 源母本 | `output/交付副本/CTB_最新已更新.xlsx`（不存在则源母本） |
| 可写起点 | config 固定日期 | v1.11 默认 `period_first_week`：`period`（首周 F，锁定到 F-7，忽略 today）；兼容 `derive_from_today`：`max(period+7, 今天所在周一)` |
| 写入范围 | 全 CTB 周（v1.9） | 仅 Input 实际给出的 `(物料,周)` 对 |
| 交付 | 产物落在 `output/processed/` | 同左，另复制一份到交付副本供下周作基线 |
| 调度 | 人工 | Windows 任务计划程序（推荐）或 WorkBuddy 定时 |

**关键不变式**：源母本永远只读；产物永不删除；交付副本只在 SUCCESS/PARTIAL 时被覆盖。

## 7. 部署形态

| 路径 | 部署 | 依赖 |
|---|---|---|
| BAT | 整个目录拷到业务人员机器 + Python 3.11 + `pip install -r requirements.txt`（或随包带 `venv/`） | 离线可用 |
| Skill | WorkBuddy 所在机器，Skill 目录挂载，Python 环境同 BAT | 离线可用 |

两条路径**共享同一份 `core/` 与 `modules/` 源码**，不共享运行环境。

## 8. 架构风险（已知，需 owner 或后续阶段处理）

| 风险 | 影响 | 缓解 |
|---|---|---|
| 链式左移语义未完全确认（Q3/Q4） | 核心算法可能返工 | 先用样例表驱动，算法与 IO 分离便于重写 |
| CTB 表结构可能因部门而变 | parser 脆弱 | 表头解析全部配置化，不硬编码列号 |
| BAT 目标机器 Python 环境不可控 | 部署失败 | 优先随包带 venv，README 写清版本 |
| 大表（数百物料 × 数百周）性能 | 慢 | 白名单集合 + 只遍历目标区域；实测后再优化，不预先优化 |
