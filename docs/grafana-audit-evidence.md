# Grafana audit live evidence (#270)

Names, ids, scopes and HTTP statuses only — never values.
Stack `pinkimpatiens2422` / `logs-prod-039`, region
`prod-eu-central-0`. All probes `curl --http1.1`; token values
were never printed, stored or committed.

## grafana-audit live at head 1dbfcdb8 (2026-12-25T15:26:30Z)

Local clean-log-write / clean-owner-read key files were dead
(loki push/query http=401), so the bootstrap was used mint-only:
fresh scoped tokens minted under exactly those two policies, the
controller audit (`clean/log_agent.py grafana-audit`, unchanged
code at head `1dbfcdb8`) ran on them plus the live clean-log-read
and clean-owner-write tokens, then both minted tokens were
revoked. Live runner secrets were never touched. Transport was
`curl --http1.1` through the http callables `audit_grafana`
accepts, because urllib drops through the local proxy
(`Remote end closed connection without response`, read in full
before this route; the dispatched CI run below proves the same
effective probe over the runner transport).

```text
MINT policy=clean-log-write http=200 token_id=cbafc257-10f4-4d03-a7a0-c7d7917d2454 value=never-printed
MINT policy=clean-owner-read http=200 token_id=1f5b5616-17c7-4dcc-8609-612a37dfd00a value=never-printed
GRAFANA-AUDIT policies=clean-log-read,clean-log-write,clean-owner-read,clean-owner-write retention_days=31 alert_rules=0 folder_uid=cg8404pl09t6oe dashboard_version=8 permissions=exact readback=exact effective=exact effective_checks=12
REVOKE policy=clean-log-write token_id=cbafc257-10f4-4d03-a7a0-c7d7917d2454 http=204
REVOKE policy=clean-owner-read token_id=1f5b5616-17c7-4dcc-8609-612a37dfd00a http=204
REVOKED-USE policy=clean-log-write loki push http=401
```

Every policy was read back by name pre-use (id, scopes, status,
realm, selector exact), folder SA identity, datasource, retention
(31 days, floor 14), folder/dashboard permissions and alert-rule
state (exactly none) read back exact, and effective permission
probed live per token (12 checks). Revoked-use was still accepted
at +0s and +20s (propagation), denied http=401 by +60s — recorded
as measured, not assumed instant.

Mint/rotate/revoke is therefore evidenced live end to end:
mint under the same policy without widening scopes, use, revoke,
revoked token denied. Rotating a live repo secret follows the
same steps in docs/grafana-tokens.md (mint, update the one secret,
audit, short clean-audit, revoke old, audit again).

## Folder SA cannot list SAs or policies (2026-12-25T15:24:05Z)

```text
FOLDER-SA GET /api/user http=200 name=gsi-attempt-folder isGrafanaAdmin=False
FOLDER-SA GET /api/serviceaccounts/search http=403
FOLDER-SA GET /api/access-control/roles http=403
FOLDER-SA GET /api/org/users http=403
FOLDER-SA GET /api/teams/search http=403
FOLDER-SA GET /api/v1/accesspolicies http=401
```

The folder service account identifies itself and manages its
folder/dashboard, but cannot list service accounts, roles, users
or teams on the stack, and the cloud access-policy API rejects
its token outright. Minting/rotating policies and extending the
owner LBAC selector stay bootstrap work outside the runner; the
cloud-admin credential is never a runner secret (workflow scan in
`test_tpkg_tpkg_gov_05_complete`, registry cross-check in the
governance docs gate).

## Dispatched effective probe at current head

grafana-effective run 51807135635 completed success
(head 4b3819c8, started 2026-12-25T15:28:12Z, terminal
2026-12-25T15:28:43Z, jobs traceability=success probe=success,
step "grafana effective permission probe"=success), watched live
from dispatch; record docs/live-log-records/51807135635.md.
This proves the four repo-secret scoped tokens effective live in
CI with no bootstrap present.

## Build-time pins

`test_tpkg_tpkg_gov_10_complete`: inactive/disabled/missing policy
status rejects `grafana-policy-realm` by name (mutation of the
audit fixture), docs/grafana-tokens.md is secret-scanned whole
(beyond the policy rows) with a planted-value control that must
go red, and this evidence file plus the live-log record are
required present and secret-free.
