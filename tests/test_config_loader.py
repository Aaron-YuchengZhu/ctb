"""P1-7a/7b: config.yaml + core.config_loader contract checks.

Runs with: python -m pytest tests/test_config_loader.py -q
"""
from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest
import yaml

from core import models
from core.config_loader import InvalidInputError, load_config

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config" / "config.yaml"


@pytest.fixture()
def raw():
    return yaml.safe_load(CONFIG.read_text(encoding="utf-8"))


@pytest.fixture()
def bundle():
    return load_config(CONFIG)


def test_all_contract_keys_and_values(raw):
    assert raw["module"] == "demand_roll_forward"
    assert raw["version"] == "1.0.0"
    e = raw["excel"]
    assert e["sheet_name"] is None
    assert e["header_row"] == 2
    assert e["material_col"] == 5
    assert e["week_header_format"] == "%Y-%m-%d"
    assert e["demand_marker"] == {
        "label_col_offset": -1, "value": "Demand", "group_size": 3,
    }
    assert e["lock_rule"] == {
        "mode": "period_first_week",
        "locked_through": None,
        "writable_from": None,
        "on_missing": "reject",
    }
    assert raw["period"] == {"source": "day_grid_first_col"}
    i = raw["input"]
    assert i["material_col"] == 9
    assert i["type_col"] == 28
    assert i["total_col"] == 29
    assert i["day_col_start"] == 35
    assert i["day_col_end"] == 164
    assert i["take_types"] == ["要货"]
    assert i["period_from"] == "day_grid_first_col"
    assert i["sheet_name"] is None
    assert i["day_header_format"] == "%Y-%m-%d"
    assert raw["roll_forward"] == {
        "direction": "backward",
        "week_start": "monday",
        "boundary_overflow": "next_writable_week",
        "allow_zero_write": False,
        "require_integer": True,
        "take_type": "要货",
        "scope": "input_present_only",
    }
    assert raw["output"] == {
        "processed_dir": "output/processed",
        "reports_dir": "output/reports",
        "archive_dir": "output/archive",
        "filename_template": "CTB_{period}_{run_id}.xlsx",
        "delivery_dir": "output/交付副本",
        "delivery_name": "CTB_最新已更新.xlsx",
    }
    assert raw["logging"] == {"level": "INFO", "dir": "logs"}


def test_no_business_dates_hardcoded_in_loader():
    code = (ROOT / "core" / "config_loader.py").read_text(encoding="utf-8")
    assert "2026-12-07" not in code and "2026-12-14" not in code


def test_bundle_objects_are_frozen_dataclasses(bundle):
    assert set(bundle) >= {"ctb", "input", "roll_forward", "raw"}
    expected = {
        "ctb": (models.CtbParseConfig, models.DemandMarker, models.LockBoundaryRule),
        "input": (models.InputParseConfig,),
        "roll_forward": (models.RollForwardRules,),
    }
    for key, classes in expected.items():
        obj = bundle[key]
        assert any(type(obj) is cls for cls in classes), (key, type(obj))
        assert dataclasses.is_dataclass(obj)
        assert type(obj).__dataclass_params__.frozen is True
    assert bundle["ctb"].lock_rule.mode == "period_first_week"
    assert bundle["input"].take_types == frozenset({"要货"})
    assert bundle["roll_forward"].allow_zero_write is False


def test_roll_forward_rules_match_algorithm_layer_values(bundle):
    """PA integration pin: config-layer values == P1-5 algorithm-layer values."""
    rules = bundle["roll_forward"]
    assert rules.direction == "backward"
    assert rules.week_start == "monday"
    assert rules.boundary_overflow == "next_writable_week"
    assert rules.allow_zero_write is False
    assert rules.require_integer is True
    assert rules.take_type == "要货"
    # dataclass __eq__ compares every field: nothing may drift from the pin.
    assert rules == models.RollForwardRules(
        direction="backward",
        week_start="monday",
        boundary_overflow="next_writable_week",
        allow_zero_write=False,
        require_integer=True,
        take_type="要货",
    )


def test_mode_alias_rejected(tmp_path, raw):
    raw["excel"]["lock_rule"]["mode"] = "config_date"
    p = tmp_path / "config.yaml"
    p.write_text(yaml.safe_dump(raw, allow_unicode=True, sort_keys=False), encoding="utf-8")
    with pytest.raises(InvalidInputError, match="mode"):
        load_config(p)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.pop("roll_forward"),
        lambda d: d.pop("input"),
        lambda d: d["excel"].pop("lock_rule"),
        lambda d: d["excel"]["lock_rule"].pop("writable_from"),
        lambda d: d["roll_forward"].pop("direction"),
        lambda d: d["input"].__setitem__("day_col_start", "35"),
        lambda d: d["roll_forward"].__setitem__("require_integer", 1),
        lambda d: d["excel"]["demand_marker"].__setitem__("group_size", None),
        lambda d: d["excel"]["lock_rule"].update({"locked_through": "2026-12-14", "writable_from": "2026-12-07"}),
        lambda d: d["excel"]["lock_rule"].__setitem__("mode", "anything_else"),
    ],
)
def test_bad_config_rejected_explicitly(tmp_path, raw, mutate):
    mutate(raw)
    p = tmp_path / "config.yaml"
    p.write_text(yaml.safe_dump(raw, allow_unicode=True, sort_keys=False), encoding="utf-8")
    with pytest.raises(InvalidInputError):
        load_config(p)


def test_missing_file_rejected(tmp_path):
    with pytest.raises(InvalidInputError):
        load_config(tmp_path / "nope.yaml")


# ------------------------------ T2: derive_from_today config ------------------------------

def test_derive_mode_config_accepted(tmp_path, raw):
    """derive_from_today is a legal enum; its lock dates must be null."""
    raw["excel"]["lock_rule"] = {
        "mode": "derive_from_today",
        "locked_through": None,
        "writable_from": None,
        "on_missing": "reject",
    }
    p = tmp_path / "config.yaml"
    p.write_text(yaml.safe_dump(raw, allow_unicode=True, sort_keys=False), encoding="utf-8")
    bundle = load_config(p)
    assert bundle["ctb"].lock_rule.mode == "derive_from_today"
    assert bundle["ctb"].lock_rule.locked_through is None
    assert bundle["ctb"].lock_rule.writable_from is None


def test_period_first_week_mode_config_accepted(tmp_path, raw):
    """v1.11: period_first_week is a legal enum; its lock dates must be null."""
    raw["excel"]["lock_rule"] = {
        "mode": "period_first_week",
        "locked_through": None,
        "writable_from": None,
        "on_missing": "reject",
    }
    p = tmp_path / "config.yaml"
    p.write_text(yaml.safe_dump(raw, allow_unicode=True, sort_keys=False), encoding="utf-8")
    bundle = load_config(p)
    assert bundle["ctb"].lock_rule.mode == "period_first_week"
    assert bundle["ctb"].lock_rule.locked_through is None
    assert bundle["ctb"].lock_rule.writable_from is None


@pytest.mark.parametrize("mode", ["config_date", "anything_else", ""])
def test_bad_mode_rejected_at_startup(tmp_path, raw, mode):
    """Only the two enum values are legal; aliases/empty are startup errors."""
    raw["excel"]["lock_rule"]["mode"] = mode
    p = tmp_path / "config.yaml"
    p.write_text(yaml.safe_dump(raw, allow_unicode=True, sort_keys=False), encoding="utf-8")
    with pytest.raises(InvalidInputError, match="mode"):
        load_config(p)
