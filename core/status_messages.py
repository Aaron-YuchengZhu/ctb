"""五状态用户话术的唯一来源（ARCHITECTURE §4「三处必须一致」）。

CLI、BAT（回显 CLI 输出）与 WorkBuddy adapter 都引用本模块，避免各自
硬编码一份中文字面串导致同一状态给出不同表述。core 是共享层，两条入口
import 它不违反「入口之间互不 import」的约束。
"""
from __future__ import annotations

STATUS_MESSAGES: dict[str, str] = {
    "SUCCESS": "全部物料处理成功。",
    "PARTIAL": "部分成功：存在冲突，正常物料已处理，详见冲突清单。",
    "REJECTED": "幂等拒绝：该批 Input 与 CTB 已成功处理过，未重复执行。",
    "INVALID_INPUT": "输入非法：结构校验未通过，尚未开始处理。",
    "FAILED": "处理失败：写后校验未通过或发生异常，输出已隔离，请查看报告。",
}
