# CTB Processor — 验收标准

> 版本：v1.3（2026-12-18，CTB v1.12 首周 = Input[F]+Input[F+7] 不再加前周现值 + 等值不写 + 要货人行纳入）｜维护人：Product Architect｜执行：Code Auditor 独立验收，PD 组织
> 规则：每条标准必须可被独立复跑验证。无证据不给 PASS。

---

## A. 全局门槛（不通过则整体不验收）

| # | 标准 | 验证方式 |
|---|---|---|
| A1 | 原始 CTB 文件字节级未变 | 运行前后 `sha256sum` 比对 |
| A2 | 非目标单元格未被修改 | 白名单外区域逐格比对输入/输出 |
| A3 | 公式单元格未被写入 | 构造含公式列的样例，运行后断言公式仍在 |
| A4 | 同一批 Input + 同一期次不能重复执行 | 连跑两次，第二次 exit=2 且不产生新输出 |
| A4b | **`A4` 仅对 SUCCESS 记录成立**：上次为 PARTIAL/FAILED 时允许重跑，第二次记 `retry_of` 指向首次 | 构造 PARTIAL 后连跑，断言 exit=1 而非 2，且 `retry_of` 链正确 |
| A5 | 部分冲突不影响正常物料 | 构造 1 个冲突物料 + N 个正常物料，断言正常物料已处理 |
| A6 | 无伪造测试结果 | 审查测试代码无 `skip` 掉核心断言、无硬编码 expected |
| A7 | 依赖版本锁定 | `requirements.txt` 全部 `==` |
| A8 | 两条路径共享同一 core 源码 | 代码审查：无复制粘贴的第二份算法实现 |

## B. Phase 0 — 项目初始化

- [ ] Git 仓库已建立，首次提交含目录骨架
- [ ] `README.md` 含安装、运行、目录说明
- [ ] `requirements.txt` 版本锁定，可 `pip install` 成功
- [ ] 三份管理文档存在且非空（CHARTER / CONSTRAINTS / PROGRESS）
- [ ] Python 版本确认（`python --version` 记录在 PROGRESS）

## C. Phase 1 — CTB Core

### C1 解析

> **v1.4 追加**：以下四条来自真实样例逆向发现的坑（见 `SAMPLE_ANALYSIS.md §10`），每条必须有独立测试，不得合并成一条"解析正常"。

- [ ] 能读出全部物料与 Demand 行，数量与样例表一致
- [ ] 周日期列解析正确，跨年周不串位
- [ ] 周表头兼容「首列字面量 datetime + 后续 `=前一周+7` 公式」两种形态（样例即此形态）
- [ ] **Demand 标签列动态推导**：用 CTB 9.28（标签列 24）与 CTB 12.3（标签列 29）两份样例分别解析，都能正确定位；**断言代码中不存在硬编码 24 或 29**
- [ ] **锁定边界**：Demand 行首个非公式非空周列被正确识别为边界，其左侧周全部标记为锁定
- [ ] **全公式物料块**（若出现）：解析出"全锁定"标记，**不得回退为"全可写"**
- [ ] **锁定边界守卫**（v1.6）：配置 `writable_from` 早于表结构 `max(first_literal)` → `INVALID_INPUT`，零落盘
- [ ] **8 个 first_literal=2026-10-12 的物料**：按配置边界处理，不按各自 first_literal 放宽（v1.6）
- [ ] **判断公式必须 `data_only=False`**：测试断言用 `data_only=True` 会得到错误的"无公式"结论（防止实现者踩坑）
- [ ] **字符串 `"0"`**（CTB 9.28 BQ–DA 36 格）：不被当数字 0 解析，产出 `INVALID_INPUT_ROW` 或等价显式冲突
- [ ] **SP 行公式缓存值**（CTB 12.3 AG15/AG51 `=120+370`）：`data_only=True` 读到缓存值；无缓存值时显式报错，不把公式字符串当数字
- [ ] **外部引用 sheet**：`要货计划统计.xlsx` 的 `未交数量统计`（XLOOKUP/VLOOKUP 指向 `[1]PO!`）不得作为数据源，指定加载时抛 `CTBParseError` 或显式警告并跳过
- [ ] 表头缺失/格式异常 → `INVALID_INPUT`，不崩溃
- [ ] Input 解析出物料/周/数量，非法行记 `INVALID_INPUT_ROW` 冲突而非崩溃
- [ ] Input 只取 `类型=要货` 行；`回复` 行单独取做对照；`差异` 行忽略
- [ ] **期次推导**（G-B）：不传 `--period` → 用 Input 日粒度网格首列日期所在周；传且一致 → 正常；传且不一致 → `INVALID_INPUT`（退出码 3，零落盘）
- [ ] `CtbParseConfig` 缺 `demand_marker`/`lock_rule` → 构造即 `TypeError`，不是运行到一半才报错
- [ ] **`derive_period()` 三条**（v1.5 G-C）：网格首列 → 正常；网格缺失 → 回退 `发布时间` 所在周；两者都缺 → `InvalidInputError`
- [ ] **`derive_period()` 不写文件**：调用前后输入文件 SHA256 相同
- [ ] `interfaces/` 下无任何期次推导代码（静态检查，只允许透传 `period`）

### C2 算法（v1.6 Q3 已解，v1.12 按 §1.8.2 / §1.8.6 实现）
- [ ] **规则一 首周取两周期要货 + 其余周前移**：`CTB[F].Demand = Input[F] + Input[F+7]`（v1.12：不再加前一周现值）；其余周 `目标值 = Σ Input[m] 在 [S, S+6] 的「要货」日值`（`S >= F+14`），`写入列 = S - 7 天`
- [ ] **与真实样例逐格一致**：以 CTB 12.3 + 要货计划回复 12.7 为 fixture（period=2026-12-07），按 §1.8.6 规则全格一致，v1.12 基线（当前交付副本）**0 写入 / 1964 零跳过 / 0 冲突 / 10 未更新**（v1.11 历史基线：交付副本 220/26/0/10、源母本 228/18/0/10）
- [ ] **v1.10 范围收窄（沿用）**：`plan_roll_forward` 只遍历 Input 中实际存在的 `(物料, 周)` 对
- [ ] 锁定区（v1.11 首周 F=2026-12-07 时 **< 2026-12-07**，即 <= 2026-11-30）**零写入**。**真实样例 `LOCKED_WEEK_TARGET` = 0**
- [ ] **v1.10 冲突只在「Input 明确给出与已发货历史矛盾的值」时产生**：构造一条 Input 记录，其前移目标落在锁定区且值 ≠ 现值 → 恰好 1 条 `LOCKED_WEEK_TARGET`
- [ ] **锁定区不变式**：锁定区所有格子在输出文件中的值，与输入文件逐格相同（独立测试，不依赖 conflicts 计数）
- [ ] `2026-11-30` 这一周（旧前移目标、v1.11 起属于锁定区）整周不写；其现值不再参与首周公式（v1.12）；异常 Input 在该周产生目标值时记 `LOCKED_WEEK_TARGET`
- [ ] **右边界**：Input 末周 2028-05-29 前移目标 2028-05-22 落在 CTB 周列范围内 → 正常写入，无 `WEEK_OUT_OF_RANGE`
- [ ] **规则二 锁定周**：目标为锁定周 → 产生 `LOCKED_WEEK_TARGET`，该物料该周不写入
- [ ] **规则三 缺失物料**（v1.9 强化）：Input 未覆盖的物料（实测 10 个），其所有周值在输出中与输入完全一致，且出现在 `untouched` 清单。**必须构造一个缺席物料、其可写区有非零历史值**，断言该物料整块逐格未变、不产生 `WriteOp`/`ZeroCell`/`Conflict`。只测真实样例的 10 个物料不够——它们可写区恰好全为 0，测不出"缺席即清零"这个 bug。
- [ ] **`LOCKED_WEEK_TARGET` 条数 = 0**（v1.10 修正 v1.9 的 138）：真实样例跑出非 0 说明「未覆盖周仍按 0 计」或「缺席物料仍在参与计算」。
- [ ] **规则四 异常**：四类异常各产生对应 `Conflict`，批处理继续
- [ ] 周聚合以**周一**为起点；跨年周（如 2027-12-27 覆盖 2028-01-02）按日归属，不按 ISO 周号
- [ ] 算法确定性：同输入两次调用结果完全相同
- [ ] `algorithm.py` 无文件 IO、无 openpyxl import（静态检查）
- [ ] **`plan_roll_forward()` 不再抛 `NotImplementedError`**（v1.6），返回真实 `RollForwardPlan`
- [ ] **零值跳过（v1.7，v1.12 计数更新）**：`target==0 且原值==0` 的格子不产生 `WriteOp`。真实样例全量输入下当前交付副本 **`zero_skipped_count == 1964`**（v1.11 历史：交付副本 26、源母本 18）
- [ ] **反例护栏（v1.10 三条，必须各一条 fixture）**：
  1. **未覆盖周不清零**：Input 只覆盖 5 周（真实样例截断），断言其余可写周**零 `WriteOp`**（v1.9 实现会写 51 条清零，此用例必须能测出该 bug）
  2. **显式归零仍生效**：Input 某物料某周显式填 `0`、CTB 该目标格现值非 0 → **必须产生 `WriteOp` 写 0**
  3. **没提到 ≠ 归零**：Input 某物料某周无记录、CTB 该目标格现值非 0 → **无 `WriteOp`**

### C3 写入
- [ ] 白名单外坐标写入 → 抛 `WriteNotAllowedError`（单元测试直接调）
- [ ] 公式单元格 → 抛 `FormulaWriteError`
- [ ] 只修改 Demand 行 × 周需求列
- [ ] 输出文件名含 `run_id`，落在 `output/processed/`
- [ ] **全公式物料块写入 → 零落盘**，并记 `LOCKED_WEEK_TARGET` 冲突；断言绝不生成 write_ops（v1.4）
- [ ] **字符串 `"0"` 写入守卫**：类型不是 `int` 时拒绝写并记冲突，不静默转换（v1.4）

### C4 审计
- [ ] 写后校验能发现人为注入的越界改动（构造一个改坏的输出，断言 `verify_output` 返回 False）
- [ ] 四份清单文件都生成且非空（无冲突时 conflicts 文件可为空但必须存在）
- [ ] 报告中 run_id 与日志、输出文件名一致
- [ ] **审计测试手工构造输出文件**，不调用 `apply_plan` 造测试数据（否则 writer bug 与 audit bug 互相掩盖）

### C5 幂等
- [ ] 幂等键包含 Input SHA256 + CTB SHA256 + 期次 + 模块名
- [ ] 改文件名不改内容 → 仍判定为重复
- [ ] 改内容 → 允许执行
- [ ] 状态文件原子写（中断不产生半截 JSON）
- [ ] 失败/部分成功可重跑且 `retry_of` 正确记录
- [ ] `--force-rerun` 无 `--reason` → 拒绝执行
- [ ] **期次先于幂等键**（v1.5 G-C）：`period=None` 时先推导再算键；推导失败不产生 state 记录

### C7 编排与期次（v1.5 G-C）
- [ ] `run(period=None)` → 推导成功，`RunRecord.period_source == "derived"`
- [ ] `run(period="<推导值>")` → `period_source == "cli"`，结果与不传时完全一致
- [ ] `run(period="<不同值>")` → `InvalidInputError`，**零落盘**（断言 output 目录无新文件、state 无新记录）
- [ ] CLI 与 adapter 对同一输入、同一 `period` 产出相同 `status`/`message`（同源验证）

### C8 定期更新（v1.10 新增，契约 §1.8.4 / §1.8.5 / §2.10）
- [ ] **锁边界按当日推导**：`lock_rule.mode=derive_from_today` 时 `writable_from = max(period+7, today 所在周一)`、`locked_through = writable_from - 7`；`today` 可注入（不注入时用 `date.today()`）
- [ ] **等价性**：period=2026-12-07、today=2026-12-14 → 推导 `writable_from=2026-12-14`，与旧配置一致，真实样例仍 218 写入
- [ ] **时间前移**：period=2026-12-07、today=2027-01-11 → `writable_from=2027-01-11`，写入从 218 降到 **203**（15 条被拦下，证明已发货周不会被覆盖）
- [ ] **配置合法性**：`mode=derive_from_today` 时 `locked_through`/`writable_from` 必须为 `null`，给了日期 → `INVALID_INPUT`；`mode` 不在两个枚举内 → 启动报错
- [ ] **交付副本作基线**：`base_path` 存在 → 读它；`base_path` 指定但不存在 → `INVALID_INPUT`（**不静默回退源母本**）
- [ ] **累积不丢**：连续跑两批（第二批 base=第一批交付副本），断言第一批写入的列在第二批产物中**保持**（v1.9 会丢失，必须能测出）
- [ ] **幂等键不受 base 影响**：`base_path` 不同但 `ctb_path` 相同时，幂等键相同（A4 保护仍生效）
- [ ] **审计口径**：A1 断言 `ctb_path`（源母本）字节不变；A2/A3 比对 `base_path` 与产物（不比对源母本，否则误报）
- [ ] **定时入口**：`periodic_run.main` stdout **只有一行 JSON**；目录里零份/多份 CTB 或要货回复 → 退出码 3 且不落盘
- [ ] **交付副本只升不降**：`deliver` 仅在 SUCCESS/PARTIAL 覆盖交付副本；REJECTED/INVALID_INPUT/FAILED 时交付副本**字节不变**
- [ ] **adapter 新字段**：`base_path_used`、`writable_from` 两个键存在且与本次实际使用值一致（字段只增不减）

### C9 v1.11 新规则（契约 §1.8.6）

> 注：本节为 v1.11 规则记录；首周公式与基线已被 v1.12 取代，见 C10。

- [ ] **默认锁模式**：`config.yaml` 默认 `lock_rule.mode: period_first_week`，两日期为 null
- [ ] **锁边界**：`writable_from = period`（首周 F）、`locked_through = F - 7`；注入不同 `today` 边界不变（忽略 today）
- [ ] **配置校验**：`period_first_week` 下 `period=None` → `InvalidInputError`；`locked_through`/`writable_from` 非 null → `InvalidInputError`；结构守卫 `writable_from < structural_boundary` → `InvalidInputError`
- [ ] **首周堆叠**：`CTB[F].Demand = CTB[F-7]现值（空=0） + Input[F] + Input[F+7]`；`Input[F]`、`Input[F+7]` 不再前移产生其他写入
- [ ] **其余周不变**：源周 `S >= F+14` 写入 `CTB[S-7]`；`Input[F]`、`Input[F+7]` 之外、`S < F+14` 的周不产生写入
- [ ] **锁定列不写**：`W < F` 的目标列零 `WriteOp`；异常 Input 映射到锁定周 → `LOCKED_WEEK_TARGET`
- [ ] **只写 Demand 行**：SP/Balance 行逐格不变
- [ ] **真实基线**：交付副本 220 / 26 / 0 / 10；源母本 228 / 18 / 0 / 10（period=2026-12-07）
- [ ] **旧模式兼容**：`derive_from_today` 与 `config_date_with_structural_guard` 行为不变（原有测试全绿）

### C10 v1.12 新规则（契约 §1.8.2 / §1.8.6）
- [ ] **首周公式**：`CTB[F].Demand = ΣInput[F] + ΣInput[F+7]`，不含 `CTB[F-7]` 现值；`S >= F+14` 仍写 `S-7`；仅写 Demand 行
- [ ] **等值不写**：`目标值 == 现值` 时跳过，不产生 `WriteOp`/`ZeroCell`，保留原格（含公式）
- [ ] **要货人行**：`input.person_header_keywords`（默认 `["要货人"]`）命中列有值的行算要货，忽略要货人身份，按 `(料号, 周)` 相加；`类型` 列条件对这些行不生效
- [ ] **真实基线**：当前交付副本 0 写入 / 1964 零跳过 / 0 冲突 / 10 未更新（period=2026-12-07）
- [ ] **旧规则兼容**：`plan_roll_forward` 签名不变；`InputParseConfig.person_header_keywords` 默认值存在

### C6 失败路径
- [ ] 输出路径不可写 → `FAILED`，不产生半成品正式输出
- [ ] 写后校验失败 → 输出被移入 `output/archive/failed_<run_id>/`
- [ ] 未预期异常 → 日志含堆栈，用户侧提示不含堆栈

## D. Phase 2 — BAT 独立运行

- [ ] 双击即可运行，无需命令行
- [ ] 无 WorkBuddy 环境下可用
- [ ] 路径含中文与空格可正常处理
- [ ] 缺 Python/缺依赖时给出中文可理解提示，而非 traceback
- [ ] 运行结束窗口停留（`pause`），用户能看到结果
- [ ] 退出码与 CLI 一致
- [ ] 干净环境（新机器按部署手册）可跑通

## E. Phase 3 — WorkBuddy + Skill

- [ ] Skill 不含任何需求计算逻辑（审查 SKILL.md 与 adapter）
- [ ] 大模型无法影响计算结果（adapter 直接返回 processor 结果，无中间加工）
- [ ] 失败时返回 `status=FAILED`，不谎报成功
- [ ] 能区分并正确转述：完全成功 / 部分成功 / 失败 / 幂等拒绝
- [ ] 调用失败有明确错误信息

## F. Phase 4 — 整体验收

- [ ] 两条路径各自独立跑通真实（脱敏）业务样例
- [ ] 所有安全测试（A1–A4、A4b）通过
- [ ] 输出文件可追溯（run_id 贯穿）
- [ ] 文档齐全：部署手册、用户操作手册、业务规则说明、测试报告
- [ ] 新增一个空模块骨架后，不影响已验收功能（扩展性验证）

## G. Code Auditor 报告格式

必须包含：
1. 范围（哪些模块、哪个版本/commit）
2. 环境（OS、Python、依赖版本）
3. 执行的命令与结果
4. 问题清单，分级 **P0（阻断）/ P1（严重）/ P2（一般）/ P3（建议）**
5. 每条问题：位置、现象、复现步骤、期望
6. 结论：**PASS / PASS WITH WARNINGS / FAIL**
7. 未覆盖项与原因

**P0 存在即 FAIL，不得以"总体可用"给 PASS。**

## H. 退回规则

- 审查不通过 → 报告退回 **对应执行官**（不是 PD 代改，不是 Auditor 代改）
- 修复后由 Auditor **复测**，只测问题项 + 回归相关项
- 集成阶段发现的跨模块问题 → PD 判定归属；契约歧义 → PA 裁决
