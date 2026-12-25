# Grafana token registry (#134)

Names, ids and scopes only — never values. One full-permission
bootstrap credential per service, used only to mint, rotate and
revoke; day-to-day work uses the scoped narrow tokens below, minted
from it. The bootstrap token is env-only where the repo is edited
(`GRAFANA_CLOUD_TOKEN`), never a runner secret.

## Access policies (Grafana Cloud, region `prod-eu-central-0`, stack `1971745` = `pinkimpatiens2422` / `logs-prod-039`)

| policy | id | scopes | realm | repo secret |
|---|---|---|---|---|
| `clean-log-write` | `1c182715-3980-44e4-88f8-c2005e941557` | `logs:write` | stack `1971745`, no label selector | `LOKI_WRITE_TOKEN` |
| `clean-log-read` | `83d4d805-3856-401b-a8ae-ea9e8a0dc858` | `logs:read` | stack `1971745`, no label selector | `LOKI_READ_TOKEN` |
| `clean-owner-read` | `d4fb800d-018d-45a1-afe3-f5d7e2a79850` | `logs:read` | stack `1971745`, LBAC selector = configured sources + `log agent audit` | `LOKI_OWNER_READ_TOKEN` |
| `clean-owner-write` | `35cea444-0b22-4319-9039-424e00be6668` | `logs:write` | stack `1971745`, no label selector (LBAC is read-only; write restriction is separate-token-per-sender + code guard) | `LOKI_OWNER_WRITE_TOKEN` |

## Service account (stack API)

| account | role evidence | repo secret |
|---|---|---|
| `gsi-attempt-folder` | identity read back by name every run (`/api/user`), `isGrafanaAdmin=false`; folder/dashboard `canEdit=true`, `canAdmin=false`, folder `hasAcl=false` read back exact | `GRAFANA_FOLDER_TOKEN` (+ `GRAFANA_FOLDER_URL`) |

The `grafanacloud-logs` datasource is Grafana-managed on the pinned
stack — verified by uid + `loki` type before any panel points at it,
never provisioned by this repo (named exception). Alert rules are
read back by the audit and must be exactly none: alerting is the
owner watch reporting to the `log agent audit` stream, not a Grafana
alert rule.

## Pre-use verification

Before dispatching a runner for an existing attempt, from where the
repo is edited. For a brand-new attempt the folder/dashboard do not
exist yet: the first `clean-audit` setup run creates them (folder
step asserts retention + permission state live), then this audit
must pass before any subsequent dispatch:

```sh
GRAFANA_CLOUD_TOKEN=<bootstrap> GRAFANA_FOLDER_TOKEN=<folder-sa> \
LOKI_WRITE_TOKEN=<clean-log-write> LOKI_READ_TOKEN=<clean-log-read> \
LOKI_OWNER_READ_TOKEN=<clean-owner-read> \
LOKI_OWNER_WRITE_TOKEN=<clean-owner-write> \
  python3 clean/log_agent.py grafana-audit attempt.config.json
```

This reads every policy back by name (id, scopes, status, realm,
selector exact), the folder SA identity, the datasource, live logs
retention (`retention_period` limit metric, floor 14 days, exact
value reported), folder/dashboard permission state and alert-rule
state, then probes effective permission live per token (#214):
write tokens push and cannot read, read tokens read and cannot
push, owner-read is LBAC-filtered from a foreign probe source whose
line clean-log-read provably finds. Any widening or denial rejects
grafana-effective-* by name; name-only scope proof never passes.
The same probe runs in every clean-audit run (`grafana-effective`
step) and as the dispatch-only grafana-effective workflow, needing
only the four scoped tokens. The folder step additionally asserts
retention and permission state live on every run.

## Rotate

1. Mint the replacement token under the same policy with the
   bootstrap credential (Grafana Cloud API / UI); never widen scopes.
2. Update the one repo secret named above; run `grafana-audit`.
3. Dispatch a short `clean-audit` (`control=none`, `duration_s=90`)
   and confirm prove PASS on the new token.
4. Revoke the old token under the policy with the bootstrap
   credential; run `grafana-audit` again — the policy set, scopes
   and selector must still read back exact.
