#!/usr/bin/env python3
"""Posts the same requests to both reference receivers and checks that they end up holding the same.

    python3 .github/scripts/compare_receivers.py

Two receivers that each pass the vectors can still differ on a body the vectors do not have. So
this starts the Python and the TypeScript receiver, posts every body of vectors/malformed.json and
then every request of vectors/payloads.json signed with the same secret to both, in one run, and
compares every status and, at the end, what --state prints. Numbers may differ in the last digits
and in how they are written: 1.0 and 1 are the same number.

What a receiver holds depends on its clock when a request arrives (R41), so both are started with
--test-clock and get the same clock with every request: the one the vector gives, and for a body
of malformed.json, which has none, one that goes up a second with every request.

Standard library only. Needs python3 and node on the PATH. Exit status 1 when they differ.
"""

from __future__ import annotations

import base64
import http.client
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "vectors"))
from check_receiver import SECRET_ENV, differences, free_port, stop, wait_for  # noqa: E402

CLOCK_HEADER = "X-Test-Clock"
FIRST_CLOCK = datetime(2026, 12, 1, tzinfo=timezone.utc)  # after every timestamp the apps would write in the vectors

RECEIVERS = {
    "python": ([sys.executable, str(ROOT / "receivers/python/receiver.py")], "--db", "receiver.db"),
    "typescript": (["node", str(ROOT / "receivers/typescript/receiver.ts")], "--store", "store.json"),
}


def post(port: int, body: bytes, signature: str | None, clock: str) -> int | str:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    headers = {"Content-Type": "application/json", CLOCK_HEADER: clock}
    if signature is not None:
        headers["X-Signature"] = signature
    try:
        connection.request("POST", "/", body=body, headers=headers)
        return connection.getresponse().status
    except (OSError, http.client.HTTPException) as error:
        return f"no response ({type(error).__name__})"
    finally:
        connection.close()


def main() -> int:
    malformed = json.loads((ROOT / "vectors/malformed.json").read_text(encoding="utf-8"))
    vectors = json.loads((ROOT / "vectors/payloads.json").read_text(encoding="utf-8"))
    secret = malformed["secret"]
    requests = [(f"malformed.json {index}: {request['about']}", request) for index, request in enumerate(malformed["requests"])]
    requests += [(f"payloads.json {case['name']} request {index}", request) for case in vectors["cases"]
                 if case["secret"] == secret for index, request in enumerate(case["requests"])]
    clocks = [request.get("clock") or (FIRST_CLOCK + timedelta(seconds=index)).strftime("%Y-%m-%dT%H:%M:%SZ")
              for index, (_, request) in enumerate(requests)]
    env = {**os.environ, SECRET_ENV: secret}
    statuses: dict[str, list] = {}
    states: dict[str, dict] = {}
    with tempfile.TemporaryDirectory() as folder:
        for name, (command, option, file) in RECEIVERS.items():
            port, store = free_port(), [option, str(Path(folder) / file)]
            process = subprocess.Popen([*command, "--host", "127.0.0.1", "--port", str(port), "--test-clock", *store], env=env,
                                       stdout=subprocess.DEVNULL, start_new_session=os.name == "posix")
            try:
                wait_for(f"http://127.0.0.1:{port}/", 30, process)
                statuses[name] = [post(port, base64.b64decode(request["body_base64"]) if "body_base64" in request
                                       else request["body"].encode("utf-8"), request["signature"], clock)
                                  for (_, request), clock in zip(requests, clocks)]
                states[name] = json.loads(subprocess.run([*command, *store, "--state"], env=env, capture_output=True, check=True).stdout)
            finally:
                stop(process)
    differing = [f"{about}: python {a}, typescript {b}" for (about, _), a, b in zip(requests, statuses["python"], statuses["typescript"])
                 if a != b or not isinstance(a, int)]
    differing += differences(states["python"], states["typescript"], "state")
    held = {part: sum(len(rows) for rows in states["python"].get(part, {}).values()) for part in ("records", "days", "buckets")}
    print(f"{len(requests)} requests to both reference receivers, {len(differing)} differences. They hold {held['records']} "
          f"records, {held['days']} days and {held['buckets']} buckets.")
    for line in differing[:40]:
        print(f"  {line[:240]}")
    return 1 if differing else 0


if __name__ == "__main__":
    sys.exit(main())
