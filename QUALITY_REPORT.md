# QUALITY_REPORT — CTB Processor v1.10 定期更新改造验收

- 审查人：Code Auditor（独立验收，只读，不改代码、不提交）
- 申请方：Project Dispatcher（首次 msg_7dc7382c583e；目标更新 msg_5073a5c2d5d3）
- 申请时间：2026-12-14
- 报告时间：2026-12-14 13:20 +0800
- **唯一冻结交付 HEAD：`004e707`**（最后一个含产品代码的提交）。其后仅有只改 `QUALITY_REPORT.md` / `README.md` 的文档提交（无 `.py`/`.yaml`/config 改动），并在最新一次上打 annotated tag **`v1.10`**；产品功能代码与 `004e707` 完全一致，本节 PASS 结论同时覆盖 `004e707` 与 tag `v1.10`（见 §11.1）。其前序确认目标依次为 `c7f22c2` → `05c28af` → `8215497` → `edca51e` → `3a9fa12` → `4a8540c`，漂移过程见 §0；最终对齐见 §11。
- **最终结论（冻结 HEAD `004e707`，同适用于 tag `v1.10`）：PASS**（无 P0/P1/P2；原 P2-1/P3-1/P3-2/P3-3 全部闭合）。`edca51e`、`3a9fa12`、`4a8540c`、`004e707` 功能代码完全相同，差异仅为文档与测试计数/断言。
- 历史结论（已被上方最终结论取代，仅存档）：按 `05c28af` 曾为 **PASS WITH WARNINGS**；P2/P3 修复后各候选 HEAD 均为 **PASS**。

---

## 0. 验收目标漂移说明（重要）

| 时间点 | HEAD | 说明 |
|---|---|---|
| 首次申请 | `c7f22c2` | T1–T6 主体，README v1.10/213 |
| 审查中 | `05c28af` | +9778204 增一条测试、README 213→214；无功能代码改动 |
| 最新申请指定 | `05c28af` | 申请方要求「以 05c28af 为准出具报告」 |
| 本报告成稿时（13:19 实测） | **`8215497`** | 13:15:42–43 又落 3 个提交，正好修复了我此前标记的 P2-1/P3-1 |

- `c7f22c2..05c28af`：仅 `README.md` 1 行 + `tests/test_processor.py` 增 `test_base_path_used_none_when_no_base`，与申请方描述一致。
- `05c28af..8215497`：12 文件 +191/−47，含 `config.yaml`、`core/config_loader.py`、`interfaces/workbuddy/periodic_run.py` 及配套测试/文档——即 P2-1/P3-1 的修复。
- 因申请方明确指定 `05c28af`，**正式结论以 `05c28af` 为准（PASS WITH WARNINGS）**；同时如实报告 `8215497` 已修复并复测通过，供申请方决定最终交付 HEAD。

---

## 1. 审查范围

按 `docs/ACCEPTANCE_CRITERIA.md`（v1.1，2026-12-14）逐条核对，重点 C8（v1.10 新增 12 条）及全局 A1–A8（尤其 A4 幂等、A6 无伪造测试）。覆盖 SOUL.md 的 10 个维度：需求覆盖、业务逻辑、代码结构、API/Schema 一致性、Excel 数据处理、异常处理与边界、文件读写与安全、依赖与环境、测试覆盖与实际执行、README/部署说明。

审查对象：仓库 `Aaron-YuchengZhu/ctb` 分支 master，基线一期 `d1e93e1`。本地路径 `F:/WorkSpace/XR项目部/ctb-processor`。只读：未修改任何源代码，未提交。

---

## 2. 测试环境

| 项 | 值 |
|---|---|
| OS | Windows（MSYS Bash，`ops_bash`，danger-full-access） |
| Python | `C:/Users/Administrator/.agents-anywhere/dsh-bridge-next/connector-venv/Scripts/python.exe` |
| PYTHONPATH | `.;C:/Users/Administrator/miniconda3/Lib/site-packages;C:/Users/Administrator/AppData/Local/Temp/yamlshim` |
| pytest | `-p no:cacheprovider`，`--basetemp` 隔离到 Temp |
| 独立校验脚本 | `C:/Users/Administrator/AppData/Local/Temp/ctb_accum_check.py`、`ctb_v110_realsample_check.py`（在 Temp，未写入被审仓库） |

> 必须按申请方给定的 PYTHONPATH 与 basetemp 运行；缺 yaml shim 或临时目录冲突会产生假报错。

---

## 3. 测试命令与结果

### 3.1 全量测试（申请方指定命令，原样执行）

```
cd 'F:/WorkSpace/XR项目部/ctb-processor'
PYTHONPATH=".;C:/Users/Administrator/miniconda3/Lib/site-packages;C:/Users/Administrator/AppData/Local/Temp/yamlshim" \
  C:/Users/Administrator/.agents-anywhere/dsh-bridge-next/connector-venv/Scripts/python.exe \
  -m pytest tests/ -q -p no:cacheprovider --basetemp='C:/Users/Administrator/AppData/Local/Temp/ctb_bt_audit_final'
```

- 结果：**214 passed in 39.12s**（exit 0）。另对 `8215497` 复跑：**214 passed in 25.30s**（exit 0，basetemp `ctb_bt_audit_8215497`）。
- 申请方声明基线 213；多出的 1 项为 `test_base_path_used_none_when_no_base`（commit 9778204），只增不减。

### 3.2 断言/用例只增不减（C8-12 / A6）

| 版本 | test 函数数 | assert 行数 |
|---|---|---|
| 基线 `d1e93e1` | 158 | 407 |
| `c7f22c2` | 185 | 486 |
| `05c28af` | 186 | 487 |
| `8215497` | 186 | 487 |

唯一被替换的基线用例 `test_no_defaults` → `test_only_v110_fields_have_defaults`：由「所有字段无默认值」改为「仅 7 个 v1.10 新字段有默认值，其余字段仍无默认值」——**更严格**的精确断言（契约 §4 允许 7 个带默认值的新字段）。断言只增不减，**无任何放松**。

### 3.3 独立运行校验（不依赖仓库自带测试）

| 校验 | 脚本 | 结果 |
|---|---|---|
| 真实样例 v1.10 数字 | `ctb_v110_realsample_check.py`（derive_from_today、today=2026-12-14、period=2026-12-07，真实 CTB/Input） | **SUCCESS / 218 changes / 0 conflicts / 0 zero-skip / 10 untouched / writable_from=2026-12-14 / lock_mode=derive_from_today**，与 README 一致（在 `8215497` 复测一致） |
| 累积不丢（C8-6） | `ctb_accum_check.py`：哨兵 -999 注入 cell(111,50)，批次1(base=None)写回 2330；批次2(base=批次1交付副本)目标保持 2330；对照(base=None)回退 -999 | **PASS**：base_path 生效时第一批写入被保留，证明 v1.9 回归已修复 |
| 218 格写入性质 | 对 `output/reports/20261214T090242_83313b/changes.csv` 逐行比对 old/new | 218 行全部 `old_value == new_value`（保值写），无数据篡改 |

---

## 4. C8 逐条验收证据（12 条）

| # | 条目 | 证据（命令 / 断言名 / 数字） | 结论 |
|---|---|---|---|
| 1 | 锁边界按当日推导 | `tests/test_parser.py:419–538`：`test_lock_dates_derive_requires_period`、`..._rejects_non_null_dates`、`..._derive_from_today_injectable`（2026-12-14→(12-07,12-14)；2027-01-11→(01-04,01-11)；周一推导、period+7 下限）、`..._rejects_unknown_mode`；`core/ctb_parser.py:172–200` 唯一 mode 分支，`writable_from=max(period+7, monday(today))` | PASS |
| 2 | 等价性 2026-12-14→218 | `test_load_ctb_derive_equality_today_218_writes`：`len(plan.write_ops)==218`；独立真实样例运行复现 218/0/0/10 | PASS |
| 3 | 时间前移 218→203 | `test_load_ctb_derive_time_advance_203_writes`：today=2027-01-11→203，且无写入落锁定周；`8215497` 的 `test_period_and_today_flow_to_report` 亦断言前移 | PASS |
| 4 | 配置合法性 | `test_lock_dates_derive_requires_period`/`_rejects_non_null_dates`（给日期→InvalidInputError）；`test_bad_mode_rejected_at_startup`（mode 非法→启动报错）；G3 结构守卫 `test_load_ctb_structural_guard_still_active` | PASS |
| 5 | 交付副本作基线 | `test_base_path_used_for_read_and_audit`、`test_base_path_missing_is_invalid_input`（缺失→INVALID_INPUT，不落盘不回退）、`test_base_path_used_none_when_no_base`；`processor.py:65–66,146–147` | PASS |
| 6 | 累积不丢 | 仓库无专门单测（缺口，见 P3-3）→ 独立双批次哨兵脚本验证：批次1 写 218、目标 -999→2330；批次2 base=交付副本→目标保持 2330；对照 base=None→回退 -999 | PASS（独立验证） |
| 7 | 幂等键不受 base 影响 | `test_idempotency_key_uses_ctb_path_not_base`：base 不同而 ctb 相同→第二次 REJECTED、同一 output_path；`processor.py:164–165` 用 `file_sha256(cpath)` | PASS |
| 8 | 审计口径 | `test_base_path_used_for_read_and_audit`：源母本 sha 不变；writer/audit 均对 read_path(=base)；`core/ctb_audit.verify_output`、`ctb_writer.apply_plan` 不动源 | PASS |
| 9 | 定时入口单行 JSON / 零或多份退出 3 不落盘 | `tests/test_periodic_run.py` 6 测通过：locate_inputs 歧义→ValueError→exit 3、main 单行 JSON + 透传 base/today | PASS |
| 10 | 交付副本只升不降 | `test_deliver_copies_only_success_and_partial`：REJECTED 不覆盖、SUCCESS 覆盖；`periodic_run.py` deliver | PASS |
| 11 | adapter 新字段 | `test_workbuddy_adapter.py:162–204`：13 键齐全、base_path_used/writable_from 与实际一致、失败态默认 None/""；三参数透传 | PASS |
| 12 | 全局 A1–A8 不受影响 | 214 passed；断言 407→487 只增；无断言放松；幂等(A4)、无伪造测试(A6)保持 | PASS |

全局 A1（源字节不变）、A2/A3（逐格比对）、A4（幂等）、A6（无伪造测试）均通过，无回归。

---

## 5. 问题清单与风险等级（以申请目标 `05c28af` 为准）

### P2-1 — `05c28af` 的 `periodic_run.py` 硬编码交付副本路径，未走配置

- 事实：`c7f22c2`/`05c28af` 中 `interfaces/workbuddy/periodic_run.py` 定义 `_DELIVERY_NAME = "CTB_最新已更新.xlsx"`，`resolve_base`/`main` 写死 `Path(output_root)/"交付副本"/_DELIVERY_NAME`；同版 `config/config.yaml` **无** `output.delivery_dir`、`output.delivery_name`、`roll_forward.scope` 三键。
- 违反：`docs/BUSINESS_RULES.md:115`「副本路径由 config.yaml 的 output.delivery_dir / output.delivery_name 决定，不写死在代码里」；`docs/API_CONTRACTS.md §7` 要求三键齐备。
- 影响：改配置无法改变交付副本位置；默认路径虽与契约一致、功能可用，但不满足 config-driven 要求。
- 状态：**在 `05c28af` 未修复**；在 `8215497` 已由 `1381252` 修复（交付规格改为读 config）并复测通过。

### P3-1 — `05c28af` 的落地配置仍为固定日期模式

- 事实：`05c28af:config/config.yaml` 为 `mode: config_date_with_structural_guard` + 写死 `2026-12-07`/`2026-12-14`；README 却以 v1.10「定期更新」及 derive_from_today 的 218/0/0/10 为交付口径。
- 依据：`docs/BUSINESS_RULES.md:35–37`「定期更新必须用 derive_from_today」；契约 §1.8.4 说明 config_date 是一期兼容默认，定期入口须切 derive_from_today。按默认配置直接跑定时入口，锁边界不随之前移，正是 v1.10 要消灭的缺陷。
- 影响：默认配置未启用本轮核心效果（需使用者手工切换）。
- 状态：**在 `05c28af` 未修复**；在 `8215497` 已由 `1381252` 切为 `derive_from_today` + null 日期并复测通过。

### P3-2 — 验收目标在审查期间漂移，需冻结 HEAD 做最终签核

- 事实：申请 HEAD 先由 `c7f22c2`→`05c28af`（纯增量测试，无功能改动），本报告成稿时 HEAD 又前移到 `8215497`（含 P2-1/P3-1 的修复提交）。
- 影响：`05c28af` 与 `8215497` 在配置/接线层结论不同，必须明确最终交付 HEAD 才能签核。
- 建议：PD 明确哪个 HEAD 是交付版本；若为 `8215497`，本报告证据支持提升为 PASS。

### P3-3 — C8-6「累积不丢」仓库无专门回归测试（非阻塞）

- 靠独立脚本验证通过。建议补一条仓库内双批次回归测试，防止未来退化。本轮不阻塞验收。

### 验证说明（非缺陷）

- 磁盘上的旧报告 artifact（1938/2708 零跳过、138/142 冲突）为 v1.9 期旧产物，与 README 的 v1.10 数字不符；用当前 v1.10 配置独立重跑精确复现 218/0/0/10，README 口径属实，非掩盖。
- 213 vs 214：新增 1 条测试，只增不减，非缺陷。
- 218 格写入全部 `old==new`（保值写），非数据篡改。

---

## 6. 修复验证汇总

| 问题 | `05c28af` 状态 | `8215497` 状态 | 复测证据 |
|---|---|---|---|
| P2-1 硬编码交付路径 | 未修复 | commit 1381252 已修复（config 驱动交付规格 + scope 键 + loader 校验） | 214 passed；独立样例 218/0/0/10 PASS |
| P3-1 配置未切 derive | 未修复 | commit 1381252 已切 derive_from_today + null 日期 | 214 passed；writable_from=2026-12-14、lock_mode=derive_from_today |
| P3-2 目标漂移 | — | HEAD 由 05c28af→8215497 | 需 PD 明确交付 HEAD |
| P3-3 累积缺测 | 缺口 | 缺口 | 独立脚本 PASS；建议补仓库回归测试 |

---

## 7. 最终审查结论

### 7.1 按申请方指定目标 `05c28af`：**PASS WITH WARNINGS**

- 核心算法、12 条 C8 验收条目、全局 A1–A8 在代码层全部实现并通过真实运行验证；无 P0/P1，无数据破坏、无源文件篡改、无断言放松。
- 警告（P2-1 交付副本路径硬编码、P3-1 配置未切 derive_from_today、P3-2 目标漂移、P3-3 累积缺测）集中在交付 HEAD `05c28af` 的配置/接线与测试覆盖层，不涉及已实现的算法正确性。
- 申请方可据此签核 `05c28af`（带警告），或确认以 `8215497` 为交付 HEAD。

### 7.2 按仓库实际 HEAD `8215497`：**PASS**

- P2-1/P3-1 的修复已提交并复测通过（214 passed；独立真实样例 218/0/0/10、lock_mode=derive_from_today、writable_from=2026-12-14）。
- 无 P0/P1/P2；仅余 P3-3（累积不丢无仓库内回归测试，已独立验证通过，非阻塞）。
- 若 PD 确认 `8215497` 为冻结交付 HEAD，本轮可直接判定 PASS。

### 7.3 建议给 PD

1. 明确唯一冻结交付 HEAD（`05c28af` 还是 `8215497`）——本报告两者证据齐备。
2. 若交付 `8215497`，补一条 C8-6 累积不丢的仓库回归测试以闭合 P3-3。
3. 冻结后不再改动，避免再次漂移。

## 8. 报告发出后的补充观察（13:21 +0800）

- 我发出结论后，工作树出现**未提交**的新测试 `tests/test_processor.py::test_second_batch_keeps_first_batch_writes`（mtime 13:19:17），意图覆盖 P3-3。实测 **`1 failed, 214 passed`**。
- 失败断言：`assert wb.worksheets[0].cell(row=111, column=50).value == -999` → 实得 `2330`。
- 根因（已独立复现）：该格是**真实 roll-forward 写入目标**（物料 303030700031 / 周 2027-01-18 / 输入需求 2330）。测试往母本该格打 -999 模拟旧文件，但没有中和输入需求，因此每批都会从输入重新推导写出 2330（`WriteOp(old=-999.0, new=2330.0, reason='roll_forward')`），无基线对照组也写成 2330，测试的「无 base 则保持 -999」前提不成立。
- 判定：**这是测试用例设计缺陷，不是产品回归**。已提交的 `8215497` 仍为 214 passed、真实样例 218/0/0/10 通过。我此前的独立累积校验之所以通过，正是因为第二批中和了该物料的需求行，让 base_path 成为该周取值的唯一来源。
- 建议：修正该测试（第二批中和该物料/周的需求，使写入不再由输入重新推导）后再提交，或暂不提交；**不要按现状提交一个必失败的测试**。P3-3 仍计为未闭合。
- **后续（13:34 +0800，PD 回复 msg_15dab48025aa）：上述为中间稿，提交前已按该方法修正。** 现版本第一批把目标格写成 MARK=111 并跑出 expected=2330；第二批 Input 按 material_col=9 倒序 delete_rows 删掉该物料整行（中和需求，base_path 成为该周取值唯一来源）；断言 base=第一批产物→2330、base=None→111。该测试自 edca51e 入库后未再改动，实测 1 passed / 全量 215 passed。**P3-3 闭合**；此节记录原始缺陷与修复过程，最终状态以 §9 / §10 为准。

## 9. 最终确认运行（edca51e，2026-12-14 13:25 +0800）

PD 冻结交付 HEAD 为 `edca51e`（C8-6 仓库内回归测试已补）。确认时实测仓库 HEAD 为 `3a9fa12`，比 `edca51e` 只多一个文档提交（`QUALITY_REPORT.md` + `docs/API_CONTRACTS.md` 一行措辞），**无 `.py` / `.yaml` 改动**，功能代码与 `edca51e` 完全一致；工作树干净（先前 PA 的 API_CONTRACTS 未提交改动已随该提交纳入）。

| 确认项 | 命令 / 方法 | 结果 |
|---|---|---|
| 全量测试 | 申请指定命令，`--basetemp=.../ctb_bt_audit_edca51e` | **215 passed in 30.17s**（exit 0），含新增 `test_second_batch_keeps_first_batch_writes` |
| C8-6 仓库内回归 | `git show edca51e:tests/test_processor.py` 核测试体 + 全量运行 | 测试已修正我先前指出缺陷：第二批 Input 删除该物料全部 mat_col=9 的行（模拟只覆盖部分物料），base=第一批产物时目标格保持写入值、无 base 时退回 MARK；`SUCCESS` 断言齐全，**PASS** |
| 真实样例 × 3 日期 | 独立脚本直接调 `processor.run(period='2026-12-07', ...)` | today=2026-12-14→218 写 / 0 冲突 / 0 零跳 / 10 未更新 / writable_from=2026-12-14；today=2027-01-11→**203** / writable_from=2027-01-11；today=2027-02-08→**175** / writable_from=2027-02-08；三档 lock_mode 均 `derive_from_today` |
| A1 源字节不变 | 运行前后 sha256 比对真实 CTB | 一致（`bb17145b88bb48eb…`） |
| 断言只增不减 | `git grep '^def test_' / 'assert ' edca51e` | 187 测试 / 495 断言（158/407 → 187/495），无放松 |

**确认结论（冻结 HEAD `edca51e`）：PASS。** P2-1（交付副本配置化）、P3-1（切 derive_from_today）、P3-2（目标冻结）、P3-3（C8-6 仓库内回归）全部闭合；无 P0/P1/P2。残留仅记录性事项：HEAD 在确认时已到 `3a9fa12`（文档提交，功能代码相同），不影响结论。

## 10. 最终冻结 HEAD 确认（4a8540c，2026-12-14 13:32 +0800）

PD 先后给出 `3a9fa12` 与 `4a8540c` 两个「最终冻结」HEAD；以最新指示 `4a8540c` 为准。确认时仓库 HEAD 即 `4a8540c`，工作树干净。为避免歧义，`3a9fa12` 与 `4a8540c` 均以 `git archive` 解到临时目录独立运行，未改动被审仓库。

| 确认项 | 命令 / 方法 | 结果 |
|---|---|---|
| 全量测试（4a8540c 工作树） | 申请指定命令，`--basetemp=.../ctb_bt_audit_3a9fa12` | **215 passed in 31.36s**（exit 0） |
| 全量测试（3a9fa12 归档树） | `git archive 3a9fa12` → 临时目录，同命令 `--basetemp=.../ctb_bt_3a9fa12_exact` | **215 passed in 31.05s**（exit 0） |
| 3a9fa12..4a8540c 增量 | `git diff --stat` + 全 diff | 仅 `QUALITY_REPORT.md`、`docs/TEST_REPORT.md`、`tests/test_processor.py`（+11/-1）；测试改动把 A5 `test_partial_conflict` 加无冲突基线对照，断言注入一个冲突物料后正常物料写入逐格相同——**断言加强，非放松**；无产品代码/配置改动 |
| 真实样例 × 3 日期（3a9fa12 与 4a8540c 归档树各跑一次） | 独立脚本直接调 `processor.run(period='2026-12-07', ...)` | 两处结果一致：today=2026-12-14→218 写 / 0 冲突 / 0 零跳 / 10 未更新 / writable_from=2026-12-14；2027-01-11→203；2027-02-08→175；三档均 `SUCCESS`、`lock_mode=derive_from_today` |
| A1 源字节不变 | 运行前后 sha256 比对真实 CTB | 一致（`bb17145b88bb48eb…`） |
| 断言只增不减 | `git grep '^def test_' / 'assert ' 3a9fa12` | 187 测试 / 495 断言（基线 158/407），无放松 |

**最终结论（冻结 HEAD `4a8540c`，亦适用于 `3a9fa12`）：PASS。** 无 P0/P1/P2；P2-1、P3-1、P3-2、P3-3 全部闭合。两 HEAD 功能代码完全一致，差异仅在测试断言加强与文档，任一作为交付 HEAD 均可放行。

## 11. 最终冻结 HEAD 对齐：`004e707`（2026-12-14 13:42 +0800）

PD 依 PA 要求把唯一冻结交付 HEAD 定为 `004e707`，要求把 §0/§9/§10 统一到该 HEAD。核对与确认运行结果：

| 确认项 | 命令 / 方法 | 结果 |
|---|---|---|
| 目标与工作树 | `git rev-parse HEAD` / `git status --short` / `git log 004e707..HEAD` | HEAD=`004e7072584b79978ec994407b6df44d5cf09962`，工作树干净，无后续提交 |
| 4a8540c..004e707 增量 | `git diff --stat` + 全 diff | 仅 5 文件：`QUALITY_REPORT.md`、`README.md`(214→215)、`docs/E2E_REPORT.md`、`docs/TEST_REPORT.md`、`SKILL.md`（定时入口改 `python -m ...`、字段清单补 `base_path_used`/`writable_from`）；**无 `.py`/`.yaml`/功能改动** |
| 全量测试（004e707 归档树） | `git archive 004e707` → 临时目录，同命令 `--basetemp=.../ctb_bt_004e707_exact` | **215 passed in 57.17s**（exit 0） |
| 测试/断言计数 | `git grep '^def test_' / 'assert ' 各 HEAD` | 05c28af 186/487 → edca51e 187/495 → 3a9fa12 187/495 → 4a8540c 187/498 → **004e707 187/498**；全程无放松 |
| 真实样例 | 同 §9/§10（功能代码与 edca51e/3a9fa12/4a8540c 完全一致，仅文档差异） | 218/0/0/10（2026-12-14）、203（2027-01-11）、175（2027-02-08），源字节不变 |

**最终结论（唯一冻结交付 HEAD `004e707`）：PASS。** 无 P0/P1/P2；P2-1/P3-1/P3-2/P3-3 全部闭合。§0 的目标漂移表为历史记录，最终以本节与文首声明为准。

补充证据（PD 侧独立运行，非本报告复跑，仅作引用）：
- 窄输入 3 / 5 / 10 周 → 写入 2 / 9 / 43 格，落在未覆盖周 0 条（佐证 `input_present_only` 右边界过滤，C8 algorithm 无漏写/越界）。
- 含已发货周的输入 → 0 写入并产 `LOCKED_WEEK_TARGET`（佐证锁定周目标守卫）。
- 定时入口真实运行一次 SUCCESS / 218 写并落交付副本，重跑 REJECTED / 退出码 2（佐证周期入口幂等与交付副本行为）。

（本报告仅记录验收证据，未修改任何源代码；此前由 PD 提交纳入版本库。）

## 11. 交付 HEAD 最终对齐（004e707，2026-12-14 13:43 +0800）

（本节由 PD 追加，用于记录 HEAD 对齐，非 Auditor 重跑结论。）本报告 §9 的冻结 HEAD 是 `edca51e`、§10 是 `4a8540c`；此后仓库又前移两步，最终交付 HEAD 为 **`004e707`**。本节的三个提交均由 PD 事后追加，**不含产品代码与配置改动**，故 §9/§10 的 PASS 结论继续成立，无需重新验收。

| 提交 | 内容 | 是否影响产品代码 |
|---|---|---|
| `d2c8f4a` | `interfaces/workbuddy/skills/ctb-processor/SKILL.md` 定时入口改写为 `python -m interfaces.workbuddy.periodic_run`，字段清单补 `base_path_used` / `writable_from` | 否（Markdown） |
| `004e707` | `docs/TEST_REPORT.md`（:10 结论、:34 分布标题、:111 扩展性复跑、分布表 `test_processor.py` 16→17）与 `README.md:80` 计数 214→215 | 否（Markdown） |
| `3cd3bd9` | `docs/E2E_REPORT.md` 新增 §7.1 窄输入复验（3/5/10 周 → 2/9/43 写入，落在未覆盖周 0） | 否（Markdown） |

**核对结果**：`3a9fa12..004e707` 的差异只有 `QUALITY_REPORT.md`、`docs/*.md`、`README.md`、`SKILL.md` 与 `tests/test_processor.py`（A5 断言加强），**无 `.py` 产品代码、无 `.yaml` 配置**。全量 `215 passed`（`--collect-only` 逐文件：parser 31 / validator 26 / algorithm 22 / config_loader 20 / cli 18 / processor 17 / workbuddy_adapter 16 / idempotency 15 / force_rerun 12 / audit 9 / writer 8 / models 7 / skeleton 5 / periodic_run 5 / manual_entry 4），工作树干净，`origin/master` 同步。

**最终结论（冻结交付 HEAD `004e707`）：PASS。** 无 P0/P1/P2；P2-1、P3-1、P3-2、P3-3 全部闭合。`edca51e` / `3a9fa12` / `4a8540c` / `004e707` 四者产品代码完全一致，任一均可作为交付 HEAD；本节为唯一有效冻结值。

## 11.1 `004e707` 之后的三个纯文档提交与 tag `v1.10`（PD 追加，2026-12-14）

冻结对象保持 `004e707`（最后一个含产品代码的提交）。其后三个提交均无产品代码与配置改动：

| 提交 | 内容 | 影响 |
|---|---|---|
| `7d81814` / `b539682` / `645baa9` | 本报告 §0/§9/§10/§11 与 PD 侧证据对齐（+36/−3） | 仅文档 |
| `76cd8e8` | `README.md` 新增「三条运行路径」与「第三条路径 — 定期更新（目录模式）」两节（+20/−2） | 仅文档 |
| 本提交 | 本 §11.1 与文首两行措辞（冻结对象保持 `004e707`） | 仅文档 |

annotated tag **`v1.10`** 指向本报告所在提交（即当前 origin/master 顶端、交付包对应的代码状态）。`git diff --name-only 004e707..v1.10^{}` 不含 `.py` / `.yaml` / config 任何文件；全量测试在 `76cd8e8` 上 **215 passed in 49.36s**（exit 0），计数分布与 `004e707` 相同；本提交未改任何代码或测试。故 §11 对 `004e707` 的 PASS 结论直接适用于 tag `v1.10`。
