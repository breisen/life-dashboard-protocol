# Transport

How a payload travels from the phone to a receiver: the HTTP request, the signature, what each response status does, retries, and how much a request can hold. What is in the body is in [payload.md](payload.md). The requirements are numbered in [Conformance](README.md#conformance); this page explains them.

## Contents

- [The request](#the-request)
- [Signature](#signature)
- [Parsing the body](#parsing-the-body)
- [Responses](#responses)
- [Redirects](#redirects)
- [Size and batching](#size-and-batching)
- [Test ping](#test-ping)

## The request

```
POST /life-dashboard HTTP/1.1
Host: example.org
Content-Type: application/json; charset=utf-8
X-Signature: sha256=282f144bb37fafa25244daa12a9b816f0f2dc466b0fbf74367f7f19b5542d40c
Authorization: Bearer <a header the user added>

{"test":true,"message":"Test ping from Life Dashboard","timestamp":"2026-12-01T12:00:00Z","app_version":"1.36.0","source":"health_connect","writeback":{"answer":"body"}}
```

| Part | Value |
|---|---|
| Method | `POST`, to the address as the user entered it |
| `Content-Type` | `application/json; charset=utf-8` from Android, `application/json` from iOS |
| Body | One JSON object, UTF-8, not compressed, without a byte order mark, see [Parsing the body](#parsing-the-body) |
| `X-Signature` | `sha256=<lowercase hex>`, only when the user set a signing secret for this address |
| Other headers | Whatever the user added for this address, such as `Authorization`. An address added by [pairing](pairing.md) starts with none |
| TLS | `https://`, with a certificate the phone trusts. A sender never turns `https://` into `http://` (S8). Android trusts the system's certificate authorities only, not ones the user installed. iOS leaves trust to the system, which includes a certificate authority profile the user installed and fully trusted. Both apps can present a client certificate (mTLS) when the user installed one |
| Plain `http://` | Only to an address the user entered or confirmed as `http://` (S8), and preferably only while the phone is on a network the user confirmed for it (S13). Android: after the user switches on plain HTTP, one switch for the whole app that pairing an `http://` code also switches on; it then applies to every address, on every network. iOS: to an IP address (a public one too), a `.local` name or a name without a dot; other names are refused by iOS. What plain HTTP exposes is in [security.md](security.md#tls-and-plain-http) |

A sender has a list of addresses. Every payload goes to every address in the list, each signed with that address's own secret and sent with that address's own headers. What is set for one address is never sent to another.

## Signature

With a signing secret, every request carries:

```
X-Signature: sha256=<hex of HMAC-SHA256(key = secret, message = raw request body)>
```

- The key is the secret as text, in UTF-8 bytes. A secret that looks like hex or base64 is still text: do not decode it.
- The message is the body exactly as it arrived, byte for byte.
- The hex is lowercase and always 64 characters.
- The signature covers the body only. Not the URL, not the headers, not the time.

A receiver that has a secret computes the HMAC over the raw body before parsing (R1): JSON that was parsed and serialised again has another key order and number format, and no longer matches. It compares `sha256=` followed by the hex with the whole header value, in constant time, so a missing header and a header without the prefix are a mismatch (R2). On a mismatch it responds with `401` and uses nothing from the body (R3). No `WWW-Authenticate` header is needed: the apps do not read it.

The example request above is signed with the secret `4f6b1c9e2a7d8053b1e6c4a97f20d3e8`. In Python:

```python
import hashlib, hmac
from typing import Optional

def signature_is_valid(secret: str, body: bytes, presented: Optional[str]) -> bool:
    if not presented or not presented.isascii():
        return False
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, presented)
```

The first check keeps a missing header, or one with bytes outside ASCII, from raising an error that a framework turns into a `500` or even a `200`.

Without a secret in the app there is no `X-Signature`, and a receiver can only tell the sender by a custom header or by the address. A receiver SHOULD require a secret (R15). A short or typed secret can be guessed offline from one captured request, so use a generated one of 32 random bytes (R27, S9): both apps have a **Generate** button that makes one, and [pairing](pairing.md) always carries a generated one. A sender SHOULD warn about a typed secret shorter than 32 characters and still accepts it (S14).

The signature has no timestamp or nonce and does not cover the URL, so a captured request can be sent again and still verifies. What that means, and what it does not, is in [security.md](security.md#replay). More test input is in [vectors/](../vectors/), and working code in [receivers/](../receivers/).

## Parsing the body

This section is the parsing contract: the one place that says what a receiver does with the bytes of a body. Its rules are R29, R30, R39 and R42 for a receiver and S10, S18 and S20 for a sender, and [malformed.json](../vectors/README.md#bodies-no-sender-writes) is its test input. Every one of them is a MUST: a receiver stores nothing from a body the table refuses, whatever its parser would make of it. The `400` it answers with is the SHOULD inside R29, R39 and R42.

The body is one JSON object in UTF-8, as [RFC 8259](https://www.rfc-editor.org/rfc/rfc8259) defines JSON (S1). A sender writes no byte order mark, no token JSON does not have, no string that is not valid Unicode and no number beyond a double (S10), nests its arrays and objects at most 32 levels deep (S18), and writes no member name twice in one object (S20). A receiver verifies the signature over the bytes as they arrived and then parses them just as strictly (R29, R39, R42), so that every receiver gives the same answer to the same bytes. And it always gives one: whatever a body holds, a request that was read gets an HTTP status, never a closed connection and never a receiver that stopped (R39). After `401` for a signature that does not match, that status is `400` for a body this table refuses and `2xx` for every other.

| Body | What a receiver does |
|---|---|
| A JSON object | Reads it |
| Starts with a UTF-8 byte order mark, the bytes `EF BB BF` | MAY skip the mark and read what follows; the [reference receivers](../receivers/) do, and respond with `2xx`. A receiver that does not skip it responds with `400`. The signature covers the mark either way |
| Bytes that are not UTF-8 | Stores nothing and responds with `400` (R29) |
| `NaN`, `Infinity`, `-Infinity`, or anything else JSON does not have: a comment, a trailing comma, a single-quoted string | Stores nothing and responds with `400` (R29) |
| A string that is not valid Unicode: a lone surrogate such as `"\ud800"`, in a value or in a key | Stores nothing and responds with `400` (R29) |
| A number that no finite double holds, such as `1e400` or `-1e400` | Stores nothing and responds with `400` (R29) |
| Arrays and objects nested deeper than 64 levels | Stores nothing and responds with `400` (R39) |
| An object with the same member name twice, at any level, such as `{"sequence":7,"sequence":9}` | Stores nothing and responds with `400` (R42) |
| JSON that is not an object: an array, a string, a number | Stores nothing, and MAY respond with `400` |
| `"protocol": null` | Reads it as a body without `protocol`, so as 1.x (R30) |
| A `sequence` that is not a whole number from 0 to 9007199254740991, such as `-1`, `1842.5`, `"1842"` or `9007199254740992` | Reads it as a body without `sequence` and applies the payload (R31) |
| A time that does not match the [grammar](payload.md#times), such as `"2026-12-01 06:12:00"` | Reads it as a missing time and applies the payload (R40) |
| A `protocol` with a major version other than `1` | Does not read it as 1.x (R11) and responds with `400` (R16). The reference receivers treat a `protocol` that is not a string, such as the number `2`, the same way |

What the three rows added in version 1.3 mean exactly:

- **A string that is not valid Unicode.** In a JSON string, an escape from `\ud800` to `\udbff` has to be followed at once by one from `\udc00` to `\udfff`, and an escape of the second kind never stands alone. `"\ud83d\ude00"` is one character. `"\ud800"` and `"\ude00"` are not text: they cannot be written as UTF-8, so they cannot be stored or handed on. The grammar of RFC 8259 lets them through and calls the result unpredictable; this protocol refuses them, in a value and in a key.
- **A number that no finite double holds.** `1e400` is valid JSON and no IEEE 754 double: a parser makes infinity, `null` or an error of it. A number whose value rounds to infinity as a double is refused like `Infinity` itself, also when it is written as an integer of several hundred digits. A number that only loses digits is fine: `12345678901234567890` and `1e-400` are read as the nearest double.
- **Levels of nesting.** The top-level object is level 1, an array or object directly inside it is level 2, and so on. Strings, numbers, `true`, `false` and `null` are not a level, so `{"steps":[{"count":412}]}` has 3. The deepest body of the apps, a `planned_exercise` with performance targets, has 9. A sender stays at or below 32 (S18). A receiver reads 64 and refuses a body with a 65th (R39), so it never refuses what a conforming sender wrote. Count the levels before or while parsing, not afterwards: a body of ten thousand `[` is small, and it is the parser, or the code that walks the parsed value, that runs out of stack.

The row added in the draft of version 1.4:

- **The same member name twice.** RFC 8259 says the names within an object should be unique, and that what a parser does when they are not is unpredictable: most keep the last value, some the first, some fail. Two receivers then read one signed body as two different payloads, and so do a forwarder and the store behind it: with `{"test":true,"sequence":7,"test":false}` the one sees a test ping and the other a payload to store. This protocol refuses such a body (R42), and a sender never writes one (S20). It holds for every object in the body, whether the receiver knows the field or not: the top-level object, a record, `metadata`, `_diagnostics`. Two names are the same when they are the same code points after their escapes are read, so `"a"` and `"\u0061"` are one name; `"a"` and `"A"` are two, and no Unicode normalisation is applied. The same name in two different objects, such as `uuid` in two records, is what every payload has.

Most JSON parsers are stricter or looser than this by default, so check yours:

- Python's `json.loads` accepts `NaN` and `Infinity`, reads `1e400` as `inf`, keeps a lone surrogate, and raises `RecursionError` on deep nesting. Pass `parse_constant` a function that raises and `parse_float` one that refuses a value that is not finite, refuse an integer that `float()` cannot hold, catch `RecursionError`, and decode the bytes with `body.decode("utf-8")` so that invalid UTF-8 raises too. A lone surrogate shows when the parsed value is written again: `json.dumps(value, ensure_ascii=False).encode("utf-8")` raises on one. It keeps the last value of a name that stands twice: pass `object_pairs_hook` a function that gets every name of an object in order and raises when one comes again.
- JavaScript's `JSON.parse` refuses `NaN`, but reads `1e400` as `Infinity` and keeps a lone surrogate, and `Buffer.toString("utf8")` replaces invalid bytes without an error. Decode with `new TextDecoder("utf-8", { fatal: true })`, and walk the parsed value once: `Number.isFinite` for every number, `isWellFormed()` for every string and key. It also keeps the last value of a name that stands twice, and nothing in the parsed value shows that there were two. Walk the text once before parsing, with the names of each open object in a set, or use a parser that reports every name; the [TypeScript reference receiver](../receivers/typescript/) shows one way.
- A parser that reads `NaN` or `1e400` stores a value that no other receiver, database or chart reads the same way, which is why R29 is a MUST.

The apps never send any of these bodies. A `400` here means the same as elsewhere: the payload stays queued for a week and is then dropped, see [Responses](#responses).

## Responses

A `2xx` status means delivered: `200`, `204` and every other `2xx` have the same effect. The response body is not read, with two exceptions: the response to a [test ping](#test-ping), and on Android the response of the one address that receives the `writeback` block of the optional [signed answer](answers.md).

| Status | Tried again at once | Afterwards |
|---|---|---|
| `2xx` | - | Delivered |
| `400`, `413`, `422` | No | The receiver refuses this payload, not every payload. It stays queued on the phone and is offered again later, while the payloads queued after it are sent anyway. After a week it is dropped |
| `401`, `403`, `404`, `410` and every other `4xx` | No | The receiver's setup is wrong. The payload stays queued and the queue stops there, so later payloads wait and arrive in order once it is fixed. iOS drops it after a week, see below |
| `408`, `429`, `5xx`, network errors, timeouts | Yes: 3 attempts in total, 1 second and then 2 seconds apart | Queued, and the queue stops there |
| `3xx` | A redirect on the same host is followed, see below | Any other `3xx` is a failed delivery: queued, and the queue stops there |

So the status a receiver chooses matters:

- Respond with `401` to a bad signature. The phone keeps the payload and the ones after it and delivers them all once the secret is right. Android keeps them until then. iOS drops a queued payload once it is older than a week and the receiver responded to its next attempt with a failure status, so on an iPhone a setup that stays wrong for more than a week loses data.
- Respond with `400`, `413` or `422` only when this payload will never be accepted. A body limit that is too low responds with `413` and loses data after a week.
- A signed body that is not a JSON object never comes from the apps. A receiver MAY respond to it with `400`, as the Home Assistant integration, the Stack and the [reference receivers](../receivers/) do.
- Respond with `5xx` or `429` when the receiver cannot take the payload now. The same week applies on iOS. A payload that got no response at all, because the receiver was unreachable, is kept on both platforms.

`Retry-After` is not read.

The queue on the phone, its limits and what they mean for ordering are in [behaviour.md](behaviour.md#the-outbox).

### Timeouts

The sender gives up after 10 seconds without progress: 10 to connect, 10 while sending, 10 waiting for the response. A receiver that takes longer gets the same payload again. Respond within a few seconds and do slow work after responding, or store the raw body first and process it later (R14).

### Several receivers

A payload counts as delivered when at least one address in the list accepted it. It is not queued again for the addresses that failed, so a receiver that is down while another one is up misses that payload. A [backfill](behaviour.md#backfill) fills such a gap.

When every address failed, the table above applies with one rule for mixed statuses: the payload is treated as refused (`400`, `413`, `422`) only when every address refused it. When one address refused it and another failed in any other way, such as `503`, the queue stops there, on both platforms.

## Redirects

A redirect is followed only on the same host: the same port, or `http` on port 80 moving up to `https` on port 443, at most 5 in a row. The same `POST` is sent to the new address, with the same body, signature and headers, also after a `301`, `302` or `303`.

A redirect to another host, or from `https` down to `http`, is not followed, because it would send the body, the signature and the user's headers to an address the user did not enter. A login proxy that redirects to its sign-in page therefore fails the delivery.

One exception: a Google Apps Script web app responds to the `POST` with a `302` to `script.googleusercontent.com` after it has already run. The apps count that as delivered and do not repeat the `POST`.

## Size and batching

One sync puts at most this many records of one type into one payload:

| Types | Records per payload |
|---|---|
| `heart_rate`, `steps`, `total_calories`, and on Android `speed`, `power`, `cycling_pedaling_cadence`, `steps_cadence` | 1000 |
| `heart_rate_variability`, `respiratory_rate`, and on Android `skin_temperature` | 500 |
| Every other type | 200 |

On Android the types that are sent one object per sample count samples but keep each Health Connect record whole, so the last record can take a payload past the cap.

A type with more waiting goes on in another payload of the same sync, up to 8 payloads in a row. The rest follows on the next sync. A [backfill](behaviour.md#backfill) sends as many payloads as its windows need. These limits are not covered by the version and can change (see [Versioning](README.md#versioning)).

A payload with every type at its cap is a few megabytes. A receiver SHOULD accept at least 10 MB per request, in the application and in any proxy in front of it; nginx allows 1 MB by default (R23). Everything before the signature check is open to anyone who can reach the address, so bound the body on the bytes actually read, not only on `Content-Length`, read it with a timeout, and check the signature before anything else is done with it. The apps always send `Content-Length`.

## Test ping

The apps send a test ping when the user asks for one and right after [pairing](pairing.md). It is an ordinary request, signed like any other when the address has a secret, with `"test": true` and no records:

```json
{
  "test": true,
  "message": "Test ping from Life Dashboard",
  "timestamp": "2026-12-01T12:00:00Z",
  "app_version": "1.36.0",
  "source": "health_connect",
  "writeback": { "answer": "body" }
}
```

A receiver stores no records, days or deletions from a test ping (R6). It verifies the signature and responds with `2xx`, or `401` when it does not match: that is how the user learns the address and the secret are right. A receiver can also use a validly signed ping to show the user that the phone is connected. `source` names the section of the app the ping tests: `health_connect` or `screen_time` on Android, `healthkit_ios` on iOS. `writeback` belongs to the [signed answer](answers.md), and a receiver that does not implement that ignores it.

The response to a test ping is read when the address has a secret. A receiver that does not implement the signed answer keeps three things out of its responses (R12): an `X-Signature` header, a `life_dashboard_signed` key, and a `life_dashboard` object with a `signed_body` key. The app would check such a response as a signed answer and fail the ping. Any other `2xx` response, with any body or none, passes. [answers.md](answers.md#how-the-app-checks-a-pings-answer) has the full check.

A test ping is never queued: when it fails, the user sees why and sends another.
