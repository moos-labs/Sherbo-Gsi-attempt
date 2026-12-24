<!-- Add a real label matching the content (bug, enhancement,
     documentation, logging, test-improvement, audit, mutmut) — a
     review-effort label alone is not a real label. The governance
     gate (tools/governance_gate.py, deterministic, LLM-free) goes
     red by name on a missing label or missing TDD evidence.
     Partial merges carry no closing keywords; close the issue only
     when fully done, with live evidence. -->

Issue: #<number>
Failing test: <test_name written first, red by name before code>
Red evidence: <exact failure output before the fix>
Acceptance: <how each acceptance item is met>
Live evidence: <real launched run / live check, updated before merge>
