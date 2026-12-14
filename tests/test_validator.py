"""P1-3: core.ctb_validator — pure, non-mutating, no exception on bad rows."""
import copy
from dataclasses import replace

import pytest

from core.ctb_validator import ValidationResult, validate
from core.models import CtbModel, InputRecord, LockBoundaryRule, MaterialBlock, WeekColumn


def make_ctb(weeks=None, materials=None, warnings=None):
    weeks = weeks if weeks is not None else [
        WeekColumn(1, "2026-12-07", "2026-12-07", True),
        WeekColumn(2, "2026-12-14", "2026-12-14", False),
    ]
    materials = materials if materials is not None else {
        "M1": MaterialBlock("M1", 5, {"2026-12-14": 0.0}, False)
    }
    return CtbModel("CTB", weeks, materials, 2, 5, warnings or [])


def make_config(period=None, lock_rule=None):
    cfg = {
        "lock_rule": lock_rule or LockBoundaryRule(
            "config_date_with_structural_guard", "2026-12-07", "2026-12-14", "reject"
        )
    }
    if period is not None:
        cfg["period"] = period
    return cfg


def make_records(**overrides):
    base = dict(material_id="M1", week_key="2026-12-14", qty=3, period="2026-12-07", source_row=2)
    base.update(overrides)
    return [InputRecord(**base)]


def test_validation_result_shape():
    r = ValidationResult(True, (), ("w",))
    assert r.ok is True and r.errors == () and r.warnings == ("w",)


def test_ok_path():
    r = validate(make_ctb(), make_records(), make_config(period="2026-12-07"))
    assert r.ok is True and r.errors == () and r.warnings == ()


def test_missing_material_is_warning_not_error():
    r = validate(make_ctb(), make_records(material_id="UNKNOWN"), make_config())
    assert r.ok is True and r.errors == ()
    assert any("UNKNOWN" in w for w in r.warnings)


def test_period_mismatch_with_config_is_error():
    r = validate(make_ctb(), make_records(), make_config(period="2026-12-14"))
    assert r.ok is False and any("期次" in e for e in r.errors)


def test_inconsistent_periods_are_error():
    records = make_records() + make_records(period="2026-12-14", source_row=3)
    r = validate(make_ctb(), records, make_config())
    assert r.ok is False and any("期次不一致" in e for e in r.errors)


def test_empty_period_is_error():
    r = validate(make_ctb(), make_records(period=""), make_config())
    assert r.ok is False and any("期次为空" in e for e in r.errors)


def test_negative_qty_is_error():
    r = validate(make_ctb(), make_records(qty=-1), make_config())
    assert r.ok is False and any("数量非法" in e for e in r.errors)


def test_float_qty_is_error():
    r = validate(make_ctb(), make_records(qty=2.5), make_config())
    assert r.ok is False and any("数量非法" in e for e in r.errors)


def test_qty_zero_and_float_integer_ok():
    assert validate(make_ctb(), make_records(qty=0), make_config()).ok is True
    assert validate(make_ctb(), make_records(qty=3.0), make_config()).ok is True


def test_bad_boundary_mode_is_error():
    bad = LockBoundaryRule("config_date", "2026-12-07", "2026-12-14", "reject")
    r = validate(make_ctb(), make_records(), make_config(lock_rule=bad))
    assert r.ok is False and any("模式非法" in e for e in r.errors)


def test_bad_boundary_date_is_error():
    bad = LockBoundaryRule("config_date_with_structural_guard", "not-a-date", "2026-12-14", "reject")
    r = validate(make_ctb(), make_records(), make_config(lock_rule=bad))
    assert r.ok is False and any("locked_through" in e for e in r.errors)


def test_writable_from_not_later_than_locked_through_is_error():
    bad = LockBoundaryRule("config_date_with_structural_guard", "2026-12-07", "2026-12-07", "reject")
    r = validate(make_ctb(), make_records(), make_config(lock_rule=bad))
    assert r.ok is False and any("必须晚于" in e for e in r.errors)


def test_writable_from_earlier_than_structural_boundary_is_error():
    bad = LockBoundaryRule("config_date_with_structural_guard", "2026-12-01", "2026-12-06", "reject")
    r = validate(make_ctb(), make_records(), make_config(lock_rule=bad))
    assert r.ok is False and any("结构边界" in e for e in r.errors)


def test_writable_from_later_than_structural_boundary_ok():
    rule = LockBoundaryRule("config_date_with_structural_guard", "2026-12-10", "2026-12-21", "reject")
    r = validate(make_ctb(), make_records(), make_config(lock_rule=rule))
    assert r.ok is True and r.errors == ()


def test_no_lock_rule_is_error():
    r = validate(make_ctb(), make_records(), {})
    assert r.ok is False and any("lock_rule" in e for e in r.errors)


def test_no_weeks_is_error():
    r = validate(make_ctb(weeks=[]), make_records(), make_config())
    assert r.ok is False and any("无周列" in e for e in r.errors)


def test_ctb_parser_warnings_are_preserved():
    r = validate(make_ctb(warnings=["外部引用已跳过"]), make_records(), make_config())
    assert r.ok is True and any("外部引用已跳过" in w for w in r.warnings)


def test_all_errors_collected_not_raise():
    records = make_records(material_id="UNKNOWN", qty=-5, period="") + make_records(period="2026-12-14", source_row=3)
    r = validate(make_ctb(), records, make_config(period="2026-12-14"))
    # 期次不一致 + 空期次不匹配 + 空期次 + 非法数量：全部收集，不抛异常。
    assert r.ok is False and len(r.errors) >= 4
    assert any("UNKNOWN" in w for w in r.warnings)  # material issue stays warning


def test_does_not_mutate_inputs():
    ctb = make_ctb()
    records = make_records(material_id="UNKNOWN", qty=-1)
    config = make_config(period="2026-12-07")
    before = copy.deepcopy((ctb, records, config))
    validate(ctb, records, config)
    assert (ctb, records, config) == before


def test_config_as_attribute_object():
    from types import SimpleNamespace
    rule = LockBoundaryRule("config_date_with_structural_guard", "2026-12-07", "2026-12-14", "reject")
    cfg = SimpleNamespace(lock_rule=rule, period="2026-12-07")
    r = validate(make_ctb(), make_records(), cfg)
    assert r.ok is True and r.errors == ()


# ------------------------------ T2: validator accepts both mode enums ------------------------------

def test_derive_mode_with_null_dates_passes_static_validation():
    """Validator only checks the enum; the parser owns boundary resolution."""
    rule = LockBoundaryRule("derive_from_today", None, None, "reject")
    r = validate(make_ctb(), make_records(), make_config(lock_rule=rule))
    assert r.ok is True and r.errors == ()


def test_derive_mode_with_bad_date_still_reported():
    rule = LockBoundaryRule("derive_from_today", "not-a-date", None, "reject")
    r = validate(make_ctb(), make_records(), make_config(lock_rule=rule))
    assert r.ok is False and any("locked_through" in e for e in r.errors)


@pytest.mark.parametrize("mode", ["config_date", "", "derive", "config_date_with_structural_guard_v2"])
def test_other_mode_strings_rejected(mode):
    rule = LockBoundaryRule(mode, "2026-12-07", "2026-12-14", "reject")
    r = validate(make_ctb(), make_records(), make_config(lock_rule=rule))
    assert r.ok is False and any("模式非法" in e for e in r.errors)

