# P4-1 真实样例端到端验收报告

日期：2026-12-11（首版，契约 v1.9）；2026-12-17 追加 §9（契约 v1.11 复验）；2026-12-18 追加 §10（契约 v1.12 当前默认复验）　执行：Project Dispatcher

本文件随仓库版本化（原 `output/p4-1-e2e-report.md` 已被 `.gitignore` 排除，不可作交付证据）。

## 1. 被测对象

| 项 | 值 |
|---|---|
| 真实 CTB | `F:\WorkSpace\XR项目部\要货计划回复 12.7.xlsx\Conant CTB Reveiw --20260828-Conant12.9.xlsx` |
| 真实 Input | `F:\WorkSpace\XR项目部\要货计划回复 12.7.xlsx\要货计划回复 12.7.xlsx` |
| 源 sha256 (CTB) | `bb17145b88bb48eb56f1222f4d73781e6739e8e16f79c3e83f8897725b238b90` |
| 源 sha256 (Input) | `00ff659343a81a12c958a1ce5c3aacb7671121b7c997ab7b24a89c63b4b95419` |

源文件全流程只读，报告末尾复核 sha256 未变。

## 2. BAT 双击路径（manual）

`interfaces/manual/run_ctb.bat`，配置读 `interfaces/manual/config.yaml`。

- 期次：`2026-12-07`，来源 `derived`（period 留空推导）
- 状态：`PARTIAL`（存在冲突），退出码 **1**
- 产出：`output/processed/CTB_2026-12-07_<run_id>.xlsx` + `output/reports/<run_id>/` 四文件
- 统计（历史：契约 v1.9 口径）：写入 **218** 格、零值跳过 **1938**、冲突 **138**、未更新物料 **10**

## 3. adapter 路径（WorkBuddy Skill 所调函数）

`interfaces/workbuddy_adapter.run_demand_roll_forward(ctb_path, input_path)` 连续调用两次，均 `PARTIAL`，第二次 `retry_of` 指向前一次 run_id，符合"失败/部分成功可重跑并留痕"。

返回键 11 个：`status, period, period_source, message, output_path, report_dir, run_id, changes_count, zero_skipped_count, conflicts, errors`。

> PARTIAL 不是幂等拒绝：按 ARCHITECTURE §4，`REJECTED`(exit 2) 只在**存在 SUCCESS 记录**时触发；PARTIAL 允许重跑以便处理冲突后重试。

## 4. 全局门槛

| # | 门槛 | 结果 | 证据 |
|---|---|---|---|
| A1 | 原始 CTB 字节级未变 | **PASS** | 运行前后 sha256 一致（`bb17145b…81e`） |
| A2 | 非目标单元格未被修改 | **PASS** | 见 §4.1 |
| A3 | 公式单元格未被写入 | **PASS** | 19775 个公式格（含 ArrayFormula 按 text+ref 比对）0 处变化 |
| A4 | 同一批 Input + 期次不能重复执行 | **PASS** | 见 §4.2 |

### 4.1 A2 三次对照

1. **真实文件**（218 条变更，但 `old_value == new_value` 全等）：源与产物逐格差异 0 —— 本轮真实数据前移结果与表内现值相同，属"写入同值"，不能单独证明落点正确。
2. **夹具原样**：差异 0，白名单外 0。
3. **夹具 + 人为改 5 个 Input 日值（+777）**：产物差异**恰好 5 格**，全部落在 `changes.csv` 声明的目标列，白名单外 **0** 格。

结论：写入严格限定在白名单内，非目标区域零改动。

### 4.2 A4 重复执行

同 CTB + 同 Input + 同期次，独立 output/state 目录连跑两次：

- 第 1 次：`SUCCESS`，exit **0**，产出 1 个文件
- 第 2 次：`REJECTED`，exit **2**，`processed/` 仍为 1 个文件，报告指向第一次的产物

## 5. 契约 v1.9 变更后的复验（HEAD 9482571）

缺席物料整块跳过落地后重跑真实样例：

| 指标 | v1.8（旧） | v1.9（今） |
|---|---|---|
| 写入格数 | 218 | 218 |
| 零值跳过 | 2708 | **1938** |
| 冲突 | 142 | **138** |
| 未更新物料 | 10 | 10 |

- 10 个缺席物料（303030700097/102/108/109/113/119、306000514753/754/758/759）共 920 格（含 76 个公式格）与源文件逐格 **0 差异**，全部只进 `untouched.csv`。
- 冲突降为 138 是因为原先计入的 4 条来自两个缺席物料的锁定周历史值（303030700113 的 2026-11-23=1150、2026-11-30=150 等），按 v1.9 不再参与计算。
- 报告四文件自洽：`changes.csv` 218 条、`conflicts.csv` 138 条（全 `LOCKED_WEEK_TARGET`）、`untouched.csv` 10 条、`report.md` 零值跳过 1938。

## 6. 环境备注

F 盘上 pytest 默认临时目录会撞名（`could not create numbered dir with prefix ... after 20 tries`），必须用固定 `--basetemp`。详见 `docs/INSTALL.md` §6。

## 7. 契约 v1.10 定期更新模式复验（历史记录，v1.10 口径）

锁边界切 `derive_from_today` 后，同一批真实数据（CTB 12.3 + 要货计划回复 12.7，期次 2026-12-07）注入不同 today：

| today | writable_from | 写入 | 零值跳过 | 冲突 | 未更新 |
|---|---|---|---|---|---|
| 2026-12-14 | 2026-12-14 | 218 | 0 | 0 | 10 |
| 2027-01-11 | 2027-01-11 | 203 | 0 | 0 | 10 |
| 2027-02-08 | 2027-02-08 | 175 | 0 | 0 | 10 |

- 写入数随时间前移而下降，证明已发货周被自动划入锁定区。`config_date_with_structural_guard` 下这张表会恒为 218，所以 v1.10 当时生产 `config/config.yaml` 已切 `derive_from_today`（**v1.11 起默认改为 `period_first_week`，忽略 today，当前结果见 §9**）。
- 零值跳过与冲突均为 0，是 `scope: input_present_only` 的结果：只遍历 Input 实际覆盖的「物料 × 周」，未覆盖周不再按 0 参与计算，原先的 1938 / 138 都不会再出现。
- 定时入口 `interfaces/workbuddy/periodic_run.py`：目录内确定性定位（歧义即报错）、以交付副本为 `base_path`、仅 SUCCESS/PARTIAL 覆盖 `output/交付副本/<delivery_name>`。5 个用例覆盖（`tests/test_periodic_run.py`）。
- A1/A3 未变：源 CTB 字节不变、公式格不写；A2 的比对基线改为 `base_path`（首次运行时就是源 CTB）。

### 7.1 窄输入复验（历史：v1.10 口径；owner 规则：发来几周只更新几周）

同一份真实要货计划，按「只保留前 N 个周列」裁剪成窄输入（N=3/5/10），走 `processor.run` 端到端：

| 输入覆盖 | 状态 | 写入 | 落在未覆盖周 | 冲突 | 零值跳过 |
|---|---|---|---|---|---|
| 3 周 | SUCCESS | 2 | 0 | 0 | 0 |
| 5 周 | SUCCESS | 9 | 0 | 0 | 0 |
| 10 周 | SUCCESS | 43 | 0 | 0 | 0 |

- 「落在未覆盖周」= `changes` 里 `week_key` 不属于「输入覆盖周 - 7 天」的条数，全为 0，证明只更新收到的周，不会清零未来周。
- 已发货周（`week_key < writable_from`）一律不写：注入只含 2026-12-07 周需求的输入时，目标列 2026-11-30 属锁定区，产出 `LOCKED_WEEK_TARGET` 冲突而非写入。这正是 owner「已发货则不必处理」。
- 累积对照：先跑 5 周（9 写入），再跑 10 周且 `base_path` 指向前一批交付副本，前一批 9 格在第二批产物中逐格保留（loss 0）。

## 8. 未覆盖

- WorkBuddy 平台侧安装（无实机环境）
- BAT 由真人双击的 GUI 行为（已用 `cmd /c` 等价验证）
- 真机 PyYAML（本机用 ruamel shim 代替）

## 9. 契约 v1.11 复验（2026-12-17，历史口径；v1.12 见 §10）

`config/config.yaml` 默认锁模式已切为 `lock_rule.mode: period_first_week`（`locked_through` / `writable_from` 写 `null`）：`writable_from = period`（首周 F）、`locked_through = F - 7`，`today` 不移动边界；首周列按 `Prev + I(F) + I(F+7)` 堆叠，源周 `S >= F + 14` 仍前移到 `S - 7`，只写 Demand 行。上一节 §7 / §7.1 是 v1.10 `derive_from_today` 的历史口径记录，仅作兼容模式参考。

同一批真实数据（期次 2026-12-07，F=2026-12-07、锁定至 2026-11-30，注入不同 `today` 不影响结果）：

| 基线 | 写入 | 零值跳过 | 冲突 | 未更新 |
|---|---|---|---|---|
| 交付副本（本周定时基线） | 220 | 26 | 0 | 10 |
| 源母本（全量基线） | 228 | 18 | 0 | 10 |

- 首周列（F=2026-12-07）按「前一周现值 + 首周 + 下一周」堆叠写入：交付副本基线中 `303030700112` 写入 400.0、`303030700115` 写入 300.0；源母本基线首周 10 格写入（`303030700112` 437.0、`303030700115` 350.0）。
- 首周之前的周（≤ 2026-11-30）全部锁死，无任何写入；仅 Demand 行被写，SP / Balance 行未动。
- 自动化测试：`pytest tests -q` → **232 passed, 0 failed**（其中 `tests/test_v1_11_rules.py` 16 条覆盖首周堆叠、锁死列不写、后续周前移、pre-first 越界 / 缺列、非周一 period、`all_ctb_weeks` 拒绝等）。

## 10. 契约 v1.12 复验（2026-12-18，当前默认）

`config/config.yaml` 默认 `lock_rule.mode: period_first_week`（`locked_through` / `writable_from` 写 `null`）：`writable_from = period`（首周 F）、`locked_through = F - 7`，`today` 不移动边界。v1.12 相对 v1.11 的规则变化：

- 首周列 `CTB[F].Demand = ΣInput[F] + ΣInput[F+7]`，**不再加 `CTB[F-7]` 现值**；
- 写入前先比现值，`目标值 == 现值` 时**跳过不写**（保留原格，含公式），不记 `ZeroCell`；
- Input 表头含 `要货人`（`input.person_header_keywords`）的列有值的行也算要货，忽略要货人是谁，按 `(料号, 周)` 相加。

同一批真实数据（期次 2026-12-07，F=2026-12-07、锁定至 2026-11-30）：

| 基线 | 写入 | 零值跳过 | 冲突 | 未更新 |
|---|---|---|---|---|
| 交付副本（本周定时基线） | 0 | 1964 | 0 | 10 |

- 当前交付副本已与 Input 完全一致，故本轮写入 0 格、等值跳过 1964 格，逐格回读一致。
- 首周之前的周（≤ 2026-11-30）仍全部锁死、零写入；仅 Demand 行被写，SP / Balance 行未动。
- 自动化测试：`pytest tests -q` → 用例 **233**（其中 `tests/test_v1_11_rules.py` 16 条按 v1.12 口径：首周 `I(F)+I(F+7)`、等值不写、真实夹具 0/1964/0/10；`tests/test_parser.py` 新增 1 条要货人列用例）。本次会话沙箱内复跑受临时目录权限限制，未能全绿，详见 `TEST_REPORT.md` §1。
