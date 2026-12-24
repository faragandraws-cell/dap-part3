import pandas as pd
import pytest

from core.exceptions import InvalidOperationError
from core.filtering import apply_filters
from core.profiling import detect_semantic_type, profile_columns
from core.quality import build_quality_report
from core.quality_reporting import build_quality_pdf


def test_quality_pdf_and_empty_data():
    df = pd.DataFrame({"region": ["East", "East", None], "sales": [10, 10, 20]})
    report = build_quality_report(df)
    assert any(issue["kind"] == "missing" for issue in report["issues"])
    assert build_quality_pdf(df, "sales.csv").startswith(b"%PDF")
    assert build_quality_report(pd.DataFrame())["grade"] == "No data"


def test_any_and_all_filters():
    df = pd.DataFrame({"region": ["East", "West", "North"], "sales": [10, 20, 30]})
    rules = [{"column": "region", "op": "eq", "value": "East"},
             {"column": "sales", "op": "gt", "value": "20"}]
    assert apply_filters(df, rules).empty
    assert len(apply_filters(df, [{**rule, "match": "any"} for rule in rules])) == 2
    with pytest.raises(InvalidOperationError):
        apply_filters(df, [{"column": "sales", "op": "gt", "value": "nan"}])
    with pytest.raises(InvalidOperationError):
        apply_filters(df, ["invalid"])
    with pytest.raises(InvalidOperationError):
        apply_filters(df, [{**rules[0], "match": "any"}, rules[1]])


def test_type_detection_explains_results():
    df = pd.DataFrame({"valid": [100 + i * 3 for i in range(30)], "CustomerId": range(1000, 1030)})
    assert detect_semantic_type(df["valid"]) == "numeric"
    assert detect_semantic_type(df["CustomerId"]) == "identifier"
    assert all(profile.detection_basis for profile in profile_columns(df))


def test_quality_download_route(client, messy_df):
    client.upload(messy_df)
    response = client.get("/export/quality.pdf")
    assert response.status_code == 200
    assert response.data.startswith(b"%PDF")
    assert b"Download quality PDF" in client.get("/dashboard").data
