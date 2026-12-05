# Signed answers

An optional extension. Most receivers ignore it: they verify the request, store what they want, and answer any `2xx`. The apps never need more than that, and the body of a plain `2xx` is not read.

A receiver can do more by answering with a signed JSON body. The apps use such an answer for two things:

- **Confirming a pairing.** After a [pairing](pairing.md) or **Send test**, a signed answer that names the ping proves that the address belongs to a receiver holding the same secret. Both apps check it.
- **Receive (Android only).** The [Home Assistant integration](https://github.com/owen282000/life-dashboard-ha) sends readings from Home Assistant (a scale, a blood pressure monitor) back to the phone in its answer, and the Android app writes them into Health Connect. There is no second channel: the readings ride on the answer to a POST the app makes anyway.

The integration implements both: the answer from 0.7.0, the signed body from 1.3.0. The [Life Dashboard Stack](https://github.com/owen282000/life-dashboard-stack) implements only the confirmation. The [vectors](#vectors) pin every byte of it.

This page is the specification of the answer. The requirements on it apply to a receiver that implements the answer, in addition to the ones in [Conformance](README.md#conformance). Its vectors are kept in the integration's repository, where the answer was first built, and copied here unchanged.

## Contents

- [Keys and signatures](#keys-and-signatures)
- [What the app asks for](#what-the-app-asks-for)
- [The answer](#the-answer)
- [The signed body](#the-signed-body)
- [How the app checks a ping's answer](#how-the-app-checks-a-pings-answer)
- [Receive: readings for the phone](#receive-readings-for-the-phone)
- [A receiver that does not implement this](#a-receiver-that-does-not-implement-this)
- [Vectors](#vectors)
- [Versions](#versions)

## Keys and signatures

```
request   X-Signature = "sha256=" + hex(HMAC-SHA256(key = secret as UTF-8, message = request body))
answer    signature   = "sha256=" + hex(HMAC-SHA256(key = k, message = answer as UTF-8))
          k           = HMAC-SHA256(key = secret as UTF-8, message = "life-dashboard-response-v1")
```

`k` is the 32 raw bytes of that HMAC, not its hex. The answer is signed with a key derived from the secret, never with the secret itself, so a request the app signed can never be played back to it as an answer. Hex is lowercase, and signatures are compared in constant time.

A receiver that answers MUST sign the answer with `k`, never with the secret itself, MUST write the hex in lowercase, and MUST set `writeback.in_reply_to` to the request's `X-Signature` exactly as it arrived.

## What the app asks for

A request that wants an answer carries a `writeback` object:

| Request | `writeback` |
|---|---|
| Test ping, from Android 1.32.0 and iOS 1.13.0 | `{"answer": "body"}` |
| Health Connect payload to the Receive address, Android with Receive on | `protocol`, `types`, `history`, `answer`, `ack` and `failed`. The two arrays are empty when there is nothing to report |
| Heartbeat, Android with Receive on and nothing to sync | the same block, with only `timestamp`, `app_version` and `source` beside it |

A `writeback` block does not decide what a request is. A heartbeat is a health payload with the block and nothing to store ([payload.md](payload.md#test-ping-and-heartbeat)); a payload with the block and `deleted_records` is a deletion payload, and a receiver applies its deletions before it answers.

`"answer": "body"` asks for [the signed body](#the-signed-body). Android sends the full block only to one address per Health section, the Receive address: one that contains `/api/webhook/` or is a Home Assistant Cloud webhook on `hooks.nabu.casa`. The app asks for readings only when the user switched Receive on and that address has a signing secret: without a secret an answer could not be checked, so there is no `writeback` block. Every other address gets the payload without the block, and Screen Time and backfill payloads never carry it.

```json
"writeback": {
  "protocol": 1,
  "types": ["weight", "body_fat", "blood_pressure"],
  "history": false,
  "answer": "body",
  "ack": ["sensor.bathroom_scale_weight@1795175400000"],
  "failed": [{ "id": "sensor.bathroom_scale_body_fat@1795175400000", "code": "permission_denied" }]
}
```

- `protocol` is always `1`.
- `types` are the types the user switched on and holds the Health Connect write permission for. The receiver sends readings of those types only.
- `history` is `true` when the user accepts measurements older than 30 days. It is informational; the app enforces the window.
- `ack` names the readings written since the previous request. `failed` names the readings that were not written, each with a [code](#receive-readings-for-the-phone), never with its value.

## The answer

The integration answers every accepted POST with `200` and a JSON object, compact (no spaces), and the `X-Signature` header over the bytes it sends:

```json
{
  "life_dashboard": { "version": "1.3.0", "writeback": 1, "signed_body": 1 },
  "writeback": {
    "in_reply_to": "sha256=226a1493eedf687bd219a319ebe5a71b0ba57963d36d75340a02d981717243ec",
    "issued_at": "2026-11-20T12:00:00Z",
    "configured": ["weight", "body_fat", "blood_pressure"],
    "pending": [],
    "more": false
  }
}
```

| Field | Meaning |
|---|---|
| `life_dashboard.version` | The receiver's version. Informational. |
| `life_dashboard.writeback` | The protocol of readings, `1`. Without it the app reads the receiver as one that sends no readings. |
| `life_dashboard.signed_body` | `1`: this receiver can answer in the signed body. Its presence changes how an unsigned answer is judged, see below. |
| `writeback.in_reply_to` | The `X-Signature` of the request this answers, exactly as it arrived. |
| `writeback.issued_at` | When the answer was made: UTC, whole seconds, `Z`. |
| `writeback.configured` | The types the receiver has a mapping for, so the app offers a switch for exactly those. |
| `writeback.pending` | Readings for the phone, oldest first, at most 200, only of the requested `types`. Absent when the request had no `types`. |
| `writeback.more` | `true` when more readings wait. Absent when `pending` is absent. |

A receiver that puts readings in `pending` SHOULD do so only when the request's `timestamp` is within 10 minutes of its own clock, the same window the phone applies to `issued_at`. Heartbeats are never queued, so an older heartbeat is a replay; for an older sync payload, from the outbox or replayed, it answers without `pending`, and the phone asks again on its next sync. Without that check, one captured request gives repeated access to new readings ([security.md](security.md#replay)). The integration checks this since 1.8.1.

The Stack answers only what a confirmation needs, signed in the header:

```json
{ "stored": 0, "ping": true, "life_dashboard": { "receiver": "life-dashboard-stack", "version": "1.3.0" }, "writeback": { "in_reply_to": "sha256=..." } }
```

## The signed body

Some routes drop the headers of an answer. Home Assistant Cloud hands the phone only the status, the body and the `Content-Type`. So when the request carries `"answer": "body"`, the integration puts the signature inside the body:

```json
{"life_dashboard_signed":1,"answer":"{\"life_dashboard\":{\"version\":\"1.3.0\",\"writeback\":1,\"signed_body\":1},\"writeback\":{...}}","signature":"sha256=<hex>"}
```

- `answer` is the answer described above, as text, byte for byte the JSON that was signed. Write it as ASCII JSON, with `\u` escapes for everything else, as the integration does: then the text the phone decodes from the outer JSON is byte for byte the text that was signed.
- `signature` is the HMAC under `k` over the UTF-8 bytes of `answer`.
- The `X-Signature` header, where it survives, signs the whole outer body under the same `k`.

The app checks `signature` over the `answer` text as it stands and only then parses it, so a hop that rewrites the outer JSON cannot break it. For a signed body the signature inside decides and the header is not looked at. There is no unsigned form: a body with `life_dashboard_signed` but without `signature`, or with `life_dashboard_signed` other than `1`, is refused. Any other value of `writeback.answer` in a request is treated as if it were absent.

## How the app checks a ping's answer

Both apps check the answer to a test ping when the address has a secret, in this order:

1. An answer over 262144 bytes (256 KiB) is not read; the ping stands.
2. A body with `life_dashboard_signed`: it must be `1` and carry a `signature` that matches `answer`. Otherwise the ping fails.
3. Any other body without an `X-Signature` header: when the body has no `life_dashboard` object, the receiver does not implement this and the ping stands. When it has one with `signed_body`, the signature should have been there and the ping fails. When it has one without `signed_body`, it is an integration before 1.3.0 whose header was lost on the way: the ping stands, and the app asks the user to update the integration.
4. Any other body with an `X-Signature` header: the header must match the body. Otherwise the ping fails.
5. A signed answer must have `writeback.in_reply_to` equal to the ping's `X-Signature`. Then the pairing is confirmed; otherwise the ping fails, since the answer belongs to another request.

A hop that removes both the signature and the `life_dashboard` object can turn a confirmation into a plain delivery, never the other way round.

The ping check looks at neither `life_dashboard.writeback` nor the age of `issued_at`, which is what lets the Stack confirm with the short answer above.

## Receive: readings for the phone

Only the Android app reads `pending`, and only at the Receive address. It checks the answer in this order and writes nothing when one step fails:

1. The body is at most 262144 bytes (256 KiB).
2. The signature, as in steps 2 to 4 above.
3. `life_dashboard.writeback` is `1`.
4. `writeback.in_reply_to` equals the `X-Signature` of this request.
5. `writeback.issued_at` is within 10 minutes of the phone's clock.
6. There are at most 200 readings.

With `more: true` the app asks again in the same sync, as a heartbeat, at most five times, and the rest waits for the next sync.

A reading:

```json
{
  "id": "sensor.bathroom_scale_weight@1795175400000",
  "version": 1,
  "type": "weight",
  "kilograms": 81.35,
  "time": "2026-11-20T11:50:00Z",
  "zone_offset": "+01:00",
  "recording_method": "auto",
  "device": { "type": "scale", "manufacturer": "Xiaomi", "model": "Mi Body Composition Scale 2" }
}
```

| Field | Required | Content |
|---|---|---|
| `id` | yes | `{entity_id}@{measured_at_ms}`. It becomes the Health Connect `clientRecordId`. |
| `version` | yes | Integer from 1, the `clientRecordVersion`. A correction is the same `id` with a higher `version`. |
| `type` | yes | `weight` (`kilograms`), `height` (`meters`), `body_fat` (`percentage`), `lean_body_mass`, `bone_mass`, `body_water_mass` (`kilograms`), or `blood_pressure` (`systolic`, `diastolic`, optional `body_position` and `measurement_location`, with the values of [payload.md](payload.md#context-of-a-reading)). |
| `time` | yes | The measurement time in UTC with `Z`, never the sync time. |
| `zone_offset` | no | Such as `+01:00`; absent means the phone's zone. |
| `recording_method` | no | `auto` (the default; `automatic` means the same), `active` or `manual`. |
| `device` | no | `type`, `manufacturer`, `model`; `type` as in the outbound [record metadata](payload.md). |

Sending a reading again is harmless: Health Connect keeps one record per `id` and ignores an equal or lower `version`. A reading the app did not write comes back under `failed` in the next request with one of these codes:

| Code | Meaning | Offer it again |
|---|---|---|
| `permission_denied` | The write permission for the type is missing | No |
| `unsupported_type` | A type this app version does not know | No |
| `out_of_range` | Outside the app's bounds (weight 1 to 500 kg, height 0.3 to 2.8 m, body fat 1 to 80 %, lean body and body water mass 1 to 300 kg, bone mass 0.1 to 30 kg, systolic 30 to 300, diastolic 10 to 250 and below systolic; exactly zero never) | No |
| `too_old` | Older than 30 days while `history` is off | No |
| `invalid` | A field missing or not a number, or a time more than 5 minutes ahead | No |
| `rate_limited` | Health Connect's quota | Yes |
| `hc_unavailable` | Health Connect did not answer in time or answered with an error | Yes |

Records the app wrote this way carry the app's own package as `source`. The app leaves them out of its outgoing payloads and out of `deleted_records`, so what came from the receiver never goes back to it. Details, such as Health Connect's own limits for blood pressure, are in the Android app's [webhook.md](https://github.com/owen282000/life-dashboard-companion-app/blob/1.36.0/docs/webhook.md#inbound-what-the-integration-may-send-back).

The iOS app writes nothing into Apple Health. It sends `writeback` only on the test ping, with `answer` alone, and reads only the confirmation.

## A receiver that does not implement this

Respond with `2xx` and any body that meets R12: no `X-Signature` header on the response (echoing the request's header, or signing with the secret itself, makes the app's check fail), no `life_dashboard_signed` key in the body, and no `life_dashboard` object with `signed_body`. A `life_dashboard` object without `signed_body` is allowed, and the ping stands.

Ignore the `writeback` object in requests. The reference receivers in [receivers/](../receivers/) do exactly this.

## Vectors

[vectors/answers/](../vectors/answers/) holds the integration's protocol vectors, copied unchanged: `exchanges.json` (requests, signatures and the integration's exact answers, for any receiver that implements this) and `answers.json` (answers as they reach the phone, and whether the phone takes them, for the apps). Both are version 2. Their [README](../vectors/answers/README.md) says where they come from and how they are read.

## Versions

| Version | Change |
|---|---|
| Integration 0.7.0, Android 1.20.0 | The answer, signed in the header, and Receive |
| Integration 1.3.0, Android 1.32.0 | The signed body, `answer: "body"` in every `writeback` block, and the test ping carries `{"answer": "body"}` and has its answer checked |
| iOS 1.4.0 | Checks the answer to the test ping after pairing, signed in the header |
| iOS 1.13.0 | Asks for the signed body on every test ping and checks it, against the same vectors |
