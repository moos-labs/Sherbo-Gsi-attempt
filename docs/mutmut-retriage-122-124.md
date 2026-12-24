# Mutmut re-triage accounting — #122/#123/#124

Method (2026-12-24): every named mutant from
docs/mutmut-survivors-71.md was mapped to current code by exact
source-line text + mutmut index within the line (duplicate lines:
occurrence nearest the predicted current line), regenerated with
mutmut 2.5.1, and re-applied against main 7a4b0e3 covering tests
(coverage contexts). Survivors were then re-applied against the
new exact assertions for their issue; a mutant counts killed only
when those tests fail on the mutated code and pass on the
original. Equivalents are proven individually in test comments.
Unmapped = the #71 source line changed/gone since the snapshot;
analogous current behaviour is pinned by the new tests. The full fresh 4x8 mutmut rerun landed as #121 (run
51629316403, merge 51639525067); current survivors are in
docs/mutmut-survivors-121.md.

## #122 numeric-constant — 369 named
95 already killed + 5 timeout-detected (919, 1168, 1169, 1171,
1324) + 244 killed by test_mutmut122_* + 17 equivalent (192, 267,
271, 528, 764, 1054, 1629, 1631, 1633, 1635, 1636, 1637, 1640,
1660, 1860, 1936, 2321) + 8 superseded (263, 679, 1265, 1266,
1267, 2119, 2121, 2122).

## #123 string-literal — 331 named
65 already killed + 1 timeout-detected (1577) + 236 killed by
test_mutmut123_* (verified with test_mutmut122_* merged) + 2
timeout-detected during verification (2144, 2145: diag control
set mutants, poll does not break) + 2 equivalent (185 missing
nonce default '' vs 'XXXX', both fail fullmatch; 2279
audit-result-not-streamed substring already covered by the
result-not-streamed clause) + 25 superseded (251, 256, 664-670,
1270-1272, 1277-1279, 2159-2161, 2169, 2292, 2295, 2501-2505).

Classification by line group (#123): real/protocol — control and
reason names, selector escaping, env/config keys and defaults,
regexes, HTTP headers/URLs, diag paths, REJECT/PROOF/CONTROL-CHECK
field names and values: killed by exact assertions above.
Cosmetic/default — only the 2 proven equivalents and the
superseded lines; no surviving string mutant was left filed
cosmetic without an exact pin, equivalence proof, or superseded
disposition.

## #124 output/exit-text — 73 named
12 already killed + 13 killed by test_mutmut122_*/123_* + 46
killed by test_mutmut124_* (exact AUDIT/REJECT/OWNER/WATCH/DIAG/
PROOF/CONTROL-CHECK/CLI lines and flush behaviour, work-line
counter increments in both audit loops) + 2 superseded (1248,
1249: old AUDIT-start print; current first line + runtime-test
lines + flush pinned exact). Classification: all 73 are
machine-parsed protocol output, none cosmetic display.
