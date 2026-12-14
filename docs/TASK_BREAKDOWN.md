# CTB Processor — 任务分解（v1.10 定期更新）

> 版本：v1.10｜2026-12-14｜维护人：Product Architect｜执行：Project Dispatcher 组织
> 上位文档：`PROJECT_CHARTER.md`、`ARCHITECTURE.md`、`API_CONTRACTS.md`（v1.10）、`ACCEPTANCE_CRITERIA.md`（v1.1）
> 前置：一期已交付（HEAD `d1e93e1`，181 passed）。owner 裁决「先改核心，再开定时」（item 42）。

---

## 总览

| # | 任务 | 责任 | 依赖 | 阻塞交付 |
|---|---|---|---|---|
| T1 | 算法写入范围收窄（`scope=input_present_only`） | Business Application Coder | — | 是 |
| T2 | 锁边界按当日推导（`mode=derive_from_today`） | Backend Engineer | — | 是 |
| T3 | `processor.run` 增 `base_path` / `today` | Backend Engineer | T1、T2 | 是 |
| T4 | adapter 增 `base_path`/`today` + 两个新返回键 | Automation Engineer | T3 | 是 |
| T5 | `periodic_run` 接基线 + 交付副本配置化 | Automation Engineer | T3、T4 | 是 |
| T6 | 文档与验收同步、全量复跑、交审计 | PD | T1–T5 | 是 |

T1 与 T2 无依赖，可并行。T3 之后串行。

---

## T1 算法写入范围收窄

**改什么**：`modules/demand_roll_forward/algorithm.py`

- 循环从「每个物料 × 每个 CTB 周」改为「**只遍历 `week_sum` 中存在的 `(物料, 周)` 键**」。
- `RollForwardRules` 增 `scope: str = "input_present_only"`；`all_ctb_weeks` 保留为可配的旧行为（默认关闭）。
- 缺席物料规则（v1.9 整块跳过）不变。

**验收**（`ACCEPTANCE_CRITERIA.md` C2）：
- 全量输入下写入集合与 v1.9 逐条相同：218 条 `(物料,周,值)` 三元组集合相等。
- 5 周截断输入 → 未覆盖周零 `WriteOp`（旧实现会写 51 条清零，必须能测出）。
- 显式 `qty=0` 记录 + 现值非 0 → 产生清零 `WriteOp`；无记录 + 现值非 0 → 无 `WriteOp`。
- 真实样例计数更新为 写入 218 / 冲突 0 / 零值 0 / 未更新 10。

**风险**：v1.9 的 138/1938 断言会失败 —— **这是预期的**，同步改断言并在 PR 说明中写明"不是回归，是契约 v1.10 改口径"。

---

## T2 锁边界按当日推导

**改什么**：`core/ctb_parser.py`（`_lock_dates`）、`core/models.py`、`core/config_loader.py`、`core/ctb_validator.py`

- `LockBoundaryRule.mode` 增枚举值 `derive_from_today`；该模式下 `locked_through`/`writable_from` 必须为 `null`，否则 `INVALID_INPUT`。
- `_lock_dates(config, today=None)`：`writable_from = max(period + 7, today 所在周一)`，`locked_through = writable_from - 7`。`today=None` → `date.today()`。
- 结构守卫（`writable_from >= structural_boundary`）继续生效。
- 默认 mode 不变（`config_date_with_structural_guard`），一期行为与旧测试不受影响。

**验收**（C8）：等价性（period=2026-12-07/today=2026-12-14 → 2026-12-14，仍 218 写入）；时间前移（today=2027-01-11 → 2027-01-11，写入 203）；配置合法性两条；`today` 可注入。

---

## T3 `processor.run` 增 `base_path` / `today`

- `run(..., base_path=None, today=None)`：读基线用 `base_path`，写产物仍是新文件；`base_path` 指定但不存在 → `InvalidInputError`（**不静默回退**）。
- 幂等键与 A1 审计仍针对 `ctb_path`；A2/A3 比对 `base_path` 与产物。
- `today` 透传给 `_lock_dates`。

**验收**：累积不丢（两批连跑，第一批写入列在第二批产物中保持）；幂等键不受 base 影响；审计口径三条。

---

## T4 adapter 增字段

- `run_demand_roll_forward(..., base_path=None, today=None)`，原样透传。
- 返回增 `base_path_used`、`writable_from`（只增不减）。
- `status`/`message` 与 CLI 同源（`core/status_messages.py` 单一常量源，不得各自编造）。

**验收**：两新键存在且值正确；跨入口 status/message 相等断言仍绿。

---

## T5 `periodic_run` 接基线

- 新增 `resolve_base(output_root) -> Path | None`：交付副本存在则返回，否则 `None`。
- `main` 流程：`locate_inputs` → `resolve_base` → adapter（带 base/today）→ `deliver` → 一行 JSON。
- 交付副本路径改为读 `config.yaml` 的 `output.delivery_dir` / `output.delivery_name`（不硬编码中文路径）。
- `deliver` 仅 SUCCESS/PARTIAL 覆盖；其余状态交付副本字节不变。

**验收**：stdout 只有一行 JSON；目录零份/多份 → 退出码 3 且不落盘；交付副本只升不降。

---

## T6 收口

- 同步 `docs/`：`BUSINESS_RULES.md`（写入范围与锁边界语义）、`USER_GUIDE.md`（每周操作流程）、`TEST_REPORT.md`（新计数）、`E2E_REPORT.md`（定时模式 e2e）、`INSTALL.md`（任务计划程序配置）。
- `config.yaml` 与 `interfaces/manual/config.yaml` 补 `scope`、`output.delivery_*`；生产 `lock_rule.mode` 改 `derive_from_today`。
- 全量复跑（目标机需真 PyYAML），交 Code Auditor 按 `ACCEPTANCE_CRITERIA.md` v1.1 出结论。
- 完成后推 GitHub（`Aaron-YuchengZhu/ctb`），不发布 release，README 补定期更新章节。

---

## 交接约定

- PA 交：契约 v1.10（`API_CONTRACTS.md`）、验收 v1.1（`ACCEPTANCE_CRITERIA.md`）、架构 v1.10（`ARCHITECTURE.md`）、本文件。
- PD 回执：已接收 + 版本号 + READY/BLOCKED + 缺口 + 任务映射到具体 worker。
- 任何契约未覆盖的取舍 → 先问 PA，不猜默认值。
- 数字对不上（218/0/0/10）→ 先确认 `scope` 与 `lock_rule.mode` 是否按契约配置，再怀疑代码。
