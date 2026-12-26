import json
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from werkdialog.api import app


@pytest.fixture(scope="module")
def web():
    with TestClient(app) as client:
        yield client


def test_local_dashboard_and_contract(web):
    assert "WerkDialog AI" in web.get("/").text
    response = web.get("/healthz")
    assert response.json()["articles"] == 18
    assert response.headers["cache-control"] == "no-store"
    assert web.get("/openapi.json").json() == json.loads(Path("docs/openapi.json").read_bytes())
    assert web.get("/healthz", headers={"host": "example.invalid"}).status_code == 400
    assert web.get("/v1/benchmarks").json()["speech"]["results"]["utterances"] == 12


@pytest.mark.parametrize(
    "data",
    [
        {"station": "AOI-03"},
        {"station": "AOI-01", "number": "123"},
        {"station": None},
    ],
)
def test_reject_unknown_fields_and_station(web, data):
    r = web.post("/v1/calls", json=data)
    assert r.status_code == 422 and "123" not in r.text


def test_http_limits_and_fetch_origin(web):
    assert web.post("/v1/calls", json={}, headers={"sec-fetch-site": "cross-site"}).status_code == 403
    assert web.post("/v1/calls", content=b"{}").status_code == 415
    assert web.post("/v1/search", json={"query": "x" * 9000}).status_code == 413
    assert (
        web.post("/v1/speech", content=b"RIFF", headers={"content-type": "audio/wav"}).status_code
        == 422
    )
    assert web.get("/v1/samples/arbitrary").status_code == 422


def test_client_can_retry_receipt_and_resolve(web):
    call = web.post("/v1/calls", json={}).json()
    path = "/v1/calls/" + call["id"]
    issue = {"text": "Beleuchtung ausgefallen", "version": 0}
    proposal = web.post(path + "/turn", json=issue).json()
    assert proposal["source"]["code"] == "OPT-12" and proposal["phase"] == "confirm"
    assert web.post(path + "/turn", json=issue).status_code == 409
    consent = {"text": "Ja bitte", "version": 1, "command_id": str(uuid4())}
    result = web.post(path + "/turn", json=consent).json()
    assert web.post(path + "/turn", json=consent).json() == result
    assert [x["outcome"] for x in web.get(path + "/events").json()] == ["proposed", "accepted"]
    key = result["ticket_id"]
    assert key in [x["id"] for x in web.get("/v1/tickets").json()]
    assert web.post("/v1/tickets/" + key, json={"status": "resolved"}).status_code == 409
    for target in ["assigned", "resolved"]:
        assert web.post("/v1/tickets/" + key, json={"status": target}).json() == {"status": target}
    assert web.get(path + "/audio/2").content.startswith(b"RIFF")
    assert web.get(path + "/audio/99").status_code == 404
    assert web.get(f"/v1/calls/{uuid4()}/events").status_code == 404


def test_image_api(web):
    r = web.get("/v1/plates/2")
    assert r.headers["content-type"] == "image/png"
    data = web.post("/v1/ocr", content=r.content, headers={"content-type": "application/octet-stream"})
    assert data.json()["station"] == "AOI-02"


def test_voice_to_query(web):
    r = web.get("/v1/samples/light")
    heard = web.post("/v1/speech", content=r.content, headers={"content-type": "audio/wav"}).json()
    assert "beleuchtung" in heard["text"].lower()
    reply = web.post("/v1/search", json={"query": heard["text"]}).json()
    assert reply["eligible"] and reply["hits"][0]["source"]["code"] == "OPT-12"
