#!/usr/bin/env python3
"""Checks one captured request of a sender against the Life Dashboard Protocol.

    python3 vectors/check_sender.py --body body.json --signature "sha256=..." --secret "$SECRET"
    python3 vectors/check_sender.py --request captured.json --secret "$SECRET"
    python3 vectors/check_sender.py --vectors            # the checker against vectors/senders.json

Capture a request your sender made, the body exactly as it went over the wire and the value of its
X-Signature header, and this script says what a receiver would trip over: a signature that is not
over those bytes, a byte order mark, bytes that are not UTF-8, a body that is not one JSON object,
a string that is not valid Unicode, a number that fits no double, nesting deeper than 32 levels,
a name twice in one object, missing top-level fields, a source that is not an identifier or does not fit the payload, times
that are not in the one form of a time in UTC with Z, a record without uuid or a uuid twice, a
sequence that is missing or not a whole number from 0 to 2^53 - 1, a test ping with records, a
protocol that is not 1.x, and from a sender with a source of its own: heart rate variability
without method and an exercise type that is not a canonical name. Each check names the rule it
rests on in spec/README.md, S1 to S20.

--request takes a JSON file with "body" (the body as a string) or "body_base64" (its bytes), and
optionally "signature", "content_type", "url" and "secret". --content-type and --url add two
checks: the Content-Type header, and plain http.

A check ends in ok, fail, warn or skip. fail is a MUST of the specification that this request
breaks. warn is something to look at: a SHOULD, or a MUST that one request cannot settle.

With the jsonschema package installed, the body is also validated against
schema/payload.schema.json (or --schema). Without it that check is skipped, and so is nothing else.

One request cannot show everything: that a uuid stays the same when a record is sent again, that
sequence only goes up, what the sender does with a response status. Those stay to be tested in the
sender's own tests.

Standard library only, Python 3.11 or newer. Exit status: 0 when no check fails, 1 when one does,
2 when an option is wrong or a file cannot be read.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import ipaddress
import json
import math
import os
import re
import sys
from datetime import date
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
SECRET_ENV = "LIFE_DASHBOARD_SECRET"
BOM = b"\xef\xbb\xbf"
APP_SOURCES = ("health_connect", "healthkit_ios")  # the Life Dashboard apps
HRV_METHODS = ("rmssd", "sdnn")
SOURCE = re.compile(r"[a-z][a-z0-9_.-]{1,63}")
MAX_SEQUENCE = 2 ** 53 - 1
MAX_DEPTH = 32  # what a sender nests at most (S18); a receiver reads 64
# The one form of a time (payload.md, Times): a subset of RFC 3339. The year and the day are checked next to it.
TIME = re.compile(r"([0-9]{4})-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])T([01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]"
                  r"(\.[0-9]{1,9})?(Z|[+-]([01][0-9]|2[0-3]):[0-5][0-9])")
# The canonical names of exercise-types.md, the one table a sender with a source of its own picks a type from (S19).
EXERCISE_TYPES = frozenset("""
    archery badminton barre baseball basketball biking biking_stationary boot_camp bowling boxing calisthenics
    cardio_dance cooldown core_training cricket cross_country_skiing cross_training curling
    dance_inspired_training dancing downhill_skiing elliptical equestrian_sports exercise_class fencing fishing
    fitness_gaming football_american football_australian frisbee_disc functional_strength_training golf
    guided_breathing gymnastics hand_cycling handball high_intensity_interval_training hiking hockey hunting
    ice_hockey ice_skating jump_rope kickboxing lacrosse martial_arts mind_and_body mixed_cardio
    mixed_metabolic_cardio_training other_workout paddling paragliding pickleball pilates play
    preparation_and_recovery racquetball rock_climbing roller_hockey rowing rowing_machine rugby running
    running_treadmill sailing scuba_diving skating skiing snow_sports snowboarding snowshoeing soccer
    social_dance softball squash stair_climbing stair_climbing_machine step_training strength_training
    stretching surfing swim_bike_run swimming swimming_open_water swimming_pool table_tennis tai_chi tennis
    track_and_field traditional_strength_training transition volleyball walking water_fitness water_polo
    water_sports weightlifting wheelchair wheelchair_run_pace wheelchair_walk_pace wrestling yoga
""".split())
# The keys that hold a time, wherever they are in a payload.
TIME_KEYS = {"timestamp", "time", "start_time", "end_time", "session_end_time", "bucket_start", "bucket_end",
             "window_start", "window_end", "last_used"}
# Top-level arrays that are not records: days, deletions, and names of types.
NOT_RECORDS = {"daily_totals", "activity_rings", "screen_time", "deleted_records", "deletions_unavailable"}
# What gives a payload something to act on. A body with a writeback block and none of these is a heartbeat.
ACTED_ON = {"deleted_records", "deletions_unavailable", "records_outside_window"}
# Not walked for times: free-form, or the business of the signed answer.
OPAQUE = {"_diagnostics", "writeback", "metadata"}
LARGE = 10 * 1024 * 1024  # what a receiver should at least accept
# A private address: private, loopback, link-local and unique-local ranges, and .local names.
PRIVATE = [ipaddress.ip_network(net) for net in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8", "169.254.0.0/16", "::1/128", "fe80::/10", "fc00::/7")]


class Result(NamedTuple):
    check: str  # the name of the check, as in the "failed" list of a sender vector
    rule: str  # where the specification says so
    status: str  # ok, fail, warn or skip
    detail: str


def some(problems: list[str], limit: int = 5) -> str:
    more = len(problems) - limit
    return "; ".join(problems[:limit]) + (f"; and {more} more" if more > 0 else "")


def check_signature(body: bytes, signature: str | None, secret: str | None) -> Result:
    rule = "S2"
    if secret is None:
        return Result("signature", rule, "skip", "no secret given, so the signature is not checked")
    if signature is None:
        return Result("signature", rule, "fail", "no X-Signature, though the address has a secret")
    if not re.fullmatch(r"sha256=[0-9a-f]{64}", signature):
        return Result("signature", rule, "fail", "X-Signature is not sha256= and 64 lowercase hex characters")

    def keyed(key: bytes, message: bytes) -> str:
        return "sha256=" + hmac.new(key, message, hashlib.sha256).hexdigest()

    key = secret.encode("utf-8")
    if hmac.compare_digest(keyed(key, body), signature):
        return Result("signature", rule, "ok", "HMAC-SHA256 over the body's bytes, keyed with the secret's UTF-8")
    hint = "it is not the HMAC-SHA256 of these bytes under this secret: sign the bytes that are sent, after serialising"
    if body.rstrip(b"\r\n") != body and keyed(key, body.rstrip(b"\r\n")) == signature:
        hint = "it matches the body without its last line break: the capture has one the request did not, or the other way round"
    elif re.fullmatch(r"(?:[0-9a-fA-F]{2})+", secret) and keyed(bytes.fromhex(secret), body) == signature:
        hint = "the secret was hex-decoded before use: the key is the secret as text, in UTF-8"
    return Result("signature", rule, "fail", hint)


def depth(text: str) -> int:
    """How many arrays and objects lie inside each other in a JSON text. A bracket in a string is text."""
    level, deepest, in_string, escaped = 0, 0, False, False
    for character in text:
        if in_string:
            in_string, escaped = escaped or character != '"', not escaped and character == "\\"
        elif character == '"':
            in_string = True
        elif character in "[{":
            level += 1
            deepest = max(deepest, level)
        elif character in "]}":
            level -= 1
    return deepest


def parse(text: str) -> tuple[object, list[str]]:
    """Strict JSON (RFC 8259) as the protocol reads it (S1, S10), and the names that occur twice in one object."""
    twice: list[str] = []

    def pairs(items: list[tuple[str, object]]) -> dict:
        names = [name for name, _ in items]
        twice.extend(sorted({name for name in names if names.count(name) > 1}))
        return dict(items)

    def not_json(word: str) -> None:
        raise ValueError(f"{word} is not JSON")

    def finite(number: str) -> float:
        if not math.isfinite(float(number)):
            raise ValueError(f"the number {number[:24]}{'...' if len(number) > 24 else ''} fits no finite double")
        return float(number)

    def whole(number: str) -> int:
        if len(number) > 300:  # past what a double holds, and past what int() reads without being asked
            finite("1e" + str(len(number)))
        return int(number)

    payload = json.loads(text, object_pairs_hook=pairs, parse_constant=not_json, parse_float=finite, parse_int=whole)
    try:
        json.dumps(payload, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError as error:
        raise ValueError(f"a string holds half a surrogate pair, \\u{ord(error.object[error.start]):04x}, which is "
                         "not valid Unicode") from None
    return payload, twice


def is_heartbeat(payload: dict) -> bool:
    """A writeback block and nothing to act on: no arrays of records or days, no deletions."""
    acted_on = any(isinstance(value, list) for value in payload.values()) or ACTED_ON & set(payload)
    return isinstance(payload.get("writeback"), dict) and not acted_on and payload.get("test") is not True


def is_time(text: object, utc: bool) -> bool:
    """Whether a value is a time in the one form of payload.md, Times, and with utc: written with Z."""
    match = TIME.fullmatch(text) if isinstance(text, str) else None
    if not match or match[1] == "0000" or (utc and match[6] != "Z"):
        return False
    try:
        date(int(match[1]), int(match[2]), int(match[3]))
    except ValueError:  # a day that month does not have
        return False
    return True


def time_problems(value: object, path: str = "", in_slots: bool = False) -> list[str]:
    """Every time is an instant in UTC with Z, except slots[].start, which carries the phone's offset."""
    problems: list[str] = []
    if isinstance(value, list):
        for index, item in enumerate(value):
            problems += time_problems(item, f"{path}[{index}]", in_slots)
    elif isinstance(value, dict):
        for key, item in value.items():
            where = f"{path}.{key}" if path else key
            if key in OPAQUE:
                continue
            if key in TIME_KEYS or (key == "start" and in_slots):
                if not is_time(item, utc=key != "start"):
                    wanted = "a time with Z or an offset" if key == "start" else "a time in UTC with Z"
                    problems.append(f"{where} is {json.dumps(item)}, not {wanted} in the form of payload.md, Times")
            else:
                problems += time_problems(item, where, in_slots or key == "slots")
    return problems


def date_problems(payload: dict) -> list[str]:
    problems = []
    for key in ("daily_totals", "activity_rings", "screen_time"):
        for index, day in enumerate(payload[key] if isinstance(payload.get(key), list) else []):
            value = day.get("date") if isinstance(day, dict) else None
            try:
                date.fromisoformat(value if isinstance(value, str) and len(value) == 10 else "")
            except ValueError:
                problems.append(f"{key}[{index}].date is {json.dumps(value)}, not a date as YYYY-MM-DD")
    return problems


def records(payload: dict) -> list[tuple[str, int, dict]]:
    """Every record: an object in a top-level array that is not days, deletions or buckets."""
    return [(key, index, item) for key, value in payload.items() if isinstance(value, list) and key not in NOT_RECORDS
            for index, item in enumerate(value) if isinstance(item, dict) and "bucket_start" not in item]


def check_url(url: str) -> Result:
    rule = "S8, S13"
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme == "https":
        return Result("url", rule, "ok", "https")
    if parts.scheme != "http" or not host:
        return Result("url", rule, "fail", f"{url} is not an http:// or https:// address")
    try:
        private = any(ipaddress.ip_address(host) in net for net in PRIVATE)
    except ValueError:
        private = host == "localhost" or host.endswith(".local")
    # An address does not prove a network: 192.168.1.20 exists on every home, hotel and office network.
    return Result("url", rule, "warn", f"plain http to {host}, {'a private' if private else 'a public'} address: only "
                  "to an address the user entered or confirmed as http:// (S8), and held back while the phone is on "
                  "another network than the one the user confirmed for it (S13). One request shows neither")


def check_schema(payload: object, schema_path: Path | None) -> Result:
    rule = "schema/payload.schema.json"
    try:
        from jsonschema import Draft7Validator
    except ImportError:
        return Result("schema", rule, "skip", "the jsonschema package is not installed")
    if schema_path is None or not schema_path.is_file():
        return Result("schema", rule, "skip", "no schema file: pass --schema")
    validator = Draft7Validator(json.loads(schema_path.read_text(encoding="utf-8")),
                                format_checker=Draft7Validator.FORMAT_CHECKER)
    problems = [f"{'/'.join(str(p) for p in error.absolute_path) or '(top level)'}: {error.message[:160]}"
                for error in validator.iter_errors(payload)]
    if problems:
        return Result("schema", rule, "fail", some(problems, 3))
    return Result("schema", rule, "ok", f"valid against {schema_path.name}")


def check(body: bytes, signature: str | None, secret: str | None, *, content_type: str | None = None,
          url: str | None = None, schema: Path | None = None) -> list[Result]:
    """Every check that one request allows, in the order a receiver meets them."""
    out = [check_signature(body, signature, secret)]
    if secret is not None and len(secret) < 32:
        out.append(Result("secret", "S14", "warn", f"the secret has {len(secret)} characters: one shorter than 32 can "
                          "be guessed from a captured request. A sender warns the user about it"))
    if content_type is not None:
        ok = content_type.split(";")[0].strip().lower() == "application/json"
        out.append(Result("content-type", "S1", "ok" if ok else "fail", f"Content-Type is {content_type}"
                          + ("" if ok else ", not application/json")))
    if url is not None:
        out.append(check_url(url))
    if len(body) > LARGE:
        out.append(Result("size", "R23", "warn", f"{len(body)} bytes: a receiver has to accept 10 MB, not more"))

    has_bom = body.startswith(BOM)
    out.append(Result("bom", "S10", "fail" if has_bom else "ok", "the body starts with a UTF-8 byte order mark, which "
                      "a sender must not write" if has_bom else "no byte order mark"))
    try:
        text = body[len(BOM):].decode("utf-8") if has_bom else body.decode("utf-8")
    except UnicodeDecodeError as error:
        out.append(Result("utf-8", "S1", "fail", f"byte {error.start + (len(BOM) if has_bom else 0)} is not UTF-8"))
        return out
    out.append(Result("utf-8", "S1", "ok", "UTF-8"))
    levels = depth(text)
    nesting = Result("nesting", "S18", "fail" if levels > MAX_DEPTH else "ok", f"arrays and objects nest {levels} levels "
                     f"deep" + (f": a sender stays at {MAX_DEPTH} or below, and a receiver refuses a body with a 65th"
                                if levels > MAX_DEPTH else ""))
    try:
        payload, twice = parse(text)
    except RecursionError:
        out.append(nesting)
        return out
    except ValueError as error:
        out.append(Result("json", "S1, S10", "fail", f"not JSON as the protocol reads it (RFC 8259): {error}"))
        return out
    out.append(Result("json", "S1, S10", "ok", "JSON"))
    out.append(nesting)
    out.append(Result("names", "S20", "fail" if twice else "ok", f"a name occurs twice in one object, and parsers differ "
                      f"on which value they keep: {some(twice)}. A receiver refuses the body" if twice else
                      "every name once in its object"))
    if not isinstance(payload, dict):
        out.append(Result("object", "S1", "fail", f"the body is a JSON {type(payload).__name__}, not one object"))
        return out
    out.append(Result("object", "S1", "ok", "one JSON object"))

    missing = [key for key in ("timestamp", "app_version", "source") if not isinstance(payload.get(key), str)]
    out.append(Result("required", "payload.md, Top-level fields", "fail" if missing else "ok",
                      f"missing, or not a string: {', '.join(missing)}" if missing else "timestamp, app_version and source"))

    source = payload.get("source")
    found = records(payload)
    if isinstance(source, str):
        days = isinstance(payload.get("screen_time"), list)
        if not SOURCE.fullmatch(source):
            problem = f"source {json.dumps(source)} is not a lowercase identifier such as com.example.healthapp"
        elif days and source != "screen_time":
            problem = f"screen_time days under source {source}: a Screen Time payload has source screen_time"
        elif found and source == "screen_time":
            problem = f"source screen_time on a payload with {found[0][0]}: screen_time is for Screen Time payloads only"
        else:
            problem = ""
        kind = "a Screen Time payload" if source == "screen_time" else (
            "a Life Dashboard app" if source in APP_SOURCES else "a sender of its own")
        out.append(Result("source", "S11", "fail" if problem else "ok", problem or f"source {source}, {kind}"))

    if "protocol" in payload:
        protocol = payload["protocol"]
        ok = isinstance(protocol, str) and re.fullmatch(r"1\.[0-9]+", protocol) is not None
        out.append(Result("protocol", "S6", "ok" if ok else "fail", f"protocol {json.dumps(protocol)}"
                          + ("" if ok else ": a 1.x body leaves protocol out or carries one with major version 1")))

    ping, heartbeat = "test" in payload, is_heartbeat(payload)
    if ping:
        carried = sorted(key for key, value in payload.items() if isinstance(value, list) and value)
        problems = ([] if payload["test"] is True else ["test is not true"]) + [f"it carries {key}" for key in carried]
        out.append(Result("test-ping", "S7", "fail" if problems else "ok", some(problems) if problems else
                          "a test ping: test true and no records"))

    sequence = payload.get("sequence")
    if isinstance(sequence, int) and not isinstance(sequence, bool) and 0 <= sequence <= MAX_SEQUENCE:
        out.append(Result("sequence", "S4", "ok", f"sequence {sequence}"))
    elif "sequence" in payload:
        out.append(Result("sequence", "S4", "fail", f"sequence is {json.dumps(sequence)[:40]}, not a whole number from 0 "
                          f"to {MAX_SEQUENCE} written in digits only: a receiver reads it as no sequence"))
    elif ping or heartbeat:
        out.append(Result("sequence", "S4", "ok", "no sequence, as on a test ping and a heartbeat"))
    else:
        out.append(Result("sequence", "S4", "fail", "no sequence: every sync, deletion, backfill and Screen Time payload "
                          "carries one. Only a test ping and a heartbeat, a writeback block with nothing to act on, do not"))

    problems = time_problems(payload)
    out.append(Result("times", "S5", "fail" if problems else "ok", some(problems) if problems else
                      "every time is an instant in UTC with Z, in the one form of a time"))
    problems = date_problems(payload)
    if problems:
        out.append(Result("dates", "payload.md, Conventions", "fail", some(problems)))

    without = [f"{key}[{index}]" for key, index, item in found if not (isinstance(item.get("uuid"), str) and item["uuid"])]
    out.append(Result("uuid", "S3", "fail" if without else "ok", f"no uuid on {some(without)}" if without else
                      f"a uuid on every record ({len(found)})"))
    seen: dict[tuple[str, str], int] = {}
    for key, _, item in found:
        if isinstance(item.get("uuid"), str):
            seen[key, item["uuid"]] = seen.get((key, item["uuid"]), 0) + 1
    twice = [f"{key} {uuid}" for (key, uuid), count in seen.items() if count > 1]
    out.append(Result("unique-uuid", "S3", "fail" if twice else "ok", f"the same uuid on more than one record: "
                      f"{some(twice)}. A receiver keeps one of them" if twice else "no uuid twice under one key"))

    # Records and buckets alike: a bucket of heart rate variability says its method too.
    series = payload.get("heart_rate_variability")
    hrv = [(index, item) for index, item in enumerate(series if isinstance(series, list) else []) if isinstance(item, dict)]
    if hrv:
        wrong = [f"heart_rate_variability[{index}]" for index, item in hrv
                 if "method" in item and item["method"] not in HRV_METHODS]
        none = [f"heart_rate_variability[{index}]" for index, item in hrv if "method" not in item]
        if wrong:
            out.append(Result("hrv-method", "payload.md, Heart rate variability", "fail",
                              f"method is not rmssd or sdnn on {some(wrong)}"))
        elif none and source not in APP_SOURCES:
            out.append(Result("hrv-method", "S12", "fail", f"no method on {some(none)}: a sender with a source of its "
                              "own says whether its figure is rmssd or sdnn, on a record and on a bucket"))
        elif none:
            out.append(Result("hrv-method", "S17", "warn", f"no method on {some(none)}: a receiver reads it from "
                              f"source {source}"))
        else:
            out.append(Result("hrv-method", "S12, S17", "ok", "method on every heart rate variability record and bucket"))

    # The apps send a platform's own value, which a receiver reads by their source. Another sender has no such table.
    exercises = [(key, index, item) for key, index, item in found if key in ("exercise", "planned_exercise") and "type" in item]
    if exercises and isinstance(source, str) and source not in APP_SOURCES:
        odd = [f"{key}[{index}].type {json.dumps(item['type'])[:40]}" for key, index, item in exercises
               if not (isinstance(item["type"], str) and item["type"] in EXERCISE_TYPES)]
        out.append(Result("exercise-type", "S19", "fail" if odd else "ok", f"not a canonical name of exercise-types.md: "
                          f"{some(odd)}. A sender with a source of its own sends one, other_workout when none fits, and "
                          "never a platform's number" if odd else f"a canonical name on every exercise ({len(exercises)})"))

    if "deleted_records" in payload:
        entries = payload["deleted_records"] if isinstance(payload["deleted_records"], list) else [None]
        bad = [f"deleted_records[{index}]" for index, entry in enumerate(entries) if not (
            isinstance(entry, dict) and isinstance(entry.get("type"), str) and isinstance(entry.get("uuid"), str))]
        out.append(Result("deletions", "payload.md, Deleted records", "fail" if bad else "ok", f"no type and uuid, "
                          f"both strings, on {some(bad)}" if bad else f"type and uuid on every deletion ({len(entries)})"))

    empty = sorted(key for key, value in payload.items() if value == [] or value is None)
    if empty:
        out.append(Result("absent", "payload.md, Conventions", "warn", f"empty or null: {some(empty)}. A field "
                          "without a value is left out"))
    out.append(check_schema(payload, schema))
    return out


def report(results: list[Result]) -> int:
    width = max(len(result.check) for result in results)
    for result in results:
        print(f"{result.status:<5} {result.check:<{width}}  {result.detail} ({result.rule})")
    failed = [result.check for result in results if result.status == "fail"]
    warned = sum(result.status == "warn" for result in results)
    print(f"\n{'FAIL' if failed else 'PASS'}: {len(failed)} failed" + (f", {warned} to look at" if warned else "")
          + ". One request does not show whether a uuid stays the same, whether sequence only goes up, or what "
          "the sender does with a response.")
    return 1 if failed else 0


def read_request(path: Path) -> dict:
    """A captured request as JSON: body or body_base64, and what else was captured."""
    captured = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(captured, dict) or ("body" in captured) == ("body_base64" in captured):
        raise ValueError('it must be a JSON object with either "body" or "body_base64"')
    headers = {str(k).lower(): v for k, v in (captured.get("headers") or {}).items()}
    return {
        "body": captured["body"].encode("utf-8") if "body" in captured else base64.b64decode(captured["body_base64"]),
        "signature": captured.get("signature", headers.get("x-signature")),
        "content_type": captured.get("content_type", headers.get("content-type")),
        "url": captured.get("url"),
        "secret": captured.get("secret"),
    }


def version(text: str | None) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", text or "0"))


def run_vectors(path: Path, schema: Path | None) -> int:
    """This checker against the sender vectors: every case gets the verdict and the failed checks it names."""
    vectors = json.loads(path.read_text(encoding="utf-8"))
    schema_version = None
    if schema is not None and schema.is_file():
        found = re.search(r"/(\d+\.\d+\.\d+)/schema/", json.loads(schema.read_text(encoding="utf-8")).get("$id", ""))
        schema_version = found[1] if found else None
    wrong, skipped, ahead = 0, 0, 0
    width = max(len(case["name"]) for case in vectors["cases"])
    for case in vectors["cases"]:
        request = case["request"]
        body = request["body"].encode("utf-8") if "body" in request else base64.b64decode(request["body_base64"])
        results = check(body, request["signature"], case["secret"], content_type=request.get("content_type"),
                        url=request.get("url"), schema=schema)
        failed = {result.check for result in results if result.status == "fail"}
        warned = sorted(result.check for result in results if result.status == "warn")
        expected = set(case["expect"]["failed"])
        schema_ran = not any(result.check == "schema" and result.status == "skip" for result in results)
        if "schema" in expected and not schema_ran:
            skipped += 1
            print(f"skip  {case['name']:<{width}}  only the schema catches it, and jsonschema is not installed")
            continue
        if "schema" in failed and not expected and version(case.get("since")) > version(schema_version):
            # The case needs a later specification than this schema, which is why the schema refuses it.
            ahead += 1
            failed.discard("schema")
        if "schema" not in expected and expected:
            failed.discard("schema")  # the schema may catch a broken body as well; the named checks decide
        verdict = "fail" if failed else "pass"
        if failed == expected and verdict == case["expect"]["verdict"] and warned == sorted(case["expect"]["warned"]):
            print(f"ok    {case['name']:<{width}}  {verdict}" + (f": {', '.join(sorted(failed))}" if failed else "")
                  + (f" (warns: {', '.join(warned)})" if warned else ""))
        else:
            wrong += 1
            print(f"WRONG {case['name']:<{width}}  expected {sorted(expected) or 'a pass'} and warnings "
                  f"{sorted(case['expect']['warned'])}, got {sorted(failed) or 'a pass'} and warnings {warned}")
            for result in results:
                if result.status in ("fail", "warn"):
                    print(f"      {'':<{width}}  {result.check}: {result.detail}")
    total = len(vectors["cases"])
    print(f"\n{total - wrong - skipped} of {total} sender vectors as expected, {wrong} wrong, {skipped} skipped"
          + (f"; {ahead} not held to the schema, which is {schema_version} and older than the case" if ahead else "") + ".")
    return 1 if wrong else 0


def main(argv: list[str] | None = None) -> int:
    default_schema = HERE.parent / "schema" / "payload.schema.json"
    parser = argparse.ArgumentParser(
        description="Check one captured request of a sender against the Life Dashboard Protocol.",
        epilog="One request cannot show that a uuid stays the same, that sequence only goes up, or what the sender "
               "does with a response status: see vectors/README.md.",
    )
    parser.add_argument("--body", type=Path, help="a file with the request body, byte for byte as it was sent")
    parser.add_argument("--signature", help="the value of the request's X-Signature header; leave out when it had none")
    parser.add_argument("--request", type=Path, help='a JSON file with "body" or "body_base64", and optionally '
                        '"signature", "content_type", "url" and "secret"')
    parser.add_argument("--secret", default=os.environ.get(SECRET_ENV),
                        help=f"the signing secret of the address; defaults to ${SECRET_ENV}. Without one the "
                        "signature is not checked")
    parser.add_argument("--content-type", help="the request's Content-Type header, to check it too")
    parser.add_argument("--url", help="the address the request went to, to check https too")
    parser.add_argument("--schema", type=Path, default=default_schema if default_schema.is_file() else None,
                        help="payload.schema.json, used when the jsonschema package is installed; defaults to "
                        "the one in this repository")
    parser.add_argument("--vectors", type=Path, nargs="?", const=HERE / "senders.json",
                        help="check this script against the sender vectors (senders.json next to it) and exit")
    args = parser.parse_args(argv)

    try:
        if args.vectors:
            return run_vectors(args.vectors, args.schema)
        if (args.body is None) == (args.request is None):
            parser.error("give the captured request as --body (with --signature) or as --request")
        if args.request:
            request = read_request(args.request)
        else:
            request = {"body": args.body.read_bytes()}
    except (OSError, ValueError) as error:
        print(f"Cannot read the request: {error}", file=sys.stderr)
        return 2
    secret = args.secret if args.secret is not None else request.get("secret")
    return report(check(
        request["body"], args.signature if args.signature is not None else request.get("signature"), secret,
        content_type=args.content_type or request.get("content_type"), url=args.url or request.get("url"),
        schema=args.schema,
    ))


if __name__ == "__main__":
    sys.exit(main())
