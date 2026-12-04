# Life Dashboard Protocol 1.0.0

The Life Dashboard Protocol is how a phone sends its health data and screen time to a server of the user's choice. An app on the phone reads Health Connect (Android) or Apple Health (iOS), and on Android the phone's screen time, and posts what changed as JSON to any HTTPS endpoint the user entered. The request is signed with HMAC-SHA256 when the user set a secret. There is no service in between: the phone talks to the endpoint directly.

This specification describes what the two Life Dashboard apps send today, so that anyone can write a receiver for it.

## Terms

- **Sender**: the app on the phone. It builds the payloads and makes the requests.
- **Receiver**: the HTTPS endpoint that takes them. A Home Assistant integration, a script, a workflow tool, your own backend.
- **Payload**: the JSON body of one request.
- **Record**: one measurement or session in a payload, such as a steps interval, a weight or a night of sleep.
- **Sync**: one run of the sender. A sync sends the records that are new or changed since the last one, in one or more payloads.

MUST, SHOULD and MAY are used as in [RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), and only where the apps or existing receivers depend on it.

## Documents

| Document | What it covers |
|---|---|
| [transport.md](transport.md) | The HTTP request, `X-Signature`, response statuses, retries, timeouts, redirects, request size, the test ping |
| [payload.md](payload.md) | The body: every key, type and unit, with examples |
| [behaviour.md](behaviour.md) | What a receiver must do: deduplicate on `uuid`, order on `sequence`, apply deletions, merge buckets, handle a backfill |
| [platforms.md](platforms.md) | What Android sends, what iOS sends, and where the same key means something else |
| [pairing.md](pairing.md) | The pairing link and QR code that give the app a receiver's URL and secret in one scan |
| [answers.md](answers.md) | Optional: a signed response from the receiver, which can carry measurements back to the phone |
| [payload.schema.json](../schema/payload.schema.json) | JSON Schema (draft-07) for every request body of both apps |
| [vectors/](../vectors/) | Test vectors: bodies, secrets and the signatures they must give |
| [receivers/](../receivers/) | Reference receivers in Python and TypeScript |

To write a receiver, read transport.md and behaviour.md, look up the record types you need in payload.md, and run your code against the vectors.

## The short version

1. The sender makes a `POST` with a JSON body to the receiver's URL. With a secret set, the request carries `X-Signature: sha256=<hex>`, the HMAC-SHA256 of the raw body under that secret.
2. The receiver checks the signature over the bytes as they arrived, and answers `2xx`. Anything else and the sender keeps the payload and tries again later.
3. The body has `timestamp`, `app_version`, `source` and one array per record type that has news: `steps`, `sleep`, `heart_rate` and so on. Each record has a `uuid` that never changes.
4. The same record can arrive more than once, so the receiver stores records keyed on `uuid`. Records that were deleted on the phone are named in `deleted_records`. Totals per day are in `daily_totals`.

## Versioning

The specification has a version of its own, `MAJOR.MINOR.PATCH`, as in [Semantic Versioning](https://semver.org/). It is not the version of an app.

- **Patch** (1.0.x): wording, examples, corrections that do not change what is sent.
- **Minor** (1.x.0): additions a receiver for an earlier 1.x keeps working with. A new optional field. A new record type, which is a new top-level key. A new value for a field that names a kind of thing, such as a sleep `stage` or an exercise `type`.
- **Major** (x.0.0): anything a receiver for the previous version can break on. A field or record type removed or renamed, a type or unit changed, a field that keeps its name and changes its meaning, a change to the signature.

For this to hold, a receiver:

- MUST ignore fields it does not know, at every level of the payload.
- MUST ignore record types (top-level keys) it does not know.
- MUST NOT rely on a field being absent, or on the order of keys.
- SHOULD treat a value it does not know in a field that names a kind, such as a sleep `stage`, as an unknown kind, and not reject the payload for it.

A payload does not carry the version of the specification. `source` says which app built it and `app_version` which version of that app.

The schema follows the same rule: its objects accept properties it does not name. Use it in tests and tools. A receiver that checks live traffic against it SHOULD log a failure and not refuse the payload for it, because a newer minor version can add a value the schema's `enum`s do not list yet, and a payload refused with `400` or `422` is dropped by the phone after a week.

Changes are listed in [CHANGELOG.md](../CHANGELOG.md).

## Specification and app versions

Version 1.0 describes what these app versions send:

| App | Version | `source` |
|---|---|---|
| [Life Dashboard for Android](https://github.com/owen282000/life-dashboard-companion-app) | 1.36.0 | `health_connect`, `screen_time` |
| [Life Dashboard for iOS](https://github.com/owen282000/life-dashboard-companion-app-ios) | 1.15.0 | `healthkit_ios` |

The Life Dashboard receivers at that point are [Life Dashboard for Home Assistant](https://github.com/owen282000/life-dashboard-ha) 1.8.0 and the [Life Dashboard Stack](https://github.com/owen282000/life-dashboard-stack) 1.3.0. Both check the signature and answer with the statuses of [transport.md](transport.md#responses).

Later versions of the apps stay within 1.x of the specification as long as they only add. An app release that adds a field or a record type comes with a minor version of the specification that describes it.

Older versions of the apps send a subset of 1.0: every field they lack is optional here. [platforms.md](platforms.md#older-app-versions) lists the differences that matter.

## Licence

The text of the specification is licensed under [CC BY 4.0](../LICENSE-docs). The schema, the vectors and the code are licensed under [MIT](../LICENSE).
