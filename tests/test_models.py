"""core.models must mirror API_CONTRACTS.md v1.10 §1.1–§1.9 verbatim.

No business logic here — only structural assertions on field sets, type
annotations, the frozen exception, and the absence of methods/properties.

v1.10 (PD G1 freeze): new fields carry contract-specified defaults; all other
fields must remain defaultless. RollForwardRules has no lock_mode (G2).
"""
import dataclasses

import core.models as m

# (class, [(field, annotation-as-written-in-contract), ...])
# Annotation strings are compared verbatim against the contract text.
SPEC = {
    "WeekColumn": [("index", "int"), ("week_key", "str"), ("raw_header", "str"), ("is_locked", "bool")],
    "MaterialBlock": [("material_id", "str"), ("demand_row", "int"), ("week_values", "dict[str, float]"), ("is_ambiguous", "bool")],
    "CtbModel": [("sheet_name", "str"), ("weeks", "list[WeekColumn]"), ("materials", "dict[str, MaterialBlock]"), ("header_row", "int"), ("material_col", "int"), ("warnings", "list[str]"), ("writable_from", "str"), ("lock_mode", "str")],
    "InputRecord": [("material_id", "str"), ("week_key", "str"), ("qty", "float"), ("period", "str"), ("source_row", "int")],
    "WriteOp": [("material_id", "str"), ("row", "int"), ("col", "int"), ("week_key", "str"), ("old_value", "float"), ("new_value", "float"), ("reason", "str")],
    "Conflict": [("material_id", "str"), ("kind", "str"), ("week_key", "str | None"), ("detail", "str"), ("source_row", "int | None")],
    "ZeroCell": [("sheet", "str"), ("row", "int"), ("col", "int"), ("material", "str"), ("week", "str")],
    "RollForwardPlan": [("write_ops", "tuple[WriteOp, ...]"), ("zero_cells", "tuple[ZeroCell, ...]"), ("conflicts", "tuple[Conflict, ...]"), ("untouched_materials", "tuple[str, ...]"), ("processed_materials", "tuple[str, ...]"), ("notes", "tuple[str, ...]")],
    "RunReport": [("run_id", "str"), ("status", "str"), ("input_path", "str"), ("ctb_path", "str"), ("output_path", "str | None"), ("report_dir", "str | None"), ("period", "str"), ("period_source", "str"), ("changes", "list[WriteOp]"), ("zero_skipped_count", "int"), ("conflicts", "list[Conflict]"), ("untouched", "list[str]"), ("validation_errors", "list[str]"), ("started_at", "str"), ("finished_at", "str"), ("writable_from", "str"), ("lock_mode", "str"), ("base_path_used", "str | None")],
    "CtbParseConfig": [("sheet_name", "str | None"), ("header_row", "int"), ("material_col", "int"), ("week_header_format", "str"), ("demand_marker", "DemandMarker"), ("lock_rule", "LockBoundaryRule"), ("period", "str | None")],
    "DemandMarker": [("label_col_offset", "int"), ("value", "str"), ("group_size", "int")],
    "LockBoundaryRule": [("mode", "str"), ("locked_through", "str | None"), ("writable_from", "str | None"), ("on_missing", "str")],
    "InputParseConfig": [("sheet_name", "str | None"), ("material_col", "int"), ("type_col", "int"), ("total_col", "int"), ("day_col_start", "int"), ("day_col_end", "int"), ("day_header_format", "str"), ("take_types", "frozenset[str]"), ("period_from", "str"), ("person_header_keywords", "tuple[str, ...]")],
    "RollForwardRules": [("direction", "str"), ("week_start", "str"), ("boundary_overflow", "str"), ("allow_zero_write", "bool"), ("require_integer", "bool"), ("take_type", "str"), ("scope", "str")],
    "RunRecord": [("key", "str"), ("run_id", "str"), ("input_sha256", "str"), ("ctb_sha256", "str"), ("period", "str"), ("module", "str"), ("module_version", "str"), ("status", "str"), ("started_at", "str"), ("finished_at", "str"), ("output_path", "str | None"), ("report_dir", "str | None"), ("forced", "bool"), ("force_reason", "str | None"), ("retry_of", "str | None"), ("period_source", "str")],
}

# v1.10：只有这些字段带默认值，值与契约逐字一致（§1.8 / §2.6.1）。
DEFAULT_FIELDS = {
    ("CtbModel", "writable_from"): "",
    ("CtbModel", "lock_mode"): "",
    ("RunReport", "writable_from"): "",
    ("RunReport", "lock_mode"): "",
    ("RunReport", "base_path_used"): None,
    ("CtbParseConfig", "period"): None,
    ("RollForwardRules", "scope"): "input_present_only",
    ("InputParseConfig", "person_header_keywords"): ("要货人",),
}


def test_exact_class_set():
    exported = {n for n, o in vars(m).items() if isinstance(o, type) and o.__module__ == m.__name__}
    assert exported == set(SPEC), exported ^ set(SPEC)


def test_fields_and_annotations_verbatim():
    # Resolved hints reproduce the contract's written form on Python 3.11+
    # (PEP 604 unions, builtin generics) — compared as strings, verbatim.
    for cls_name, fields in SPEC.items():
        cls = getattr(m, cls_name)
        # f.type is the verbatim annotation string thanks to
        # `from __future__ import annotations` in core.models.
        actual = [(f.name, f.type) for f in dataclasses.fields(cls)]
        assert actual == fields, (cls_name, actual)


def test_frozen_exception_only_ctb_model():
    for cls_name in SPEC:
        params = getattr(m, cls_name).__dataclass_params__
        assert params.frozen is (cls_name != "CtbModel"), cls_name


def test_only_v110_fields_have_defaults():
    for cls_name in SPEC:
        for f in dataclasses.fields(getattr(m, cls_name)):
            key = (cls_name, f.name)
            if key in DEFAULT_FIELDS:
                assert f.default is not dataclasses.MISSING, key
                assert f.default == DEFAULT_FIELDS[key], (key, f.default)
                assert f.default_factory is dataclasses.MISSING, key
            else:
                assert f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING, key


def test_no_methods_or_properties():
    allowed = {"__dataclass_fields__", "__dataclass_params__", "__dict__", "__weakref__", "__match_args__"}
    for cls_name in SPEC:
        cls = getattr(m, cls_name)
        for attr, val in vars(cls).items():
            if attr in allowed or attr.startswith("__"):
                continue
            assert not callable(val) and not isinstance(val, property), (cls_name, attr)


def test_lock_boundary_mode_has_no_alias_or_default():
    f = {f.name: f for f in dataclasses.fields(m.LockBoundaryRule)}["mode"]
    # Bare str field, no default, no validation logic accepting an alias:
    # the canonical value is supplied by the config layer, not the model.
    assert f.type == "str" and f.default is dataclasses.MISSING
    assert "__post_init__" not in vars(m.LockBoundaryRule)


def test_no_lock_mode_on_roll_forward_rules():
    # v1.10 G2：全仓只有一处 mode 真值（LockBoundaryRule.mode），
    # RollForwardRules 不得再存一份 lock_mode。
    names = {f.name for f in dataclasses.fields(m.RollForwardRules)}
    assert "lock_mode" not in names
