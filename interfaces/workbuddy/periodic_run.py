"""定时目录模式外壳（方案1，核心零改动）。

只做三件非业务的事：
1. 从目录确定性定位 CTB 与 Input 文件（只读文件名，不读内容、不算数）；
2. 调用 workbuddy_adapter.run_demand_roll_forward（唯一业务入口，不改写参数）；
3. 成功/部分成功后，把按 run_id 留档的产物复制到固定交付副本（覆盖）。

不碰 adapter / 算法 / 锁边界；不改 adapter 返回的任何字段——
adapter 的 13 键原样放在输出的 adapter_result 里，外壳信息单独放 delivery_path。
v1.10：多一步 resolve_base，交付副本存在就作基线交给 adapter，不存在则回退源母本。
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from interfaces.workbuddy_adapter import run_demand_roll_forward
from core.config_loader import load_config

# 固定交付副本目录与文件名来自 config.yaml 的 output.delivery_dir / output.delivery_name
# （v1.10：不再硬编码中文路径）；历史留档 output/processed/ 保持不动。
_EXIT_BY_STATUS = {
    "SUCCESS": 0, "PARTIAL": 1, "REJECTED": 2,
    "INVALID_INPUT": 3, "FAILED": 4,
}


def locate_inputs(directory: str | Path) -> tuple[Path, Path]:
    """从目录定位 CTB 与 Input；确定性规则，只读文件名不读内容。

    CTB = 文件名含 'ctb' 的 xlsx；Input = 文件名含 '要货计划回复' 的 xlsx；
    排除 ~$ 临时文件与各期统计表。要求两类各恰好一份，歧义即报错由业务清理目录。
    """
    d = Path(directory)
    if not d.is_dir():
        raise ValueError(f"不是有效目录: {directory}")
    candidates = [p for p in d.glob("*.xlsx") if not p.name.startswith("~$")]
    ctb = [p for p in candidates if "ctb" in p.name.lower()]
    inp = [p for p in candidates if "要货计划回复" in p.name]
    if len(ctb) != 1 or len(inp) != 1:
        raise ValueError(
            "目录内 CTB 与 Input 必须各恰好一份，实际 "
            f"CTB={[p.name for p in ctb]} Input={[p.name for p in inp]}"
        )
    return ctb[0], inp[0]


def _delivery_spec(output_root: str | Path | None = None) -> tuple[Path, str]:
    """交付副本目录与文件名来自 config.yaml（v1.10，不硬编码中文路径）。

    config 的 output.delivery_dir 是相对项目根的路径；给定 output_root 时
    （测试用临时根），落到 <output_root>/<delivery_dir 的末段>/<delivery_name>。
    """
    cfg = load_config(_project_root() / "config" / "config.yaml")
    name = str(cfg["delivery_name"])
    if output_root is None:
        return _project_root() / str(cfg["delivery_dir"]), name
    tail = Path(str(cfg["delivery_dir"])).name
    return Path(output_root) / tail, name


def resolve_base(output_root: str | Path | None = None) -> Path | None:
    """交付副本存在→返回其路径；不存在→None（首次运行，回退源母本）。"""
    directory, name = _delivery_spec(output_root)
    path = directory / name
    return path if path.is_file() else None


def deliver(result: dict, delivery_path: Path) -> str | None:
    """成功/部分成功后覆盖固定交付副本；失败或幂等拒绝不覆盖。"""
    if result.get("status") not in ("SUCCESS", "PARTIAL"):
        return None
    out = result.get("output_path")
    if not out or not Path(out).is_file():
        return None
    delivery_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(out, delivery_path)
    return str(delivery_path)


def _project_root() -> Path:
    # 本文件在 <root>/interfaces/workbuddy/ 下
    return Path(__file__).resolve().parents[2]


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if not argv:
        print(json.dumps({
            "adapter_result": {"status": "INVALID_INPUT", "message": "缺少目录参数", "errors": ["usage: periodic_run.py <dir> [period]"]},
            "delivery_path": None,
        }, ensure_ascii=False))
        return 3

    directory = argv[0]
    period = argv[1] if len(argv) > 1 else None
    today = argv[2] if len(argv) > 2 else None
    try:
        ctb, inp = locate_inputs(directory)
    except ValueError as exc:
        print(json.dumps({
            "adapter_result": {"status": "INVALID_INPUT", "message": str(exc), "errors": [str(exc)]},
            "delivery_path": None,
        }, ensure_ascii=False))
        return 3

    try:
        base = resolve_base()
        result = run_demand_roll_forward(ctb, inp, period, base_path=base, today=today)
        delivery, name = _delivery_spec()
        delivery = delivery / name
        payload = {"adapter_result": result, "delivery_path": deliver(result, delivery)}
        print(json.dumps(payload, ensure_ascii=False, default=str))
        return _EXIT_BY_STATUS.get(result["status"], 4)
    except Exception as exc:  # 契约 §2.10：绝不把 traceback 抛给调用方
        print(json.dumps({
            "adapter_result": {"status": "FAILED", "message": str(exc), "errors": [str(exc)]},
            "delivery_path": None,
        }, ensure_ascii=False))
        return 4


if __name__ == "__main__":
    raise SystemExit(main())
