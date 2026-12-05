# Vectors

Test input for both sides. For receivers: requests with their signatures, the status a receiver answers and what it holds afterwards. A receiver that passes them handles what the apps send. For senders: a checker for a captured request, and requests that pass and fail it.

The payload vectors are not captured from a phone. [generate.py](generate.py) builds them from the apps' documentation and code, writes each body the way that app's JSON writer does, and CI checks every body against [the schema](../schema/payload.schema.json). The answer vectors are copied unchanged from the Home Assistant integration, where the apps and the integration test against them.

| File | What |
|---|---|
| [payloads.json](payloads.json) | Payload vectors: signatures, rejections and the rules of [behaviour.md](../spec/behaviour.md) |
| [senders.json](senders.json) | Sender vectors: requests a sender could make, good and bad, with the verdict of `check_sender.py` |
| [generate.py](generate.py) | Builds `payloads.json` and `senders.json`. Standard library only, deterministic |
| [check_schema.py](check_schema.py) | Validates every body in `payloads.json` that a sender may write against the schema |
| [check_receiver.py](check_receiver.py) | Posts the cases to a running receiver and checks the statuses, and with a state command what it holds, see [Check your receiver in CI](#check-your-receiver-in-ci) |
| [check_sender.py](check_sender.py) | Checks one captured request of a sender, see [Check your sender](#check-your-sender) |
| [requirements.txt](requirements.txt) | The pinned packages `check_schema.py` needs |
| [answers/](answers/) | The optional [signed answer](../spec/answers.md): the integration's vectors, with [SHA256SUMS](answers/SHA256SUMS) |

## payloads.json

UTF-8 JSON. `version` is the version of this file, `spec` the version of the specification the bodies follow.

Every case has:

- `name` and `about`: what it shows.
- `level`: `must`, `should` or `may`, see [Levels](#levels).
- `since`: the version of the specification the case needs, such as `"1.2.0"`, when that is later than 1.0. A receiver built for an earlier version skips the case.
- `secret`: the receiver's signing secret for the whole case.
- `requests`: posted in order to one fresh receiver. Each has `body` or `body_base64`, `signature` and `expect`.
- `state`: what the receiver holds after the last request.
- `hrv`: only in cases with heart rate variability: by `uuid`, the method each record is read with, `rmssd`, `sdnn` or `unknown` (R28). The records in `state` are as they arrived, so this is where the method shows.

`body` is a JSON string. The bytes on the wire are the UTF-8 encoding of that string: take the string, encode it, and post those bytes. Never parse a body and write it again before you sign or check it; that is what the case `body-re-serialised` catches. Two requests have `body_base64` instead, the bytes in base64: `body-not-utf8`, whose bytes cannot be a string, and `body-with-bom`, whose first three bytes are easy to lose in one.

`signature` is the `X-Signature` header to send, or `null` to send none. `expect.status` is `200`, `401` or `400`. Where it says `200`, any `2xx` passes: the apps count every `2xx` as delivered. `expect.signature` says whether the signature is `valid`, `wrong` or `missing`.

`"valid": false` on a request marks a body that no conforming sender writes, with a correct signature: a byte order mark, bytes that are not UTF-8, `NaN`, `"protocol": null`, an array. A receiver still has to answer it, and `check_schema.py` leaves it out.

`state` has three objects:

- `records`: by payload key, then by `uuid`, the record as it is held: as it arrived in the payload that won, less the sleep stages that were deleted, and for an `exercise` with the stored `kcal` and `meters` that the newer copy left out. Only objects with a string `uuid` count; objects without a `uuid` are not in it.
- `days`: by key (`daily_totals`, `screen_time`, `activity_rings`), then by `date`, the day as it arrived in the payload that won. A day of `daily_totals` is merged per field with what was held, and a `screen_time` day without `slots` keeps the stored `slots` and `slot_minutes`.
- `buckets`: by payload key, then by `bucket_start`, the window as it is held: as it arrived, or combined with what was held when it arrived again without `complete`.

A receiver that stores less, for example no days or no buckets, compares only the part of `state` it keeps.

## Levels

Each case rests on rules of the specification, numbered in [spec/README.md](../spec/README.md#conformance). The MUSTs for a receiver are R1 to R13, R25, R27 and R29 to R33; the SHOULDs are R14 to R24, R26, R28 and R34 to R37. The numbers from R25 on are from version 1.2, and the cases that need them say `"since": "1.2.0"`. The table under [Cases](#cases) names the rules.

- **must**: a receiver that meets every MUST passes it. The signature checks (the whole header is compared, so a missing `sha256=` prefix or uppercase hex is a mismatch), test pings and heartbeats that store nothing, records keyed on `uuid`, deletions applied before the records of the same payload, also when the payload carries a `writeback` block, unknown fields and an unknown `source` accepted, a payload without `sequence` applied, a `protocol` with major version 1 or `null` read as 1.x, and for a receiver that stores buckets: no payload applied twice, a window replaced on `complete` and combined otherwise.
- **should**: it also takes a SHOULD: letting `sequence` settle a late payload, a day or a deletion, keeping deletions as tombstones, noticing a reinstall, merging `daily_totals` per field, keeping `kcal`, `meters` and `slots` that a newer copy leaves out, taking a deleted stage out of an iOS night, replacing an iOS night or period that comes back under a new `uuid`, and answering `400` to another major version or to a body that is not JSON. In `protocol-2-refused`, `body-not-utf8`, `body-nan-or-infinity` and `body-cut-off` the empty state is a MUST (R11, R29), the `400` a SHOULD: a receiver behind a framework that answers such a body with `422` before its own code runs stores nothing, which is what matters, and does not pass the status of these cases. The three cases with a deletion and a reinstall rest on R25, a MUST for a receiver that keeps tombstones, which itself is a SHOULD (R18).
- **may**: a choice the specification leaves open, made here the way the reference receivers make it: `400` for a signed body that is not a JSON object, and a byte order mark that is skipped.

A receiver that meets only the MUSTs, and lets the last payload to arrive win, passes every `must` case and fails the others. In a case with `hrv`, the state is what the level is about; reading the method (R28) is a SHOULD.

## The rules that decide what wins

In the order a receiver applies them, from [behaviour.md](../spec/behaviour.md):

1. **JSON, and its version.** The body is JSON in UTF-8 (RFC 8259). Bytes that are not UTF-8, `NaN`, `Infinity` and anything else JSON does not have: store nothing and answer `400` (R29). A byte order mark in front is skipped. A body without `protocol` is 1.x, and so is one whose `protocol` is `null` (R30) or has major version 1, such as `"1.1"`. Any other `protocol`: store nothing and answer `400`.
2. **Nothing to store.** A test ping stores nothing. Neither does a heartbeat, which is a `writeback` block with nothing else to act on (R6); a payload with that block next to deletions or records is applied like any other.
3. **Reinstall.** `sequence` counts per install and starts again at 1 after a reinstall. A payload with a lower `sequence` than the highest applied but a later `timestamp` comes from a new install: from then on, what was stored before counts as older than anything that arrives. A late payload keeps the `timestamp` it was built with, so it never looks like a new install. Deletions are the exception: they keep the `timestamp` of the payload that made them, see rule 6.
4. **Deletions first.** `deleted_records` is applied before the records of the same payload. A deletion removes the record with that `uuid` under that key, and every record whose `uuid` starts with that `uuid` and `#` (Android heart rate, speed, power, cadence and skin temperature samples). On iOS a sleep deletion names a stage, by `stages[].uuid`: take that stage out of the stored session, keep the session's other fields, and drop the session when no stage is left. A deletion from a payload with a lower `sequence` than the one the stored record came from leaves the record in place.
5. **Newest wins.** A record or a day replaces what is stored for its key unless that came from a payload with a higher `sequence`. A day of `daily_totals` is merged per field: a field the newer day leaves out keeps its stored value. Two more things survive a newer copy that leaves them out (R34): the `kcal` and `meters` of an `exercise`, and the `slots` and `slot_minutes` of a `screen_time` day that comes again without the `slots` key. `"slots": []` is not a missing key: it replaces the stored slots with none.
6. **Deleted stays deleted.** A record, a sample or a sleep stage from a payload with a lower `sequence` than the payload that deleted it stays deleted. So does one from a payload with an earlier `timestamp` than the payload that deleted it (R25): after a reinstall the sequences of the old install say nothing, and a payload of the old install that arrives again must not bring a record back. A payload that is later by both restores it, and so does one with the same `timestamp`, which is how a record in the payload that carried the deletion is stored.
7. **One iOS night, one iOS period.** The iOS app builds sleep sessions and menstruation periods itself, with a `uuid` derived from their first sample, so the same night or period can arrive under a new `uuid`. Such a record from an iOS payload replaces every stored record of its type from the same `source` that overlaps it in time, unless one of those came from a payload with a higher `sequence`; then the arriving one is dropped. This applies against records stored from earlier payloads, never between the records of one payload: the app can split one night into two sessions that overlap. A session covers `session_end_time` minus `duration_seconds` up to `session_end_time`, a period `start_time` up to `end_time`, both ends included.
8. **No sequence.** A payload without `sequence` is not known to be older: its records and days apply (R31). The one thing it does not overrule is a deletion with a later `timestamp` than its own, rule 6.
9. **Buckets.** An object with `bucket_start` is a bucket, kept by payload key and `bucket_start` (R33). A bucket for a window that is held replaces it when it says `"complete": true`. Without `complete` it is added to it: `sample_count` and `total` added, the smaller `min`, the larger `max`, `avg` weighted by `sample_count`, `sources` joined, and the result is not `complete`. The buckets of a payload that was applied before are left out (R10).

### Cases

| Case | Level | Rests on | Shows |
|---|---|---|---|
| `android-sync` | must | R1, R7 | A Health Connect sync: `daily_totals`, steps, a night with stages, heart rate samples, a run, `_diagnostics`, UTF-8 outside ASCII |
| `ios-sync` | must | R1, R7 | An iOS sync: sorted keys, `\/`, whole doubles without `.0`, iOS-only keys, `in_bed`, an exercise type by name |
| `android-screen-time` | must | R1, R7 | A Screen Time payload with use per quarter of an hour |
| `android-test-ping`, `ios-test-ping` | must | R6 | The test ping of each app: `200`, nothing stored |
| `android-heartbeat` | must | R6 | A heartbeat after a sync: `200`, and what is stored stays as it was |
| `deletion-with-writeback` | must | R6, R8 | A deletion payload with a `writeback` block is not a heartbeat: its deletions are applied |
| `same-record-twice` | must | R7 | The same payload twice, then a payload that repeats records: each `uuid` once |
| `late-payload` | should | R17, R31 | An older payload after a newer one: its records apply, its `daily_totals` do not |
| `payload-without-sequence` | must | R31 | A payload without `sequence` after one with: it is applied, not read as sequence 0 |
| `deletion` | must | R8 | A meal replaced under a new `uuid`, and a heart rate record deleted by its id |
| `late-payload-after-deletion` | should | R18 | A payload older than the deletion brings the record back: it stays deleted |
| `deletion-arrives-late` | should | R17 | A deletion older than the stored copy leaves it in place |
| `late-sample-after-record-deletion` | should | R18 | Heart rate samples older than the deletion of their record stay deleted |
| `deleted-then-written-again` | must | R7, R8 | A deleted `uuid` written again later is stored again |
| `ios-night-grows` | must | R7 | An iOS night sent again with a stage more, under the same `uuid` |
| `ios-sleep-stage-deleted` | should | R8, R18, R35 | An iOS deletion of a heart rate sample and of one sleep stage, then the older payload again |
| `ios-night-new-uuid` | should | R21 | The earliest stage of an iOS night is deleted, and the night comes back under a new `uuid` |
| `ios-night-split` | should | R21 | Two overlapping sessions of one night in one payload, sent twice: both are kept |
| `ios-period-new-uuid` | should | R21 | A flow day before an iOS period is logged, and the period comes back under a new `uuid` |
| `ios-total-left-out` | should | R20 | An iOS payload leaves `distance_meters` out of every day: the stored distance stays |
| `backfill` | must | R7, R9 | An empty backfill window, then a window in two payloads that sends every record again |
| `reinstall` | should | R19 | `sequence` starts again at 1 with a later `timestamp`: the new install's day applies |
| `replay-after-reinstall` | should | R18, R19, R25 | A night is deleted, the app is installed again, and the old payload with the night arrives again: it stays deleted |
| `replay-after-new-install-deleted` | should | R18, R19, R25 | The new install deletes a night, and a payload of the old install, with a higher `sequence`, arrives again: it stays deleted |
| `written-again-after-reinstall` | should | R18, R19, R25 | A deleted `uuid` in a payload of the new install, built after the deletion, is stored again |
| `buckets-same-payload-twice` | must | R10, R33 | A payload with buckets twice: each window is held once |
| `buckets-combined-and-replaced` | must | R10, R33 | A window again without `complete` is added to the stored one, with `complete` it replaces it |
| `exercise-figures-left-out` | should | R34 | A newer copy of an exercise without `kcal` and `meters` keeps the stored ones |
| `screen-time-day-without-slots` | should | R34 | A day without `slots` keeps the stored slots; `"slots": []` replaces them |
| `another-sender` | must | R4, R36 | A `source` of a sender that is not a Life Dashboard app: stored like any health payload |
| `another-sender-hrv-without-method` | must | R4, R28 | That sender leaves `method` out: stored, and read as neither RMSSD nor SDNN |
| `android-hrv-method`, `ios-hrv-method` | must | R7, R28 | Heart rate variability with and without `method`: `hrv` says how each record is read |
| `protocol-1-1-accepted` | must | R4, R11 | `"protocol": "1.1"` with fields 1.0 does not know: stored as it arrived |
| `protocol-2-refused` | should | R11, R16 | `"protocol": "2.0"`: `400`, nothing stored |
| `wrong-secret`, `missing-signature`, `body-re-serialised`, `signature-without-prefix`, `signature-uppercase-hex`, `hex-secret-decoded` | must | R1 to R3 | `401`, nothing stored |
| `hex-secret-used-as-text` | must | R2 | A secret that looks like hex is used as its text |
| `non-ascii-secret` | must | R2 | A secret outside ASCII is keyed as its UTF-8 bytes |
| `signed-but-not-an-object` | may | | `400` for a JSON array; the apps never send one |
| `protocol-null` | must | R30 | `"protocol": null` is read as no `protocol`: stored |
| `body-with-bom` | may | | A byte order mark in front of the body is skipped: stored |
| `body-not-utf8`, `body-nan-or-infinity`, `body-cut-off` | should | R29 | Bytes that are not UTF-8, `NaN` and `Infinity`, half a body: `400`, nothing stored |

The bodies follow Android 1.36.0 and iOS 1.15.0: the Android body as the app's JSON writer orders it, without spaces, with every double carrying a decimal point; the iOS body with sorted keys, `/` written as `\/` and whole doubles without a decimal point. Real payloads carry more types and more days; these keep each shape to a few records. No app sends `protocol` yet: the `protocol` cases show what a receiver does when a later version does. No app sends `method` yet either, and `another-sender` is a sender that does not exist: it writes JSON with spaces, as a sender is free to.

## Using them

In Python, with your own `start_receiver`, `post` and `stored` (the reference receivers in [receivers/](../receivers/) do this):

```python
import base64, json

vectors = json.load(open("vectors/payloads.json", encoding="utf-8"))
for case in vectors["cases"]:
    receiver = start_receiver(secret=case["secret"])
    for request in case["requests"]:
        headers = {"Content-Type": "application/json; charset=utf-8"}
        if request["signature"] is not None:
            headers["X-Signature"] = request["signature"]
        body = request["body"].encode("utf-8") if "body" in request else base64.b64decode(request["body_base64"])
        status = post(receiver, body, headers)
        expected = request["expect"]["status"]
        assert (200 <= status < 300) if expected == 200 else status == expected, case["name"]
    assert stored(receiver) == case["state"], case["name"]
```

To run the `must` cases alone, skip every case whose `level` is not `must`.

## Check your receiver in CI

[check_receiver.py](check_receiver.py) posts the cases to a receiver that runs, with the exact bytes and headers of each request, and checks what the responses show. One file, Python 3.11 or newer, standard library only, so it works for a receiver in any language.

```sh
python3 vectors/check_receiver.py --list                                     # the cases, their level and secret
python3 vectors/check_receiver.py http://127.0.0.1:8765/ --secret "$SECRET"  # a receiver that runs already
python3 vectors/check_receiver.py --start "./my-receiver --port {port}"      # one it starts itself
```

It checks, for every request:

- the status: any `2xx` where the case says `200`, exactly `401` for a missing or wrong signature, exactly `400` where the case says `400`. It waits 10 seconds for a response, as the apps do, and follows no redirect.
- that no response has an `X-Signature` header, a `life_dashboard_signed` key or a `life_dashboard` object with `signed_body` (R12). A receiver that implements the [signed answer](../spec/answers.md) passes `--signed-answer` to skip this.

By itself it cannot check what the receiver stores, because HTTP does not show it. A receiver that answers `2xx` to every validly signed body passes the cases that are about storage: the same record twice, deletions, tombstones, late payloads, merged `daily_totals`, iOS nights, buckets, a test ping that stores nothing. Compare `state` for those in your own tests, as in [Using them](#using-them) and the tests of the [reference receivers](../receivers/), or give the checker a state command.

### What the receiver stores

With `--start` and `--state-command`, the checker starts the receiver fresh for every case, posts the case's requests, and then runs the state command, which prints what the receiver holds as JSON in the shape of the case's `state`. Every case is then checked on what it is about.

```sh
python3 vectors/check_receiver.py --level may \
  --start "python3 receivers/python/receiver.py --port {port} --db {dir}/receiver.db" \
  --state-command "python3 receivers/python/receiver.py --db {dir}/receiver.db --state"
```

- `{dir}` is an empty directory the checker makes for each case and removes afterwards, the same one in both commands, for a database or a file. `{port}` is replaced in the state command too, for one that asks the running receiver.
- The state command runs while the receiver still runs, with `LIFE_DASHBOARD_SECRET` set. It prints one JSON object with any of `records`, `days`, `buckets` and `hrv`; only the parts it prints are compared, so a receiver that stores no days leaves `days` out. `hrv` is the method per `uuid`, as in the case.
- Numbers may differ in their last digits, as an average computed in another order does.
- A state command is code you write for the test: it reads the store, and should not be a route of the receiver that anyone can call.

Both reference receivers print their state with `--state`.

### Options

`--level must` is the default; `--level should` adds the SHOULD cases and `--level may` all of them. `--case` runs one case, `--header 'Authorization: Bearer ...'` adds a header to every request. `--wait 60` waits up to that many seconds until the receiver answers a `GET` with any status, so a receiver behind a proxy that accepts connections before it is up, as in a container, is not posted to too early. The exit status is `0` when every case run passes, `1` when one fails, and `2` when the receiver cannot be reached or started.

### Secrets

The cases use three secrets: most use one, `hex-secret-used-as-text` and `hex-secret-decoded` a 64-character hex string, and `non-ascii-secret` one outside ASCII. `--list` prints them. They are test values: never give one to a phone.

- With a URL, start the receiver with the secret you pass as `--secret` or `LIFE_DASHBOARD_SECRET`. Cases signed with another secret are skipped and listed.
- With `--start`, the checker starts the receiver once per secret, with `LIFE_DASHBOARD_SECRET` set to it and `{port}` in the command replaced by a free port, and stops it afterwards. Every case runs. A receiver that reads its secret elsewhere gets it from the command, such as `--start 'MY_SECRET="$LIFE_DASHBOARD_SECRET" ./my-receiver --port {port}'`.

### In GitHub Actions

A workflow in your repository, with your receiver's start command in place of `./my-receiver`. `PROTOCOL` pins the version of the protocol you follow: the checker and the vectors at that tag do not change. The checker is in every release from 1.0.1.

```yaml
name: Life Dashboard Protocol

on: [push, pull_request]

jobs:
  protocol:
    runs-on: ubuntu-latest
    env:
      PROTOCOL: "1.1.0"
      # The secret most cases are signed with: a test value from payloads.json.
      LIFE_DASHBOARD_SECRET: q7Vx2LmN9pRt4KwZ8sYb3HcJ6fGd1EaU0oTiXnQyWvM
    steps:
      - uses: actions/checkout@v7
      - name: Fetch the checker and the vectors
        run: |
          raw=https://raw.githubusercontent.com/owen282000/life-dashboard-protocol
          curl -fsSL -o check_receiver.py "$raw/$PROTOCOL/vectors/check_receiver.py"
          curl -fsSL -o payloads.json "$raw/$PROTOCOL/vectors/payloads.json"
      - name: Start the receiver
        run: ./my-receiver --port 8765 &
      - name: Check it against the MUST cases
        run: python3 check_receiver.py http://127.0.0.1:8765/ --wait 60 --vectors payloads.json
```

This skips the three cases with another secret. To run them too, let the checker start the receiver: `python3 check_receiver.py --start "./my-receiver --port {port}" --vectors payloads.json`.

### Your own payloads against the schema

The other half: the sample payloads in your tests should be ones the apps can send. Validate them against the schema by its `$id`, at the same tag:

```sh
pip install jsonschema==4.26.0 rfc3339-validator==0.1.4
curl -fsSLO "https://raw.githubusercontent.com/owen282000/life-dashboard-protocol/1.1.0/schema/payload.schema.json"
python3 -c 'import json, sys, jsonschema as j; v = j.Draft7Validator(json.load(open("payload.schema.json")), format_checker=j.Draft7Validator.FORMAT_CHECKER); [v.validate(json.load(open(p))) for p in sys.argv[1:]]' tests/payloads/*.json
```

## Check your sender

[check_sender.py](check_sender.py) checks a request your sender made, without a receiver. Capture one: the body exactly as it went over the wire, and the value of its `X-Signature` header. One file, Python 3.11 or newer, standard library only.

```sh
python3 vectors/check_sender.py --body body.json --signature "sha256=..." --secret "$SECRET"
python3 vectors/check_sender.py --request captured.json --secret "$SECRET"
```

`--request` takes a JSON file with `body` (the body as a string) or `body_base64` (its bytes), and optionally `signature`, `content_type`, `url` and `secret`. The secret can also come from `LIFE_DASHBOARD_SECRET`. A body file must hold the bytes that were sent: an editor that adds a line break at the end changes them, and the checker says so when that is why the signature does not match.

Each check names its rule in [spec/README.md](../spec/README.md#conformance) and ends in `ok`, `fail`, `warn` or `skip`. A `fail` is a MUST this request breaks; a `warn` is a SHOULD, or a MUST that one request cannot settle.

| Check | Rule | Fails when |
|---|---|---|
| `signature` | S2 | `X-Signature` is missing, is not `sha256=` and 64 lowercase hex characters, or is not the HMAC-SHA256 of the body's bytes under the secret's UTF-8. Skipped without a secret |
| `content-type` | S1 | With `--content-type`: it is not `application/json` |
| `bom` | S10 | The body starts with a byte order mark |
| `utf-8` | S1 | The body has bytes that are not UTF-8 |
| `json` | S1, S10 | The body is not JSON as RFC 8259 has it: `NaN`, `Infinity`, a trailing comma |
| `object` | S1 | The JSON is not one object |
| `required` | | `timestamp`, `app_version` or `source` is missing or not a string |
| `source` | S11 | `source` is not a lowercase identifier, `screen_time` days come under another `source`, or records come under `screen_time` |
| `protocol` | S6 | `protocol` is present and is not a string with major version 1 |
| `test-ping` | S7 | `test` is not `true`, or a test ping carries records |
| `sequence` | S4 | `sequence` is missing on anything but a test ping or a heartbeat, or is not an integer of 0 or more |
| `times` | S5 | A time is not an instant in UTC with `Z`; `slots[].start` may carry an offset |
| `dates` | | A `date` of a day is not `YYYY-MM-DD` |
| `uuid` | S3 | A record has no `uuid`. Days, deletions and buckets have none |
| `unique-uuid` | S3 | Two records under one key share a `uuid` |
| `hrv-method` | S12 | A sender with a `source` of its own leaves `method` out of `heart_rate_variability`, or `method` is not `rmssd` or `sdnn` |
| `deletions` | | An entry of `deleted_records` has no `type` and `uuid` |
| `schema` | | With the `jsonschema` package installed: the body does not validate against [the schema](../schema/payload.schema.json), or `--schema`. Skipped without the package |

It warns, without failing: plain `http://` to an address outside the user's own network with `--url` (S8, S13: allowed only when the user asked for exactly that), a secret shorter than 32 characters (S14), heart rate variability without `method` from the apps (S17), a name twice in one object, an empty array or a `null` where a field is left out, and a body over 10 MB.

One request cannot show everything. That a `uuid` stays the same when a record is sent again (S3), that `sequence` only goes up and is kept while a payload waits (S4), what the sender does with each response status, and how it makes a secret (S9) stay to be tested in the sender's own tests.

The exit status is `0` when no check fails, `1` when one does, and `2` when a file cannot be read.

### senders.json

Requests a sender could make, each with the verdict the checker gives. Every case has `name`, `about`, `secret`, a `request` with `body` or `body_base64`, `signature` (`null` for none), `content_type` and sometimes `url`, and `expect`: the `verdict` (`pass` or `fail`), the checks that fail in `failed` and the ones that warn in `warned`. `since` is as in `payloads.json`. A broken body can fail `schema` next to the check that is named; `failed` lists `schema` only where nothing else catches it.

```sh
python3 vectors/check_sender.py --vectors    # the checker against every case, as CI runs it
```

A sender checker in another language can run the same cases: give each request to it, and compare its verdict.

## Changing them

Edit `generate.py`, never `payloads.json` or `senders.json` by hand, then:

```sh
python3 vectors/generate.py            # writes payloads.json and senders.json
python3 vectors/generate.py --check    # what CI runs: fails when a file is not what the script builds
pip install -r vectors/requirements.txt
python3 vectors/check_schema.py        # every body a sender may write against schema/payload.schema.json
python3 vectors/check_sender.py --vectors
```

Raise `VECTORS_VERSION` in `generate.py` when a case of `payloads.json` changes meaning, and `SENDER_VECTORS_VERSION` for `senders.json`, so a copy elsewhere can tell it is behind. A case that needs a later specification than 1.0 says so in `since`; `check_schema.py` does not hold such a case to a schema of an earlier version.
