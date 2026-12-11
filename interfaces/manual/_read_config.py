"""读取 manual/config.yaml，输出可由 cmd 直接执行的 ``SET "KEY=value"`` 行。

只读配置，零业务逻辑：不推导期次、不碰 Excel、不写文件。
由 run_ctb.bat 用 for /f 捕获输出并执行，使业务参数留在 YAML 里。
"""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

# YAML 键 -> 批处理环境变量名
_EXPORT = (
    ("ctb_path", "CTB_PATH"),
    ("input_path", "INPUT_PATH"),
    ("period", "PERIOD"),
)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    config_path = Path(args[0]) if args else Path(__file__).with_name("config.yaml")

    # 双击窗口先 chcp 65001，Python stdout 也固定 UTF-8，两边一致才不会乱码。
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    data = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    for key, env in _EXPORT:
        value = data.get(key) or ""
        # 整行加引号：路径含空格/中文/& 等字符时 cmd 仍能正确 SET。
        print(f'SET "{env}={value}"')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
