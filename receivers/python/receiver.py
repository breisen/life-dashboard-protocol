#!/usr/bin/env python3
"""A minimal Life Dashboard Protocol receiver. Python 3.11 or newer, standard library only.

    export LIFE_DASHBOARD_SECRET=...   # or --secret, which other users on the machine can see in ps
    python3 receiver.py [--host 0.0.0.0] [--port 8765] [--db life-dashboard.db]

It verifies X-Signature over the raw body, answers 401 when it does not match, refuses a body that
is not JSON or of another major version with 400, answers a test ping without storing anything,
and keeps the rest in SQLite: records by type and uuid, days (daily_totals, screen_time,
activity_rings) by key and date, buckets by type and window, and deletions. sequence settles what
a late payload may change. One phone per receiver: sequence counts per install.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import hmac
import json
import os
import re
import socket
import sqlite3
import sys
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import NamedTuple

DAY_KEYS = ("daily_totals", "screen_time", "activity_rings")
DERIVED = ("sleep", "menstruation_period")  # the iOS app builds these, with a uuid from their first sample
HRV_METHOD = {"health_connect": "rmssd", "healthkit_ios": "sdnn"}  # what each app measures, when a record does not say
MAX_BODY = 32 * 1024 * 1024  # a backfill payload can be several megabytes
MAX_CONNECTIONS = 64  # requests handled at once; one more is answered 503 right away
HEAD_SECONDS = 10  # the request line and the headers
BODY_SECONDS = 60  # the whole body
READ_SECONDS = 10  # one read: the apps give up after 10 seconds without progress too

# seq and at are the sequence and the timestamp of the payload a row came from, sender its source.
SCHEMA = """
CREATE TABLE IF NOT EXISTS records (type TEXT, uuid TEXT, seq INTEGER, data TEXT, sender TEXT, PRIMARY KEY (type, uuid));
CREATE TABLE IF NOT EXISTS days (key TEXT, date TEXT, seq INTEGER, data TEXT, sender TEXT, PRIMARY KEY (key, date));
CREATE TABLE IF NOT EXISTS deleted (type TEXT, uuid TEXT, seq INTEGER, at REAL, PRIMARY KEY (type, uuid));
CREATE TABLE IF NOT EXISTS buckets (type TEXT, start TEXT, data TEXT, PRIMARY KEY (type, start));
CREATE TABLE IF NOT EXISTS applied (body TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS highest (seq INTEGER, at REAL);
"""
# What a database made by an earlier version of this file lacks.
ADDED = ("ALTER TABLE records ADD COLUMN sender TEXT", "ALTER TABLE days ADD COLUMN sender TEXT",
         "ALTER TABLE deleted ADD COLUMN at REAL")


class Origin(NamedTuple):
    """The payload a record, a day or a deletion came from."""
    seq: int | None  # sequence: orders the payloads of one install
    at: float | None  # timestamp: when it was built
    source: str | None  # the top-level source: which sender built it


def signature_ok(secret: str, body: bytes, header: str | None) -> bool:
    """X-Signature is sha256= and the lowercase hex HMAC-SHA256 of the raw body, keyed with the secret's UTF-8."""
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), (header or "").encode("utf-8"))


def parse(body: bytes) -> object:
    """The body as JSON (RFC 8259), or None when it is not. UTF-8 only. A BOM in front is skipped: a
    sender must not write one, and reading past it loses nothing. NaN and Infinity are not JSON,
    though Python's parser takes them unless told otherwise."""
    def not_json(name: str) -> None:
        raise ValueError(name)
    try:
        return json.loads(body.decode("utf-8").removeprefix("\ufeff"), parse_constant=not_json)
    except (ValueError, RecursionError):
        return None


def number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def combine(old: dict, new: dict) -> dict:
    """Two parts of one bucket window as one: counts and totals added, the range widened, the average weighted."""
    counts = [b["sample_count"] if number(b.get("sample_count")) else 0 for b in (old, new)]
    out = {**old, **new, "sample_count": sum(counts)}
    out.pop("complete", None)  # the stored window was whole; with a part added nobody vouches for the sum
    for key, join in (("total", sum), ("min", min), ("max", max)):
        if number(old.get(key)) and number(new.get(key)):
            out[key] = join((old[key], new[key]))
    if number(old.get("avg")) and number(new.get("avg")) and sum(counts):
        out["avg"] = (old["avg"] * counts[0] + new["avg"] * counts[1]) / sum(counts)
    sources = [s for b in (old, new) if isinstance(b.get("sources"), list) for s in b["sources"] if isinstance(s, str)]
    if sources:
        out["sources"] = list(dict.fromkeys(sources))
    return out


def newer(stored: int | None, seq: int | None) -> bool:
    """Whether a payload with seq may replace what came from stored. Without a sequence on either side
    (a very old app, or stored before a reinstall) nothing is known to be older, so it may."""
    return stored is None or seq is None or seq >= stored


def instant(text: object) -> float | None:
    """Seconds since the epoch for an ISO 8601 time with Z or an offset and any fraction."""
    match = re.fullmatch(r"(.+?)(?:\.(\d+))?(Z|[+-]\d\d:\d\d)", text) if isinstance(text, str) else None
    if not match:
        return None
    try:
        whole = datetime.fromisoformat(match[1] + ("+00:00" if match[3] == "Z" else match[3]))
    except ValueError:
        return None
    return whole.timestamp() + float("0." + (match[2] or "0"))


def span(kind: str, record: dict) -> tuple[float, float] | None:
    """The time a record the iOS app builds itself covers: a night of sleep, or a period."""
    if kind == "sleep":
        end, length = instant(record.get("session_end_time")), record.get("duration_seconds")
        return (end - length, end) if end is not None and isinstance(length, (int, float)) else None
    start, end = instant(record.get("start_time")), instant(record.get("end_time"))
    return (start, end) if start is not None and end is not None else None


class Store:
    def __init__(self, path: str) -> None:
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript(SCHEMA)
        for change in ADDED:
            with contextlib.suppress(sqlite3.OperationalError):  # the column is there already
                self.db.execute(change)
        self.lock = threading.Lock()

    def apply(self, payload: dict, body: bytes) -> None:
        """Stores what a payload carries; body is the bytes it arrived as. A heartbeat needs no case of its
        own: it carries a writeback block and nothing to store. A payload that has deletions or records
        next to that block is not one, and is applied like any other."""
        seq, source = payload.get("sequence"), payload.get("source")
        # A whole number that fits a double, read the same way by the TypeScript receiver.
        seq = int(seq) if number(seq) and abs(seq) < 2 ** 53 and float(seq).is_integer() else None
        origin = Origin(seq, instant(payload.get("timestamp")), source if isinstance(source, str) else None)
        stored: set[tuple[str, str]] = set()  # what this payload stored, so its own records never replace each other
        buckets: list[tuple[str, dict]] = []
        with self.lock, self.db:
            self._new_install(origin)
            # Deletions first, so a record in the same payload that replaces a deleted one stays.
            deletions = payload.get("deleted_records")
            for item in deletions if isinstance(deletions, list) else []:
                if isinstance(item, dict) and isinstance(item.get("type"), str) and isinstance(item.get("uuid"), str):
                    self._delete(item["type"], item["uuid"], origin)
            for key, value in payload.items():
                if key == "deleted_records" or not isinstance(value, list):
                    continue
                for item in value:
                    if not isinstance(item, dict):
                        continue
                    if key in DAY_KEYS and isinstance(item.get("date"), str):
                        # screen_time is the one source of a Screen Time payload; any other source,
                        # known or not, is a health payload, which has no such days.
                        if key != "screen_time" or source == "screen_time":
                            self._day(key, item, origin)
                    elif isinstance(item.get("bucket_start"), str):
                        buckets.append((key, item))
                    elif isinstance(item.get("uuid"), str):
                        self._record(key, item, origin, stored)
            # Records and days can be applied twice; a bucket that is combined twice counts twice.
            # So remember the bodies whose buckets went in, and leave those of a repeat out.
            if buckets and self.db.execute("INSERT OR IGNORE INTO applied VALUES (?)",
                                           (hashlib.sha256(body).hexdigest(),)).rowcount:
                for key, item in buckets:
                    self._bucket(key, item)

    def _new_install(self, origin: Origin) -> None:
        """sequence starts again at 1 after a reinstall. A payload with a lower sequence than the highest
        applied but a later timestamp comes from a new install: forget the stored sequence numbers, so
        its payloads apply. A late payload keeps the timestamp it was built with, so it never looks new.
        A deletion keeps its timestamp, which still says which payloads are older than it."""
        seq, at = origin.seq, origin.at
        if seq is None or at is None:
            return
        highest = self.db.execute("SELECT seq, at FROM highest").fetchone()
        reinstalled = highest is not None and seq < highest[0] and at > highest[1]
        if reinstalled:
            for table in ("records", "days", "deleted"):
                self.db.execute(f"UPDATE {table} SET seq = NULL")
        if highest is None or seq >= highest[0] or reinstalled:
            self.db.execute("DELETE FROM highest")
            self.db.execute("INSERT INTO highest VALUES (?, ?)", (seq, at))

    def _deleted_later(self, kind: str, uuid: object, origin: Origin) -> bool:
        """Deleted by a newer payload than this one: it stays deleted. Newer by sequence, or built later:
        the sequence of another install says nothing here, and a replayed payload of an old install
        must not bring a record back. A payload built after the deletion restores it."""
        if not isinstance(uuid, str):
            return False
        ids = (uuid, uuid.split("#", 1)[0])  # a sample <record id>#<ms> goes with its record
        return self.db.execute("SELECT 1 FROM deleted WHERE type = ? AND uuid IN (?, ?) AND (seq > ? OR at > ?)",
                               (kind, *ids, origin.seq, origin.at)).fetchone() is not None

    def _delete(self, kind: str, uuid: str, origin: Origin) -> None:
        seq = origin.seq
        if not self._deleted_later(kind, uuid, origin):  # an older deletion does not weaken a newer one
            # The tombstone keeps the timestamp next to the sequence: it is what still orders it after a reinstall.
            self.db.execute("INSERT OR REPLACE INTO deleted VALUES (?, ?, ?, ?)", (kind, uuid, seq, origin.at))
        # A heart rate deletion names the record; its samples are stored as <uuid>#<ms>.
        rows = self.db.execute("SELECT uuid, seq, data FROM records WHERE type = ? AND (uuid = ? OR substr(uuid, 1, ?) = ?)",
                               (kind, uuid, len(uuid) + 1, uuid + "#")).fetchall()
        if kind == "sleep":  # on iOS a sleep deletion names a stage, and the night is not sent again for it
            rows += self.db.execute("SELECT uuid, seq, data FROM records WHERE type = 'sleep' AND uuid != ?",
                                    (uuid,)).fetchall()
        for row_uuid, row_seq, data in rows:
            if not newer(row_seq, seq):
                continue
            if row_uuid == uuid or row_uuid.startswith(uuid + "#"):
                self.db.execute("DELETE FROM records WHERE type = ? AND uuid = ?", (kind, row_uuid))
                continue
            session = json.loads(data)
            stages = session.get("stages") if isinstance(session.get("stages"), list) else []
            kept = [s for s in stages if not (isinstance(s, dict) and s.get("uuid") == uuid)]
            if not kept and stages:
                self.db.execute("DELETE FROM records WHERE type = 'sleep' AND uuid = ?", (row_uuid,))
            elif len(kept) < len(stages):
                self.db.execute("UPDATE records SET data = ? WHERE type = 'sleep' AND uuid = ?",
                                (json.dumps({**session, "stages": kept}), row_uuid))

    def _day(self, key: str, day: dict, origin: Origin) -> None:
        stored = self.db.execute("SELECT seq, data FROM days WHERE key = ? AND date = ?", (key, day["date"])).fetchone()
        if stored is not None and not newer(stored[0], origin.seq):
            return
        held = json.loads(stored[1]) if stored is not None else {}
        if key == "daily_totals":
            # A field left out is unknown, not 0 (iOS leaves one out when its query failed): keep the stored one.
            day = {**held, **day}
        elif key == "screen_time" and "slots" not in day:
            # A day without slots is one this payload does not cover: keep the stored quarters.
            day = {**day, **{k: held[k] for k in ("slot_minutes", "slots") if k in held}}
        self.db.execute("INSERT OR REPLACE INTO days VALUES (?, ?, ?, ?, ?)",
                        (key, day["date"], origin.seq, json.dumps(day), origin.source))

    def _bucket(self, kind: str, bucket: dict) -> None:
        """A window that comes again replaces the stored one when it says complete, and adds to it otherwise."""
        key = (kind, bucket["bucket_start"])
        stored = self.db.execute("SELECT data FROM buckets WHERE type = ? AND start = ?", key).fetchone()
        if stored is not None and bucket.get("complete") is not True:
            bucket = combine(json.loads(stored[0]), bucket)
        self.db.execute("INSERT OR REPLACE INTO buckets VALUES (?, ?, ?)", (*key, json.dumps(bucket)))

    def _record(self, kind: str, record: dict, origin: Origin, fresh: set) -> None:
        uuid, seq = record["uuid"], origin.seq
        if self._deleted_later(kind, uuid, origin):
            return
        stored = self.db.execute("SELECT seq, data FROM records WHERE type = ? AND uuid = ?", (kind, uuid)).fetchone()
        if stored is not None and not newer(stored[0], seq):
            return
        if kind == "exercise" and stored is not None:
            # Left out is unknown, not gone: Android sends a session without them when it ran out of time.
            held = json.loads(stored[1])
            record = {**record, **{k: held[k] for k in ("kcal", "meters") if k in held and k not in record}}
        if kind == "sleep" and isinstance(record.get("stages"), list):
            stages = [s for s in record["stages"]
                      if not (isinstance(s, dict) and self._deleted_later("sleep", s.get("uuid"), origin))]
            if len(stages) < len(record["stages"]):
                record = {**record, "stages": stages}
        if kind in DERIVED and origin.source == "healthkit_ios":
            # iOS derives a night's or a period's uuid from its first sample, so the same one can come back
            # under a new uuid. A stored one from the same source that overlaps it is an older copy. Not one
            # from this payload: the app can split a night into two sessions that overlap.
            older = self._older_copies(kind, record, seq, fresh)
            if older is None:
                return
            for other in older:
                self.db.execute("DELETE FROM records WHERE type = ? AND uuid = ?", (kind, other))
        self.db.execute("INSERT OR REPLACE INTO records VALUES (?, ?, ?, ?, ?)",
                        (kind, uuid, seq, json.dumps(record), origin.source))
        fresh.add((kind, uuid))

    def _older_copies(self, kind: str, record: dict, seq: int | None, fresh: set) -> list[str] | None:
        """The uuids of stored records this one replaces, or None when a newer one already covers its time."""
        mine, found = span(kind, record), []
        for uuid, stored_seq, data in self.db.execute("SELECT uuid, seq, data FROM records WHERE type = ? AND uuid != ?",
                                                      (kind, record["uuid"])).fetchall():
            other = json.loads(data)
            theirs = span(kind, other)
            if (kind, uuid) not in fresh and mine and theirs and other.get("source") == record.get("source") \
                    and mine[0] <= theirs[1] and theirs[0] <= mine[1]:
                if not newer(stored_seq, seq):
                    return None
                found.append(uuid)
        return found

    def state(self) -> dict:
        """What is stored, in the shape of a case's state in vectors/payloads.json."""
        out: dict = {"records": {}, "days": {}, "buckets": {}}
        with self.lock:
            for part, columns in (("records", "type, uuid"), ("days", "key, date"), ("buckets", "type, start")):
                for kind, key, data in self.db.execute(f"SELECT {columns}, data FROM {part}"):
                    out[part].setdefault(kind, {})[key] = json.loads(data)
        return out

    def hrv(self) -> dict[str, list[dict]]:
        """Heart rate variability as one series per method, never mixed: Android's figure is RMSSD and the
        iPhone's SDNN. A record says which in method; one that does not is read by the source of its
        payload, and under unknown when that is another sender's."""
        out: dict[str, list[dict]] = {}
        with self.lock:
            for data, sender in self.db.execute("SELECT data, sender FROM records WHERE type = 'heart_rate_variability'"):
                record = json.loads(data)
                method = record.get("method")
                out.setdefault(method if isinstance(method, str) else HRV_METHOD.get(sender, "unknown"), []).append(record)
        return out


class Reader:
    """The request as http.server reads it, with a limit on every read and a deadline for the head and
    then for the body. A socket timeout alone limits one read, so a client that sends a byte every few
    seconds would keep its thread for good."""

    def __init__(self, connection: socket.socket) -> None:
        self.connection, self.buffer = connection, b""
        self.deadline = time.monotonic() + HEAD_SECONDS

    def _receive(self, size: int = 65536) -> bytes:
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError("the request took too long")
        self.connection.settimeout(min(READ_SECONDS, left))
        return self.connection.recv(size)

    def readline(self, limit: int) -> bytes:
        while b"\n" not in self.buffer and len(self.buffer) < limit:
            chunk = self._receive()
            if not chunk:
                break
            self.buffer += chunk
        end = min(self.buffer.find(b"\n") + 1 or len(self.buffer), limit)
        line, self.buffer = self.buffer[:end], self.buffer[end:]
        return line

    def body(self, length: int) -> bytes | None:
        """The body in chunks, as it arrives, so memory follows what was sent rather than what was declared.
        None when the client hangs up before the end."""
        self.deadline = time.monotonic() + BODY_SECONDS
        chunks, self.buffer = [self.buffer[:length]], self.buffer[length:]
        left = length - len(chunks[0])
        while left:
            chunk = self._receive(min(left, 65536))
            if not chunk:
                return None
            chunks.append(chunk)
            left -= len(chunk)
        return b"".join(chunks)

    def close(self) -> None:
        pass


class Handler(BaseHTTPRequestHandler):
    server: Receiver
    rfile: Reader

    def setup(self) -> None:
        super().setup()
        self.rfile.close()
        self.rfile = Reader(self.connection)

    def do_POST(self) -> None:
        try:
            length = int(self.headers["Content-Length"])
        except (TypeError, ValueError):
            return self._reply(411, {"error": "Content-Length required"})  # the apps always send it
        if length < 0:
            return self._reply(400, {"error": "bad Content-Length"})
        if length > MAX_BODY:
            return self._reply(413, {"error": "payload too large"})
        body = self.rfile.body(length)
        if body is None:
            return self._reply(400, {"error": "incomplete body"})
        # Over the bytes as they arrived, before parsing: parsed and written again they differ.
        if not signature_ok(self.server.secret, body, self.headers.get("X-Signature")):
            return self._reply(401, {"error": "invalid signature"})
        payload = parse(body)
        if not isinstance(payload, dict):
            return self._reply(400, {"error": "not a JSON object"})
        protocol = payload.get("protocol")  # absent or null means 1.x; another major is not ours to read
        if protocol is not None and not (isinstance(protocol, str) and protocol.split(".")[0] == "1"):
            return self._reply(400, {"error": "unsupported protocol version"})
        if payload.get("test") is not True:  # a test ping carries no data
            self.server.store.apply(payload, body)
        self._reply(200, {}, payload)

    def do_GET(self) -> None:
        self._reply(200, {"receiver": "life-dashboard-protocol python reference"})

    def do_other(self) -> None:
        self._reply(405, {"error": "use POST"})

    do_PUT = do_PATCH = do_DELETE = do_other

    def _reply(self, status: int, answer: dict, payload: dict | None = None) -> None:
        # No X-Signature on the answer: a wrong one would fail the app's check after pairing.
        data = json.dumps(answer).encode()
        self.connection.settimeout(READ_SECONDS)
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
        if self.server.log and self.command == "POST":
            # Counts only: the values are health data, and the request line can hold a token.
            source = (payload or {}).get("source")  # which sender, known or not
            counts = " ".join(f"{k}={len(v)}" for k, v in (payload or {}).items() if isinstance(v, list))
            label = source if isinstance(source, str) and re.fullmatch(r"[a-z][a-z0-9_.-]{1,63}", source) else "-"
            print(f"{status} {self.headers.get('Content-Length', '-')} bytes {label} {counts}".rstrip(), flush=True)

    def log_message(self, fmt: str, *args) -> None:
        pass  # keep request lines, and with them any token in a URL, out of the log


class Receiver(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = MAX_CONNECTIONS

    def __init__(self, address: tuple[str, int], secret: str, store: Store, log: bool = False) -> None:
        super().__init__(address, Handler)
        self.secret, self.store, self.log = secret, store, log
        self.slots = threading.BoundedSemaphore(MAX_CONNECTIONS)

    def process_request(self, request, client_address) -> None:
        if self.slots.acquire(blocking=False):  # at most MAX_CONNECTIONS threads
            return super().process_request(request, client_address)
        # Full. Waiting here for a thread would let a few slow clients keep everyone out, so say so
        # at once and go on accepting. The app tries a 503 again.
        with contextlib.suppress(OSError):
            request.settimeout(1)
            request.sendall(b"HTTP/1.1 503 Service Unavailable\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")
        self.shutdown_request(request)

    def process_request_thread(self, request, client_address) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def handle_error(self, request, client_address) -> None:
        if not isinstance(sys.exception(), OSError):  # a client that hangs up or stalls is not news
            super().handle_error(request, client_address)


def main() -> None:
    parser = argparse.ArgumentParser(description="Minimal Life Dashboard Protocol receiver")
    parser.add_argument("--secret", default=os.environ.get("LIFE_DASHBOARD_SECRET", ""),
                        help="the signing secret; defaults to $LIFE_DASHBOARD_SECRET")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--db", default="life-dashboard.db")
    parser.add_argument("--state", action="store_true",
                        help="print what the database holds as JSON, in the shape of a vector's state, and exit")
    args = parser.parse_args()
    if args.state:  # for vectors/check_receiver.py --state-command
        store = Store(args.db)
        methods = {record["uuid"]: method for method, series in store.hrv().items() for record in series}
        print(json.dumps({**store.state(), "hrv": methods}))
        return
    secret = args.secret.strip()
    if len(secret) < 16:
        parser.error("the secret must be at least 16 characters; make one with "
                     "python3 -c 'import secrets; print(secrets.token_urlsafe(32))'")
    os.umask(0o077)  # the database holds health data: readable by its owner only
    server = Receiver((args.host, args.port), secret, Store(args.db), log=True)
    print(f"Listening on http://{args.host}:{server.server_port}/, storing in {args.db}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()
