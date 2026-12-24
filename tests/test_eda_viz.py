import pytest

from core import eda
from core.exceptions import InvalidOperationError
from core.filtering import apply_filters
from core.cleaning import apply_operation
from core.profiling import profile_columns, semantic_groups
from core.visualization import CHART_CATALOG, build_chart


@pytest.fixture
def clean(messy_df):
    return apply_operation(messy_df, "recommended_cleaning", {})[0]


def test_numeric_summary_has_requested_statistics(clean):
    table = eda.numeric_summary(clean, ["score", "hours"])
    for col in ("mean", "median", "mode", "std", "min", "max"):
        assert col in table.columns
    assert len(table) == 2


def test_frequency_group_by_and_correlation(clean):
    freq = eda.frequency_table(clean, "city")
    assert freq["percent"].sum() == pytest.approx(100, abs=0.1)
    skills = eda.frequency_table(clean, "skills", split=";")
    assert set(skills["value"]) == {"py", "sql", "js"}
    grouped = eda.group_aggregate(clean, ["city"], ["score"], ["mean", "count"])
    assert "score (mean)" in grouped.columns
    corr = eda.correlation_matrix(clean, ["score", "hours"])
    assert corr.shape == (2, 2)
    assert len(eda.top_correlations(corr)) == 1


def test_relationship_picks_test_by_type(clean):
    assert eda.analyze_relationship(clean, "score", "hours")["kind"] == "numeric × numeric"
    assert eda.analyze_relationship(clean, "score", "city")["kind"] == "numeric × categorical"
    assert eda.analyze_relationship(clean, "city", "grade")["kind"] == "categorical × categorical"
    with pytest.raises(InvalidOperationError):
        eda.analyze_relationship(clean, "score", "score")


@pytest.mark.parametrize("filters,expected", [
    ([{"column": "city", "op": "eq", "value": "cairo"}], lambda d: d.city.str.casefold().eq("cairo")),
    ([{"column": "score", "op": "gt", "value": "80"}], lambda d: d.score > 80),
    ([{"column": "score", "op": "between", "value": "60,70"}], lambda d: d.score.between(60, 70)),
    ([{"column": "score", "op": "isnull", "value": ""}], lambda d: d.score.isna()),
])
def test_filters(clean, filters, expected):
    assert len(apply_filters(clean, filters)) == int(expected(clean).sum())


def test_filter_errors(clean):
    with pytest.raises(InvalidOperationError):
        apply_filters(clean, [{"column": "ghost", "op": "eq", "value": "1"}])
    with pytest.raises(InvalidOperationError):
        apply_filters(clean, [{"column": "score", "op": "gt", "value": "abc"}])


def test_every_chart_type_builds_on_any_dataset(any_df):
    df = apply_operation(any_df, "recommended_cleaning", {})[0]
    groups = semantic_groups(profile_columns(df))
    nums = groups["numeric_like"]
    cats = groups["categorical_like"]
    built = 0
    for kind in CHART_CATALOG:
        params = {}
        if kind in ("histogram",) and nums:
            params = {"x": nums[0]}
        elif kind in ("box", "violin") and nums:
            params = {"y": nums[0]}
        elif kind in ("bar", "pie") and (cats or nums):
            params = {"x": (cats or nums)[0]}
        elif kind in ("scatter", "line") and len(nums) >= 2:
            params = {"x": nums[0], "y": nums[1]}
        elif kind == "heatmap" and len(nums) >= 2:
            params = {}
        else:
            continue
        fig, _ = build_chart(df, kind, params)
        assert fig.data
        built += 1
    assert built >= 2


def test_chart_validation(clean):
    with pytest.raises(InvalidOperationError):
        build_chart(clean, "scatter", {"x": "city", "y": "grade"})
    with pytest.raises(InvalidOperationError):
        build_chart(clean, "nope", {})
    with pytest.raises(InvalidOperationError):
        build_chart(clean, "histogram", {})
