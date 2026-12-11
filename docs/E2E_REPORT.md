# P4-1 真实样例端到端验收报告

日期：2026-12-11　HEAD：`9482571`（契约 v1.9）　执行：Project Dispatcher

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
- 统计（契约 v1.9 口径）：写入 **218** 格、零值跳过 **1938**、冲突 **138**、未更新物料 **10**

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

F 盘上 pytest 默认临时目录会撞名（`could not create numbered dir with prefix ... after 20 tries`），必须用固定 `--basetemp`。详见 `docs/INSTALL.md` §5。

## 7. 未覆盖

- WorkBuddy 平台侧安装（无实机环境）
- BAT 由真人双击的 GUI 行为（已用 `cmd /c` 等价验证）
- 真机 PyYAML（本机用 ruamel shim 代替）
