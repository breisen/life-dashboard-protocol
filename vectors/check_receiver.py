#!/usr/bin/env python3
"""Posts the payload vectors to a receiver over HTTP and checks what a response shows.

    python3 vectors/check_receiver.py http://127.0.0.1:8765/ --secret "$SECRET"
    python3 vectors/check_receiver.py --start "node receiver.ts --port {port}"
    python3 vectors/check_receiver.py --list --level may

Every request of a case is posted with its exact bytes and headers. Checked: the status of each
request (any 2xx where the case says 200, else exactly 401 or 400), and that no response carries
what the app would take for a signed answer (R12). Not checked: what the receiver stores, because
HTTP does not show it. Compare that with each case's "state" in the receiver's own tests, see
vectors/README.md.

With a URL, the receiver runs already, with the secret given by --secret or LIFE_DASHBOARD_SECRET,
and the cases signed with another secret are skipped. With --start, this script starts the
receiver itself once for every secret the cases use, with LIFE_DASHBOARD_SECRET set to it and
{port} in the command replaced by a free port, so every case runs.

Standard library only, Python 3.11 or newer. Exit status: 0 when every case run passes, 1 when
one fails, 2 when the receiver cannot be reached or started, or an option is wrong.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

LEVELS = ["must", "should", "may"]
LEVEL_NAMES = {"must": "MUST", "should": "MUST and SHOULD", "may": "MUST, SHOULD and MAY"}
TIMEOUT = 10  # seconds: the apps give up after 10 without progress
SECRET_ENV = "LIFE_DASHBOARD_SECRET"


class SetupError(Exception):
    """The receiver could not be started or reached. Exit status 2."""


def post(url: str, body: bytes, headers: dict[str, str]) -> tuple[int, dict[str, str], bytes]:
    """One POST without following redirects: a 3xx is the answer, as it is to the app."""
    parts = urlsplit(url)
    connection_class = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
    connection = connection_class(parts.hostname or "", parts.port, timeout=TIMEOUT)
    path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    try:
        connection.request("POST", path, body=body, headers={**headers, "Content-Length": str(len(body))})
        response = connection.getresponse()
        return response.status, {k.lower(): v for k, v in response.getheaders()}, response.read(1 << 20)
    finally:
        connection.close()


def content_type(body: str) -> str:
    """What the app that wrote this body sends: iOS without a charset, Android with one."""
    try:
        payload = json.loads(body)
    except ValueError:
        payload = None
    if isinstance(payload, dict) and payload.get("source") == "healthkit_ios":
        return "application/json"
    return "application/json; charset=utf-8"


def signed_answer_marks(headers: dict[str, str], body: bytes) -> list[str]:
    """What R12 keeps out of the response of a receiver without the signed answer."""
    marks = ["an X-Signature header"] if "x-signature" in headers else []
    try:
        answer = json.loads(body)
    except ValueError:
        answer = None
    if isinstance(answer, dict):
        if "life_dashboard_signed" in answer:
            marks.append("a life_dashboard_signed key")
        if isinstance(answer.get("life_dashboard"), dict) and "signed_body" in answer["life_dashboard"]:
            marks.append("a life_dashboard object with signed_body")
    return marks


def status_matches(expected: int, status: int) -> bool:
    return 200 <= status < 300 if expected == 200 else status == expected


def run_case(url: str, case: dict, extra: dict[str, str], signed_answer: bool) -> tuple[list[str], list[str]]:
    """The statuses seen and the problems found. Raises SetupError when the receiver does not answer."""
    statuses, problems = [], []
    total = len(case["requests"])
    for number, request in enumerate(case["requests"], 1):
        headers = {"Content-Type": content_type(request["body"]), **extra}
        if request["signature"] is not None:
            headers["X-Signature"] = request["signature"]
        try:
            status, response_headers, answer = post(url, request["body"].encode("utf-8"), headers)
        except (OSError, http.client.HTTPException) as error:
            raise SetupError(f"request {number} of {case['name']}: no response ({type(error).__name__}: {error})")
        statuses.append(str(status))
        expected = request["expect"]["status"]
        if not status_matches(expected, status):
            wanted = "a 2xx" if expected == 200 else str(expected)
            problems.append(f"request {number} of {total}: expected {wanted}, got {status}")
        if not signed_answer:
            for mark in signed_answer_marks(response_headers, answer):
                problems.append(f"request {number} of {total}: the response has {mark} (R12)")
    return statuses, problems


def wait_for(url: str, seconds: float, process: subprocess.Popen | None = None) -> None:
    """Until the receiver accepts a connection: no request is made, so nothing is stored."""
    parts = urlsplit(url)
    address = (parts.hostname or "", parts.port or (443 if parts.scheme == "https" else 80))
    deadline = time.monotonic() + seconds
    while True:
        if process is not None and process.poll() is not None:
            raise SetupError(f"the receiver exited with status {process.returncode} before it listened")
        try:
            socket.create_connection(address, timeout=1).close()
            return
        except OSError as error:
            if time.monotonic() >= deadline:
                raise SetupError(f"nothing listens on {address[0]}:{address[1]} ({error})")
        time.sleep(0.2)


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def stop(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    if os.name == "posix":
        os.killpg(process.pid, signal.SIGTERM)  # the shell and the receiver it started
    else:
        process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def print_log(log) -> None:
    log.seek(0)
    lines = log.read().decode("utf-8", "replace").splitlines()
    if lines:
        print("  The receiver's last output:")
        for line in lines[-20:]:
            print(f"  | {line}")


def plural(count: int, word: str) -> str:
    return f"{count} {word}" + ("" if count == 1 else "s")


def describe_state(state: dict) -> str:
    records = sum(len(by_uuid) for by_uuid in state.get("records", {}).values())
    days = sum(len(by_date) for by_date in state.get("days", {}).values())
    return f"{plural(records, 'record')}, {plural(days, 'day')}" if records or days else "empty"


def list_cases(cases: list[dict], secrets: list[str]) -> None:
    width = max(len(case["name"]) for case in cases)
    print(f"{'level':<7}{'case':<{width + 2}}{'secret':<8}{'statuses':<22}state after the last request (not checked here)")
    for case in cases:
        statuses = " ".join(str(request["expect"]["status"]) for request in case["requests"])
        letter = chr(ord("A") + secrets.index(case["secret"]))
        print(f"{case['level']:<7}{case['name']:<{width + 2}}{letter:<8}{statuses:<22}{describe_state(case['state'])}")
    print()
    for index, secret in enumerate(secrets):
        count = sum(case["secret"] == secret for case in cases)
        if count:
            print(f"Secret {chr(ord('A') + index)}, {plural(count, 'case')}: {secret}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Post the Life Dashboard Protocol payload vectors to a receiver and check the statuses.",
        epilog="What a receiver stores is not visible over HTTP and is not checked: see vectors/README.md.",
    )
    parser.add_argument("url", nargs="?", help="the receiver's address, such as http://127.0.0.1:8765/. "
                        "With --start it may contain {port}, and defaults to http://127.0.0.1:{port}/")
    parser.add_argument("--secret", default=os.environ.get(SECRET_ENV),
                        help=f"the secret the running receiver has; defaults to ${SECRET_ENV}. "
                        "Cases signed with another secret are skipped")
    parser.add_argument("--start", metavar="COMMAND",
                        help=f"start the receiver with this shell command once per secret, with ${SECRET_ENV} "
                        "set to it and {port} replaced by a free port, and stop it afterwards")
    parser.add_argument("--level", type=str.lower, choices=LEVELS, default="must",
                        help="run the cases up to this level: must (default), should adds the SHOULD cases, may all")
    parser.add_argument("--case", action="append", metavar="NAME", help="run only this case; can be repeated")
    parser.add_argument("--header", action="append", default=[], metavar="'NAME: VALUE'",
                        help="send this header with every request too, such as an Authorization header; can be repeated")
    parser.add_argument("--signed-answer", action="store_true",
                        help="the receiver implements the optional signed answer: skip the R12 check")
    parser.add_argument("--wait", type=float, metavar="SECONDS",
                        help="wait this long for the receiver to accept connections (default 0, with --start 30)")
    parser.add_argument("--vectors", type=Path, default=Path(__file__).resolve().parent / "payloads.json",
                        help="payloads.json; defaults to the one next to this script")
    parser.add_argument("--list", action="store_true", help="list the cases these options select and exit")
    args = parser.parse_args(argv)

    vectors = json.loads(args.vectors.read_text(encoding="utf-8"))
    levels = LEVELS[: LEVELS.index(args.level) + 1]
    names = {case["name"] for case in vectors["cases"]}
    for name in args.case or []:
        if name not in names:
            parser.error(f"no case {name!r}; --list --level may shows them all")
    cases = [case for case in vectors["cases"]
             if case["level"] in levels and (not args.case or case["name"] in args.case)]
    secrets = list(dict.fromkeys(case["secret"] for case in vectors["cases"]))
    left_out = 0 if args.case else sum(case["level"] not in levels for case in vectors["cases"])
    if not cases:
        parser.error("these options select no case")

    if args.list:
        list_cases(cases, secrets)
        if left_out:
            print(f"{plural(left_out, 'more case')} left out by --level {args.level}: --level may lists them all")
        return 0

    extra: dict[str, str] = {}
    for header in args.header:
        name, colon, value = header.partition(":")
        if not colon or not name.strip():
            parser.error(f"--header {header!r} is not 'Name: value'")
        extra[name.strip()] = value.strip()

    if args.start:
        url_template = args.url or "http://127.0.0.1:{port}/"
        wait = 30.0 if args.wait is None else args.wait
        runs = [(secret, [case for case in cases if case["secret"] == secret]) for secret in secrets]
        runs = [(secret, selected) for secret, selected in runs if selected]
        skipped: list[dict] = []
    else:
        if not args.url:
            parser.error("give the receiver's URL, or --start to start it here")
        if not args.secret:
            parser.error(f"give the secret the receiver was started with, by --secret or ${SECRET_ENV}; "
                         "--list shows the secrets the cases use")
        if urlsplit(args.url).scheme not in ("http", "https"):
            parser.error(f"{args.url} is not an http:// or https:// URL")
        url_template, wait = args.url, args.wait or 0.0
        runs = [(args.secret, [case for case in cases if case["secret"] == args.secret])]
        skipped = [case for case in cases if case["secret"] != args.secret]
        if not runs[0][1]:
            parser.error("no selected case is signed with that secret: start the receiver with a secret "
                         "the cases use, --list shows them")

    print(f"Life Dashboard Protocol {vectors['spec']}, payload vectors version {vectors['version']}, "
          f"{LEVEL_NAMES[args.level]} cases")
    width = max(len(case["name"]) for case in cases)
    passed, failed, status_only = 0, 0, 0
    try:
        for secret, selected in runs:
            process, log = None, None
            if args.start:
                port = free_port()
                url = url_template.replace("{port}", str(port))
                log = tempfile.TemporaryFile()
                process = subprocess.Popen(args.start.replace("{port}", str(port)), shell=True,
                                           env={**os.environ, SECRET_ENV: secret}, stdout=log,
                                           stderr=subprocess.STDOUT, start_new_session=os.name == "posix")
                print(f"\nStarted the receiver at {url} with secret {chr(ord('A') + secrets.index(secret))} "
                      f"({plural(len(selected), 'case')})")
            else:
                url = url_template
                print(f"\nReceiver at {url}")
            try:
                if wait or process is not None:
                    wait_for(url, wait, process)
                for case in selected:
                    statuses, problems = run_case(url, case, extra, args.signed_answer)
                    if not any(request["expect"]["status"] != 200 for request in case["requests"]):
                        status_only += 1
                    if problems:
                        failed += 1
                        print(f"FAIL  {case['level']:<7}{case['name']:<{width + 2}}{problems[0]}")
                        for problem in problems[1:]:
                            print(f"      {'':<7}{'':<{width + 2}}{problem}")
                    else:
                        passed += 1
                        print(f"ok    {case['level']:<7}{case['name']:<{width + 2}}{' '.join(statuses)}")
            except SetupError:
                if log is not None:
                    print_log(log)
                raise
            finally:
                if process is not None:
                    stop(process)
                if log is not None:
                    log.close()
    except SetupError as error:
        print(f"\nStopped: {error}")
        return 2

    for case in skipped:
        print(f"skip  {case['level']:<7}{case['name']:<{width + 2}}signed with secret "
              f"{chr(ord('A') + secrets.index(case['secret']))}, not the receiver's")
    print(f"\n{passed} passed, {failed} failed, {len(skipped)} skipped"
          + (f", {left_out} left out by --level {args.level}" if left_out else ""))
    if skipped:
        print("A skipped case needs a receiver started with its own secret (--list shows them): "
              "run again against one with --secret, or use --start to run every case.")
    print("Checked: the status of every request" + (", not R12 (--signed-answer)." if args.signed_answer
                                                     else ", and no signed-answer marks in a response (R12)."))
    print("Not checked: what the receiver stores, which HTTP does not show."
          + (f" {status_only} of the {passed + failed} cases run expect only 2xx: a receiver that accepts the "
             "bodies passes them here, while the case is about what it stores, such as duplicates, deletions, "
             "tombstones, late payloads, merged days or a test ping that stores nothing." if status_only else "")
          + " Compare each case's state in your own tests, see vectors/README.md.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
