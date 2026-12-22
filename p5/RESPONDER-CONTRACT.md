# The responder plug-in point

An audit cycle is a question and an answer. The runner asks; something else answers. This
file is the whole contract for the something else, so a responder can be built outside this
workflow without changing a line of it.

**Decided (Moos, 2026-12-23 01:07 EET): the responder runs as a second GitHub workflow, and
its answer travels over GitHub, not Loki.** Its Loki credential is `logs:read` with a label
selector, so it has no Loki write capability at all; its only write is a GitHub token
limited to this repository. That makes "cannot write to the stream it answers from" a
property of the credential rather than of a code path.

The credential's label selector is `{source=~"github-runner|log agent audit"}` - the attempt's own streams. It must
include the audit stream, because that is where the challenge is read from; it is the
credential's read-only scope, not a selector, that stops the responder writing anything. A
selector that excluded the audit stream would stop the responder reading the question it is
asked. Moos settled this on 2026-12-23 01:27 EET.

The audit reads the answer from GitHub today. The responder that writes it is
`.github/workflows/p5-owner-log-agent.yml` with `tools/owner-responder.sh`, and its
credential is `LOKI_OWNER_READ_TOKEN`, minted 2026-12-23 from the access policy
`gsi-attempt-owner-read` (`logs:read` only, no expiry). Without it the workflow stops with
`OWNER_CREDENTIAL_MISSING` naming the secret, which is a different line from an auth error so
the first run after the token lands proves the token is what changed.

The token is 188 characters and a vault login's password field caps at 128, so it is stored in
the vault entry's **username** field: `tools vault fill --key username`. Filling `--key
password` finds nothing and looks like a broken token.

## Three outcomes, and a green that says which one it was

The owner answers with exactly one of three lines, because a green that cannot tell "answered"
from "nothing to do" is the defect this whole exercise is about:

| situation | line | exit |
| --- | --- | --- |
| no challenge in the window | `OWNER: idle - no open challenge` | 0 |
| a challenge existed and its 60 s window closed | `OWNER_MISSED_WINDOW nonce=<n> expired_s=<n>` | 1 |
| a challenge was open and answered | `OWNER: answered nonce=<n>` | 0 |

Idle is a legitimate state for a scheduled responder and must not read as a pass of anything.
A missed window is not idle: it means the responder was too slow, and it fails. The workflow
step echoes `owner step outcome: ...` with the same distinction, so the run summary carries it
too.

## Who wakes the owner

A 5-minute schedule cannot meet a 60-second window, so the audit workflow dispatches the owner
at each challenge it writes, with the nonce in the dispatch inputs. The owner is told only that
the nonce exists: it still reads the stream with its own `logs:read` credential and computes
the last 5 lines itself, and it refuses a nonce it cannot find rather than answering a
different question. **The trigger is the audit's; the answer is the owner's.** That is the
property independence rests on, and it is why the dispatch carries a nonce and nothing else.
If the dispatch fails, the cycle fails with `OWNER_DISPATCH_FAILED` rather than waiting out a
window nobody was asked about.

## Why the workflow cannot answer for itself

`tools/audit-responder.sh` is a control fixture. It refuses to start unless the run
declares one of the controls that exists to exercise it (`mismatch`, `timeout`, `leak`,
`producer`). For any other run - including `seam` and `none` - it exits with `REJECT` and
nothing inside the workflow can produce an `AUDIT ANSWER` line.

So a run that is not a control has no responder available to it at all. If nothing outside
answers, the run fails at the 60 s deadline naming `responder=none`. There is no fallback
path because there is no in-workflow responder present to fall back to. The `seam` control
exists to prove exactly that: it starts the fixture the same way every run does, the
fixture refuses by name, and the run then fails on the deadline.

That is structural, not a convention: the capability is absent, not merely discouraged.

## What the responder reads

The challenge, from the audit stream:

- stream selector: `{job="<the attempt's job label>", source="log agent audit"}`
- the line starts `AUDIT CHALLENGE `
- fields: `nonce=<32 hex>`, `last_n=5`, `challenge_ts_ns=<ns>`, `run=<run id>`,
  `cycle=<n>`, `sources=<comma-separated>`, `reply_by_epoch_s=<epoch seconds>`

## What the responder must do

For every source in `sources`, read the last 5 lines **as Grafana holds them at
`challenge_ts_ns`** - that is, with `end = challenge_ts_ns` - and answer with them,
unchanged and in order, oldest first.

The challenge instant is shared on purpose. Reading at "now" instead of at
`challenge_ts_ns` will make a truthful answer fail, because lines arrive in between. Use
the timestamp in the challenge, not the clock.

## What the responder writes

**A file on a results branch.** The responder commits `answers/<nonce>.json` to the branch
`answers`:

```json
{"nonce":"<the challenge nonce>","run":"<run id>","responder":"owner-log-agent","lines_json":{...}}
```

The audit reads it with the repository contents API and, if that read fails, stops the run
with `stop_reason=answer-fetch` - never `timeout`, so a GitHub problem can never read as a
dead capture.

**What the control fixture writes, and what the audit reads for a control only:** one line
to the audit stream, starting `AUDIT ANSWER `:

```
AUDIT ANSWER nonce=<the challenge's nonce> run=<run id> responder=<your name> lines_json=<json>
```

`lines_json` is a single-line JSON object mapping each source to its array of lines,
oldest first:

```
{"github-runner":["<oldest line>","...","<newest line>"]}
```

The nonce is the whole point of it: it comes from the challenge, it is 128 bits from the
OS, and an answer carrying any other nonce is not an answer to this question.

## What the verifier checks, and what it does not

It checks, per cycle:

1. **The producer contract** on every source: each line is `attempt start`, `HEARTBEAT` or
   `attempt end`, carrying `source=`, `run=` and a `seq=` that increases by exactly 1
   within a run. A line that does not continue the chain stops the run naming that line.
2. **The nonce** on the answer.
3. **Exact match** of `lines_json` against the same slice read by the verifier, source by
   source, line by line, order included.
4. **The 60 s window** from challenge to answer.

It does **not** check who the responder is. There is no authentication in the answer
today, which is why this file does not claim any: a responder that could reach the stream
could answer. Closing that is the open question, and the answer to it decides what gets
added to this contract.

## The failure modes, named

`stop_reason=` on the verdict line is one of:

| stop_reason | what happened |
|---|---|
| `producer-contract` | a line in a source stream is not one the producer wrote (`rule=shape` or `rule=seq`) |
| `timeout` | no answer inside 60 s - including when no responder exists at all |
| `nonce-mismatch` | an answer arrived for a different challenge |
| `empty-result` | a source had no lines at the instant the challenge named |
| `missing-line` | the answer has fewer lines than the source does |
| `extra-line` | the answer has more lines than the source does |
| `mismatch` | same count, different content |

Each one stops the run with exit 1 and prints both sides line by line.

## What is deliberately not here

- Where the responder runs.
- How it authenticates.
- Whether the verdict is read by anything other than the run log and the audit stream.
