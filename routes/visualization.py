"""Interactive chart builder with a saved-chart gallery."""
from __future__ import annotations

import io
import json
import secrets

from flask import Blueprint, abort, jsonify, render_template, send_file

from core.exporting import safe_name
from core.exceptions import InvalidOperationError
from core.filtering import OPERATORS, apply_filters
from core.visualization import CHART_CATALOG, build_chart
from core.eda import AGG_FUNCS, CORR_METHODS
from .common import (chart_columns, column_options, config, get_workspace, json_body, needs_data,
                     profiles_for, requested_source, require_workspace)

bp = Blueprint("visualization", __name__, url_prefix="/visualization")
MAX_SAVED = 30


@bp.route("/")
@needs_data
def index():
    ws = get_workspace()
    source = requested_source(ws)
    profiles = profiles_for(ws, source)
    return render_template(
        "visualization.html", source=source, sources=ws.available_sources(), catalog=CHART_CATALOG,
        chart_cols=chart_columns(profiles), columns_json=column_options(profiles), operators=OPERATORS,
        aggs=list(AGG_FUNCS), methods=list(CORR_METHODS),
        saved=[{"id": k, "title": v["title"], "chart_type": v["chart_type"]} for k, v in ws.charts.items()])


def _render(ws, body: dict):
    source = body.get("source") if body.get("source") in ws.available_sources() else "working"
    df = apply_filters(ws.frame(source), body.get("filters"))
    params = body.get("params") if isinstance(body.get("params"), dict) else {}
    fig, notes = build_chart(df, body.get("chart_type", ""), params, config().SCATTER_MAX_POINTS)
    if body.get("filters"):
        notes.insert(0, f"Filters applied: {len(df):,} of {len(ws.frame(source)):,} rows.")
    return fig, notes, source


@bp.route("/api/render", methods=["POST"])
def render():
    ws = require_workspace()
    fig, notes, _ = _render(ws, json_body())
    return jsonify({"ok": True, "figure": json.loads(fig.to_json()), "notes": notes})


@bp.route("/api/save", methods=["POST"])
def save():
    ws = require_workspace()
    body = json_body()
    if len(ws.charts) >= MAX_SAVED:
        raise InvalidOperationError(f"The gallery holds at most {MAX_SAVED} charts – delete some first.")
    fig, _, source = _render(ws, body)
    chart_id = secrets.token_hex(4)
    title = (fig.layout.title.text or "Chart")[:80]
    ws.charts[chart_id] = {"title": title, "chart_type": body.get("chart_type"), "params": body.get("params"),
                           "filters": body.get("filters"), "source": source, "figure": fig.to_json()}
    return jsonify({"ok": True, "id": chart_id, "title": title, "chart_type": body.get("chart_type")})


@bp.route("/api/saved/<chart_id>")
def saved(chart_id: str):
    ws = require_workspace()
    chart = ws.charts.get(chart_id) or abort(404)
    return jsonify({"ok": True, "figure": json.loads(chart["figure"]), "chart_type": chart["chart_type"],
                    "params": chart["params"], "filters": chart["filters"], "title": chart["title"]})


@bp.route("/api/delete/<chart_id>", methods=["POST"])
def delete(chart_id: str):
    ws = require_workspace()
    ws.charts.pop(chart_id, None)
    return jsonify({"ok": True})


@bp.route("/chart/<chart_id>.html")
def download(chart_id: str):
    import plotly.io as pio

    ws = require_workspace()
    chart = ws.charts.get(chart_id) or abort(404)
    html = pio.to_html(pio.from_json(chart["figure"]), include_plotlyjs=True, full_html=True)
    return send_file(io.BytesIO(html.encode("utf-8")), mimetype="text/html", as_attachment=True,
                     download_name=f"{safe_name(chart['title'])}.html")
