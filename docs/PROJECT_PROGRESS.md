# CTB Processor — 项目进度

> 维护人：Project Dispatcher（执行进度）/ Product Architect（架构决策留痕）
> 每项变更必须留痕，不得删除历史条目。

---

## 当前状态

| 项 | 值 |
|---|---|
| 阶段 | **Phase 0 可启动**（P0-1 骨架任务无业务依赖）；核心算法 P1-5 仍 BLOCKED |
| 架构方案 | v1.3（真实样例逆向修订） |
| 契约 | v1.5（G-A/G-B/G-C 裁决） |
| 验收标准 | v1.0 |
| PD 任务分解 | **已完成**（P0-1 / P1-0~P1-8 / P2-1~P2-2 / P3-1~P3-2 / P4-1） |
| 阻塞项 | **仅 Q3（链式左移语义）** —— 已证伪 5 个候选规则，必须 owner 给一个物料的前后对照 |

## 阻塞项

> **v1.2 更新**：owner 已提供真实样例三件套，Q1/Q2/Q5/Q6/Q7/Q8 已由表结构直接读出并写入 `SAMPLE_ANALYSIS.md`。**只剩 Q3 阻塞核心算法。**

| # | 问题 | 需要谁 | 状态 |
|---|---|---|---|
| Q1 | 锁定周如何标识 | — | ✅ 已解：Demand 行首个非公式周列即边界，左侧为锁定周 |
| Q2 | Demand 行如何定位 | — | ✅ 已解：标签列 = 首个周列 - 1，值 `"Demand"`；物料键 = E 列 |
| **Q3** | **链式左移精确语义** | **Owner** | **🔴 未解（唯一阻塞）** |
| Q4 | 边界溢出落点 | Owner（措辞确认） | 🟡 高置信：边界周之后第一个可写周 |
| Q5 | 业务期次来源 | — | ✅ 已解：Input 日粒度网格首列所在周 |
| Q6 | Input 文件结构 | — | ✅ 已解：I 列物料 / AB 列类型 / AI–FH 日粒度 / 只取「要货」 |
| Q7 | 周日期格式 | — | ✅ 已解：datetime 周一，非 ISO 周号 |
| Q8 | 数量是否允许小数/负数 | — | ✅ 已确认：非负整数（3028 格全 int） |
| Q9 | force-rerun 授权方式 | Owner（未反对即按建议） | 🟡 `--force-rerun --reason` 必填 |
| Q10 | 脱敏样例包 | — | ✅ 已由真实样例替代；仍需 Q3 那一个物料的前后对照 |

## 时间线

### 2026-12-11
- Owner 下达 CTB Processor 项目纲领（`PROJECT_CHARTER.md`）。
- PA 产出：`DEVELOPMENT_CONSTRAINTS.md`、`ARCHITECTURE.md`、`API_CONTRACTS.md`、`ACCEPTANCE_CRITERIA.md`、`PROJECT_PROGRESS.md`、`README.md`（v1.0）。
- PA 标记 Q1–Q9 业务待确认项，未擅自推断。
- PA 移交 PD（`msg_0fe810e91a2e`）。
- **PD 回执：READY（有条件）**。Phase 0 可立即执行；Phase 1 中依赖 Q1–Q9 的分支 BLOCKED。PD 提出 R1–R6 六个缺口。
- **PA 裁决 R1/R2/R3/R5 并升版 v1.1**：
  - R1：`models.py` 上移到 `core/models.py`，消除 `core → modules` 反向依赖。
  - R2：补 `RunRecord`、`CtbParseConfig`、`InputParseConfig`、`RollForwardRules`、`DemandMarker` 定义。
  - R3：`allowed_cells` 统一为 `frozenset[(sheet,row,col)]` 三元组。
  - R5：`--period` 为权威值，与 Input 期次字段冲突时 `INVALID_INPUT`。
  - R6：`ARCHITECTURE.md` §6 补扩展性验证 5 步可复跑步骤。
  - R4：确认属实，需 owner 提供脱敏样例，已列入待决策。
- 下一步：向 owner 提交 Q1–Q9 + R4 样例请求；owner 答复后 PD 启动 P0-1。

- **Owner 提供真实样例三件套**（`F:\WorkSpace\XR项目部\要货计划回复 12.7.xlsx\`：Input `要货计划回复 12.7.xlsx`、中间件 `要货计划统计.xlsx`、CTB `Conant CTB Reveiw --20260828-Conant12.9.xlsx`）。
- **PA 完成只读逆向分析**（openpyxl，14 轮探查，未修改任何原文件），产出 `SAMPLE_ANALYSIS.md`：
  - 已解 Q1/Q2/Q5/Q6/Q7/Q8，全部有数据支撑（详见该文件 §1–§7）。
  - **Q3 已证伪 5 个候选规则**（新=旧、新=旧左移一周、新=Input要货周汇总、新=Input回复周汇总、新=旧+Input增量），命中率全部不可用；确认 CTB 是累积台账、Input 只是本次增量，但推导公式无法从两份样本反推。
  - 发现 3 个新风险：8 个物料 Demand 行全为公式（必须拒绝写）、`未交数量统计` 含外部工作簿引用（#REF!）、`CTB 9.28` 有 36 个字符串 `'0'` 脏数据。
- **PA 升版 v1.3**：`API_CONTRACTS.md` §1.8/§3 定稿（去掉全部"待 Qx 确认"占位，仅剩 `roll_forward.direction` 并规定抛 `NotImplementedError`）；`ARCHITECTURE.md` §2.1 补三条结构推断规则；`DEVELOPMENT_CONSTRAINTS.md` §9 重写；`PROJECT_PROGRESS.md` 更新阻塞表。
- 结论：**Phase 0（P0-1 骨架）可启动**，Phase 1 除 P1-5（算法）外均可启动。

- **PD 回执 v1.3 已核对**，提出两处契约缺口 G-A / G-B，PA 裁决并升版 **v1.4**：
  - **G-A**：`CtbParseConfig` 内嵌 `demand_marker: DemandMarker` + `lock_rule: LockBoundaryRule`，**两者均无 `None` 默认值**（缺参数在 dataclass 构造期即 `TypeError`）；同时删除 v1.3 加的 `demand_label` 字段，标签值只在 `DemandMarker.value` 一处定义。`load_ctb(path, config)` 两参签名不变。
  - **G-B**：`--period` 降为可选 —— 缺省取 Input 推导值；显式给出且不一致 → `INVALID_INPUT`（退出码 3，零落盘）；一致则正常。`RunRecord` 新增 `period_source`（`"cli"` / `"derived"`）。
  - PD 任务状态：**P1-2/P1-3/P1-4/P1-6/P1-7/P2-1 全部 READY**；P1-5 仍 BLOCKED（Q3）；P1-1b 仍 BLOCKED（Q9）。
  - 四条真实样例风险已分配到 P1-2/P1-3/P1-4 的验收条件；`ACCEPTANCE_CRITERIA.md` C1/C3/C4 已扩充（新增"标签列动态推导不得硬编码"与"SP 行公式缓存值"两条）。

- **PD 提出 G-C（G-B 引入的签名缺口），PA 裁决并升版 v1.5**：
  - `processor.run(period: str | None = None)` —— 期次推导下沉到 `core/ctb_parser.derive_period()`，**不放 interfaces，也不在 processor 内联**。
  - **无论 `period` 传不传，都必然推导一次**：`None` → `period_source="derived"`；一致 → `"cli"`；不一致 → `InvalidInputError`（exit 3，零落盘）。**没有"传了就跳过校验"的后门**。
  - `interfaces/cli.py` 与 `workbuddy_adapter.py` 签名同步为 `period: str | None = None`，只透传不推导。
  - `ARCHITECTURE.md` §3 数据流新增**第 0 步**（期次推导必须在幂等键计算之前，键包含期次）。
  - **P2-1 由"待 G-C"转 READY**。

- **owner 回答 Q3（item 8，2026-12-11），PA 用真实数据验证并升版 v1.6**：
  - owner 规则：本周数据（按周一聚合）写到**前一周**列，因为发货要提前；只取 `要货` 行；无数据 = 无需求；全程用物料编码匹配；只能改 Demand 行。
  - **验证结果**：可写区（> 2026-12-07）**2156 格命中、0 未命中 = 100.00%**；锁定区 282 命中 / 138 未命中（全部为"CTB 有历史值、Input 为 0"的已发货数据）。规则成立。
  - `plan_roll_forward()` 由"抛 `NotImplementedError`"改为按 §1.8.2 实现。**P1-5 由 BLOCKED 转 READY。**
  - **Q1 修正**：`LockBoundaryRule` 从纯结构推断（`first_literal`）改为**配置日期权威 + 表结构守卫**。原因：8 个物料（`303030700097/102/108/109`、`306000514753/754/758/759`）的 `first_literal` 是 `2026-10-12` 而非 `2026-12-07`，按物料各算会把已发货周判为可写。守卫用 `max(first_literal)` 兜底。
  - **Q11 自动消解**：上述 8 个物料在本次 Input 中无任何行，程序不会触及，无需 owner 裁决。
  - 新增待 owner 决策：**Q12 零值写入策略**、**Q13 项目目录**（`F:\WorkSpace\XR项目部\ctb-processor\`）。
  - `SAMPLE_ANALYSIS.md` §8 重写（Q3 已解）、§3 修正（Q1 守卫）、§9.1 新增、§10 新增两条踩坑记录。
  - `ACCEPTANCE_CRITERIA.md` C1/C2 按 v1.6 重写（含 2156 格零误差断言、138 个锁定冲突断言）。
- **owner 批准开工并定稿零值策略（item 8，2026-12-11）：契约 v1.7**
  - owner 原话：「开工，零值跳过」。
  - `allow_zero_write=false`：`target==0 且原值==0` 不写（2708 格），`target==0 但原值!=0` **必须写**（清零不得跳过）。可写区 2926 格 → 实际写 218 格。
  - 新增 `ZeroCell` 与 `RollForwardPlan.zero_cells`、`RunReport.zero_skipped_count`，保证审计仍能证明"算过且为 0"。
  - **Q13 定稿**：项目目录 `F:\WorkSpace\XR项目部\ctb-processor\`（owner："这个包作为他们的项目包"）。
  - **Q12/Q13 均已关闭，Q1–Q13 无待确认项。P1 全部 READY。**
  - 已发 PD 开工指令（msg_7a293981b12a），启动顺序 P0-1 → P1-0 → P1-1a/1b/2/3/4/5/6/7。
  - `ACCEPTANCE_CRITERIA.md` C2 新增零值三条（含 `target==0 原值!=0` 必须写的反例护栏）。
- **PD 回执 G-D/G-E/G-F，PA 裁决 → 契约 v1.8（2026-12-11）**
  - **G-D**：`LockBoundaryRule.mode` 统一为 `"config_date_with_structural_guard"`（核对清单原写 `"config_date"` 是残留笔误）。
  - **G-E**：锁定区冲突**只在 `目标值 != 现值` 时记**，不是"落在锁定区就记"。实测条数 = 138（非 420）。理由：告警语义是"本会覆盖已发货数据"，值相同时记了零信息量，420 条会淹掉真正危险的 138 条。新增独立不变式测试：锁定区输出值必须与输入逐格相同（不依赖 conflicts 计数）。
  - **G-F**：删掉契约中悬空的"见 DECISIONS_NEEDED Q11"引用；`allow_zero_write=False`（owner 选跳过，非写 0）。
  - **软依赖裁决**：编码期 P1-5 用 fixture 快照（JSON）真并行；**验收期必须走真实 `load_ctb`/`load_input`，不许读快照**。代价是 P1-5 最终验收排在 P1-2 之后，编码不排。
  - **并行 lane 批准**：Lane A（P1-0 → P1-5 → P1-7a）；Lane B（P1-1a → P1-2 → {P1-3, P1-4, P1-6}）。汇合 P1-8。**P1-7 拆分为 P1-7a（骨架 + roll_forward 业务值，Lane A，P1-5 前置）与 P1-7b（excel/input 段，Lane B，跟 P1-2）。**
- **P1-0 `core/models.py` 会签通过（2026-12-11，契约 v1.8 G-H）**
  - 15 个 dataclass 逐节对齐 §1.1–§1.9，无改名增删默认值；`ValidationResult` 不在范围内不纳入，判断正确。
  - **裁决 A**：`RunReport` 保持 `frozen=True`，契约 §1.7 裸 `@dataclass` 是与 §1 头矛盾的笔误，已改。注意 `frozen` 只冻结字段引用，`list` 内容仍可 append → 约定构建方在 `run()` 内部拼完再实例化，不暴露可变句柄。
  - **发现并修正契约笔误（G-I）**：`WeekColumn.week_key` 注释原写 `"2026-W03"`（v1.0 残留），与 Q7 定稿矛盾。已改为 **`week_key` = 该周周一日期，格式 `"YYYY-MM-DD"`**（如 `"2026-08-31"`）。全部 `week_key` 字段同格式。
  - **P1-7a 新增验收**：`LockBoundaryRule.mode` 是裸 `str`，无 dataclass 级校验 → 配置层必须显式校验 `mode == "config_date_with_structural_guard"`，不匹配直接 `INVALID_INPUT`。
  - Lane A / Lane B 全部放行。Lane A 顺序：P1-0 → P1-7a → P1-5。
- **P1-7/P1-5 并行关系修正（2026-12-11）**：PD 把 P1-7a/7b 合并为一个 worker（同一 `config.yaml`/`config_loader.py`，并行会互相覆盖），理由成立、批准。但**拆开"P1-5 等 P1-7"这条链**：算法入参是 `RollForwardRules` 对象，P1-5 测试直接手写该对象即可，不需要 `config_loader`。改为 P1-7 与 P1-5 真并行，都只依赖 P1-0；P1-7 完成后加集成断言——`config_loader` 加载出的 `RollForwardRules` 与 P1-5 手写值逐字段相等，钉死配置层与算法层对同一组业务值的理解。
- **P3-2 SKILL.md 会签通过（2026-12-11）**：按 §2.5 三条核对通过；另核对 adapter 源码，确认"不抛异常/不打印堆栈"（双 `except` 兜底）与 11 个返回键（10 个 `_REQUIRED_KEYS` + `errors`）均与实现一致。
  - 建议补一句：`period` 留空推导时，转述要把实际期次念出来（否则操作员不知该批算的哪一周）。
  - **安装步骤放 `docs/INSTALL.md`（Phase 4），不放 SKILL.md**；且必须标注"未经实机验证"——WorkBuddy Skill 安装路径从未验证，不得写成"安装后即可使用"。
  - **发现三处问题交 PD 处理**：① `docs/API_CONTRACTS.md` 是旧版（`week_key` 仍 `"2026-W03"`、`RunReport` 裸 `@dataclass`、缺 G-H 段），须用 master 单向覆盖；② **Phase 0 Git 仓库未建**（`git status` 报 not a repository），ACCEPTANCE B 第一条未过，且扩展性验证依赖 `git diff --stat core/`，须补建 + `.gitignore`；③ 项目根目录有 10 个测试残留目录（`pytest-cache-files-*`、`_pytest_*` 等），加 `.gitignore` 后清理，否则首次提交带入垃圾。

- **P4-1 端到端已完成（2026-12-11，PD 报告）**：真实样例两条路径。BAT 双击 PARTIAL exit 1，写 218 / 零跳过 2708 / 冲突 142 / 未更新 10，期次 2026-12-07 derived；adapter 连跑两次均 PARTIAL 且第二次 `retry_of` 正确。A1/A2/A3 全 PASS（A2 做了三次对照：真实数据这轮 218 条 `old==new` 全等故单看不成立，另补"夹具 +5 格 +777"验证落点精确、白名单外 0 格）。A4 见下条裁决。
- **A4 口径裁决（PA，2026-12-11）**：PD 提"PARTIAL 连跑是 exit 1 不是 exit 2，是否改契约"。**维持现实现，改验收表述**。理由：owner 纲领第 126 行明写"对于失败、部分成功和人工处理后的重新执行，必须设计明确的恢复和重试机制"——PARTIAL 堵死重跑等于让人无法补救；且 PARTIAL 意味着有冲突物料没处理，重跑是正当补救。故 A4 限定为"**存在 SUCCESS 记录时**第二次 exit=2"，新增 **A4b** 覆盖 PARTIAL/FAILED 可重跑且 `retry_of` 链正确。契约不改。
- **缺失物料语义裁决（PA，2026-12-11，契约 v1.9）**：PD 发现"Input 完全缺席的物料，若可写区有非零历史值会被清零"，并认为这是需 owner 定的业务决策。**PA 判定这不是待定问题——`PROJECT_CHARTER.md` 规则三已明写"原有需求全部保持不变，不清零、不调整"**，是 owner 下达的纲领。这是实现缺陷（`plan_roll_forward()` 循环范围写成全部 `ctb_materials`），不是契约缺口。
  - 修复：循环范围改 `ctb.materials & input_materials`；缺席物料只进 `untouched_materials`，不产 `WriteOp`/`ZeroCell`/`Conflict`。
  - 新增 §1.8.2.1 明确区分"物料缺席"（整块跳过）与"某周无值"（按 0 计）。
  - 连带：`LOCKED_WEEK_TARGET` 应从 142 回到 138（4 条差额正是两个缺席物料 303030700113/119 在锁定周的历史值）。
  - 已实测确认真实数据里 10 个缺席物料可写区历史值全为 0，故本次未触发；**但这只是数据巧合，测试必须构造非零情形**（ACCEPTANCE C2 已加）。

---

## 变更记录

| 日期 | 变更 | 人 | 批准 |
|---|---|---|---|
| 2026-12-11 | 架构/契约/验收 v1.0 初版 | PA | 待 owner |
| 2026-12-11 | v1.1：`models.py` 上移 `core/`、补 4 个类型定义、白名单改三元组、`--period` 权威化、补扩展性验证步骤 | PA | 待 owner |
| 2026-12-11 | v1.3：依据真实样例定稿 Q1/Q2/Q5/Q6/Q7/Q8；新增 `SAMPLE_ANALYSIS.md`；Q3 标为唯一阻塞项 | PA | 待 owner |
| 2026-12-11 | v1.4：G-A `CtbParseConfig` 内嵌 `demand_marker`/`lock_rule`（无 None 默认）；G-B `--period` 降为可选 + `period_source` | PA | 待 owner |
| 2026-12-11 | v1.5：G-C `processor.run(period=None)`；期次推导下沉 `core.derive_period()`；数据流加第 0 步 | PA | 待 owner |
| 2026-12-11 | v1.6：Q3 已解（逐周前移，可写区 2156 格 100% 验证）；Q1 改配置权威 + 结构守卫；P1-5 解锁 | PA | 待 owner |
| 2026-12-11 | v1.9：缺失物料整块跳过（charter 规则三）；区分"物料缺席"与"某周无值"；`LOCKED_WEEK_TARGET` 应为 138；A4 限定 SUCCESS、新增 A4b | PA | 待 owner |
| 2026-12-17 | v1.11：新增锁模式 `period_first_week`（首周 F = period 起可写，F-7 及更早锁死，忽略 today）；首周列堆叠；真实基线 220/26/0/10、源母本 228/18/0/10 | PA | owner |
| 2026-12-18 | v1.12：首周 = Input[F]+Input[F+7]（不再加前周现值）；等值不写（保公式）；要货人列有值即算要货、忽略要货人按料号相加；真实基线 0/1964/0/10 | PA | owner |

> 注：`PROJECT_CHARTER.md` 为 owner 纲领原文固化，其中目录树写作 `modules/.../models.py`。**以 `ARCHITECTURE.md` v1.1 为准**（`core/models.py`），纲领正文不改。
