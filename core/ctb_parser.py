"""Read-only CTB / Input parsers (contract v1.8 §2.1, §2.7.1). No writes, no business rules."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from zipfile import BadZipFile

import openpyxl
from openpyxl.utils import column_index_from_string, get_column_letter
from openpyxl.utils.exceptions import InvalidFileException
from openpyxl.worksheet.formula import ArrayFormula

from core.models import (
    CtbModel,
    CtbParseConfig,
    InputParseConfig,
    InputRecord,
    MaterialBlock,
    WeekColumn,
)


class CTBError(Exception):
    """Base for all typed parser errors; callers never see a bare Exception."""


class CTBFileNotFoundError(CTBError):
    pass


class CTBParseError(CTBError):
    pass


class InvalidInputError(CTBError):
    pass


_EXTERNAL_REF = re.compile(r"\[\d+\]")
_DAY_FORMULA = re.compile(r"=([A-Z]+)(\d+)\+7$")
_CJK = re.compile(r"[\u4e00-\u9fff]")
_DATE_FORMATS = ("%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d", "%Y-%m-%d")


def _as_date(value, fmt: str) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if value is None or isinstance(value, bool):
        return None
    try:
        return datetime.strptime(str(value).strip(), fmt).date()
    except ValueError:
        return None


def _as_datetime(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip()
    for candidate in (text, *[text[: len(f) + 4] for f in _DATE_FORMATS]):
        try:
            return datetime.fromisoformat(candidate).date()
        except ValueError:
            pass
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    return None


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _is_formula(value) -> bool:
    return isinstance(value, (ArrayFormula,)) or (
        isinstance(value, str) and value.startswith("=")
    )


def _open(path: str | Path, *, data_only: bool):
    p = Path(path)
    if not p.is_file():
        raise CTBFileNotFoundError(f"file not found: {p}")
    try:
        return openpyxl.load_workbook(p, data_only=data_only)
    except (OSError, BadZipFile, InvalidFileException, ValueError, TypeError, KeyError) as exc:
        raise CTBParseError(f"cannot open workbook {p}: {exc}") from exc


def _sheet(wb, name: str | None):
    if name is None:
        return wb.worksheets[0]
    if name not in wb.sheetnames:
        raise CTBParseError(f"sheet not found: {name!r}")
    return wb[name]


def _has_external_ref(ws) -> bool:
    for row in ws.iter_rows():
        for cell in row:
            if _is_formula(cell.value) and _EXTERNAL_REF.search(
                cell.value.text if isinstance(cell.value, ArrayFormula) else str(cell.value)
            ):
                return True
    return False


def _week_columns(ws, header_row: int, first_col: int, fmt: str) -> list[tuple[int, date, str]]:
    """First literal date header, then chained '=<prev><row>+7' formulas (or literals)."""
    first_col_date = None
    for c in range(first_col, ws.max_column + 1):
        d = _as_date(ws.cell(header_row, c).value, fmt)
        if d is not None:
            first_col_date = (c, _monday(d))
            break
    if first_col_date is None:
        raise CTBParseError(f"no week date header found in row {header_row}")

    result = [
        (
            first_col_date[0],
            first_col_date[1],
            str(ws.cell(header_row, first_col_date[0]).value),
        )
    ]
    prev_date = first_col_date[1]
    for c in range(first_col_date[0] + 1, ws.max_column + 1):
        raw = ws.cell(header_row, c).value
        d = _as_date(raw, fmt)
        if d is not None:
            prev_date = _monday(d)
            result.append((c, prev_date, str(raw)))
            continue
        match = _DAY_FORMULA.fullmatch(str(raw).strip()) if isinstance(raw, str) else None
        if (
            match
            and int(match.group(2)) == header_row
            and column_index_from_string(match.group(1)) == c - 1
        ):
            prev_date += timedelta(days=7)
            result.append((c, prev_date, str(raw)))
            continue
        break
    return result


def _latest_sheet(wb, config: CtbParseConfig):
    best = None
    for ws in wb.worksheets:
        try:
            weeks = _week_columns(ws, config.header_row, config.material_col + 1, config.week_header_format)
        except CTBParseError:
            continue
        last = max(m for _, m, _ in weeks)
        if best is None or last > best[1]:
            best = (ws.title, last)
    if best is None:
        raise CTBParseError("no sheet with a recognizable week header")
    return best[0]


def _lock_dates(config: CtbParseConfig, *, today: str | None = None) -> tuple[date, date]:
    """Resolve the authoritative lock boundary. The only mode branch in the repo."""
    rule = config.lock_rule
    if rule.mode == "config_date_with_structural_guard":
        try:
            locked_through = date.fromisoformat(rule.locked_through)
            writable_from = date.fromisoformat(rule.writable_from)
        except (TypeError, ValueError) as exc:
            raise InvalidInputError(f"invalid lock boundary dates: {exc}") from exc
        if writable_from <= locked_through:
            raise InvalidInputError("writable_from must be later than locked_through")
        return locked_through, writable_from

    if rule.mode == "derive_from_today":
        if config.period is None:
            raise InvalidInputError("derive_from_today requires config.period (no guessing)")
        if rule.locked_through is not None or rule.writable_from is not None:
            raise InvalidInputError(
                "derive_from_today requires locked_through/writable_from to be None"
            )
        try:
            period_floor = date.fromisoformat(config.period) + timedelta(days=7)
            today_date = date.today() if today is None else date.fromisoformat(today)
        except (TypeError, ValueError) as exc:
            raise InvalidInputError(f"invalid period or today: {exc}") from exc
        writable_from = max(period_floor, _monday(today_date))
        return writable_from - timedelta(days=7), writable_from

    if rule.mode == "period_first_week":
        # v1.11: the first week of the new period (period itself) is writable,
        # everything before it is locked. today is ignored (period must come from CLI/manifest).
        if config.period is None:
            raise InvalidInputError("period_first_week requires config.period (no guessing)")
        if rule.locked_through is not None or rule.writable_from is not None:
            raise InvalidInputError(
                "period_first_week requires locked_through/writable_from to be None"
            )
        try:
            first_week = date.fromisoformat(config.period)
        except (TypeError, ValueError) as exc:
            raise InvalidInputError(f"invalid period: {exc}") from exc
        if first_week.weekday() != 0:
            raise InvalidInputError(
                f"period_first_week requires period to be a Monday, got {config.period!r}"
            )
        return first_week - timedelta(days=7), first_week

    raise InvalidInputError(f"unsupported lock mode: {rule.mode!r}")


def _cell_value(formula_cell, cached_cell, week_key: str, warnings: list[str], where: str) -> float:
    """Current numeric value; formula-ness is decided by the data_only=False pass."""
    fv = formula_cell.value
    cv = cached_cell.value
    if _is_formula(fv):
        if cv is None:
            return 0.0
        value = cv
    else:
        value = fv
        if value is None or (isinstance(value, str) and not value.strip()):
            return 0.0
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        warnings.append(f'INVALID_INPUT_ROW {where} week={week_key}: non-numeric value {value!r}')
        return 0.0
    if float(value) < 0:
        warnings.append(f'INVALID_INPUT_ROW {where} week={week_key}: negative value {value!r}')
    return float(value)


def load_ctb(path: str | Path, config: CtbParseConfig, *, today: str | None = None) -> CtbModel:
    """Parse CTB demand blocks. Both workbook loads are read-only; never saves."""
    locked_through, writable_from = _lock_dates(config, today=today)
    wbf = _open(path, data_only=False)
    wbv = _open(path, data_only=True)
    try:
        sheet_name = config.sheet_name or _latest_sheet(wbf, config)
        wsf = _sheet(wbf, sheet_name)
        wsv = _sheet(wbv, sheet_name)
        if _has_external_ref(wsf):
            raise CTBParseError(
                f"sheet {sheet_name!r} contains external workbook references; refused as data source"
            )
        weeks = _week_columns(
            wsf, config.header_row, config.material_col + 1, config.week_header_format
        )
        label_col = weeks[0][0] + config.demand_marker.label_col_offset
        if label_col < 1:
            raise CTBParseError("derived demand label column is outside the sheet")
        demand_rows = [
            r
            for r in range(1, wsf.max_row + 1)
            if wsf.cell(r, label_col).value == config.demand_marker.value
        ]
        if not demand_rows:
            raise CTBParseError(f"no {config.demand_marker.value!r} rows found in sheet {sheet_name!r}")

        warnings: list[str] = []
        first_literals: dict[str, date] = {}
        raw_blocks: list[tuple[str, int, dict[str, float]]] = []
        for row in demand_rows:
            material_id = str(wsf.cell(row, config.material_col).value or "").strip()
            if not material_id:
                warnings.append(f"INVALID_INPUT_ROW row={row}: empty material id")
                continue
            first_literal = None
            values: dict[str, float] = {}
            for col, monday, _ in weeks:
                week_key = monday.isoformat()
                fv = wsf.cell(row, col).value
                if first_literal is None and fv is not None and not _is_formula(fv) and str(fv).strip():
                    first_literal = monday
                values[week_key] = _cell_value(
                    wsf.cell(row, col),
                    wsv.cell(row, col),
                    week_key,
                    warnings,
                    f"{sheet_name}!{get_column_letter(col)}{row}",
                )
            if first_literal is None:
                warnings.append(
                    f"ALL_FORMULA_MATERIAL material={material_id} row={row}: "
                    "Demand 行全公式，整行锁定，不得回退全可写"
                )
            else:
                first_literals[material_id] = first_literal
            raw_blocks.append((material_id, row, values))

        structural_boundary = max(first_literals.values()) if first_literals else None
        if structural_boundary is not None and writable_from < structural_boundary:
            raise InvalidInputError(
                f"writable_from {writable_from} < structural_boundary {structural_boundary}; "
                "INVALID_INPUT, zero writes"
            )

        counts = Counter(material_id for material_id, _, _ in raw_blocks)
        materials = {
            material_id: MaterialBlock(
                material_id=material_id,
                demand_row=row,
                week_values=values,
                is_ambiguous=counts[material_id] > 1,
            )
            for material_id, row, values in raw_blocks
        }
        return CtbModel(
            sheet_name=sheet_name,
            weeks=[
                WeekColumn(
                    index=col,
                    week_key=monday.isoformat(),
                    raw_header=raw,
                    is_locked=monday < writable_from,
                )
                for col, monday, raw in weeks
            ],
            materials=materials,
            header_row=config.header_row,
            material_col=config.material_col,
            warnings=warnings,
            writable_from=writable_from.isoformat(),
            lock_mode=config.lock_rule.mode,
        )
    finally:
        wbf.close()
        wbv.close()


def _derive_period_from_sheet(ws, config: InputParseConfig) -> str:
    for row in range(1, min(ws.max_row, 10) + 1):
        d = _as_date(ws.cell(row, config.day_col_start).value, config.day_header_format)
        if d is not None:
            return _monday(d).isoformat()

    pub_col = pub_header_row = None
    for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 10)):
        for cell in row:
            if isinstance(cell.value, str) and "发布时间" in cell.value:
                pub_col, pub_header_row = cell.column, cell.row
                break
        if pub_col is not None:
            break
    if pub_col is not None:
        for row in range(pub_header_row + 1, ws.max_row + 1):
            d = _as_datetime(ws.cell(row, pub_col).value)
            if d is not None:
                return _monday(d).isoformat()
    raise InvalidInputError(
        "cannot derive period: no day-grid first column and no 发布时间 value"
    )


def derive_period(input_path: str | Path, config: InputParseConfig) -> str:
    """ISO Monday from Input day grid, falling back to 发布时间. Pure read-only."""
    wb = _open(input_path, data_only=True)
    try:
        return _derive_period_from_sheet(_sheet(wb, config.sheet_name), config)
    finally:
        wb.close()


def load_input(path: str | Path, config: InputParseConfig) -> list[InputRecord]:
    """Take only take_types rows; aggregate day cells by Monday week. No writes."""
    wb = _open(path, data_only=True)
    try:
        ws = _sheet(wb, config.sheet_name)
        period = _derive_period_from_sheet(ws, config)

        header_row = None
        day_dates: dict[int, date] = {}
        for row in range(1, min(ws.max_row, 10) + 1):
            candidates = {
                col: _as_date(ws.cell(row, col).value, config.day_header_format)
                for col in range(config.day_col_start, config.day_col_end + 1)
            }
            candidates = {col: d for col, d in candidates.items() if d is not None}
            if candidates:
                header_row, day_dates = row, candidates
                break
        if header_row is None:
            return []

        # v1.12 按人需求：表头含 person_header_keywords 的列里写了中文姓名，
        # 该行也算一条要货（与 take_types 行合并，按 物料+周 汇总）。
        person_col = None
        for row in range(1, min(ws.max_row, 10) + 1):
            for col in range(1, ws.max_column + 1):
                v = ws.cell(row, col).value
                if isinstance(v, str) and any(
                    k in v for k in (getattr(config, "person_header_keywords", ()) or ())
                ):
                    person_col = col
                    break
            if person_col is not None:
                break

        records: list[InputRecord] = []
        for row in range(header_row + 1, ws.max_row + 1):
            type_value = str(ws.cell(row, config.type_col).value or "").strip()
            is_take = type_value in config.take_types
            is_person = person_col is not None and bool(
                _CJK.search(str(ws.cell(row, person_col).value or ""))
            )
            if not (is_take or is_person):
                continue
            material_id = str(ws.cell(row, config.material_col).value or "").strip()
            if not material_id:
                raise InvalidInputError(f"INVALID_INPUT_ROW row={row}: empty material id")
            buckets: dict[str, float] = defaultdict(float)
            for col, day in day_dates.items():
                raw = ws.cell(row, col).value
                if raw is None or (isinstance(raw, str) and not raw.strip()):
                    continue
                if isinstance(raw, bool) or not isinstance(raw, (int, float)):
                    raise InvalidInputError(
                        f"INVALID_INPUT_ROW row={row} {get_column_letter(col)}: non-numeric {raw!r}"
                    )
                if float(raw) < 0 or float(raw) != int(raw):
                    raise InvalidInputError(
                        f"INVALID_INPUT_ROW row={row} {get_column_letter(col)}: "
                        f"not a non-negative integer {raw!r}"
                    )
                buckets[_monday(day).isoformat()] += float(raw)
            for week_key in sorted(buckets):
                records.append(
                    InputRecord(
                        material_id=material_id,
                        week_key=week_key,
                        qty=buckets[week_key],
                        period=period,
                        source_row=row,
                    )
                )
        return records
    finally:
        wb.close()
