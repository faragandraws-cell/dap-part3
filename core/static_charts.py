"""Static (matplotlib) charts used inside the PDF / HTML reports.

Interactive Plotly charts need a browser; reports need plain images, so the
report uses these lightweight renderers.
"""
from __future__ import annotations

import io

import matplotlib

matplotlib.use("Agg")  # headless backend – must be set before importing pyplot
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from .utils import as_clean_text, numeric_like  # noqa: E402

BLUE, AMBER, INK = "#3b5bdb", "#f08c00", "#1c2733"


def _png(fig) -> bytes:
    buffer = io.BytesIO()
    fig.savefig(buffer, format="png", dpi=130, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return buffer.getvalue()


def _clean_axes(ax) -> None:
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.tick_params(colors=INK, labelsize=8)


def missing_values_chart(df: pd.DataFrame, top: int = 15) -> bytes | None:
    pct = (df.isna().mean() * 100).sort_values(ascending=False)
    pct = pct[pct > 0].head(top)
    if pct.empty:
        return None
    fig, ax = plt.subplots(figsize=(7, 0.32 * len(pct) + 1))
    ax.barh(pct.index[::-1].astype(str), pct.values[::-1], color=AMBER)
    ax.set_xlabel("% missing", fontsize=8)
    ax.set_title("Missing values by column", fontsize=10, loc="left", color=INK)
    _clean_axes(ax)
    return _png(fig)


def histograms_chart(df: pd.DataFrame, columns: list[str], limit: int = 6) -> bytes | None:
    columns = columns[:limit]
    if not columns:
        return None
    cols = 3 if len(columns) > 2 else len(columns)
    rows = int(np.ceil(len(columns) / cols))
    fig, axes = plt.subplots(rows, cols, figsize=(3 * cols, 2.3 * rows), squeeze=False)
    for ax, col in zip(axes.ravel(), columns):
        values = numeric_like(df[col]).dropna()
        if len(values) > 1:
            lo, hi = values.quantile([0.01, 0.99])
            values = values[(values >= lo) & (values <= hi)] if hi > lo else values
        ax.hist(values, bins=25, color=BLUE, edgecolor="white", linewidth=0.3)
        ax.set_title(str(col)[:28], fontsize=8, color=INK)
        _clean_axes(ax)
    for ax in axes.ravel()[len(columns):]:
        ax.axis("off")
    fig.suptitle("Distributions (1st–99th percentile)", fontsize=10, x=0.01, ha="left", color=INK)
    fig.tight_layout()
    return _png(fig)


def correlation_chart(corr: pd.DataFrame) -> bytes | None:
    if corr is None or corr.shape[0] < 2:
        return None
    size = min(8, 0.55 * corr.shape[0] + 2.5)
    fig, ax = plt.subplots(figsize=(size, size * 0.85))
    image = ax.imshow(corr.values, cmap="RdBu_r", vmin=-1, vmax=1)
    ax.set_xticks(range(len(corr)))
    ax.set_xticklabels([str(c)[:16] for c in corr.columns], rotation=60, ha="right", fontsize=7)
    ax.set_yticks(range(len(corr)))
    ax.set_yticklabels([str(c)[:16] for c in corr.index], fontsize=7)
    if len(corr) <= 12:
        for i in range(len(corr)):
            for j in range(len(corr)):
                ax.text(j, i, f"{corr.values[i, j]:.2f}", ha="center", va="center", fontsize=6.5)
    fig.colorbar(image, ax=ax, fraction=0.046)
    ax.set_title("Correlation matrix", fontsize=10, loc="left", color=INK)
    return _png(fig)


def top_categories_chart(df: pd.DataFrame, column: str, top: int = 10) -> bytes | None:
    counts = as_clean_text(df[column].dropna()).value_counts().head(top)
    if counts.empty:
        return None
    fig, ax = plt.subplots(figsize=(7, 0.32 * len(counts) + 1))
    ax.barh([str(i)[:45] for i in counts.index[::-1]], counts.values[::-1], color=BLUE)
    ax.set_title(f"Most frequent values: {column}", fontsize=10, loc="left", color=INK)
    _clean_axes(ax)
    return _png(fig)
