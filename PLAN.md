# PLAN — clean restart (Moos builds, Ins review only)
Goal: runner >=15min, Grafana realtime actual job log line-by-line same stream as heartbeats/challenges/tests/results, owner log agent last-5 exact.
1. Producer heartbeat planted@source before tee; planted@stream only direct-to-Grafana.
2. Tee streams shell-step lines realtime to github-runner; seq chain shared.
3. Challenge planted in source stream; owner replies on log agent audit stream. Gap: owner reads with own read-only credential but answer push uses shared write token until a scoped audit-stream write credential exists.
4. Canary run-filtered; concurrency queue no cancel.
5. Controls made-to-fail red by name: plant-off (no heartbeat), lossy (tee drops, accounting uncovered), buffered (tee holds to EOF, arrival span collapses).
6. Whole-log accounting second job: fetches audit job log, total=sum classes, uncovered=0, extra_stream=planted@stream only.
7. Interleaving proof in second job: arrival span tracks mono span (ratio>=0.5, span>=10s), heartbeats between work lines.
State: clean branch, not proven until 900s none exact/interleaved/accounting PASS.
