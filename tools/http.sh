#!/usr/bin/env bash
# One HTTP call with a bounded retry, shared by the attempt scripts.
#
# Grafana Cloud answers 502/503/504 when its gateway cannot reach the instance for a
# moment. That is a transport hiccup, not a permission answer, so it is retried a
# bounded number of times and every attempt is printed. Anything else - including the
# last attempt of a real outage - is returned as-is, so a script can never turn a
# failing call into a green run.
#
# usage: code=$(http_call METHOD URL OUTFILE [extra curl args...])
http_call() {
  local method="$1" url="$2" out="$3"; shift 3
  local attempt code
  for attempt in 1 2 3 4; do
    code=$(curl -sS -o "$out" -w '%{http_code}' -X "$method" "$url" "$@" || echo 000)
    case "$code" in
      502|503|504)
        echo "retry: $method $url http=$code attempt=$attempt/4" >&2
        [ "$attempt" = "4" ] || sleep 5
        ;;
      *) printf '%s\n' "$code"; return 0 ;;
    esac
  done
  printf '%s\n' "$code"
}
