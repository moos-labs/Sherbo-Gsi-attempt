# PLAN — clean restart (Moos builds, Ins review only)
Goal: runner >=15min, Grafana realtime actual job log line-by-line same stream as heartbeats/challenges/tests/results, owner log agent last-5 exact.
1. Producer heartbeat planted@source before tee; planted@stream only direct-to-Grafana.
2. Tee streams shell-step lines realtime to github-runner; seq chain shared.
3. Challenge planted in source stream; owner replies on log agent audit stream.
4. Canary run-filtered; concurrency queue no cancel.
5. Controls made-to-fail red by name: plant-off, lossy, buffered.
6. Whole-log accounting: total=sum classes, uncovered named.
State: clean branch, not proven until 900s none exact/interleaved.
