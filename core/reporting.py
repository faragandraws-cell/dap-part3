"""Analysis report: gathers the facts once, renders them as HTML (template) or PDF."""
from __future__ import annotations

import base64
import io
import time
from typing import Optional
from xml.sax.saxutils import escape

import matplotlib
import pandas as pd

from . import constants as C
from . import eda, static_charts
from .profiling import build_quality_report, overview, profile_columns, semantic_groups
from .utils import format_number


def build_report_context(df: pd.DataFrame, filename: str, original_shape: tuple[int, int],
                         operations: list[dict], preprocessing: Optional[dict]) -> dict:
    """Collect every number and picture the report needs."""
    profiles = profile_columns(df)
    groups = semantic_groups(profiles)
    numeric = groups[C.NUMERIC] + groups[C.NUMERIC_TEXT]
    categorical = groups["categorical_like"] + groups[C.MULTI_LABEL]
    quality = build_quality_report(df, profiles)

    corr_table = pd.DataFrame()
    corr = None
    if len(numeric) >= 2:
        try:
            corr = eda.correlation_matrix(df, numeric[:25])
            corr_table = eda.top_correlations(corr, 10)
        except Exception:  # report generation must never fail on optional sections
            corr = None

    images: dict[str, bytes] = {}
    for key, image in (("missing", static_charts.missing_values_chart(df)),
                       ("histograms", static_charts.histograms_chart(df, numeric)),
                       ("correlation", static_charts.correlation_chart(corr)),
                       ("categories", static_charts.top_categories_chart(df, categorical[0]) if categorical else None)):
        if image:
            images[key] = image

    return {
        "title": f"Data analysis report – {filename}",
        "filename": filename,
        "generated": time.strftime("%Y-%m-%d %H:%M"),
        "original_shape": original_shape,
        "overview": overview(df, profiles),
        "columns": [p.__dict__ | {"label": p.label} for p in profiles],
        "quality": quality,
        "insights": eda.build_insights(df, profiles),
        "numeric_summary": eda.numeric_summary(df, numeric[:25]),
        "categorical_summary": eda.categorical_summary(df, categorical[:25]),
        "top_correlations": corr_table,
        "operations": operations,
        "preprocessing": preprocessing,
        "images": images,
        "images_b64": {k: base64.b64encode(v).decode("ascii") for k, v in images.items()},
    }


# --------------------------------------------------------------------------- #
# PDF
# --------------------------------------------------------------------------- #
def _register_fonts() -> tuple[str, str]:
    """Use DejaVu (shipped with matplotlib) so non-ASCII text renders."""
    from pathlib import Path

    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    folder = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
    try:
        pdfmetrics.registerFont(TTFont("DejaVu", str(folder / "DejaVuSans.ttf")))
        pdfmetrics.registerFont(TTFont("DejaVu-Bold", str(folder / "DejaVuSans-Bold.ttf")))
        return "DejaVu", "DejaVu-Bold"
    except Exception:
        return "Helvetica", "Helvetica-Bold"


def build_pdf(ctx: dict) -> bytes:
    """Render the report context as a PDF document."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    regular, bold = _register_fonts()
    ink, blue = colors.HexColor("#1c2733"), colors.HexColor("#3b5bdb")
    body = ParagraphStyle("body", fontName=regular, fontSize=9, leading=13, textColor=ink)
    small = ParagraphStyle("small", parent=body, fontSize=7, leading=9)
    h1 = ParagraphStyle("h1", parent=body, fontName=bold, fontSize=20, leading=24, spaceAfter=6)
    h2 = ParagraphStyle("h2", parent=body, fontName=bold, fontSize=13, leading=16,
                        spaceBefore=14, spaceAfter=6, textColor=blue)
    page = landscape(A4)
    width = page[0] - 3 * cm
    story: list = []

    def para(text, style=body):
        return Paragraph(escape(str(text)), style)

    def table(frame: pd.DataFrame, col_widths=None, max_rows: int = 40):
        if frame is None or frame.empty:
            return para("No data.")
        frame = frame.head(max_rows)
        data = [[Paragraph(f"<b>{escape(str(c))}</b>", small) for c in frame.columns]]
        for row in frame.itertuples(index=False):
            data.append([Paragraph(escape(format_number(v) if not isinstance(v, str) else v[:60]), small)
                         for v in row])
        t = Table(data, colWidths=col_widths, repeatRows=1)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef1f4")),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cfd6dd")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]))
        return t

    def picture(key, max_width=width * 0.75):
        data = ctx["images"].get(key)
        if not data:
            return None
        from reportlab.lib.utils import ImageReader

        reader = ImageReader(io.BytesIO(data))
        w, h = reader.getSize()
        scale = min(max_width / w, 12 * cm / h)
        return Image(io.BytesIO(data), width=w * scale, height=h * scale)

    ov = ctx["overview"]
    story += [para(ctx["title"], h1),
              para(f"Generated {ctx['generated']} · original size {ctx['original_shape'][0]:,} × "
                   f"{ctx['original_shape'][1]:,}"), Spacer(1, 10)]

    story.append(para("1. Dataset overview", h2))
    story.append(table(pd.DataFrame([
        {"Rows": ov["rows"], "Columns": ov["columns"], "Numeric": ov["numeric"],
         "Categorical": ov["categorical"], "Date/time": ov["datetime"],
         "Missing cells": f"{ov['missing_cells']:,} ({ov['missing_pct']}%)",
         "Duplicate rows": ov["duplicate_rows"], "Memory": ov["memory"]}])))

    q = ctx["quality"]
    story.append(para(f"2. Data quality – score {q['score']}/100 ({q['grade']})", h2))
    story.append(table(pd.DataFrame([q["dimensions"]])))
    if q["issues"]:
        story.append(Spacer(1, 6))
        story.append(table(pd.DataFrame([{"Severity": i["severity"], "Column": i["column"] or "(all rows)",
                                          "Issue": i["title"], "Detail": i["detail"]}
                                         for i in q["issues"]]),
                           col_widths=[2 * cm, 4.5 * cm, 4.5 * cm, width - 11 * cm]))
    if ctx["insights"]:
        story.append(para("Key insights", h2))
        for note in ctx["insights"]:
            story.append(para("• " + note))

    story.append(PageBreak())
    story.append(para("3. Cleaning steps applied", h2))
    if ctx["operations"]:
        story.append(table(pd.DataFrame([{"Step": o["label"], "Result": o["summary"],
                                          "Rows": f"{o['rows_before']:,} → {o['rows_after']:,}",
                                          "Columns": f"{o['cols_before']} → {o['cols_after']}"}
                                         for o in ctx["operations"]]),
                           col_widths=[5 * cm, width - 11 * cm, 3 * cm, 3 * cm]))
    else:
        story.append(para("No cleaning operations were applied."))

    story.append(para("4. Descriptive statistics", h2))
    num = ctx["numeric_summary"]
    if not num.empty:
        story.append(table(num[["column", "count", "missing", "mean", "median", "mode", "std", "min", "max"]]))
    cat = ctx["categorical_summary"]
    if not cat.empty:
        story.append(Spacer(1, 8))
        story.append(table(cat[["column", "count", "missing", "unique", "mode", "mode_pct"]]))

    story.append(PageBreak())
    story.append(para("5. Visual overview", h2))
    for key in ("missing", "histograms", "categories", "correlation"):
        image = picture(key)
        if image is not None:
            story += [image, Spacer(1, 8)]
    if not ctx["top_correlations"].empty:
        story += [para("Strongest correlations", h2), table(ctx["top_correlations"])]

    pre = ctx.get("preprocessing")
    if pre:
        story.append(PageBreak())
        story.append(para("6. Preprocessing", h2))
        story.append(para(f"Shape: {pre['rows_before']:,} × {pre['cols_before']} → "
                          f"{pre['rows_after']:,} × {pre['cols_after']}"))
        for step in pre["steps"]:
            story.append(para(f"• {step['step']}: {step['detail']}"))
        for warning in pre["warnings"]:
            story.append(para(f"⚠ {warning}"))

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont(regular, 7)
        canvas.setFillColor(colors.HexColor("#6b7785"))
        canvas.drawString(1.5 * cm, 0.9 * cm, ctx["filename"][:80])
        canvas.drawRightString(page[0] - 1.5 * cm, 0.9 * cm, f"Page {doc.page}")
        canvas.restoreState()

    buffer = io.BytesIO()
    SimpleDocTemplate(buffer, pagesize=page, leftMargin=1.5 * cm, rightMargin=1.5 * cm,
                      topMargin=1.5 * cm, bottomMargin=1.6 * cm, title=ctx["title"]).build(
        story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
