"""Interactive Plotly charts built from user-selected columns.

``CHART_CATALOG`` describes each chart's input fields; the front-end builds
its form from it, so adding a chart type needs no template changes.
"""
from __future__ import annotations

import re
from typing import Callable, Optional

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from . import constants as C
from .eda import AGG_FUNCS, CORR_METHODS
from .exceptions import InvalidOperationError
from .profiling import detect_semantic_type
from .utils import as_clean_text, is_datetime, is_numeric, numeric_like, to_datetime_safe

TEMPLATE = "plotly_white"
PALETTE = ["#3b5bdb", "#f08c00", "#2f9e44", "#e03131", "#7048e8", "#0c8599", "#c2255c", "#868e96"]
MAX_COLOR_GROUPS = 8
px.defaults.color_discrete_sequence = PALETTE

# field types understood by the front-end form builder
CHART_CATALOG: dict[str, dict] = {
    "histogram": {"label": "Histogram", "fields": [
        {"name": "x", "label": "Numeric column", "type": "numeric", "required": True},
        {"name": "color", "label": "Split by (optional)", "type": "categorical"},
        {"name": "bins", "label": "Bins", "type": "int", "default": 30}]},
    "bar": {"label": "Bar chart", "fields": [
        {"name": "x", "label": "Category column", "type": "any", "required": True},
        {"name": "y", "label": "Value column (blank = count rows)", "type": "numeric"},
        {"name": "agg", "label": "Aggregation", "type": "agg", "default": "mean"},
        {"name": "color", "label": "Stack by (optional)", "type": "categorical"},
        {"name": "top_n", "label": "Show top N", "type": "int", "default": 15},
        {"name": "orientation", "label": "Orientation", "type": "orientation"},
        {"name": "split_multi", "label": "Split multi-value cells", "type": "bool"}]},
    "pie": {"label": "Pie chart", "fields": [
        {"name": "x", "label": "Category column", "type": "any", "required": True},
        {"name": "y", "label": "Value column (blank = count rows)", "type": "numeric"},
        {"name": "top_n", "label": "Show top N", "type": "int", "default": 8},
        {"name": "split_multi", "label": "Split multi-value cells", "type": "bool"}]},
    "box": {"label": "Box plot", "fields": [
        {"name": "y", "label": "Numeric column", "type": "numeric", "required": True},
        {"name": "x", "label": "Group by (optional)", "type": "categorical"},
        {"name": "top_n", "label": "Max groups", "type": "int", "default": 12}]},
    "violin": {"label": "Violin plot", "fields": [
        {"name": "y", "label": "Numeric column", "type": "numeric", "required": True},
        {"name": "x", "label": "Group by (optional)", "type": "categorical"},
        {"name": "top_n", "label": "Max groups", "type": "int", "default": 12}]},
    "scatter": {"label": "Scatter plot", "fields": [
        {"name": "x", "label": "X axis", "type": "numeric", "required": True},
        {"name": "y", "label": "Y axis", "type": "numeric", "required": True},
        {"name": "color", "label": "Colour by (optional)", "type": "any"},
        {"name": "size", "label": "Size by (optional)", "type": "numeric"},
        {"name": "trendline", "label": "Show trend line", "type": "bool"}]},
    "line": {"label": "Line chart", "fields": [
        {"name": "x", "label": "X axis (date / number / category)", "type": "any", "required": True},
        {"name": "y", "label": "Value column", "type": "numeric", "required": True},
        {"name": "agg", "label": "Aggregation per X", "type": "agg", "default": "mean"},
        {"name": "color", "label": "One line per (optional)", "type": "categorical"}]},
    "heatmap": {"label": "Correlation heatmap", "fields": [
        {"name": "columns", "label": "Columns (blank = all numeric)", "type": "multi_numeric"},
        {"name": "method", "label": "Method", "type": "method", "default": "pearson"}]},
}


# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #
def _column(df: pd.DataFrame, params: dict, key: str, required: bool = False) -> Optional[str]:
    name = params.get(key) or None
    if name is None:
        if required:
            raise InvalidOperationError(f"Please choose a column for '{key.upper()}'.")
        return None
    if name not in df.columns:
        raise InvalidOperationError(f"Unknown column '{name}'.")
    return name


def _numeric(df: pd.DataFrame, col: str) -> pd.Series:
    values = numeric_like(df[col])
    if values.notna().sum() == 0:
        raise InvalidOperationError(f"'{col}' has no numeric values – pick a numeric column.")
    return values


def _int(params: dict, key: str, default: int, low: int = 1, high: int = 500) -> int:
    try:
        return max(low, min(high, int(params.get(key, default) or default)))
    except (TypeError, ValueError):
        return default


def _top_groups(series: pd.Series, limit: int) -> list:
    return series.value_counts().head(limit).index.tolist()


def _label(series: pd.Series) -> pd.Series:
    return as_clean_text(series)


def _split_tokens(series: pd.Series) -> pd.Series:
    delimiter = next((d for d in C.MULTI_LABEL_DELIMITERS
                      if series.dropna().astype("string").str.contains(re.escape(d), regex=True).any()), ";")
    tokens = as_clean_text(series.dropna()).str.split(re.escape(delimiter)).explode().str.strip()
    return tokens[tokens != ""]


def _style(fig: go.Figure, title: str, height: int = 520) -> go.Figure:
    fig.update_layout(template=TEMPLATE, title={"text": title, "x": 0.01}, height=height,
                      colorway=PALETTE, margin={"l": 60, "r": 30, "t": 70, "b": 60},
                      font={"family": "system-ui, -apple-system, Segoe UI, sans-serif", "size": 13},
                      legend={"title": None})
    return fig


# --------------------------------------------------------------------------- #
# individual chart builders:  (df, params, notes) -> Figure
# --------------------------------------------------------------------------- #
def _histogram(df, params, notes):
    x = _column(df, params, "x", True)
    color = _column(df, params, "color")
    data = pd.DataFrame({x: _numeric(df, x)})
    if color:
        data[color] = _label(df[color])
        data = data[data[color].isin(_top_groups(data[color], MAX_COLOR_GROUPS))]
    data = data.dropna()
    fig = px.histogram(data, x=x, color=color, nbins=_int(params, "bins", 30, 2, 200),
                       barmode="overlay" if color else "relative", opacity=0.75 if color else 1.0,
                       marginal="box")
    notes.append(f"{len(data):,} values plotted.")
    return _style(fig, params.get("title") or f"Distribution of {x}")


def _category_counts(df, col, params, limit) -> pd.Series:
    values = df[col]
    if params.get("split_multi"):
        counts = _split_tokens(values).value_counts()
    else:
        counts = _label(values).dropna().value_counts()
    return counts.head(limit)


def _bar(df, params, notes):
    x = _column(df, params, "x", True)
    y = _column(df, params, "y")
    color = _column(df, params, "color")
    top_n = _int(params, "top_n", 15, 2, 100)
    horizontal = params.get("orientation") == "h"
    agg = params.get("agg", "mean")
    if agg not in AGG_FUNCS:
        raise InvalidOperationError(f"Unknown aggregation '{agg}'.")
    if params.get("split_multi") and (y or color):
        raise InvalidOperationError("'Split multi-value cells' works only when counting rows.")

    if params.get("split_multi") or (not y and not color):
        counts = _category_counts(df, x, params, top_n)
        data = pd.DataFrame({x: counts.index, "count": counts.values})
        value_col, label_y = "count", "Count"
        fig = px.bar(data, x="count" if horizontal else x, y=x if horizontal else "count")
    else:
        frame = pd.DataFrame({x: _label(df[x])})
        if y:
            frame[y] = _numeric(df, y)
        if color:
            frame[color] = _label(df[color])
            frame = frame[frame[color].isin(_top_groups(frame[color], MAX_COLOR_GROUPS))]
        keep = _top_groups(frame[x], top_n)
        frame = frame[frame[x].isin(keep)].dropna(subset=[x])
        keys = [x] + ([color] if color else [])
        if y:
            data = frame.groupby(keys)[y].agg(agg).reset_index()
            value_col, label_y = y, f"{agg} of {y}"
        else:
            data = frame.groupby(keys).size().reset_index(name="count")
            value_col, label_y = "count", "Count"
        order = data.groupby(x)[value_col].sum().sort_values(ascending=horizontal).index.tolist()
        if not horizontal:
            order = order[::-1]
        fig = px.bar(data, x=value_col if horizontal else x, y=x if horizontal else value_col,
                     color=color, barmode="stack" if (color and not y) else "group",
                     category_orders={x: order})
    fig.update_layout(yaxis_title=x if horizontal else label_y, xaxis_title=label_y if horizontal else x)
    if horizontal:
        fig.update_yaxes(autorange="reversed" if not (color or y) else True)
    notes.append(f"Showing the top {top_n} categories." if df[x].nunique() > top_n else "All categories shown.")
    return _style(fig, params.get("title") or f"{label_y} by {x}", 560 if horizontal else 520)


def _pie(df, params, notes):
    x = _column(df, params, "x", True)
    y = _column(df, params, "y")
    top_n = _int(params, "top_n", 8, 2, 30)
    if y and params.get("split_multi"):
        raise InvalidOperationError("'Split multi-value cells' works only when counting rows.")
    if y:
        frame = pd.DataFrame({x: _label(df[x]), y: _numeric(df, y)}).dropna()
        counts = frame.groupby(x)[y].sum().sort_values(ascending=False)
    else:
        counts = _category_counts(df, x, params, 10 ** 6)
    if counts.empty:
        raise InvalidOperationError(f"'{x}' has no values to chart.")
    if len(counts) > top_n:
        counts = pd.concat([counts.head(top_n), pd.Series({"Other": counts.iloc[top_n:].sum()})])
        notes.append(f"Smaller categories were grouped into 'Other' (top {top_n} shown).")
    fig = px.pie(names=counts.index.astype(str), values=counts.values, hole=0.35)
    fig.update_traces(textposition="inside", textinfo="percent+label", sort=False)
    return _style(fig, params.get("title") or f"Share of {x}")


def _box_or_violin(df, params, notes, kind: str):
    y = _column(df, params, "y", True)
    x = _column(df, params, "x")
    top_n = _int(params, "top_n", 12, 2, 50)
    frame = pd.DataFrame({y: _numeric(df, y)})
    if x:
        frame[x] = _label(df[x])
        frame = frame[frame[x].isin(_top_groups(frame[x], top_n))]
    frame = frame.dropna()
    if frame.empty:
        raise InvalidOperationError("No rows have both values.")
    plot = px.box if kind == "box" else px.violin
    kwargs = {"points": "outliers"} if kind == "box" else {"box": True}
    fig = plot(frame, x=x, y=y, color=x, **kwargs)
    fig.update_layout(showlegend=False)
    notes.append(f"{len(frame):,} values plotted" + (f" across {frame[x].nunique()} groups." if x else "."))
    return _style(fig, params.get("title") or (f"{y} by {x}" if x else f"{y}"))


def _scatter(df, params, notes, max_points: int):
    x, y = _column(df, params, "x", True), _column(df, params, "y", True)
    color, size = _column(df, params, "color"), _column(df, params, "size")
    frame = pd.DataFrame({x: _numeric(df, x), y: _numeric(df, y)})
    color_is_numeric = False
    if color:
        as_num = numeric_like(df[color])
        color_is_numeric = is_numeric(df[color]) or detect_semantic_type(df[color]) == C.NUMERIC_TEXT
        frame[color] = as_num if color_is_numeric else _label(df[color])
    if size:
        frame[size] = _numeric(df, size).abs()
    frame = frame.dropna()
    if frame.empty:
        raise InvalidOperationError("No rows have values in every selected column.")
    if color and not color_is_numeric:
        frame = frame[frame[color].isin(_top_groups(frame[color], 10))]
    total = len(frame)
    if total > max_points:
        frame = frame.sample(max_points, random_state=42)
        notes.append(f"Showing a random sample of {max_points:,} of {total:,} points.")
    fig = px.scatter(frame, x=x, y=y, color=color, size=size, opacity=0.65, size_max=22)
    if params.get("trendline") and len(frame) >= 3 and frame[x].nunique() > 1:
        slope, intercept = np.polyfit(frame[x], frame[y], 1)
        xs = np.array([frame[x].min(), frame[x].max()])
        r = np.corrcoef(frame[x], frame[y])[0, 1]
        fig.add_trace(go.Scatter(x=xs, y=slope * xs + intercept, mode="lines",
                                 name=f"Trend (r = {r:.2f})", line={"color": "#e03131", "width": 2}))
    return _style(fig, params.get("title") or f"{y} vs {x}")


def _axis_values(df: pd.DataFrame, col: str) -> tuple[pd.Series, str]:
    series = df[col]
    if is_datetime(series):
        return series, "datetime"
    if is_numeric(series):
        return series.astype(float), "numeric"
    semantic = detect_semantic_type(series)
    if semantic == C.DATETIME:
        return to_datetime_safe(as_clean_text(series)), "datetime"
    if semantic == C.NUMERIC_TEXT:
        return numeric_like(series), "numeric"
    return _label(series), "category"


def _line(df, params, notes):
    x, y = _column(df, params, "x", True), _column(df, params, "y", True)
    color = _column(df, params, "color")
    agg = params.get("agg", "mean")
    if agg not in AGG_FUNCS:
        raise InvalidOperationError(f"Unknown aggregation '{agg}'.")
    xs, kind = _axis_values(df, x)
    frame = pd.DataFrame({x: xs, y: _numeric(df, y)})
    if color:
        frame[color] = _label(df[color])
        frame = frame[frame[color].isin(_top_groups(frame[color], 6))]
    frame = frame.dropna()
    if kind == "category" and frame[x].nunique() > 60:
        keep = _top_groups(frame[x], 60)
        frame = frame[frame[x].isin(keep)]
        notes.append("Showing the 60 most frequent X values.")
    keys = [x] + ([color] if color else [])
    data = frame.groupby(keys)[y].agg(agg).reset_index().sort_values(x)
    if data.empty:
        raise InvalidOperationError("No rows have both X and Y values.")
    fig = px.line(data, x=x, y=y, color=color, markers=len(data) <= 80)
    fig.update_layout(yaxis_title=f"{agg} of {y}")
    return _style(fig, params.get("title") or f"{agg.capitalize()} of {y} by {x}")


def _heatmap(df, params, notes):
    method = params.get("method", "pearson")
    if method not in CORR_METHODS:
        raise InvalidOperationError(f"Unknown correlation method '{method}'.")
    columns = params.get("columns") or [
        c for c in df.columns
        if detect_semantic_type(df[c]) in (C.NUMERIC, C.NUMERIC_TEXT)]
    columns = [c for c in columns if c in df.columns][:30]
    if len(columns) < 2:
        raise InvalidOperationError("A correlation heatmap needs at least two numeric columns.")
    nums = pd.DataFrame({c: numeric_like(df[c]) for c in columns})
    nums = nums.loc[:, nums.notna().sum() > 1]
    corr = nums.corr(method=method)
    show_text = corr.shape[0] <= 15
    fig = go.Figure(go.Heatmap(
        z=corr.values, x=list(corr.columns), y=list(corr.index), zmin=-1, zmax=1,
        colorscale="RdBu_r", zmid=0, text=corr.round(2).values if show_text else None,
        texttemplate="%{text}" if show_text else None,
        hovertemplate="%{y} × %{x}<br>r = %{z:.3f}<extra></extra>"))
    fig.update_yaxes(autorange="reversed")
    notes.append(f"{method.capitalize()} correlation of {corr.shape[0]} numeric columns.")
    return _style(fig, params.get("title") or f"{method.capitalize()} correlation heatmap",
                  max(480, 40 * corr.shape[0] + 200))


# --------------------------------------------------------------------------- #
# public API
# --------------------------------------------------------------------------- #
def build_chart(df: pd.DataFrame, chart_type: str, params: dict,
                max_points: int = 20000) -> tuple[go.Figure, list[str]]:
    """Create a figure for ``chart_type``; returns ``(figure, notes_for_user)``."""
    if chart_type not in CHART_CATALOG:
        raise InvalidOperationError(f"Unknown chart type '{chart_type}'.")
    if df.empty:
        raise InvalidOperationError("There are no rows to chart (check your filters).")
    notes: list[str] = []
    builders: dict[str, Callable] = {
        "histogram": lambda: _histogram(df, params, notes),
        "bar": lambda: _bar(df, params, notes),
        "pie": lambda: _pie(df, params, notes),
        "box": lambda: _box_or_violin(df, params, notes, "box"),
        "violin": lambda: _box_or_violin(df, params, notes, "violin"),
        "scatter": lambda: _scatter(df, params, notes, max_points),
        "line": lambda: _line(df, params, notes),
        "heatmap": lambda: _heatmap(df, params, notes),
    }
    return builders[chart_type](), notes


# --------------------------------------------------------------------------- #
# small figures used by the dashboard
# --------------------------------------------------------------------------- #
def missing_bar_figure(df: pd.DataFrame, top: int = 15) -> Optional[go.Figure]:
    """Horizontal bars of the columns with the highest share of missing values."""
    pct = (df.isna().mean() * 100).sort_values(ascending=False)
    pct = pct[pct > 0].head(top)
    if pct.empty:
        return None
    fig = go.Figure(go.Bar(x=pct.values[::-1], y=[str(c) for c in pct.index[::-1]], orientation="h",
                           marker_color="#f08c00", hovertemplate="%{y}: %{x:.1f}% missing<extra></extra>"))
    fig.update_xaxes(title="% of rows missing", range=[0, 100])
    return _style(fig, "Missing values by column", max(300, 26 * len(pct) + 120))


def types_donut_figure(profiles) -> go.Figure:
    """Donut chart of detected column types."""
    counts: dict[str, int] = {}
    for p in profiles:
        counts[p.label] = counts.get(p.label, 0) + 1
    fig = go.Figure(go.Pie(labels=list(counts), values=list(counts.values()), hole=0.55,
                           textinfo="label+value", sort=False))
    fig.update_layout(showlegend=False)
    return _style(fig, "Detected column types", 340)
