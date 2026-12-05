#!/bin/sh
# One signed request to a Life Dashboard Protocol receiver, with openssl and curl.
#
#     examples/curl/signed-request.sh [URL]
#
# The receiver holds the same secret. To try it against the Python reference receiver:
#
#     LIFE_DASHBOARD_SECRET=4f6b1c9e2a7d8053b1e6c4a97f20d3e8 python3 receivers/python/receiver.py --host 127.0.0.1
#
# The secret and the body are test values, the ones of the request in the README. Set
# LIFE_DASHBOARD_SECRET to sign with another secret.
set -eu

URL="${1:-http://127.0.0.1:8765/}"
SECRET="${LIFE_DASHBOARD_SECRET:-4f6b1c9e2a7d8053b1e6c4a97f20d3e8}"
BODY='{"timestamp":"2026-12-01T07:15:02Z","timezone":"Europe/Amsterdam","app_version":"1.36.0","source":"health_connect","sequence":1842,"steps":[{"count":412,"start_time":"2026-12-01T06:00:00Z","end_time":"2026-12-01T07:00:00Z","uuid":"eb52b2c4-e3f7-49f3-8f92-34ca86640305","source":"com.fitbit.FitbitMobile"}]}'

# X-Signature is sha256= and the lowercase hex of HMAC-SHA256 over the bytes of the body, with the
# secret as text for a key (S2). printf '%s' writes the body and nothing after it: echo would add a
# line break, and the signature would be over other bytes than the ones curl sends.
SIGNATURE=$(printf '%s' "$BODY" | openssl dgst -sha256 -hmac "$SECRET" | sed 's/^.* //')
echo "X-Signature: sha256=$SIGNATURE"

# --data-binary sends the bytes as they are; --data would take line breaks out of a body that has them.
curl -sS -i "$URL" \
  -H 'Content-Type: application/json' \
  -H "X-Signature: sha256=$SIGNATURE" \
  --data-binary "$BODY"
