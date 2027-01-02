# Emulation live heavy proof — fresh-agent handoff (REQ-067, #553)

You need only two things: this repo link —
https://github.com/moos-labs/Sherbo-Gsi-attempt — and the filled
template copy `attempt.emu08.config.json` in the repo root. Nothing
else: no chat history, no extra explanation. The filled config is a
copy of THE template (`attempt.config.json`, one file only) with the
default `android-emulator-kvm` route enabled on x86_64,
`stability_window_s=900`, and the `emulator` / `guest-kernel` /
`guest-logcat` sources declared `plantable: false` beside the primary
`github-runner` source. Secrets are never in the file: the repo
secrets `LOKI_WRITE_TOKEN` / `LOKI_READ_TOKEN` must already exist,
and the per-attempt guest credential is generated inside the run and
destroyed at teardown.

## Reproduce it

1. Clone the repo and validate the filled config as filled — both
   validators must accept it without any field being mutated:

   ```sh
   git clone https://github.com/moos-labs/Sherbo-Gsi-attempt
   cd Sherbo-Gsi-attempt
   bash tools/validate-config.sh attempt.emu08.config.json
   # CONFIG OK: attempt.emu08.config.json (...)
   EMULATION_GUEST_SECRET=any-local-value \
     python3 clean/log_agent.py emulation-negatives \
     attempt.emu08.config.json
   # NEGATIVE case=bad-route rejected=config-emulation-route
   # NEGATIVE case=bad-arch rejected=config-emulation-route-arch
   # NEGATIVE case=probe-failure rejected=kvm-accel-unusable
   # NEGATIVE case=guest-kill rejected=guest-died
   # NEGATIVE case=logcat-stop rejected=logcat-stopped
   # NEGATIVE case=unauthenticated rejected=control-unauthenticated
   # NEGATIVE case=wrong-credential rejected=control-wrong-credential
   # NEGATIVES verdict=pass cases=7
   ```

2. Dispatch the proof workflow. It takes no inputs — the filled
   config is the whole declaration:

   ```sh
   gh workflow run emulation-proof --repo moos-labs/Sherbo-Gsi-attempt
   gh run watch --repo moos-labs/Sherbo-Gsi-attempt
   ```

   (No `gh`? Use the Actions tab: **emulation-proof → Run workflow**,
   no inputs to fill.)

3. Watch the live log. The run is never blind: every phase streams
   line-by-line (`phase=probe`, `phase=boot boot_completed=true`,
   `phase=first-frame`, `phase=snapshot`, `phase=screenshot`,
   `phase=stability-start window_s=900`, then a `PROOF-WAIT` line
   every 60 s during the stability window). Check it at least every
   5 minutes; on failure read the FULL log before any redispatch.

## What passing looks like

The main step ends with all of these in the job log:

```text
EMU route=android-emulator-kvm phase=stability probes=31 anr_count=0 responsive_failures=0 guest_alive=true logcat_ok=true window_s=900
EMU-VERDICT route=android-emulator-kvm verdict=pass failures=none ... stability_window_s=900 stability_probes=31 anr_count=0
EMU route=android-emulator-kvm phase=grafana readback=exact
MAIN PROOF PASS stability_window_s=900 anr_count=0 grafana=exact unauthenticated=rejected
```

Stability means responsive UI with no ANR over the whole declared
900 s window — boot alone never claims it. Each probe checks
`sys.boot_completed=1`, acks a UI tap, and reads logcat ANR-free; a
guest death, a stopped logcat, an unresponsive probe, or an ANR each
fail the verdict by name (`guest-died`, `logcat-stopped`,
`stability-unresponsive`, `stability-anr`).

The negative set runs in the same workflow, each rejected by name:
bad route (`config-emulation-route`) and bad arch
(`config-emulation-route-arch`) by both validators, probe failure
(`probe-failed:kvm-accel-unusable`), an unauthenticated control line
in the main run (`ack=control-unauthenticated` for an unsigned
frame and `ack=control-wrong-credential` for a wrong-secret MAC,
while signed
tap/type/key/screenshot/shell/quit ack), and two live short-window
runs where the guest is killed mid-stability (`guest-died`) and
logd is stopped mid-stability (`logcat-stopped`). The setup step
prints `SETUP OK ...` and the last step
`LIVE NEGATIVES PASS guest-kill=guest-died logcat-stop=logcat-stopped`.

Grafana: the verdict line (carrying `stability_window_s=900`,
`stability_probes=`, `anr_count=0`) is pushed to the `emulator`
source stream on the pinned stack (`pinkimpatiens2422`,
`logs-prod-039`) and read back exact — `phase=grafana
readback=exact` is that proof, not a claim. Guest logcat and kernel
lines land in their own `guest-logcat` / `guest-kernel` streams.

## If it fails

The verdict line names every missing piece
(`EMU-VERDICT ... verdict=fail failures=<names>`); exit code alone
never passes. Fix the named cause, then redispatch — never rerun
blind, and never edit the filled config to make a failure disappear:
a changed declaration is a new proof, recorded as such.
