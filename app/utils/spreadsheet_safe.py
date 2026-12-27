"""Neutralize spreadsheet formula injection in CSV and Excel exports."""

from __future__ import annotations

import csv
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Iterable

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_spreadsheet_value(value: Any) -> Any:
    """Return *value* unchanged for numbers; prefix dangerous text with an apostrophe."""
    if value is None or isinstance(value, (bool, int, float, Decimal, datetime, date)):
        return value
    text = value if isinstance(value, str) else str(value)
    if text[:1] in _FORMULA_PREFIXES:
        return "'" + text
    return text if not isinstance(value, str) else value


def sanitize_csv_row(row: Iterable[Any]) -> list:
    return [sanitize_spreadsheet_value(cell) for cell in row]


class SafeCsvWriter:
    """csv.writer wrapper that sanitizes every cell."""

    def __init__(self, writer):
        self._writer = writer

    def writerow(self, row):
        return self._writer.writerow(sanitize_csv_row(row))

    def writerows(self, rows):
        for row in rows:
            self.writerow(row)

    def __getattr__(self, name):
        return getattr(self._writer, name)


class SafeCsvDictWriter:
    """csv.DictWriter wrapper that sanitizes every cell."""

    def __init__(self, writer):
        self._writer = writer

    def writeheader(self):
        return self._writer.writeheader()

    def writerow(self, rowdict):
        safe = {key: sanitize_spreadsheet_value(value) for key, value in rowdict.items()}
        return self._writer.writerow(safe)

    def writerows(self, rows):
        for row in rows:
            self.writerow(row)

    def __getattr__(self, name):
        return getattr(self._writer, name)


def csv_writer(fileobj, *args, **kwargs):
    return SafeCsvWriter(csv.writer(fileobj, *args, **kwargs))


def csv_dict_writer(fileobj, *args, **kwargs):
    return SafeCsvDictWriter(csv.DictWriter(fileobj, *args, **kwargs))


def apply_excel_text_safety(cell) -> None:
    """Force formula-like strings to stay text in Excel."""
    value = cell.value
    if value is None or isinstance(value, (bool, int, float, Decimal, datetime, date)):
        return
    if not isinstance(value, str):
        value = str(value)
        cell.value = value
    if value[:1] in _FORMULA_PREFIXES:
        cell.value = "'" + value
        cell.data_type = "s"
    elif cell.data_type != "s" and isinstance(cell.value, str):
        cell.data_type = "s"


def sanitize_workbook(workbook) -> None:
    for worksheet in workbook.worksheets:
        for row in worksheet.iter_rows():
            for cell in row:
                apply_excel_text_safety(cell)
