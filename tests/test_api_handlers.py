import json
from functions.api.app import InsightIn, handle_presign_upload


def test_insight_model_validation():
    m = InsightIn(category="eng", text="ok", sentiment=0)
    assert m.category == "eng"


def test_presign_requires_filename(monkeypatch):
    event = {
        "httpMethod": "GET",
        "path": "/api/v1/presign-upload",
        "queryStringParameters": {},
        "headers": {},
    }
    resp = handle_presign_upload(event)
    d = json.loads(resp.body)
    assert resp.statusCode == 400
    assert d["error"] == "filename and bucket required"
