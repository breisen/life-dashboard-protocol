# Transport

How a payload travels from the phone to a receiver: the HTTP request, the signature, what each response status does, retries, and how much a request can hold. What is in the body is in [payload.md](payload.md).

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
| Method | `POST`, to the URL as the user entered it |
| `Content-Type` | `application/json; charset=utf-8` from Android, `application/json` from iOS |
| Body | One JSON object, UTF-8, not compressed |
| `X-Signature` | `sha256=<lowercase hex>`, only when the user set a signing secret for this receiver |
| Other headers | Whatever the user added for this receiver, such as `Authorization`. A receiver added by [pairing](pairing.md) starts with none |
| TLS | `https://`. Plain `http://` only works after the user allows it on Android, and only to a home network address on iOS. Both apps can present a client certificate (mTLS) when the user installed one |

A sender has a list of receivers. Every payload goes to every receiver in the list, each signed with that receiver's own secret and sent with that receiver's own headers. What is set for one receiver is never sent to another.

## Signature

With a signing secret, every request carries:

```
X-Signature: sha256=<hex of HMAC-SHA256(key = secret, message = raw request body)>
```

- The key is the secret as text, in UTF-8 bytes. A secret that looks like hex or base64 is still text: do not decode it.
- The message is the body exactly as it arrived, byte for byte.
- The hex is lowercase and always 64 characters.
- The signature covers the body only. Not the URL, not the headers, not the time.

A receiver that has a secret:

1. MUST compute the HMAC over the raw body bytes, before parsing. JSON that was parsed and serialized again has another key order and number format, and no longer matches.
2. MUST compare `sha256=` followed by the hex with the whole header value, in constant time, and treat a missing header as a mismatch. A header without the `sha256=` prefix is a mismatch too: the apps always send it.
3. MUST reject a request whose signature does not match, with `401`, and use nothing from its body.

The example request above is signed with the secret `4f6b1c9e2a7d8053b1e6c4a97f20d3e8`. In Python:

```python
import hashlib, hmac

def signature_is_valid(secret: str, body: bytes, presented: str) -> bool:
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), presented.encode())
```

Without a secret in the app there is no `X-Signature`, and a receiver can only tell the sender by a custom header or by the URL. A receiver SHOULD require a secret. [Pairing](pairing.md) always sets one.

Because the signature has no timestamp or nonce, a captured request can be sent again and still verifies. The payload rules make that harmless: records are keyed on `uuid` and the rest is settled by `sequence`, see [behaviour.md](behaviour.md). More test input is in [vectors/](../vectors/), and working code in [receivers/](../receivers/).

## Responses

A `2xx` status means delivered. The response body is not read, with two exceptions: the answer to a [test ping](#test-ping), and on Android the answer of the one address that receives the `writeback` block of the optional [signed answer](answers.md).

| Status | Tried again at once | Afterwards |
|---|---|---|
| `2xx` | - | Delivered |
| `400`, `413`, `422` | No | The receiver refuses this payload, not every payload. It stays queued on the phone and is offered again later, while the payloads queued after it are sent anyway. After a week it is dropped |
| `401`, `403`, `404`, `410` and every other `4xx` | No | The receiver's setup is wrong. The payload stays queued and the queue stops there, so later payloads wait and arrive in order once it is fixed. iOS drops it after a week, see below |
| `408`, `429`, `5xx`, network errors, timeouts | Yes: 3 attempts in total, 1 second and then 2 seconds apart | Queued, and the queue stops there |
| `3xx` | A redirect on the same host is followed, see below | Any other `3xx` is a failed delivery: queued, and the queue stops there |

So the status a receiver chooses matters:

- Answer `401` to a bad signature. The phone keeps the payload and the ones after it and delivers them all once the secret is right. Android keeps them until then. iOS drops a queued payload once it is older than a week and the receiver answered its next attempt with a failure status, so on an iPhone a setup that stays wrong for more than a week loses data.
- Answer `400`, `413` or `422` only when this payload will never be accepted. A body limit that is too low answers `413` and loses data after a week.
- A signed body that is not a JSON object never comes from the apps. A receiver MAY answer it with `400`, as the Home Assistant integration, the Stack and the [reference receivers](../receivers/) do.
- Answer `5xx` or `429` when the receiver cannot take the payload now. The same week applies on iOS. A payload that got no answer at all, because the receiver was unreachable, is kept on both platforms.

`Retry-After` is not read.

The queue on the phone, its limits and what they mean for ordering are in [behaviour.md](behaviour.md#the-outbox).

### Timeouts

The sender gives up after 10 seconds without progress: 10 to connect, 10 while sending, 10 waiting for the response. A receiver that takes longer gets the same payload again. Respond within a few seconds and do slow work after responding, or store the raw body first and process it later.

### Several receivers

A payload counts as delivered when at least one receiver in the list accepted it. It is not queued again for the receivers that failed, so a receiver that is down while another one is up misses that payload. A [backfill](behaviour.md#backfill) fills such a gap.

## Redirects

A redirect is followed only on the same host: the same port, or `http` on port 80 moving up to `https` on port 443, at most 5 in a row. The same `POST` is sent to the new address, with the same body, signature and headers, also after a `301`, `302` or `303`.

A redirect to another host, or from `https` down to `http`, is not followed, because it would send the body, the signature and the user's headers to an address the user did not enter. A login proxy that redirects to its sign-in page therefore fails the delivery.

One exception: a Google Apps Script web app answers the `POST` with a `302` to `script.googleusercontent.com` after it has already run. The apps count that as delivered and do not repeat the `POST`.

## Size and batching

One sync puts at most this many records of one type into one payload:

| Types | Records per payload |
|---|---|
| `heart_rate`, `steps`, `total_calories`, and on Android `speed`, `power`, `cycling_pedaling_cadence`, `steps_cadence` | 1000 |
| `heart_rate_variability`, `respiratory_rate`, and on Android `skin_temperature` | 500 |
| Every other type | 200 |

On Android the types that are sent one object per sample count samples but keep each Health Connect record whole, so the last record can take a payload past the cap.

A type with more waiting goes on in another payload of the same sync, up to 8 payloads in a row. The rest follows on the next sync. A [backfill](behaviour.md#backfill) sends as many payloads as its windows need.

A payload with every type at its cap is a few megabytes. A receiver SHOULD accept at least 10 MB per request, in the application and in any proxy in front of it (nginx allows 1 MB by default).

## Test ping

The apps send a test ping when the user asks for one and right after [pairing](pairing.md). It is an ordinary request, signed like any other when the receiver has a secret, with `"test": true` and no records:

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

A receiver MUST NOT store anything from a test ping. Verify the signature and answer `2xx`, or `401` when it does not match: that is how the user learns the URL and the secret are right. `source` names the section of the app the ping tests: `health_connect` or `screen_time` on Android, `healthkit_ios` on iOS. `writeback` belongs to the [signed answer](answers.md), and a receiver that does not implement that ignores it.

The answer to a test ping is read when the receiver has a secret. A receiver that does not implement the signed answer MUST NOT put an `X-Signature` header on it, and SHOULD NOT use the keys `life_dashboard` or `life_dashboard_signed` in its body: the app would check them as a signed answer and fail the ping. Any other `2xx` answer, with any body or none, passes.

A test ping is never queued: when it fails, the user sees why and sends another.
