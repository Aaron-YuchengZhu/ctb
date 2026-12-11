"""P2-2: 手工入口最小护栏 —— config 可解析、SET 行可往返中文/空格路径。"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import yaml

from interfaces.manual import _read_config

MANUAL = Path(__file__).resolve().parent.parent / "interfaces" / "manual"
CONFIG = MANUAL / "config.yaml"
READER = MANUAL / "_read_config.py"


# 1. config.yaml 是合法 YAML，且三个键齐全（period 可空）
def test_manual_config_parses_with_required_keys():
    data = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    for key in ("ctb_path", "input_path", "period"):
        assert key in data, f"config.yaml 缺少 {key}"
    assert data["ctb_path"] and data["input_path"]


# 2. _read_config 输出 SET 行；含中文/空格的路径原样往返，period 为空也输出
def test_read_config_emits_settable_lines(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        'ctb_path: "F:\\\\Work\\\\XR项目部\\\\CTB 12.3.xlsx"\n'
        'input_path: "F:\\\\Work\\\\XR项目部\\\\要货计划 回复.xlsx"\n'
        'period: ""\n',
        encoding="utf-8",
    )
    out = subprocess.run(
        [sys.executable, str(READER), str(cfg)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout.splitlines()
    assert out == [
        'SET "CTB_PATH=F:\\Work\\XR项目部\\CTB 12.3.xlsx"',
        'SET "INPUT_PATH=F:\\Work\\XR项目部\\要货计划 回复.xlsx"',
        'SET "PERIOD="',
    ]


# 3. 周期非空时逐字透传（不推导、不改写）
def test_read_config_period_passthrough(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        'ctb_path: "a.xlsx"\ninput_path: "b.xlsx"\nperiod: "2026-W03"\n',
        encoding="utf-8",
    )
    out = subprocess.run(
        [sys.executable, str(READER), str(cfg)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout
    assert 'SET "PERIOD=2026-W03"' in out
