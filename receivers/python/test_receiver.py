"""Runs every case of vectors/payloads.json against receiver.py over real HTTP.

    pip install pytest
    pytest receivers/python
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from receiver import Receiver, Store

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
