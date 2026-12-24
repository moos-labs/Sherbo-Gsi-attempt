# Legacy p1–p5 — deleted (#136)

The p1–p5 step-by-step workflows and their `tools/*.sh` machinery were
the proven history that led to the clean path. They are **deleted**
from main (not merely disabled): p5 ran on a `*/5` cron as a second
owner beside `clean-owner`, with the old 60 s answer window against
PLAN's 180 s / 1 s pins, and p2/p3/p4 pushed legacy branches. Two
competing owner paths undermine the one authoritative log agent
(PLAN: the log agent belongs to the attempt owner, direct and
guaranteed), so `clean-owner` is now the only owner workflow and no
workflow in this repo carries a `schedule:` trigger (fixture-asserted
in `test_legacy_p1_p5_removed_136`).

What was deleted: `.github/workflows/p1-endpoint-proof.yml`,
`p2-config-validator.yml`, `p3-streams.yml`, `p4-audit.yml`,
`p5-owner-log-agent.yml`; `tools/audit-cycle.sh`,
`tools/audit-responder.sh`, `tools/owner-responder.sh`,
`tools/stream-writer.sh`, `tools/folder-writer.sh`,
`tools/dashboard-writer.sh`, `tools/query-prover.sh`, `tools/loki.sh`,
`tools/http.sh`, `tools/secret-guard.sh`, `tools/test-secret-guard.sh`;
`p2/target-config`, `p3/target-source`, `p4/control`,
`p5/RESPONDER-CONTRACT.md`, and the unused `configs/*.config.json`
fixtures. `tools/validate-config.sh` stays: the clean path uses it.

Archive pointer: the last main commit containing the legacy tree is
`58b035fc3a6badd37b5d9b1d408140a46935d73e` — retrieve any file with
`git show 58b035f:<path>`. Nothing is copied forward; new work lands
in `clean/`.

`answers` branch disposition: deleted with this change. It held only
p5-era `answers/<nonce>.json` files from the retired owner path; the
clean owner answers on the `log agent audit` Grafana stream, never on
a git branch.
