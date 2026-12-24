"""Generate a standalone PDF of the automatic data-quality assessment."""
from __future__ import annotations

import io
from xml.sax.saxutils import escape

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from .quality import build_quality_report
from .reporting import _register_fonts


def build_quality_pdf(df: pd.DataFrame, filename: str) -> bytes:
    """Include every detected issue and its suggested action."""
    report = build_quality_report(df)
    regular, bold = _register_fonts()
    ink = colors.HexColor("#1c2733")
    blue = colors.HexColor("#3b5bdb")
    body = ParagraphStyle("quality-body", fontName=regular, fontSize=9, leading=14, textColor=ink,
                          spaceAfter=5)
    heading = ParagraphStyle("quality-heading", parent=body, fontName=bold, fontSize=14,
                             leading=18, textColor=blue, spaceBefore=12, spaceAfter=7)
    title = ParagraphStyle("quality-title", parent=heading, fontSize=21, leading=26)

    def paragraph(value, style=body):
        return Paragraph(escape(str(value)), style)

    story = [paragraph("Data quality report", title), paragraph(filename),
             paragraph(f"{len(df):,} rows × {len(df.columns):,} columns"),
             paragraph(f"Score {report['score']}/100 · {report['grade']}", heading)]
    for name, value in report["dimensions"].items():
        story.append(paragraph(f"{name}: {value}/100"))
    story.append(paragraph("Detected issues", heading))
    if not report["issues"]:
        story.append(paragraph("No issues detected by the current checks."))
    for issue in report["issues"]:
        location = issue["column"] or "Whole dataset"
        story.append(paragraph(f"{issue['severity'].upper()} · {location} · {issue['title']}", heading))
        story.append(paragraph(issue["detail"]))
        story.append(paragraph(f"Suggested action: {issue['action']}"))
        story.append(Spacer(1, 4))
    story.append(paragraph("Scores are heuristic indicators. Review flagged values before changing data."))
    buffer = io.BytesIO()
    SimpleDocTemplate(buffer, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm,
                      topMargin=1.5 * cm, bottomMargin=1.5 * cm,
                      title="Data quality report").build(story)
    return buffer.getvalue()
