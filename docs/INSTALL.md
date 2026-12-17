# 安装与运行手册

CTB Processor 一期。两条入口共用同一份 `core/` 源码：手动 BAT 与 WorkBuddy Skill（adapter）。

## 1. 环境

| 项 | 要求 |
|---|---|
| Python | 3.11 及以上（实测 3.14.6） |
| 依赖 | `openpyxl==3.1.5`、`PyYAML==6.0.2`、`pytest==8.3.4`（见 `requirements.txt`，全部 `==`） |

> `pytest` 只用于跑测试，不参与运行时。开发机实测用的是 9.2.0（升级不影响本工具；`requirements.txt` 仍锁 8.3.4 以保证可复现）。

```bat
pip install -r requirements.txt
```

不需要 Office / COM / pandas，也不需要联网。

## 2. 路径一：双击 BAT

1. 编辑 `interfaces/manual/config.yaml`，填 `ctb_path`、`input_path`（Windows 绝对路径，单反斜杠，整串用单引号；路径可含中文和空格）。
2. `period` 可留空，留空时由 Input 自动推导期次。
3. 双击 `interfaces/manual/run_ctb.bat`。窗口会显示状态中文说明并 `pause`，不会闪退。

退出码：`0` 成功 / `1` 部分成功 / `2` 幂等拒绝 / `3` 输入非法 / `4` 执行失败。

## 3. 路径二：WorkBuddy Skill

`interfaces/workbuddy/skills/ctb-processor/SKILL.md` 描述 Skill 的行为约束，实际执行的是 `interfaces/workbuddy_adapter.run_demand_roll_forward(ctb_path, input_path, period=None)`。返回值 11 个键：`status`、`period`、`period_source`、`message`、`output_path`、`report_dir`、`run_id`、`changes_count`、`zero_skipped_count`、`conflicts`、`errors`。

> 该入口的 WorkBuddy 平台侧安装步骤**未经实机验证**，接入时请先做一次小样例试跑。

## 4. 产物位置

| 目录 | 内容 |
|---|---|
| `output/processed/` | 生成的 CTB 文件，文件名 `CTB_<期次>_<run_id>.xlsx` |
| `output/reports/<run_id>/` | `changes.csv`、`conflicts.csv`、`untouched.csv`、`report.md` |
| `output/archive/failed_<run_id>/` | FAILED 运行的隔离产物 |
| `output/交付副本/<delivery_name>` | 固定交付副本，仅 SUCCESS/PARTIAL 覆盖（路径见 `config.yaml`） |
| `runtime/state/idempotency.json` | 幂等记录 |

相关文档：`BUSINESS_RULES.md`（业务规则）、`USER_GUIDE.md`（日常操作）、`TEST_REPORT.md`（测试报告）、`E2E_REPORT.md`（真实样例端到端验收）。

原始 CTB 文件永远只读：写入走新文件，源文件字节不变（每次运行可用 `sha256sum` 前后比对自证）。

## 5. 每周定时运行（Windows 任务计划程序）

定期更新用目录模式，参数只有一个目录：

```bat
cd /d F:\WorkSpace\XR项目部\ctb-processor
python interfaces\workbuddy\periodic_run.py "F:\WorkSpace\XR项目部\每周输入"
```

配置任务计划程序：

1. 「创建基本任务」→ 触发器选每周、指定星期与时间。
2. 操作选「启动程序」，程序填 `cmd.exe`，参数填：
   `/c cd /d F:\...\ctb-processor && python interfaces\workbuddy\periodic_run.py "F:\...\每周输入" >> logs\periodic.log 2>&1`
3. 「起始于」填项目根目录。
4. 勾选「不管用户是否登录都要运行」时注意：脚本不能依赖交互式 `pause`，`periodic_run.py` 本身不 pause。

前提：`config/config.yaml` 的 `lock_rule.mode` 用 v1.11 默认的 `period_first_week`（`locked_through` / `writable_from` 写 `null`）：锁边界由本期首周推导，`writable_from = period`（首周 F）、`locked_through = F - 7`，**忽略运行当天日期 `today`**；首周之前整周锁死，首周列按「前一周现值 + 首周 + 下一周」堆叠。首周（`period`）必须是周一，否则报 `INVALID_INPUT`。

两种旧模式仍可在配置里显式选择，仅作兼容：
- `derive_from_today`：`writable_from = max(period + 7, today 所在周一)`，按运行当天推导边界，适合需要随日期前移锁边界的历史调用方式；
- `config_date_with_structural_guard`：按配置写死的 `locked_through` / `writable_from` 锁边界，只适合一次性交付，日期一过就会往已发货周写。

**目录约定**：该目录里每周只放一份 CTB、一份要货回复（各一个），跑完把上一周的移走；`~$` 临时文件与「要货计划统计」会被自动忽略，但同名两份会让工具报错而不是猜。

退出码同手工路径（0/1/2/3/4）。任务计划程序里可以按退出码 1/3/4 配置「失败时发邮件」之类的告警。

## 6. 运行测试时的坑（重要）

在 F 盘等路径上，pytest 默认临时目录会撞名，报
`OSError: could not create numbered dir with prefix 'pytest-...' after 20 tries`。
这不是权限问题，固定 `--basetemp` 即可：

```bat
set PYTHONPATH=.;C:\\path\\to\\site-packages
python -m pytest tests\ -q --basetemp=C:\\Users\\<you>\AppData\Local\Temp\ctb_bt
```

测试不要往 `output/` 里写临时文件（那是真实产物目录），用系统临时目录。
