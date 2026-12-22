# Sherbo-Gsi-attempt
Clean GSI attempt template: live comprehensive logs in Grafana, llm-free control

## What a run of `.github/workflows/p3-streams.yml` does
1. Writes the source named in `p3/target-source` to Loki as its own stream, labelled
   `job` and `source` only, with the run id inside the line, and a heartbeat every
   10 s (15 s without one is a dead capture). The writer reads its own stream back
   and fails unless the lines and a heartbeat came back.
2. Creates this attempt's Grafana folder, named by the attempt (`p3-<run id>`), with
   the purpose-only folder token, then reads the folder back by uid. The create call
   is not the evidence; the read-back is, and a mismatch exits 1.
3. A missing folder credential is a `REJECT` naming the variable and `exit 1`. It is
   never a warning that leaves the run green.

## Credentials
Never in this repo, never in a log line. `LOKI_PUSH_URL`, `LOKI_USER_ID`,
`LOKI_WRITE_TOKEN`, `LOKI_READ_TOKEN`, `GRAFANA_FOLDER_URL` and
`GRAFANA_FOLDER_TOKEN` are repository secrets. The folder token belongs to a Grafana
service account with basic role None and one fixed role, `fixed:folders:writer`
(folders and the dashboards inside them, read and write). It cannot read datasources,
write alert rules, manage users, read service accounts or administer the org.
