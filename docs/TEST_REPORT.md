# CTB Processor — 测试报告

> 一期交付。代码版本 `842cefd`（本地 Git 仓库，9 次提交）。
> 2026-12-11 ｜ 契约版本 v1.9

## 1. 结论

| 项 | 结果 |
|---|---|
| 自动化测试 | **178 passed, 0 failed, 0 skipped** in 34.01s |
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

## 3. 用例分布（178）

| 文件 | 用例 | 覆盖 |
|---|---|---|
| `tests/test_parser.py` | 22 | C1：期次推导三条、表头契约、标签列动态推导（24/29）、字符串 `"0"` 拒绝、SP 缓存值、外部引用 sheet 拒绝、结构守卫、全公式物料不回退 |
| `tests/test_validator.py` | 20 | 结构校验、fail-fast、期次一致性、白名单前置校验 |
| `tests/test_cli.py` | 18 | 五状态退出码 0/1/2/3/4、参数校验、无堆栈输出、默认路径 |
| `tests/test_algorithm.py` | 18 | C2：逐周前移、2156 格逐格、138 条锁定冲突、零值三条、右边界、缺席物料整块跳过、纯函数静态检查 |
| `tests/test_config_loader.py` | 16 | 全键加载、缺键/类型错拒绝、mode 硬门、与算法层 `RollForwardRules` 逐字段相等 |
| `tests/test_idempotency.py` | 15 | C5：SHA256 键、改名同键、原子写、SUCCESS 命中、retry_of、无半成品 |
| `tests/test_workbuddy_adapter.py` | 14 | 11 返回键、五状态话术同源（`is` 断言）、不抛异常不打印、state 路径与 CLI 同一文件 |
| `tests/test_force_rerun.py` | 12 | Q9：无 `--reason` 拒绝、`forced`/`retry_of` 记录 |
| `tests/test_processor.py` | 11 | 十步数据流、五状态、任一 SUCCESS 幂等、A4b PARTIAL 可重跑链、force、输出不可写、无堆栈报告 |
| `tests/test_audit.py` | 9 | C4：值与类型双比对、公式换同值字面量可检出、ArrayFormula、四文件报告 |
| `tests/test_writer.py` | 8 | C3：白名单越界整批拒绝、公式格拒写、写后回读、src 字节不变 |
| `tests/test_models.py` | 6 | P1-0 结构契约：字段逐字、frozen 仅 `CtbModel`、无方法 |
| `tests/test_skeleton.py` | 5 | Phase 0：目录、精确版本、纲领文档、夹具 |
| `tests/test_manual_entry.py` | 4 | BAT 存在性、CRLF、路径引号、退出码透传 |

## 4. 真实样例端到端

样例：`Conant CTB Reveiw --20260828-Conant12.9.xlsx`（真实 CTB，`bb17145b…`）+ `要货计划回复 12.7.xlsx`（真实 Input，`00ff6593…`）。

| 路径 | 状态 | 退出码 | 写入 | 零值跳过 | 冲突 | 未更新 |
|---|---|---|---|---|---|---|
| BAT 双击 | PARTIAL | 1 | 218 | 1938 | 138 | 10 |
| adapter | PARTIAL | 1 | 218 | 1938 | 138 | 10 |

- 期次自动推导为 `2026-12-07`，`period_source: derived`。
- 两条路径共享同一 `core/`，state 写在同一个 `runtime/state/idempotency.json`（有专门测试钉死）。
- BAT/adapter 连跑第二次：PARTIAL 记 `retry_of` 指向上一轮；SUCCESS 场景第二次退出码 2、不产生新产物。

## 5. 全局安全门槛

三次对照的实验记录（含夹具人为改值那一轮）见 `E2E_REPORT.md` §4.1。

| 门槛 | 结论 | 证据 |
|---|---|---|
| A1 原始 CTB 字节不变 | PASS | 每次运行前后 `sha256sum` 完全一致 |
| A2 非目标单元格未改 | PASS | 三轮对照：真实数据 218 条 `old==new` 全等（差 0）；夹具原样差 0；夹具人为 +5 格 +777 → 产物差异恰好 5 格、全在 `changes.csv` 声明的目标列、白名单外 0 格 |
| A3 公式格未写入 | PASS | 19775 个公式格按 `ArrayFormula(text+ref)` 比对，0 变化 |
| A4 成功批次不重复执行 | PASS | 连跑第二次 SUCCESS → 退出码 2、`processed/` 始终 1 文件 |
| A4b PARTIAL/FAILED 可重跑 | PASS | `tests/test_processor.py::test_partial_then_rerun_allowed_a4b`：PARTIAL 连跑第二次仍 PARTIAL、新 run_id、`retry_of` 指向首次；真实样例 state 链 d5cd3f→dc637e→d77dea… 佐证 |
| A5 部分冲突不阻塞正常物料 | PASS | 真实样例 138 条冲突下仍写入 218 格 |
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

新建 `modules/_ext_probe/__init__.py`（纯 docstring 空模块）后复跑全量：`178 passed`，`git diff --stat core/` 为空（core 层零改动），验证完成后已删除该探针目录，工作区干净。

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
