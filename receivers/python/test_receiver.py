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
MALFORMED = json.loads((VECTORS_DIR / "malformed.json").read_text("utf-8"))


@contextlib.contextmanager
def running(secret: str, store: Store, test_clock: bool = True):
    """The receiver on a free port. With test_clock it takes its clock from the header a vector gives."""
    server = Receiver(("127.0.0.1", 0), secret, store, test_clock=test_clock)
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
    if "clock" in request:  # the receiver's clock when this request arrives
        headers[receiver.CLOCK_HEADER] = request["clock"]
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
    if "hrv" in case:  # the method each heart rate variability record or bucket is read with, which the state does not show
        assert {value.get("uuid", value.get("bucket_start")): method for method, series in store.hrv().items() for value in series} == case["hrv"]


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


def test_a_database_of_version_1_2_still_opens(tmp_path: Path) -> None:
    """Version 1.2 kept the timestamp of a deletion and of the highest sequence as seconds in a column at.
    They are read as the nanoseconds this version keeps, and the deletion still holds."""
    path = str(tmp_path / "receiver.db")
    old = sqlite3.connect(path)
    old.executescript("""
        CREATE TABLE records (type TEXT, uuid TEXT, seq INTEGER, data TEXT, sender TEXT, PRIMARY KEY (type, uuid));
        CREATE TABLE days (key TEXT, date TEXT, seq INTEGER, data TEXT, sender TEXT, PRIMARY KEY (key, date));
        CREATE TABLE deleted (type TEXT, uuid TEXT, seq INTEGER, at REAL, PRIMARY KEY (type, uuid));
        CREATE TABLE buckets (type TEXT, start TEXT, data TEXT, PRIMARY KEY (type, start));
        CREATE TABLE applied (body TEXT PRIMARY KEY);
        CREATE TABLE highest (seq INTEGER, at REAL);
        INSERT INTO buckets VALUES ('steps', '2026-11-20T07:00:00Z', '{"bucket_start": "2026-11-20T07:00:00Z", "total": 5.0}');
    """)
    # The meal of the case deletion, deleted by sync 2102 before a reinstall, and the first payload after it.
    sync_2101, sync_2102 = (json.loads(request["body"]) for request in CASE["deletion"]["requests"][:2])
    deleted, began = receiver.instant(sync_2102["timestamp"]), receiver.instant("2026-11-24T08:10:05.402Z")
    old.execute("INSERT INTO deleted VALUES ('nutrition', ?, NULL, ?)", (sync_2101["nutrition"][0]["uuid"], deleted / 1e9))
    old.execute("INSERT INTO highest VALUES (1, ?)", (began / 1e9,))
    old.commit()
    old.close()
    store = Store(path)
    # The moment the highest sequence arrived was not kept then: the timestamp of its payload stands in for it.
    assert store.db.execute("SELECT seq, seen, began FROM highest").fetchall() == [(1, str(began), None)]
    assert store.db.execute("SELECT built FROM deleted").fetchall() == [(str(deleted),)]
    request = CASE["deletion"]["requests"][0]  # sync 2101, built a quarter of an hour before the deletion
    store.apply(json.loads(request["body"]), wire(request))
    assert "nutrition" not in store.state()["records"]
    assert store.state()["buckets"] == {"steps": {"2026-11-20T07:00:00Z": {"bucket_start": "2026-11-20T07:00:00Z", "total": 5.0}}}
    Store(path)  # and it opens a second time


def test_every_body_gets_an_answer(tmp_path: Path) -> None:
    """vectors/malformed.json: a few hundred bodies that no sender writes, posted to one receiver. Every
    one gets the status the file says, never a closed connection, and the receiver still answers
    afterwards (R39)."""
    ping = CASE["android-test-ping"]["requests"][0]
    with running(MALFORMED["secret"], Store(str(tmp_path / "receiver.db"))) as port:
        for index, request in enumerate(MALFORMED["requests"]):
            assert post(port, request) == request["status"], f"body {index}: {request['about']}"
        assert post(port, ping) == 200


def test_a_fault_while_storing_is_answered(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    """Should storing a payload ever fail, the request still gets a status: 500, which the app tries again."""
    def fail(self: Store, payload: dict, body: bytes, now: int | None = None) -> list[str]:
        raise RuntimeError("the disk is full")
    monkeypatch.setattr(Store, "apply", fail)
    with running(SECRET, Store(str(tmp_path / "receiver.db"))) as port:
        assert post(port, CASE["android-sync"]["requests"][0]) == 500
        assert post(port, CASE["android-test-ping"]["requests"][0]) == 200
    assert "the disk is full" in capsys.readouterr().err


@pytest.mark.parametrize(("text", "nanoseconds"), [
    ("2026-12-01T06:12:00Z", 1796105520_000000000),
    ("2026-12-01T06:12:00.5Z", 1796105520_500000000),
    ("2026-12-01T06:12:00.203417559Z", 1796105520_203417559),
    ("2026-12-01T07:12:00+01:00", 1796105520_000000000),
    ("2026-11-30T22:12:00.5-08:00", 1796105520_500000000),
    ("2026-12-01T06:12:00-00:00", 1796105520_000000000),
    ("1970-01-01T00:00:00Z", 0),
    ("1969-12-31T23:59:59.999999999Z", -1),
    ("0001-01-01T00:00:00Z", -62135596800_000000000),
    ("9999-12-31T23:59:59.999999999-23:59", 253402387139_999999999),
    ("2024-02-29T00:00:00Z", 1709164800_000000000),
    ("2026-12-01T06:12:00", None), ("2026-12-01 06:12:00Z", None), ("2026-12-01t06:12:00z", None),
    ("2026-12-01T06:12Z", None), ("2026-12-01", None), ("20261201T061200Z", None),
    ("2026-12-01T06:12:00+0100", None), ("2026-12-01T06:12:00+01", None), ("2026-12-01T06:12:00.Z", None),
    ("2026-12-01T06:12:00,5Z", None), ("2026-12-01T06:12:00.2034175591Z", None), ("2026-12-01T06:12:60Z", None),
    ("2026-12-01T24:00:00Z", None), ("2026-02-30T06:12:00Z", None), ("2023-02-29T06:12:00Z", None),
    ("0000-01-01T00:00:00Z", None), ("2026-12-01T06:12:00+24:00", None), ("2026-12-01T06:12:00+01:60", None),
    (" 2026-12-01T06:12:00Z", None), ("2026-12-01T06:12:00Z\n", None), ("\uff12026-12-01T06:12:00Z", None),
    ("1796105520", None), (1796105520, None), (None, None),
])
def test_a_time_is_read_by_the_one_grammar(text: object, nanoseconds: int | None) -> None:
    """payload.md, Times: the same table as in the TypeScript test, so both receivers read a time alike."""
    assert receiver.instant(text) == nanoseconds


def test_a_sequence_is_a_whole_number_from_0_to_2_53_minus_1() -> None:
    assert [receiver.sequence(value) for value in (0, 1842, 1842.0, 2 ** 53 - 1)] == [0, 1842, 1842, 2 ** 53 - 1]
    assert all(receiver.sequence(value) is None for value in (-1, 1842.5, 2 ** 53, 1e300, "1842", True, None, [1842]))


def sync(sequence: int, timestamp: str, steps: int, **more: object) -> dict:
    """A small payload: one day total, and what a test adds."""
    return {"timestamp": timestamp, "source": "health_connect", "sequence": sequence,
            "daily_totals": [{"date": "2026-11-27", "steps": steps}], **more}


def steps_held(store: Store) -> int:
    return store.state()["days"]["daily_totals"]["2026-11-27"]["steps"]


def test_a_timestamp_ahead_of_the_clock_is_ordered_by_its_arrival_and_said(tmp_path: Path) -> None:
    """R41: the effective time is the timestamp, or the moment of arrival when the timestamp lies after it.
    More than ten minutes ahead is worth a line to whoever runs the receiver; less is two clocks that differ."""
    store, now = Store(str(tmp_path / "receiver.db")), receiver.instant("2026-11-27T08:10:00Z")
    assert store.apply(sync(1, "2026-11-27T08:09:59Z", 10), b"1", now) == []
    assert store.apply(sync(2, "2026-11-27T08:20:00.000000001Z", 20), b"2", now + 1) == []  # ten minutes: not said, still not believed
    assert store.db.execute("SELECT built FROM days").fetchall() == [(str(now + 1),)]
    notes = store.apply(sync(3, "2099-01-01T00:00:00Z", 30), b"3", now + 2)
    assert len(notes) == 1 and "2099-01-01T00:00:00Z" in notes[0] and "R41" in notes[0]
    assert store.db.execute("SELECT built FROM days").fetchall() == [(str(now + 2),)]
    assert store.apply(sync(4, "2026-11-27T08:20:00.000000004Z", 40), b"4", now + 3)  # one nanosecond over ten minutes


def test_of_two_payloads_the_later_one_arrived_later(tmp_path: Path) -> None:
    """R41: a clock that reads the same twice, or a little earlier, is taken a step past the previous arrival.
    A clock that was set back a second or more is believed."""
    store, now = Store(str(tmp_path / "receiver.db")), receiver.instant("2026-11-27T08:10:00Z")
    half, arrived = 500_000_000, []
    for index, clock in enumerate((now, now, now - half, now - 4 * half, now - 4 * half)):
        store.apply(sync(index, "2099-01-01T00:00:00Z", index), str(index).encode(), clock)
        arrived.append(int(store.db.execute("SELECT built FROM days").fetchone()[0]))
    assert arrived == [now, now + 1, now + 2, now - 4 * half, now - 4 * half + 1]


def test_two_installs_on_one_address_are_said(tmp_path: Path) -> None:
    """R32: the second new install within a day is two installs that share the address. One is a reinstall."""
    store, minute = Store(str(tmp_path / "receiver.db")), 60 * 10 ** 9
    start = receiver.instant("2026-11-27T09:00:00Z")
    arrivals = [(49, "2026-11-27T09:00:00Z", 800), (1, "2026-11-27T09:10:00Z", 5000), (50, "2026-11-27T09:15:00Z", 1000),
                (2, "2026-11-27T09:25:00Z", 5200), (51, "2026-11-27T09:30:00Z", 1100)]
    notes = [store.apply(sync(*arrival), str(index).encode(), receiver.instant(arrival[1]) + 1)
             for index, arrival in enumerate(arrivals)]
    assert [len(found) for found in notes] == [0, 0, 0, 1, 0] and "R32, R43" in notes[3][0]
    assert steps_held(store) == 1100  # each is the latest when it arrives
    # The same a day later is one more reinstall, and says nothing.
    assert store.apply(sync(1, "2026-11-28T09:25:00Z", 7), b"later", start + 2 * 24 * 60 * minute) == []


def test_the_clock_is_the_receivers_own_unless_it_is_started_for_a_test(tmp_path: Path) -> None:
    """X-Test-Clock is not signed. Only a receiver started with test_clock reads it."""
    request = CASE["android-sync"]["requests"][0]
    built = receiver.instant(json.loads(request["body"])["timestamp"])
    for test_clock, kept in ((False, built), (True, receiver.instant("2000-01-01T00:00:00Z"))):
        store = Store(str(tmp_path / f"{test_clock}.db"))
        with running(SECRET, store, test_clock) as port:
            assert post(port, {**request, "clock": "2000-01-01T00:00:00Z"}) == 200
        assert {row[0] for row in store.db.execute("SELECT built FROM records")} == {str(kept)}
    store, before = Store(str(tmp_path / "now.db")), time.time_ns()
    store.apply(sync(1, "2099-01-01T00:00:00Z", 1), b"1")
    assert before <= int(store.db.execute("SELECT built FROM days").fetchone()[0]) <= time.time_ns()


def test_the_receivers_own_clock_set_back_does_not_hide_a_new_install(tmp_path: Path) -> None:
    """The moment the highest sequence arrived is kept on this receiver's clock. When that clock is set back,
    the moment lies in the future, where no payload can be later than it: it is brought back to now."""
    store, hour = Store(str(tmp_path / "receiver.db")), 3600 * 10 ** 9
    noon = receiver.instant("2026-11-27T12:00:00Z")
    store.apply(sync(500, "2026-11-27T11:59:00Z", 100), b"1", noon + 24 * hour)  # this receiver's clock is a day ahead
    store.apply(sync(1, "2026-11-27T12:30:00Z", 200), b"2", noon + hour)  # and is right again: a new install, not yet seen as one
    assert steps_held(store) == 100
    assert store.db.execute("SELECT seq, seen FROM highest").fetchall() == [(500, str(noon + hour))]
    store.apply(sync(2, "2026-11-27T13:15:00Z", 300), b"3", noon + 2 * hour)
    assert steps_held(store) == 300
    # The same for the start of an install that this receiver's clock put in the future: a payload that
    # says 2099 began one while that clock was a day ahead. The payloads after it are of that install.
    store.apply(sync(1, "2099-01-01T00:00:00Z", 400), b"4", noon + 26 * hour)
    assert store.db.execute("SELECT began FROM highest").fetchall() == [(str(noon + 26 * hour),)]
    store.apply(sync(2, "2026-11-27T15:00:00Z", 500), b"5", noon + 3 * hour + 1)
    store.apply(sync(3, "2026-11-27T15:15:00Z", 600), b"6", noon + 3 * hour + 2)
    assert steps_held(store) == 600
    assert store.db.execute("SELECT seq, began FROM highest").fetchall() == [(3, str(noon + 3 * hour + 1))]


@pytest.mark.parametrize(("tombstone", "payload", "later"), [
    ((3002, "06:15"), (3003, "05:30", False), False),  # one install: the sequence, whatever the clock said
    ((3002, "06:15"), (3001, "07:00", False), True),
    ((3002, "06:15"), (3002, "06:15", False), False),  # the payload that carried the deletion
    ((None, "06:15"), (1, "07:00", False), False),  # across installs: the effective time
    ((None, "06:15"), (1, "06:00", False), True),
    ((None, "06:15"), (1, "06:15", False), False),  # the same instant: stored again
    ((7, "06:15"), (None, "06:15", True), True),  # unless the current install deleted it and the payload is of an earlier one
    ((7, "06:15"), (None, "06:00", True), True),
    ((7, "06:15"), (None, "06:30", False), False),  # a payload without a sequence, built later
    ((7, None), (None, "06:00", True), False),  # a time that is missing decides nothing
])
def test_a_tombstone_is_ordered_by_sequence_within_an_install(tombstone: tuple, payload: tuple, later: bool) -> None:
    """The same table as in the TypeScript test."""
    at = lambda clock: None if clock is None else receiver.instant(f"2026-11-21T{clock}:00Z")  # noqa: E731
    origin = receiver.Origin(payload[0], at(payload[1]), "health_connect", payload[2])
    built = None if tombstone[1] is None else str(at(tombstone[1]))
    assert receiver.deleted_later(tombstone[0], built, origin) is later


@pytest.mark.parametrize(("body", "read"), [
    (b'{"a":1,"b":{"a":2},"c":[{"a":3},{"a":4}]}', True),
    (b'{"a":1,"a":2}', False), (b'{"a":1,"a":1}', False), (b'{"a":{"b":1,"b":2}}', False),
    (b'{"a":[{"b":1,"c":2,"b":3}]}', False), (b'{"a":1,"\\u0061":2}', False), (b'{"":1,"":2}', False),
    (b'{"__proto__":1,"__proto__":2}', False), (b'{"a":1,"A":2}', True), (b'{"a":"\\",\\"a\\":1"}', True),
    (b'{"\xc3\xa9":1,"e\xcc\x81":2}', True),
])
def test_a_name_twice_in_one_object_is_not_read(body: bytes, read: bool) -> None:
    """R42, and the same table as in the TypeScript test: names are compared as they read after their escapes."""
    assert (receiver.parse(body) is not None) is read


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
