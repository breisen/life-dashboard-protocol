# Life Dashboard Protocol 1.1.0

Version 1.1.0, 2026-12-05. Changes follow [Versioning](#versioning).

The Life Dashboard Protocol is how a phone sends its health data and screen time to a server of the user's choice. An app on the phone reads Health Connect (Android) or Apple Health (iOS), and on Android the phone's screen time, and posts what changed as JSON to an address the user entered. The request is signed with HMAC-SHA256 when the user set a secret. There is no service in between: the phone talks to the receiver directly.

This specification describes what the two Life Dashboard apps send today, so that anyone can write a receiver for it. It covers the HTTP request only. The apps can also publish to an MQTT broker; those topics are not part of this specification.

## Contents

- [Start here](#start-here)
- [Documents](#documents)
- [Terms](#terms)
- [Conformance](#conformance)
- [Versioning](#versioning)
- [Specification and app versions](#specification-and-app-versions)
- [Problems and changes](#problems-and-changes)
- [References](#references)
- [Licence](#licence)

## Start here

To write a receiver, read in this order:

1. [transport.md](transport.md): the request, the signature and what each response status does on the phone.
2. [payload.md](payload.md) up to [Records](payload.md#records): the kinds of request and the conventions for times, dates, numbers and units.
3. [behaviour.md](behaviour.md): repeats, late payloads, deletions, sleep, daily totals and backfill.
4. [Conformance](#conformance) below: every requirement in one list.
5. The record types you need in [payload.md](payload.md#record-types), and [platforms.md](platforms.md) where Android and iOS differ.
6. Run your receiver against the [vectors](../vectors/).

Read [security.md](security.md) before you expose a receiver to the internet. [pairing.md](pairing.md) and [answers.md](answers.md) are optional parts.

## Documents

| Document | What it covers |
|---|---|
| [transport.md](transport.md) | The HTTP request, `X-Signature`, response statuses, retries, timeouts, redirects, request size, the test ping |
| [payload.md](payload.md) | The body: every key, type and unit, with examples |
| [behaviour.md](behaviour.md) | What happens over time and what a receiver does with it: `uuid`, `sequence`, deletions, sleep sessions, daily totals, buckets, backfill |
| [platforms.md](platforms.md) | What Android sends, what iOS sends, and where the same key means something else |
| [exercise-types.md](exercise-types.md) | Every exercise `type` and `name` the apps send, and which Android and iOS values mean the same activity |
| [security.md](security.md) | What the signature protects and what it does not, TLS, secrets, pairing links, health data at rest, replay |
| [pairing.md](pairing.md) | Optional: the pairing link and QR code that give the app a receiver's address and secret in one scan |
| [answers.md](answers.md) | Optional: a signed response from the receiver, which can carry measurements back to the phone |
| [payload.schema.json](../schema/payload.schema.json) | JSON Schema (draft-07) for every request body of both apps |
| [vectors/](../vectors/) | Test vectors: bodies, secrets, signatures, and what a receiver holds afterwards |
| [receivers/](../receivers/) | Reference receivers in Python and TypeScript |

## Terms

- **Sender**: the software that builds payloads and makes the requests. Today the Life Dashboard app for Android and the one for iOS. "The app" and "the phone" in this specification mean the sender.
- **Install**: one installation of a sender on one phone. `sequence` counts per install.
- **Receiver**: the software that takes the requests. A Home Assistant integration, a script, a workflow tool, your own backend.
- **Address**: the URL the user entered in the sender for one receiver. `https://`, or `http://` where the platform allows it.
- **Request**: one HTTP `POST` from a sender to an address. **Response**: the HTTP response to it.
- **Payload**: the JSON body of a request. Every request has one. A **health payload** has `source` `health_connect` or `healthkit_ios`; a **Screen Time payload** has `source` `screen_time`.
- **Test ping**: a request with `"test": true` that proves the address and the secret work. **Heartbeat**: an Android request with a `writeback` block and no records, see [payload.md](payload.md#test-ping-and-heartbeat).
- **Record type**: a top-level key of a payload whose value is an array of records, such as `steps`. The same word is the `type` in `deleted_records`.
- **Record**: one object in such an array: a steps interval, a weight, a night of sleep, or on Android one sample of a Health Connect record.
- **Session**: a record over a period that holds parts of its own: a night of `sleep` with its `stages`, or an `exercise` with its segments and laps.
- **Sync**: one run of the sender. It sends the records that are new or changed since the last one, in one or more payloads.
- **Backfill**: the user asking the app to send history again, in windows, see [behaviour.md](behaviour.md#backfill).
- **Bucket**: one value per time window that replaces the records of a series, see [payload.md](payload.md#buckets).
- **Answer**: the signed JSON object a receiver can put in a response, see [answers.md](answers.md). Optional.

## Conformance

MUST, MUST NOT, SHOULD, SHOULD NOT and MAY are requirements only when written in capitals, as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)). They are used only where delivery or stored data depends on them. A sentence without one of these words explains a requirement or describes what the apps do; it is not a requirement by itself.

This section is the one list of requirements. The other documents explain them and refer to them by number; they do not add requirements of their own, except [pairing.md](pairing.md) and [answers.md](answers.md) for a receiver that implements those optional parts.

- A **conforming receiver** meets R1 to R13.
- A **conforming sender** meets S1 to S7. The Life Dashboard apps at the versions under [Specification and app versions](#specification-and-app-versions) are the senders this version describes.
- [transport.md](transport.md), [payload.md](payload.md), [behaviour.md](behaviour.md) and this page are normative. [platforms.md](platforms.md), [exercise-types.md](exercise-types.md), the examples, the descriptions in the schema and the reference receivers are informative. Where an informative part disagrees with a normative one, the normative one decides and the difference is an error to report.

### Receiver: MUST

- **R1** When it has a secret, a receiver MUST verify `X-Signature` over the raw body bytes as they arrived, before it parses or uses anything from the body. [How](transport.md#signature)
- **R2** It MUST compare `sha256=` followed by the lowercase hex with the whole header value, in constant time. A missing header, a header without the `sha256=` prefix and any other difference are a mismatch. [How](transport.md#signature)
- **R3** It MUST respond to a mismatch with `401` (`403` has the same effect on the phone) and use nothing from that body. [Why](transport.md#responses)
- **R4** It MUST ignore fields it does not know, at every level of the payload, and record types (top-level keys) it does not know. It MUST NOT reject a payload, or drop the rest of it, because of a value it does not know in a field that names a kind, such as a sleep `stage`, an exercise `type` or the top-level `source`.
- **R5** It MUST NOT rely on an optional field being present, on a field being absent, or on the order of keys.
- **R6** It MUST NOT store records, days or deletions from a test ping or a heartbeat. [More](transport.md#test-ping)
- **R7** A receiver that stores records MUST key them on `uuid` per record type, so that a record that arrives again replaces the stored copy. [More](behaviour.md#records-and-uuid)
- **R8** A receiver that stores records MUST apply `deleted_records`, before the records of the same payload, including the `<record id>#` rule for Android per-sample types. [More](behaviour.md#deletions)
- **R9** It MUST NOT drop stored records because of a backfill payload with `"window_complete": false`, and MUST NOT drop records of a type the backfill window did not read. [More](behaviour.md#backfill)
- **R10** A receiver that stores [buckets](payload.md#buckets) MUST NOT apply the same payload twice. [More](behaviour.md#buckets)
- **R11** It MUST NOT read a body whose `protocol` has a major version other than `1` as a 1.x payload. It MUST accept a body whose `protocol` has major version `1`. [More](#a-later-major-version)
- **R12** A receiver that does not implement the [signed answer](answers.md) MUST NOT put an `X-Signature` header on a response, MUST NOT put a `life_dashboard_signed` key in a response body, and MUST NOT put a `life_dashboard` object with a `signed_body` key in it. [Why](transport.md#test-ping)
- **R13** It MUST NOT reject a payload because its `timestamp` is old. Payloads from the outbox and from a backfill are legitimately old. [More](security.md#replay)

### Receiver: SHOULD

- **R14** It SHOULD respond with `2xx` within a few seconds, and keep the raw body before it responds when losing a payload matters. [More](transport.md#timeouts)
- **R15** It SHOULD require a secret, and SHOULD use a generated one. [More](security.md#secrets)
- **R16** It SHOULD respond with `400` to a body whose `protocol` has a major version other than `1`, so that the user sees a failure. [More](#a-later-major-version)
- **R17** It SHOULD let `sequence` settle conflicts: skip a payload it already applied, apply a late payload's records, and keep a record or a day unless the stored one came from a payload with a higher `sequence`. [More](behaviour.md#sequence-and-ordering)
- **R18** It SHOULD keep deletions as tombstones, so that a late payload does not bring a deleted record back. [More](behaviour.md#tombstones)
- **R19** It SHOULD recognise a new install and stop comparing its `sequence` numbers with the old install's. [More](behaviour.md#a-new-install)
- **R20** It SHOULD merge `daily_totals` per field, keeping a stored field that a newer day leaves out. [More](behaviour.md#daily-totals)
- **R21** A receiver that stores iOS sleep sessions or menstruation periods SHOULD replace a stored one from the same record `source` that overlaps an arriving one in time, unless the stored one came from a payload with a higher `sequence`. [More](behaviour.md#sleep)
- **R22** It SHOULD take totals per day from `daily_totals`, not from adding up records, and SHOULD count each moment of a night once. [More](behaviour.md#daily-totals)
- **R23** It SHOULD accept at least 10 MB per request, and bound and time the read of the body before the signature check. [More](transport.md#size-and-batching)
- **R24** It SHOULD keep a record whose kind it does not know, and treat it as an unknown kind.

A receiver MAY ignore `_diagnostics`, `records_outside_window`, `metadata`, `writeback`, `timezone` and any record type it has no use for. It MAY respond with `400` to a signed body that is not a JSON object, and MAY reconcile deletions from a complete backfill window as [behaviour.md](behaviour.md#backfill) describes.

### Sender: MUST

- **S1** A sender MUST make a `POST` whose body is one JSON object in UTF-8 ([RFC 8259](https://www.rfc-editor.org/rfc/rfc8259)), with `Content-Type` `application/json`.
- **S2** With a secret, it MUST send `X-Signature: sha256=<hex>`: the lowercase hex of HMAC-SHA256 over the exact bytes of the body, with the UTF-8 bytes of the secret as the key.
- **S3** It MUST give every record, except `activity_rings` and buckets, a `uuid` that stays the same every time that record is sent.
- **S4** It MUST send `sequence` on sync, deletion, backfill and Screen Time payloads: a counter per install that goes up with every payload built, taken when the payload is built and kept while it waits to be sent again.
- **S5** It MUST write every time as an instant in UTC in [RFC 3339](https://www.rfc-editor.org/rfc/rfc3339) form with `Z`, except `slots[].start` in a Screen Time payload, which carries the phone's offset.
- **S6** A body of a 1.x version MUST either leave `protocol` out or carry a `protocol` with major version `1`. A body of any later major version MUST carry `protocol`.
- **S7** A test ping MUST carry `"test": true` and no records.

## Versioning

The specification has a version of its own, `MAJOR.MINOR.PATCH`, as in [Semantic Versioning 2.0.0](https://semver.org/). It is not the version of an app. "1.0" names the wire format; the third number only changes the text.

- **Patch** (1.0.x): wording, examples, and corrections that bring the text in line with what the listed app versions send, also when a correction changes a table or the schema.
- **Minor** (1.x.0): additions a receiver for an earlier 1.x keeps working with. A new optional field. A new record type, which is a new top-level key. A new value of a field that names a kind, such as a sleep `stage`, an exercise `type` or the top-level `source`. R4 is what makes these safe.
- **Major** (x.0.0): anything a receiver for the previous version can break on. A field or record type removed or renamed, a type or unit changed, a field that keeps its name and changes its meaning, a change to the signature.

What the version covers: the request (method, headers, signature), the fields in [payload.md](payload.md), the rules in [behaviour.md](behaviour.md), what each response status does to the queue in [transport.md](transport.md#responses), the pairing link and the signed answer. A change in what the sender does with a status, such as a status that starts to lose data where it kept it, is a major version; a change that keeps more data is a minor one.

Not covered, and free to change in any version: the contents of `_diagnostics`, the text of a test ping's `message`, text the apps show the user, and the sender's limits (records per payload, payloads per sync, queue size, timeouts, number of retries). A receiver cannot depend on those.

A minor version adds no requirement for receivers, except about a field it adds.

The pairing link (`v`), the readings protocol (`writeback.protocol`), the signed body (`life_dashboard_signed`) and the answer key label (`life-dashboard-response-v1`) each carry a number of their own. A new value of one of them is a major version of this specification, unless the old value keeps working next to it.

A field reaches the wire only after a released version of this specification describes it: an addition is a minor version here first, and then an app release. Both apps check this in CI against the schema of a release. That is the policy of this project; [CONTRIBUTING.md](../CONTRIBUTING.md) says how a change flows.

### A later major version

A 1.x body does not have to say its version: the apps at the versions below send no `protocol` field, and a body without one is protocol 1.x.

A body of a later major version carries `"protocol": "<major>.<minor>"`, a string such as `"2.0"` (S6). A receiver that sees a `protocol` whose major is not `1` does not read the body as 1.x (R11) and responds with `400` (R16), so that the user sees the failure in the app. A `protocol` with major `1`, such as `"1.1"`, is reserved for later minor use and is accepted (R11).

### The schema

The schema follows the same rule: its objects accept properties it does not name. Use it in tests and tools. A receiver that checks live traffic against it SHOULD log a failure and not refuse the payload for it: a later minor version can add a value that an `enum` of this version does not list, and a payload refused with `400` or `422` is dropped by the phone after a week. The fields the schema closes with an `enum` are `source`, `flow`, `result`, `appearance`, `sensation`, `protection_used`, `meal_type`, `phase`, `classification`, `recording_method`, `device.type`, the values of `_resolutions` and `app_filter`. A sleep `stage` and an exercise `type` are not closed.

Changes are listed in [CHANGELOG.md](../CHANGELOG.md).

## Specification and app versions

Version 1.0 describes what the apps send from these versions on, until a later version of this specification lists a newer one:

| App | From version | `source` |
|---|---|---|
| [Life Dashboard for Android](https://github.com/owen282000/life-dashboard-companion-app) | 1.36.0 | `health_connect`, `screen_time` |
| [Life Dashboard for iPhone](https://github.com/owen282000/life-dashboard-companion-app-ios) | 1.15.0 | `healthkit_ios` |

Version 1.1 adds `body_mass_index` and `waist_circumference`, which the iPhone app sends from 1.16.0.

The Life Dashboard receivers at that point are [Life Dashboard for Home Assistant](https://github.com/owen282000/life-dashboard-ha) 1.8.1 and the [Life Dashboard Stack](https://github.com/owen282000/life-dashboard-stack) 1.3.0. Both check the signature and respond with the statuses of [transport.md](transport.md#responses).

Older versions of the apps send a subset of 1.0. [platforms.md](platforms.md#older-app-versions) lists what they lack; a receiver that meets R5 handles them.

## Problems and changes

- This text describes the apps. Where it differs from what an app at a listed version sends, the text is wrong. Open an issue at <https://github.com/owen282000/life-dashboard-protocol/issues> with the app version and, when you can, the request body with the health values replaced. It is fixed in a patch version.
- A proposal for a field or a record type starts as an issue here. It enters the specification in a minor version, before an app sends it.
- A security problem in the signature, pairing or answers: report it in private, as [SECURITY.md](../SECURITY.md) describes, not in an issue.
- Every change to `spec/`, `schema/` or `vectors/` adds a line to [CHANGELOG.md](../CHANGELOG.md).

## References

- BCP 14: [RFC 2119](https://www.rfc-editor.org/rfc/rfc2119) and [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174), requirement keywords
- [RFC 2104](https://www.rfc-editor.org/rfc/rfc2104): HMAC
- [RFC 8259](https://www.rfc-editor.org/rfc/rfc8259): JSON
- [RFC 3339](https://www.rfc-editor.org/rfc/rfc3339): timestamps
- [RFC 9110](https://www.rfc-editor.org/rfc/rfc9110): HTTP semantics and status codes
- [RFC 3986](https://www.rfc-editor.org/rfc/rfc3986): URIs, for the pairing link
- [Semantic Versioning 2.0.0](https://semver.org/)
- [JSON Schema draft-07](https://json-schema.org/draft-07)

## Licence

The text of the specification is licensed under [CC BY 4.0](../LICENSE-docs). The schema, the vectors and the code are licensed under [MIT](../LICENSE).
