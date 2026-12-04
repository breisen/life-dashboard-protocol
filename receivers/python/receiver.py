#!/usr/bin/env python3
"""A minimal Life Dashboard Protocol receiver. Python 3.9 or newer, standard library only.

    python3 receiver.py --secret YOUR_SECRET [--host 0.0.0.0] [--port 8765] [--db life-dashboard.db]

It verifies X-Signature over the raw body, answers 401 when it does not match, answers a test
ping without storing anything, and keeps the rest in SQLite: records by type and uuid, days
(daily_totals, screen_time, activity_rings) by key and date, and deletions. sequence settles
what a late payload may change. One phone per receiver: sequence counts per install.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DAY_KEYS = ("daily_totals", "screen_time", "activity_rings")
MAX_BODY = 32 * 1024 * 1024  # a backfill payload can be several megabytes

SCHEMA = """
CREATE TABLE IF NOT EXISTS records (type TEXT, uuid TEXT, seq INTEGER, data TEXT, PRIMARY KEY (type, uuid));
CREATE TABLE IF NOT EXISTS days (key TEXT, date TEXT, seq INTEGER, data TEXT, PRIMARY KEY (key, date));
CREATE TABLE IF NOT EXISTS deleted (type TEXT, uuid TEXT, seq INTEGER, PRIMARY KEY (type, uuid));
"""
# Replace a stored row unless it came from a payload with a higher sequence. A payload without
# one (a very old iOS app) is not known to be older, so it counts as newer.
NEWER = " WHERE excluded.seq IS NULL OR {0}.seq IS NULL OR excluded.seq >= {0}.seq"


def signature_ok(secret: str, body: bytes, header: str | None) -> bool:
    """X-Signature is sha256= and the lowercase hex HMAC-SHA256 of the raw body, keyed with the secret's UTF-8."""
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), (header or "").encode("utf-8"))


class Store:
    def __init__(self, path: str) -> None:
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript(SCHEMA)
        self.lock = threading.Lock()

    def apply(self, payload: dict) -> None:
        seq = payload.get("sequence")
        seq = seq if isinstance(seq, int) and not isinstance(seq, bool) else None
        with self.lock, self.db:
            # Deletions first. A heart rate deletion names the record; its samples are <uuid>#<ms>.
            deletions = payload.get("deleted_records")
            for item in deletions if isinstance(deletions, list) else []:
                kind, uuid = (item.get("type"), item.get("uuid")) if isinstance(item, dict) else (None, None)
                if not isinstance(kind, str) or not isinstance(uuid, str):
                    continue
                self.db.execute("INSERT INTO deleted VALUES (?, ?, ?) ON CONFLICT (type, uuid) DO UPDATE "
                                "SET seq = excluded.seq" + NEWER.format("deleted"), (kind, uuid, seq))
                self.db.execute("DELETE FROM records WHERE type = ? AND (uuid = ? OR substr(uuid, 1, ?) = ?) "
                                "AND (seq IS NULL OR ? IS NULL OR seq <= ?)",
                                (kind, uuid, len(uuid) + 1, uuid + "#", seq, seq))
            for key, value in payload.items():
                if key == "deleted_records" or not isinstance(value, list):
                    continue
                for item in value:
                    if not isinstance(item, dict):
                        continue
                    if key in DAY_KEYS and isinstance(item.get("date"), str):
                        self.db.execute("INSERT INTO days VALUES (?, ?, ?, ?) ON CONFLICT (key, date) DO UPDATE "
                                        "SET seq = excluded.seq, data = excluded.data" + NEWER.format("days"),
                                        (key, item["date"], seq, json.dumps(item)))
                    elif isinstance(item.get("uuid"), str) and "bucket_start" not in item:
                        self._record(key, item, seq)

    def _record(self, kind: str, record: dict, seq: int | None) -> None:
        uuid = record["uuid"]
        # Deleted by a newer payload than this one: it stays deleted. A later payload restores it.
        if self.db.execute("SELECT 1 FROM deleted WHERE type = ? AND uuid IN (?, ?) AND seq > ?",
                           (kind, uuid, uuid.split("#", 1)[0], seq)).fetchone():
            return
        self.db.execute("INSERT INTO records VALUES (?, ?, ?, ?) ON CONFLICT (type, uuid) DO UPDATE "
                        "SET seq = excluded.seq, data = excluded.data" + NEWER.format("records"),
                        (kind, uuid, seq, json.dumps(record)))

    def state(self) -> dict:
        """What is stored, in the shape of a case's state in vectors/payloads.json."""
        out: dict = {"records": {}, "days": {}}
        with self.lock:
            for kind, uuid, data in self.db.execute("SELECT type, uuid, data FROM records"):
                out["records"].setdefault(kind, {})[uuid] = json.loads(data)
            for key, date, data in self.db.execute("SELECT key, date, data FROM days"):
                out["days"].setdefault(key, {})[date] = json.loads(data)
        return out


class Handler(BaseHTTPRequestHandler):
    server: Receiver

    def do_POST(self) -> None:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return self._reply(400, {"error": "bad Content-Length"})
        if length > MAX_BODY:
            return self._reply(413, {"error": "payload too large"})
        body = self.rfile.read(length)
        # Over the bytes as they arrived, before parsing: parsed and written again they differ.
        if not signature_ok(self.server.secret, body, self.headers.get("X-Signature")):
            return self._reply(401, {"error": "invalid signature"})
        try:
            payload = json.loads(body)
        except ValueError:
            payload = None
        if not isinstance(payload, dict):
            return self._reply(400, {"error": "not a JSON object"})
        if payload.get("test") is True:
            return self._reply(200, {"ok": True, "test": True})  # carries no data
        self.server.store.apply(payload)
        self._reply(200, {"ok": True})

    def do_GET(self) -> None:
        self._reply(200, {"ok": True, "receiver": "life-dashboard-protocol python reference"})

    def _reply(self, status: int, answer: dict) -> None:
        # No X-Signature on the answer: a wrong one would fail the app's check after pairing.
        data = json.dumps(answer).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt: str, *args) -> None:
        pass  # keep request lines, and with them any token in a URL, out of the log


class Receiver(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: tuple[str, int], secret: str, store: Store) -> None:
        super().__init__(address, Handler)
        self.secret, self.store = secret, store


def main() -> None:
    parser = argparse.ArgumentParser(description="Minimal Life Dashboard Protocol receiver")
    parser.add_argument("--secret", required=True, help="the signing secret, as set in the app or the pairing code")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--db", default="life-dashboard.db")
    args = parser.parse_args()
    server = Receiver((args.host, args.port), args.secret.strip(), Store(args.db))
    print(f"Listening on http://{args.host}:{server.server_port}/, storing in {args.db}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
