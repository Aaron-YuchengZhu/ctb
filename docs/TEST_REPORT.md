# CTB Processor — 测试报告

> 一期交付 + 契约 v1.10 定期更新改造 + 契约 v1.11 首周锁边界 + 契约 v1.12 首周公式/等值不写/要货人行。代码版本见 `git log -1`（本地仓库，已推 GitHub `Aaron-YuchengZhu/ctb`）。
> 2026-12-18 ｜ 契约版本 v1.12

## 1. 结论

| 项 | 结果 |
|---|---|
| 自动化测试 | v1.11 时点 232 passed；v1.12 新增 1 条要货人用例，共 **233 个用例**。本次会话沙箱内全量复跑：37 failed / 163 passed / 33 errors（失败与错误均为沙箱拒绝写临时目录的 `PermissionError`，非代码缺陷）；与 v1.12 规则直接相关的 46 条用例（`test_v1_11_rules.py` / `test_parser.py::test_load_input_person_column_counts_as_take` / `test_models.py` / `test_algorithm.py`）**46 passed**；交付机复跑命令见 §9 |
| 真实样例端到端（BAT / adapter 两条路径） | 通过 |
| 全局安全门槛 A1–A8 | 通过（A4 按 PA 裁决限定 SUCCESS） |
| Code Auditor 独立审计（Phase 1 / Phase 2-3） | PASS / PASS WITH WARNINGS，均无 P0、无 P1 |
| 扩展性验证（新增空模块骨架） | 通过：`git diff --stat core/` 为空，测试数不变 |
| 已知未覆盖 | 真实 WorkBuddy 运行时穿透、BAT 有头桌面双击人工实测 |

## 2. 环境

| 项 | 值 |
|---|---|
| OS | Windows（本地 F 盘工作区） |
| Python | 3.14.6 |
| pytest | 9.2.0 |
| openpyxl | 3.1.5 |
| PyYAML | 生产用 6.0.2；本机验证时用 ruamel.yaml 0.18.16 的 shim 顶替（见 §6） |

运行命令（`--basetemp` 必须固定，否则 F 盘撞名 OSError）：

```bat
set PYTHONPATH=.;C:\Users\<you>\miniconda3\Lib\site-packages;C:\...\yamlshim
python -m pytest tests\ -q --basetemp=C:\Users\<you>\AppData\Local\Temp\ctb_bt
```

## 3. 用例分布（233，v1.12）

| 文件 | 用例 | 覆盖 |
|---|---|---|
| `tests/test_parser.py` | 32 | C1：期次推导三条、表头契约、标签列动态推导（24/29）、字符串 `"0"` 拒绝、SP 缓存值、外部引用 sheet 拒绝、结构守卫、全公式物料不回退、C8：锁边界 derive 等价（today 前移 218→203）与 `lock_mode`/`writable_from` 具体值、v1.12 要货人列有值即算要货（`test_load_input_person_column_counts_as_take`） |
| `tests/test_validator.py` | 26 | 结构校验、fail-fast、期次一致性、白名单前置校验、锁参数静态校验（None-safe） |
| `tests/test_algorithm.py` | 22 | C2：逐周前移、写入范围收窄（只写 Input 已覆盖周）、218 格逐格、零值三条、右边界、缺席物料整块跳过、纯函数静态检查 |
| `tests/test_config_loader.py` | 21 | 全键加载（含 v1.10 `scope` / `delivery_*`、v1.11 默认 `period_first_week`）、缺键/类型错拒绝、lock mode 枚举、与算法层 `RollForwardRules` 逐字段相等 |
| `tests/test_cli.py` | 18 | 五状态退出码 0/1/2/3/4、参数校验、无堆栈输出、默认路径 |
| `tests/test_processor.py` | 17 | 十步数据流、五状态、任一 SUCCESS 幂等、A4b PARTIAL 可重跑链、force、输出不可写、无堆栈报告、C8：`base_path` 作读取基线 / 缺失即 INVALID_INPUT / 幂等键不受 base 影响 / today 透传 |
| `tests/test_workbuddy_adapter.py` | 16 | 13 返回键、五状态话术同源（`is` 断言）、不抛异常不打印、state 路径与 CLI 同一文件、v1.10 新键与参数透传 |
| `tests/test_idempotency.py` | 15 | C5：SHA256 键、改名同键、原子写、SUCCESS 命中、retry_of、无半成品 |
| `tests/test_force_rerun.py` | 12 | Q9：无 `--reason` 拒绝、`forced`/`retry_of` 记录 |
| `tests/test_audit.py` | 9 | C4：值与类型双比对、公式换同值字面量可检出、ArrayFormula、四文件报告 |
| `tests/test_writer.py` | 8 | C3：白名单越界整批拒绝、公式格拒写、写后回读、src 字节不变 |
| `tests/test_models.py` | 7 | P1-0 结构契约：字段逐字、frozen 仅 `CtbModel`、无方法、v1.10 新增字段默认值、`RollForwardRules` 无 `lock_mode` |
| `tests/test_periodic_run.py` | 5 | C8：目录内 CTB/Input 确定性定位（歧义拒绝）、交付副本作基线、仅成功/部分成功覆盖交付副本 |
| `tests/test_skeleton.py` | 5 | Phase 0：目录、精确版本、纲领文档、夹具 |
| `tests/test_manual_entry.py` | 4 | BAT 存在性、CRLF、路径引号、退出码透传 |
| `tests/test_v1_11_rules.py` | 16 | v1.12：锁边界 `period_first_week`（writable_from=F、locked_through=F-7、忽略 today、非周一拒绝、结构守卫保留）、首周公式（I(F)+I(F+7)，不含前周现值）、等值不写、后续周前移、锁定周不写、S>=F+14 越界与 F 缺列冲突、`all_ctb_weeks` 拒绝、真实夹具 0/1964/0/10 与首周值 |

## 4. 真实样例端到端（v1.10 历史数字；v1.12 当前见 §4.2）

样例：`Conant CTB Reveiw --20260828-Conant12.9.xlsx`（真实 CTB，`bb17145b…`）+ `要货计划回复 12.7.xlsx`（真实 Input，`00ff6593…`）。

| 路径 | 状态 | 退出码 | 写入 | 零值跳过 | 冲突 | 未更新 |
|---|---|---|---|---|---|---|
| BAT 双击 | SUCCESS | 0 | 218 | 0 | 0 | 10 |
| adapter | SUCCESS | 0 | 218 | 0 | 0 | 10 |

- 期次自动推导为 `2026-12-07`，`period_source: derived`。
- 上表是契约 v1.10 的历史数字（`scope: input_present_only` 后只写 Input 已覆盖的周，原先的 138 条锁定冲突与 1938 格零值跳过都是"未覆盖周按 0"的副作用，v1.10 不再产生）。v1.9 的旧数字见 `E2E_REPORT.md` §5；v1.11 当前数字见 §4.2。

### 4.1 契约 v1.10：锁边界按当日推导（历史：v1.10 口径，C8「时间前移」真实证据）

（历史）v1.10 当时生产配置切 `lock_rule.mode: derive_from_today`（`locked_through`/`writable_from` 均为 `null`）。同一批真实数据、同一期次 `2026-12-07`，只改注入的 `today`：

| today | writable_from | 写入 | 零值跳过 | 冲突 | 未更新 |
|---|---|---|---|---|---|
| 2026-12-14 | 2026-12-14 | 218 | 0 | 0 | 10 |
| 2027-01-11 | 2027-01-11 | **203** | 0 | 0 | 10 |
| 2027-02-08 | 2027-02-08 | **175** | 0 | 0 | 10 |

写入数随时间前移而下降，说明已发货周被自动划进锁定区——这正是 owner「已发货则不处理」那条硬要求在代码里的落地。`config_date_with_structural_guard` 模式下此表会是恒 218（today 被忽略），所以模式必须切。
- 两条路径共享同一 `core/`，state 写在同一个 `runtime/state/idempotency.json`（有专门测试钉死）。
- （历史 v1.10）两条路径都不传 `today`，`derive_from_today` 用运行当日（`date.today()`），所以 BAT 与定时入口天然按当天锁边界。**v1.11 起默认 `period_first_week` 忽略 today，见 §4.2。**
- v1.10 下零冲突，状态从 v1.9 的 PARTIAL 变为 SUCCESS（退出码 1 → 0）；重跑第二次退出码 2、不产生新产物（A4）。

### 4.2 契约 v1.12：首周锁边界 + 首周公式（当前默认）

`config/config.yaml` 默认 `lock_rule.mode: period_first_week`（`locked_through` / `writable_from` 均为 `null`）：`writable_from = period`（首周 F=2026-12-07）、`locked_through = F - 7 = 2026-11-30`，`today` 不移动边界；首周列 = `I(F) + I(F+7)`（v1.12 不再加前一周现值），源周 `S >= F + 14` 仍前移到 `S - 7`，只写 Demand 行；目标值 == 现值时跳过不写（v1.12）。§4 / §4.1 为 v1.10 `derive_from_today` 历史记录，仅作兼容模式参考。

v1.12 基线（period=2026-12-07，当前交付副本，与真实文件逐格一致）：

| 基线 | 写入 | 零值跳过 | 冲突 | 未更新 |
|---|---|---|---|---|
| 交付副本（本周定时基线） | 0 | 1964 | 0 | 10 |

- v1.11 历史基线：交付副本 220 / 26 / 0 / 10；源母本 228 / 18 / 0 / 10。
- 首周之前的周（≤ 2026-11-30）全部锁死、零写入；仅 Demand 行被写，SP / Balance 行未动。详细端到端记录见 `E2E_REPORT.md` §9。

## 5. 全局安全门槛

三次对照的实验记录（含夹具人为改值那一轮）见 `E2E_REPORT.md` §4.1。

| 门槛 | 结论 | 证据 |
|---|---|---|
| A1 原始 CTB 字节不变 | PASS | 每次运行前后 `sha256sum` 完全一致 |
| A2 非目标单元格未改 | PASS | 三轮对照（v1.10 时记录）：真实数据 218 条 `old==new` 全等（差 0）；夹具原样差 0；夹具人为 +5 格 +777 → 产物差异恰好 5 格、全在 `changes.csv` 声明的目标列、白名单外 0 格 |
| A3 公式格未写入 | PASS | 19775 个公式格按 `ArrayFormula(text+ref)` 比对，0 变化 |
| A4 成功批次不重复执行 | PASS | 连跑第二次 SUCCESS → 退出码 2、`processed/` 始终 1 文件 |
| A4b PARTIAL/FAILED 可重跑 | PASS | `tests/test_processor.py::test_partial_then_rerun_allowed_a4b`：PARTIAL 连跑第二次仍 PARTIAL、新 run_id、`retry_of` 指向首次；真实样例 state 链 d5cd3f→dc637e→d77dea… 佐证 |
| A5 部分冲突不阻塞正常物料 | PASS | `tests/test_processor.py::test_partial_conflict`：注入 1 个冲突物料后状态 PARTIAL，正常物料的写入格与无冲突基线逐格相同（夹具构造，不引用 v1.9 的 138 条口径） |
| A6 无伪造测试结果 | PASS | Auditor 逐条核对：无 skip 核心断言、无硬编码 expected；真实解析器路径单独存在（`test_acceptance_real_parser_2156_cells_exact`） |
| A7 依赖版本锁定 | PASS | `requirements.txt` 全部 `==` |
| A8 两条路径共享同一 core | PASS | adapter 只做 `asdict` 搬运，零业务逻辑；两者 import 同一 `processor.run` |

## 6. 已发现的缺陷与修复（测试驱动）

| # | 缺陷 | 影响 | 修复 |
|---|---|---|---|
| 1 | `_latest_sheet` 比较第一周而非最后一周 | 所有期次首周相同 → 恒取第一张，静默写入旧期次 CTB 9.21 | 改 `max(last week)`；新增 3 条测试 |
| 2 | `ctb_audit` 用 `==` 比 `cell.value`，ArrayFormula 无 `__eq__` | 干净文件被误判 FAILED（116 假 diff） | 新增 `_cell_equal`（ArrayFormula 比 text+ref），移除下游绕行 |
| 3 | 缺席物料被清零 | 历史需求静默丢失，无任何报告提示 | 循环范围改 `ctb_materials & input_materials`（契约 v1.9） |
| 4 | 五状态话术两份字面串 | 两入口措辞漂移 | 收敛为 `core/status_messages.py` 单一来源，测试断言对象同一性 |
| 5 | BAT 为 LF 换行 | cmd 解析崩溃 | 转 CRLF |
| 6 | `for /f` 带引号命令在中文/空格路径下取不到输出 | BAT 完全读不到配置 | 改重定向到临时 bat 再 `call` |
| 7 | adapter state 用相对路径 | 幂等失效，两入口记录互不可见 | 改绝对路径，测试断言与 CLI 同一文件 |

## 7. 扩展性验证（ACCEPTANCE F 节）

新建 `modules/_ext_probe/__init__.py`（纯 docstring 空模块）后复跑全量：v1.10 时记录 `215 passed`，`git diff --stat core/` 为空（core 层零改动），验证完成后已删除该探针目录，工作区干净。v1.11 时点全量 232 passed；v1.12 用例 **233**（本次会话沙箱内受临时目录权限限制未能全绿，见 §1）。

结论：新增一个业务模块骨架不需要碰 `core/`，扩展路径成立。

## 8. 未覆盖 / 已知限制

1. **真实 WorkBuddy 运行时穿透**：`SKILL.md` 的行为约束与 adapter 返回值已测，但平台侧安装装载流程未实机验证（`INSTALL.md` 已标注）。
2. **BAT 有头桌面双击**：自动化环境中运行的是 `cmd /c run_ctb.bat`，未做真人双击观察 `pause` 行为。
3. **PyYAML 真机路径**：生产依赖 `PyYAML==6.0.2` 已锁定，但本机验证环境无该包，用 ruamel shim 顶替跑通。交付前在目标机 `pip install -r requirements.txt` 后应复跑一次全量。
4. **只验证了单期 CTB**：多期次表结构一致性依赖 `_latest_sheet` 逻辑，未在多期并存的复杂表上做回归。

## 9. 复现方式

```bat
cd /d F:\WorkSpace\XR项目部\ctb-processor
python -m pytest tests\ -q --basetemp=%TEMP%\ctb_bt
```
