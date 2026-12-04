# Vectors

Test input for receivers: requests exactly as the apps send them, with their signatures, the status a receiver answers and what it holds afterwards. Run them against a receiver and it handles the real bytes before a phone ever posts to it.

| File | What |
|---|---|
| [payloads.json](payloads.json) | Payload vectors: signatures, rejections and the behaviour rules of [behaviour.md](../spec/behaviour.md) |
| [generate.py](generate.py) | Builds `payloads.json`. Standard library only, deterministic |
| [check_schema.py](check_schema.py) | Validates every body in `payloads.json` against [the schema](../schema/payload.schema.json) |
| [answers/](answers/) | The optional [signed answer](../spec/answers.md): the Home Assistant integration's vectors, copied unchanged |

## payloads.json

UTF-8 JSON. `version` is the version of this file, `spec` the spec version the bodies follow.

Every case has:

- `name` and `about`: what it shows.
- `secret`: the receiver's signing secret for the whole case.
- `requests`: posted in order to one fresh receiver. Each has `body`, `signature` and `expect`.
- `state`: what the receiver holds after the last request.

`body` is a JSON string. The bytes on the wire are the UTF-8 encoding of that string: take the string, encode it, and post those bytes. Never parse a body and write it again before you sign or check it; that is what the case `body-re-serialised` catches.

`signature` is the `X-Signature` header to send, or `null` to send none. `expect.status` is the status to answer: `200` (any `2xx` will do for the apps), `401` or `400`. `expect.signature` says why: `valid`, `wrong` or `missing`.

`state` has two objects:

- `records`: by payload key, then by `uuid`, the record as it arrived in the payload that won. Only objects with a string `uuid` count; buckets (objects with `bucket_start`) and objects without a `uuid` are not in it.
- `days`: by key (`daily_totals`, `screen_time`, `activity_rings`), then by `date`, the day as it arrived in the payload that won.

Not every expectation is a MUST of the specification. Each comes from one of three places:

- **MUST** in [transport.md](../spec/transport.md#signature) and [behaviour.md](../spec/behaviour.md#what-a-receiver-does): the `401` cases (the whole header is compared, so a missing `sha256=` prefix is a mismatch), test pings storing nothing, records keyed on `uuid`, deletions applied.
- **SHOULD** in [behaviour.md](../spec/behaviour.md#sequence-and-ordering): letting `sequence` settle a late payload, a day, and a record deleted by a newer payload (rules 2 to 4 below).
- **MAY**, the choice of these reference receivers: `400` for a signed body that is not a JSON object (`signed-but-not-an-object`).

A receiver that follows only the MUSTs, and lets the last payload to arrive win, fails `late-payload` and `late-payload-after-deletion`, and `signed-but-not-an-object` unless it makes the same choice. It passes the rest. A receiver that stores less, for example no days, compares only the part of `state` it keeps.

The rules that decide what wins, from [behaviour.md](../spec/behaviour.md):

1. Apply `deleted_records` before the records of the same payload. A deletion removes the record with that `uuid` under that key, and every record whose `uuid` starts with that `uuid` and `#` (Android heart rate, speed, power, cadence and skin temperature samples).
2. A record or a day replaces what is stored for its key unless that came from a payload with a higher `sequence`.
3. A record from a payload with a lower `sequence` than the payload that deleted it stays deleted. A later payload restores it.
4. A payload without `sequence` is not known to be older: it applies. Test pings store nothing.

### Cases

| Case | Shows |
|---|---|
| `android-sync` | A Health Connect sync: `daily_totals`, steps, a night with stages, heart rate samples, a run, `_diagnostics`, UTF-8 outside ASCII |
| `ios-sync` | An iOS sync: sorted keys, `\/`, whole doubles without `.0`, iOS-only keys, `in_bed`, an exercise type by name |
| `android-screen-time` | A Screen Time payload with use per quarter of an hour |
| `android-test-ping`, `ios-test-ping` | The test ping of each app: `200`, nothing stored |
| `same-record-twice` | The same payload twice, then a payload that repeats records: each `uuid` once |
| `late-payload` | An older payload after a newer one: its records apply, its `daily_totals` do not |
| `deletion` | A meal replaced under a new `uuid`, and a heart rate record deleted by its id |
| `late-payload-after-deletion` | A payload older than the deletion brings the record back: it stays deleted |
| `deleted-then-written-again` | A deleted `uuid` written again later is stored again |
| `ios-night-grows` | An iOS night sent again with a stage more, under the same `uuid` |
| `backfill` | An empty backfill window, then a window in two payloads with records the receiver holds |
| `wrong-secret`, `missing-signature`, `body-re-serialised`, `signature-without-prefix`, `hex-secret-decoded` | `401`, nothing stored |
| `hex-secret-used-as-text` | A secret that looks like hex is used as its text |
| `signed-but-not-an-object` | `400` for a JSON array; the apps never send one. A MAY of the spec, the choice of these receivers |

The bodies follow the apps on 2026-12-04, Android 1.36.0 and iOS 1.15.0: the Android body as the app's JSON writer orders it, without spaces, with every double carrying a decimal point; the iOS body with sorted keys, `/` written as `\/` and whole doubles without a decimal point. The real ones carry more types and more days; these keep each shape to a few records.

## Using them

In Python, with your own `post` and `stored` (the reference receivers in [receivers/](../receivers/) do this for real):

```python
import json

vectors = json.load(open("vectors/payloads.json", encoding="utf-8"))
for case in vectors["cases"]:
    receiver = start_receiver(secret=case["secret"])
    for request in case["requests"]:
        headers = {"Content-Type": "application/json; charset=utf-8"}
        if request["signature"] is not None:
            headers["X-Signature"] = request["signature"]
        status = post(receiver, request["body"].encode("utf-8"), headers)
        assert status == request["expect"]["status"], case["name"]
    assert stored(receiver) == case["state"], case["name"]
```

## Changing them

Edit `generate.py`, never `payloads.json` by hand, then:

```sh
python3 vectors/generate.py            # writes payloads.json
python3 vectors/generate.py --check    # what CI runs: fails when the file is not what the script builds
pip install jsonschema rfc3339-validator
python3 vectors/check_schema.py        # every body against schema/payload.schema.json
```

Raise `VECTORS_VERSION` in `generate.py` when a case changes meaning, so a copy elsewhere can tell it is behind.
