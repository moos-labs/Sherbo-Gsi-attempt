#!/usr/bin/env bash
# Refuse to write a line that carries a credential.
#
# README states it as a rule: credentials are "never in this repo, never in a log
# line". RULES E10 says secrets are vault-only. Until this file existed nothing
# enforced either sentence: loki.sh echoed every line it pushed, and a source that
# printed its own environment would have shipped the token into Loki and into the
# Actions log, where the run would still have been green.
#
# Two tests, both mechanical and both cheap:
#   1. the line contains the value of a secret variable this run actually holds;
#   2. the line matches a credential shape (a GitHub, Grafana Cloud or bearer token).
# A hit is a REJECT with exit 1 at the point of writing, so the leak cannot reach the
# stream at all.
#
# LLM-free: plain bash + grep.

# The variables whose values must never appear in a log line. Only names that are
# set are compared, so the guard is the same in every context.
SECRET_VARS="LOKI_WRITE_TOKEN LOKI_READ_TOKEN GRAFANA_FOLDER_TOKEN GRAFANA_QUERY_TOKEN GRAFANA_TOKEN"

# secret_leak <text> -> prints the reason and returns 0 when the text carries a secret
secret_leak() {
  local text="$1" v val
  for v in $SECRET_VARS; do
    val="${!v:-}"
    [ -z "$val" ] && continue
    case "$text" in
      *"$val"*) printf 'value of %s' "$v"; return 0 ;;
    esac
  done
  # credential shapes: ghp_/github_pat_ (GitHub), glc_/glsa_ (Grafana Cloud),
  # and an Authorization header value. Deliberately narrow: a 32-hex run id or a
  # challenge nonce must never trip this guard.
  if printf '%s' "$text" | grep -Eq '(ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|glc_[A-Za-z0-9+/=]{20,}|glsa_[A-Za-z0-9_]{20,}|Bearer [A-Za-z0-9._-]{24,})'; then
    printf 'a credential-shaped string'
    return 0
  fi
  return 1
}
