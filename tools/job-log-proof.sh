#!/usr/bin/env bash
# Fetch the GitHub job log of the audit job, and prove the stream carries it.
#
# Why this is a separate job and not a step. A job's own log is not readable from inside
# it: the API has the log only once the job has finished. So the proof that matters runs in
# a second job of the same run, after the audit job has ended, and compares the stream
# against the log GitHub actually kept for that job - not against a copy the run made of
# itself. That difference is the whole point: a run comparing its own capture with its own
# capture proves that the capture is self-consistent, not that GitHub received the lines.
#
# It prints one RUNNER LOG PROOF line with basis=github-job-log and scope=streamed-section,
# and exits non-zero when the stream is not that section line for line.
#
# LLM-free: plain bash + curl + jq + sed + awk.

set -uo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
. "$HERE/loki.sh"
. "$HERE/pins.sh"

SOURCE="${1:-github-runner}"
API="${GITHUB_API_URL:-https://api.github.com}"
REPO="${GITHUB_REPOSITORY:-}"
RUN="${GITHUB_RUN_ID:-}"
JOB_NAME="${AUDIT_JOB_NAME:-audit-cycles}"

if [ -z "${GITHUB_TOKEN:-}" ] || [ -z "$REPO" ] || [ -z "$RUN" ]; then
  echo "REJECT: GITHUB_TOKEN, GITHUB_REPOSITORY and GITHUB_RUN_ID must be set to fetch the job log"
  exit 1
fi

auth=(-H "Authorization: Bearer $GITHUB_TOKEN" -H "Accept: application/vnd.github+json")

code=$(curl -sS -o /tmp/github-jobs.json -w '%{http_code}' "${auth[@]}" \
  "$API/repos/$REPO/actions/runs/$RUN/jobs?per_page=100")
if [ "$code" != "200" ]; then
  echo "RUNNER LOG PROOF basis=github-job-log scope=none run=unknown source=$SOURCE lines_local=0 lines_stream=0 identical=false interleaved=false uncovered=0 extra=0 malformed=0 verdict=FAIL reason=job-list-http-$code"
  exit 1
fi
job_id=$(jq -r --arg n "$JOB_NAME" '[.jobs[] | select(.name == $n)] | last | .id // empty' /tmp/github-jobs.json)
if [ -z "$job_id" ]; then
  echo "RUNNER LOG PROOF basis=github-job-log scope=none run=unknown source=$SOURCE lines_local=0 lines_stream=0 identical=false interleaved=false uncovered=0 extra=0 malformed=0 verdict=FAIL reason=no-job-named-$JOB_NAME"
  exit 1
fi
echo "RUNNER LOG FETCH job=$JOB_NAME job_id=$job_id run=$RUN"

code=$(curl -sSL -o /tmp/github-job-raw.log -w '%{http_code}' "${auth[@]}" \
  "$API/repos/$REPO/actions/jobs/$job_id/logs")
if [ "$code" != "200" ]; then
  echo "RUNNER LOG PROOF basis=github-job-log scope=none run=unknown source=$SOURCE lines_local=0 lines_stream=0 identical=false interleaved=false uncovered=0 extra=0 malformed=0 verdict=FAIL reason=job-log-http-$code"
  exit 1
fi

# the runner prefixes every line with an ISO instant and a space. It is the only thing
# between the log GitHub kept and the line the run printed, and it is removed here rather
# than tolerated in the comparison.
sed -E 's/^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+Z ?//' /tmp/github-job-raw.log > /tmp/github-job-clean.log
echo "RUNNER LOG FETCH lines_in_job_log=$(wc -l < /tmp/github-job-clean.log | tr -d ' ')"

# the run id the audit printed, read out of the job log itself: the proof is about that log,
# so it must not depend on a second channel agreeing with it
RUN_ID=$(grep -oE 'run_id=p4-[0-9A-Za-z._-]+' /tmp/github-job-clean.log | sed -n '1p' | cut -d= -f2)
if [ -z "$RUN_ID" ]; then
  echo "RUNNER LOG PROOF basis=github-job-log scope=none run=unknown source=$SOURCE lines_local=0 lines_stream=0 identical=false interleaved=false uncovered=0 extra=0 malformed=0 verdict=FAIL reason=no-run-id-in-job-log"
  exit 1
fi
echo "RUNNER LOG FETCH run_id=$RUN_ID (read out of the job log)"

GITHUB_JOB_LOG=/tmp/github-job-clean.log bash "$HERE/log-proof.sh" "$SOURCE" "$RUN_ID" --github-job-log github-job-log
