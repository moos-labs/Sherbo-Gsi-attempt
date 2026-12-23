#!/usr/bin/env bash
# Credential guard (#15): refuse a log line carrying a secret before it exists
# in the job log or in Loki. Sourced by loki.sh; secret_guard <line> returns 1
# with a named REJECT and never echoes the value.
# LLM-free: plain bash.

# secret_guard <line> -> 0 clean; 1 + "REJECT credential-in-line reason=..." if not.
secret_guard() {
  local line="$1" name value frag
  # value of any secret-named variable this run holds (each fragment line of a
  # multiline secret counts on its own)
  while IFS= read -r name; do
    value="${!name:-}"
    case "$(printf '%s' "$name" | tr '[:lower:]' '[:upper:]')" in
      *TOKEN*|*SECRET*|*PASSWORD*|*PASSWD*|*API_KEY*|*APIKEY*|*PRIVATE*|*CREDENTIAL*|*AUTH*) ;;
      *) continue ;;
    esac
    while IFS= read -r frag; do
      [ "${#frag}" -ge 8 ] || continue
      case "$line" in
        *"$frag"*) echo "REJECT credential-in-line reason=secret-env-value"; return 1 ;;
      esac
    done <<< "$value"
  done < <(compgen -e)
  # the Loki tokens themselves, however short
  for frag in "${LOKI_WRITE_TOKEN:-}" "${LOKI_READ_TOKEN:-}"; do
    [ -n "$frag" ] || continue
    case "$line" in
      *"$frag"*) echo "REJECT credential-in-line reason=secret-env-value"; return 1 ;;
    esac
  done
  # credential shapes, even when the value is not in this run's environment
  local re='gh[opusr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|glpat-[A-Za-z0-9_-]{15,}|glc_[A-Za-z0-9+/=_-]{20,}|AKIA[0-9A-Z]{16}|xox[baprs]-[A-Za-z0-9-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY( BLOCK)?-----|Bearer[[:space:]]+[A-Za-z0-9._~+/=-]{10,}'
  if printf '%s' "$line" | grep -Eqi "$re"; then
    echo "REJECT credential-in-line reason=credential-pattern"
    return 1
  fi
  return 0
}
