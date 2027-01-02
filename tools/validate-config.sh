#!/usr/bin/env bash
# Validate an attempt config against the PLAN.md pins, with verdicts
# identical to clean/log_agent.py _validate_config (#126 parity corpus
# in clean/test_log_agent.py test_template_fidelity_125_126_127).
#
# Pinned invariants must be identical on every attempt: a value that
# must never change must not be editable per attempt. The template
# carries attempt, Grafana home (pinned pinkimpatiens2422/logs-prod-039,
# #125), sources, inspection gaps and the full embedded runtime_tests
# set (#127); run_id is not a template field (workflow RUN_ID).
#
# LLM-free: plain bash + jq. Reports every violation, one REJECT line
# each (same reject names as the clean validator), then exits 1.
set -uo pipefail

cfg="${1:-}"
if [ -z "$cfg" ]; then
  echo "REJECT: no config path given"
  echo "usage: validate-config.sh <attempt.config.json>"
  exit 2
fi
if [ ! -f "$cfg" ]; then
  echo "REJECT: config file not found: $cfg"
  exit 1
fi
if ! jq -e . "$cfg" >/dev/null 2>&1; then
  echo "REJECT: not valid JSON: $cfg"
  exit 1
fi

# ---- pinned invariants (PLAN.md) ----
PIN_LABELS="attempt job source"
PIN_HEARTBEAT_S="10"
PIN_HEARTBEAT_DEAD_S="15"
PIN_COUNTDOWN_FIRST="1"
PIN_COUNTDOWN_MIN="60"
PIN_COUNTDOWN_MAX="600"
PIN_LAST_N="5"
PIN_REPLY_TIMEOUT_S="180"
PIN_VERDICT="exact-match"
PIN_PUSH_URL="https://logs-prod-039.grafana.net/loki/api/v1/push"
PIN_QUERY_URL="https://logs-prod-039.grafana.net/loki/api/v1/query_range"
PIN_USER_ID="1929518"
RUNTIME_TESTS='["folder-readback","heartbeat-liveness","challenge-last5","stream-identity","owner-watch"]'

fails=0
reject() { echo "REJECT: $*"; fails=$((fails + 1)); }
jqok() { jq -e "$1" "$cfg" >/dev/null 2>&1; }

if ! jqok 'type == "object"'; then
  reject "config-not-object"
  echo "CONFIG REJECTED: $fails problem(s) in $cfg"; exit 1
fi

# _comment fields carry explanation, text only, at any depth
bad_comment=$(jq -r '[.. | objects | to_entries[]
  | select(.key | startswith("_comment"))
  | select((.value | type) != "string"
      and ((.value | type) != "array"
           or any(.value[]; type != "string")))] | length' "$cfg")
[ "$bad_comment" != "0" ] && reject "config-comment-shape"

# no credential-shaped key at any depth (#15) — refused by path name,
# value never echoed. Credentials are vault-only, never in a config.
while IFS= read -r key; do
  [ -z "$key" ] && continue
  reject "config-credential-key key=$key (credentials are vault-only)"
done < <(jq -r 'paths | map(tostring) as $p | select(any($p[]; startswith("_comment")) | not) | select($p[0:2] != ["control","auth"] and $p[0:3] != ["control","challenge","auth"] and $p[0:3] != ["emulation","control","auth"]) | select(any($p[]; test("^(token|secret|password|passwd|api_?key|private(_key)?|credential|auth)$|_(token|secret|password|passwd|api_?key|credential)$"; "i"))) | $p | join(".")' "$cfg")

# 1. nothing unknown, nothing restating an invariant
while IFS= read -r key; do
  [ -z "$key" ] && continue
  case "$key" in
    grafana|sources|inspection|attempt|runtime_tests|control|emulation|_comment*) ;;
    labels)            reject "config-unknown-key keys=$key invariant in config: labels (pinned: $PIN_LABELS)" ;;
    heartbeat_s)       reject "config-unknown-key keys=$key invariant in config: heartbeat_s (pinned: $PIN_HEARTBEAT_S)" ;;
    heartbeat_dead_s)  reject "config-unknown-key keys=$key invariant in config: heartbeat_dead_s (pinned: $PIN_HEARTBEAT_DEAD_S)" ;;
    countdown)         reject "config-unknown-key keys=$key invariant in config: countdown (pinned: first $PIN_COUNTDOWN_FIRST s, then random $PIN_COUNTDOWN_MIN-$PIN_COUNTDOWN_MAX s)" ;;
    audit)             reject "config-unknown-key keys=$key invariant in config: audit (pinned: last_n $PIN_LAST_N, reply window $PIN_REPLY_TIMEOUT_S s, stream 'log agent audit')" ;;
    verdict)           reject "config-unknown-key keys=$key invariant in config: verdict (pinned: $PIN_VERDICT)" ;;
    last_n)            reject "config-unknown-key keys=$key invariant in config: last_n (pinned: $PIN_LAST_N)" ;;
    reply_timeout_s)   reject "config-unknown-key keys=$key invariant in config: reply_timeout_s (pinned: $PIN_REPLY_TIMEOUT_S)" ;;
    *)                 reject "config-unknown-key keys=$key" ;;
  esac
done < <(jq -r 'keys[]' "$cfg")

# attempt name: leading alphanumeric, then [A-Za-z0-9 _.-]
if jqok 'has("attempt")'; then
  jqok '.attempt | type == "string"
        and test("^[A-Za-z0-9][A-Za-z0-9 _.-]*$")' \
    || reject "config-attempt-name attempt=$(jq -r '.attempt' "$cfg")"
fi

# 2. Grafana home: pinned stack (#125); datasource uid may vary and is
# verified live on that stack before any run proceeds
if jqok 'has("grafana")'; then
  if ! jqok '.grafana | type == "object"'; then
    reject "config-grafana-shape"
  else
    g_unknown=$(jq -r '[.grafana | keys[]
      | select(startswith("_comment") | not)]
      - ["push_url","query_url","user_id","datasource_uid"] | join(",")' "$cfg")
    [ -n "$g_unknown" ] && reject "config-grafana-unknown-key keys=$g_unknown"
    for pair in "push_url $PIN_PUSH_URL" "query_url $PIN_QUERY_URL" \
                "user_id $PIN_USER_ID"; do
      field="${pair%% *}"; pinned="${pair#* }"
      if jqok ".grafana | has(\"$field\")"; then
        got=$(jq -r ".grafana.$field | if type == \"string\" then . else \"<non-string>\" end" "$cfg")
        [ "$got" != "$pinned" ] && \
          reject "config-grafana-home field=$field pinned=$pinned"
      fi
    done
    if jqok '.grafana | has("datasource_uid")'; then
      jqok '.grafana.datasource_uid | type == "string"
            and test("^[A-Za-z0-9][A-Za-z0-9_.-]*$")' \
        || reject "config-datasource-uid uid=$(jq -r '.grafana.datasource_uid' "$cfg")"
    fi
  fi
fi

# 3. sources: "name" or {"name": ..., "plantable": bool}
nsrc=$(jq -r 'if (.sources|type)=="array" then (.sources|length) else 0 end' "$cfg")
if jqok 'has("sources")' && [ "${nsrc:-0}" = "0" ]; then
  reject "config-sources-empty (must be a non-empty array)"
else
  shape_bad=$(jq -r '[.sources[] | select(
      if type == "object" then
        (([keys[] | select(startswith("_comment") | not)]
          - ["name", "plantable"]) | length > 0)
      elif type == "string" then false
      else true end)] | length' "$cfg")
  [ "$shape_bad" != "0" ] && reject "config-source-shape entries=$shape_bad"
  name_bad=$(jq -r '[.sources[] | select(
      (if type == "object" then .name else . end)
      | type != "string"
        or (test("^[A-Za-z0-9][A-Za-z0-9 _.-]*$") | not))] | length' "$cfg")
  [ "$name_bad" != "0" ] && reject "config-source-name entries=$name_bad"
  plant_bad=$(jq -r '[.sources[] | select(type == "object"
      and has("plantable") and (.plantable | type != "boolean"))]
      | length' "$cfg")
  [ "$plant_bad" != "0" ] && reject "config-source-plantable entries=$plant_bad"
  names=$(jq -r '[.sources[] | if type == "object" then .name else . end
                  | select(type == "string")]' "$cfg")
  dup=$(jq -r 'group_by(.) | map(select(length > 1) | .[0]) | join(",")' <<<"$names")
  [ -n "$dup" ] && reject "config-source-duplicate name=$dup"
  audit_src=$(jq -r 'map(select(. == "log agent audit")) | length' <<<"$names")
  [ "$audit_src" != "0" ] && reject "config-source-is-audit-stream"
  # #128: only the primary source may be plantable (tee streams the
  # primary job log only); a plantable secondary rejects by name
  plantable_secondary=$(jq -r '[.sources[1:][] | select(
      if type == "string" then true
      elif type == "object" then
        (if has("plantable") then .plantable else true end) == true
      else false end)
      | if type == "object" then .name else . end] | join(",")' "$cfg")
  [ -n "$plantable_secondary" ] && reject "config-source-plantable-secondary name=$plantable_secondary"
fi

# 4. inspection gaps may only narrow the pinned 60-600s countdown
if jqok 'has("inspection")'; then
  if ! jqok '.inspection | type == "object"
      and (([keys[] | select(startswith("_comment") | not)]
            - ["challenge_gap_min_s", "challenge_gap_max_s"]) | length == 0)'; then
    reject "config-inspection-shape"
  else
    gaps_ok=$(jq -r '(if .inspection | has("challenge_gap_min_s")
                       then .inspection.challenge_gap_min_s else 60 end) as $lo
      | (if .inspection | has("challenge_gap_max_s")
         then .inspection.challenge_gap_max_s else 600 end) as $hi
      | if ($lo | type) == "number" and ($hi | type) == "number"
           and $lo == ($lo | floor) and $hi == ($hi | floor)
           and 60 <= $lo and $lo <= $hi and $hi <= 600
        then "yes" else "no" end' "$cfg")
    [ "$gaps_ok" != "yes" ] && reject "config-inspection-gaps outside pinned $PIN_COUNTDOWN_MIN-$PIN_COUNTDOWN_MAX s"
  fi
fi

# 5. embedded runtime tests: the full set, no subset/dup/unknown (#127)
if jqok 'has("runtime_tests")'; then
  if ! jqok '.runtime_tests | type == "array" and length > 0'; then
    reject "config-runtime-tests-empty"
  else
    rt_shape=$(jq -r '[.runtime_tests[] | select(type == "object"
        and (([keys[] | select(startswith("_comment") | not)] - ["name"])
             | length > 0))] | length' "$cfg")
    [ "$rt_shape" != "0" ] && reject "config-runtime-test-shape entries=$rt_shape"
    rt_names=$(jq -r '[.runtime_tests[]
      | if type == "object" then .name else . end]' "$cfg")
    rt_bad=$(jq -r --argjson full "$RUNTIME_TESTS" \
      '[.[] | select(. as $n | $full | index($n) | not)] | length' <<<"$rt_names")
    rt_dup=$(jq -r 'group_by(.) | map(select(length > 1)) | length' <<<"$rt_names")
    if [ "$rt_bad" != "0" ] || [ "$rt_dup" != "0" ]; then
      reject "config-runtime-test names=$(jq -rc . <<<"$rt_names")"
    fi
    rt_missing=$(jq -r --argjson full "$RUNTIME_TESTS" \
      '($full - .) | join(",")' <<<"$rt_names")
    [ -n "$rt_missing" ] && \
      reject "config-runtime-tests-missing missing=$rt_missing"
  fi
fi

# 5b. REQ-064 control channel (#495): declared shape only, auth is a
# credential name reference never a value, bounds only narrow pins
if jqok 'has("control")'; then
  if ! jqok '.control | type == "object"'; then
    reject "config-control-shape"
  else
    c_unknown=$(jq -r '[.control | keys[]
      | select(startswith("_comment") | not)]
      - ["enabled","route","fallback_route","host_pattern","auth",
         "heartbeat_max_gap_s","latency_bound_s","challenge"] | join(",")' "$cfg")
    [ -n "$c_unknown" ] && reject "config-control-unknown-key keys=$c_unknown"
    if jqok '.control | has("enabled")'; then
      jqok '.control.enabled | type == "boolean"' \
        || reject "config-control-enabled"
    fi
    jqok '((.control | has("route") | not)
            or .control.route == "tunnel-primary")
          and ((.control | has("fallback_route") | not)
            or .control.fallback_route == "signed-comment-fallback")' \
      || reject "config-control-route"
    if jqok '.control | has("host_pattern")'; then
      jqok '.control.host_pattern == "*.t.moos.sherbeeny.com"' \
        || reject "config-control-host-pattern pinned=*.t.moos.sherbeeny.com"
    fi
    if jqok '.control | has("auth")'; then
      jqok '.control.auth | type == "object"
            and (([keys[] | select(startswith("_comment") | not)])
                 == ["credential_name"])
            and (.credential_name | type == "string"
                 and test("^[A-Z][A-Z0-9_]*$") and (contains("\n") | not))' \
        || reject "config-control-auth want=credential_name-reference-only"
    fi
    if jqok '.control | has("heartbeat_max_gap_s")'; then
      jqok '.control.heartbeat_max_gap_s | type == "number"
            and . > 0 and . <= 15' \
        || reject "config-control-heartbeat-bound pinned-max=15"
    fi
    if jqok '.control | has("latency_bound_s")'; then
      jqok '.control.latency_bound_s | type == "number"
            and . > 0 and . < 1' \
        || reject "config-control-latency-bound pinned=sub-second"
    fi
    # REQ-065 control.challenge (#524): same names as clean validator
    if jqok '.control | has("challenge")'; then
      if ! jqok '.control.challenge | type == "object"'; then
        reject "config-control-challenge-shape"
      else
        ch_unknown=$(jq -r '[.control.challenge | keys[]
          | select(startswith("_comment") | not)]
          - ["enabled","route","fallback_route","auth",
             "answer_window_s","mirror"] | join(",")' "$cfg")
        [ -n "$ch_unknown" ] && reject "config-control-challenge-unknown-key keys=$ch_unknown"
        if jqok '.control.challenge | has("enabled")'; then
          jqok '.control.challenge.enabled | type == "boolean"' \
            || reject "config-control-challenge-enabled"
          jqok '(.control.challenge.enabled != false)
                or (.control.enabled != true)' \
            || reject "config-control-challenge-disabled"
        fi
        jqok '((.control.challenge | has("route") | not)
                or (.control.challenge.route == "control-channel-primary"))
              and ((.control.challenge | has("fallback_route") | not)
                or .control.challenge.fallback_route == "signed-comment-fallback")' \
          || reject "config-control-challenge-route"
        if jqok '.control.challenge | has("auth")'; then
          jqok '.control.challenge.auth | type == "object"
                and (([keys[] | select(startswith("_comment") | not)])
                     == ["credential_name"])
                and (.credential_name | type == "string"
                     and test("^[A-Z][A-Z0-9_]*$")
                     and . == "CHALLENGE_CHANNEL_SECRET"
                     and (contains("\n") | not))' \
            || reject "config-control-challenge-auth"
          jqok '(.control.challenge.auth.credential_name // "")
                != (if (.control.auth|type)=="object"
                    then (.control.auth.credential_name // "")
                    else "" end)' \
            || reject "config-control-challenge-auth"
        fi
        if jqok '.control.challenge | has("answer_window_s")'; then
          # jq cannot tell 180 from 180.0; clean validator rejects
          # float, so the raw token must be an integer literal too
          { jqok '.control.challenge.answer_window_s | type == "number"
                and . == floor and . >= 30 and . <= 180' \
            && grep -Eq '"answer_window_s"[[:space:]]*:[[:space:]]*[0-9]+[[:space:]]*[,}]' "$cfg"; } \
            || reject "config-control-challenge-window pinned-max=180"
        fi
        if jqok '.control.challenge | has("mirror")'; then
          jqok '.control.challenge.mirror == "grafana-audit-stream"' \
            || reject "config-control-challenge-mirror"
        fi
      fi
    fi
  fi
fi

# 5c. REQ-067 emulation layer (#546): multi-route, NO ROM; route enum
# simulator|redroid|android-emulator-kvm|qemu-tcg|blood-spike, default
# android-emulator-kvm x86_64, redroid arm64 probe-gated, qemu-tcg
# arm64 GSI-future fallback, simulator app/UI, blood-spike x86_64
# spike-only. Per-route image/snapshot/input/screenshot variables,
# invalid combos reject by name. Same reject names as clean.
if jqok 'has("emulation")'; then
  if ! jqok '.emulation | type == "object"
      and ((if has("resources") then .resources else {} end)
           | type == "object")
      and ((if has("boot") then .boot else {} end)
           | type == "object")
      and ((if has("control") then .control else {} end)
           | type == "object")
      and ((if has("logs") then .logs else {} end)
           | type == "object")
      and ((if has("image") then .image else {} end)
           | type == "object")
      and ((if has("snapshot") then .snapshot else {} end)
           | type == "object")
      and ((if has("input") then .input else {} end)
           | type == "object")
      and ((if has("screenshot") then .screenshot else {} end)
           | type == "object")
      and (((.resources | if type == "object" then . else {} end)
            | if has("display") then .display else {} end)
           | type == "object")'; then
    reject "config-emulation-shape"
  fi
  emu_json=$(jq -c '(.emulation | if type == "object" then . else {} end)
    | .resources = (if (.resources|type) == "object" then .resources else {} end)
    | .resources.display = (if (.resources.display|type) == "object"
        then .resources.display else {} end)
    | .boot = (if (.boot|type) == "object" then .boot else {} end)
    | .control = (if (.control|type) == "object" then .control else {} end)
    | .logs = (if (.logs|type) == "object" then .logs else {} end)
    | .image = (if (.image|type) == "object" then .image else {} end)
    | .snapshot = (if (.snapshot|type) == "object" then .snapshot else {} end)
    | .input = (if (.input|type) == "object" then .input else {} end)
    | .screenshot = (if (.screenshot|type) == "object" then .screenshot else {} end)' "$cfg")
  emuok() { jq -e "$1" <<<"$emu_json" >/dev/null 2>&1; }
  emu_unknown=$(jq -r '[([keys[] | select(startswith("_comment") | not)] - ["enabled","route","host_arch",
        "guest_arch","probe_required","resources","boot","control",
        "logs","image","snapshot","input","screenshot"])[],
      ((.resources | [keys[] | select(startswith("_comment") | not)] - ["vcpu","ram_mb","display"])[]
        | "resources.\(.)"),
      ((.resources.display | [keys[] | select(startswith("_comment") | not)] - ["width","height","dpi"])[]
        | "resources.display.\(.)"),
      ((.boot | [keys[] | select(startswith("_comment") | not)] - ["install_timeout_s","boot_timeout_s",
        "stability_window_s","guest_silence_bound_s"])[]
        | "boot.\(.)"),
      ((.control | [keys[] | select(startswith("_comment") | not)] - ["route","auth",
        "screen_latency_bound_ms"])[] | "control.\(.)"),
      ((.logs | [keys[] | select(startswith("_comment") | not)] - ["host_source","kernel_source",
        "logcat_source"])[] | "logs.\(.)"),
      ((.image | [keys[] | select(startswith("_comment") | not)] - ["name","version",
        "format"])[] | "image.\(.)"),
      ((.snapshot | [keys[] | select(startswith("_comment") | not)] - ["mode",
        "name"])[] | "snapshot.\(.)"),
      ((.input | [keys[] | select(startswith("_comment") | not)] - ["mode"])[] | "input.\(.)"),
      ((.screenshot | [keys[] | select(startswith("_comment") | not)] - ["mode"])[] | "screenshot.\(.)")] | join(",")' <<<"$emu_json")
  [ -n "$emu_unknown" ] && reject "config-emulation-unknown-key keys=$emu_unknown"
  if emuok 'has("enabled")'; then
    # #547/#550/#548/#549/#555 launchers; enabled=true only there
    emuok '(.enabled | type == "boolean")
          and (.enabled == false or (.route | IN("simulator",
                "qemu-tcg","android-emulator-kvm","redroid","blood-spike")))' \
      || reject "config-emulation-enabled pinned=simulator-qemu-kvm-redroid-blood-spike-only"
  fi
  if emuok 'has("route")'; then
    emuok '.route | IN("simulator","redroid",
            "android-emulator-kvm","qemu-tcg","blood-spike")' \
      || reject "config-emulation-route allowed=simulator,redroid,android-emulator-kvm,qemu-tcg,blood-spike"
  fi
  emuok '((has("route") and has("host_arch") and has("guest_arch")
          and (.route | IN("simulator","redroid",
                "android-emulator-kvm","qemu-tcg","blood-spike"))) | not)
        or ([.route,.host_arch,.guest_arch]
            | IN(["simulator","x86_64","x86_64"],
                 ["simulator","arm64","arm64"],
                 ["redroid","arm64","arm64"],
                 ["android-emulator-kvm","x86_64","x86_64"],
                 ["qemu-tcg","arm64","arm64"],
                 ["blood-spike","x86_64","x86_64"]))' \
    || reject "config-emulation-route-arch"
  if emuok 'has("probe_required")'; then
    emuok '(.probe_required | type == "boolean")
          and ((has("route") | not)
               or (.probe_required == (.route == "redroid")))' \
      || reject "config-emulation-probe-required pinned=redroid-only"
  fi
  emuok 'def intin(lo;hi): type == "number" and . == floor
          and . >= lo and . <= hi;
        ((.route // "") as $r
         | ({"simulator":2,"redroid":2,"android-emulator-kvm":4,
             "qemu-tcg":4,"blood-spike":1}[$r] // 4) as $vcap
         | ({"simulator":512,"redroid":512,
             "android-emulator-kvm":512,"qemu-tcg":512,
             "blood-spike":64}[$r] // 512) as $rfloor
         | ({"simulator":2048,"redroid":2048,
             "android-emulator-kvm":4096,"qemu-tcg":4096,
             "blood-spike":512}[$r] // 8192) as $rcap
         | ((.resources | has("vcpu") | not)
            or (.resources.vcpu | intin(1;$vcap)))
           and ((.resources | has("ram_mb") | not)
            or (.resources.ram_mb | intin($rfloor;$rcap))))
        and ((.resources.display | has("width") | not)
          or (.resources.display.width | intin(320;1440)))
        and ((.resources.display | has("height") | not)
          or (.resources.display.height | intin(480;2560)))
        and ((.resources.display | has("dpi") | not)
          or (.resources.display.dpi | intin(120;480)))' \
    || reject "config-emulation-resources"
  emuok 'def intin(lo;hi): type == "number" and . == floor
          and . >= lo and . <= hi;
        ((.boot | has("install_timeout_s") | not)
          or (.boot.install_timeout_s | intin(30;1800)))
        and ((.boot | has("boot_timeout_s") | not)
          or (.boot.boot_timeout_s | intin(30;3600)))
        and ((.boot | has("stability_window_s") | not)
          or (.boot.stability_window_s | intin(60;3600)))
        and ((.boot | has("guest_silence_bound_s") | not)
          or (.boot.guest_silence_bound_s | intin(10;300)))
        and (((.boot | has("install_timeout_s")
               and has("boot_timeout_s")) | not)
          or (.boot.install_timeout_s | intin(30;1800) | not)
          or (.boot.boot_timeout_s | intin(30;3600) | not)
          or (.boot.install_timeout_s <= .boot.boot_timeout_s))' \
    || reject "config-emulation-boot-bounds"
  if emuok '.control | has("route")'; then
    emuok '.control.route == "control-channel-primary"' \
      || reject "config-emulation-control-route"
  fi
  if emuok '(.control | has("auth"))
            or (.control | has("screen_latency_bound_ms"))'; then
    { emuok 'def intin(lo;hi): type == "number" and . == floor
              and . >= lo and . <= hi;
            ((.control | has("auth") | not)
              or (.control.auth | type == "object"
                  and (([keys[] | select(startswith("_comment")
                        | not)]) == []
                       or ([keys[] | select(startswith("_comment")
                            | not)]) == ["credential_name"])
                  and ((has("credential_name") | not)
                       or .credential_name
                          == "EMULATION_GUEST_SECRET")))
            and ((.control | has("screen_latency_bound_ms") | not)
              or (.control.screen_latency_bound_ms
                  | intin(100;30000)))' \
      && jqok 'def cred: if type == "object"
                  then (.auth | if type == "object"
                        then (.credential_name // "") else "" end)
                  else "" end;
                ((.emulation.control | cred) as $emu
                 | $emu == "" or ($emu != (.control | cred)
                    and $emu != ((.control
                      | if type == "object" then .challenge
                        else {} end) | cred)))'; } \
      || reject "config-emulation-control-auth want=EMULATION_GUEST_SECRET-reference-only-separate"
  fi
  if ! jq -e '
      (((.logs | has("host_source")) | not)
        or .logs.host_source == "emulator")
      and (((.logs | has("kernel_source")) | not)
        or .logs.kernel_source == "guest-kernel")
      and (((.logs | has("logcat_source")) | not)
        or .logs.logcat_source == "guest-logcat")' \
      <<<"$emu_json" >/dev/null 2>&1; then
    reject "config-emulation-logs-source"
  fi
  # #551: guest sources plantable=false when emulation enabled
  if jqok '.emulation.enabled == true' && jq -e '
      [.sources[]? | select(
        ((type == "string" and (. == "emulator"
           or . == "guest-kernel" or . == "guest-logcat"))
         or (type == "object" and (.plantable // true) == true
           and (.name == "emulator" or .name == "guest-kernel"
                or .name == "guest-logcat"))))] | length > 0' \
      "$cfg" >/dev/null 2>&1; then
    reject "config-emulation-logs-source guest-plantable=false"
  fi
  emuok '(.route // "") as $route | def vars: {"simulator":["robolectric-android-all",["jar"]],
      "redroid":["redroid-android13",["container-image"]],
      "android-emulator-kvm":["google-atd-api35",["system-image"]],
      "qemu-tcg":["minimal-linux",["raw","qcow2"]],
      "blood-spike":["bloodsim-apk",["apk"]]}[$route];
    ((.image | has("name") | not)
      or ((.image.name | type == "string")
          and ((vars | not) or .image.name == vars[0])))
    and ((.image | has("format") | not)
      or ((.image.format | type == "string")
          and ((vars | not) or (.image.format | IN(vars[1][])))))
    and ((.image | has("version") | not)
      or ((.image.version | type == "string")
          and ((.image.version | ascii_downcase)
               | IN("latest","stable","nightly","current","edge",
                    "main","master","dev","development","release",
                    "canary","beta","alpha","testing","unstable",
                    "snapshot","head","trunk","default","prod",
                    "production") | not)
          and (.image.version | contains("\n") | not)
          and (.image.version
               | test("^[A-Za-z0-9][A-Za-z0-9._-]*$"))))
    and ((.enabled != true or $route != "blood-spike")
         or .image.version == "v0.7.0-beta.2")' \
    || reject "config-emulation-image"
  emuok '(.route // "") as $route | def modes: {"simulator":["none"],"redroid":["none"],
      "android-emulator-kvm":["quick-boot","none"],
      "qemu-tcg":["savevm","none"],
      "blood-spike":["cow","none"]}[$route];
    ((.snapshot | has("mode") | not)
      or ((.snapshot.mode | type == "string")
          and ((modes | not) or (.snapshot.mode | IN(modes[])))))
    and ((.snapshot | has("name") | not)
      or ((.snapshot.name | type == "string")
          and (.snapshot.name | contains("\n") | not)
          and (.snapshot.name
               | test("^[A-Za-z0-9][A-Za-z0-9._-]*$"))))
    and (((.snapshot | has("mode") and has("name")) | not)
      or ((.snapshot.mode == "none")
          == (.snapshot.name == "none")))' \
    || reject "config-emulation-snapshot"
  emuok '(.route // "") as $route | def modes: {"simulator":["semantic"],"redroid":["adb","scrcpy"],
      "android-emulator-kvm":["grpc","adb"],
      "qemu-tcg":["serial","adb"],
      "blood-spike":["mcp","adb-wire"]}[$route];
    ((.input | has("mode") | not)
      or ((.input.mode | type == "string")
          and ((modes | not) or (.input.mode | IN(modes[])))))' \
    || reject "config-emulation-input"
  emuok '(.route // "") as $route | def modes: {"simulator":["semantic-tree"],
      "redroid":["adb-screencap","scrcpy"],
      "android-emulator-kvm":["grpc","adb-screencap"],
      "qemu-tcg":["none","screendump"],
      "blood-spike":["semantic"]}[$route];
    ((.screenshot | has("mode") | not)
      or ((.screenshot.mode | type == "string")
          and ((modes | not) or (.screenshot.mode | IN(modes[])))))' \
    || reject "config-emulation-screenshot"
fi

# 6. no template field is default-filled (#216): absent top/grafana/
# inspection fields and a source without plantable reject by name,
# identical to clean/log_agent.py config-missing-field.
while IFS= read -r field; do
  [ -z "$field" ] && continue
  reject "config-missing-field field=$field"
done < <(jq -r '
  def obj(k): if type == "object" and (.[k] | type) == "object"
              then .[k] else null end;
  def miss(node; fields; prefix):
    if node == null then empty
    else ((fields - (node | keys))[] | "\(prefix)\(.)") end;
  ((["attempt","grafana","sources","inspection","runtime_tests",
     "control","emulation"] - keys)[]),
  miss(.emulation | if type == "object" then . else null end;
       ["enabled","route","host_arch","guest_arch","probe_required",
        "resources","boot","control","logs","image","snapshot",
        "input","screenshot"]; "emulation."),
  miss(obj("emulation") | obj("resources");
       ["vcpu","ram_mb","display"]; "emulation.resources."),
  miss(obj("emulation") | obj("resources") | obj("display");
       ["width","height","dpi"]; "emulation.resources.display."),
  miss(obj("emulation") | obj("boot");
       ["install_timeout_s","boot_timeout_s","stability_window_s",
        "guest_silence_bound_s"]; "emulation.boot."),
  miss(obj("emulation") | obj("control");
       ["route","auth","screen_latency_bound_ms"];
       "emulation.control."),
  miss(obj("emulation") | obj("control") | obj("auth");
       ["credential_name"]; "emulation.control.auth."),
  miss(obj("emulation") | obj("logs");
       ["host_source","kernel_source","logcat_source"];
       "emulation.logs."),
  miss(obj("emulation") | obj("image");
       ["name","version","format"]; "emulation.image."),
  miss(obj("emulation") | obj("snapshot");
       ["mode","name"]; "emulation.snapshot."),
  miss(obj("emulation") | obj("input"); ["mode"]; "emulation.input."),
  miss(obj("emulation") | obj("screenshot"); ["mode"];
       "emulation.screenshot."),
  miss(obj("control");
       ["enabled","route","fallback_route","host_pattern","auth",
        "heartbeat_max_gap_s","latency_bound_s","challenge"];
       "control."),
  miss(obj("control") | obj("challenge");
       ["enabled","route","fallback_route","auth",
        "answer_window_s","mirror"]; "control.challenge."),
  miss(obj("grafana");
       ["push_url","query_url","user_id","datasource_uid"];
       "grafana."),
  miss(obj("inspection");
       ["challenge_gap_min_s","challenge_gap_max_s"];
       "inspection."),
  (if (.sources|type)=="array" then
     (.sources | to_entries[]
      | select((.value|type)=="string"
               or ((.value|type)=="object"
                   and (.value | has("plantable") | not)))
      | "sources.\(.key).plantable") else empty end)' "$cfg")

if [ "$fails" -ne 0 ]; then
  echo "CONFIG REJECTED: $fails problem(s) in $cfg"
  exit 1
fi
echo "CONFIG OK: $cfg (invariants pinned: labels '$PIN_LABELS', heartbeat ${PIN_HEARTBEAT_S}s/${PIN_HEARTBEAT_DEAD_S}s dead, countdown ${PIN_COUNTDOWN_FIRST}s then ${PIN_COUNTDOWN_MIN}-${PIN_COUNTDOWN_MAX}s, last_n $PIN_LAST_N, window ${PIN_REPLY_TIMEOUT_S}s, verdict $PIN_VERDICT)"
