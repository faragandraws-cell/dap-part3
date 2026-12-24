"""Serialising datasets, logs and charts for download."""
from __future__ import annotations

import io
import json
import re
import zipfile

import pandas as pd

from .exceptions import InvalidOperationError
from .utils import to_jsonable

EXCEL_MAX_ROWS = 1_048_575
_ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def to_csv_bytes(df: pd.DataFrame) -> bytes:
    """UTF-8 (with BOM so Excel shows non-latin text correctly)."""
    return df.to_csv(index=False).encode("utf-8-sig")


def _excel_safe(df: pd.DataFrame) -> pd.DataFrame:
    safe = df.copy()
    for col in safe.columns:
        series = safe[col]
        if isinstance(series.dtype, pd.DatetimeTZDtype):
            safe[col] = series.dt.tz_localize(None)
        elif pd.api.types.is_object_dtype(series.dtype) or pd.api.types.is_string_dtype(series.dtype):
            safe[col] = series.map(lambda v: _ILLEGAL.sub("", v) if isinstance(v, str) else v)
    return safe


def to_excel_bytes(df: pd.DataFrame, sheet_name: str = "Data", extra: dict | None = None) -> bytes:
    """Write ``df`` (and optional extra sheets) to an in-memory .xlsx file."""
    if len(df) > EXCEL_MAX_ROWS:
        raise InvalidOperationError("Too many rows for an Excel sheet – download CSV instead.")
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        _excel_safe(df).to_excel(writer, sheet_name=sheet_name[:31], index=False)
        for name, frame in (extra or {}).items():
            _excel_safe(frame).to_excel(writer, sheet_name=name[:31], index=False)
    return buffer.getvalue()


def operations_log_json(operations: list[dict], filename: str) -> bytes:
    payload = {"dataset": filename, "operations": to_jsonable(operations)}
    return json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")


def safe_name(text: str, default: str = "chart") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", text).strip("._")
    return cleaned[:60] or default


def charts_zip(charts: dict[str, dict]) -> bytes:
    """Zip of standalone interactive HTML files, one per saved chart."""
    import plotly.io as pio

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for index, (chart_id, chart) in enumerate(charts.items(), 1):
            fig = pio.from_json(chart["figure"])
            html = pio.to_html(fig, include_plotlyjs=True, full_html=True)
            archive.writestr(f"{index:02d}_{safe_name(chart['title'])}.html", html)
    return buffer.getvalue()
