#!/usr/bin/env python3
"""Posts random payloads to both reference receivers and checks that they end up holding the same.

    python3 .github/scripts/fuzz_receivers.py [--runs 25] [--requests 120] [--seed 2026]

compare_receivers.py posts the vectors, which are written by hand. This one makes its own: per run
one phone history that nobody would write down. Sequences that go up, come late, and start again
at a low number; timestamps that follow the receiver's clock, lag an hour behind it or say 2096;
a receiver's clock that reads the same twice, steps back a little and is set back an hour; and in
the payloads deletions, days, records, nights, whole and partial buckets under a few uuids and
windows, so that most of them meet something that is stored. One body in twenty has a name twice
in one object, or only looks as if it had. Every request goes to both receivers with the same
X-Test-Clock, and after each run the statuses and what --state prints are compared.

The same seed makes the same requests. Standard library only. Needs python3 and node on the PATH.
Exit status 1 when the receivers differ.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import http.client
import json
import os
import random
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "vectors"))
from check_receiver import SECRET_ENV, differences, free_port, stop, wait_for  # noqa: E402
from compare_receivers import CLOCK_HEADER, RECEIVERS  # noqa: E402

SECRET = "q7Vx2LmN9pRt4KwZ8sYb3HcJ6fGd1EaU0oTiXnQyWvM"  # the test value of the vectors
START = datetime(2026, 11, 20, 8, 0, 0, tzinfo=timezone.utc)
NAME_TWICE = [',"source":"x"}', ',"\\u0073ource":"x"}', ',"x":{"a":1,"a":2}}', ',"x":{"\\u00e9":1,"\\u00E9":2}}',
              ',"x":[{"a":1},{"a":2}]}', ',"x":{"a":{"a":1},"b":"\\",\\"a\\":1"}}']  # the last two only look like it


def stamp(moment: datetime, digits: int) -> str:
    """A time in UTC with Z and a fraction of that many digits."""
    return moment.strftime("%Y-%m-%dT%H:%M:%S") + ("." + f"{moment.microsecond:06d}000"[:digits] if digits else "") + "Z"


def payload(rng: random.Random, sequence: object, built: datetime) -> dict:
    """One payload with some of everything a receiver stores, under names that come back."""
    out: dict = {"timestamp": stamp(built, rng.choice([0, 3, 3, 6, 9])), "app_version": "1.36.0",
                 "source": rng.choice(["health_connect", "health_connect", "healthkit_ios", "com.example.app"])}
    if rng.random() < 0.03:
        out["timestamp"] = rng.choice(["2026-11-20 08:00:00Z", "no time", 7, None])
    if rng.random() > 0.06:
        out["sequence"] = sequence if rng.random() > 0.03 else rng.choice([-1, 1.5, "7", 2 ** 53])
    if rng.random() < 0.25:
        out["deleted_records"] = [{"type": rng.choice(["steps", "nutrition", "sleep", "heart_rate"]),
                                   "uuid": rng.choice(["u1", "u2", "u3", "hr1", "st1", "st2"])} for _ in range(rng.randint(1, 2))]
    if rng.random() < 0.6:
        out["daily_totals"] = [{"date": f"2026-11-{rng.randint(19, 21)}", "steps": rng.randint(0, 9999),
                                **({"floors_climbed": float(rng.randint(0, 9))} if rng.random() < 0.5 else {})}]
    if rng.random() < 0.5:
        out["steps"] = [{"uuid": rng.choice(["u1", "u2", "u3"]), "count": rng.randint(1, 999)} for _ in range(rng.randint(1, 2))]
    if rng.random() < 0.3:
        out["nutrition"] = [{"uuid": rng.choice(["u1", "u2"]), "calories": float(rng.randint(1, 900))}]
    if rng.random() < 0.2:
        out["heart_rate"] = [{"uuid": f"hr1#{rng.randint(1, 3)}", "bpm": rng.randint(50, 150)}]
    if rng.random() < 0.2:
        out["exercise"] = [{"uuid": "e1", "type": "running", **({"kcal": float(rng.randint(1, 500))} if rng.random() < 0.5 else {})}]
    if rng.random() < 0.25:
        end = START + timedelta(hours=rng.randint(-10, 2))
        stage = {"stage": "light", "uuid": rng.choice(["st1", "st2", "st3"]), "start_time": stamp(end - timedelta(hours=1), 0),
                 "end_time": stamp(end, 0)}
        out["sleep"] = [{"uuid": rng.choice(["n1", "n2", "n3"]), "session_end_time": stamp(end, 0),
                         "duration_seconds": rng.choice([3600, 7200, 30000]), "source": rng.choice(["Watch", "Phone"]), "stages": [stage]}]
    if rng.random() < 0.35:
        hour = rng.randint(6, 8)
        bucket = {"bucket_start": f"2026-11-20T{hour:02d}:00:00Z", "bucket_end": f"2026-11-20T{hour + 1:02d}:00:00Z",
                  "sample_count": rng.randint(1, 9), "total": float(rng.randint(1, 999)), "sources": [rng.choice(["a", "b"])],
                  **({"complete": True} if rng.random() < 0.5 else {})}
        out["steps"] = out.get("steps", []) + [bucket]
    if rng.random() < 0.15:
        out["heart_rate_variability"] = [{"bucket_start": "2026-11-20T03:00:00Z", "sample_count": rng.randint(1, 4),
                                          "avg": rng.random() * 80, "min": 20.0, "max": 90.0}]
    return out


def history(rng: random.Random, count: int) -> list[tuple[bytes, str]]:
    """The bodies of one run with the receiver's clock at each: what one address gets over some days."""
    requests, sequence, clock = [], rng.randint(1, 50), START
    for _ in range(count):
        if rng.random() < 0.9:  # the receiver's clock: on, the same reading again, a little back, set back
            pace = rng.choice([1, 5, 60, 900, 3600])
            clock += timedelta(seconds=rng.choice([0, 0, 0.0004, 1, pace, pace, pace, -0.3, -5, -4000]))
        # The phone's clock: the receiver's, a little off, an hour behind, or seventy years ahead.
        phone = clock + timedelta(seconds=rng.choice([0, 0, 0, -1, -2, 3, 500, 700, -3600, -3600, 86400 * 365 * 70]))
        kind = rng.random()
        if kind < 0.07:  # a new install
            sequence, number, built = rng.randint(1, 3), None, phone
        elif kind < 0.2:  # a late payload, built some time before
            number, built = max(0, sequence - rng.randint(1, 6)), phone - timedelta(seconds=rng.choice([0, 0, 30, 600, 7200]))
        else:
            sequence, number, built = sequence + rng.randint(0, 2), None, phone
        body = json.dumps(payload(rng, sequence if number is None else number, built), separators=(",", ":"))
        if rng.random() < 0.05:
            body = body[:-1] + rng.choice(NAME_TWICE)
        requests.append((body.encode("utf-8"), stamp(clock, 6)))
    return requests


def post(port: int, body: bytes, clock: str) -> int | str:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    signature = "sha256=" + hmac.new(SECRET.encode("utf-8"), body, hashlib.sha256).hexdigest()
    try:
        connection.request("POST", "/", body=body, headers={"Content-Type": "application/json", "X-Signature": signature,
                                                            CLOCK_HEADER: clock})
        return connection.getresponse().status
    except (OSError, http.client.HTTPException) as error:
        return f"no response ({type(error).__name__})"
    finally:
        connection.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Random payloads to both reference receivers, which have to hold the same afterwards.")
    parser.add_argument("--runs", type=int, default=25, help="how many histories, each to two fresh receivers (default 25)")
    parser.add_argument("--requests", type=int, default=120, help="requests per history (default 120)")
    parser.add_argument("--seed", type=int, default=2026, help="the same seed makes the same requests (default 2026)")
    args = parser.parse_args()
    env = {**os.environ, SECRET_ENV: SECRET}
    posted, refused, held, differing = 0, 0, 0, []
    for run in range(args.runs):
        requests = history(random.Random(args.seed + run), args.requests)
        statuses: dict[str, list] = {}
        states: dict[str, dict] = {}
        with tempfile.TemporaryDirectory() as folder:
            for name, (command, option, file) in RECEIVERS.items():
                port, store = free_port(), [option, str(Path(folder) / file)]
                process = subprocess.Popen([*command, "--host", "127.0.0.1", "--port", str(port), "--test-clock", *store], env=env,
                                           stdout=subprocess.DEVNULL, start_new_session=os.name == "posix")
                try:
                    wait_for(f"http://127.0.0.1:{port}/", 30, process)
                    statuses[name] = [post(port, body, clock) for body, clock in requests]
                    states[name] = json.loads(subprocess.run([*command, *store, "--state"], env=env, capture_output=True, check=True).stdout)
                finally:
                    stop(process)
        found = [f"request {index}: python {a}, typescript {b}" for index, (a, b) in enumerate(zip(statuses["python"], statuses["typescript"]))
                 if a != b or not isinstance(a, int)]
        found += differences(states["python"], states["typescript"], "state")
        differing += [f"seed {args.seed + run}, {line}" for line in found]
        posted += len(requests)
        refused += sum(status == 400 for status in statuses["python"])
        held += sum(len(rows) for part in ("records", "days", "buckets") for rows in states["python"].get(part, {}).values())
    print(f"{posted} random requests in {args.runs} histories to both reference receivers, {len(differing)} differences. "
          f"{refused} were refused with 400, and the receivers held {held} records, days and buckets at the ends.")
    for line in differing[:40]:
        print(f"  {line[:240]}")
    return 1 if differing else 0


if __name__ == "__main__":
    sys.exit(main())
