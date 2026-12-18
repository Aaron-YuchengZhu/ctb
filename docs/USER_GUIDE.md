# CTB Processor — 用户操作手册

> 日常操作步骤与异常处理。安装见 `INSTALL.md`，规则原理见 `BUSINESS_RULES.md`。
> 2026-12-18 ｜ 适用版本 v1.12（含每周定期更新模式）

## 1. 一批要货计划的处理流程

```
① 收到供应商要货计划（xlsx）
② 确认 CTB 是最新期次
③ 填/核对配置里的两个路径
④ 双击 run_ctb.bat
⑤ 看黑窗口最后的状态行
⑥ 按状态决定：直接用 / 翻冲突清单 / 重跑
⑦ 取 output/processed/ 里的新 CTB 交付
```

## 2. 每步怎么做

**② 确认 CTB 是最新期次**

工具会自动挑最新的期次 sheet（按周表头末日最大者）。如果 CTB 文件里根本没有新期次，工具不会报错，只会写进它找到的最新那张——所以交付前核对 `report.md` 里打印的期次对不对。

**③ 配置**

`interfaces/manual/config.yaml`：

```yaml
ctb_path: 'F:\...\Conant CTB Reveiw --20260828-Conant12.9.xlsx'
input_path: 'F:\...\要货计划回复 12.7.xlsx'
period: ''
```

- 三个值都用**单引号**包住，路径里的 `\` 只写一个。
- 路径可以含中文和空格。
- `period` 留空 = 自动推导；填了但和 Input 对不上会直接拒绝执行（退出码 3）。

**④ 双击**

会弹一个黑窗口，跑完显示状态行，然后停住等你按键。窗口不会闪退，退出码也在窗口里。

**⑤ 看懂状态行**

| 窗口显示 | 退出码 | 你要做的 |
|---|---|---|
| 全部物料处理成功 | 0 | 直接取产物 |
| 部分成功：存在冲突… | 1 | 打开 `conflicts.csv` 逐条看 |
| 幂等拒绝：…已成功处理过 | 2 | 如果确实要重跑，见第 4 节 |
| 输入非法：…尚未开始处理 | 3 | 按第 5 节排查，什么都没有落盘 |
| 处理失败：…输出已隔离 | 4 | 把 `report.md` 发技术负责人 |

**⑥ 看报告**

产物目录在窗口里也会打印。先开 `output/reports/<run_id>/report.md`：

- **状态** 和 **期次** 对不对
- **变更数**——大致应该等于「有要货记录的物料数 × 周数」
- **零值跳过格数**——正常在 1900 上下，巨大偏差说明 Input 有问题
- **冲突数**——不为 0 就翻 `conflicts.csv`

**⑦ 交付**

`output/processed/CTB_<期次>_<run_id>.xlsx`。文件名里的 `run_id` 就是这次运行的身份证，报告目录同名，出问题能对上。

**原文件不会被改。** 想确认就比对源文件 sha256，跑前跑后应完全一致。

## 3. 冲突清单怎么看

`conflicts.csv` 每行一个没写成的原因，重点是 `kind` 列：

- `LOCKED_WEEK_TARGET` —— 已发货的历史周会被改动，被拦下了。**确认这是正常的业务变化**（比如客户确实改了历史周的需求），否则说明期次配置错了。
- `WEEK_OUT_OF_RANGE` —— 要写的周在 CTB 表头里不存在。基本等于 CTB 期次太旧，换新表重跑。
- `MATERIAL_NOT_FOUND` —— Input 有这物料，CTB 里找不到对应 Demand 行。物料编码对不上，找业务确认。
- `MATERIAL_AMBIGUOUS` —— 同一物料在 CTB 里有多条 Demand 行。表结构问题，该物料整块跳过。
- `INVALID_INPUT_ROW` —— Input 某行数据非法。看 `source_row` 列直接定位原表第几行。

`untouched.csv` 是「这次 Input 里完全没有的物料」。它们**保持原样不变**——不是出错，是本次不涉及。核对这份清单，确认里面没有你预期应该出现的物料；如果有，说明供应商漏报了。

## 4. 想重跑怎么办

- **PARTIAL / INVALID_INPUT / FAILED**：直接再双击一次就行，不算重复执行，报告里会记 `retry_of` 指向上一次。
- **SUCCESS**：默认拒绝（退出码 2，防止重复交付）。确实要重跑，用命令行并写明原因：

```bat
python -m interfaces.cli --ctb "..." --input "..." --force-rerun --reason "供应商补发了一版计划"
```

`--reason` 必须填，会原样记进审计记录。BAT 路径不提供 force 入口，这是有意的。

## 5. 报「输入非法」怎么排查

按顺序检查：

1. **路径存在吗** —— 最常见。配置里的路径写成了文件夹而不是文件、或者文件名写错。
2. **期次** —— `period` 填了但和 Input 的日网格对不上。留空让它自动推导。
3. **表结构** —— CTB 表头行、列位置变了；Input 的日网格首列空了。
4. **锁定配置** —— CTB 里实际的历史边界比 `config.yaml` 里的 `writable_from` 新，工具会拒绝（防止覆盖已发货数据）。找技术负责人改配置。

这个状态下**什么都没有落盘**，改完重跑即可。

## 6. 每周定期更新怎么做

每周固定时间跑一次、只处理本周新到的一小段要货回复时，走**定期目录模式**，不用改上面的手工流程。

**准备一次（管理员）**

1. 在 `config/config.yaml` 里确认 `lock_rule.mode: period_first_week`（`locked_through` / `writable_from` 写 `null`）。这是 **v1.11 默认模式**：锁边界由本期首周决定 —— `writable_from = 本期首周（period）`、`locked_through = 首周 - 7`，**忽略运行当天日期**（`today` 不移动边界）；首周之前整周锁死，首周列 = `Input[首周] + Input[首周+7]` 的「要货」合计（v1.12：不再加前一周现值；新值等于现值时跳过不写，保住原有公式；「要货人」列有值的行也算要货，按料号合并、不看谁要）。首周必须是周一（否则报 `INVALID_INPUT`）。旧的 `derive_from_today`（按当天推导边界）和 `config_date_with_structural_guard`（写死日期）仅作兼容保留；写死日期仍可能往已发货周写，不推荐。
2. 确认 `output.delivery_dir` / `output.delivery_name` 指向固定交付副本（默认 `output/交付副本/CTB_最新已更新.xlsx`）。
3. 定一个只放「当期要货回复 + 当期 CTB」的目录，每周把新文件放进去。

**每周怎么做**

```
1. 把本周的 CTB 母本与要货回复放进同一个目录（各一份）
2. 运行 python interfaces/workbuddy/periodic_run.py <该目录>
   （或在 WorkBuddy 里触发定时 Skill）
3. 看返回的 status 与 period
4. 取 output/交付副本/CTB_最新已更新.xlsx 交付
```

- 目录里必须**恰好一份** CTB、**恰好一份**要货回复。文件名含 `ctb` 的算 CTB，含「要货计划回复」的算 Input；`~$` 临时文件与「要货计划统计」会被忽略。找不准或找到两份，工具会直接报错，不会猜。
- 工具会自动以上一次的交付副本为基线接着往下写（`base_path`），源 CTB 母本仍然只读。
- 返回里 `period` 是本次实际用的期次，`period_source` 是 `derived`（推导）或 `cli`（指定）。**两者都要念出来**。
- 状态处理同上面第 4 节；`PARTIAL` 必须翻 `conflicts.csv`，`REJECTED` 不要重复执行。
- 交付副本只在成功/部分成功时被覆盖；失败的那一次不会污染它。

## 7. 不要做的事

- 不要手工编辑 `output/processed/` 里的文件，那是产物，改了就不可追溯。
- 不要删 `runtime/state/idempotency.json`，除非确实想让所有批次都能重跑一遍。
- 不要把 `output/` 当临时目录用。
- 不要在 Excel 里开着 CTB 文件时跑（文件被锁会失败，虽然不会损坏）。
