#!/usr/bin/env bash
# The push path: which deadline fired, what it cost, and whether a retry saved it.
#
# Run 51231847740 step 3 failed 5.04 s after it started with one line: "REJECT: the log tee could
# not write line 1 to source 'github-runner'". The cause - the http code, the deadline that fired,
# the attempt count - was written to /tmp/log-tee-push.txt on the runner and never printed. That is
# the failure that stopped every control on that head, and it arrived with no diagnosis.
#
# So: the deadlines are named separately and the message says which one fired, a first push that
# fails and succeeds on retry must NOT red a step, a push that exhausts its attempts must red by
# name, and the tee must print the cause.
#
# usage: tools/test-loki-push.sh   (exit 0 = every case behaved)
set -uo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
bad=0
ok()  { echo "  ok   : $1"; }
miss(){ echo "  MISS : $1"; bad=1; }
check() { if [ "$2" = "$3" ]; then ok "$1"; else miss "$1"; echo "         expected: $2"; echo "         actual  : $3"; fi; }

# a curl whose behaviour is scripted per call: the plan file holds one line per attempt,
# "sleep:<s>" then "code:<http>", or "timeout:<s>" to sleep then exit 28
mkdir -p "$T/bin"
cat > "$T/bin/curl" <<'CURL'
#!/usr/bin/env bash
out=""; url=""; fmt=""
while [ $# -gt 0 ]; do
  case "$1" in
    -o) out="$2"; shift 2 ;;
    -w) fmt="$2"; shift 2 ;;
    --data-urlencode|--data-binary|-u|-H|--connect-timeout|--max-time|-X) shift 2 ;;
    -*) shift ;;
    *) url="$1"; shift ;;
  esac
done
n=$(cat "$PLAN_COUNTER" 2>/dev/null || echo 0); n=$((n + 1)); printf '%s' "$n" > "$PLAN_COUNTER"
line=$(sed -n "${n}p" "$PLAN_FILE")
[ -n "$line" ] || line="code:204"
# the write-out the caller reads: http_code time_connect time_appconnect time_total. The stub
# reports the PHASE it reached, because that is what the code must name, not how long it took:
#   timeout:<s>      nothing connected            time_connect 0
#   stall:<s>        TCP up, TLS never finished   time_connect >0, time_appconnect 0
#   stall-after:<s>  connected, no response       time_connect >0, time_appconnect >0
# the phase fields are printed only when the caller asked for them, so this same stub can drive
# the version of the code that had no phase timing - that is what makes the red-before-the-fix
# run a test of the deadline naming and not of the write-out format
phases() { case "$fmt" in *time_connect*) printf ' %s' "$@" ;; esac; }
case "$line" in
  err:*)         printf '%s\n' "${line#err:}" >&2; printf '000'; phases 0.000000 0.000000 0.000000; exit 6 ;;
  timeout:*)     sleep "${line#timeout:}";     printf '000'; phases 0.000000 0.000000 "${line#timeout:}"; exit 28 ;;
  stall:*)       sleep "${line#stall:}";       printf '000'; phases 0.003000 0.000000 "${line#stall:}"; exit 28 ;;
  stall-after:*) sleep "${line#stall-after:}"; printf '000'; phases 0.003000 0.008000 "${line#stall-after:}"; exit 28 ;;
  code:*)        [ -n "$out" ] && printf '{}' > "$out"; printf '%s' "${line#code:}"; phases 0.003000 0.008000 0.010000; exit 0 ;;
  *)             printf '204'; phases 0.003000 0.008000 0.010000; exit 0 ;;
esac
CURL
chmod +x "$T/bin/curl"

n_case=0
run_push() { # <plan lines...> ; prints loki_push's output, returns its status
  n_case=$((n_case + 1))
  local plan="$T/plan.$n_case" ctr="$T/counter.$n_case"
  printf '%s\n' "$@" > "$plan"
  : > "$ctr"
  PLAN_FILE="$plan" PLAN_COUNTER="$ctr" \
  PATH="$T/bin:$PATH" JOB_LABEL=fixture LOKI_PUSH_URL="${PUSH_URL:-http://shim.invalid/loki/api/v1/push}" \
  LOKI_USER_ID=user_7d21 LOKI_WRITE_TOKEN=tokw_4f81ba LOKI_READ_TOKEN=tokr_9c02de \
  LOKI_CONNECT_TIMEOUT_S="${CONNECT_S:-20}" LOKI_PUSH_MAX_TIME_S="${MAX_S:-30}" \
  LOKI_PUSH_ATTEMPTS="${ATTEMPTS:-3}" LOKI_PUSH_RETRY_SLEEP_S=0 \
  bash -c '. "'"$HERE"'/loki.sh"; loki_push github-runner "a line" /tmp/push.out' 2>&1
}

# 1. the happy path
CONNECT_S=20 MAX_S=30
out=$(run_push code:204); rc=$?
check "a first push that succeeds returns 0" "0" "$rc"
check "and says so with its attempt count" "1" "$(grep -c 'push http=204 attempts=1' <<<"$out")"

# 2. A FIRST PUSH THAT FAILS AND SUCCEEDS ON RETRY MUST NOT RED THE STEP. This is the case that
#    broke the run: a cold TLS handshake timed out once.
CONNECT_S=20 MAX_S=30
out=$(run_push timeout:0.1 code:204); rc=$?
check "a first attempt that times out and a second that succeeds returns 0" "0" "$rc"
check "and reports the attempt count, so the retry is visible rather than hidden" "1" "$(grep -c 'push http=204 attempts=2' <<<"$out")"

# 3. a connect deadline names itself and its value
CONNECT_S=5 MAX_S=30 CONNECT_S=7 MAX_S=30
out=$(run_push timeout:0.1 timeout:0.1 timeout:0.1); rc=$?
check "a connect timeout says connect, not max-time" "1" "$(grep -c 'connect-timed-out connect_s=7' <<<"$out")"
check "and does not print the max-time value, which is the wrong bound" "0" "$(grep -c 'max_time_s=' <<<"$out")"

# 4. a max-time deadline names itself and its value - the distinction the old message got wrong,
#    where a connect failure printed the max-time number
CONNECT_S=1 MAX_S=1 CONNECT_S=1 MAX_S=1
out=$(run_push stall-after:2 stall-after:2 stall-after:2); rc=$?
check "a max-time timeout says max-time and its value" "1" "$(grep -c 'request-timed-out max_time_s=1' <<<"$out")"

# 4b. STALL AFTER CONNECT. The socket is up and TLS is done, so the connect deadline was never
#     the one that fired; the request just never answered. It takes 0 s of a 30 s max-time, so
#     any rule that guesses the deadline from how long the attempt took calls this a connect
#     timeout - which is what the first version of this code did, and what this case exists to
#     catch. It must red on that version.
CONNECT_S=1 MAX_S=30
out=$(run_push stall-after:0.1 stall-after:0.1 stall-after:0.1); rc=$?
check "a stall after connect is request-timed-out, not connect-timed-out" "1" "$(grep -c 'request-timed-out max_time_s=30' <<<"$out")"
check "and it carries no connect_s=, because connect was never the problem" "0" "$(grep -c 'connect_s=' <<<"$out")"
check "and the same run does not call it a connect timeout anywhere" "0" "$(grep -c 'reason=connect-timed-out' <<<"$out")"

# 4c. a TLS stall is a CONNECT-phase stall even though the socket is up: time_connect > 0 and
#     time_appconnect 0. Named connect, because that is the deadline that fired.
CONNECT_S=9 MAX_S=30
PUSH_URL=https://shim.invalid/loki/api/v1/push
out=$(run_push stall:0.1 stall:0.1 stall:0.1); rc=$?
PUSH_URL=http://shim.invalid/loki/api/v1/push
check "a TLS stall names the connect deadline and its value" "1" "$(grep -c 'connect-timed-out connect_s=9' <<<"$out")"

# 4d. CURL'S OWN STDERR MUST REACH THE JOB LOG. The first version of the phase-timing change sent
#     curl's stderr to "$out.err" and nothing ever read it, which put the cause back in a file
#     nobody reads - the defect item 35 exists to remove, reintroduced while fixing it. It must
#     red on that version.
CONNECT_S=20 MAX_S=30
out=$(run_push err:could-not-resolve-host:loki.invalid err:could-not-resolve-host:loki.invalid err:could-not-resolve-host:loki.invalid); rc=$?
check "curl's stderr text is in the reason, not in a file" "1" "$(grep -c 'stderr=could-not-resolve-host:loki.invalid' <<<"$out")"
check "and the reason names the transport failure" "1" "$(grep -c 'reason=curl-error rc=6' <<<"$out")"

# 5. exhausting the attempts reds by name, with the attempt count and the reason
CONNECT_S=20 MAX_S=30
out=$(run_push timeout:0.1 timeout:0.1 timeout:0.1); rc=$?
check "a push that exhausts its attempts returns 1" "1" "$rc"
check "and names the attempts and the reason" "1" "$(grep -c 'REJECT: push failed source=github-runner attempts=3 reason=connect-timed-out' <<<"$out")"

# 6. a permanent http failure is not retried: retrying a 401 three times is three times the noise
CONNECT_S=20 MAX_S=30
out=$(run_push code:401 code:204 code:204); rc=$?
check "a 401 returns 1 without burning the retry budget" "1" "$rc"
check "and says it was not retried" "1" "$(grep -c 'reason=http-401 (permanent, not retried)' <<<"$out")"

# 7. a retryable http failure is retried
CONNECT_S=20 MAX_S=30
out=$(run_push code:503 code:204); rc=$?
check "a 503 is retried and the retry succeeds" "0" "$rc"

# --- 8. the tee prints the cause, which is the whole point of the item ------------------------
# log-tee.sh is driven with a failing loki_push stub, and the cause must appear on its output -
# not only in /tmp/log-tee-push.txt, which is where it went on the run that had no diagnosis.
printf 'timeout:0.1\n' > "$T/tee-plan"; : > "$T/tee-counter"
out=$(printf 'a line\nanother line\n' | \
      PATH="$T/bin:$PATH" PLAN_FILE="$T/tee-plan" PLAN_COUNTER="$T/tee-counter" \
      JOB_LABEL=fixture AUDIT_CONTROL=none \
      LOKI_PUSH_URL="http://shim.invalid/loki/api/v1/push" LOKI_USER_ID=user_7d21 LOKI_WRITE_TOKEN=tokw_4f81ba \
      LOKI_READ_TOKEN=tokr_9c02de LOKI_CONNECT_TIMEOUT_S=5 LOKI_PUSH_MAX_TIME_S=30 LOKI_PUSH_ATTEMPTS=1 \
      LOKI_PUSH_RETRY_SLEEP_S=0 SEQ_LOCK_TIMEOUT_S=5 \
      bash "$HERE/log-tee.sh" github-runner r1 2>&1)
if printf '%s' "$out" | grep -q 'LOKI PUSH FAILED REJECT: push failed source=github-runner attempts=1 reason=connect-timed-out'; then
  ok "the tee prints the cause on the job log, not only to a file: $(printf '%s' "$out" | grep -m1 'LOKI PUSH FAILED' | cut -c1-100)"
else
  miss "the tee did not print the cause: $(printf '%s' "$out" | head -3 | tr '\n' ' ' | cut -c1-120)"
fi

if [ "$bad" -ne 0 ]; then echo "LOKI PUSH TEST: a case did not behave"; exit 1; fi
echo "LOKI PUSH TEST: the deadline that fires is named, a saved retry does not red, an exhausted one does, and the tee prints the cause"
