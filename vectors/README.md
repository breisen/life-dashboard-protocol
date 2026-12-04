# Vectors

Test input for receivers: requests with their signatures, the status a receiver answers and what it holds afterwards. A receiver that passes them handles what the apps send.

The payload vectors are not captured from a phone. [generate.py](generate.py) builds them from the apps' documentation and code, writes each body the way that app's JSON writer does, and CI checks every body against [the schema](../schema/payload.schema.json). The answer vectors are copied unchanged from the Home Assistant integration, where the apps and the integration test against them.

| File | What |
|---|---|
| [payloads.json](payloads.json) | Payload vectors: signatures, rejections and the rules of [behaviour.md](../spec/behaviour.md) |
| [generate.py](generate.py) | Builds `payloads.json`. Standard library only, deterministic |
| [check_schema.py](check_schema.py) | Validates every body in `payloads.json` against the schema |
| [requirements.txt](requirements.txt) | The pinned packages `check_schema.py` needs |
| [answers/](answers/) | The optional [signed answer](../spec/answers.md): the integration's vectors, with [SHA256SUMS](answers/SHA256SUMS) |

## payloads.json

UTF-8 JSON. `version` is the version of this file, `spec` the version of the specification the bodies follow.

Every case has:

- `name` and `about`: what it shows.
- `level`: `must`, `should` or `may`, see [Levels](#levels).
- `secret`: the receiver's signing secret for the whole case.
- `requests`: posted in order to one fresh receiver. Each has `body`, `signature` and `expect`.
- `state`: what the receiver holds after the last request.

`body` is a JSON string. The bytes on the wire are the UTF-8 encoding of that string: take the string, encode it, and post those bytes. Never parse a body and write it again before you sign or check it; that is what the case `body-re-serialised` catches.

`signature` is the `X-Signature` header to send, or `null` to send none. `expect.status` is `200`, `401` or `400`. Where it says `200`, any `2xx` passes: the apps count every `2xx` as delivered. `expect.signature` says whether the signature is `valid`, `wrong` or `missing`.

`state` has two objects:

- `records`: by payload key, then by `uuid`, the record as it is held: as it arrived in the payload that won, less the sleep stages that were deleted. Only objects with a string `uuid` count; buckets (objects with `bucket_start`) and objects without a `uuid` are not in it.
- `days`: by key (`daily_totals`, `screen_time`, `activity_rings`), then by `date`, the day as it arrived in the payload that won, and for `daily_totals` merged per field with what was held.

A receiver that stores less, for example no days, compares only the part of `state` it keeps.

## Levels

Each case rests on rules of the specification, numbered in [spec/README.md](../spec/README.md#conformance): R1 to R13 are MUSTs, R14 and up SHOULDs. The table under [Cases](#cases) names them.

- **must**: a receiver that meets every MUST passes it. The signature checks (the whole header is compared, so a missing `sha256=` prefix or uppercase hex is a mismatch), test pings that store nothing, records keyed on `uuid`, deletions applied before the records of the same payload, unknown fields ignored, a `protocol` with major version 1 read as 1.x.
- **should**: it also takes a SHOULD: letting `sequence` settle a late payload, a day or a deletion, noticing a reinstall, merging `daily_totals` per field, taking a deleted stage out of an iOS night, replacing an iOS night or period that comes back under a new `uuid`, and answering `400` to another major version. In `protocol-2-refused` the empty state is a MUST (the body is not read as 1.x), the `400` a SHOULD.
- **may**: a choice the specification leaves open, made here the way the Home Assistant integration, the Stack and the reference receivers make it: `400` for a signed body that is not a JSON object.

A receiver that meets only the MUSTs, and lets the last payload to arrive win, passes every `must` case and fails the others.

## The rules that decide what wins

In the order a receiver applies them, from [behaviour.md](../spec/behaviour.md):

1. **Version.** A body without `protocol` is 1.x, and so is one whose `protocol` has major version 1, such as `"1.1"`. Any other `protocol`: store nothing and answer `400`.
2. **Reinstall.** `sequence` counts per install and starts again at 1 after a reinstall. A payload with a lower `sequence` than the highest applied but a later `timestamp` comes from a new install: from then on, what was stored before counts as older than anything that arrives. A late payload keeps the `timestamp` it was built with, so it never looks like a new install.
3. **Deletions first.** `deleted_records` is applied before the records of the same payload. A deletion removes the record with that `uuid` under that key, and every record whose `uuid` starts with that `uuid` and `#` (Android heart rate, speed, power, cadence and skin temperature samples). On iOS a sleep deletion names a stage, by `stages[].uuid`: take that stage out of the stored session, keep the session's other fields, and drop the session when no stage is left. A deletion from a payload with a lower `sequence` than the one the stored record came from leaves the record in place.
4. **Newest wins.** A record or a day replaces what is stored for its key unless that came from a payload with a higher `sequence`. A day of `daily_totals` is merged per field: a field the newer day leaves out keeps its stored value.
5. **Deleted stays deleted.** A record, a sample or a sleep stage from a payload with a lower `sequence` than the payload that deleted it stays deleted. A later payload restores it.
6. **One iOS night, one iOS period.** The iOS app builds sleep sessions and menstruation periods itself, with a `uuid` derived from their first sample, so the same night or period can arrive under a new `uuid`. Such a record from an iOS payload replaces every stored record of its type from the same `source` that overlaps it in time, unless one of those came from a payload with a higher `sequence`; then the arriving one is dropped. This applies against records stored from earlier payloads, never between the records of one payload: the app can split one night into two sessions that overlap. A session covers `session_end_time` minus `duration_seconds` up to `session_end_time`, a period `start_time` up to `end_time`, both ends included.
7. **No sequence.** A payload without `sequence` is not known to be older: it applies. Test pings store nothing.

### Cases

| Case | Level | Rests on | Shows |
|---|---|---|---|
| `android-sync` | must | R1, R7 | A Health Connect sync: `daily_totals`, steps, a night with stages, heart rate samples, a run, `_diagnostics`, UTF-8 outside ASCII |
| `ios-sync` | must | R1, R7 | An iOS sync: sorted keys, `\/`, whole doubles without `.0`, iOS-only keys, `in_bed`, an exercise type by name |
| `android-screen-time` | must | R1, R7 | A Screen Time payload with use per quarter of an hour |
| `android-test-ping`, `ios-test-ping` | must | R6 | The test ping of each app: `200`, nothing stored |
| `same-record-twice` | must | R7 | The same payload twice, then a payload that repeats records: each `uuid` once |
| `late-payload` | should | R17 | An older payload after a newer one: its records apply, its `daily_totals` do not |
| `deletion` | must | R8 | A meal replaced under a new `uuid`, and a heart rate record deleted by its id |
| `late-payload-after-deletion` | should | R18 | A payload older than the deletion brings the record back: it stays deleted |
| `deletion-arrives-late` | should | R17 | A deletion older than the stored copy leaves it in place |
| `late-sample-after-record-deletion` | should | R18 | Heart rate samples older than the deletion of their record stay deleted |
| `deleted-then-written-again` | must | R7, R8 | A deleted `uuid` written again later is stored again |
| `ios-night-grows` | must | R7 | An iOS night sent again with a stage more, under the same `uuid` |
| `ios-sleep-stage-deleted` | should | R8, R18 | An iOS deletion of a heart rate sample and of one sleep stage, then the older payload again |
| `ios-night-new-uuid` | should | R21 | The earliest stage of an iOS night is deleted, and the night comes back under a new `uuid` |
| `ios-night-split` | should | R21 | Two overlapping sessions of one night in one payload, sent twice: both are kept |
| `ios-period-new-uuid` | should | R21 | A flow day before an iOS period is logged, and the period comes back under a new `uuid` |
| `ios-total-left-out` | should | R20 | An iOS payload leaves `distance_meters` out of every day: the stored distance stays |
| `backfill` | must | R7, R9 | An empty backfill window, then a window in two payloads that sends every record again |
| `reinstall` | should | R19 | `sequence` starts again at 1 with a later `timestamp`: the new install's day applies |
| `protocol-1-1-accepted` | must | R4, R11 | `"protocol": "1.1"` with fields 1.0 does not know: stored as it arrived |
| `protocol-2-refused` | should | R11, R16 | `"protocol": "2.0"`: `400`, nothing stored |
| `wrong-secret`, `missing-signature`, `body-re-serialised`, `signature-without-prefix`, `signature-uppercase-hex`, `hex-secret-decoded` | must | R1 to R3 | `401`, nothing stored |
| `hex-secret-used-as-text` | must | R2 | A secret that looks like hex is used as its text |
| `non-ascii-secret` | must | R2 | A secret outside ASCII is keyed as its UTF-8 bytes |
| `signed-but-not-an-object` | may | | `400` for a JSON array; the apps never send one |

The bodies follow Android 1.36.0 and iOS 1.15.0: the Android body as the app's JSON writer orders it, without spaces, with every double carrying a decimal point; the iOS body with sorted keys, `/` written as `\/` and whole doubles without a decimal point. Real payloads carry more types and more days; these keep each shape to a few records. No app sends `protocol` yet: the two `protocol` cases show what a receiver does when a later version does.

## Using them

In Python, with your own `start_receiver`, `post` and `stored` (the reference receivers in [receivers/](../receivers/) do this):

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
        expected = request["expect"]["status"]
        assert (200 <= status < 300) if expected == 200 else status == expected, case["name"]
    assert stored(receiver) == case["state"], case["name"]
```

To run the `must` cases alone, skip every case whose `level` is not `must`.

## Changing them

Edit `generate.py`, never `payloads.json` by hand, then:

```sh
python3 vectors/generate.py            # writes payloads.json
python3 vectors/generate.py --check    # what CI runs: fails when the file is not what the script builds
pip install -r vectors/requirements.txt
python3 vectors/check_schema.py        # every body against schema/payload.schema.json
```

Raise `VECTORS_VERSION` in `generate.py` when a case changes meaning, so a copy elsewhere can tell it is behind.
