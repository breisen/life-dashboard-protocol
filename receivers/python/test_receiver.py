"""Runs every case of vectors/payloads.json against receiver.py over real HTTP.

    pip install -r receivers/python/requirements.txt
    pytest receivers/python
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import http.client
import json
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

import receiver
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


def wire(request: dict) -> bytes:
    """The bytes on the wire: the body's UTF-8, or body_base64 decoded when the bytes are not UTF-8."""
    return request["body"].encode("utf-8") if "body" in request else base64.b64decode(request["body_base64"])


def post(port: int, request: dict) -> int:
    headers = {"Content-Type": "application/json; charset=utf-8"}
    if request["signature"] is not None:
        headers["X-Signature"] = request["signature"]
    req = urllib.request.Request(f"http://127.0.0.1:{port}/", data=wire(request), headers=headers, method="POST")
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
    if "hrv" in case:  # the method each heart rate variability record is read with, which the state does not show
        assert {record["uuid"]: method for method, series in store.hrv().items() for record in series} == case["hrv"]


@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
def test_valid_signatures_recompute(case: dict) -> None:
    """Every signature marked valid is the HMAC of the body's UTF-8 bytes under the case's secret."""
    for request in case["requests"]:
        if request["expect"]["signature"] == "valid":
            digest = hmac.new(case["secret"].encode("utf-8"), wire(request), hashlib.sha256)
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


SECRET = "q7Vx2LmN9pRt4KwZ8sYb3HcJ6fGd1EaU0oTiXnQyWvM"
CASE = {case["name"]: case for case in CASES}


def test_rows_are_labelled_with_the_sender(tmp_path: Path) -> None:
    """Every record and day keeps the source of the payload it came from, also one this receiver does not know."""
    store = Store(str(tmp_path / "receiver.db"))
    with running(SECRET, store) as port:
        for name in ("another-sender", "android-screen-time"):
            assert post(port, CASE[name]["requests"][0]) == 200
    assert {row[0] for row in store.db.execute("SELECT sender FROM records")} == {"com.example.healthapp"}
    assert set(store.db.execute("SELECT key, sender FROM days")) == {
        ("daily_totals", "com.example.healthapp"), ("screen_time", "screen_time")}


def test_screen_time_days_only_from_a_screen_time_payload(tmp_path: Path) -> None:
    store = Store(str(tmp_path / "receiver.db"))
    day = {"date": "2026-11-20", "total_screen_time_minutes": 6}
    store.apply({"timestamp": "2026-11-20T07:15:04Z", "source": "com.example.healthapp", "screen_time": [day]}, b"1")
    assert store.state()["days"] == {}
    store.apply({"timestamp": "2026-11-20T07:15:04Z", "source": "screen_time", "screen_time": [day]}, b"2")
    assert store.state()["days"] == {"screen_time": {"2026-11-20": day}}


def test_a_database_of_an_earlier_version_still_opens(tmp_path: Path) -> None:
    path = str(tmp_path / "receiver.db")
    old = sqlite3.connect(path)
    old.executescript("""
        CREATE TABLE records (type TEXT, uuid TEXT, seq INTEGER, data TEXT, PRIMARY KEY (type, uuid));
        CREATE TABLE days (key TEXT, date TEXT, seq INTEGER, data TEXT, PRIMARY KEY (key, date));
        CREATE TABLE deleted (type TEXT, uuid TEXT, seq INTEGER, PRIMARY KEY (type, uuid));
        CREATE TABLE highest (seq INTEGER, at REAL);
        INSERT INTO deleted VALUES ('steps', 'gone', 5);
    """)
    old.close()
    store = Store(path)
    case = CASE["deletion"]
    for request in case["requests"]:
        store.apply(json.loads(request["body"]), wire(request))
    assert store.state() == case["state"]


def test_state_option_prints_the_state(tmp_path: Path) -> None:
    path, case = str(tmp_path / "receiver.db"), CASE["buckets-combined-and-replaced"]
    store = Store(path)
    for request in case["requests"]:
        store.apply(json.loads(request["body"]), wire(request))
    store.db.close()
    script = Path(receiver.__file__)
    printed = subprocess.run([sys.executable, str(script), "--db", path, "--state"], capture_output=True, check=True)
    assert json.loads(printed.stdout) == {**case["state"], "hrv": {}}


def slow_clients(port: int, count: int) -> list[socket.socket]:
    """Connections that send half a request head and then nothing."""
    clients = [socket.create_connection(("127.0.0.1", port)) for _ in range(count)]
    for client in clients:
        client.sendall(b"POST / HTTP/1.1\r\nHost: localhost\r\nContent-Length: 10")
    time.sleep(0.2)  # until each has a thread
    return clients


def test_slow_connections_do_not_keep_others_out(tmp_path: Path) -> None:
    """16 clients that stall, twice what stopped this receiver before, and a ping next to them."""
    ping = CASE["android-test-ping"]["requests"][0]
    with running(SECRET, Store(str(tmp_path / "receiver.db"))) as port:
        clients = slow_clients(port, 16)
        started = time.monotonic()
        assert post(port, ping) == 200
        assert time.monotonic() - started < 2
        for client in clients:
            client.close()


def test_a_slow_connection_is_dropped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A head that takes longer than HEAD_SECONDS, also when a byte arrives now and then, and a body that
    takes longer than BODY_SECONDS: the receiver hangs up."""
    monkeypatch.setattr(receiver, "HEAD_SECONDS", 0.5)
    monkeypatch.setattr(receiver, "BODY_SECONDS", 0.5)
    with running(SECRET, Store(str(tmp_path / "receiver.db"))) as port:
        head, body = slow_clients(port, 1)[0], socket.create_connection(("127.0.0.1", port))
        body.sendall(b"POST / HTTP/1.1\r\nHost: localhost\r\nContent-Length: 10\r\n\r\n{")
        started = time.monotonic()
        for client in (head, body):
            client.settimeout(5)
            with contextlib.suppress(ConnectionError):
                while time.monotonic() - started < 3:
                    client.sendall(b" ")  # a byte every 0.1 s keeps a per-read timeout from ever firing
                    time.sleep(0.1)
            with contextlib.suppress(ConnectionError):
                assert client.recv(100) == b""  # closed without an answer
            client.close()
        assert time.monotonic() - started < 3


def test_full_is_answered_at_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """With every thread taken, the next client is turned away right away instead of left waiting, and
    a thread that comes free is used again."""
    monkeypatch.setattr(receiver, "MAX_CONNECTIONS", 4)
    ping = CASE["android-test-ping"]["requests"][0]
    with running(SECRET, Store(str(tmp_path / "receiver.db"))) as port:
        clients = slow_clients(port, 4)
        started = time.monotonic()
        try:
            assert post(port, ping) == 503
        except (ConnectionError, urllib.error.URLError):
            pass  # the receiver hung up before the 503 could be read: the app tries again either way
        assert time.monotonic() - started < 2
        for client in clients:
            client.close()
        time.sleep(0.2)
        assert post(port, ping) == 200
