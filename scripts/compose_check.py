"""Smoke-test the built container over its published loopback interface."""

import json
from urllib.request import ProxyHandler, Request, build_opener

base = "http://127.0.0.1:8040"
client = build_opener(ProxyHandler({}))


def request(path, data=None, kind="application/json"):
    if isinstance(data, dict):
        data = json.dumps(data).encode()
    message = Request(base + path, data=data, headers={"Content-Type": kind})
    with client.open(message, timeout=60) as result:
        return result.read()


def check():
    assert json.loads(request("/healthz"))["articles"] == 18
    plate = request("/v1/plates/1")
    assert json.loads(request("/v1/ocr", plate, "application/octet-stream"))["station"] == "AOI-01"
    wav = request("/v1/samples/light")
    heard = json.loads(request("/v1/speech", wav, "audio/wav"))
    result = json.loads(request("/v1/search", {"query": heard["text"]}))
    assert result["eligible"] and result["hits"][0]["source"]["code"] == "OPT-12"
    print("Docker voice, OCR, embeddings and full-text search passed")


if __name__ == "__main__":
    check()
