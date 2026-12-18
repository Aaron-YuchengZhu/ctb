# CTB Processor v1.11 独立验证报告

- 任务：t3 独立验证 v1.11（真实样例 + 合成下期样例）
- 验证人：verifier（独立于实现者 t2）
- 日期：2026-12-17
- 结论：**全部验收项通过**，未发现缺陷。

> 说明：本文为 v1.11 验证记录，首周公式已被 v1.12 取代（现行规则见 `API_CONTRACTS.md` v1.12）。本文件第 1–4 节为 **Round 1（t3，2026-12-17，针对 t2 提交后的旧字节，227 passed）**，保留为历史记录。
> t6 修复 `modules/demand_roll_forward/algorithm.py`、`core/ctb_parser.py`、`tests/test_v1_11_rules.py` 后，由 t10 对当前字节重新独立复核，结果与复跑日期见文末 **Round 2**。

## 1. 验证环境与命令

- 仓库：`F:/WorkSpace/XR项目部/ctb-processor`
- Python：`/c/Users/Administrator/miniconda3/python.exe`
- 产品代码、配置、仓库 `output/`、交付副本、收件箱均未修改；两次运行均把 `output_root` 与 `state_path` 指向系统临时目录（脚本内 `tempfile.mkdtemp(prefix="v111_verify_")`）。
- 独立验证脚本：临时目录 `v111_verify/verify.py`（不调用实现者的 `algorithm.plan_roll_forward`、`ctb_parser.load_input` 等计算逻辑；直接用 `openpyxl` 读取输入表和输出表，按公式手工聚合、比对）。

### 1.1 pytest（verify 命令）

```
cd "F:/WorkSpace/XR项目部/ctb-processor" && /c/Users/Administrator/miniconda3/python.exe -m pytest tests -q -p no:cacheprovider
```

实际输出：

```
227 passed in 56.69s
exit code 0
```

### 1.2 运行命令

```
cd "F:/WorkSpace/XR项目部/ctb-processor" && PYTHONIOENCODING=utf-8 \
  /c/Users/Administrator/miniconda3/python.exe <临时目录>/v111_verify/verify.py
```

`verify.py` 内部调用：

```python
from modules.demand_roll_forward.processor import run
rep = run(ctb_path=<CTB>, input_path=<要货计划回复>, output_root=<临时>/out, state_path=<临时>/state.json)
```

## 2. 真实样例（收件箱 12.7 两份文件）

输入：

- CTB：`CTB更新收件箱/Conant CTB Reveiw --20260828-Conant12.9.xlsx`，sheet `CTB 12.3`
- 要货计划：`CTB更新收件箱/要货计划回复 12.7.xlsx`，sheet `要货计划`

### 2.1 RunReport 字段（实际）

| 字段 | 实际值 |
|---|---|
| status | `SUCCESS` |
| period | `2026-12-07`（`period_source=derived`） |
| writable_from | `2026-12-07` |
| lock_mode | `period_first_week` |
| changes | 228（首周 10 + 其余周 218） |
| zero_skipped_count | 18（全部在首周） |
| conflicts | 0 |
| untouched | 10（与 Input 缺席物料集合完全一致） |
| validation_errors | 无 |

说明：本样例以**源母本**为基线，与 `V1_11_RULE_SPEC.md` §6.2 基线 B 的预期数字（228 / 18 / 0 / 10）一致；因基线 2026-11-30 列有 10 个参与物料 `Prev != 0`，首周产生 10 条写入。

### 2.2 首周堆叠公式核对（全部 38 个 Demand 行）

对每个物料独立计算 `target = CTB[2026-11-30].Demand + Input[12-07] + Input[12-14]`，与输出表 `CTB 12.3` 的 2026-12-07 列逐行比对：

- 38/38 个 Demand 行一致：28 个参与物料（Input 中出现）全部满足公式；10 个缺席物料整行未动并进入 `untouched`。
- 首周目标非零 10 个物料（实际 = 预期）：

| 物料 | Prev（11-30） | Input[12-07] | Input[12-14] | 预期 | 实际 | 现值(12-07) |
|---|---|---|---|---|---|---|
| 303030700115 | 50 | 0 | 300 | 350 | **350** | 300 |
| 303030700112 | 37 | 0 | 400 | 437 | **437** | 400 |
| 303030700101 | 129 | 0 | 0 | 129 | **129** | 0 |
| 303030700032 | 533 | 0 | 0 | 533 | **533** | 0 |
| 303030700031 | 530 | 0 | 0 | 530 | **530** | 0 |
| 303030700095 | 250 | 0 | 0 | 250 | **250** | 0 |
| 303030700105 | 100 | 0 | 0 | 100 | **100** | 0 |
| 303030700034 | 50 | 0 | 0 | 50 | **50** | 0 |
| 306000513695 / 306000513698 | 2 / 1 | 0 | 0 | 2 / 1 | **2 / 1** | 0 |

- 其余 18 个参与物料：`Prev=0, Input[12-07]=0, Input[12-14]=0 → target=0`，现值 0，输出未写入（`ZeroCell`），数值保持 0，与公式一致。
- 首周 `WriteOp` 10 条：`303030700115` 300→350、`303030700112` 400→437（首周现值被覆盖），其余 8 条 0→`Prev`。

### 2.3 其余周前移

- 物料 303030700118：`Input[12-28]=100` → 输出 `CTB[12-21] = 100`（实际 100）。
- 物料 303030700117：`Input[12-28]=100` → 输出 `CTB[12-21] = 100`（实际 100）。
- 对 28 个参与物料全部 `W >= 2026-12-14` 的周列（Agent 校验 2156 个目标格）：
  - 存在 Input 记录 `(m, W+7)`（共 218 个）：输出 `CTB[W] = Input[W+7]`，全部一致；
  - 不存在记录：输出与源表逐格相同（原样保留，未清零）；
  - 写入总数公式预期 = 218 + 10 = 228 = 报告 `changes` 数。

### 2.4 锁边界与只写 Demand 行

| 检查项 | 结果 |
|---|---|
| 锁定列（2026-08-31 … 2026-11-30，共 14 周列）在 38 个 Demand 行上的格子 | 532 格全部与源表逐格一致，0 差异（含 11-30 列 38 格） |
| 所有非 Demand 行（SP / Balance / 表头等）整表格子 | 18029 格全部逐格一致，0 差异 |
| SP / Balance 行逐格比对 | 9196 格全部一致 |
| 其他 16 个 sheet | 逐格 0 差异 |
| 报告 `changes` 的行列 | 全部落在 Demand 行、且目标周均 `>= 2026-12-07`，无锁定列写入 |

## 3. 合成样例（首周 = 2026-12-14）

构造方式（`make_synthetic_input`，基于 `要货计划回复 12.7.xlsx`）：

1. 把日粒度表头的 130 个日期列（第 35–164 列）全部 +7 天，使首日 = `2026-12-14`（周一）；原 12-14 周数据移到 12-21 周，原 12-21 周（117/118 各 100）移到 12-28 周。
2. 在 12-14 周首日格（第 35 列）追加数值，使 `Input[12-14]` 非零：`303030700115 += 10`（第 5 行）、`303030700112 += 20`（第 41 行）。
3. 对同一份 12.7 版源 CTB（`CTB 12.3`）运行，输出到另一个临时目录。

### 3.1 RunReport 字段（实际）

| 字段 | 实际值 |
|---|---|
| status | `SUCCESS` |
| period | `2026-12-14`（derived） |
| writable_from | `2026-12-14` |
| lock_mode | `period_first_week` |
| changes | 222（首周 4 + 其余周 218） |
| zero_skipped_count | 24（全部在首周） |
| conflicts | 0 |
| untouched | 10 |

### 3.2 首周公式 `CTB[12-14] = CTB[12-07]现值 + Input[12-14] + Input[12-21]`

38/38 个 Demand 行全部与独立计算一致：

| 物料 | Prev（CTB 12-07 现值） | Input[12-14] | Input[12-21] | 预期 | 实际 |
|---|---|---|---|---|---|
| 303030700115 | 300 | 10 | 300 | 610 | **610** |
| 303030700112 | 400 | 20 | 400 | 820 | **820** |
| 303030700117 | 0 | 0 | 0 | 0（原值 100 → 清零） | **0** |
| 303030700118 | 0 | 0 | 0 | 0（原值 100 → 清零） | **0** |
| 其余 24 个参与物料 | 0 | 0 | 0 | 0（ZeroCell，未写） | **0** |
| 10 个缺席物料 | — | — | — | 整行不动，进 untouched | 一致 |

- 首周 `WriteOp` 4 条：115 0→610、112 0→820、117 100→0、118 100→0（后两条为 `target=0, cur!=0` 的清零写入，符合规则 3.5）。
- 其余 24 个参与物料 `target=0, cur=0` → `ZeroCell`，输出与源表逐格一致。

### 3.3 锁定区（CTB[12-07] 及更早）与后续周

| 检查项 | 结果 |
|---|---|
| `CTB[12-07]` 及更早（2026-08-31 … 2026-12-07，共 15 周列）Demand 行 | 570 格全部与源表逐格一致，0 差异 |
| 所有非 Demand 行 | 18029 格全部一致 |
| SP / Balance 行 | 9196 格全部一致 |
| 其他 16 个 sheet | 0 差异 |
| `CTB[12-21] = Input[12-28]` | 117：100 = 100；118：100 = 100；其余参与物料 Input[12-28]=0 且无记录 → 未写（115/112 等保持原值 0）；全部 2128 个后续周目标格与“有记录取 Input[W+7]、无记录保持源值”逐格一致 |
| 写入总数 | 首周 4 + 其余周 218 = 222 = 报告 `changes` |

## 4. 结论

1. pytest 全绿：`227 passed in 56.69s`，exit code 0。
2. 真实样例（源母本基线）：`period=2026-12-07`、`writable_from=2026-12-07`、`lock_mode=period_first_week`；28/28 参与物料的首周值等于 `Prev + Input[12-07] + Input[12-14]`（115=350、112=437 等），10 个缺席物料不动；锁定列 0 写入；其余周 `CTB[W]=Input[W+7]`；汇总 228 写入 / 18 零跳过 / 0 冲突 / 10 未更新，与 `V1_11_RULE_SPEC.md` 基线 B 完全一致。
3. 合成样例（首周 2026-12-14）：`writable_from=2026-12-14`；`CTB[12-14] = CTB[12-07]现值 + Input[12-14] + Input[12-21]`（115=610、112=820，117/118 清零为 0）；`CTB[12-07]` 及更早 0 改动；`CTB[12-21] = Input[12-28]`（117/118=100）；汇总 222 / 24 / 0 / 10。
4. 两个样例中输出表的所有非 Demand 行（SP/Balance 共 9196 格）、所有锁定列 Demand 格、其余 sheet 与源文件逐格一致：实现只写 Demand 行、只写可写区。
5. 未发现任何与 v1.11 规格不符的行为。

---

# Round 2 复核报告（t10，t6 修复后的当前字节）

- 任务：t10 对 t6 修复后的当前字节重新独立验证 v1.11，并复核 t6 的三个修复点
- 复核人：verifier（不照抄实现者 t2 / 修复者 t6 的结论）
- 复跑日期：**2026-12-17**
- 复核对象：工作区 `F:/WorkSpace/XR项目部/ctb-processor` 当前字节（t6 已修改 `modules/demand_roll_forward/algorithm.py`、`core/ctb_parser.py`、`tests/test_v1_11_rules.py`，且 t8 已同步 `docs/INSTALL.md`）
- 结论：**Round 2 全部通过**。当前字节的产品行为与 Round 1 一致；t6 的三个修复点均按要求生效；未写入仓库 `output/`、`ctb-processor-交付/`、`CTB更新收件箱/`，仅更新本报告文件。

## R2.1 环境与命令

- 解释器：`/c/Users/Administrator/miniconda3/python.exe`
- 独立脚本（位于系统临时目录，不进入仓库）：
  - `C:/Users/Administrator/AppData/Local/Temp/v111_verify/verify.py`（Round 1 的真实 + 合成样例脚本，直接重跑）
  - `C:/Users/Administrator/AppData/Local/Temp/v111_verify/verify_round2.py`（Round 2 新增：t6 修复点 E13 / 非周一 period / all_ctb_weeks 守卫）
- 所有运行均把 `output_root` 与 `state_path` 指向系统临时目录（`E:\Temp\v111_verify_*`）；复核前后 `ctb-processor/output/`（仅 `.gitkeep`、`processed`、`reports`、`交付副本`，时间戳仍为 2026-12-14 及更早）与 `ctb-processor-交付/`（`V1_11_ACCEPTANCE.md`、`ctb-processor-skill.zip`，时间戳 15:05–15:09，早于本轮运行）均未被写入。`git status` 仅显示本任务前已有的变更与本报告。

### pytest（verify 命令）

```
cd "F:/WorkSpace/XR项目部/ctb-processor" && /c/Users/Administrator/miniconda3/python.exe -m pytest tests -q -p no:cacheprovider
```

| 运行 | 结果 |
|---|---|
| 当前字节首次全量运行（15:18 左右） | 1 failed / 231 passed：`tests/test_parser.py::test_demand_label_col_dynamic_24_and_29` 报 `PermissionError`（Windows 上删除临时夹具 `tests/fixtures/_mini_label_{24,29}.xlsx` 时被短暂占用，来自 `pathlib` 的 `unlink`，非产品逻辑、非本轮修改范围） |
| 单独复跑该用例 | `1 passed in 0.71s`（exit 0） |
| 紧接着全量复跑 | **`232 passed in 48.11s`**（exit 0） |
| 本轮最终再跑一次 | **`232 passed in 50.29s`**（exit 0） |

说明：首次 `PermissionError` 为环境性文件占用抖动（同一字节隔离运行与连续两次全量运行均通过），如实记录；未修改任何测试或产品代码。

## R2.2 真实样例复跑（12.7 两份源文件）

- 输入：`CTB更新收件箱/Conant CTB Reveiw --20260828-Conant12.9.xlsx`（sheet `CTB 12.3`，38 个 Demand 物料，周列 2026-08-31 … 2028-05-29）+ `CTB更新收件箱/要货计划回复 12.7.xlsx`。
- 结果（与 Round 1 完全一致）：

| 项目 | 实际 |
|---|---|
| status / period / writable_from / lock_mode | `SUCCESS` / `2026-12-07` / `2026-12-07` / `period_first_week` |
| 汇总 | **228 写入 / 18 零跳过 / 0 冲突 / 10 未更新** |
| 参与物料 / Demand 行 | 28 / 38 |
| 首周 `CTB[12-07]` 写入数（含清零） | 10 条 WriteOp；首周 `Target==0` 的 18 格为 ZeroCell |
| 首周非零物料的 `Prev + Input[12-07] + Input[12-14]`（抽查全部 10 个） | `303030700115` 50+0+300=**350**；`303030700112` 37+0+400=**437**；`303030700101`=129；`303030700105`=100；`303030700095`=250；`303030700034`=50；`303030700032`=533；`303030700031`=530；`306000513698`=1；`306000513695`=2 —— 全部一致 |
| 锁定区（`CTB[12-07]` 及更早共 15 周列）Demand 格 | 532 格全部与源表逐格一致，0 差异 |
| 其余周（2156 个目标格，218 个来自 Input 记录） | 逐格符合“有记录取 `Input[W+7]`，无记录保持源值” |
| 非 Demand 行（全部行合计 18029 格） | 0 差异 |
| SP / Balance 行（9196 格） | 0 差异 |
| 其余 16 个 sheet | 0 差异 |

首周公式抽查：
- `303030700115`：CTB[12-07]=50，Input[12-07]=0，Input[12-14]=300 → 350。✔
- `303030700112`：CTB[12-07]=37，Input[12-07]=0，Input[12-14]=400 → 437。✔

## R2.3 合成样例复跑（首周 2026-12-14）

- 输入：Round 1 脚本用 `openpyxl` 在临时目录生成的“首周 2026-12-14”要货计划（日期列整体后移 7 天；`303030700115` 12-14 增加 10、`303030700112` 12-14 增加 20），对同一份 CTB 12.9 母本运行。
- 结果（与 Round 1 完全一致）：

| 项目 | 实际 |
|---|---|
| status / period / writable_from / lock_mode | `SUCCESS` / `2026-12-14` / `2026-12-14` / `period_first_week` |
| 汇总 | **222 写入 / 24 零跳过 / 0 冲突 / 10 未更新** |
| 首周 `CTB[12-14] = CTB[12-07]现值 + Input[12-14] + Input[12-21]` | `303030700115` 300+10+300=**610**；`303030700112` 400+20+400=**820**；`303030700117` 原值 100、target=0 → **0**（清零 WriteOp）；`303030700118` 原值 100、target=0 → **0**；其余 24 个参与物料 target=0 且现值为 0 → ZeroCell 未写；10 个缺席物料整行不动 |
| 首周写入数 | 4 条（115、112、117、118） |
| 锁定区（`CTB[12-07]` 及更早，15 周列）Demand 格 | 570 格与源表逐格一致，0 差异 |
| `CTB[12-07]` 及更早 | 未写 |
| `CTB[12-21] = Input[12-28]` | `303030700117`=100、`303030700118`=100；其余物料 Input[12-28]=0/无记录 → 未写（保持源值 0）；全部 2128 个其余周目标格逐格一致，218 个来自 Input |
| 非 Demand 行 | 18029 格一致；SP/Balance 9196 格一致；其他 16 个 sheet 0 差异 |

## R2.4 t6 修复点复核

### （1）E13：`S >= F+14` 且目标周 `W = S-7` 不在 CTB 周列时，冲突集合仅含 `WEEK_OUT_OF_RANGE`，且同物料范围内前移仍写

构造（临时目录，不改源文件）：
- 以 `data_only=True` 读取 CTB 母本，把 `CTB 12.3` 周表头截断到 `2027-06-14`（清空其后日期单元格），并同步把其他 sheet 的周表头截断到 `2027-06-14` 之前，使解析器 `_latest_sheet` 仍唯一选中 `CTB 12.3`；输入为真实 `要货计划回复 12.7.xlsx`，`period=2026-12-07`。

预期（独立从输入表聚合计算）：`S >= 2026-12-21` 且 `S-7 > 2027-06-14` 的 `(物料,周)` 共 **50** 条 → 50 条 `WEEK_OUT_OF_RANGE`；其余 `S >= 2026-12-21` 且目标在范围内共 **168** 条 → 仍应前移写入；首周写 10 条；总写入 178。

实际：

| 项目 | 实际 |
|---|---|
| status | `PARTIAL`（存在冲突，正常处理其余） |
| 冲突种类 | `["WEEK_OUT_OF_RANGE"]`（仅此一种，无 `LOCKED_WEEK_TARGET` 等其他种类） |
| 冲突数 / 预期 | **50 / 50**，`(物料, 目标周)` 集合与独立计算完全一致 |
| 所有冲突目标周 | 全部 `> 2027-06-14`（越界目标不写入） |
| 范围内前移 | 168 / 168 条均产生 WriteOp，数值与 `Input[S]` 全部一致（0 处缺失、0 处数值不符） |
| 总 `changes` | 178 = 168（后续周前移）+ 10（首周堆叠/清零） |
| 同一物料 `303030700031`（同时有范围内与越界记录） | 范围内前移仍写：CTB[2027-01-18]=**2330**（来自 Input[2027-01-25]=2330）、CTB[2027-01-25]=**600**（来自 Input[2027-02-01]=600）；其越界冲突 4 条：目标周 2027-06-21、2027-06-28、2027-07-05、2027-07-12（来自 Input 2027-06-28=300、2027-07-05=1000、2027-07-12=900、2027-07-19=5） |

结论：t6 的 E13 修复行为正确 —— 越界目标只报 `WEEK_OUT_OF_RANGE` 不写入，且不会导致同物料范围内前移被跳过。

### （2）非周一 `period` 报 `InvalidInputError`

| 检查方式 | 结果 |
|---|---|
| `load_ctb(源 CTB, ctb_config(period="2026-12-08"))` | 抛出 `InvalidInputError`："`period_first_week requires period to be a Monday, got '2026-12-08'`" ✔ |
| `processor.run(ctb_path=源CTB, input_path=真实12.7, period="2026-12-08", output_root=临时, state_path=临时)` | 返回 `status=INVALID_INPUT`，错误："`期次 '2026-12-08' 与 Input 推导值 '2026-12-07' 不一致，拒绝执行`"，`output_path=null`，未产生任何输出文件 ✔ |

说明：Input 推导期次函数 `_derive_period_from_sheet` 会先把首列日期向下取整到周一，所以由 Input 推导出的 period 必然为周一；非周一 period 只会来自 config/CLI 显式传入 —— 直接解析 CTB 时命中周一守卫，经 processor 时先被“期次与推导值不一致”拒绝（同样是 `InvalidInputError` 语义、返回 `INVALID_INPUT` 且不写文件）。两处均符合“非周一 period 报错”。

### （3）`period_first_week` + `roll_forward.scope="all_ctb_weeks"` 报错

- 以 `config/config.yaml` 为基准，`dataclasses.replace` 注入 `period="2026-12-07"` 与 `scope="all_ctb_weeks"`，调用 `plan_roll_forward(load_ctb(...), load_input(...), rules)`。
- 实际抛出 `ValueError`："`period_first_week does not support scope='all_ctb_weeks' (only input_present_only is valid)`" ✔（不会静默按旧语义执行）

## R2.5 结论

1. 当前字节 pytest 全绿：最终两次全量运行均为 **232 passed**（48.11s / 50.29s，exit 0）；首次运行出现 1 次环境性 `PermissionError`（夹具文件删除被占用），隔离复跑与全量复跑均通过，如实记录。
2. 真实样例复跑：`period=2026-12-07`、`writable_from=2026-12-07`，汇总 **228 写入 / 18 零跳过 / 0 冲突 / 10 未更新**，与 Round 1 一致；30/30 核对涉及的物料（全员 28 个参与物料 + 10 个未更新）首周公式 `Prev + Input[F] + Input[F+7]` 一致；锁定列 0 写入。
3. 合成样例（首周 2026-12-14）复跑：`writable_from=2026-12-14`，汇总 **222 写入 / 24 零跳过 / 0 冲突 / 10 未更新**；`CTB[12-14] = CTB[12-07]现值 + Input[12-14] + Input[12-21]`（115=610、112=820，117/118 清零为 0）；`CTB[12-07]` 及更早未动；`CTB[12-21] = Input[12-28]`（117/118=100）。
4. 只动 Demand 行：两个样例中非 Demand 行 18029 格、SP/Balance 9196 格、其余 16 个 sheet 均与源文件逐格一致。
5. t6 三个修复点均独立复现并通过：E13 越界仅 `WEEK_OUT_OF_RANGE`（50/50）且同物料范围内前移仍写（168/168，031 抽查 2330/600）；非周一 period 报 `InvalidInputError`/`INVALID_INPUT`；`period_first_week + all_ctb_weeks` 抛 `ValueError`。
6. 本轮仅修改本报告文件，未改动产品代码、测试、配置、仓库 `output/`、`ctb-processor-交付/`、`CTB更新收件箱/`。
