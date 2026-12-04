"""Runs every case of vectors/payloads.json against receiver.py over real HTTP.

    pip install -r receivers/python/requirements.txt
    pytest receivers/python
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import http.client
import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from receiver import MAX_BODY, Receiver, Store

VECTORS_DIR = Path(__file__).resolve().parents[2] / "vectors"
CASES = json.loads((VECTORS_DIR / "payloads.json").read_text("utf-8"))["cases"]
EXCHANGES = json.loads((VECTORS_DIR / "answers" / "exchanges.json").read_text("utf-8"))["cases"]


@contextlib.contextmanager
def running(secret: str, store: Store):
    server = Receiver(("127.0.0.1", 0), secret, store)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        yield server.server_port
    finally:
        server.shutdown()
        server.server_close()


def post(port: int, request: dict) -> int:
    headers = {"Content-Type": "application/json; charset=utf-8"}
    if request["signature"] is not None:
        headers["X-Signature"] = request["signature"]
    data = request["body"].encode("utf-8")  # the bytes on the wire
    req = urllib.request.Request(f"http://127.0.0.1:{port}/", data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code


@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
def test_vector(case: dict, tmp_path: Path) -> None:
    store = Store(str(tmp_path / "receiver.db"))
    with running(case["secret"], store) as port:
        for index, request in enumerate(case["requests"]):
            assert post(port, request) == request["expect"]["status"], f"request {index}"
    assert store.state() == case["state"]


@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
def test_valid_signatures_recompute(case: dict) -> None:
    """Every signature marked valid is the HMAC of the body's UTF-8 bytes under the case's secret."""
    for request in case["requests"]:
        if request["expect"]["signature"] == "valid":
            digest = hmac.new(case["secret"].encode("utf-8"), request["body"].encode("utf-8"), hashlib.sha256)
            assert request["signature"] == "sha256=" + digest.hexdigest()


@pytest.mark.parametrize("case", EXCHANGES, ids=[case["name"] for case in EXCHANGES])
def test_answer_vectors_status(case: dict, tmp_path: Path) -> None:
    """The integration's requests get the integration's status here too. The answer body is not compared:
    this receiver does not implement the optional signed answer."""
    with running(case["secret"], Store(str(tmp_path / "receiver.db"))) as port:
        assert post(port, case["request"]) == case["expect"]["status"]


def raw(port: int, method: str, headers: dict) -> int:
    """A request with the headers as given and no body, as a client that lies about its body sends it."""
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    connection.putrequest(method, "/", skip_accept_encoding=True)
    for name, value in headers.items():
        connection.putheader(name, value)
    connection.endheaders()
    status = connection.getresponse().status
    connection.close()
    return status


@pytest.mark.parametrize(("method", "headers", "status"), [
    ("POST", {"Content-Length": str(MAX_BODY + 1)}, 413),  # refused before a byte of the body is read
    ("POST", {"Content-Length": "-1"}, 400),
    ("POST", {}, 411),
    ("PUT", {"Content-Length": "0"}, 405),
], ids=["too-large", "negative-length", "no-length", "put"])
def test_refused_before_reading(method: str, headers: dict, status: int, tmp_path: Path) -> None:
    with running("q7Vx2LmN9pRt4KwZ8sYb3HcJ6fGd1EaU0oTiXnQyWvM", Store(str(tmp_path / "receiver.db"))) as port:
        assert raw(port, method, headers) == status
