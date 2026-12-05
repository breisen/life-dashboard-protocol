# Python reference receiver

A minimal receiver for the Life Dashboard Protocol in one file, [receiver.py](receiver.py): Python 3.11 or newer, standard library only (`http.server`, `hmac`, `sqlite3`). It passes every case in [vectors/payloads.json](../../vectors/payloads.json) and is meant to be read and copied, not run in production as it is.

What it does with a POST:

1. Refuses a request without `Content-Length` (`411`), with a negative one (`400`) or one over 32 MB (`413`) before it reads the body, then reads the body in chunks, with the limits under [Slow and many connections](#slow-and-many-connections).
2. Checks `X-Signature` over the raw bytes with a constant-time compare. A missing or wrong signature gets `401`.
3. A body that is not JSON in UTF-8 (`NaN` and `Infinity` are not JSON), that is not an object, or whose `protocol` has a major version other than 1, gets `400`. A byte order mark in front is skipped, and `"protocol": null` is read as no `protocol`.
4. A test ping (`"test": true`) gets `200` and stores nothing. A heartbeat needs no case of its own: it has nothing to store.
5. Anything else is stored in SQLite and gets `200`, following the rules in [vectors/README.md](../../vectors/README.md#the-rules-that-decide-what-wins): deletions first, records by payload key and `uuid`, days by key and `date` with `daily_totals` merged per field, buckets by key and `bucket_start`, `sequence` deciding what a late payload may still change, a reinstall noticed by its `timestamp`, a deletion that keeps its `timestamp` so that a payload of an old install cannot undo it, and an iOS night or period that comes back under a new `uuid` replacing the older copy.

Every record and day keeps the `source` of the payload it came from, in the column `sender`: `health_connect`, `healthkit_ios`, `screen_time`, or the value of another sender. `Store.hrv()` reads heart rate variability as one series per method, by a record's `method` or else by that source.

The answer is `{}` without an `X-Signature` header: this receiver does not implement the optional [signed answer](../../spec/answers.md). It prints one line per request with the status, the size, the `source` and the number of records per key, never the values.

## Slow and many connections

Everything before the signature check is open to anyone who can reach the port, so it is bounded:

| Limit | Value | In `receiver.py` |
|---|---|---|
| The request line and the headers | 10 seconds in all | `HEAD_SECONDS` |
| The body | 60 seconds in all, 32 MB | `BODY_SECONDS`, `MAX_BODY` |
| One read from the socket | 10 seconds, as long as the apps wait | `READ_SECONDS` |
| Requests handled at once | 64; one more gets `503` at once, which the app tries again | `MAX_CONNECTIONS` |

A client that sends a byte now and then passes a timeout per read forever, which is why the head and the body have a deadline of their own. A connection carries one request and is closed after the answer. This keeps a handful of stalled connections from stopping the receiver; it is not a defence against a flood, which belongs to a reverse proxy or a firewall in front.

## Run

```sh
export LIFE_DASHBOARD_SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
echo "$LIFE_DASHBOARD_SECRET"    # the app needs the same one
python3 receivers/python/receiver.py
```

Options: `--host` (default `0.0.0.0`), `--port` (default `8765`), `--db` (default `life-dashboard.db`, created readable by you only). `--secret` works too, but other users of the machine can read it in the process list. A secret shorter than 16 characters is refused. `--state` prints what the database holds as JSON and exits, for [check_receiver.py](../../vectors/README.md#what-the-receiver-stores).

In the app, add `http://<this machine's address>:8765/` as a webhook address with that secret, or pair by QR code with a link built as in [pairing.md](../../spec/pairing.md#encoding):

```sh
python3 -c 'from urllib.parse import quote, urlencode; import os, sys; print("https://owen282000.github.io/life-dashboard-companion-app/pair#" + urlencode({"v": "1", "url": sys.argv[1], "secret": os.environ["LIFE_DASHBOARD_SECRET"], "name": "My receiver"}, quote_via=quote, safe=""))' http://192.168.1.10:8765/
```

Plain `http://` works for a receiver on your own network: on Android switch on plain HTTP (the pairing sheet offers it), and on an iPhone use the IP address or a `.local` name. Anything reachable from outside belongs behind https.

## Test

```sh
pip install -r receivers/python/requirements.txt
pytest receivers/python
```

[test_receiver.py](test_receiver.py) starts the receiver on a free port for every case in `vectors/payloads.json`, posts its requests over HTTP, checks each status and compares what is stored with the case's `state`. It also recomputes every valid signature, posts the requests of the integration's [answer vectors](../../vectors/answers/) to check that the statuses agree, checks the refusals before the body is read, and holds stalled connections open: 16 of them next to a request that is answered, one that is dropped at its deadline, and a full receiver that answers `503` at once.

## Left out

- **One phone per receiver.** `sequence` counts per install, so two phones posting to the same address would settle each other's days wrongly. Give each phone its own receiver and secret.
- **Records without a `uuid`** other than days and buckets are not stored.
- **Reconciling.** `deletions_unavailable` and `window_complete` are not acted on.
- **Counting.** It stores what arrives; it does not add up a night's stages or pick one night when two apps recorded it. [behaviour.md](../../spec/behaviour.md) says how.
- **Limits.** No rate limit and no authentication beyond the signature. The database is health data: keep the file private and back it up like one.
