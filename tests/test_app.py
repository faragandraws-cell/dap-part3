"""End-to-end tests through the real Flask app (CSRF, sessions, downloads)."""
import io
import zipfile

import pandas as pd
import pytest


def flashes(client, response):
    return client.get(response.headers["Location"]).get_data(as_text=True)


def test_pages_require_dataset(client):
    for url in ("/dashboard", "/explorer/", "/cleaning/", "/eda/", "/visualization/", "/preprocessing/", "/export/"):
        assert client.get(url).status_code == 302


def test_csrf_blocks_forged_post(app):
    raw = app.test_client()
    assert raw.post("/reset").status_code in (302, 400)
    raw.get("/upload")
    response = raw.post("/upload", data={"csrf_token": "forged"})
    assert "reload the page" in raw.get(response.headers["Location"]).get_data(as_text=True)


def test_full_workflow_on_new_dataset(client, messy_df):
    assert client.upload(messy_df).status_code == 302
    for url in ("/dashboard", "/explorer/", "/cleaning/", "/eda/", "/visualization/", "/preprocessing/", "/export/"):
        assert client.get(url).status_code == 200, url
    assert client.post("/cleaning/apply/recommended_cleaning").status_code == 302
    assert client.post("/cleaning/apply/handle_missing", {"strategy": "auto"}).status_code == 302
    assert client.post("/cleaning/apply/handle_outliers", {"action": "cap", "k": "1.5"}).status_code == 302
    r = client.api("/explorer/rows", {"filters": [{"column": "city", "op": "contains", "value": "cai"}]})
    assert r.get_json()["ok"] and r.get_json()["filtered"] > 0
    for api, body in [("frequency", {"column": "city"}), ("groupby", {"group_cols": ["city"], "funcs": ["count"]}),
                      ("correlation", {"columns": ["score", "hours"]}),
                      ("relationship", {"col_a": "score", "col_b": "hours"})]:
        assert client.api(f"/eda/api/{api}", body).status_code == 200, api
    r = client.api("/visualization/api/save", {"chart_type": "histogram", "params": {"x": "score"}})
    assert r.status_code == 200
    assert client.post("/preprocessing/run", {"missing_numeric": "median", "missing_categorical": "most_frequent",
                                              "onehot": ["city"], "scaler": "standard", "scale_columns": ["score"],
                                              "drop_first": "on"}).status_code == 302
    assert "Result" in client.get("/preprocessing/").get_data(as_text=True)


def test_downloads(client, messy_df):
    client.upload(messy_df)
    client.post("/cleaning/apply/recommended_cleaning")
    client.api("/visualization/api/save", {"chart_type": "bar", "params": {"x": "city"}})
    client.post("/preprocessing/run", {"missing_numeric": "median", "missing_categorical": "most_frequent",
                                       "onehot": ["city"], "split_enabled": "on"})
    csv = client.get("/export/data/cleaned.csv")
    assert csv.status_code == 200 and len(pd.read_csv(io.BytesIO(csv.data))) < len(messy_df)
    xlsx = client.get("/export/data/cleaned.xlsx")
    assert pd.read_excel(io.BytesIO(xlsx.data)).shape[1] == messy_df.shape[1]
    assert client.get("/export/data/train.csv").status_code == 200
    assert client.get("/export/report.pdf").data[:4] == b"%PDF"
    assert b"Data quality" in client.get("/export/report.html").data
    archive = zipfile.ZipFile(io.BytesIO(client.get("/export/charts.zip").data))
    assert archive.namelist() and archive.namelist()[0].endswith(".html")
    assert b"operations" in client.get("/export/log.json").data


def test_multi_sheet_excel_flow(client):
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer) as writer:
        pd.DataFrame({"q": ["what?"]}).to_excel(writer, sheet_name="notes", index=False)
        pd.DataFrame({"a": range(30), "b": list("xy") * 15}).to_excel(writer, sheet_name="Data", index=False)
    buffer.seek(0)
    r = client.post("/upload", {"file": (buffer, "book.xlsx")}, content_type="multipart/form-data")
    assert r.headers["Location"].endswith("/sheets")
    page = client.get("/sheets").get_data(as_text=True)
    assert "Data" in page and "notes" in page
    assert client.post("/sheets", {"sheet": "Data"}).status_code == 302
    assert client.get("/dashboard").status_code == 200


def test_errors_are_friendly(client, messy_df):
    r = client.post("/upload", {"file": (io.BytesIO(b"x"), "a.exe")}, content_type="multipart/form-data")
    assert "Unsupported" in flashes(client, r)
    client.upload(messy_df)
    assert client.api("/visualization/api/render", {"chart_type": "scatter", "params": {"x": "city", "y": "grade"}}).status_code == 400
    assert client.api("/eda/api/relationship", {"col_a": "x"}).status_code == 400
    r = client.api("/explorer/rows", {"filters": [{"column": "score", "op": "gt", "value": "abc"}]})
    assert r.status_code == 400 and "not a number" in r.get_json()["error"]
    assert client.get("/export/data/processed.csv").status_code == 302
    assert client.get("/nope").status_code == 404


def test_html_injection_is_escaped(client):
    df = pd.DataFrame({"name": ['<script>alert(1)</script>', "ok", "fine", "x"] * 5, "v": range(20)})
    client.upload(df)
    page = client.get("/explorer/").get_data(as_text=True)
    assert "<script>alert(1)</script>" not in page
    cleaned = client.post("/cleaning/apply/recommended_cleaning")
    assert "<script>alert(1)</script>" not in client.get("/dashboard").get_data(as_text=True)


def test_sample_datasets_load(client):
    for name in ("retail_sales_demo.xlsx", "stackoverflow_survey_2026.csv"):
        r = client.post(f"/sample/{name}")
        assert r.status_code == 302
        if name.endswith("xlsx"):
            client.post("/sheets", {"sheet": "Data"})
        assert client.get("/dashboard").status_code == 200
    assert "Unknown sample" in flashes(client, client.post("/sample/evil.exe"))
