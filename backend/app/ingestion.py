import csv
import re
from io import BytesIO, TextIOWrapper
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd

from .config import get_settings


class DataIssue(ValueError):
    pass


# Aliases are exact normalized header matches.
ALIASES = {
    "date": ("date", "transaction date", "order date", "invoice date", "sale date", "expense date", "reporting date", "month", "snapshot date", "attendance date"),
    "revenue": ("revenue", "total revenue", "invoice amount", "net sales", "sales", "sales amount", "sale amount"),
    "expense": ("expense", "expenses", "total expense", "total expenses", "expense amount", "operating expense", "total cost"),
    "cogs": ("cogs", "cost of goods sold", "direct cost"),
    "profit": ("profit", "net profit", "net income"),
    "order": ("order id", "transaction id", "invoice id", "invoice number"),
    "customer": ("customer id", "customer number", "client id", "customer", "buyer id"),
    "product": ("product", "product name", "product id", "sku", "item", "item name"),
    "category": ("category", "product category", "expense category", "cost category"),
    "region": ("region", "territory", "market", "country", "location"),
    "department": ("department", "team", "cost center"),
    "employee": ("employee id", "employee name", "employee", "staff id"),
    "salary": ("salary", "base salary", "wages"),
    "attendance": ("attendance", "attendance rate", "days attended"),
    "stock": ("stock", "stock level", "inventory on hand", "stock on hand", "quantity on hand"),
    "reorder": ("reorder level", "low stock threshold", "minimum stock"),
    "quantity": ("quantity", "units", "units sold", "sales quantity", "demand"),
    "campaign": ("campaign", "campaign name", "campaign id"),
    "spend": ("marketing spend", "ad spend", "marketing expenses", "campaign cost"),
    "conversions": ("conversions", "conversion count"),
    "visits": ("visits", "clicks", "sessions"),
    "acquired": ("new customers", "customers acquired", "acquisitions"),
    "attributed": ("attributed revenue", "campaign revenue"),
    "currency": ("currency", "currency code"),
    "segment": ("segment", "customer segment", "business segment"),
    "movement": ("stock movement", "inventory movement", "net movement"),
    "churn": ("churn", "churned", "is churned", "customer churned"),
}
NUMERIC = {"revenue", "expense", "cogs", "profit", "salary", "attendance", "stock", "reorder", "quantity",
           "spend", "conversions", "visits", "acquired", "attributed", "movement"}
MONEY = {"revenue", "expense", "cogs", "profit", "salary", "spend", "attributed"}
LOOKUP = {alias: role for role, values in ALIASES.items() for alias in values}
DATE_VALUE = r"\d{4}[-/]\d{1,2}(?:[-/]\d{1,2})?(?:[ T].*)?|\d{1,2}[-/]\d{1,2}[-/]\d{4}|\d{1,2}[ -][A-Za-z]{3,9}[ -]\d{4}"
NUMBER_VALUE = r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})+,\d{3}|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?|[+-]?\.\d+"
CURRENCY_MARKER = r"([\$€£₹]|(?i:INR\b|Rs\.(?=\s*\d)|Rs\b))"


def normalized(name):
    return re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()


def parse_file(data, name, sheet):
    limits = get_settings()
    suffix = Path(name).suffix.lower()
    source = BytesIO(data)
    sheets = []
    if suffix == ".csv":
        rows = []
        try:
            with TextIOWrapper(source, encoding="utf-8-sig", newline="") as csv_file:
                reader = csv.reader(csv_file, strict=True)
                for row in reader:
                    if not row:
                        continue
                    if len(row) > limits.max_columns or len(rows) > limits.max_rows:
                        raise DataIssue(f"Files are limited to {limits.max_rows:,} rows and {limits.max_columns} columns.")
                    if rows and len(row) != len(rows[0]):
                        raise DataIssue(f"CSV row ending on line {reader.line_num} has a different number of fields than the header.")
                    rows.append(row)
        except (csv.Error, UnicodeError) as exc:
            raise DataIssue("Use a valid UTF-8 CSV file or an Excel workbook.") from exc
        frame = pd.DataFrame(rows, dtype="string")
    elif suffix in {".xls", ".xlsx"}:
        if suffix == ".xlsx":
            with ZipFile(source) as archive:
                if len(archive.infolist()) > 2_000 or sum(item.file_size for item in archive.infolist()) > 80_000_000:
                    raise DataIssue("The expanded workbook exceeds the processing limit.")
            source.seek(0)
        with pd.ExcelFile(source, engine="openpyxl" if suffix == ".xlsx" else "xlrd") as workbook:
            sheets = workbook.sheet_names
            if not sheets or (sheet and sheet not in sheets):
                raise DataIssue("Select an available worksheet.")
            frame = workbook.parse(sheet or sheets[0], header=None, dtype="string", keep_default_na=False, nrows=limits.max_rows + 2)
    else:
        raise DataIssue("Use a CSV, XLS or XLSX file.")
    if len(frame) < 2 or frame.shape[1] == 0:
        raise DataIssue("A header and at least one data row are required.")
    if len(frame) > limits.max_rows + 1 or frame.shape[1] > limits.max_columns:
        raise DataIssue(f"Files are limited to {limits.max_rows:,} rows and {limits.max_columns} columns.")
    names = [str(value).strip() for value in frame.iloc[0].fillna("")]
    if any(not value or len(value) > 128 for value in names) or len(set(names)) != len(names):
        raise DataIssue("Column headers must be non-empty, unique and at most 128 characters.")
    frame = frame.iloc[1:].reset_index(drop=True)
    frame.columns = names
    return frame, sheets


def number_values(raw):
    stripped = raw.str.replace(r"^\((.*)\)$", r"-\1", regex=True)
    stripped = stripped.str.replace(r"^([+-]?)" + CURRENCY_MARKER + r"\s*", r"\1", regex=True)
    return pd.to_numeric(stripped.where(stripped.str.fullmatch(NUMBER_VALUE)).str.replace(",", ""), errors="coerce").replace([np.inf, -np.inf], np.nan)


def date_values(raw, day_first):
    eligible = raw.where(raw.str.fullmatch(DATE_VALUE))
    if day_first is None:
        parts = eligible.str.extract(r"^(\d{1,2})[-/](\d{1,2})[-/]\d{4}$").astype("Int64")
        ambiguous = parts[0].between(1, 12) & parts[1].between(1, 12) & parts[0].ne(parts[1])
        eligible = eligible.mask(ambiguous.fillna(False))
    year_first = eligible.str.match(r"^\d{4}[-/]", na=False)
    iso = pd.to_datetime(eligible.where(year_first), format="mixed", errors="coerce", utc=True)
    other = pd.to_datetime(eligible.where(~year_first), format="mixed", dayfirst=bool(day_first), errors="coerce", utc=True)
    return iso.combine_first(other).dt.tz_convert(None)


def clean(data, name, overrides, options):
    raw, sheets = parse_file(data, name, options.get("sheet"))
    unknown = set(overrides.values()) - set(raw.columns) - {None}
    if unknown:
        raise DataIssue("Mappings refer to columns absent from this worksheet.")
    frame = raw.apply(lambda values: values.str.strip().mask(lambda v: v.eq("")))
    trimmed = int((raw.ne(frame) & raw.notna() & raw.ne("")).fillna(False).sum().sum())
    duplicates = frame.duplicated()
    selected = ~duplicates if options.get("drop_duplicates") else pd.Series(True, index=frame.index)
    source = frame.loc[selected].copy()
    groups = {}
    for column in source:
        if role := LOOKUP.get(normalized(column)):
            groups.setdefault(role, []).append(column)
    mappings = {role: values[0] for role, values in groups.items() if len(values) == 1}
    mappings.update(overrides)
    mappings = {role: column for role, column in mappings.items() if column is not None}
    schema, issues = [], []
    currency_hints = {}
    invalid_rows = pd.Series(False, index=source.index)
    if trimmed:
        issues.append({"type": "Whitespace normalized", "count": trimmed})
    if duplicates.any():
        issues.append({"type": "Duplicate records", "count": int(duplicates.sum()), "removed": bool(options.get("drop_duplicates"))})
    if blanks := int(source.isna().sum().sum()):
        issues.append({"type": "Missing cells retained", "count": blanks})
    for role, candidates in groups.items():
        if len(candidates) > 1 and role not in overrides:
            issues.append({"type": "Ambiguous mapping", "column": role, "candidates": candidates})
    for column in source:
        values = source[column]
        count = int(values.count())
        roles = {role for role, value in mappings.items() if value == column}
        is_identifier = normalized(column).split()[-1:] in (["id"], ["sku"], ["code"]) or bool(roles & {"order", "customer", "employee"})
        numeric = number_values(values)
        dates = date_values(values, options.get("day_first"))
        lowered = values.str.lower()
        boolean = lowered.map({"true": True, "false": False, "yes": True, "no": False, "1": True, "0": False})
        kind, parsed = "text", values
        if "date" in roles or (not roles and count and dates.count() / count >= 0.9):
            kind, parsed = "date", dates
        elif roles & NUMERIC or (not is_identifier and not roles and count and numeric.count() / count >= 0.9):
            currency_like = bool(roles & MONEY) or values.str.extract(CURRENCY_MARKER, expand=False).notna().any()
            kind, parsed = ("currency" if currency_like else "numeric"), numeric
        elif "churn" in roles or (not roles and count and lowered.dropna().isin(["true", "false", "yes", "no"]).all()):
            kind, parsed = "boolean", boolean.astype("boolean")
        elif is_identifier:
            kind = "identifier"
        elif column in mappings.values() or (count and values.nunique() <= max(5, count * 0.2)):
            kind = "category"
        invalid = values.notna() & parsed.isna()
        if kind == "currency":
            markers = set(values.str.extract(CURRENCY_MARKER, expand=False).dropna())
            symbols = sorted({"₹" if marker.lower() in {"inr", "rs", "rs."} else marker for marker in markers})
            if symbols:
                currency_hints[column] = symbols
        invalid_rows |= invalid
        if invalid.any():
            issues.append({"type": f"Invalid {kind} values", "column": column, "count": int(invalid.sum()),
                           "rows": [int(i) + 2 for i in invalid[invalid].index[:10]]})
        schema.append({"name": column, "type": kind, "missing": int(values.isna().sum()),
                       "invalid": int(invalid.sum()), "distinct": int(values.nunique())})
        source[column] = parsed
    complete = ~(invalid_rows | frame.loc[selected].isna().any(axis=1) | duplicates.loc[selected])
    source = source.reset_index(drop=True)
    quality = {"rows": len(raw), "processed": len(source), "valid": int(complete.sum()),
               "duplicates": int(duplicates.sum()), "missing": blanks,
               "invalid": int(invalid_rows.sum()), "score": round(100 * complete.sum() / len(raw), 1),
               "issues": issues, "sheets": sheets, "sheet": options.get("sheet") or (sheets[0] if sheets else None),
               "currency_hints": currency_hints}
    return source, schema, mappings, quality
