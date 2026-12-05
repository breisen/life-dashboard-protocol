#!/bin/sh
# Runs examples/curl/signed-request.sh against the Python reference receiver and checks what comes
# back: the signature the README prints, 200, the record in the store, and 401 for another secret.
#
#     .github/scripts/check_curl_example.sh
#
# Needs python3, openssl and curl. PYTHON names another interpreter.
set -eu

cd "$(dirname "$0")/../.."
PYTHON="${PYTHON:-python3}"
PORT="${PORT:-8765}"
SECRET=4f6b1c9e2a7d8053b1e6c4a97f20d3e8
SIGNATURE=17d8ea4e5c6aed009898a5691aec226f02de9f4ab10ba156e7b8ecc6a84c4507
RECORD=eb52b2c4-e3f7-49f3-8f92-34ca86640305
WORK=$(mktemp -d)

LIFE_DASHBOARD_SECRET=$SECRET "$PYTHON" receivers/python/receiver.py --host 127.0.0.1 --port "$PORT" --db "$WORK/receiver.db" &
RECEIVER=$!
trap 'kill "$RECEIVER" 2>/dev/null || true; wait "$RECEIVER" 2>/dev/null || true; rm -rf "$WORK"' EXIT

# Until the receiver answers: a GET stores nothing.
tries=0
until curl -s -o /dev/null "http://127.0.0.1:$PORT/"; do
  tries=$((tries + 1))
  if [ "$tries" -gt 50 ]; then
    echo "The receiver did not start."
    exit 1
  fi
  sleep 0.2
done

fail() {
  echo "FAIL: $1"
  exit 1
}

examples/curl/signed-request.sh "http://127.0.0.1:$PORT/" > "$WORK/answer.txt"
cat "$WORK/answer.txt"
echo
grep -q "^X-Signature: sha256=$SIGNATURE\$" "$WORK/answer.txt" || fail "the signature is not the one the README prints"
grep -q '^HTTP/1\.[01] 200' "$WORK/answer.txt" || fail "the receiver did not answer 200"
"$PYTHON" receivers/python/receiver.py --db "$WORK/receiver.db" --state | grep -q "$RECORD" || fail "the steps record is not in the store"

LIFE_DASHBOARD_SECRET=another-secret-than-the-receiver-has examples/curl/signed-request.sh "http://127.0.0.1:$PORT/" > "$WORK/refused.txt"
grep -q '^HTTP/1\.[01] 401' "$WORK/refused.txt" || fail "a request signed with another secret did not get 401"

echo "The signed curl example: 200 with the signature of the README, the record stored, and 401 for another secret."
