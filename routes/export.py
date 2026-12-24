"""Downloads: datasets, analysis report, charts, operation log."""
from __future__ import annotations

import io

from flask import Blueprint, render_template, send_file

from core import exporting, reporting
from core.quality_reporting import build_quality_pdf
from core.exceptions import InvalidOperationError
from .common import get_workspace, needs_data, table_data

bp = Blueprint("export", __name__, url_prefix="/export")

DATASETS = {"cleaned": "working", "original": "original", "processed": "processed",
            "train": "train", "test": "test"}
MIME = {"csv": "text/csv", "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "pdf": "application/pdf", "html": "text/html", "json": "application/json", "zip": "application/zip"}


def _stem(ws) -> str:
    return exporting.safe_name(ws.filename.rsplit(".", 1)[0], "dataset")


def _send(data: bytes, name: str, kind: str):
    return send_file(io.BytesIO(data), mimetype=MIME[kind], as_attachment=True, download_name=name)


@bp.route("/")
@needs_data
def index():
    ws = get_workspace()
    shapes = {key: getattr(ws, attr).shape for key, attr in DATASETS.items() if getattr(ws, attr) is not None}
    return render_template("export.html", shapes=shapes, charts=ws.charts, operations=len(ws.operations))


@bp.route("/data/<which>.<fmt>")
@needs_data
def dataset(which: str, fmt: str):
    ws = get_workspace()
    if which not in DATASETS or fmt not in ("csv", "xlsx"):
        raise InvalidOperationError("Unknown download.")
    frame = getattr(ws, DATASETS[which])
    if frame is None:
        raise InvalidOperationError("That dataset does not exist yet – run Data Preprocessing first.")
    name = f"{_stem(ws)}_{which}.{fmt}"
    if fmt == "csv":
        return _send(exporting.to_csv_bytes(frame), name, "csv")
    return _send(exporting.to_excel_bytes(frame), name, "xlsx")


@bp.route("/report.<fmt>")
@needs_data
def report(fmt: str):
    ws = get_workspace()
    if fmt not in ("pdf", "html"):
        raise InvalidOperationError("Choose a PDF or HTML report.")
    ctx = reporting.build_report_context(ws.working, ws.filename, ws.original.shape,
                                         ws.operations, ws.preprocessing)
    if fmt == "pdf":
        return _send(reporting.build_pdf(ctx), f"{_stem(ws)}_report.pdf", "pdf")
    html = render_template("report.html", ctx=ctx, tbl=lambda df: table_data(df, 40, "stats"))
    return _send(html.encode("utf-8"), f"{_stem(ws)}_report.html", "html")


@bp.route("/charts.zip")
@needs_data
def charts():
    ws = get_workspace()
    if not ws.charts:
        raise InvalidOperationError("Save at least one chart on the Visualization page first.")
    return _send(exporting.charts_zip(ws.charts), f"{_stem(ws)}_charts.zip", "zip")


@bp.route("/log.json")
@needs_data
def log():
    ws = get_workspace()
    return _send(exporting.operations_log_json(ws.operations, ws.filename), f"{_stem(ws)}_operations.json", "json")


@bp.route("/quality.pdf")
@needs_data
def quality_report():
    ws = get_workspace()
    return _send(build_quality_pdf(ws.working, ws.filename), f"{_stem(ws)}_quality.pdf", "pdf")
