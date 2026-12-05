# A signed request with curl

One request to a receiver, made by hand: `openssl` computes the signature and `curl` sends it. [signed-request.sh](signed-request.sh) is the whole of it, with the body and the secret of the request in the [README](../../README.md).

```sh
export LIFE_DASHBOARD_SECRET=4f6b1c9e2a7d8053b1e6c4a97f20d3e8    # a test value: never give it to a phone
python3 receivers/python/receiver.py --host 127.0.0.1 &           # the Python reference receiver, on port 8765
examples/curl/signed-request.sh                                   # or with another address: signed-request.sh https://...
```

It prints the header it sends and the receiver's answer:

```
X-Signature: sha256=17d8ea4e5c6aed009898a5691aec226f02de9f4ab10ba156e7b8ecc6a84c4507
HTTP/1.0 200 OK
```

## The three lines that matter

```sh
SIGNATURE=$(printf '%s' "$BODY" | openssl dgst -sha256 -hmac "$SECRET" | sed 's/^.* //')
curl -i "$URL" -H 'Content-Type: application/json' -H "X-Signature: sha256=$SIGNATURE" --data-binary "$BODY"
```

- **The signature is over the bytes that are sent.** `printf '%s'` writes the body and nothing after it. `echo` adds a line break, and the signature is then over other bytes than the ones `curl` sends: the receiver answers `401`.
- **The key is the secret as text.** `-hmac "$SECRET"` uses the characters of the secret, also when they look like hex. Do not decode it.
- **`sha256=` and lowercase hex.** `openssl` prints the hex after a label; `sed` keeps the hex. The header is `sha256=` followed by it, and the receiver compares the whole value.
- **`--data-binary`, not `--data`.** `--data` takes line breaks out of a body that has them, after the signature was made.

Change one character of the body or of the secret and the answer is `401`. The rules are S1 and S2 for the sender and R1 to R3 for the receiver, in [Conformance](../../spec/README.md#conformance), and [transport.md](../../spec/transport.md#signature) explains them.

## How it is checked

[check_curl_example.sh](../../.github/scripts/check_curl_example.sh) starts the Python reference receiver, runs the script against it, and checks that the signature is the one above, that the answer is `200`, that the steps record is in the store, and that the same request signed with another secret gets `401`. CI runs it on every pull request, on Python 3.9.

```sh
.github/scripts/check_curl_example.sh
```
