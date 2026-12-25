# Token services registry — one bootstrap per service (#267)

Names, connector names, scopes and verdicts only — never values.
Cross-checked by `test_tpkg_tpkg_gov_05_complete` against every
service in the token-factory registry plus Grafana: exactly one
bootstrap per service, mint verdict pinned, scoped narrow tokens
for day-to-day work, and bootstrap use pinned to
mint/rotate/revoke-only wherever the service mechanically allows
it. Where it does not, the exception is named in the row — never
silently widened. A standby bootstrap, where one exists, is named
in the last column and is not a second day-to-day credential.
Bootstraps are never runner secrets (the test scans every workflow
for bootstrap markers).

| Service | Bootstrap (one) | Mint verdict | Scoped day-to-day | Bootstrap use | Standby or named exception |
|---|---|---|---|---|---|
| Cloudflare | account token Moos (custom.cloudflare-workers-scripts) | MINTING-SUPPORTED | monitor-deploy Workers Scripts Write only; moos-api-main DNS+Pages one zone; Workers AI token | mint-rotate-revoke-only | no API standby possible: sub-tokens cannot hold token-management (error 1001); replacement is a dashboard token |
| Resend | full-access key moos-api-main (custom.resend) | MINTING-SUPPORTED | monitor sending_access one domain | mint-rotate-revoke-only | standby full-access key bootstrap-standby, mint-only |
| Brevo | full REST key moos-api-main-full (custom.brevo) | UI-ONLY | per-resource restricted keys available in UI | exception:ui-only-no-mint-api | no mint API in v3; UI key creation needs identity code to own mailbox |
| SendPulse | OAuth client pair (custom.sendpulse) | UI-ONLY | none: static keys max 5, exchanged 1h access tokens | exception:ui-only-static-keys | regeneration invalidates the old pair; coordinate connector update |
| SMTP2GO | stored key (custom.smtp2go) | MINTING-SUPPORTED-BOOTSTRAP-INSUFFICIENT | stored key itself scoped to /email/send only | exception:stored-key-already-scoped-send-only | one UI key holding /api_keys permissions would become the minting bootstrap |
| deSEC | token moos-api-main (custom.desec) | MINTING-SUPPORTED-BOOTSTRAP-NOT-AUTHORIZED | none minted yet: bootstrap lacks perm_manage_tokens (403 verified) | exception:bootstrap-lacks-perm-manage-tokens | one UI token with perm_manage_tokens unlocks API minting permanently |
| ImprovMX | single account API key (custom.improvmx) | UI-ONLY | none: v4 API has no key endpoints, single account key | exception:ui-only-single-key | dashboard regeneration replaces the account key; coordinate connector update |
| Netlify | PAT (custom.netlify) | MINTING-SUPPORTED | minted PATs are unscoped by design, time-boxed expiry only | mint-rotate-revoke-only | standby PAT bootstrap-standby, 30-day expiry, rotate before expiry |
| GitHub | classic PAT moos-api-main (custom.github) plus Borsagator App key | MINTING-SUPPORTED-VIA-APP | App installation tokens 1h repo+permission scoped; fine-grained single-repo read-only PAT on the Hiddify box | exception:user-pat-ui-only-day-to-day | PATs have no mint API; App minting needs no login |
| Groq | console key (custom.groq) | UI-ONLY | none: console-only keys, no scoped mint API | exception:ui-only-console-key | account mailbox is not Moos-held; login needs Muhammad |
| OpenRouter | inference key (custom.openrouter) | MINTING-SUPPORTED-BOOTSTRAP-INFERENCE-ONLY | inference key itself; provisioning keys mint scoped keys | exception:provisioning-key-not-yet-made | one UI-made provisioning key, then API minting forever |
| NVIDIA | personal API key (custom.nvidia) | UI-ONLY | pr-agent-borsagator NIM inference key, Actions secret only | exception:ui-only-console-key | keys issued in build.nvidia.com UI under own Google identity |
| Gemini | API key (custom.gemini) | UI-ONLY | none: API Keys API needs OAuth, not an API key | exception:ui-only-api-key | AI Studio under own Google identity |
| GoatCounter | API token (custom.goatcounter) | UI-ONLY | permission bitflags set at UI creation | exception:ui-only-dashboard-token | no token endpoints in /api/v0 |
| OCI | API signing keypair plus console password and TOTP | NOT-APPLICABLE | compartment and policy scoping, identity management denied by design | exception:compartment-policy-scoping-not-tokens | new public key registration needs console with Moos-held password+TOTP |
| Grafana | cloud bootstrap, env-only GRAFANA_CLOUD_TOKEN | MINTING-SUPPORTED | clean-log-write, clean-log-read, clean-owner-read LBAC, clean-owner-write, folder SA gsi-attempt-folder | mint-rotate-revoke-only | registry and rotate steps in docs/grafana-tokens.md; bootstrap never a runner secret |

## Live evidence (2026-12-25, head 1dbfcdb8)

Scoped tokens provably cannot widen, probed live with
`curl --http1.1`, statuses only, no values printed or stored:

```text
RESEND-MONITOR sending_access GET /api-keys http=401
RESEND-MINT POST /api-keys http=201 (standby bootstrap, sending_access)
RESEND-MINTED-USE sending_access GET /api-keys http=401
RESEND-REVOKE DELETE /api-keys/2ab8bf93-6f03-440b-8f66-bf08c74be70d http=200
RESEND-REVOKED-USE GET /domains http=400
CLOUDFLARE-MONITOR-DEPLOY GET /zones http=200 zones=0
GRAFANA-AUDIT policies=clean-log-read,clean-log-write,clean-owner-read,clean-owner-write retention_days=31 alert_rules=0 permissions=exact readback=exact effective=exact effective_checks=12
```

The Grafana line is the bootstrap used mint-only in the same run:
two scoped tokens were minted under clean-log-write and
clean-owner-read, the audit ran on them, both were revoked
(http=204) and the revoked write token was then denied
(loki push http=401 after propagation); live runner secrets were
never touched. Full record: docs/grafana-audit-evidence.md.
Services with a named exception above cannot mechanically prove
mint-only use today; the exception, its exact blocker and the
unlock route are the registry record, and the pinned verdict/use
columns go red by name if either is silently changed.
