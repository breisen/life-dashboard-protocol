# Python reference receiver

A minimal receiver for the Life Dashboard Protocol in one file, [receiver.py](receiver.py): Python 3.9 or newer, standard library only (`http.server`, `hmac`, `sqlite3`). It is the smallest thing that handles every case in [vectors/payloads.json](../../vectors/payloads.json), meant to be read and copied, not run in production as it is.

What it does with a POST:

1. Reads the raw body and checks `X-Signature` over those bytes with a constant-time compare. A missing or wrong signature gets `401`.
2. A body that is not a JSON object gets `400`.
3. A test ping (`"test": true`) gets `200` and stores nothing.
4. Anything else is stored in SQLite and gets `200`: deletions first, then records by payload key and `uuid`, then days (`daily_totals`, `screen_time`, `activity_rings`) by key and `date`. `sequence` decides what a late payload may still change, as in [vectors/README.md](../../vectors/README.md#payloadsjson).

The answer is `{"ok": true}` without an `X-Signature` header: this receiver does not implement the optional [signed answer](../../spec/answers.md).

## Run

```sh
python3 receivers/python/receiver.py --secret "$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
```

Options: `--host` (default `0.0.0.0`), `--port` (default `8765`), `--db` (default `life-dashboard.db`). Note the secret it was started with: the app needs the same one.

In the app, add `http://<this machine's address>:8765/` as a webhook address with that secret, or pair by QR code with a link built as in [pairing.md](../../spec/pairing.md#encoding):

```sh
python3 -c 'from urllib.parse import quote, urlencode; import sys; print("https://owen282000.github.io/life-dashboard-companion-app/pair#" + urlencode({"v": "1", "url": sys.argv[1], "secret": sys.argv[2], "name": "My receiver"}, quote_via=quote, safe=""))' http://192.168.1.10:8765/ YOUR_SECRET
```

Plain `http://` works for a receiver on your own network: on Android switch on plain HTTP (the pairing sheet offers it), and on an iPhone use the IP address or a `.local` name. Anything reachable from outside belongs behind https.

## Test

```sh
pip install pytest
pytest receivers/python
```

[test_receiver.py](test_receiver.py) starts the receiver on a free port for every case in `vectors/payloads.json`, posts its requests over HTTP, checks each status and compares what is stored with the case's `state`. It also recomputes every valid signature, and posts the requests of the integration's [answer vectors](../../vectors/answers/) to check that the statuses agree.

## Left out

- **One phone per receiver.** `sequence` counts per install, so two phones posting to the same address would settle each other's days wrongly. Give each phone its own address or its own database.
- **Buckets** (objects with `bucket_start`, see [payload.md](../../spec/payload.md#buckets)) and records without a `uuid` other than days are not stored.
- **Reconciling.** `deletions_unavailable` and `window_complete` are not acted on, and an iOS deletion of a sleep stage (`stages[].uuid`) changes nothing until the night is sent again.
- **Limits.** Bodies up to 32 MB, no rate limit, no authentication beyond the signature.
