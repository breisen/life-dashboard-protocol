# Vectors

Test input for both sides. For receivers: requests with their signatures, the status a receiver answers and what it holds afterwards. A receiver that passes them, on status and on what it holds, handles what the apps send. For senders: a checker for a captured request, and requests that pass and fail it.

The payload vectors are not captured from a phone. [generate.py](generate.py) builds them from the apps' documentation and code, writes each body the way that app's JSON writer does, and CI checks every body against [the schema](../schema/payload.schema.json). The answer vectors are copied unchanged from the Home Assistant integration, where the apps and the integration test against them.

| File | What |
|---|---|
| [payloads.json](payloads.json) | Payload vectors: signatures, rejections and the rules of [behaviour.md](../spec/behaviour.md) |
| [senders.json](senders.json) | Sender vectors: requests a sender could make, good and bad, with the verdict of `check_sender.py` |
| [malformed.json](malformed.json) | A few hundred correctly signed bodies that no sender writes, each with the status a receiver answers, see [Bodies no sender writes](#bodies-no-sender-writes) |
| [generate.py](generate.py) | Builds `payloads.json`, `senders.json` and `malformed.json`. Standard library only, deterministic |
| [check_schema.py](check_schema.py) | Validates every body in `payloads.json` that a sender may write against the schema |
| [check_receiver.py](check_receiver.py) | Posts the cases to a running receiver and checks the statuses, and with a state command what it holds: status only, or status and storage, see [Check your receiver in CI](#check-your-receiver-in-ci) |
| [check_sender.py](check_sender.py) | Checks one captured request of a sender, see [Check your sender](#check-your-sender) |
| [requirements.txt](requirements.txt) | The pinned packages `check_schema.py` needs |
| [answers/](answers/) | The optional [signed answer](../spec/answers.md): the integration's vectors, with [SHA256SUMS](answers/SHA256SUMS) |

## payloads.json

UTF-8 JSON. `version` is the version of this file, `spec` the version of the specification the bodies follow.

Every case has:

- `name` and `about`: what it shows.
- `level`: `must`, `should` or `may`, see [Levels](#levels).
- `since`: the version of the specification the case needs, such as `"1.2.0"`, when that is later than 1.0. A receiver built for an earlier version skips the case. `"1.4.0"` is the text of the next version, which `main` holds as a draft.
- `needs_clock`: `true` when the state is only reached with the receiver's clock set to the `clock` of each request, see [The receiver's clock](#the-receivers-clock). Without it such a case is skipped.
- `secret`: the receiver's signing secret for the whole case.
- `requests`: posted in order to one fresh receiver. Each has `body` or `body_base64`, `signature`, `clock` and `expect`.
- `state`: what the receiver holds after the last request.
- `hrv`: only in cases with heart rate variability: the method each record or bucket is read with, `rmssd`, `sdnn` or `unknown` (R28), by the `uuid` of a record and by the `bucket_start` of a bucket. What is in `state` is as it arrived, so this is where the method shows.

`body` is a JSON string. The bytes on the wire are the UTF-8 encoding of that string: take the string, encode it, and post those bytes. Never parse a body and write it again before you sign or check it; that is what the case `body-re-serialised` catches. Two requests have `body_base64` instead, the bytes in base64: `body-not-utf8`, whose bytes cannot be a string, and `body-with-bom`, whose first three bytes are easy to lose in one.

`signature` is the `X-Signature` header to send, or `null` to send none. `expect.status` is `200`, `401` or `400`. Where it says `200`, any `2xx` passes: the apps count every `2xx` as delivered. `expect.signature` says whether the signature is `valid`, `wrong` or `missing`.

`expect.status_level` is `"should"` where the status itself is a SHOULD in a case whose state is a MUST: a body that is not JSON as the protocol reads it, or of another major version, MUST leave nothing behind and SHOULD get `400` (R16, R29, R39, R42). A receiver behind a framework that answers such a body with `422` before its own code runs stores nothing, which is the MUST. At level `must` such a request has to get a response, with any status, and the state has to be empty; from level `should` on the status has to be exactly `400`.

`clock` is the receiver's clock at the moment the request arrives, such as `"2026-11-20T07:15:04Z"`: a second or two after the payload was built, or one second after the request before it when the payload arrives late. It is not sent unless the checker is asked to, see [The receiver's clock](#the-receivers-clock).

`"valid": false` on a request marks a body that no conforming sender writes, with a correct signature: a byte order mark, bytes that are not UTF-8, `NaN`, `"protocol": null`, an array, half a surrogate pair, a number beyond a double, nesting deeper than 32 levels, a name twice in one object, a `sequence` that is not a whole number from 0 to 2^53 - 1, a time that is not in UTC with `Z` or not a time at all, heart rate variability without `method` from a sender with a `source` of its own. A receiver still has to answer it, and `check_schema.py` leaves it out.

`state` has three objects:

- `records`: by payload key, then by `uuid`, the record as it is held: as it arrived in the payload that won, less the sleep stages that were deleted, and for an `exercise` with the stored `kcal` and `meters` that the newer copy left out. Only objects with a string `uuid` count; objects without a `uuid` are not in it.
- `days`: by key (`daily_totals`, `screen_time`, `activity_rings`), then by `date`, the day as it arrived in the payload that won. A day of `daily_totals` is merged per field with what was held, and a `screen_time` day without `slots` keeps the stored `slots` and `slot_minutes`.
- `buckets`: by payload key, then by `bucket_start`, the window as it is held: as it arrived, or combined with what was held when it arrived again without `complete`.

A receiver that stores less, for example no days or no buckets, compares only the part of `state` it keeps.

### The receiver's clock

A receiver orders the payloads of different installs by their effective time: the `timestamp`, or the moment the request arrived when the `timestamp` lies after that (R41). It also recognises a new install by its own clock: a lower `sequence` and an effective time later than the moment the payload with the highest `sequence` arrived (R19). So what a receiver holds after some cases depends on what its clock said when each request came in, and the bodies were built in November 2026 while a test runs whenever it runs.

Every request therefore says in `clock` when it arrives. A receiver that is tested can take its clock from the checker: `check_receiver.py --clock-header X-Test-Clock` sends the `clock` of each request in that header, and the receiver reads its clock from it instead of from the machine. Both reference receivers do that when they are started with `--test-clock`, and never otherwise: the header is not covered by the signature, so a receiver that a phone sends to must not read it. In a receiver of your own, put it behind a switch that only the test turns on, like the command that prints the state.

A case says `"needs_clock": true` when its state is only reached that way: every case in which a new install has to be recognised, since on the clock of the machine a body from November 2026 is never later than the moment the one before it arrived, and the cases with a `timestamp` in 2099. There are 19, all at level `should`. Without `--clock-header` the checker skips them and says so; the `must` cases and the result of a run do not need the clock. Every other case passes on either clock, and is sharper with the one the case gives.

## Levels

Each case rests on rules of the specification, numbered in [spec/README.md](../spec/README.md#conformance). The MUSTs for a receiver are R1 to R13, R25, R27, R29 to R33 and R38 to R43; the SHOULDs are R14 to R24, R26, R28 and R34 to R37. The numbers from R25 on are from version 1.2, those from R38 on from version 1.3, and R41 to R43 from the text of the next version, 1.4, which `main` holds as a draft. The cases that need them say `"since": "1.2.0"`, `"1.3.0"` or `"1.4.0"`. The table under [Cases](#cases) names the rules.

- **must**: a receiver that meets every MUST passes it. The signature checks (the whole header is compared, so a missing `sha256=` prefix or uppercase hex is a mismatch), test pings and heartbeats that store nothing, records keyed on `uuid`, deletions applied before the records of the same payload, also when the payload carries a `writeback` block, a deleted `uuid` that is written again by a later payload, also when the phone's clock was set back in between, unknown fields and an unknown `source` accepted, a payload without `sequence` applied, a `sequence` that is not a whole number from 0 to 2^53 - 1 read as none, a `protocol` with major version 1 or `null` read as 1.x, a body nested 64 levels deep and a surrogate pair written as two escapes read, and for a receiver that stores buckets: no payload applied twice, a window replaced on `complete` and combined otherwise. And the bodies that leave nothing behind: one that is not JSON as every receiver reads it (bytes that are not UTF-8, `NaN`, half a body, half a surrogate pair, a number beyond a double), one nested deeper than 64 levels, one with a name twice in one object, and one of another major version. In those cases the empty state and an answer at all are the MUST (R11, R29, R39, R42); the `400` is a SHOULD, marked with `"status_level": "should"` and checked from level `should` on.
- **should**: it also takes a SHOULD: letting `sequence` settle a late payload, a day, a deletion or a whole bucket, keeping deletions as tombstones, noticing a reinstall, merging `daily_totals` per field, keeping `kcal`, `meters` and `slots` that a newer copy leaves out, taking a deleted stage out of an iOS night, replacing an iOS night or period that comes back under a new `uuid`, and answering exactly `400` to another major version or to a body the protocol does not read. The cases with a reinstall rest on MUSTs that bind a receiver once it follows a SHOULD: R25 for one that keeps tombstones (R18), R38, R41 and R43 for one that lets `sequence` settle conflicts and recognises a new install (R17 to R19), and R40 for one that compares times. That is why they are `should` cases.
- **may**: a choice the specification leaves open, made here the way the reference receivers make it: `400` for a signed body that is not a JSON object, and a byte order mark that is skipped.

A receiver that meets only the MUSTs, and lets the last payload to arrive win, passes every `must` case and fails most of the others. In a case with `hrv`, the state is what the level is about; reading the method (R28) is a SHOULD.

## The rules that decide what wins

In the order a receiver applies them, from [behaviour.md](../spec/behaviour.md):

1. **JSON, and its version.** The body is JSON in UTF-8 (RFC 8259), read as strictly by every receiver (R29, R39, R42). Bytes that are not UTF-8, `NaN`, `Infinity` and anything else JSON does not have, half a surrogate pair in a string (`"\ud800"`), a number that no finite double holds (`1e400`), arrays and objects nested deeper than 64 levels, the body's own object counted as the first, and the same name twice in one object, at any depth and compared as the names read after their escapes: store nothing and answer `400`. Whatever the body holds, answer (R39). A byte order mark in front is skipped. A body without `protocol` is 1.x, and so is one whose `protocol` is `null` (R30) or has major version 1, such as `"1.1"`. Any other `protocol`: store nothing and answer `400`.
2. **Nothing to store.** A test ping stores nothing. Neither does a heartbeat, which is a `writeback` block with nothing else to act on (R6); a payload with that block next to deletions or records is applied like any other.
3. **What a sequence and a time are.** `sequence` is a number whose value is a whole number from 0 to 9007199254740991, so `1842.0` is 1842; anything else is a payload without `sequence` (R31). A time is a string in the one form of [payload.md](../spec/payload.md#conventions): `2026-11-26T18:00:07.530Z`, with a capital `T`, `Z` or an offset with a colon, and a fraction of 0 to 9 digits. Anything else is a missing time, and the payload still applies (R40). Times are compared as instants, to the last digit: keep them as whole nanoseconds, not as a floating-point number of seconds.
4. **The effective time.** A payload is ordered by its effective time: its `timestamp`, or the moment it arrived on the receiver's own clock when the `timestamp` lies after that (R41). That is the time kept with every record, day, bucket and tombstone, and as the start of an install. A `timestamp` in 2099 so counts as the moment it arrived, and what arrives afterwards is later. A `timestamp` more than 10 minutes ahead of the receiver's clock is worth a line in its log. Of two requests the later one arrived later: a clock that gives the same reading twice is taken one step further.
5. **A new install, and a payload of an earlier one.** `sequence` counts per install and starts again at 1 after a reinstall. A payload with a lower `sequence` than the highest applied, and an effective time later than the moment the payload with that highest `sequence` arrived, comes from a new install (R19): forget the stored `sequence` numbers, and keep its effective time as the start of the current install. A late payload of the same install was built before the highest one arrived, whatever the phone's clock said, so it never looks like a new install, also not after the phone's clock was set back. From then on, a payload that has a `sequence` and an effective time not later than that start, earlier or the same instant, comes from an earlier install (R38): its `sequence` is compared with nothing and does not count as the highest applied, and its effective time decides instead, see rule 7. What is stored from it is stored with its effective time and without a `sequence`. A payload without a readable `timestamp` is never taken for a new install or for one of an earlier install.
6. **Deletions first.** `deleted_records` is applied before the records of the same payload. A deletion removes the record with that `uuid` under that key, and every record whose `uuid` starts with that `uuid` and `#` (Android heart rate, speed, power, cadence and skin temperature samples). On iOS a sleep deletion names a stage, by `stages[].uuid`: take that stage out of the stored session, keep the session's other fields, and drop the session when no stage is left. A deletion from a payload with a lower `sequence` than the one the stored record came from leaves the record in place.
7. **Newest wins.** A record or a day replaces what is stored for its key unless that came from a payload with a higher `sequence`. Within one install that is the whole rule: no time is compared, so a phone whose clock was set back goes on updating its own data. For a payload of an earlier install, read "with a later effective time" (R38): its records and days do not replace, and its deletions do not remove, what came from a payload with a later one, and at the same instant what the current install stored stays. They do replace what came from an earlier install, or from a payload without a `sequence`, at the same instant or earlier. A day of `daily_totals` is merged per field: a field the newer day leaves out keeps its stored value. Two more things survive a newer copy that leaves them out (R34): the `kcal` and `meters` of an `exercise`, and the `slots` and `slot_minutes` of a `screen_time` day that comes again without the `slots` key. `"slots": []` is not a missing key: it replaces the stored slots with none.
8. **Deleted stays deleted.** A record, a sample or a sleep stage from a payload with a lower `sequence` than the payload that deleted it stays deleted, and one from a payload with a higher `sequence` is stored again: within one install the `sequence` decides, not the time of the tombstone. Where the two cannot be compared by `sequence`, after a reinstall or without one on either side, the effective time decides (R25): a record from a payload with an earlier one than the payload that deleted it stays deleted, so a payload of the old install that arrives again does not bring it back. One with a later effective time restores it, and so does one with the same, which is how a record in the payload that carried the deletion is stored; unless the current install deleted it and the payload is of an earlier install.
9. **One iOS night, one iOS period.** The iOS app builds sleep sessions and menstruation periods itself, with a `uuid` derived from their first sample, so the same night or period can arrive under a new `uuid`. Such a record from an iOS payload replaces every stored record of its type from the same `source` that overlaps it in time, unless one of those came from a newer payload, by rule 7; then the arriving one is dropped. This applies against records stored from earlier payloads, never between the records of one payload: the app can split one night into two sessions that overlap. A session covers `session_end_time` minus `duration_seconds` up to `session_end_time`, a period `start_time` up to `end_time`, both ends included.
10. **No sequence.** A payload without `sequence` is not known to be older: its records and days apply, and what is stored from it is replaced by what arrives next (R31). The one thing it does not overrule is a deletion with a later effective time than its own, rule 8.
11. **Buckets.** An object with `bucket_start` is a bucket, kept by payload key and `bucket_start` (R33). A bucket for a window that is held replaces it when it says `"complete": true`, unless the window came from a newer payload, by rule 7: a whole window is a version, like a record or a day (R17, R38). Without `complete` it is added to the window: `sample_count` and `total` added, the smaller `min`, the larger `max`, `avg` weighted by `sample_count`, `sources` joined, and the result is not `complete`. A part is added from a late payload of the same install too, since no other payload repeats it; a part in a payload of an earlier install is left out when the window came from a payload with a later effective time, which was built later and covers it. The window keeps the `sequence` and the effective time of the newest payload that went into it. The buckets of a payload that was applied before, the same bytes, are left out (R10). A bucket of `heart_rate_variability` is read by its `method` or else by the payload's `source`, like a record (R28).
12. **Two installs on one address.** Each install has an address of its own (R32). When two keep sending to one, each payload of the one looks like a new install after the other, and the day flips between two counts. A receiver says so, in its log or where its user sees it (R43); the reference receivers do when a new install is recognised less than 24 hours after the previous one. It keeps ordering by effective time, so a late payload of the one does not undo a later payload of the other.

### Cases

| Case | Level | Rests on | Shows |
|---|---|---|---|
| `android-sync` | must | R1, R7 | A Health Connect sync: `daily_totals`, steps, a night with stages, heart rate samples, a run, `_diagnostics`, UTF-8 outside ASCII |
| `ios-sync` | must | R1, R7 | An iOS sync: sorted keys, `\/`, whole doubles without `.0`, iOS-only keys, `in_bed`, an exercise type by name |
| `android-screen-time` | must | R1, R7 | A Screen Time payload with use per quarter of an hour |
| `ios-body-measurements` | must | R4, R7 | Specification 1.1: `body_mass_index` and `waist_circumference` from the iPhone, kept as records next to a steps record |
| `android-test-ping`, `ios-test-ping` | must | R6 | The test ping of each app: `200`, nothing stored |
| `android-heartbeat` | must | R6 | A heartbeat after a sync: `200`, and what is stored stays as it was |
| `deletion-with-writeback` | must | R6, R8 | A deletion payload with a `writeback` block is not a heartbeat: its deletions are applied |
| `same-record-twice` | must | R7 | The same payload twice, then a payload that repeats records: each `uuid` once |
| `late-payload` | should | R17, R31 | An older payload after a newer one: its records apply, its `daily_totals` do not |
| `payload-without-sequence` | must | R31 | A payload without `sequence` after one with: it is applied, not read as sequence 0 |
| `sequence-too-large`, `sequence-with-a-fraction`, `sequence-as-text`, `sequence-negative`, `sequence-as-boolean` | must | R31 | A `sequence` of 2^53, `1850.5`, `"1850"`, `-1` or `true` is read as none: the payload applies, and orders nothing |
| `sequence-with-a-decimal-point` | should | R17, R31 | `1845.0` is sequence 1845: a number counts by its value |
| `deletion` | must | R8 | A meal replaced under a new `uuid`, and a heart rate record deleted by its id |
| `late-payload-after-deletion` | should | R18 | A payload older than the deletion brings the record back: it stays deleted |
| `deletion-arrives-late` | should | R17 | A deletion older than the stored copy leaves it in place |
| `late-sample-after-record-deletion` | should | R18 | Heart rate samples older than the deletion of their record stay deleted |
| `deleted-then-written-again` | must | R7, R8 | A deleted `uuid` written again later is stored again |
| `written-again-after-the-clock-was-set-back` | must | R7, R8, R25 | The same when the phone's clock was set back after the deletion: within one install `sequence` decides, not the time of the tombstone |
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
| `old-day-after-reinstall` | should | R19, R38 | A payload of the old install, with the highest `sequence`, arrives after the new install's first: the day of the payload built later stays |
| `old-record-after-reinstall` | should | R19, R38 | The same for a record that was edited after the reinstall: the edit stays |
| `old-deletion-after-reinstall` | should | R19, R38 | A deletion in a payload of the old install leaves a copy that the new install stored later |
| The fifteen `time-` cases under [Time forms](#time-forms) | should | R19, R38, R40 | The `timestamp` of the new install's payload in fifteen forms: six are a time and nine are not |
| `time-compared-to-the-last-digit` | should | R38, R40 | Two timestamps one nanosecond apart are not equal |
| `old-payload-at-the-start-of-the-new-install` | should | R19, R38 | A payload of the old install built at the very instant the new install began counts as older: the day of the new install stays |
| `old-deletion-at-the-start-of-the-new-install` | should | R19, R38 | The same instant for a deletion: the copy the new install stored stays |
| `two-installs-alternate` | should | R32, R38, R43 | Two phones on one address, each a new install after the other: a late payload of the one does not undo a later payload of the other |
| `timestamp-in-2099` | should | R19, R38, R41 | A late payload built with the phone's clock in 2099 counts as the moment it arrived: the totals of the payloads after it apply |
| `reinstall-with-the-clock-in-2099` | should | R19, R38, R41 | A new install whose first payload says 2099 starts at the moment that payload arrived: a deletion built after the clock was set right applies |
| `clock-set-back-then-a-late-payload` | should | R17, R19, R41 | After the phone's clock was set back an hour, a late payload with a later `timestamp` is still a late payload: the day stays, and the next payload applies |
| `buckets-same-payload-twice` | must | R10, R33 | A payload with buckets twice: each window is held once |
| `buckets-combined-and-replaced` | must | R10, R33 | A window again without `complete` is added to the stored one, with `complete` it replaces it |
| `late-whole-bucket` | should | R17, R33 | A whole window from a late payload does not replace a newer one: 500 steps do not become 20. A part from a late payload is added |
| `old-buckets-after-reinstall` | should | R19, R33, R38, R41 | The buckets of a payload of the old install after the new install's first: the hour stays whole, the minute is not added to, a window that was not held is stored |
| `exercise-figures-left-out` | should | R34 | A newer copy of an exercise without `kcal` and `meters` keeps the stored ones |
| `screen-time-day-without-slots` | should | R34 | A day without `slots` keeps the stored slots; `"slots": []` replaces them |
| `another-sender` | must | R4, R36 | A `source` of a sender that is not a Life Dashboard app: stored like any health payload |
| `another-sender-hrv-without-method` | must | R4, R28 | That sender leaves `method` out: stored, and read as neither RMSSD nor SDNN |
| `another-sender-exercise` | must | R4, R7 | An exercise from that sender, with a canonical name as its `type`: stored like any record |
| `another-sender-hrv-buckets`, `another-sender-hrv-buckets-without-method` | must | R28, R33 | A bucket of heart rate variability with `method`, and without: stored, and read by `method` or as unknown |
| `android-hrv-method`, `ios-hrv-method` | must | R7, R28 | Heart rate variability with and without `method`: `hrv` says how each record is read |
| `android-hrv-buckets` | must | R28, R33 | A bucket of heart rate variability from Android without `method`: read as RMSSD by its `source` |
| `protocol-1-1-accepted` | must | R4, R11 | `"protocol": "1.1"` with fields 1.0 does not know: stored as it arrived |
| `protocol-2-refused` | must | R11, R16 | `"protocol": "2.0"`: nothing stored, and `400` from level `should` on |
| `wrong-secret`, `missing-signature`, `body-re-serialised`, `signature-without-prefix`, `signature-uppercase-hex`, `hex-secret-decoded` | must | R1 to R3 | `401`, nothing stored |
| `hex-secret-used-as-text` | must | R2 | A secret that looks like hex is used as its text |
| `non-ascii-secret` | must | R2 | A secret outside ASCII is keyed as its UTF-8 bytes |
| `signed-but-not-an-object` | may | | `400` for a JSON array; the apps never send one |
| `protocol-null` | must | R30 | `"protocol": null` is read as no `protocol`: stored |
| `body-with-bom` | may | | A byte order mark in front of the body is skipped: stored |
| `body-not-utf8`, `body-nan-or-infinity`, `body-cut-off` | must | R29 | Bytes that are not UTF-8, `NaN` and `Infinity`, half a body: nothing stored, and `400` from level `should` on |
| `body-lone-surrogate` | must | R29, R39 | Half a surrogate pair as an escape, in a value and in a name: nothing stored, `400` |
| `surrogate-pair-escaped` | must | R29 | Both halves of a pair in order are one character: stored |
| `body-number-beyond-a-double` | must | R29, R39 | `1e400`, `-1e400` and a 1 with 400 zeros: nothing stored, `400` |
| `nesting-64-levels` | must | R39 | Arrays to level 64, with brackets in a string that are not levels: stored |
| `nesting-65-levels` | must | R39 | A 65th level, as arrays and as objects: nothing stored, `400` |
| `body-name-twice` | must | R42 | The same name twice in one object, at the top, in a record, written with an escape and two levels down: nothing stored, `400` |

#### Time forms

Fifteen cases post the three payloads of `old-day-after-reinstall` with the `timestamp` of the new install's payload written in another form. Read as a time, it shows a new install and that payload's day stays (5000 steps). Read as no time, the payload is not a new install, its `sequence` 1 loses against 49, and the payload of the old install decides the day (1000 steps). Every refused form names an instant after the old payloads when a looser parser reads it, so a receiver that reads it holds the other day. The payload is never refused: all three requests get `2xx`. In every one of them the new install's payload arrives at 18:00:09. The six with a time need the receiver's clock set; the nine without pass on any clock, and catch a looser parser only with it.

| Case | `timestamp` | A time | Why |
|---|---|---|---|
| `time-z-whole-seconds` | `2026-11-26T18:00:07Z` | Yes | `Z` and no fraction, as the iOS app writes it |
| `time-offset-zero` | `2026-11-26T18:00:07+00:00` | Yes | An offset of zero is the same instant as `Z` |
| `time-offset-negative` | `2026-11-26T13:00:07-05:00` | Yes | 13:00 at `-05:00` is 18:00 in UTC |
| `time-fraction-3-digits` | `2026-11-26T18:00:07.530Z` | Yes | As the Android app writes it |
| `time-fraction-6-digits` | `2026-11-26T18:00:07.530118Z` | Yes | |
| `time-fraction-9-digits` | `2026-11-26T18:00:07.530118306Z` | Yes | The most digits a fraction has |
| `time-fraction-10-digits` | `2026-11-26T18:00:07.5301183061Z` | No | One digit more than the grammar has; it is not cut off |
| `time-lowercase-t` | `2026-11-26t18:00:07Z` | No | RFC 3339 allows a lower case `t`; this grammar has the capital only |
| `time-lowercase-z` | `2026-11-26T18:00:07z` | No | The same for `z` |
| `time-space-for-t` | `2026-11-26 18:00:07Z` | No | RFC 3339 mentions a space as something applications may choose; its grammar does not have it |
| `time-without-zone` | `2026-11-26T18:00:07` | No | A local time names no instant |
| `time-leap-second` | `2026-12-31T23:59:60Z` | No | RFC 3339 has second 60 for a leap second; this grammar stops at 59 |
| `time-hour-24` | `2026-11-26T24:00:00Z` | No | ISO 8601 had hour 24 for the end of a day; RFC 3339 does not |
| `time-date-only` | `2026-11-27` | No | A date is not a time |
| `time-offset-without-colon` | `2026-11-26T19:00:07+0100` | No | ISO 8601 has it; RFC 3339 does not |

The bodies follow Android 1.36.0 and iOS 1.15.0: the Android body as the app's JSON writer orders it, without spaces, with every double carrying a decimal point; the iOS body with sorted keys, `/` written as `\/` and whole doubles without a decimal point. Real payloads carry more types and more days; these keep each shape to a few records. No app sends `protocol` yet: the `protocol` cases show what a receiver does when a later version does. No app sends `method` yet either, and `another-sender` is a sender that does not exist: it writes JSON with spaces, as a sender is free to.

## Bodies no sender writes

[malformed.json](malformed.json) holds a few hundred correctly signed bodies that no conforming sender writes: text that is not JSON, numbers that fit no double, half surrogate pairs, nesting to ten thousand levels, a name twice in one object at every depth, and names that only look alike, names that mean something to a programming language, times and sequences in every wrong form, and three small payloads with every field left out or replaced by a value that does not belong there. A receiver has to answer every one of them (R39).

It has `secret` and `requests`. Each request has `about`, `body` or `body_base64`, `signature` and `status`: `200`, or `400` where R29, R39, R42 or R16 say so, with a byte order mark skipped and JSON that is not an object refused, the two choices the reference receivers make. Post them in order to one receiver that keeps running, and check that every request gets that status, where `200` is any `2xx`, and that the receiver still answers afterwards. Most of the `200` bodies are stored in part, and what a receiver holds afterwards is not in the file: the point is that it answers and goes on.

The tests of both [reference receivers](../receivers/) post all of them, [compare_receivers.py](../.github/scripts/compare_receivers.py) checks in CI that the two receivers hold the same afterwards, with one clock for both, and [check_examples.mjs](../examples/check_examples.mjs) runs them through the two forwarders.

## Using them

In Python, with your own `start_receiver`, `post` and `stored` (the reference receivers in [receivers/](../receivers/) do this):

```python
import base64, json

vectors = json.load(open("vectors/payloads.json", encoding="utf-8"))
for case in vectors["cases"]:
    receiver = start_receiver(secret=case["secret"], clock_from_header="X-Test-Clock")  # a switch for tests only
    for request in case["requests"]:
        headers = {"Content-Type": "application/json; charset=utf-8", "X-Test-Clock": request["clock"]}
        if request["signature"] is not None:
            headers["X-Signature"] = request["signature"]
        body = request["body"].encode("utf-8") if "body" in request else base64.b64decode(request["body_base64"])
        status = post(receiver, body, headers)
        expected = request["expect"]["status"]
        assert (200 <= status < 300) if expected == 200 else status == expected, case["name"]
    assert stored(receiver) == case["state"], case["name"]
```

To run the `must` cases alone, skip every case whose `level` is not `must`, and take any status where a request says `"status_level": "should"`. A receiver that cannot take its clock from a header leaves that header out and skips the cases with `"needs_clock": true`.

## Check your receiver in CI

[check_receiver.py](check_receiver.py) posts the cases to a receiver that runs, with the exact bytes and headers of each request, and checks what the responses show, and with a state command what the receiver holds. One file, Python 3.11 or newer, standard library only, so it works for a receiver in any language.

```sh
python3 vectors/check_receiver.py --list                                     # the cases, their level and secret
python3 vectors/check_receiver.py http://127.0.0.1:8765/ --secret "$SECRET"  # a receiver that runs already: status only
python3 vectors/check_receiver.py --start "./my-receiver --port {port}"      # one it starts itself: status only
python3 vectors/check_receiver.py --start "./my-receiver --port {port} --db {dir}/db" \
  --state-command "./my-receiver --db {dir}/db --dump"                       # status and storage
python3 vectors/check_receiver.py --level should --clock-header X-Test-Clock \
  --start "./my-receiver --port {port} --db {dir}/db --test-clock" \
  --state-command "./my-receiver --db {dir}/db --dump"                       # and the cases that need the clock set
```

### Status only, or status and storage

A run is one of two kinds, and it says which in its second line and again at the end:

- **Status only**, without `--state-command`. It checks what the responses show. A receiver that answers `2xx` to every validly signed body passes the cases that are about storage: the same record twice, deletions, tombstones, late payloads, merged `daily_totals`, iOS nights, buckets, a test ping that stores nothing. That is most cases, so this run does not show that a receiver conforms. A forwarder that stores nothing passes it, which is what such a run is for. Its last line starts with `Result: status only`.
- **Status and storage**, with `--start` and `--state-command`. After each case the checker also compares what the receiver holds with the case's `state`. When every `must` case passes this way, and only then, the run ends with `Result: status and storage. This receiver passes the MUST cases`. That is what a conforming receiver shows ([Receivers, forwarders and senders](../spec/README.md#conformance)), and what the statement that it [speaks the Life Dashboard Protocol 1.x](../GOVERNANCE.md#the-name) rests on.

It checks, for every request:

- that it gets a response. A request that gets none, because the receiver closed the connection or stopped, fails its case (R39).
- the status: any `2xx` where the case says `200`, exactly `401` for a missing or wrong signature, exactly `400` where the case says `400`. Where the request says `"status_level": "should"`, the `400` is checked from `--level should` on, and at `--level must` any status passes: what the receiver holds afterwards is the MUST there. A `must` case that fails on such a status alone does not count against the MUST result. It waits 10 seconds for a response, as the apps do, and follows no redirect.
- that no response has an `X-Signature` header, a `life_dashboard_signed` key or a `life_dashboard` object with `signed_body` (R12). A receiver that implements the [signed answer](../spec/answers.md) passes `--signed-answer` to skip this.

### What the receiver stores

With `--start` and `--state-command`, the checker starts the receiver fresh for every case, posts the case's requests, and then runs the state command, which prints what the receiver holds as JSON in the shape of the case's `state`. Every case is then checked on what it is about.

```sh
python3 vectors/check_receiver.py --level may --clock-header X-Test-Clock \
  --start "python3 receivers/python/receiver.py --port {port} --db {dir}/receiver.db --test-clock" \
  --state-command "python3 receivers/python/receiver.py --db {dir}/receiver.db --state"
```

- `{dir}` is an empty directory the checker makes for each case and removes afterwards, the same one in both commands, for a database or a file. `{port}` is replaced in the state command too, for one that asks the running receiver.
- The state command runs while the receiver still runs, with `LIFE_DASHBOARD_SECRET` set. It prints one JSON object with any of `records`, `days`, `buckets` and `hrv`; only the parts it prints are compared, so a receiver that stores no days leaves `days` out. `hrv` is the method per `uuid` or `bucket_start`, as in the case.
- Numbers may differ in their last digits, as an average computed in another order does.
- A state command is code you write for the test: it reads the store, and should not be a route of the receiver that anyone can call.

- With `--clock-header NAME` the checker sends the `clock` of every request in that header, for a receiver that reads its clock from it while it is tested, see [The receiver's clock](#the-receivers-clock). Without it the 19 cases with `needs_clock` are skipped and listed, and every other case runs on the clock of the machine.

Both reference receivers print their state with `--state`, and read `X-Test-Clock` when they are started with `--test-clock`.

### Options

`--level must` is the default; `--level should` adds the SHOULD cases and `--level may` all of them. `--case` runs one case, `--header 'Authorization: Bearer ...'` adds a header to every request, `--clock-header X-Test-Clock` sends the clock of every request in that header. `--wait 60` waits up to that many seconds until the receiver answers a `GET` with any status, so a receiver behind a proxy that accepts connections before it is up, as in a container, is not posted to too early. The exit status is `0` when every case run passes, `1` when one fails, and `2` when the receiver cannot be reached or started. The exit status says what passed of what was checked: a run on status only exits with `0` too, and its last line says that it showed no more than that.

### Secrets

The cases use three secrets: most use one, `hex-secret-used-as-text` and `hex-secret-decoded` a 64-character hex string, and `non-ascii-secret` one outside ASCII. `--list` prints them. They are test values: never give one to a phone.

- With a URL, start the receiver with the secret you pass as `--secret` or `LIFE_DASHBOARD_SECRET`. Cases signed with another secret are skipped and listed.
- With `--start`, the checker starts the receiver once per secret, with `LIFE_DASHBOARD_SECRET` set to it and `{port}` in the command replaced by a free port, and stops it afterwards. Every case runs. A receiver that reads its secret elsewhere gets it from the command, such as `--start 'MY_SECRET="$LIFE_DASHBOARD_SECRET" ./my-receiver --port {port}'`.

### In GitHub Actions

A workflow in your repository, with your receiver's start command in place of `./my-receiver`, and a command of your own that prints what it holds. `PROTOCOL` pins the version of the protocol you follow: the checker and the vectors at that tag do not change. The checker is in every release from 1.0.1.

```yaml
name: Life Dashboard Protocol

on: [push, pull_request]

jobs:
  protocol:
    runs-on: ubuntu-latest
    env:
      PROTOCOL: "1.3.0"
    steps:
      - uses: actions/checkout@v7
      - name: Fetch the checker and the vectors
        run: |
          raw=https://raw.githubusercontent.com/owen282000/life-dashboard-protocol
          curl -fsSL -o check_receiver.py "$raw/$PROTOCOL/vectors/check_receiver.py"
          curl -fsSL -o payloads.json "$raw/$PROTOCOL/vectors/payloads.json"
      - name: Check it against the MUST cases, on status and on what it stores
        run: >
          python3 check_receiver.py --vectors payloads.json
          --start "./my-receiver --port {port} --db {dir}/db"
          --state-command "./my-receiver --db {dir}/db --dump"
```

The checker starts the receiver fresh for every case, with `LIFE_DASHBOARD_SECRET` set to the secret of that case, so every case runs. For a receiver that runs already, started with the secret most cases use, `python3 check_receiver.py http://127.0.0.1:8765/ --secret "$SECRET" --wait 60 --vectors payloads.json` checks status only, and skips the three cases with another secret.

### Your own payloads against the schema

The other half: the sample payloads in your tests should be ones the apps can send. Validate them against the schema by its `$id`, at the same tag:

```sh
pip install jsonschema==4.26.0 rfc3339-validator==0.1.4
curl -fsSLO "https://raw.githubusercontent.com/owen282000/life-dashboard-protocol/1.3.0/schema/payload.schema.json"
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
| `json` | S1, S10 | The body is not JSON as the protocol reads it: `NaN`, `Infinity`, a trailing comma, half a surrogate pair in a string, a number that no finite double holds |
| `nesting` | S18 | Arrays and objects nest deeper than 32 levels, the body's own object counted as the first |
| `names` | S20 | One object has the same name twice, at any depth, compared as the names read after their escapes |
| `object` | S1 | The JSON is not one object |
| `required` | | `timestamp`, `app_version` or `source` is missing or not a string |
| `source` | S11 | `source` is not a lowercase identifier, `screen_time` days come under another `source`, or records come under `screen_time` |
| `protocol` | S6 | `protocol` is present and is not a string with major version 1 |
| `test-ping` | S7 | `test` is not `true`, or a test ping carries records |
| `sequence` | S4 | `sequence` is missing on anything but a test ping or a heartbeat, or is not a whole number from 0 to 9007199254740991 written in digits only: `1842.0` fails here, though a receiver reads it |
| `times` | S5 | A time is not in the one form of [payload.md](../spec/payload.md#conventions), or is not in UTC with `Z`; `slots[].start` may carry an offset |
| `dates` | | A `date` of a day is not `YYYY-MM-DD` |
| `uuid` | S3 | A record has no `uuid`. Days, deletions and buckets have none |
| `unique-uuid` | S3 | Two records under one key share a `uuid` |
| `hrv-method` | S12 | A sender with a `source` of its own leaves `method` out of a `heart_rate_variability` record or bucket, or `method` is not `rmssd` or `sdnn` |
| `exercise-type` | S19 | A sender with a `source` of its own sends a `type` on an `exercise` or a `planned_exercise` that is not a [canonical name](../spec/exercise-types.md): a platform's number, an iPhone value such as `hiit`, a word of its own |
| `deletions` | | An entry of `deleted_records` has no `type` and `uuid` |
| `schema` | | With the `jsonschema` package installed: the body does not validate against [the schema](../schema/payload.schema.json), or `--schema`. Skipped without the package |

It warns, without failing: plain `http://` with `--url`, to any address (S8, S13: only to an address the user entered or confirmed as `http://`, and held back off the network the user confirmed for it, neither of which one request shows; a private address does not prove a network), a secret shorter than 32 characters (S14), heart rate variability without `method` from the apps (S17), an empty array or a `null` where a field is left out, and a body over 10 MB.

One request cannot show everything. That a `uuid` stays the same when a record is sent again (S3), that `sequence` only goes up and is kept while a payload waits (S4), what the sender does with each response status, and how it makes a secret (S9) stay to be tested in the sender's own tests.

The exit status is `0` when no check fails, `1` when one does, and `2` when a file cannot be read.

### senders.json

Requests a sender could make, each with the verdict the checker gives. Every case has `name`, `about`, `secret`, a `request` with `body` or `body_base64`, `signature` (`null` for none), `content_type` and sometimes `url`, and `expect`: the `verdict` (`pass` or `fail`), the checks that fail in `failed` and the ones that warn in `warned`. `since` is as in `payloads.json`. A broken body can fail `schema` next to the check that is named; `failed` lists `schema` only where nothing else catches it.

```sh
python3 vectors/check_sender.py --vectors    # the checker against every case, as CI runs it
```

A sender checker in another language can run the same cases: give each request to it, and compare its verdict.

## Changing them

Edit `generate.py`, never `payloads.json`, `senders.json` or `malformed.json` by hand, then:

```sh
python3 vectors/generate.py            # writes payloads.json, senders.json and malformed.json
python3 vectors/generate.py --check    # what CI runs: fails when a file is not what the script builds
pip install -r vectors/requirements.txt
python3 vectors/check_schema.py        # every body a sender may write against schema/payload.schema.json
python3 vectors/check_sender.py --vectors
```

Raise `VECTORS_VERSION` in `generate.py` when a case of `payloads.json` changes meaning or a case is added that an existing receiver can fail, `SENDER_VECTORS_VERSION` for `senders.json` and `MALFORMED_VERSION` for `malformed.json`, so a copy elsewhere can tell it is behind. Every case of `payloads.json` has a row in the table under [Cases](#cases); CI checks that. A case that needs a later specification than 1.0 says so in `since`; `check_schema.py` does not hold such a case to a schema of an earlier version.
