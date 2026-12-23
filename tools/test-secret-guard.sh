#!/usr/bin/env bash
# Made-to-fail (#15): credential lines refused by loki_push before curl/echo;
# credential-shaped config keys refused by validate-config.sh by name.
set -uo pipefail
cd "$(dirname "$0")/.."
export JOB_LABEL=test LOKI_PUSH_URL=https://example.invalid/loki/api/v1/push
export LOKI_USER_ID=1 LOKI_WRITE_TOKEN="write-token-value-123" LOKI_READ_TOKEN="read-token-value-456"
curl() { echo "CURL-CALLED" >&2; printf '204'; }
# shellcheck disable=SC1091
source tools/loki.sh
fail=0
check_refused() { # label line secret-substring-that-must-not-appear
  local out
  out=$(loki_push github-runner "$2" /tmp/loki-test.out 2>&1) && { echo "FAIL $1: push passed"; fail=1; return; }
  case "$out" in *credential-in-line*) ;; *) echo "FAIL $1: not refused by name: $out"; fail=1;; esac
  case "$out" in *"$3"*) echo "FAIL $1: secret echoed"; fail=1;; esac
  case "$out" in *CURL-CALLED*) echo "FAIL $1: curl called"; fail=1;; esac
}
check_refused write-token-value "leak write-token-value-123 here" "write-token-value-123"
check_refused gh-shape "ghp_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA" "ghp_AAAA"
check_refused bearer-lower "Authorization: bearer aB3.aB3.aB3.aB3.aB3.aB3." "aB3.aB3"
out=$(loki_push github-runner "clean nonce=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa seq=1" /tmp/loki-test.out 2>&1) \
  || { echo "FAIL clean line refused: $out"; fail=1; }
# validator: nested credential key refused by name, value never echoed
jq '.grafana.token="should-not-appear-789"' attempt.config.json > /tmp/bad-config.json
out=$(bash tools/validate-config.sh /tmp/bad-config.json 2>&1) && { echo "FAIL validator passed credential key"; fail=1; }
case "$out" in *credential*token*) ;; *) echo "FAIL validator not by name: $out"; fail=1;; esac
case "$out" in *should-not-appear-789*) echo "FAIL validator echoed value"; fail=1;; esac
jq '.grafana.private_key="x" | .auth={}' attempt.config.json > /tmp/bad-config2.json
out=$(bash tools/validate-config.sh /tmp/bad-config2.json 2>&1) && { echo "FAIL validator passed private_key/auth container"; fail=1; }
case "$out" in *private_key*) ;; *) echo "FAIL validator private_key not by name: $out"; fail=1;; esac
case "$out" in *credential*auth*) ;; *) echo "FAIL validator auth container not by name: $out"; fail=1;; esac
LOKI_WRITE_TOKEN="sh0rt" check_refused short-write-token "line sh0rt here" "sh0rt"
bash tools/validate-config.sh attempt.config.json >/dev/null || { echo "FAIL validator refused clean config"; fail=1; }
[ "$fail" = 0 ] && echo "secret-guard ok"
exit "$fail"
