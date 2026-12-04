<h1 align="center">Life Dashboard Protocol</h1>

<p align="center">
  <b>How a phone sends its health data and screen time to your own server: one signed JSON POST, written down so you can build on it.</b><br>
  From Health Connect on Android and Apple Health on iPhone, to any HTTPS endpoint. Version 1.0.0.
</p>

The Life Dashboard apps read steps, sleep, heart rate, workouts, weight and dozens of other types from the phone and post what changed to a URL the user enters. This repository is the specification of that request: the format, the signature and the rules a receiver follows. It describes what the apps send today.

## Who it is for

People who build their own receiver: a fitness app that wants a user's steps without a cloud account in between, a script that fills a database, a workflow in n8n or Node-RED, a dashboard. If you only want sensors in Home Assistant or graphs in Grafana, use one of the [implementations](#implementations) instead.

## In 30 seconds

The phone makes this request. Shortened to one record:

```
POST /life-dashboard HTTP/1.1
Content-Type: application/json; charset=utf-8
X-Signature: sha256=17d8ea4e5c6aed009898a5691aec226f02de9f4ab10ba156e7b8ecc6a84c4507

{"timestamp":"2026-12-01T07:15:02Z","timezone":"Europe/Amsterdam","app_version":"1.36.0","source":"health_connect","sequence":1842,"steps":[{"count":412,"start_time":"2026-12-01T06:00:00Z","end_time":"2026-12-01T07:00:00Z","uuid":"eb52b2c4-e3f7-49f3-8f92-34ca86640305","source":"com.fitbit.FitbitMobile"}]}
```

`X-Signature` is the HMAC-SHA256 of the body, as it arrived, under the secret the user and the receiver share. Here that secret is `4f6b1c9e2a7d8053b1e6c4a97f20d3e8`. To verify:

```python
import hashlib, hmac

def signature_is_valid(secret: str, raw_body: bytes, x_signature: str) -> bool:
    expected = "sha256=" + hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), x_signature.encode())
```

Then answer `204`, or `401` when it does not match. A receiver does four more things:

- It stores records keyed on `uuid`, because the same record can arrive again.
- It drops the records named in `deleted_records`.
- It ignores fields and record types it does not know.
- It stores nothing from a test ping, a request with `"test": true`.

That is a working receiver. The rest of the specification is the detail.

## Documents

To write a receiver, read Transport and Behaviour, look up the record types you need in Payload, and run your code against the test vectors.

- [Overview and versioning](spec/README.md): what the protocol is and how it changes
- [Transport](spec/transport.md): the request, the signature, statuses and retries
- [Payload](spec/payload.md): every key, type and unit
- [Behaviour](spec/behaviour.md): repeats, ordering, deletions, backfill
- [Platforms](spec/platforms.md): Android next to iOS
- [Pairing](spec/pairing.md): a link or QR code that hands the app your URL and secret
- [Answers](spec/answers.md): optional, a signed response back to the phone
- [JSON Schema](schema/payload.schema.json) for every request body
- [Test vectors](vectors/) to run your receiver against

## Implementations

Senders:

- [Life Dashboard for Android](https://github.com/owen282000/life-dashboard-companion-app): Health Connect and screen time
- [Life Dashboard for iPhone](https://github.com/owen282000/life-dashboard-companion-app-ios): Apple Health

Receivers:

- [Life Dashboard for Home Assistant](https://github.com/owen282000/life-dashboard-ha): sensors and long-term statistics
- [Life Dashboard Stack](https://github.com/owen282000/life-dashboard-stack): Postgres and Grafana, with Docker Compose or Helm
- [Reference receivers](receivers/) in Python and TypeScript: small, without dependencies, tested against the vectors. A place to start your own

Projects by others that are built on the protocol are in [ADOPTERS.md](ADOPTERS.md). Add yours with a pull request.

## Versioning

The specification follows semantic versioning: a minor version only adds optional fields and record types, and anything that could break a receiver is a major version. Version 1.0 matches Android app 1.36.0 and iOS app 1.15.0. See [spec/README.md](spec/README.md#versioning) and the [changelog](CHANGELOG.md).

## Licence

The specification text is licensed under [CC BY 4.0](LICENSE-docs). The schema, the test vectors and the code are licensed under [MIT](LICENSE).
