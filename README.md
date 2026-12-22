# Sherbo-Gsi-attempt
Clean GSI attempt template: live comprehensive logs in Grafana, llm-free control

## What a run of `.github/workflows/p3-streams.yml` does
1. Writes the source named in `p3/target-source` to Loki as its own stream, labelled
   `job` and `source` only, with the run id inside the line, and a heartbeat every
   10 s (15 s without one is a dead capture). The writer reads its own stream back
   and fails unless the lines and a heartbeat came back.
2. Creates this attempt's Grafana folder, named by the attempt, with the purpose-only
   folder token, then reads the folder back by uid.
3. Puts this attempt's dashboard, with its saved queries, inside that folder, then
   reads the dashboard back by uid and checks the title, the folder and the saved query.
4. Runs the saved query through the query-only token and fails unless the attempt's own
   lines come back. The saved query is read out of the dashboard with the folder token;
   the querying credential can only query.
5. A missing credential is a `REJECT` naming the variable and `exit 1`. It is never a
   warning that leaves the run green.

Grafana Cloud answers 502/503/504 when its gateway cannot reach the instance for a
moment; `tools/http.sh` retries those a bounded four times, prints each attempt, and
still fails on the last one, so an outage is never a green run.

## Credentials
Never in this repo, never in a log line. Repository secrets:
`LOKI_PUSH_URL`, `LOKI_USER_ID`, `LOKI_WRITE_TOKEN`, `LOKI_READ_TOKEN`,
`GRAFANA_FOLDER_URL`, `GRAFANA_FOLDER_TOKEN`, `GRAFANA_QUERY_TOKEN`.

- The folder token belongs to service account `p3-attempt-folder`, basic role None, one
  fixed role `fixed:folders:writer`: folders and the dashboards inside them, read and
  write. It cannot read datasources, write alert rules, manage users, read service
  accounts or administer the org.
- The query token belongs to service account `p3-attempt-query`, basic role None, one
  fixed role `fixed:datasources:reader`: `datasources:query` and `datasources:read` on
  data sources, and nothing else. It cannot create or change anything.
