#!/usr/bin/env python3
"""Clean log agent: tee job-log lines to Grafana realtime, heartbeats planted
in the source stream, owner answers last-5 exact, second job accounts whole log."""
import base64, binascii, contextlib, fcntl, glob, hashlib, hmac, select, http.client, json, math, os, queue, random, re, shutil, signal, socket, ssl, statistics, subprocess, sys, threading, time
import urllib.error, urllib.parse, urllib.request
from collections import Counter

# #125: Grafana home is pinned (PLAN: pinkimpatiens2422/logs-prod-039);
# the template carries it, validation rejects any other home by name,
# and PUSH/QUERY/UID below derive from the validated config — a
# disagreeing LOKI_* env rejects instead of silently overriding it.
GRAFANA_HOME = {"push_url": "https://logs-prod-039.grafana.net/loki/api/v1/push",
                "query_url": "https://logs-prod-039.grafana.net/loki/api/v1/query_range",
                "user_id": "1929518", "datasource_uid": "grafanacloud-logs"}
GRAFANA_STACK_URL = "https://pinkimpatiens2422.grafana.net"
# REQ-066 (#533): fixed own-relay tunnel host pattern, pinned;
# sish primary under *.t.moos.sherbeeny.com, pinggy next,
# signed-comment last. Any other pattern rejects by name.
CONTROL_HOST_PATTERN = "*.t.moos.sherbeeny.com"
# REQ-067 (#546, all-routes #555/#556): multi-route emulation layer,
# NO ROM this phase. Route enum exact; template default
# android-emulator-kvm on x86_64 (full-system speed), redroid arm64
# probe-gated, qemu-tcg arm64 GSI-future fallback, simulator app/UI,
# blood-spike x86_64 spike-only (bloodsim alpha, never default/arm64).
# Per-route variables image/arch/RAM/CPU/snapshot/display/input/
# screenshot/logs/control; invalid combos reject by name in both
# validators. enabled=false creates nothing; simulator (#547) and
# qemu-tcg (#550) launchers landed, other routes reject enabled.
EMULATION_ROUTES = ("simulator", "redroid",
                    "android-emulator-kvm", "qemu-tcg", "blood-spike")
_EMU_ARCH = {"simulator": {("x86_64", "x86_64"), ("arm64", "arm64")},
             "redroid": {("arm64", "arm64")},
             "android-emulator-kvm": {("x86_64", "x86_64")},
             "qemu-tcg": {("arm64", "arm64")},
             "blood-spike": {("x86_64", "x86_64")}}
# route -> (image, formats, snapshot, input, screenshot, ram cap,
# vcpu cap, ram floor); measured n=3 2027-01-01, blood floor 64
_EMU_VARS = {
    "simulator": ("robolectric-android-all", {"jar"}, {"none"},
                  {"semantic"}, {"semantic-tree"}, 2048, 2, 512),
    "redroid": ("redroid-android13", {"container-image"}, {"none"},
                {"adb", "scrcpy"}, {"adb-screencap", "scrcpy"}, 2048, 2, 512),
    "android-emulator-kvm": ("google-atd-api35", {"system-image"},
                             {"quick-boot", "none"}, {"grpc", "adb"},
                             {"grpc", "adb-screencap"}, 4096, 4, 512),
    "qemu-tcg": ("minimal-linux", {"raw", "qcow2"},
                 {"savevm", "none"}, {"serial", "adb"},
                 {"none", "screendump"}, 4096, 4, 512),
    "blood-spike": ("bloodsim-apk", {"apk"}, {"cow", "none"},
                    {"mcp", "adb-wire"}, {"semantic"}, 512, 1, 64)}; _EMU_MUTABLE = {"latest", "stable", "nightly", "current", "edge", "main", "master", "dev", "development", "release", "canary", "beta", "alpha", "testing", "unstable", "snapshot", "head", "trunk", "default", "prod", "production"}
_EMU_LOGS = {"host_source": "emulator",
             "kernel_source": "guest-kernel",
             "logcat_source": "guest-logcat"}
EMULATION_DEFAULT = {
    "enabled": False, "route": "android-emulator-kvm",
    "host_arch": "x86_64", "guest_arch": "x86_64",
    "probe_required": False,
    "resources": {"vcpu": 4, "ram_mb": 2048,
                  "display": {"width": 720, "height": 1280,
                              "dpi": 320}},
    "boot": {"install_timeout_s": 600, "boot_timeout_s": 600,
             "stability_window_s": 900, "guest_silence_bound_s": 60},
    "control": {"route": "control-channel-primary",
                "auth": {"credential_name": "EMULATION_GUEST_SECRET"},
                "screen_latency_bound_ms": 5000},
    "logs": dict(_EMU_LOGS),
    "image": {"name": "google-atd-api35",
              "version": "android-35-google_atd-x86_64",
              "format": "system-image"},
    "snapshot": {"mode": "quick-boot", "name": "default"},
    "input": {"mode": "grpc"}, "screenshot": {"mode": "grpc"}}
RUN = os.environ.get("RUN_ID", "local")
SEQF = os.environ.get("SEQF", "/tmp/clean-seq")
AUDIT_SRC = "log agent audit"
DEFAULT_CONFIG = {"attempt": "Sherbo-Gsi-attempt",
                  "grafana": dict(GRAFANA_HOME),
                  "sources": [{"name": "github-runner", "plantable": True}],
                  "runtime_tests": ["folder-readback", "heartbeat-liveness",
                      "challenge-last5", "stream-identity", "owner-watch"],
                  "inspection": {"challenge_gap_min_s": 60, "challenge_gap_max_s": 600},
                  "control": {"enabled": True, "route": "tunnel-primary",
                      "host_pattern": "*.t.moos.sherbeeny.com",
                      "fallback_route": "signed-comment-fallback",
                      "auth": {"credential_name": "RUNNER_CONTROL_SECRET"},
                      "heartbeat_max_gap_s": 15, "latency_bound_s": 0.9,
                      "challenge": {"enabled": True,
                          "route": "control-channel-primary",
                          "fallback_route": "signed-comment-fallback",
                          "auth": {"credential_name":
                                   "CHALLENGE_CHANNEL_SECRET"},
                          "answer_window_s": 180,
                          "mirror": "grafana-audit-stream"}},
                  "emulation": json.loads(json.dumps(
                      EMULATION_DEFAULT))}

def load_config(path=None):
    """Attempt template file: sources (name + plantable) and inspection gaps.
    No file -> defaults reproducing proven single-source behaviour exactly.
    Bad config is rejected by name, never silently defaulted."""
    if path is None and os.environ.get("ATTEMPT_CONFIG_JSON"):
        # owner receives the audit's exact config in the dispatch, so both
        # sides answer for the same source set even if the branch moved
        try:
            cfg = json.loads(os.environ["ATTEMPT_CONFIG_JSON"])
        except ValueError as e:
            raise RuntimeError(f"REJECT config-unreadable env=ATTEMPT_CONFIG_JSON: {e}")
        return _validate_config(cfg)
    path = path or os.environ.get("ATTEMPT_CONFIG", "attempt.config.json")
    if not os.path.exists(path):
        if os.environ.get("ATTEMPT_CONFIG"):
            raise RuntimeError(f"REJECT config-missing path={path}")
        cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    else:
        try:
            cfg = json.load(open(path))
        except (OSError, ValueError) as e:
            raise RuntimeError(f"REJECT config-unreadable path={path}: {e}")
    return _validate_config(cfg)

RUNTIME_TESTS = ("folder-readback", "heartbeat-liveness",
                 "challenge-last5", "stream-identity", "owner-watch")

def _strip_comments(cfg):
    # JSON has no comments; "_comment" fields carry the template's own
    # explanation and are stripped before validation (must be text).
    if isinstance(cfg, dict):
        out = {}
        for k, v in cfg.items():
            if k.startswith("_comment"):
                if not (isinstance(v, str) or (isinstance(v, list)
                        and all(isinstance(x, str) for x in v))):
                    raise RuntimeError("REJECT config-comment-shape")
                continue
            out[k] = _strip_comments(v)
        return out
    if isinstance(cfg, list):
        return [_strip_comments(v) for v in cfg]
    return cfg

def runtime_test_lines(cfg, phase="announced"):
    # #127: announced by the runtime-tests step, executed by audit;
    # prove requires exactly one of each phase per embedded test
    return [f"RUNTIME-TEST {n} embedded-in-template phase={phase}"
            for n in cfg.get("runtime_tests", [])]

_CRED_KEY = re.compile(
    r"^(token|secret|password|passwd|api_?key|private(_key)?|credential|auth)$"
    r"|_(token|secret|password|passwd|api_?key|credential)$", re.I)
def _reject_credential_keys(node, prefix=""):
    if isinstance(node, dict):
        for k, v in node.items():
            here = f"{prefix}.{k}" if prefix else k
            if _CRED_KEY.search(k) and here not in (
                    "control.auth", "control.challenge.auth",
                    "emulation.control.auth"):
                raise RuntimeError(f"REJECT config-credential-key key={here}")
            if here not in ("control.auth", "control.challenge.auth",
                            "emulation.control.auth"):
                _reject_credential_keys(v, here)  # #495/#524 name-ref subtrees
    elif isinstance(node, list):
        for i, v in enumerate(node):
            _reject_credential_keys(v, f"{prefix}.{i}")

def _validate_control(cfg):
    """#495 REQ-064: template control channel; present-but-bad
    rejects by its own name, absent sub-fields join
    config-missing-field in _validate_config."""
    control = cfg.get("control", {})
    if not isinstance(control, dict):
        raise RuntimeError("REJECT config-control-shape")
    c_unknown = set(control) - {"enabled", "route", "fallback_route",
                                "host_pattern", "auth",
                                "heartbeat_max_gap_s",
                                "latency_bound_s", "challenge"}
    if c_unknown:
        raise RuntimeError(
            f"REJECT config-control-unknown-key keys={sorted(c_unknown)}")
    if "enabled" in control and not isinstance(control["enabled"], bool):
        raise RuntimeError("REJECT config-control-enabled")
    if ("route" in control and control["route"] != "tunnel-primary") or \
            ("fallback_route" in control and
             control["fallback_route"] != "signed-comment-fallback"):
        raise RuntimeError(
            f"REJECT config-control-route route={control.get('route')!r} "
            f"fallback_route={control.get('fallback_route')!r}")
    if "host_pattern" in control and \
            control["host_pattern"] != CONTROL_HOST_PATTERN:
        raise RuntimeError(
            f"REJECT config-control-host-pattern "
            f"host_pattern={control['host_pattern']!r} "
            f"pinned={CONTROL_HOST_PATTERN}")
    if "auth" in control:
        auth = control["auth"]
        if not isinstance(auth, dict) or set(auth) != {"credential_name"} \
                or not isinstance(auth.get("credential_name"), str) \
                or not re.fullmatch(r"[A-Z][A-Z0-9_]*",
                                    auth["credential_name"]):
            raise RuntimeError(
                "REJECT config-control-auth "
                "want=credential_name-reference-only")
    if "heartbeat_max_gap_s" in control:
        hb = control["heartbeat_max_gap_s"]
        if type(hb) not in (int, float) or not 0 < hb <= 15:
            raise RuntimeError(
                f"REJECT config-control-heartbeat-bound bound_s={hb!r} "
                "pinned-max=15")
    if "latency_bound_s" in control:
        lat = control["latency_bound_s"]
        if type(lat) not in (int, float) or not 0 < lat < 1:
            raise RuntimeError(
                f"REJECT config-control-latency-bound bound_s={lat!r} "
                "pinned=sub-second")
    if "challenge" in control:
        _validate_challenge(control)
    return control

def _validate_challenge(control):
    """#524 REQ-065: control.challenge declaration; present-but-bad
    rejects by its own name, auth separation from command auth is
    mechanical (owner can never hold the command credential)."""
    chal = control["challenge"]
    if not isinstance(chal, dict):
        raise RuntimeError("REJECT config-control-challenge-shape")
    unknown = set(chal) - {"enabled", "route", "fallback_route",
                           "auth", "answer_window_s", "mirror"}
    if unknown:
        raise RuntimeError(
            "REJECT config-control-challenge-unknown-key "
            f"keys={sorted(unknown)}")
    if "enabled" in chal and not isinstance(chal["enabled"], bool):
        raise RuntimeError("REJECT config-control-challenge-enabled")
    if chal.get("enabled") is False and control.get("enabled") is True:
        raise RuntimeError("REJECT config-control-challenge-disabled")
    if ("route" in chal
            and chal["route"] != "control-channel-primary") or (
            "fallback_route" in chal
            and chal["fallback_route"] != "signed-comment-fallback"):
        raise RuntimeError(
            f"REJECT config-control-challenge-route "
            f"route={chal.get('route')!r} "
            f"fallback_route={chal.get('fallback_route')!r}")
    if "auth" in chal:
        auth = chal["auth"]
        cmd_name = (control.get("auth") or {}).get("credential_name")
        if not isinstance(auth, dict) or set(auth) != {"credential_name"} \
                or not isinstance(auth.get("credential_name"), str) \
                or not re.fullmatch(r"[A-Z][A-Z0-9_]*",
                                    auth["credential_name"]) \
                or auth["credential_name"] == cmd_name \
                or auth["credential_name"] != "CHALLENGE_CHANNEL_SECRET":
            raise RuntimeError(
                "REJECT config-control-challenge-auth "
                "want=credential_name-reference-only-separate-from-command")
    if "answer_window_s" in chal:
        win = chal["answer_window_s"]
        if type(win) is not int or not 30 <= win <= 180:
            raise RuntimeError(
                f"REJECT config-control-challenge-window window_s={win!r} "
                "pinned-max=180")
    if "mirror" in chal and chal["mirror"] != "grafana-audit-stream":
        raise RuntimeError(
            f"REJECT config-control-challenge-mirror mirror={chal['mirror']!r}")
    return chal

def challenge_declaration(control):
    """REQ-065 normalized challenge declaration from a validated
    control dict; absent/disabled control creates no channel."""
    chal = (control or {}).get("challenge") or {}
    return {"enabled": bool(control and control.get("enabled")
                            and chal.get("enabled")),
            "route": chal.get("route", "control-channel-primary"),
            "fallback_route": chal.get("fallback_route",
                                       "signed-comment-fallback"),
            "auth": {"credential_name": (chal.get("auth") or {}).get(
                "credential_name", "CHALLENGE_CHANNEL_SECRET")},
            "answer_window_s": chal.get("answer_window_s", 180),
            "mirror": chal.get("mirror", "grafana-audit-stream")}

def control_declaration(cfg):
    """REQ-064 (#496): template control declaration in canonical
    #495 shape, normalized. Absent/disabled creates nothing.
    Enabled requires route tunnel-primary (fallback
    signed-comment-fallback), auth credential NAME reference only,
    heartbeat bound <=15s, sub-second latency bound; anything else
    rejects by name (same names as _validate_control)."""
    raw = (cfg or {}).get("control")
    disabled = {"enabled": False, "route": "tunnel-primary",
                "fallback_route": "signed-comment-fallback",
                "host_pattern": CONTROL_HOST_PATTERN,
                "auth": {"credential_name": "RUNNER_CONTROL_SECRET"},
                "heartbeat_max_gap_s": 15, "latency_bound_s": 0.9,
                "challenge": challenge_declaration(
                    {"enabled": False, "challenge": {}})}
    if raw is None:
        return disabled
    if not isinstance(raw, dict):
        raise RuntimeError("REJECT config-control-shape")
    if not isinstance(raw.get("enabled"), bool):
        raise RuntimeError("REJECT config-control-enabled")
    if not raw["enabled"]:
        return disabled
    _validate_control({"control": raw})
    # challenge absent = legacy declaration (template validation
    # still requires it; REQ-065 #524) -> disabled channel default
    missing = [f for f in ("route", "fallback_route", "auth",
                           "heartbeat_max_gap_s", "latency_bound_s")
               if f not in raw]
    if isinstance(raw.get("challenge"), dict):
        missing += ["challenge." + f for f in
                    ("enabled", "route", "fallback_route", "auth",
                     "answer_window_s", "mirror")
                    if f not in raw["challenge"]]
    if missing:
        raise RuntimeError(
            f"REJECT config-missing-field fields="
            f"{','.join('control.' + f for f in missing)}")
    return {"enabled": True, "route": raw["route"],
            "fallback_route": raw["fallback_route"],
            "host_pattern": raw.get("host_pattern",
                                    CONTROL_HOST_PATTERN),
            "auth": {"credential_name":
                     raw["auth"]["credential_name"]},
            "heartbeat_max_gap_s": raw["heartbeat_max_gap_s"],
            "latency_bound_s": raw["latency_bound_s"],
            "challenge": challenge_declaration(raw)}

def _emu_int(v, lo, hi):
    return type(v) in (int, float) and v % 1 == 0 and lo <= v <= hi

def _validate_emulation(cfg, sources=()):
    """REQ-067 (#546): template emulation declaration; present-but-bad
    rejects by its own config-emulation-* name (identical in
    tools/validate-config.sh), absent sub-fields join
    config-missing-field in _validate_config."""
    emu = cfg.get("emulation", {})
    if not isinstance(emu, dict):
        raise RuntimeError("REJECT config-emulation-shape")
    nested = {"resources": {"vcpu", "ram_mb", "display"},
              "boot": {"install_timeout_s", "boot_timeout_s",
                       "stability_window_s", "guest_silence_bound_s"},
              "control": {"route", "auth", "screen_latency_bound_ms"},
              "logs": set(_EMU_LOGS),
              "image": {"name", "version", "format"},
              "snapshot": {"mode", "name"},
              "input": {"mode"}, "screenshot": {"mode"}}
    for key, allowed in nested.items():
        if key in emu and not isinstance(emu[key], dict):
            raise RuntimeError("REJECT config-emulation-shape")
    res = emu.get("resources", {}); _vars = _EMU_VARS.get(emu.get("route"), (0, 0, 0, 0, 0, 8192, 4, 512))
    if "display" in res and not isinstance(res["display"], dict):
        raise RuntimeError("REJECT config-emulation-shape")
    unknown = set(emu) - {"enabled", "route", "host_arch", "guest_arch",
                          "probe_required"} - set(nested)
    for key, allowed in nested.items():
        unknown |= {f"{key}.{k}" for k in emu.get(key, {})
                    if k not in allowed}
    disp = res.get("display", {})
    unknown |= {f"resources.display.{k}" for k in disp
                if k not in ("width", "height", "dpi")}
    if unknown:
        raise RuntimeError(
            f"REJECT config-emulation-unknown-key keys={sorted(unknown)}")
    if "enabled" in emu and (not isinstance(emu["enabled"], bool)
            or (emu["enabled"] and emu.get("route") not in ("simulator", "qemu-tcg", "android-emulator-kvm", "redroid", "blood-spike"))):
        # #547/#550/#548/#549/#555 launchers landed; others reject
        raise RuntimeError(
            "REJECT config-emulation-enabled "
            "pinned=simulator-qemu-kvm-redroid-blood-spike-only")
    if "route" in emu and emu["route"] not in EMULATION_ROUTES:
        raise RuntimeError(
            f"REJECT config-emulation-route route={emu['route']!r} "
            f"allowed={','.join(EMULATION_ROUTES)}")
    if {"route", "host_arch", "guest_arch"} <= set(emu) and (
            not isinstance(emu["host_arch"], str)
            or not isinstance(emu["guest_arch"], str)
            or (emu["host_arch"], emu["guest_arch"])
            not in _EMU_ARCH.get(emu["route"], set())):
        raise RuntimeError(
            f"REJECT config-emulation-route-arch route={emu['route']} "
            f"host_arch={emu['host_arch']!r} "
            f"guest_arch={emu['guest_arch']!r}")
    if "probe_required" in emu and (
            not isinstance(emu["probe_required"], bool)
            or ("route" in emu and emu["probe_required"]
                != (emu["route"] == "redroid"))):
        raise RuntimeError(
            "REJECT config-emulation-probe-required "
            "pinned=redroid-only")
    if (("vcpu" in res and not _emu_int(res["vcpu"], 1, _vars[6]))
            or ("ram_mb" in res and not _emu_int(
                res["ram_mb"], _vars[7],
                _vars[5]))
            or ("width" in disp and not _emu_int(disp["width"], 320, 1440))
            or ("height" in disp
                and not _emu_int(disp["height"], 480, 2560))
            or ("dpi" in disp and not _emu_int(disp["dpi"], 120, 480))):
        raise RuntimeError(
            f"REJECT config-emulation-resources resources={res!r}")
    boot = emu.get("boot", {})
    if (("install_timeout_s" in boot
            and not _emu_int(boot["install_timeout_s"], 30, 1800))
            or ("boot_timeout_s" in boot
                and not _emu_int(boot["boot_timeout_s"], 30, 3600))
            or ("stability_window_s" in boot
                and not _emu_int(boot["stability_window_s"], 60, 3600))
            or ("guest_silence_bound_s" in boot
                and not _emu_int(boot["guest_silence_bound_s"], 10, 300))
            or ({"install_timeout_s", "boot_timeout_s"} <= set(boot)
                and _emu_int(boot["install_timeout_s"], 30, 1800)
                and _emu_int(boot["boot_timeout_s"], 30, 3600)
                and boot["install_timeout_s"] > boot["boot_timeout_s"])):
        raise RuntimeError(
            f"REJECT config-emulation-boot-bounds boot={boot!r}")
    ctl = emu.get("control", {})
    if "route" in ctl and ctl["route"] != "control-channel-primary":
        raise RuntimeError(
            f"REJECT config-emulation-control-route "
            f"route={ctl['route']!r}")
    if "auth" in ctl or "screen_latency_bound_ms" in ctl:
        auth = ctl.get("auth", {})
        control = cfg.get("control")
        control = control if isinstance(control, dict) else {}
        chal = control.get("challenge")
        chal = chal if isinstance(chal, dict) else {}
        others = {name for name in (
            (control.get("auth") or {}).get("credential_name")
            if isinstance(control.get("auth"), dict) else None,
            (chal.get("auth") or {}).get("credential_name")
            if isinstance(chal.get("auth"), dict) else None)
            if name is not None}
        if (not isinstance(auth, dict)
                or set(auth) not in (set(), {"credential_name"})
                or ("credential_name" in auth
                    and auth["credential_name"]
                    != "EMULATION_GUEST_SECRET")
                or auth.get("credential_name") in others
                or ("screen_latency_bound_ms" in ctl
                    and not _emu_int(ctl["screen_latency_bound_ms"],
                                     100, 30000))):
            raise RuntimeError(
                "REJECT config-emulation-control-auth "
                "want=EMULATION_GUEST_SECRET-reference-only-separate")
    logs = emu.get("logs", {})
    if any(logs.get(k, v) != v for k, v in _EMU_LOGS.items()):
        raise RuntimeError(
            f"REJECT config-emulation-logs-source logs={logs!r}")
    if emu.get("enabled") and any(
            isinstance(src, dict) and src.get("plantable")
            and src.get("name") in _EMU_LOGS.values()
            for src in sources or ()):
        # #551: guest sources are plantable=false always; a plantable
        # guest source could fake its own heartbeat/challenge lines
        raise RuntimeError(
            "REJECT config-emulation-logs-source "
            "guest-plantable=false")
    route_vars = _EMU_VARS.get(emu.get("route"))
    img = emu.get("image", {})
    if (("name" in img and (not isinstance(img["name"], str)
                            or (route_vars
                                and img["name"] != route_vars[0])))
            or ("format" in img and (not isinstance(img["format"], str)
                                     or (route_vars and img["format"]
                                         not in route_vars[1])))
            or ("version" in img and (
                not isinstance(img["version"], str)
                or img["version"].lower() in _EMU_MUTABLE
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*",
                                    img["version"]))) or (emu.get("enabled") is True and emu.get("route") == "blood-spike" and img.get("version") != "v0.7.0-beta.2")):
        raise RuntimeError(
            f"REJECT config-emulation-image image={img!r}")
    snap = emu.get("snapshot", {})
    if (("mode" in snap and (not isinstance(snap["mode"], str)
                             or (route_vars and snap["mode"]
                                 not in route_vars[2])))
            or ("name" in snap and (
                not isinstance(snap["name"], str)
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*",
                                    snap["name"])))
            or ({"mode", "name"} <= set(snap)
                and (snap["mode"] == "none") != (snap["name"] == "none"))):
        raise RuntimeError(
            f"REJECT config-emulation-snapshot snapshot={snap!r}")
    for key, idx in (("input", 3), ("screenshot", 4)):
        node = emu.get(key, {})
        if "mode" in node and (not isinstance(node["mode"], str)
                               or (route_vars and node["mode"]
                                   not in route_vars[idx])):
            raise RuntimeError(
                f"REJECT config-emulation-{key} {key}={node!r}")
    return emu

def emulation_declaration(cfg, sources=()):
    """REQ-067 normalized emulation declaration; absent/disabled
    creates nothing. Missing sub-fields reject config-missing-field
    (template validation requires every field, no default-fill)."""
    raw = (cfg or {}).get("emulation")
    if raw is None:
        return json.loads(json.dumps(EMULATION_DEFAULT))
    _validate_emulation(cfg, sources)
    emu = raw
    missing = [f for f in ("enabled", "route", "host_arch",
                           "guest_arch", "probe_required",
                           "resources", "boot", "control", "logs",
                           "image", "snapshot", "input", "screenshot")
               if f not in emu]
    for key, fields in (
            ("resources", ("vcpu", "ram_mb", "display")),
            ("resources.display", ("width", "height", "dpi")),
            ("boot", ("install_timeout_s", "boot_timeout_s",
                      "stability_window_s", "guest_silence_bound_s")),
            ("control", ("route", "auth", "screen_latency_bound_ms")),
            ("control.auth", ("credential_name",)),
            ("logs", tuple(_EMU_LOGS)),
            ("image", ("name", "version", "format")),
            ("snapshot", ("mode", "name")),
            ("input", ("mode",)), ("screenshot", ("mode",))):
        node = emu
        for part in key.split("."):
            node = node.get(part) if isinstance(node, dict) else None
        if isinstance(node, dict):
            missing += [f"{key}.{f}" for f in fields if f not in node]
    if missing:
        raise RuntimeError(
            "REJECT config-missing-field fields="
            + ",".join("emulation." + f for f in missing))
    res, boot, ctl = emu["resources"], emu["boot"], emu["control"]
    return {"enabled": emu["enabled"], "route": emu["route"],
            "host_arch": emu["host_arch"],
            "guest_arch": emu["guest_arch"],
            "probe_required": emu["probe_required"],
            "resources": {"vcpu": int(res["vcpu"]),
                          "ram_mb": int(res["ram_mb"]),
                          "display": {
                              k: int(res["display"][k])
                              for k in ("width", "height", "dpi")}},
            "boot": {k: int(boot[k]) for k in (
                "install_timeout_s", "boot_timeout_s",
                "stability_window_s", "guest_silence_bound_s")},
            "control": {"route": ctl["route"],
                        "auth": {"credential_name":
                                 ctl["auth"]["credential_name"]},
                        "screen_latency_bound_ms":
                            int(ctl["screen_latency_bound_ms"])},
            "logs": dict(_EMU_LOGS),
            "image": {k: emu["image"][k]
                      for k in ("name", "version", "format")},
            "snapshot": {k: emu["snapshot"][k]
                         for k in ("mode", "name")},
            "input": {"mode": emu["input"]["mode"]},
            "screenshot": {"mode": emu["screenshot"]["mode"]}}

def _validate_config(cfg):
    if not isinstance(cfg, dict):
        raise RuntimeError("REJECT config-not-object")
    cfg = _strip_comments(cfg)
    _reject_credential_keys(cfg)
    # run_id/datasource_uid are not template fields (#125): run identity
    # is the workflow RUN_ID, datasource lives under grafana — either
    # at top level rejects unknown instead of being silently dropped
    unknown = set(cfg) - {"grafana", "sources", "inspection", "attempt",
                          "runtime_tests", "control", "emulation"}
    if unknown:
        raise RuntimeError(f"REJECT config-unknown-key keys={sorted(unknown)}")
    attempt = cfg.get("attempt", "Sherbo-Gsi-attempt")
    if not isinstance(attempt, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _.-]*", attempt):
        raise RuntimeError(f"REJECT config-attempt-name attempt={attempt!r}")
    grafana = cfg.get("grafana", {})
    if not isinstance(grafana, dict):
        raise RuntimeError("REJECT config-grafana-shape")
    g_unknown = set(grafana) - set(GRAFANA_HOME)
    if g_unknown:
        raise RuntimeError(
            f"REJECT config-grafana-unknown-key keys={sorted(g_unknown)}")
    home = dict(GRAFANA_HOME, **grafana)
    for field in ("push_url", "query_url", "user_id"):
        if home[field] != GRAFANA_HOME[field]:
            raise RuntimeError(
                f"REJECT config-grafana-home field={field} "
                f"pinned={GRAFANA_HOME[field]}")
    ds_uid = home["datasource_uid"]
    if not isinstance(ds_uid, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", ds_uid):
        raise RuntimeError(f"REJECT config-datasource-uid uid={ds_uid!r}")
    raw = cfg.get("sources")
    if "sources" not in cfg:
        # #272: absent sources is named with every other absent field
        # in the config-missing-field reject below, never alone here;
        # present fields still validate by their own name first
        raw = []
    elif not isinstance(raw, list) or not raw:
        raise RuntimeError("REJECT config-sources-empty")
    sources, seen = [], set()
    for item in raw:
        if isinstance(item, str):
            item = {"name": item, "plantable": True}
        if not isinstance(item, dict) or set(item) - {"name", "plantable"}:
            raise RuntimeError(f"REJECT config-source-shape item={item!r}")
        name, plantable = item.get("name"), item.get("plantable", True)
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _.-]*", name):
            raise RuntimeError(f"REJECT config-source-name name={name!r}")
        if name == AUDIT_SRC:
            raise RuntimeError("REJECT config-source-is-audit-stream")
        if name in seen:
            raise RuntimeError(f"REJECT config-source-duplicate name={name}")
        if not isinstance(plantable, bool):
            raise RuntimeError(f"REJECT config-source-plantable name={name}")
        if sources and plantable:
            # #128: tee streams the primary job log only; a plantable
            # secondary could never plant in its own source, so it
            # rejects by name until per-source planting exists
            raise RuntimeError(
                f"REJECT config-source-plantable-secondary name={name}")
        seen.add(name); sources.append({"name": name, "plantable": plantable})
    insp = cfg.get("inspection", {})
    if not isinstance(insp, dict) or set(insp) - {"challenge_gap_min_s", "challenge_gap_max_s"}:
        raise RuntimeError("REJECT config-inspection-shape")
    lo = insp.get("challenge_gap_min_s", 60); hi = insp.get("challenge_gap_max_s", 600)
    # countdown pin (AGENTS.md): random 60-600s; config may only narrow it
    if not (type(lo) in (int, float) and type(hi) in (int, float)
            and lo % 1 == 0 and hi % 1 == 0 and 60 <= lo <= hi <= 600):
        raise RuntimeError(f"REJECT config-inspection-gaps min={lo!r} max={hi!r}")
    lo, hi = int(lo), int(hi)
    rt = cfg.get("runtime_tests", list(RUNTIME_TESTS))
    if not isinstance(rt, list) or not rt:
        raise RuntimeError("REJECT config-runtime-tests-empty")
    names = []
    for item in rt:
        if isinstance(item, dict) and set(item) != {"name"}:
            raise RuntimeError(f"REJECT config-runtime-test-shape item={item!r}")
        name = item.get("name") if isinstance(item, dict) else item
        if name not in RUNTIME_TESTS or name in names:
            raise RuntimeError(f"REJECT config-runtime-test name={name!r}")
        names.append(name)
    missing = [n for n in RUNTIME_TESTS if n not in names]
    if missing:  # #127: subset omits a gated test — reject by name
        raise RuntimeError(
            f"REJECT config-runtime-tests-missing missing={','.join(missing)}")
    # #216: no template field is default-filled. Present-but-bad values
    # already rejected above by their own name; an absent field (top,
    # grafana, inspection, or a source's plantable) rejects here.
    control = _validate_control(cfg)
    _validate_emulation(cfg, sources)
    absent = [f for f in ("attempt", "grafana", "sources", "inspection",
                          "runtime_tests", "control", "emulation")
              if f not in cfg]
    emu = cfg.get("emulation")
    if isinstance(emu, dict):
        absent += [f"emulation.{f}" for f in
                   ("enabled", "route", "host_arch", "guest_arch",
                    "probe_required", "resources", "boot", "control",
                    "logs", "image", "snapshot", "input",
                    "screenshot") if f not in emu]
        for key, fields in (
                ("resources", ("vcpu", "ram_mb", "display")),
                ("resources.display", ("width", "height", "dpi")),
                ("boot", ("install_timeout_s", "boot_timeout_s",
                          "stability_window_s",
                          "guest_silence_bound_s")),
                ("control", ("route", "auth",
                             "screen_latency_bound_ms")),
                ("control.auth", ("credential_name",)),
                ("logs", tuple(_EMU_LOGS)),
                ("image", ("name", "version", "format")),
                ("snapshot", ("mode", "name")),
                ("input", ("mode",)), ("screenshot", ("mode",))):
            node = emu
            for part in key.split("."):
                node = (node.get(part)
                        if isinstance(node, dict) else None)
            if isinstance(node, dict):
                absent += [f"emulation.{key}.{f}" for f in fields
                           if f not in node]
    absent += [f"control.{f}" for f in
               ("enabled", "route", "fallback_route", "host_pattern",
                "auth", "heartbeat_max_gap_s", "latency_bound_s",
                "challenge")
               if isinstance(cfg.get("control"), dict)
               and f not in cfg["control"]]
    absent += [f"control.challenge.{f}" for f in
               ("enabled", "route", "fallback_route", "auth",
                "answer_window_s", "mirror")
               if isinstance(cfg.get("control"), dict)
               and isinstance(cfg["control"].get("challenge"), dict)
               and f not in cfg["control"]["challenge"]]
    absent += [f"grafana.{f}" for f in GRAFANA_HOME
               if isinstance(cfg.get("grafana"), dict)
               and f not in cfg["grafana"]]
    absent += [f"inspection.{f}" for f in
               ("challenge_gap_min_s", "challenge_gap_max_s")
               if isinstance(cfg.get("inspection"), dict)
               and f not in cfg["inspection"]]
    absent += [f"sources.{i}.plantable" for i, item in enumerate(raw)
               if isinstance(item, str) or "plantable" not in item]
    if absent:
        raise RuntimeError(
            f"REJECT config-missing-field fields={','.join(absent)}")
    if isinstance(emu, dict) and emu.get("enabled"):
        # #551 TPKG-EMU-06: an enabled route adds the guest sources
        # plantable=false, so panels, the owner selector, challenge
        # last-5 and stream heartbeats all include the guest
        have = {src["name"] for src in sources}
        sources = sources + [{"name": name, "plantable": False}
                             for name in _EMU_LOGS.values()
                             if name not in have]
    return {"attempt": attempt, "grafana": home, "sources": sources,
            "runtime_tests": names,
            "control": control_declaration(cfg),
            "emulation": emulation_declaration(cfg, sources),
            "inspection": {"challenge_gap_min_s": lo, "challenge_gap_max_s": hi}}

# #42: the exact dispatchable controls; clean-audit choice options must
# equal this tuple (fixture-asserted), anything else rejects by name
CONTROLS = ("none", "plant-off", "lossy", "buffered", "diag-tail-broken",
            "diag-hang", "heartbeat-stale", "plant-source-direct",
            "plant-source-lost", "anomaly")

def _duration(v, lo, hi):
    if not re.fullmatch(r"\d+", str(v)) or not lo <= int(v) <= hi:
        raise RuntimeError(f"REJECT duration-invalid duration_s={v!r} allowed={lo}..{hi}")
    return int(v)

def validate_dispatch(kind, v):
    """#42: typed choice/number inputs are the first gate; this is the
    in-workflow/code gate behind them (choice inputs cannot be dispatched
    invalid via API, env/code paths can). Rejects by name before any work.
    Returns the validated duration_s."""
    if kind not in ("audit", "owner"):
        raise RuntimeError(f"REJECT unknown-kind kind={kind!r}")
    if kind == "audit":
        if v.get("control") not in CONTROLS:
            raise RuntimeError(f"REJECT unknown-control control={v.get('control')!r} allowed={','.join(CONTROLS)}")
        dur = _duration(v.get("duration_s", "90"), 10, 1200)
        # #132: an unfittable gap/duration combo rejects pre-launch here,
        # not at runtime after watch/folder/fixtures. Buffered defers
        # challenges by design, so it keeps its short-run exemption.
        target = 3 if dur >= 600 else 2 if dur >= 180 else 1
        lo = CONFIG["inspection"]["challenge_gap_min_s"]
        if v["control"] != "buffered" and 1 + lo * (target - 1) > dur - 30:
            raise RuntimeError(
                f"REJECT config-inspection-gaps-cannot-fit challenges={target} "
                f"duration_s={dur} gap_min_s={lo}")
        return dur
    if v.get("mode") != "watch":
        raise RuntimeError(f"REJECT unknown-mode mode={v.get('mode')!r} allowed=watch")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", v.get("run") or ""):
        raise RuntimeError(f"REJECT run-invalid run={v.get('run')!r}")
    return _duration(v.get("duration_s", "600"), 1, 1500)

CONTROL = "none"  # set by audit() only; fixtures importing this module
# under a control dispatch must not arm control behaviour (#35)
CONFIG = load_config()
for _var, _field in (("LOKI_PUSH_URL", "push_url"),
                     ("LOKI_USER_ID", "user_id")):
    if os.environ.get(_var) and os.environ[_var] != CONFIG["grafana"][_field]:
        raise RuntimeError(
            f"REJECT config-grafana-env-mismatch env={_var} field={_field}")
PUSH = CONFIG["grafana"]["push_url"]
QUERY = CONFIG["grafana"]["query_url"]
UID = CONFIG["grafana"]["user_id"]
SOURCES = CONFIG["sources"]
SRC = SOURCES[0]["name"]  # primary: tee/prove job-log accounting, as proven
ATTEMPT = CONFIG["attempt"]

def stream_selector(source, attempt=None):
    """#29 remainder: streams are attempt-scoped by label, not only by
    run= inside the line — another attempt's lines share job/source but
    never this selector, so they cannot enter queries, panels or proof.
    Owner read LBAC selector stays a subset ({job,source} classes), so
    the extra label is admitted; #30 extends that selector per source."""
    a = ATTEMPT if attempt is None else attempt
    def esc(v):
        return v.replace("\\", "\\\\").replace('"', '\\"')
    return f'{{job="clean-log-agent",attempt="{esc(a)}",source="{esc(source)}"}}'


# #30 remainder: new Action per runner + owner read-selector extension.
# Both are bootstrap work on the template file, never runner work: the generator runs
# where the repo is edited, the selector ensure needs the Grafana Cloud
# bootstrap token (env only) which is deliberately not a runner secret.
OWNER_READ_POLICY = "clean-owner-read"
OWNER_READ_POLICY_ID = "d4fb800d-018d-45a1-afe3-f5d7e2a79850"
GRAFANA_CLOUD_REGION = "prod-eu-central-0"  # stack pinkimpatiens2422
GRAFANA_STACK_ID = "1971745"
# #134 token registry (docs/grafana-tokens.md): every day-to-day Grafana
# Cloud access policy by name -> (id, exact scopes). The bootstrap audit
# reads each back by name before use; a widened/extra/missing policy
# rejects by name. Loki tokens have no identity endpoint, so policy
# read-back by the bootstrap (never a runner secret) is the named
# exception to in-runner scope proof; the folder SA is verified in-runner.
GRAFANA_POLICIES = {
    "clean-log-write": ("1c182715-3980-44e4-88f8-c2005e941557",
                        ("logs:write",)),
    "clean-log-read": ("83d4d805-3856-401b-a8ae-ea9e8a0dc858",
                       ("logs:read",)),
    "clean-owner-read": (OWNER_READ_POLICY_ID, ("logs:read",)),
    "clean-owner-write": ("35cea444-0b22-4319-9039-424e00be6668",
                          ("logs:write",)),
}
RETENTION_FLOOR_DAYS = 14  # Grafana Cloud free-tier floor; live value read back

# #214 effective permission: policy name/scope read-back proves what a
# policy says, not what its token can do. The probe proves each token
# live against Loki: write tokens push and cannot read, read tokens
# read and cannot push, and owner-read LBAC admits the configured
# sources + audit stream while filtering a foreign source whose probe
# line provably exists (clean-log-read finds it first).
EFFECTIVE_TOKEN_ENV = {
    "clean-log-write": "LOKI_WRITE_TOKEN",
    "clean-log-read": "LOKI_READ_TOKEN",
    "clean-owner-read": "LOKI_OWNER_READ_TOKEN",
    "clean-owner-write": "LOKI_OWNER_WRITE_TOKEN",
}


def effective_tokens_from_env(env):
    return {policy: env.get(var, "")
            for policy, var in EFFECTIVE_TOKEN_ENV.items()}


def _loki_probe_http(attempt):
    def call(op, source, token, nonce):
        line = f"GRAFANA-EFFECTIVE-PROBE nonce={nonce} source={source}"
        try:
            if op == "push":
                body = json.dumps({"streams": [{
                    "stream": {"job": "clean-log-agent",
                               "attempt": attempt, "source": source},
                    "values": [[str(time.time_ns()), line]]}]}).encode()
                with urllib.request.urlopen(
                        _req(PUSH, token, body), timeout=30) as r:
                    return r.status, False
            end = time.time_ns()
            q = stream_selector(source, attempt) + f' |= "{nonce}"'
            url = (f"{QUERY}?query=" + urllib.parse.quote(q)
                   + f"&start={end - 3600 * 10**9}&end={end}"
                   + "&limit=10&direction=backward")
            with urllib.request.urlopen(_req(url, token), timeout=30) as r:
                data = json.load(r)
            found = any(nonce in v[1]
                        for s in data["data"]["result"]
                        for v in s["values"])
            return 200, found
        except urllib.error.HTTPError as e:
            return e.code, False
    return call


def effective_grafana_probe(tokens, attempt, sources, http=None,
                            nonce=None, attempts=7, sleep_s=2):
    tokens = tokens or {}
    unknown = sorted(set(tokens) - set(GRAFANA_POLICIES))
    if unknown:
        raise RuntimeError("REJECT grafana-effective-token-unknown "
                           f"policies={','.join(unknown)}")
    for policy in GRAFANA_POLICIES:
        if not tokens.get(policy):
            raise RuntimeError(
                "REJECT grafana-effective-token-missing "
                f"policy={policy} env={EFFECTIVE_TOKEN_ENV[policy]}")
    nonce = nonce or hashlib.sha256(os.urandom(16)).hexdigest()[:16]
    if not re.fullmatch(r"[0-9a-f]{8,64}", nonce):
        raise RuntimeError(f"REJECT grafana-effective-nonce-invalid "
                           f"nonce={nonce!r}")
    names = [s.get("name") if isinstance(s, dict) else s
             for s in sources or []]
    if not names or not all(isinstance(n, str) and n for n in names):
        raise RuntimeError("REJECT grafana-effective-sources-empty")
    allowed = names[0]
    foreign = "grafana-audit-probe"
    while foreign in names or foreign == AUDIT_SRC:
        foreign += "-foreign"
    http = http or _loki_probe_http(attempt)
    checks = 0
    pushes = [("clean-log-write", n) for n in names]
    pushes += [("clean-log-write", foreign),
               ("clean-owner-write", AUDIT_SRC)]
    for policy, source in pushes:
        status, _ = http("push", source, tokens[policy], nonce)
        checks += 1
        if status not in (200, 204):
            raise RuntimeError(
                "REJECT grafana-effective-write-denied "
                f"policy={policy} source={source} http={status}")
    for policy in ("clean-log-read", "clean-owner-read"):
        status, _ = http("push", allowed, tokens[policy], nonce)
        checks += 1
        if status not in (401, 403):
            raise RuntimeError(
                "REJECT grafana-effective-write-allowed "
                f"policy={policy} http={status}")
    for policy in ("clean-log-write", "clean-owner-write"):
        status, _ = http("query", allowed, tokens[policy], nonce)
        checks += 1
        if status not in (401, 403):
            raise RuntimeError(
                "REJECT grafana-effective-read-allowed "
                f"policy={policy} http={status}")
    want = tuple([("clean-log-read", n) for n in names]
                 + [("clean-log-read", foreign)]
                 + [("clean-owner-read", n) for n in names]
                 + [("clean-owner-read", AUDIT_SRC)])
    missing = [(p, s, 0) for p, s in want]
    for attempt_no in range(attempts):
        still = []
        for policy, source, _ in missing:
            status, found = http("query", source, tokens[policy], nonce)
            checks += 1
            if status != 200 or not found:
                still.append((policy, source, status))
        missing = still
        if not missing:
            break
        if attempt_no < attempts - 1:
            time.sleep(sleep_s)
    if missing:
        policy, source, status = missing[0]
        raise RuntimeError(
            "REJECT grafana-effective-read-denied "
            f"policy={policy} source={source} http={status}")
    # foreign line exists (clean-log-read found it above); owner-read
    # must be filtered by LBAC, not merely unlucky
    status, found = http("query", foreign,
                         tokens["clean-owner-read"], nonce)
    checks += 1
    if status != 200:
        raise RuntimeError(
            "REJECT grafana-effective-read-denied "
            f"policy=clean-owner-read source={foreign} http={status}")
    if found:
        raise RuntimeError(
            "REJECT grafana-effective-lbac-widened "
            f"source={foreign}")
    return {"effective": "exact", "checks": checks, "nonce": nonce,
            "foreign_source": foreign}

def generate_runner_workflow(slug, cfg, audit_workflow, existing):
    """Derive .github/workflows/runner-<slug>.yml from clean-audit.yml with
    the filled attempt config pinned in. Dispatch-only (a generated runner
    must not double-fire on push), same permissions/pinned actions/
    timeouts/secret names as the audit workflow — only name, concurrency group
    and the pinned config differ. Byte-stable for the same input."""
    if not isinstance(slug, str) or len(slug) > 40 or not re.fullmatch(
            r"[a-z0-9]([a-z0-9-]*[a-z0-9])?", slug):
        raise RuntimeError(f"REJECT runner-slug-invalid slug={slug!r}")
    stems = {re.sub(r"\.ya?ml$", "", f) for f in existing}
    if slug in stems or f"runner-{slug}" in stems:
        raise RuntimeError(f"REJECT runner-slug-collision slug={slug}")
    conf = _validate_config(cfg)  # bad attempt/source names reject by name
    anchors = ["name: clean-audit\n", "  push:\n    branches: [clean-log-agent]\n",
               "      attempt_config: {type: string, required: false, default: ''}\n",
               "group: attempt-${{ fromJSON(inputs.attempt_config || '{}')"
               ".attempt || 'Sherbo-Gsi-attempt' }}"]
    for a in anchors:
        if audit_workflow.count(a) != 1:
            raise RuntimeError(f"REJECT runner-audit-workflow-drift anchor={a.strip()!r}")
    env_line = "ATTEMPT_CONFIG_JSON: ${{ inputs.attempt_config }}"
    if audit_workflow.count(env_line) != 3:  # audit + prove + control-check
        raise RuntimeError("REJECT runner-audit-workflow-drift anchor=attempt-config-env")
    # #131: run identity carries run_attempt; prove/control-check inherit
    # the audit job's run id so a re-run of failed jobs cannot mix attempts
    if audit_workflow.count(
            "RUN_ID: clean-${{ github.run_id }}-${{ github.run_attempt }}") != 1 \
            or audit_workflow.count("RUN_ID: ${{ needs.audit.outputs.run_id }}") != 2:
        raise RuntimeError("REJECT runner-audit-workflow-drift anchor=run-id")
    # #275: same-attempt lock queues, never cancels - a cancel drift in
    # clean-audit rejects by name instead of generating a runner whose
    # second dispatch cancels the running attempt. Scoped to the
    # concurrency block exact (reviewer): a true value masked by a
    # comment or unrelated false occurrence, a duplicate key, or a
    # second concurrency block all reject, never a substring count.
    if len(re.findall(r"(?m)^concurrency:$", audit_workflow)) != 1 \
            or len(re.findall(r"(?m)^\s*cancel-in-progress:",
                              audit_workflow)) != 1 \
            or not re.search(
                r"(?m)^concurrency:\n(?:  #[^\n]*\n)*"
                r"  group: attempt-[^\n]*\n"
                r"  cancel-in-progress: false$", audit_workflow):
        raise RuntimeError(
            "REJECT runner-audit-workflow-drift anchor=concurrency-cancel")
    # #213: permissions/timeouts are pinned, never inherited drift —
    # a widened/narrowed/added/removed value in clean-audit rejects
    # by name instead of silently generating a drifted runner.
    if audit_workflow.count(
            "permissions:\n  actions: write\n  contents: read\n"
            "jobs:\n") != 1 \
            or audit_workflow.count(
                "    permissions:\n      actions: write\n"
                "      contents: read\n      issues: write\n") != 1 \
            or len(re.findall(r"(?m)^\s*permissions:", audit_workflow)) != 2:
        raise RuntimeError(
            "REJECT runner-audit-workflow-drift anchor=permissions")
    if [int(v) for v in re.findall(
            r"timeout-minutes: (\d+)", audit_workflow)] != [
            65, 2, 2, 2, 2, 5, 5, 15, 2, 40, 15, 10, 2, 8, 10, 2, 8]:
        raise RuntimeError(
            "REJECT runner-audit-workflow-drift anchor=timeouts")
    pinned = json.dumps(conf, sort_keys=True, separators=(",", ":"))
    out = audit_workflow.replace("name: clean-audit\n", f"name: runner-{slug}\n", 1)
    out = out.replace(anchors[1], "", 1)  # dispatch-only, no push trigger
    out = out.replace(anchors[2], "", 1)  # config pinned, not an input
    # #131: same-attempt concurrency lock, pinned to this runner's attempt
    out = out.replace(anchors[3], f"group: attempt-{conf['attempt']}", 1)
    out = out.replace(env_line,
                      "ATTEMPT_CONFIG_JSON: '" + pinned.replace("'", "''") + "'")
    # REQ-065 (#528): control+challenge channel auto-created by the
    # audit process itself from the template declaration (pinggy
    # tunnel + signed-comment fallback, secrets by name in the audit
    # step env); generated runners inherit it, no controller steps.
    header = (f"# Generated by clean/log_agent.py new-runner (#30) — do not edit by hand.\n"
              f"# slug={slug} attempt={conf['attempt']} "
              f"sources={','.join(s['name'] for s in conf['sources'])}\n"
              f"# Regenerate: python3 clean/log_agent.py new-runner {slug} <config>\n")
    out = header + out.rstrip("\n") + "\n"
    triggers, in_on = [], False
    for line in out.splitlines():
        if line.strip().strip("\"'") == "on:" and not line.startswith(" "):
            in_on = True; continue
        if in_on and line and not line.startswith(" "):
            break
        m = in_on and re.fullmatch(r"  [\"']?([A-Za-z_]+)[\"']?:.*", line)
        if m:  # quoted YAML keys are still trigger keys
            triggers.append(m.group(1))
    if triggers != ["workflow_dispatch"] or "\n  push:" in out \
            or "inputs.attempt_config" in out \
            or f"name: runner-{slug}\n" not in out \
            or f"group: attempt-{conf['attempt']}\n" not in out \
            or out.count("ATTEMPT_CONFIG_JSON: '") != 3 \
:
        raise RuntimeError(f"REJECT runner-generated-invalid slug={slug} "
                           f"triggers={triggers}")
    return out

def owner_read_selector(sources):
    """Exact LBAC selector admitting every configured source plus the audit
    stream, nothing else: escaped, sorted, deduped, no job matcher (the
    job label is never widened or narrowed by this selector)."""
    names = []
    for s in sources or []:
        name = s.get("name") if isinstance(s, dict) else s
        if not isinstance(name, str) or not re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9 _.-]*", name):
            raise RuntimeError(f"REJECT owner-selector-source-name name={name!r}")
        names.append(name)
    if not names:
        raise RuntimeError("REJECT owner-selector-sources-empty")
    return '{source=~"' + "|".join(
        re.sub(r"([\\.+*?()|\[\]{}^$\"])", r"\\\1", n)
        for n in sorted(set(names) | {AUDIT_SRC})) + '"}'

def _cloud_http(method, url, token, body=None):
    parts = urllib.parse.urlsplit(url)
    base = "/api/v1/accesspolicies"
    if parts.scheme != "https" or parts.netloc != "grafana.com" \
            or not (parts.path == base or parts.path.startswith(base + "/")):
        raise RuntimeError(f"REJECT owner-selector-url url={url!r}")
    req = urllib.request.Request(url, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {token}",
                 "Content-Type": "application/json"})
    for attempt in range(5):  # bounded retry, idempotent GET only (#134)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, e.read()[:200].decode("utf-8", "replace")
        except (http.client.IncompleteRead, ConnectionError,
                urllib.error.URLError):
            if method != "GET" or attempt == 4:
                raise
            time.sleep(0.5 * (attempt + 1))

def _verify_owner_policy(p):
    """Identity of the one policy this ensure may touch; anything else is
    a wrong-policy defect, rejected by name before any update."""
    if p.get("id") != OWNER_READ_POLICY_ID:
        raise RuntimeError(f"REJECT owner-selector-policy-id id={p.get('id')!r}")
    if p.get("scopes") != ["logs:read"]:
        raise RuntimeError(f"REJECT owner-selector-scopes scopes={p.get('scopes')!r}")
    if p.get("status") != "active":
        raise RuntimeError(f"REJECT owner-selector-status status={p.get('status')!r}")
    realms = p.get("realms") or []
    if len(realms) != 1 or realms[0].get("type") != "stack" \
            or str(realms[0].get("identifier")) != GRAFANA_STACK_ID:
        raise RuntimeError(f"REJECT owner-selector-realm realms={realms!r}")
    label = realms[0].get("labelPolicies") or []
    if len(label) > 1:
        raise RuntimeError("REJECT owner-selector-label-policies count="
                           f"{len(label)}")
    return label[0].get("selector") if label else None

def ensure_owner_read_selector(sources, token, http=None, exact=False):
    """Bootstrap: extend clean-owner-read's LBAC selector to exactly the
    configured sources + audit stream. No-op when already exact; POST
    update (Grafana Cloud API) only when the current selector is a strict
    subset; a widened/foreign selector, wrong policy, extra scopes or a
    mismatched read-back reject by name. Token is the cloud bootstrap,
    env-only at the CLI, never a runner secret, no fallback.
    exact=True (#209) is the deliberate operator narrowing back to the
    configured set after a source is retired or a multi-source proof
    ends: a current selector naming extra plain sources is set exact,
    but a foreign-shaped selector (regex/wildcard) still rejects
    untouched, and the default mode never narrows silently."""
    if not token:
        raise RuntimeError("REJECT owner-selector-token-missing "
                           "env=GRAFANA_CLOUD_TOKEN")
    selector = owner_read_selector(sources)
    http = http or _cloud_http
    base = "https://grafana.com/api/v1/accesspolicies"
    q = f"?region={GRAFANA_CLOUD_REGION}"
    status, data = http("GET", f"{base}{q}&name={OWNER_READ_POLICY}", token)
    if status != 200 or not isinstance(data, dict):
        raise RuntimeError(f"REJECT owner-selector-http op=list status={status}")
    found = [p for p in data.get("items") or []
             if isinstance(p, dict) and p.get("name") == OWNER_READ_POLICY]
    if not found:
        raise RuntimeError("REJECT owner-selector-policy-missing "
                           f"name={OWNER_READ_POLICY}")
    if len(found) > 1:
        raise RuntimeError("REJECT owner-selector-policy-duplicate "
                           f"name={OWNER_READ_POLICY}")
    policy = found[0]
    current = _verify_owner_policy(policy)
    if current == selector:
        return {"selector": selector, "changed": False,
                "policy_id": OWNER_READ_POLICY_ID}
    if current is not None:
        m = re.fullmatch(r'\{source=~"([^"]*)"\}', current)
        if not m:
            raise RuntimeError("REJECT owner-selector-current-shape "
                               f"selector={current!r}")
        raw_alts = [a for a in m.group(1).split("|") if a]
        have = {re.sub(r"\\(.)", r"\1", a) for a in raw_alts}
        want = {s.get("name") if isinstance(s, dict) else s for s in sources}
        extra = sorted(have - want - {AUDIT_SRC})
        # plain only when the raw alternative is the canonical escaped
        # form: an unescaped dot (app.log) admits more than its name
        foreign = [a for a in raw_alts
                   if a != re.sub(r"([\\.+*?()|\[\]{}^$\"])", r"\\\1",
                                  re.sub(r"\\(.)", r"\1", a))
                   or not re.fullmatch(
                       r"[A-Za-z0-9][A-Za-z0-9 _.-]*",
                       re.sub(r"\\(.)", r"\1", a))]
        if extra and not (exact and not foreign):
            # admits sources this config does not name: never narrow
            # silently; explicit exact mode narrows plain extras only
            raise RuntimeError(f"REJECT owner-selector-widened extra={extra}")
    body = {"scopes": ["logs:read"],
            "realms": [{"type": "stack", "identifier": GRAFANA_STACK_ID,
                        "labelPolicies": [{"selector": selector}]}]}
    for k in ("displayName", "status", "conditions"):
        if k in policy:
            body[k] = policy[k]  # preserved exact, never widened/removed
    status, _ = http("POST", f"{base}/{OWNER_READ_POLICY_ID}{q}", token, body)
    if status != 200:
        raise RuntimeError(f"REJECT owner-selector-http op=update status={status}")
    status, back = http("GET", f"{base}/{OWNER_READ_POLICY_ID}{q}", token)
    preserved = all(back.get(k) == body.get(k) for k in
                    ("displayName", "status", "conditions")) \
        if isinstance(back, dict) else False
    if status != 200 or not isinstance(back, dict) \
            or back.get("name") != OWNER_READ_POLICY or not preserved \
            or _verify_owner_policy(back) != selector:
        raise RuntimeError("REJECT owner-selector-readback-mismatch "
                           f"status={status} selector={selector}")
    return {"selector": selector, "changed": True,
            "policy_id": OWNER_READ_POLICY_ID}

def _grafana_http(url, token):
    def call(method, path, body=None):
        req = urllib.request.Request(url.rstrip("/") + path, method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Authorization": f"Bearer {token}",
                     "Content-Type": "application/json"})
        for attempt in range(5):  # bounded retry, GET only (#134)
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    return r.status, json.load(r)
            except urllib.error.HTTPError as e:
                return e.code, e.read()[:200].decode("utf-8", "replace")
            except (http.client.IncompleteRead, ConnectionError,
                    urllib.error.URLError):
                if method != "GET" or attempt == 4:
                    raise
                time.sleep(0.5 * (attempt + 1))
    return call

def _retention_days(http):
    """#134: live logs retention from the usage datasource limit metric
    (retention_period, nanoseconds, pinned stack) — asserted, never
    assumed from the plan name. Below the free-tier floor rejects."""
    q = urllib.parse.quote(
        'grafanacloud_logs_instance_limits{limit_name="retention_period",'
        f'stack_id="{GRAFANA_STACK_ID}"}}')
    code, data = http("GET", "/api/datasources/proxy/uid/grafanacloud-usage"
                             f"/api/v1/query?query={q}")
    result = (data.get("data") or {}).get("result") \
        if code == 200 and isinstance(data, dict) else None
    if not result or len(result) != 1:
        raise RuntimeError(f"REJECT retention-unreadable http={code}")
    try:
        days = int(float(result[0]["value"][1])) // (86400 * 10**9)
    except (KeyError, IndexError, TypeError, ValueError):
        raise RuntimeError("REJECT retention-unreadable shape=bad-value")
    if days < RETENTION_FLOOR_DAYS:
        raise RuntimeError(f"REJECT retention-below-floor days={days} "
                           f"floor={RETENTION_FLOOR_DAYS}")
    return days

def _folder_permissions(back, uid):
    """#134: permission state read back exact — no ACL, editable by the
    folder SA, never admin. Anything else is a widened folder."""
    if back.get("hasAcl") is not False or back.get("canAdmin") is not False \
            or back.get("canEdit") is not True:
        raise RuntimeError(f"REJECT folder-permissions-mismatch uid={uid} "
                           f"hasAcl={back.get('hasAcl')} "
                           f"canAdmin={back.get('canAdmin')} "
                           f"canEdit={back.get('canEdit')}")

def audit_grafana(cloud_token, url, folder_token, attempt, sources, ds_uid,
                  cloud_http=None, stack_http=None, effective_tokens=None,
                  loki_http=None):
    """#134 bootstrap audit, run before dispatch (bootstrap token env-only,
    never a runner secret): every access policy read back by name with
    exact id/scopes/status/realm/selector, folder SA identity, datasource,
    retention, folder/dashboard permission state and alert-rule state
    read back exact, then #214 effective permission probed live per
    token. Name-only scope proof never passes. Any widening rejects
    by name."""
    if not cloud_token:
        raise RuntimeError("REJECT grafana-audit-token-missing "
                           "env=GRAFANA_CLOUD_TOKEN")
    if not folder_token:
        raise RuntimeError("REJECT grafana-audit-token-missing "
                           "env=GRAFANA_FOLDER_TOKEN")
    effective_tokens = effective_tokens or {}
    unknown = sorted(set(effective_tokens) - set(GRAFANA_POLICIES))
    if unknown:
        raise RuntimeError("REJECT grafana-effective-token-unknown "
                           f"policies={','.join(unknown)}")
    for policy in GRAFANA_POLICIES:
        if not effective_tokens.get(policy):
            raise RuntimeError(
                "REJECT grafana-effective-token-missing "
                f"policy={policy} env={EFFECTIVE_TOKEN_ENV[policy]}")
    cloud_http = cloud_http or _cloud_http
    base = "https://grafana.com/api/v1/accesspolicies"
    status, data = cloud_http(
        "GET", f"{base}?region={GRAFANA_CLOUD_REGION}", cloud_token)
    items = data.get("items") if status == 200 and isinstance(data, dict) \
        else None
    if items is None:
        raise RuntimeError(f"REJECT grafana-policy-http status={status}")
    by_name = {p.get("name"): p for p in items if isinstance(p, dict)}
    if set(by_name) != set(GRAFANA_POLICIES) or len(items) != len(by_name):
        raise RuntimeError("REJECT grafana-policy-set "
                           f"got={sorted(str(n) for n in by_name)}")
    for name, (pid, scopes) in GRAFANA_POLICIES.items():
        p = by_name[name]
        if p.get("id") != pid:
            raise RuntimeError(f"REJECT grafana-policy-id name={name}")
        if tuple(p.get("scopes") or ()) != scopes:
            raise RuntimeError(f"REJECT grafana-policy-scopes name={name} "
                               f"scopes={p.get('scopes')!r}")
        realms = p.get("realms") or []
        if p.get("status") != "active" or len(realms) != 1 \
                or realms[0].get("type") != "stack" \
                or str(realms[0].get("identifier")) != GRAFANA_STACK_ID:
            raise RuntimeError(f"REJECT grafana-policy-realm name={name}")
        label = realms[0].get("labelPolicies") or []
        want = owner_read_selector(sources) \
            if name == OWNER_READ_POLICY else None
        got = label[0].get("selector") if len(label) == 1 else None
        if len(label) != (1 if want is not None else 0) or got != want:
            raise RuntimeError(f"REJECT grafana-policy-selector name={name}")
    http = stack_http or _grafana_http(url, folder_token)
    code, me = http("GET", "/api/user")
    if code != 200 or not isinstance(me, dict) \
            or me.get("name") != "gsi-attempt-folder" \
            or me.get("isGrafanaAdmin"):
        raise RuntimeError(f"REJECT folder-token-wrong-identity http={code}")
    code, ds = http("GET", f"/api/datasources/uid/{ds_uid}")
    if code != 200 or not isinstance(ds, dict) or ds.get("uid") != ds_uid \
            or ds.get("type") != "loki":
        raise RuntimeError(f"REJECT datasource-uid-unverified uid={ds_uid} "
                           f"http={code}")
    retention = _retention_days(http)
    code, folders = http("GET", "/api/folders")
    mine = [f for f in folders if f.get("title") == attempt] \
        if code == 200 and isinstance(folders, list) else []
    if len(mine) != 1:
        raise RuntimeError(f"REJECT folder-duplicate title={attempt} "
                           f"count={len(mine)}")
    uid = mine[0]["uid"]
    code, back = http("GET", f"/api/folders/{uid}")
    if code != 200 or back.get("uid") != uid or back.get("title") != attempt:
        raise RuntimeError(f"REJECT folder-readback-mismatch uid={uid} "
                           f"http={code}")
    _folder_permissions(back, uid)
    dash_uid = dash_uid_for(attempt)
    code, back = http("GET", f"/api/dashboards/uid/{dash_uid}")
    dash = back.get("dashboard", {}) if code == 200 else {}
    meta = back.get("meta", {}) if code == 200 else {}
    if code != 200 or meta.get("folderUid") != uid \
            or dash.get("uid") != dash_uid or dash.get("title") != attempt:
        raise RuntimeError(f"REJECT dashboard-readback-mismatch "
                           f"uid={dash_uid} http={code}")
    if meta.get("canAdmin") is not False or meta.get("canEdit") is not True:
        raise RuntimeError("REJECT dashboard-permissions-mismatch "
                           f"canAdmin={meta.get('canAdmin')} "
                           f"canEdit={meta.get('canEdit')}")
    code, alerts = http("GET", "/api/v1/provisioning/alert-rules")
    if code != 200 or alerts != []:
        raise RuntimeError(f"REJECT alert-rules-unexpected http={code} "
                           f"count={len(alerts) if isinstance(alerts, list) else '?'}")
    effective = effective_grafana_probe(
        effective_tokens, attempt, sources, http=loki_http)
    return {"policies": sorted(GRAFANA_POLICIES),
            "retention_days": retention, "alert_rules": 0,
            "folder_uid": uid, "dashboard_uid": dash_uid,
            "dashboard_version": dash.get("version"),
            "effective": effective["effective"],
            "effective_checks": effective["checks"]}

def dash_uid_for(attempt):
    slug = re.sub(r"[^a-z0-9-]", "-", attempt.lower()).strip("-")
    if slug == attempt.lower() and len(slug) <= 40:
        return slug
    return slug[:31] + "-" + hashlib.sha256(attempt.encode()).hexdigest()[:8]

dash_uid = dash_uid_for

def ensure_attempt_folder(url, token, attempt, sources, ds_uid, http=None,
                          wait_s=180, poll_s=2):
    """#29: the attempt's own Grafana folder, dashboard inside it with one
    panel per source plus the audit stream. Create-or-reuse by exact title;
    the read-back is the evidence, never the create response. Home stack is
    pinned (PLAN): a folder on any other stack is a wrong-home defect."""
    if not url:
        raise RuntimeError("REJECT folder-url-missing")
    if not token:
        raise RuntimeError("REJECT folder-token-missing")
    if url.rstrip("/") != GRAFANA_STACK_URL:
        raise RuntimeError(f"REJECT folder-wrong-stack url={url}")
    http = http or _grafana_http(url, token)
    # scoped token verified by name: any other service account (or a
    # dead token) rejects instead of managing the folder (#29)
    code, me = http("GET", "/api/user")
    if code != 200 or not isinstance(me, dict) or me.get("name") != "gsi-attempt-folder" \
            or me.get("isGrafanaAdmin"):
        raise RuntimeError(f"REJECT folder-token-wrong-identity http={code}")
    # datasource verified on the pinned stack before any panel points at
    # it: exact uid + loki type; a wrong uid is denied/absent there and
    # rejects by name, never silently panelled (#29)
    code, ds = http("GET", f"/api/datasources/uid/{ds_uid}")
    if code != 200 or not isinstance(ds, dict) or ds.get("uid") != ds_uid \
            or ds.get("type") != "loki":
        raise RuntimeError(f"REJECT datasource-uid-unverified uid={ds_uid} http={code}")
    retention = _retention_days(http)  # #134: asserted live every run
    code, folders = http("GET", "/api/folders")
    if code != 200 or not isinstance(folders, list):
        raise RuntimeError(f"REJECT folder-list-failed http={code}")
    mine = [f for f in folders if f.get("title") == attempt]
    if len(mine) > 1:
        raise RuntimeError(f"REJECT folder-duplicate title={attempt} count={len(mine)}")
    created = not mine
    if created:
        code, made = http("POST", "/api/folders", {"title": attempt})
        if code != 200 or not made.get("uid"):
            raise RuntimeError(f"REJECT folder-create-failed http={code}")
        uid = made["uid"]
    else:
        uid = mine[0]["uid"]
    if created:
        # A concurrent creator may have made a second folder, and the
        # folder list lags a just-created folder on Grafana Cloud
        # (#120 run 51605371987: create succeeded, immediate re-list
        # count=0). Poll bounded until the created folder lists exact;
        # a duplicate rejects at once, a list that never shows it
        # rejects folder-duplicate count=0 at the deadline.
        deadline = time.monotonic() + wait_s
        while True:
            code, folders = http("GET", "/api/folders")
            mine = [f for f in folders if f.get("title") == attempt] \
                if code == 200 and isinstance(folders, list) else []
            if len(mine) == 1 and mine[0].get("uid") == uid:
                break
            if mine or time.monotonic() >= deadline:
                raise RuntimeError(
                    f"REJECT folder-duplicate title={attempt} "
                    f"count={len(mine)}")
            time.sleep(poll_s)
    code, back = http("GET", f"/api/folders/{uid}")
    if code != 200 or back.get("uid") != uid or back.get("title") != attempt:
        raise RuntimeError(f"REJECT folder-readback-mismatch uid={uid} http={code}")
    # one bounded deadline for permission propagation (#120 anomaly
    # run 52912336498): Grafana Cloud permission state is eventually
    # consistent under parallel fresh-folder creation, so every
    # permission readback below polls exact until this deadline
    # instead of trusting a single racy read
    perm_deadline = time.monotonic() + wait_s
    if created or back.get("canAdmin") is True:
        # Creator-admin (#120): a folder this SA created gets its
        # own permission reset to Edit exact (Editor=Edit,
        # Viewer=View) unconditionally — gating the reset on the
        # first read raced ACL propagation (canAdmin=false read
        # before the creator ACL materialised, dashboard then born
        # canAdmin=true, run 52912336498). A reused folder already
        # exact (canAdmin=false) is never touched; a reused folder
        # reading canAdmin=true still self-heals.
        m = re.fullmatch(r"service-account:(\d+)", str(me.get("uid") or ""))
        if not m:
            raise RuntimeError("REJECT folder-sa-uid-unreadable")
        code, _ = http("POST", f"/api/folders/{uid}/permissions",
                       {"items": [{"userId": int(m.group(1)),
                                   "permission": 2},
                                  {"role": "Editor", "permission": 2},
                                  {"role": "Viewer", "permission": 1}]})
        if code != 200:
            raise RuntimeError(
                f"REJECT folder-permissions-update-failed http={code}")
        # fresh post-reset read: the pre-reset snapshot may already
        # read exact while ACL state is still widening
        code, back = http("GET", f"/api/folders/{uid}")
        if code != 200 or back.get("uid") != uid \
                or back.get("title") != attempt:
            raise RuntimeError(
                f"REJECT folder-readback-mismatch uid={uid} http={code}")
    while True:
        try:
            _folder_permissions(back, uid)  # #134: state exact
            break
        except RuntimeError:
            if time.monotonic() >= perm_deadline:
                raise
            time.sleep(poll_s)
            code, back = http("GET", f"/api/folders/{uid}")
            if code != 200 or back.get("uid") != uid \
                    or back.get("title") != attempt:
                raise RuntimeError(
                    f"REJECT folder-readback-mismatch uid={uid} http={code}")
    dash_uid = dash_uid_for(attempt)
    panels = [{"id": i + 1, "type": "logs", "title": name,
               "datasource": {"type": "loki", "uid": ds_uid},
               "targets": [{"refId": "A", "expr":
                   stream_selector(name, attempt)}],
               "gridPos": {"x": 0, "y": i * 8, "w": 24, "h": 8}}
              for i, name in enumerate([s["name"] for s in sources] + [AUDIT_SRC])]
    # #134: version-checked save — read the current version and save
    # against it with overwrite off, so a concurrent edit 412s by name
    # instead of being silently clobbered by a blind overwrite
    code, existing = http("GET", f"/api/dashboards/uid/{dash_uid}")
    if code == 200:
        version = (existing.get("dashboard") or {}).get("version")
        if not isinstance(version, int) or version < 0:
            raise RuntimeError("REJECT dashboard-version-unreadable "
                               f"uid={dash_uid}")
    elif code == 404:
        version = 0
    else:
        raise RuntimeError(f"REJECT dashboard-read-failed uid={dash_uid} "
                           f"http={code}")
    body = {"dashboard": {"uid": dash_uid, "title": attempt, "panels": panels,
                          "schemaVersion": 39, "version": version},
            "folderUid": uid, "overwrite": False}
    code, made = http("POST", "/api/dashboards/db", body)
    if code != 200 or made.get("uid") != dash_uid \
            or not isinstance(made.get("version"), int):
        raise RuntimeError(f"REJECT dashboard-create-failed http={code}")
    # exprs + datasource read back exact too: titles alone would let a
    # widened (attempt-less) panel pass as attempt-scoped
    def panel_shape(p):
        ds = p.get("datasource") or {}
        return (ds.get("type"), ds.get("uid"),
                tuple((t.get("expr"),
                       (t.get("datasource") or {}).get("uid"))
                      for t in p.get("targets") or []))
    want_expr = [panel_shape(p) for p in panels]
    while True:
        code, back = http("GET", f"/api/dashboards/uid/{dash_uid}")
        dash = back.get("dashboard", {}) if code == 200 else {}
        got = [p.get("title") for p in dash.get("panels", [])]
        got_expr = [panel_shape(p) for p in dash.get("panels", [])]
        meta = back.get("meta", {}) if code == 200 else {}
        if code != 200 or meta.get("folderUid") != uid \
                or dash.get("uid") != dash_uid \
                or dash.get("title") != attempt \
                or dash.get("version") != made["version"] \
                or got != [p["title"] for p in panels] \
                or got_expr != want_expr:
            raise RuntimeError(f"REJECT dashboard-readback-mismatch uid={dash_uid} http={code}")
        if meta.get("canAdmin") is False and meta.get("canEdit") is True:
            break
        # meta permission inheritance lags the folder reset under
        # parallel creation (run 52912336498: folder exact, meta
        # canAdmin=true seconds later); poll exact on the same
        # bounded deadline, identity mismatch above still rejects
        # at once, deadline rejects with the last values
        if time.monotonic() >= perm_deadline:
            raise RuntimeError("REJECT dashboard-permissions-mismatch "
                               f"canAdmin={meta.get('canAdmin')} "
                               f"canEdit={meta.get('canEdit')}")
        time.sleep(poll_s)
    print(f"FOLDER attempt={attempt} folder_uid={uid} created={str(created).lower()} "
          f"dashboard_uid={dash_uid} panels={len(panels)} datasource_uid={ds_uid} "
          f"attempt_label={attempt} token_identity=gsi-attempt-folder "
          f"retention_days={retention} dashboard_version={made['version']} "
          f"permissions=exact readback=exact", flush=True)
    return {"folder_uid": uid, "created": created, "dashboard_uid": dash_uid,
            "datasource_uid": ds_uid, "retention_days": retention,
            "dashboard_version": made["version"]}

def seq_reset():
    with open(SEQF + ".lock", "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        open(SEQF, "w").write("0")

def seq():
    with open(SEQF + ".lock", "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            n = int(open(SEQF).read())
        except FileNotFoundError:
            raise RuntimeError("REJECT seq-state-missing: seq_reset not run")
        except ValueError:
            raise RuntimeError("REJECT seq-state-corrupt")
        n += 1
        open(SEQF, "w").write(str(n))
        return n

def seq_high_water():
    """Highest seq issued so far, from the counter file (#184): at diag
    start this is the pre-diag high-water (plus at most the diag tee's
    initial heartbeat). Missing/corrupt state is None, never a guess."""
    try:
        with open(SEQF + ".lock", "a+") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            with open(SEQF) as fh: return int(fh.read())
    except (OSError, ValueError):
        return None

def _req(url, token, data=None):
    return urllib.request.Request(url, data=data, headers={
        "Content-Type": "application/json",
        "Authorization": "Basic " + base64.b64encode(f"{UID}:{token}".encode()).decode()})

CRED_PATTERNS = [re.compile(p, re.I) for p in (
    r"gh[opusr]_[A-Za-z0-9]{20,}", r"github_pat_[A-Za-z0-9_]{20,}",
    r"glpat-[A-Za-z0-9_-]{15,}", r"glc_[A-Za-z0-9+/=_-]{20,}",
    r"AKIA[0-9A-Z]{16}", r"xox[baprs]-[A-Za-z0-9-]{10,}",
    r"-----BEGIN [A-Z ]*PRIVATE KEY( BLOCK)?-----",
    r"Bearer\s+[A-Za-z0-9._~+/=-]{10,}")]
SECRET_ENV = re.compile(r"TOKEN|SECRET|PASSWORD|PASSWD|API_?KEY|PRIVATE|CREDENTIAL|AUTH", re.I)

def guard(line, token=None):
    """Refuse a credential before it exists in job log or stream (#15).
    Never echoes the value; fails by name."""
    # multiline secret: each fragment line is itself a credential
    secrets = [frag for k, v in os.environ.items() if SECRET_ENV.search(k)
               for frag in v.splitlines() if len(frag) >= 8]
    if token:  # the push token itself, however short
        secrets.append(token)
    if any(s in line for s in secrets):
        raise RuntimeError("REJECT credential-in-line reason=secret-env-value")
    if any(p.search(line) for p in CRED_PATTERNS):
        raise RuntimeError("REJECT credential-in-line reason=credential-pattern")

def push(source, line, token):
    guard(line, token)
    body = json.dumps({"streams": [{"stream": {"job": "clean-log-agent",
                                     "attempt": ATTEMPT, "source": source},
                                     "values": [[str(time.time_ns()), line]]}]}).encode()
    for a in range(3):
        try:
            with urllib.request.urlopen(_req(PUSH, token, body), timeout=30) as r:
                if r.status not in (200, 204):
                    raise RuntimeError(f"push http={r.status} unexpected")
                return r.status
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503) or a == 2:
                raise RuntimeError(f"push http={e.code} body={e.read()[:200]!r}")
        except Exception as e:
            if a == 2: raise RuntimeError(f"push failed {e}")
        time.sleep(2)

RESULT_PREFIX = "result@stream "

def is_result(line):
    """#39 named class: prove/control-check results pushed direct into the
    source stream after the source ended. seq=0, never a heartbeat, and
    excluded from accounting/interleaving/liveness/diag/anomaly proof so
    a result can neither fake liveness nor corrupt its own proof."""
    return line.startswith(RESULT_PREFIX)

def stream_results(lines, wtoken, rtoken, attempts=7):
    """Push result lines into the source stream and read them back exact.
    A result that does not land is a named reject, never silent (#39)."""
    if not wtoken or not rtoken:
        raise RuntimeError("REJECT result-not-streamed reason=token-missing")
    wrapped = []
    for line in lines:
        if not re.search(r" seq=0 run=\S+ mono=\d+$", line):
            line = f"{line} seq=0 run={RUN} mono={int(time.monotonic()*1000)}"
        wrapped.append(RESULT_PREFIX + line)
    for line in wrapped:
        push(SRC, line, wtoken)
    for attempt in range(attempts):  # Loki ingestion lags; bounded poll
        landed = {v[1] for v in query(SRC, rtoken, run=RUN)}
        if all(l in landed for l in wrapped):
            return wrapped
        if attempt < attempts - 1:
            time.sleep(5)
    raise RuntimeError(f"REJECT result-not-streamed reason=readback-missing "
                       f"want={len(wrapped)} source={SRC}")

def trailer(raw, mono_ms):
    return f"{raw} seq={seq()} run={RUN} mono={mono_ms}"

def trailer_seq(line):
    """Seq of a streamed line = its tee trailer, anchored at end of line.
    A body may carry its own seq=0 audit trailer (the tee'd DIAG line);
    reading the first seq= invents a seq-gap on a continuous stream."""
    m = re.search(r" seq=(\d+) run=\S+ mono=\d+$", line)
    n = int(m.group(1)) if m else 0
    return n or None

def query(source, token, end_ns=None, run=None, limit=1000, window_s=21600):
    # 6h window covers a 900s run + long prove delay; a full page reaching the
    # window start means older lines may be cut off -> named reject, never silent.
    end = end_ns or time.time_ns(); start = end - window_s * 10**9
    q = stream_selector(source)
    vals, seen, cursor = [], set(), end
    for _ in range(100):  # paginate backward; a full page is never truncation
        url = (f"{QUERY}?query=" + urllib.parse.quote(q)
               + f"&start={start}&end={cursor}&limit={limit}&direction=backward")
        with urllib.request.urlopen(_req(url, token), timeout=30) as r:
            d = json.load(r)
        page = [v for s in d["data"]["result"] for v in s["values"]]
        fresh = [v for v in page if (v[0], v[1]) not in seen]
        for v in fresh: seen.add((v[0], v[1]))
        vals += fresh
        if len(page) < limit:
            break
        if min(int(v[0]) for v in page) <= start:
            raise RuntimeError("REJECT query-window-truncated")
        nxt = min(int(v[0]) for v in page) - 1
        if nxt >= cursor:
            raise RuntimeError("REJECT query-page-cursor")
        cursor = nxt
    else:
        raise RuntimeError("REJECT query-page-cap")
    vals.sort(key=lambda x: int(x[0]))
    if run:
        vals = [v for v in vals if f" run={run} " in v[1]]
    return vals

def last5(source, token, end_ns, run):
    return [v[1] for v in query(source, token, end_ns, run)[-5:]]

def tee(token, control, heartbeat_s=10, reset=False):
    """Print every stdin line (job log) and push it realtime, same stream.
    mono stamped at receipt. buffered holds pushes to EOF (arrival span
    collapses vs mono span). lossy drops every 3rd push.
    #32: the forwarder itself heartbeats every source (initial + every
    heartbeat_s) for as long as this streamed step runs, so silence in
    any step is distinguishable from failure — not only inside audit.
    Heartbeats take the same lossy/buffered path as work lines, and
    plant-off suppresses them, so controls stay red for their reason.
    reset=True claims seq state inside tee before the first heartbeat,
    so the seq-reset step cannot race its own heartbeat."""
    n = pushed = 0; buf = []; direct_buf = []; direct_n = 0
    lock = threading.Lock()
    stop = threading.Event(); hb_error = []
    def emit_direct(source, line):
        # direct planted@stream beats take the same control path as
        # work lines (#129): buffered holds them to EOF, lossy drops
        # every 3rd; bypassing the buffer would fake realtime arrival
        nonlocal direct_n
        with lock:
            guard(line, token)
            direct_n += 1
            if control == "lossy" and direct_n % 3 == 0:
                return
            if control == "buffered":
                direct_buf.append((source, line))
            else:
                push(source, line, token)
    def direct_beat(src):
        emit_direct(src["name"],
                    f"planted@stream HEARTBEAT source={src['name']} "
                    f"run={RUN} mono={int(time.monotonic() * 1000)}")
    def emit(raw, printed=True):
        nonlocal n, pushed
        with lock:
            guard(f"{raw} run={RUN}", token)  # trailer too, before print/seq
            line = trailer(raw, int(time.monotonic() * 1000))
            if printed:
                print(line, flush=True); n += 1  # job log line == stream line exact
            if control == "plant-source-lost" and raw.startswith("planted@source "):
                return  # #35 control: tee drops planted@source pushes
            if control == "lossy" and n % 3 == 0:
                return
            if control == "buffered":
                buf.append(line)
            else:
                push(SRC, line, token); pushed += 1
    def beat_once(periodic=False):
        if control == "plant-off":
            return
        if control == "heartbeat-stale" and (periodic or not reset):
            # #129: initial beat once per run (the reset step), then
            # silence; an initial beat per step would reset the age
            # the control exists to fail
            return
        if SOURCES[0]["plantable"]:
            # #35 control: heartbeat pushed direct, never printed
            emit(f"planted@source HEARTBEAT run={RUN}",
                 printed=control != "plant-source-direct")
        else:  # direct into its stream, never printed (#33)
            direct_beat(SOURCES[0])
        for src in SOURCES[1:]:
            direct_beat(src)
    due = queue.Queue()
    def heartbeat():
        # #441: scheduler only enqueues due-beat tokens on fixed
        # monotonic deadlines; emission runs on its own thread, so a
        # beat slower than the interval cannot collapse cadence to
        # beat duration (synchronous beat_once made wait 0 and lost
        # every deadline that passed during a slow push)
        deadline = time.monotonic() + heartbeat_s
        while not stop.wait(max(0, deadline - time.monotonic())):
            deadline += heartbeat_s
            due.put(True)
    def heartbeat_emitter():
        while True:
            if due.get() is None:  # EOF sentinel, after queued beats
                return
            try:
                beat_once(periodic=True)
            except Exception as e:  # never a silently dead emitter
                hb_error.append(e); stop.set(); return
    if reset:
        seq_reset()
        emit(f"SEQ RESET run={RUN}")
    try:
        beat_once()  # initial beat synchronous: short steps cannot race EOF
    except Exception as e:
        raise RuntimeError(f"REJECT heartbeat-failed: {e}")
    beat = threading.Thread(target=heartbeat, daemon=True); beat.start()
    emitter = threading.Thread(target=heartbeat_emitter, daemon=True)
    emitter.start()
    lines = queue.Queue()
    def reader():
        try:
            for raw in sys.stdin:
                lines.put(raw)
        except Exception as e:
            lines.put(e)
        lines.put(None)
    threading.Thread(target=reader, daemon=True).start()
    try:
        while True:
            if hb_error:  # prompt even while stdin stays silent
                raise RuntimeError(f"REJECT heartbeat-failed: {hb_error[0]}")
            try:
                raw = lines.get(timeout=0.5)
            except queue.Empty:
                continue
            if raw is None:
                break
            if isinstance(raw, Exception):
                raise raw
            emit(raw.rstrip("\n"))
    finally:
        # stop scheduling, then sentinel behind queued due beats so
        # they drain before return (#441); a failed emitter already
        # returned and its error surfaces below, never silently
        stop.set(); beat.join(); due.put(None); emitter.join()
    if hb_error:
        raise RuntimeError(f"REJECT heartbeat-failed: {hb_error[0]}")
    for line in buf:
        try:
            push(SRC, line, token); pushed += 1
        except Exception as e:
            if is_heartbeat(line):
                raise RuntimeError(f"REJECT heartbeat-failed: {e}")
            raise
    for source, line in direct_buf:  # buffered direct beats, held to EOF
        try:
            push(source, line, token)
        except Exception as e:
            raise RuntimeError(f"REJECT heartbeat-failed: {e}")
    print(f"LOG TEE lines={n} pushed={pushed} control={control}", flush=True)

_BUFFERED_DIRECT = []  # audit-process direct pushes held under buffered

def _direct_push(source, line, wtoken):
    """Direct planted@stream push from the audit process. Under
    buffered it is held until flush_direct at audit end (#129):
    pushing realtime while tee holds the job log would fake the
    arrival span the control exists to collapse."""
    if CONTROL == "buffered":
        _BUFFERED_DIRECT.append((source, line))
    else:
        push(source, line, wtoken)

def flush_direct(wtoken):
    while _BUFFERED_DIRECT:
        source, line = _BUFFERED_DIRECT.pop(0)
        push(source, line, wtoken)

def plant(body, wtoken, source=None):
    """#33: plantable primary -> planted@source printed into the job log
    (tee carries it into the stream, proven path). Any other source, or a
    primary that cannot accept source planting -> planted@stream pushed
    direct into that source's stream, absent from the job log by design.
    #129: plant-off plants nothing at all — no canary, challenge or
    heartbeat, printed or pushed."""
    if CONTROL == "plant-off":
        return
    src = source or SOURCES[0]
    if src is SOURCES[0] and src["plantable"]:
        suffix = "" if body.startswith("CHALLENGE") else f" run={RUN}"
        if CONTROL == "plant-source-direct":
            # #35 control: source line pushed direct, not printed
            _direct_push(src["name"], trailer(f"planted@source {body}{suffix}",
                 int(time.monotonic() * 1000)), wtoken)
        else:
            print(f"planted@source {body}{suffix}", flush=True)
    else:
        _direct_push(src["name"], f"planted@stream {body} source={src['name']} "
             f"run={RUN} mono={int(time.monotonic() * 1000)}", wtoken)

def plant_canaries(wtoken):
    for _ in range(3):
        plant("CANARY", wtoken)
    for src in SOURCES[1:]:
        if not src["plantable"]:
            plant("CANARY", wtoken, src)

def secondary_heartbeats(rtoken):
    return {src["name"]: sum(1 for v in query(src["name"], rtoken, run=RUN)
            if is_heartbeat(v[1])) for src in SOURCES[1:]}

def heartbeat_stats(vals, bound_s=15):
    """#9 liveness from the stream itself (mono= stamps, so buffered
    arrival collapse cannot fake or break it): longest gap between
    heartbeats and tail gap from newest heartbeat to newest line.
    Either over bound_s (15s pin), or no heartbeat at all, is stale:
    a source that died early still has last-5 lines, so existence
    alone proves nothing."""
    vals = [v for v in vals if not is_result(v[1])]  # #39: not liveness
    monos = [int(m.group(1)) for _, l in vals if (m := re.search(r" mono=(\d+)$", l))]
    hb = [int(m.group(1)) for _, l in vals
          if is_heartbeat(l) and (m := re.search(r" mono=(\d+)$", l))]
    gaps = [(b - a) / 1000 for a, b in zip(hb, hb[1:])]
    tail = (max(monos) - max(hb)) / 1000 if monos and hb else None
    max_gap = max(gaps) if gaps else 0.0
    stale = not hb or max_gap > bound_s or (tail is not None and tail > bound_s)
    return {"heartbeats": len(hb), "max_gap_s": max_gap,
            "tail_gap_s": tail, "stale": stale}

def check_liveness(rtoken, control, bound_s, phase, now_ns=None):
    """#9 audit gate: newest heartbeat arrival age per source must be
    within bound_s (60 cycle-start before challenge, 15 at verdict).
    buffered/lossy/plant-off keep their own red reason, not stale."""
    if control in ("buffered", "lossy", "plant-off"):
        return True
    now_ns = now_ns or time.time_ns()
    for src in SOURCES:
        vals = query(src["name"], rtoken, run=RUN)
        hb = [int(v[0]) for v in vals if is_heartbeat(v[1])]
        age = (now_ns - max(hb)) / 1e9 if hb else None
        if age is None or age > bound_s:
            print(f"REJECT heartbeat-stale source={src['name']} phase={phase} "
                  f"age_s={age if age is None else round(age, 1)} bound_s={bound_s} "
                  f"control={control}", flush=True)
            return False
    return True

def challenge_schedule(dur, rng=random):
    """Exact countdown (#40): first challenge at 1s, then gaps drawn
    uniformly from [lo, min(hi, latest feasible)] so the target count
    fits without cap pile-up. Returns offsets (s)."""
    target = 3 if dur >= 600 else 2 if dur >= 180 else 1
    times, t = [], 1
    while len(times) < target and t <= dur - 30:
        times.append(t)
        left = target - len(times)
        if not left: break
        lo, hi = CONFIG['inspection']['challenge_gap_min_s'], CONFIG['inspection']['challenge_gap_max_s']
        latest = dur - 30 - lo * (left - 1)
        if latest - t < lo: break  # cannot fit: audit rejects by name
        t += rng.randint(lo, min(hi, latest - t))
    return times

def countdown_inexact(log):
    """Proof gate (#40): streamed schedule must start at 1s with every
    gap in the pinned 60-600s, and actual challenge starts must not be
    early. First actual within 3 s is the pinned tolerance (#132):
    watch dispatch + seeding run after the countdown clock starts, so
    the scheduled 1 s offset is exact and the actual start is bounded
    by that named tolerance, never silently wider."""
    m = re.search(r"AUDIT schedule challenges=\d+ offsets=\[([0-9, ]*)\]", log)
    if not m: return True
    offs = [int(x) for x in m.group(1).split(",") if x.strip()]
    if not offs or offs[0] != 1: return True
    if any(not 60 <= b - a <= 600 for a, b in zip(offs, offs[1:])): return True
    actual = [(int(a), float(b)) for a, b in
              re.findall(r"AUDIT challenge cycle=\d+ nonce=\S+ offset_s=(\d+) actual_offset_s=([0-9.]+)", log)]
    if actual and (actual[0][1] > 3 or any(act < off - 1 for off, act in actual)):
        return True
    return False

def expected_last5(rtoken, ts, run):
    """Last-5 of every configured source. Single source keeps the legacy
    list payload exactly; multi-source is {source: lines}."""
    if len(SOURCES) == 1:
        return last5(SRC, rtoken, ts, run)
    return {s["name"]: last5(s["name"], rtoken, ts, run) for s in SOURCES}

def payload_count(payload):
    return sum(len(v) for v in payload.values()) if isinstance(payload, dict) else len(payload)

def payload_ok(payload):
    if isinstance(payload, dict):
        return set(payload) == {s["name"] for s in SOURCES} and all(len(v) == 5 for v in payload.values())
    return len(payload) == 5

RESPONSE_WINDOW_S = 180  # bounded window (PLAN: 3 minutes)

def dispatch_owner(inputs):
    gh, repo = os.environ["GITHUB_TOKEN"], os.environ["GITHUB_REPOSITORY"]
    body = json.dumps({"ref": os.environ.get("GITHUB_REF_NAME", "clean-log-agent"),
                       "inputs": inputs}).encode()
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/actions/workflows/clean-owner.yml/dispatches",
        data=body, headers={"Authorization": f"Bearer {gh}", "Accept": "application/vnd.github+json"})
    # #278: workflow_dispatch cannot guarantee delivery, so the dispatch
    # leaves a validated receipt in the streamed log (204 only, anything
    # else rejects by name) and delivery itself is proven by the bounded
    # audit-stream acknowledgement (exact ANSWER / WATCH-REPORT) that the
    # challenge/watch gates already assert with warn-retry-stop.
    mode, run = inputs.get("mode"), inputs.get("run")
    try:
        status = getattr(urllib.request.urlopen(req, timeout=30),
                         "status", None)
    except urllib.error.HTTPError as e:
        # real urlopen raises on 404/5xx (reviewer): same named
        # reject as a non-204 response, never a raw traceback
        status = e.code
    if status != 204:
        raise RuntimeError(
            f"REJECT dispatch-receipt workflow=clean-owner mode={mode} "
            f"run={run} status={status}")
    print(f"AUDIT dispatch-receipt workflow=clean-owner mode={mode} "
          f"run={run} nonce={inputs.get('nonce', 'none')} status=204",
          flush=True)

def do_challenge(wtoken, rtoken, cycle, offset_s, gap_s,
                 window_s=RESPONSE_WINDOW_S, poll_s=1, actual_offset_s=None,
                 channel=None):
    """One challenge. #132: dispatch/query/plant/answer-parse failures are
    named results (challenge-*-failed / challenge-answer-unreadable), so
    challenge_with_retry warns, retries once and stops explicit exactly
    as for mismatch/overtime — never a traceback bypass. Response time
    is dispatch -> answer observed at 1 s poll granularity, reported in
    whole seconds (ceil, never understated)."""
    nonce = random.randbytes(8).hex()
    expected, phase = None, "challenge-plant-failed"
    try:
        for _ in range(3):  # lossy drops every 3rd push; nonce must survive
            plant(f"CHALLENGE nonce={nonce} cycle={cycle}", wtoken)
        for src in SOURCES[1:]:
            if not src["plantable"]:  # challenge reaches its stream direct
                plant(f"CHALLENGE nonce={nonce} cycle={cycle}", wtoken, src)
        if channel is not None:
            # heavy900 run 52915430641: the tee queue can lag ~36s,
            # so a fixed sleep asked before the planted nonce reached
            # the source stream and the owner terminally refused
            # bogus-nonce. Bounded-wait until the exact planted nonce
            # is queryable in the primary stream before ask, inside
            # the answer window; never queryable rejects by name.
            phase = "challenge-query-failed"
            wait_deadline = time.monotonic() + min(
                120, max(0, window_s - 30))
            while not any(f"CHALLENGE nonce={nonce}" in v[1]
                          for v in query(SOURCES[0]["name"], rtoken,
                                         run=RUN)):
                if time.monotonic() >= wait_deadline:
                    phase = "challenge-plant-not-queryable"
                    raise RuntimeError(
                        f"challenge-plant-not-queryable nonce={nonce}")
                time.sleep(poll_s)
        else:
            time.sleep(2)
        ts = time.time_ns()
        phase = "challenge-query-failed"
        expected = expected_last5(rtoken, ts, RUN)
        dispatched = time.monotonic()  # response: dispatch -> observed
        print(f"AUDIT challenge cycle={cycle} nonce={nonce} offset_s={offset_s} actual_offset_s={actual_offset_s} gap_s={gap_s} expected={payload_count(expected)} sources={len(SOURCES)}", flush=True)
        if channel is not None:
            # REQ-065: owner answers over control channel; runner
            # mirrors the accepted answer to Grafana audit stream
            phase = "challenge-send-failed"
            got_answer = channel.ask(
                nonce, cycle, ts, [src["name"] for src in SOURCES],
                window_s=window_s)
            if got_answer is None:
                raise RuntimeError("challenge-send-failed")
            if got_answer.get("refusal"):
                phase = "challenge-refused"
                raise RuntimeError(
                    f"challenge-refused reason={got_answer['refusal']}")
            got, route = got_answer["lines"], got_answer["route"]
            response_ms = int((time.monotonic() - dispatched) * 1000)
            phase = "challenge-mirror-failed"
            mirror = answer_mirror_line(nonce, got, route, RUN)
            if getattr(channel, "mirror_push", None) is not None:
                channel.mirror_push(mirror)  # async; flush at audit end
            else:
                push(AUDIT_SRC, mirror, wtoken)
            phase = "challenge-query-failed"
            expected = expected_last5(rtoken, ts, RUN)
            ok = got == expected and payload_ok(expected)
            response_time_s = max(1, math.ceil(response_ms / 1000))
            print(f"AUDIT cycle={cycle} nonce={nonce} expected={payload_count(expected)} received={payload_count(got)} exact={str(ok).lower()} response_time_s={response_time_s} response_ms={response_ms} route={route}", flush=True)
            return {"ok": ok, "reason": "exact" if ok else "answer-mismatch",
                    "nonce": nonce, "expected": expected, "received": got,
                    "response_time_s": response_time_s,
                    "response_ms": response_ms, "route": route}
        phase = "challenge-channel-not-ready"
        raise RuntimeError("challenge-channel-not-ready")
    except Exception as e:
        print(f"AUDIT cycle={cycle} nonce={nonce} exact=false reason={phase} "
              f"error={type(e).__name__}", flush=True)
        return {"ok": False, "reason": phase, "nonce": nonce,
                "expected": expected, "received": None, "response_time_s": None}
    print(f"AUDIT cycle={cycle} nonce={nonce} expected={payload_count(expected)} received=0 exact=false reason=answer-timeout window_s={window_s}", flush=True)
    return {"ok": False, "reason": "answer-timeout", "nonce": nonce,
            "expected": expected, "received": None, "response_time_s": None}

def dispatch_watch(dur, tunnel_url=""):
    """#132: watch dispatch failure warns, retries once, then stops by
    name — the same warn-retry-stop shape as a failed challenge."""
    for attempt in (1, 2):
        try:
            # duration_s is a number input, but the dispatch API takes
            # string values (int -> 422, proven live #42)
            watch_dur = min(dur + 480, 1500)
            dispatch_owner({"mode": "watch", "run": RUN,
                            "duration_s": str(watch_dur),
                            "tunnel_url": tunnel_url or "",
                            "config": json.dumps(CONFIG)})
            print(f"AUDIT watch-dispatched duration_s={watch_dur}", flush=True)
            return True
        except Exception as e:
            if attempt == 1:
                print(f"AUDIT WARNING reason=watch-dispatch-failed "
                      f"error={type(e).__name__} retrying watch dispatch now",
                      flush=True)
            else:
                print(f"REJECT watch-dispatch-failed error={type(e).__name__}",
                      flush=True)
                return False

def challenge_with_retry(wtoken, rtoken, cycle, offset_s, gap_s, **kw):
    """One challenge; on mismatch/overtime warn and retry another challenge
    now (PLAN). Failing the retry stops explicit: stop reason, expected vs
    received, response time — never when no answer was received."""
    r = do_challenge(wtoken, rtoken, cycle, offset_s, gap_s, **kw)
    if r["ok"]:
        return True
    rt = f" response_time_s={r['response_time_s']}" if r["response_time_s"] is not None else ""
    print(f"AUDIT WARNING cycle={cycle} nonce={r['nonce']} reason={r['reason']}{rt} "
          f"retrying another challenge now", flush=True)
    r = do_challenge(wtoken, rtoken, cycle, offset_s, gap_s, **kw)
    if r["ok"]:
        return True
    rt = f" response_time_s={r['response_time_s']}" if r["response_time_s"] is not None else ""
    received = r["received"] if r["received"] is not None else "none"
    print(f"REJECT challenge-failed stop_reason={r['reason']} cycle={cycle} nonce={r['nonce']} "
          f"expected={r['expected']} received={received}{rt}", flush=True)
    return False

def start_challenge_channel(wtoken, control, env=None):
    """REQ-065 channel auto-created by the audit on a real runner
    (GITHUB_ACTIONS): pinggy tunnel + signed-comment fallback, async
    Grafana emit to runner-control stream. Challenge-free controls
    / local fixtures return None; missing secrets on a runner
    reject by name, never a silent revert to dispatch."""
    env = os.environ if env is None else env
    decl = challenge_declaration(CONFIG.get("control") or {})
    if not decl["enabled"] or control in ("buffered", "plant-off"):
        return None
    if env.get("CHALLENGE_CHANNEL") != "1":
        return None  # only the audit step arms the channel (env flag)
    cmd_secret = env.get(CONFIG["control"]["auth"]["credential_name"], "")
    chal_secret = env.get(decl["auth"]["credential_name"], "")
    if not cmd_secret or not chal_secret \
            or not env.get("GITHUB_REPOSITORY") \
            or not env.get("GITHUB_TOKEN"):
        raise RuntimeError(
            "REJECT challenge-channel-not-ready leg=secret "
            f"run={RUN} cmd={'set' if cmd_secret else 'missing'} "
            f"challenge={'set' if chal_secret else 'missing'} "
            f"fallback={'set' if env.get('GITHUB_TOKEN') else 'missing'}")
    async_push = AsyncEmit(push, wtoken) if wtoken else None
    def emit(line):
        print(f"AUDIT challenge-channel {line}", flush=True)
        if async_push is not None:
            async_push(line)
    channel = ChallengeChannel(
        RUN, control_credential(cmd_secret, RUN),
        hmac.new(chal_secret.encode(),
                 f"challenge-channel-credential\n{RUN}".encode(),
                 hashlib.sha256).hexdigest(), emit,
        repo=env.get("GITHUB_REPOSITORY", ""), issue=CHALLENGE_ISSUE,
        gh_token=env.get("GITHUB_TOKEN", ""), wtoken=wtoken,
        tunnel=challenge_fixture(env) != "tunnel-unavailable",
        poll_s=1, fixture=challenge_fixture(env))
    channel.async_push = async_push
    channel.mirror_push = (AsyncEmit(push, wtoken, source=AUDIT_SRC)
                           if wtoken else None)
    return channel.start()

def audit(wtoken, rtoken, control, dur):
    global CONTROL; CONTROL = control
    try:
        channel = start_challenge_channel(wtoken, control)
    except RuntimeError as e:
        print(e, flush=True); return 1
    try:
        return _audit_run(wtoken, rtoken, control, dur, channel)
    finally:
        if channel is not None:
            channel.stop()
            for ap in (channel.async_push,
                       getattr(channel, "mirror_push", None)):
                if ap is not None and not ap.flush(timeout=10):
                    print(f"REJECT challenge-mirror-failed run={RUN} "
                          f"failures={len(ap.failures)}", flush=True)

def _audit_run(wtoken, rtoken, control, dur, channel=None):
    if not RUN: print("REJECT run-id-missing", flush=True); return 1
    validate_dispatch("audit", {"control": control, "duration_s": str(dur)})
    global CONTROL; CONTROL = control
    # heartbeats come from the tee forwarder (#32), every streamed step
    t0 = time.time()
    print(f"AUDIT start control={control} duration_s={dur}\n" + "\n".join(runtime_test_lines(CONFIG, "executed")), flush=True)
    # #36: owner's log agent watches live for the whole attempt
    if not (dispatch_watch(dur, channel.tunnel_url)
            if channel and channel.tunnel_url else dispatch_watch(dur)):
        return 1
    if control == "anomaly":  # runtime control: planted error must be reported
        print("ERROR anomaly-control planted error line", flush=True)
    if control != "plant-off":  # #129: plant-off plants nothing at all
        _direct_push(SRC, trailer(f"planted@stream STREAM-ONLY run={RUN}", int(time.monotonic() * 1000)), wtoken)
        for s in SOURCES[1:]:  # no seq: seq chain is the primary job-log stream
            _direct_push(s["name"], f"planted@stream STREAM-ONLY run={RUN} mono={int(time.monotonic() * 1000)}", wtoken)
    plant_canaries(wtoken)
    if control != "plant-off":
        for s in SOURCES[1:]:  # seed so last-5 exists at the 1s first challenge
            for i in range(4):
                _direct_push(s["name"], f"planted@stream SEED {i} run={RUN} mono={int(time.monotonic() * 1000)}", wtoken)
    if control == "buffered":
        print("AUDIT buffered: in-run stream checks deferred to prove (pushes held)", flush=True)
    if channel is not None and not channel.wait_ready(timeout=150):
        print(f"REJECT challenge-channel-not-ready run={RUN} "
              f"tunnel_alive={str(channel.tunnel_alive).lower()}", flush=True)
        return 1
    sched = challenge_schedule(dur)
    want = 3 if dur >= 600 else 2 if dur >= 180 else 1
    if control != "buffered" and len(sched) < want:
        print(f"REJECT config-inspection-gaps-cannot-fit challenges={len(sched)} want={want} duration_s={dur}", flush=True)
        return 1
    # #209: countdown clock starts at schedule announcement, after
    # setup (watch dispatch, canaries, secondary seeds); setup time
    # is not challenge lateness
    t0 = time.time()
    print(f"AUDIT schedule challenges={len(sched)} offsets={sched}", flush=True)
    i = 0; prev = None; prev_actual = None
    for cycle, off in enumerate(sched, 1):
        gap = off - prev if prev is not None else 0
        due = max(off, prev_actual + gap) if prev_actual is not None else off
        while time.time() - t0 < due:
            print(f"work line {i}", flush=True); i += 1
            time.sleep(min(5, max(0, due - (time.time() - t0))))
        actual = round(time.time() - t0, 1)
        if control not in ("buffered", "plant-off"):
            if not check_liveness(rtoken, control, 60, "cycle-start"):
                return 1
            chal_kw = {"channel": channel} if channel is not None else {}
            _win = challenge_declaration(
                CONFIG.get("control") or {})["answer_window_s"]
            if channel is not None or _win != RESPONSE_WINDOW_S:
                chal_kw["window_s"] = _win
            if not challenge_with_retry(wtoken, rtoken, cycle, off, gap,
                                        actual_offset_s=actual, **chal_kw):
                return 1
            if cycle == 1:  # canary proof after first challenge: checking
                # before it would delay the exact 1s countdown (#40)
                if not any("CANARY" in v[1] for v in query(SRC, rtoken, run=RUN)):
                    print("REJECT canary-absent-in-expected", flush=True); return 1
                for src in SOURCES[1:]:
                    if not src["plantable"] and not any(
                            "CANARY" in v[1] for v in query(src["name"], rtoken, run=RUN)):
                        print(f"REJECT canary-absent source={src['name']}", flush=True)
                        return 1
            if not check_liveness(rtoken, control, 15, "verdict"):
                return 1
        prev, prev_actual = off, actual
    deadline = t0 + dur
    while time.time() < deadline:
        print(f"work line {i}", flush=True); i += 1
        time.sleep(min(5, max(0, deadline - time.time())))
    time.sleep(2)
    flush_direct(wtoken)  # buffered direct pushes land at audit end (#129)
    vals = query(SRC, rtoken, run=RUN)
    hb = [v for v in vals if is_heartbeat(v[1])]
    # AUDIT done is the diag tail: the audit ran its duration even when
    # the control then reds it by name (plant-off, heartbeat-stale)
    print(f"AUDIT done control={control} challenges={len(sched)} heartbeats={len(hb)}", flush=True)
    if control != "buffered" and not hb:
        print(f"REJECT plant-off heartbeats=0 control={control}", flush=True); return 1
    if control not in ("buffered", "lossy", "plant-off"):
        stats = heartbeat_stats(vals)
        if stats["stale"]:
            print(f"REJECT heartbeat-stale source={SRC} phase=final "
                  f"max_gap_s={stats['max_gap_s']} tail_gap_s={stats['tail_gap_s']} "
                  f"bound_s=15 control={control}", flush=True); return 1
        if not check_liveness(rtoken, control, 15, "final"):
            return 1
    if control in ("none", "anomaly"):
        # watch stops on AUDIT done; its report is the #36 evidence. Other
        # controls keep their own red reason and do not wait on the watcher
        # (buffered holds AUDIT done to step EOF by design).
        for _ in range(30):
            time.sleep(5)
            reps = [v[1] for v in query(AUDIT_SRC, rtoken, run=RUN)
                    if v[1].startswith("WATCH-REPORT ")]
            if reps:
                m = re.search(r"lines_read=(\d+) anomalies=(\d+) kinds=(\S+)", reps[-1])
                print(f"AUDIT watch lines_read={m.group(1)} anomalies={m.group(2)} kinds={m.group(3)}", flush=True)
                if control == "anomaly" and "error-line:" not in m.group(3):
                    print("REJECT anomaly-not-reported kinds=" + m.group(3), flush=True)
                    return 1
                return 0
        print("REJECT watch-absent: no WATCH-REPORT within 150s of AUDIT done", flush=True)
        return 1
    return 0

def owner_tokens(env):
    """Owner credentials are its own pair (#41): a dedicated logs:write
    policy (clean-owner-write) for answers plus the label-scoped read
    policy. Never the shared audit-writer token; missing rejects by name
    instead of falling back. Grafana LBAC label selectors apply to reads
    only (write policy with a selector is rejected by the API), so write
    restriction is separate-token-per-sender plus owner_push below."""
    ow = env.get("LOKI_OWNER_WRITE_TOKEN", "")
    orr = env.get("LOKI_OWNER_READ_TOKEN", "")
    if not ow:
        raise RuntimeError("REJECT owner-write-token-missing")
    if not orr:
        raise RuntimeError("REJECT owner-read-token-missing")
    return ow, orr

def owner_push(source, line, token):
    if source != AUDIT_SRC:
        raise RuntimeError(f"REJECT owner-push-not-audit-stream source={source}")
    return push(source, line, token)

ANOMALY_PATTERNS = [
    ("reject-line", re.compile(r"^REJECT ")),
    ("warning-line", re.compile(r"^AUDIT WARNING ")),
    ("challenge-mismatch", re.compile(r"^AUDIT cycle=\d+ .* exact=false")),
    ("error-line", re.compile(r"\b(ERROR|FATAL|Traceback|Exception|panic)\b")),
]

KNOWN_LINE_PATTERNS = [re.compile(p) for p in (
    r"^planted@(source|stream) ", r"^work line \d+",
    r"^AUDIT (start|schedule|challenge|challenge-channel|watch|watch-dispatched|dispatch-receipt|done|buffered)\b",
    r"^(LOG-AGENT-VERDICT|RUNNER-CONTROL)\b",
    r"^AUDIT cycle=\d+ .* exact=true\b",
    r"^(SEQ RESET|INPUTS OK|FOLDER|RUNTIME-TEST|LOG TEE|DIAG|COVERAGE|"
    r"OWNER answered|WATCH-REPORT|ANOMALY|ANSWER|PROOF|CONTROL-CHECK)\b",
    r"^(fixtures ok|mutmut-parallel-plan tests PASS|governance .* (PASS|ok))$",
    r"^\S+\.tgz: OK$", r"^$")]

def anomaly_kind(line):
    """#36/#133 immediate kinds: strange/erroneous/unexpected, named.
    Known healthy shapes match nothing; anything else is the named
    unknown-line class (bounded sample reported by the watch, counted
    in WATCH-REPORT, not itself a defect kind for the prove gate)."""
    if is_result(line):  # #39: a streamed REJECT result is not an anomaly
        return None
    for kind, pat in ANOMALY_PATTERNS:
        if pat.search(line):
            return kind
    body = re.sub(r" seq=\d+ run=\S+ mono=\d+$", "", line)
    if any(p.search(body) for p in KNOWN_LINE_PATTERNS):
        return None
    return "unknown-line"

def watch_kinds_reason(control, kinds):
    """#133: prove gates the watch kinds on a goal/rehearsal run — any
    defect kind in the WATCH-REPORT reds control=none by name
    (watch-anomaly). unknown-line is named accounting, not a defect;
    controls keep exactly their own red reason (#129)."""
    if control != "none":
        return None
    defect = [k.split(":")[0] for k in kinds.split(",")
              if k.split(":")[0] not in ("none", "unknown-line")]
    return "watch-anomaly" if defect else None

def scan_anomalies(vals, source):
    """#36 structural kinds over the lines read so far: seq gap/duplicate
    (a gap may still fill live, so the watch requires persistence),
    heartbeat gap over the 15 s pin, malformed trailer (no mono=)."""
    out = []
    vals = [v for v in vals if not is_result(v[1])]  # #39 named class
    seqs = [n for _, l in vals if (n := trailer_seq(l))]
    if seqs:
        missing = sorted(set(range(min(seqs), max(seqs) + 1)) - set(seqs))
        if missing:
            out.append({"kind": "seq-gap", "source": source,
                        "detail": f"missing={missing[:20]} count={len(missing)}"})
        dups = sorted(s for s, n in Counter(seqs).items() if n > 1)
        if dups:
            out.append({"kind": "seq-duplicate", "source": source,
                        "detail": f"seqs={dups[:20]} count={len(dups)}"})
    stats = heartbeat_stats(vals)
    if vals and stats["stale"]:
        out.append({"kind": "heartbeat-gap", "source": source,
                    "detail": f"max_gap_s={stats['max_gap_s']} tail_gap_s={stats['tail_gap_s']} bound_s=15"})
    bad = [l for _, l in vals if not re.search(r" mono=\d+$", l)]
    if bad:
        out.append({"kind": "malformed-trailer", "source": source,
                    "detail": f"count={len(bad)} first={bad[0][:80]!r}"})
    return out

def owner_watch(wtoken, rtoken, run, dur_s, poll_s=2, endpoint=None):
    """#36/#133: the owner's log agent reads every source stream live,
    line by line, for the whole attempt — dispatched by the audit at
    start, with the owner's own read/write tokens. Reports go to the
    `log agent audit` stream and this job log (the owner's view; no
    other direct owner path is claimed). Error/reject/warning/mismatch
    and unknown lines report as they appear (unknown bounded to a
    5-line sample per source, other kinds capped at 20 per source,
    excess counted suppressed= in the report); structural anomalies
    report live too, bounded and deduped — malformed-trailer and
    seq-duplicate at once (immutable), seq-gap/heartbeat-gap after
    persisting across 3 polls (ingestion lag grace), heartbeat silence
    by arrival age over the 15 s pin — with a final deduped scan at
    watch end. Watch query failures report watch-query-failed once
    per episode after 3 consecutive failed polls. A WATCH-REPORT
    accounts for every line read from AUDIT start onward: setup and
    fixtures lines streamed before it (including made-to-fail fixture
    REJECT output) are step-gated, not attempt anomalies, so the watch
    waits for the AUDIT start line instead of reporting them while it
    ingests; if that line never reaches the stream, the fallback at
    AUDIT done/deadline reports everything read. Catch-up: each poll
    re-reads the run and dedups, so a late watcher misses nothing
    streamed from AUDIT start onward."""
    global RUN
    RUN = run
    if endpoint is not None:
        endpoint.start()  # REQ-065 answer threads beside watch poll
    seen, vals_by_src, anomalies = set(), {s["name"]: [] for s in SOURCES}, []
    suppressed = 0
    reported, structural_done, pending = Counter(), set(), Counter()
    query_streak, query_reports = Counter(), Counter()
    def report(kind, source, detail="", line=None, cap=20):
        nonlocal suppressed
        if reported[(kind, source)] >= cap:
            suppressed += 1
            return False
        reported[(kind, source)] += 1
        anomalies.append(kind)
        body = f"ANOMALY kind={kind} source={source} {detail}".rstrip()
        if line is not None:
            body += f" line={json.dumps(line[:200])}"
        body += f" seq=0 run={run} mono={int(time.monotonic()*1000)}"
        try:
            owner_push(AUDIT_SRC, body, wtoken)
        except RuntimeError as e:  # credential-like line: report redacted
            if "credential-in-line" not in str(e):
                raise
            owner_push(AUDIT_SRC, f"ANOMALY kind=credential-like-line source={source} "
                       f"redacted=true seq=0 run={run} mono={int(time.monotonic()*1000)}", wtoken)
            body = f"ANOMALY kind=credential-like-line source={source} redacted=true"
        print(body, flush=True)
        return True
    def structural(final=False):
        for src in SOURCES:
            name = src["name"]
            found = {a["kind"]: a for a in scan_anomalies(vals_by_src[name], name)}
            # heartbeat silence live: newest heartbeat arrival age over
            # the 15 s pin (mono stamps are the audit runner's clock, so
            # silence is measured on Loki arrival ts vs this wall clock)
            hb_ts = [int(ts) for ts, l in vals_by_src[name]
                     if is_heartbeat(l) and int(ts) > 10**17]
            age_silence = bool(hb_ts) and time.time() - max(hb_ts) / 1e9 > 15
            if age_silence and "heartbeat-gap" not in found:
                found["heartbeat-gap"] = {
                    "kind": "heartbeat-gap", "source": name,
                    "detail": f"age_s={round(time.time() - max(hb_ts) / 1e9, 1)} bound_s=15"}
            for kind, a in found.items():
                key = (kind, name)
                if key in structural_done:
                    continue
                pending[key] += 1
                if final or kind in ("malformed-trailer", "seq-duplicate") \
                        or (kind == "heartbeat-gap" and age_silence) \
                        or pending[key] >= 3:
                    structural_done.add(key)
                    report(kind, name, detail=a["detail"], cap=1)
            for key in [k for k in pending if k[1] == name and k[0] not in found]:
                pending[key] = 0
    deadline = time.monotonic() + dur_s
    start_ts = None  # AUDIT start arrival; lines before it are setup
    while True:
        done = False
        polled = []
        for src in SOURCES:
            try:
                vals = query(src["name"], rtoken, run=run)
                query_streak[src["name"]] = 0
            except Exception as e:  # transient read failure: retry next poll,
                print(f"WATCH query-failed source={src['name']} error={e}", flush=True)
                query_streak[src["name"]] += 1
                if query_streak[src["name"]] == 3 \
                        and query_reports[src["name"]] < 5:
                    query_reports[src["name"]] += 1
                    report("watch-query-failed", src["name"],
                           detail=f"consecutive=3 error={type(e).__name__}")
                continue  # deadline bounds it; no report -> watch-absent red
            polled.append((src, vals))
        starts = [int(ts) for _, vals in polled for ts, line in vals
                  if line.startswith("AUDIT start ")]
        if starts:
            # latest start wins: fixture fake AUDIT starts are earlier
            start_ts = max(starts)
        elif start_ts is None and (time.monotonic() >= deadline or any(
                src["name"] == SRC and line.startswith("AUDIT done ")
                for src, vals in polled for _, line in vals)):
            start_ts = 0  # start never streamed: report all read
        if start_ts is not None:
            for src, vals in polled:
                for ts, line in vals:
                    if int(ts) < start_ts:
                        continue  # pre-start setup/fixtures, step-gated
                    if (src["name"], ts, line) in seen:
                        continue
                    seen.add((src["name"], ts, line))
                    vals_by_src[src["name"]].append([ts, line])
                    if src["name"] == SRC and line.startswith("AUDIT done "):
                        done = True
                    kind = anomaly_kind(line)
                    if kind:
                        report(kind, src["name"], line=line,
                               cap=5 if kind == "unknown-line" else 20)
        structural()
        if done or time.monotonic() >= deadline:
            break
        time.sleep(poll_s)
    structural(final=True)
    if endpoint is not None:
        endpoint.stop()
    kinds = ",".join(f"{k}:{n}" for k, n in sorted(Counter(anomalies).items())) or "none"
    owner_push(AUDIT_SRC, f"WATCH-REPORT lines_read={len(seen)} anomalies={len(anomalies)} "
               f"kinds={kinds} suppressed={suppressed} sources={len(SOURCES)} seq=0 run={run} "
               f"mono={int(time.monotonic()*1000)}", wtoken)
    print(f"WATCH-REPORT lines_read={len(seen)} anomalies={len(anomalies)} kinds={kinds} suppressed={suppressed} run={run}", flush=True)
    return {"lines_read": len(seen), "anomalies": len(anomalies),
            "kinds": kinds, "suppressed": suppressed}

def plant_source_mismatch(joblog, streamlines):
    """#35: planted@source lines must exist exact in BOTH job log and
    stream (multiset). Stream-only = pushed direct, not printed
    (plant-source-direct); log-only = tee dropped them
    (plant-source-lost). Only line-start planted@source counts."""
    log = Counter(s for l in joblog
                  if (s := re.sub(r"^\S+Z ", "", l)).startswith("planted@source "))
    stream = Counter(l for l in streamlines if l.startswith("planted@source "))
    return {"direct": sum((stream - log).values()),
            "lost": sum((log - stream).values())}

def _accounting_recount(joblog, streamlines):
    """#212: independent recount of every accounting class by a second
    classifier (same rules, separate code path; parity precedent #126).
    accounting() compares it per class, so a classification bug in one
    path disagrees by name instead of closing tautologically."""
    stream = Counter(l for l in streamlines if not is_result(l))
    counts = Counter()
    seen_run = in_echo = in_env = post = action_step = 0
    echo_n = 0
    for raw in joblog:
        s = re.sub(r"^\S+Z ", "", raw)
        if s.startswith("##[group]Run "):
            seen_run, in_echo, in_env, echo_n = True, True, 0, 0
            action_step = s.startswith("##[group]Run actions/")
            counts["action_output" if action_step else "step_echo"] += 1
            continue
        if s.startswith("##[endgroup]"):
            in_echo = in_env = 0; counts["group_headers"] += 1; continue
        if s.startswith("##[group]"):
            counts["group_headers"] += 1; continue
        if s.startswith("##[error]Process completed"):
            counts["annotations"] += 1; continue
        if s.startswith("Post job cleanup") or s.startswith("Cleaning up orphan"):
            post = True
        if stream[s] > 0:
            stream[s] -= 1; counts["compared"] += 1; continue
        if s.startswith("planted@stream") or \
                re.search(r" seq=\d+ run=\S+ mono=\d+$", s):
            counts["uncovered"] += 1; continue
        if action_step:
            counts["action_output"] += 1
        elif in_echo and s == "shell: /usr/bin/bash -e {0}":
            counts["step_echo"] += 1
        elif in_echo and s.strip() == "env:":
            in_env = True; counts["step_echo"] += 1
        elif in_env and re.fullmatch(r"\s+[A-Z][A-Z0-9_]*: .*", s):
            counts["step_echo"] += 1
        elif in_echo and re.fullmatch(r"\x1b\[36;1m.*\x1b\[0m", s):
            counts["step_echo"] += 1
        elif in_echo and echo_n < 15:
            echo_n += 1; counts["step_echo"] += 1
        elif re.fullmatch(r"LOG TEE lines=\d+ pushed=\d+ control=\S+", s):
            counts["measurement"] += 1
        elif not seen_run:
            counts["pre_job"] += 1
        elif post:
            counts["post_job"] += 1
        else:
            counts["uncovered"] += 1
    return counts

def accounting(joblog, streamlines):
    # #39: result@stream lines are their own counted class, absent from the
    # audit job log by design; they never count as extra/uncovered
    result_stream = sum(1 for l in streamlines if is_result(l))
    streamlines = [l for l in streamlines if not is_result(l)]
    stream = Counter(streamlines)  # exact-line: no stripping either side
    c = Counter(); seen_run = 0; in_echo = 0; in_env = 0; post = 0; echo_n = 0; uncovered_set = []; action_step = 0
    for l in joblog:
        s = re.sub(r"^\S+Z ", "", l)
        if s.startswith("##[group]Run "):
            seen_run, in_echo, in_env, echo_n = True, True, 0, 0
            action_step = s.startswith("##[group]Run actions/")
            c["action_output" if action_step else "step_echo"] += 1; continue
        if s.startswith("##[endgroup]"):
            in_echo = in_env = 0; c["group_headers"] += 1; continue
        if s.startswith("##[group]"):
            c["group_headers"] += 1; continue
        if s.startswith("##[error]Process completed"):
            c["annotations"] += 1; continue
        if s.startswith("Post job cleanup") or s.startswith("Cleaning up orphan"):
            post = True
        if stream[s] > 0:
            stream[s] -= 1; c["compared"] += 1; continue
        if s.startswith("planted@stream"):
            c["uncovered"] += 1; uncovered_set.append(s[:80]); continue
        if re.search(r" seq=\d+ run=\S+ mono=\d+$", s):
            # #129: a streamed-format line missing from the stream is a
            # dropped line wherever it sits; the step_echo allowance
            # must never mask it as script echo
            c["uncovered"] += 1; uncovered_set.append(s[:80]); continue
        if action_step:  # action step inputs+output: named class, not streamed (no shell)
            c["action_output"] += 1
        elif in_echo and s == "shell: /usr/bin/bash -e {0}":
            c["step_echo"] += 1  # runner shell echo, however long the script
        elif in_echo and s.strip() == "env:":  # runner env echo block (#49)
            in_env = True; c["step_echo"] += 1
        elif in_env and re.fullmatch(r"\s+[A-Z][A-Z0-9_]*: .*", s):
            c["step_echo"] += 1  # env vars: runner-generated, inside echo only
        elif in_echo and re.fullmatch(r"\x1b\[36;1m.*\x1b\[0m", s):
            c["step_echo"] += 1  # runner ANSI script echo, however long
        elif in_echo and echo_n < 15:  # plain script echo; excess is not echo
            echo_n += 1; c["step_echo"] += 1
        elif re.fullmatch(r"LOG TEE lines=\d+ pushed=\d+ control=\S+", s):
            c["measurement"] += 1  # one per tee'd step, exact pattern only
        elif not seen_run:
            c["pre_job"] += 1
        elif post:
            c["post_job"] += 1
        else:
            c["uncovered"] += 1; uncovered_set.append(s[:80])
    classes = {k: c[k] for k in ["compared", "pre_job", "post_job", "measurement",
                                 "step_echo", "group_headers", "annotations", "action_output", "uncovered"]}
    classes["sum"] = sum(classes.values())
    classes["total"] = len(joblog)
    # #129/#212: total=sum alone is tautological (each line increments
    # one class), so compared is recomputed by independent multiset
    # intersection and the independent remainder is stated from it:
    # total - intersection - excepted - uncovered. A classification bug
    # that double-counts or drops a line disagrees by name in prove;
    # the plain remainder stays only as the stated closure.
    stripped = Counter(re.sub(r"^\S+Z ", "", l) for l in joblog)
    classes["compared_intersection"] = sum(
        (stripped & Counter(streamlines)).values())
    classes["remainder"] = classes["total"] - classes["sum"]
    recount = _accounting_recount(joblog, streamlines)
    class_keys = ("compared", "pre_job", "post_job", "measurement",
                  "step_echo", "group_headers", "annotations",
                  "action_output", "uncovered")
    classes["recount"] = {k: recount[k] for k in class_keys}
    classes["recount_exact"] = classes["recount"] == {
        k: classes[k] for k in class_keys}
    classes["independent_remainder"] = (
        classes["total"] - classes["compared_intersection"]
        - sum(recount[k] for k in
              ("pre_job", "post_job", "measurement", "step_echo",
               "group_headers", "annotations", "action_output"))
        - recount["uncovered"])
    classes["extra_stream"] = sum(stream.values())
    # #210: extra stream lines by identity, not count: the remaining
    # stream multiset must equal the planted@stream multiset exactly,
    # so a foreign extra and a consumed planted line cannot cancel.
    extra = +stream
    classes["extra_planted_exact"] = extra == Counter(
        l for l in streamlines if l.startswith("planted@stream"))
    classes["extra_sample"] = sorted(extra.elements())[:10]
    classes["result_stream"] = result_stream
    # ordered exact after defined strip only (runner timestamp prefix, above):
    # compared job-log lines in order must equal stream order minus planted@stream
    stream_seq = [l for l in streamlines if not l.startswith("planted@stream")]
    avail = Counter(stream_seq); ordered = []
    for l in joblog:
        s2 = re.sub(r"^\S+Z ", "", l)
        if avail[s2] > 0:
            avail[s2] -= 1; ordered.append(s2)
    classes["ordered_identical"] = ordered == stream_seq
    classes["uncovered_sample"] = uncovered_set[:10]
    classes["excepted"] = {k: classes[k] for k in
        ["pre_job", "post_job", "measurement", "step_echo", "group_headers", "annotations", "action_output"]}
    return classes

def is_heartbeat(line):
    """Anchored heartbeat shape only: work output merely containing the
    word HEARTBEAT must never count as a heartbeat (false liveness)."""
    return line.startswith(("planted@source HEARTBEAT ", "planted@stream HEARTBEAT "))

def interleave(vals):
    pts, hb_mono = [], []
    for ts, line in vals:
        if is_result(line):  # #39: foreign mono, not interleaving evidence
            continue
        m = re.search(r" mono=(\d+)$", line)
        if not m:
            continue
        if line.startswith("planted@stream"):
            if is_heartbeat(line):  # direct heartbeat: real, counts below
                hb_mono.append(int(m.group(1)))
            continue
        pts.append((int(ts) // 10**6, int(m.group(1)), line))
    # #37: tri-state. Too few points, or a span shorter than one heartbeat
    # interval, cannot decide interleaving: undecidable, never false/true.
    mono_span = (max(p[1] for p in pts) - min(p[1] for p in pts)) if pts else 0
    if len(pts) < 2 or len(pts) + len(hb_mono) < 3 or mono_span < 10000:
        return {"interleaved": "undecidable", "reason": "too-few", "n": len(pts),
                "mono_span_ms": mono_span, "max_work_run_ms": None}
    arr_span = max(p[0] for p in pts) - min(p[0] for p in pts)
    offsets = sorted(p[0] - p[1] for p in pts)  # realtime: ~constant; buffered/two-burst: spread ~span
    spread = offsets[int(0.95 * (len(offsets) - 1))] - offsets[int(0.05 * (len(offsets) - 1))]
    hb = [p[1] for p in pts if is_heartbeat(p[2])] + hb_mono
    work = [p[1] for p in pts if not is_heartbeat(p[2])]
    hb_between = sum(1 for h in hb if work and min(work) < h < max(work))
    hb_need = max(1, mono_span // 20000)  # heartbeat every 10s; require at least half density
    ratio = (arr_span / mono_span) if mono_span else 0
    # #37 max-gap: a step's work lines cannot run longer than one heartbeat
    # interval (10 s) without a heartbeat landing between them. Measure the
    # longest first-to-last work run inside any heartbeat-free segment
    # (edges included); density alone can pass while a tail runs bare.
    # Emission order breaks mono ties (stream order), never event type.
    events = [(p[1], i, is_heartbeat(p[2])) for i, p in enumerate(pts)]
    events += [(m, len(pts) + i, True) for i, m in enumerate(hb_mono)]
    max_work_run = 0; seg = []; prev_hb = None
    for mono, _, is_hb in sorted(events):
        if is_hb:
            if seg:
                # head segment: work ran from its first line to this heartbeat
                run = mono - seg[0] if prev_hb is None else seg[-1] - seg[0]
                max_work_run = max(max_work_run, run); seg = []
            prev_hb = mono
        else:
            seg.append(mono)
    if seg:
        # bare tail: step still producing lines long after its last heartbeat
        run = seg[-1] - prev_hb if prev_hb is not None else seg[-1] - seg[0]
        max_work_run = max(max_work_run, run)
    ok = (ratio >= 0.8 and hb_between >= hb_need and spread <= 15000
          and max_work_run <= 10000)
    reason = "ok" if ok else "work-run-too-long" if max_work_run > 10000 else "not-interleaved"
    return {"interleaved": "true" if ok else "false", "reason": reason,
            "mono_span_ms": mono_span, "arrival_span_ms": arr_span,
            "ratio": round(ratio, 3), "offset_spread_ms": spread,
            "max_work_run_ms": max_work_run,
            "hb_between": hb_between, "hb_need": hb_need, "heartbeats": len(hb), "n": len(pts)}

# #320: bounded named retry for GitHub API reads, mirroring the
# #316 governance pattern (tools/governance_gate.py api_get, PR
# #317) -- different code path, the shipped single file cannot
# import tools/. A transient 403 killed heartbeat-stale
# control-check (run 51814068743) with an unhandled traceback.
GH_GET_MAX_ATTEMPTS = 5
GH_GET_MAX_WAIT_S = 120

def _gh_retry_wait(e, attempt):
    """Shared bounded GitHub backoff (#320/#528): wait seconds for
    403/429/5xx honouring Retry-After/reset, else None."""
    if e.code not in (403, 429) and not 500 <= e.code < 600:
        return None
    headers = {str(k).lower(): str(v)
               for k, v in (e.headers.items() if e.headers else [])}
    retry_after = headers.get("retry-after", "")
    reset = headers.get("x-ratelimit-reset", "")
    if retry_after.isdigit():
        return int(retry_after)
    if retry_after:
        # Retry-After HTTP-date form (cubic PR #323): honour
        # the server-directed delay, never retry early
        import email.utils
        try:
            when = email.utils.parsedate_to_datetime(retry_after)
            return max(0, int(when.timestamp()) - int(time.time()))
        except (TypeError, ValueError, OverflowError):
            return 60 if e.code in (403, 429) else \
                min(5 * 2 ** (attempt - 1), 40)
    if headers.get("x-ratelimit-remaining") == "0" and reset.isdigit():
        return max(0, int(reset) - int(time.time()))
    if e.code in (403, 429):
        return 60  # headerless secondary limit: GitHub guidance
    return min(5 * 2 ** (attempt - 1), 40)

def gh_get_conditional(path, token, etag=None):
    """GitHub GET with optional ETag conditional request (#526:
    comment polling at 1 s across parallel attempts exhausted the
    shared per-repo GITHUB_TOKEN primary quota and starved the
    fallback owner; a 304 costs no primary quota). Returns
    (data, etag), or (None, etag) on 304 not-modified."""
    waited = 0
    for attempt in range(1, GH_GET_MAX_ATTEMPTS + 1):
        headers = {"Authorization": f"Bearer {token}",
                   "Accept": "application/vnd.github+json"}
        if etag:
            headers["If-None-Match"] = etag
        req = urllib.request.Request(
            f"https://api.github.com{path}", headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r), (getattr(r, "headers", None)
                                      or {}).get("ETag")
        except urllib.error.HTTPError as e:
            if e.code == 304 and etag:
                return None, etag
            wait = _gh_retry_wait(e, attempt)
            if wait is None or attempt == GH_GET_MAX_ATTEMPTS \
                    or waited + wait > GH_GET_MAX_WAIT_S:
                raise RuntimeError(
                    f"REJECT reason=github-api-{e.code} path={path} "
                    f"attempts={attempt}") from None
            waited += wait
            time.sleep(wait)
        except (urllib.error.URLError, TimeoutError,
                ConnectionError, http.client.HTTPException) as e:
            # transport failure (cubic PR #323): same bounded
            # backoff, then a named reject, never a traceback
            wait = min(5 * 2 ** (attempt - 1), 40)
            if attempt == GH_GET_MAX_ATTEMPTS \
                    or waited + wait > GH_GET_MAX_WAIT_S:
                raise RuntimeError(
                    f"REJECT reason=github-api-transport "
                    f"path={path} attempts={attempt}") from None
            waited += wait
            time.sleep(wait)

def gh_get(path, token):
    return gh_get_conditional(path, token)[0]

def _jobs_or_reject(control, gh, repo, run_id):
    """prove/control-check job list; a bounded gh_get reject prints
    by name with its control and returns None, never a traceback."""
    try:
        return gh_get(f"/repos/{repo}/actions/runs/{run_id}/jobs",
                      gh)["jobs"]
    except RuntimeError as e:
        print(f"{e} control={control}", flush=True)
        return None

def fetch_job_log(repo, token, job_id):
    """Job log fetch sharing gh_get bounded 403/429/5xx backoff
    (#528 buffered root: raw 403 traceback killed control-check).
    404 keeps its 6-attempt/10s late-log retry exact; terminal
    rate-limit/transport rejects by name, never a traceback."""
    path = f"/repos/{repo}/actions/jobs/{job_id}/logs"
    req = urllib.request.Request(
        f"https://api.github.com{path}",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"})
    class NoRedir(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k): return None
    waited = 0
    for attempt in range(6):
        try:
            with urllib.request.build_opener(NoRedir).open(req, timeout=30) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (301, 302, 303, 307, 308):
                with urllib.request.urlopen(e.headers["Location"], timeout=30) as r:
                    return r.read().decode("utf-8", "replace")
            if e.code == 404 and attempt < 5:
                time.sleep(10); continue
            wait = _gh_retry_wait(e, attempt + 1)
            if wait is None:
                raise RuntimeError(
                    f"REJECT reason=github-api-{e.code} path={path} "
                    f"attempts={attempt + 1}") from None
            if attempt + 1 >= GH_GET_MAX_ATTEMPTS \
                    or waited + wait > GH_GET_MAX_WAIT_S:
                raise RuntimeError(
                    f"REJECT reason=github-api-{e.code} path={path} "
                    f"attempts={attempt + 1}") from None
            waited += wait
            time.sleep(wait)
        except (urllib.error.URLError, TimeoutError,
                ConnectionError, http.client.HTTPException):
            wait = min(5 * 2 ** attempt, 40)
            if attempt + 1 >= GH_GET_MAX_ATTEMPTS \
                    or waited + wait > GH_GET_MAX_WAIT_S:
                raise RuntimeError(
                    f"REJECT reason=github-api-transport "
                    f"path={path} attempts={attempt + 1}") from None
            waited += wait
            time.sleep(wait)

class DiagHang(Exception):
    pass

def find_diag_pages(env=None):
    """Runner diag pages dir (_diag/pages): complete job-log coverage,
    delayed. Search env override, runner roots and ancestors of the
    workspace/temp dirs; a dir only counts if it holds page files."""
    env = os.environ if env is None else env
    cands = []
    if env.get("DIAG_PAGES_DIR"):
        cands.append(env["DIAG_PAGES_DIR"])
    for base in [env.get("HOME", "") or "/home/runner"]:
        if base:
            cands += sorted(glob.glob(os.path.join(base, "actions-runner", "cached", "*", "_diag", "pages")))
            # hosted runner layout measured 2026-12-23: extracted/_diag
            cands.append(os.path.join(base, "actions-runner", "extracted", "_diag", "pages"))
            cands.append(os.path.join(base, "actions-runner", "_diag", "pages"))
    for start in [env.get("RUNNER_TEMP", ""), env.get("GITHUB_WORKSPACE", "")]:
        d = start
        for _ in range(5):
            if not d:
                break
            cands.append(os.path.join(d, "_diag", "pages"))
            cands += sorted(glob.glob(os.path.join(d, "actions-runner", "cached", "*", "_diag", "pages")))
            d = os.path.dirname(d)
    for c in cands:
        if os.path.isdir(c) and glob.glob(os.path.join(c, "*.log")):
            return c
    return None

def read_diag_pages(pdir, control="none", deadline_s=60):
    """Read all pages in name order, bounded: a hung read is DiagHang by
    name, never waited out. diag-tail-broken drops the tail page/lines
    before the check (the defect the cross-check must catch)."""
    def _read():
        if control == "diag-hang":  # simulated hung pages read
            while True:
                time.sleep(3600)
        lines = []
        for f in sorted(glob.glob(os.path.join(pdir, "*.log"))):
            with open(f, encoding="utf-8", errors="replace") as fh:
                lines += fh.read().splitlines()
        if control == "diag-tail-broken":
            cut = [i for i, l in enumerate(lines) if "AUDIT done " in l]
            lines = lines[:cut[0]] if cut else lines[:max(0, len(lines) - 50)]
        return lines
    if threading.current_thread() is threading.main_thread():
        def _alarm(sig, frm):
            raise DiagHang(f"diag pages read exceeded {deadline_s}s")
        old = signal.signal(signal.SIGALRM, _alarm)
        signal.setitimer(signal.ITIMER_REAL, deadline_s)
        try:
            return _read()
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, old)
    return _read()

def diag_cross_check(page_lines, streamlines):
    """Final independent cross-check (#34): every streamed seq line except
    the planted@stream class must appear exact in the diag pages, and the
    tail (AUDIT done) must be present. Missing tail = diag-tail-broken;
    a mid-stream hole = diag-mismatch."""
    # #211: multiset, not set membership: each streamed copy needs its
    # own page copy, so losing one duplicate copy is diag-mismatch.
    norm = Counter(re.sub(r"^\S+Z ", "", l) for l in page_lines)
    want = [l for l in streamlines if not l.startswith("planted@stream")
            and not is_result(l)]  # #39 results postdate the diag pages
    missing = []
    for l in want:  # exact line only, no substring
        if norm[l] > 0:
            norm[l] -= 1
        else:
            missing.append(l)
    tail_ok = any("AUDIT done " in l for l in page_lines)
    if not tail_ok:
        reason = "diag-tail-broken"
    elif missing:
        reason = "diag-mismatch"
    else:
        reason = None
    return {"verdict": "PASS" if reason is None else "FAIL", "reason": reason,
            "lines": len(page_lines), "stream_lines": len(want),
            "missing": len(missing), "missing_sample": missing[:3], "tail_ok": tail_ok}

def diag_reason(audit_stream, control):
    """Prove-side gate: the DIAG verdict line the audit job pushed to the
    audit stream. None only on an explicit PASS whose exempted
    diag-step lines are named and counted (#130); absent is its own red."""
    diag = [l for l in audit_stream if l.startswith("DIAG ")]
    if not diag:
        return "diag-absent"
    f = dict(re.findall(r"(\w+)=(\S+)", diag[-1]))
    if f.get("verdict") == "PASS":
        return None if re.fullmatch(r"\d+", f.get("exempted", "")) \
            else "diag-exemption-unnamed"
    return f.get("reason", "diag-mismatch")

def diag(wtoken, rtoken, control, wait_s=720, poll_print_s=30):
    """Audit-job final step: cross-check diag pages against the stream.
    Pages and Loki are both delayed, so poll bounded until the queried
    stream covers every seq issued before this step and the pages carry
    the tail; a PASS on a partial stream would be false assurance. The
    verdict line is pushed to the audit stream for the prove job.
    #130: the cutoff is the highest seq already streamed when diag
    starts — every seq up to it, including lines after AUDIT done, is
    cross-checked exact; seq lines issued after it (this step's own
    tee heartbeats and verdict) are the named exempted class, counted
    on the verdict line, never silently excluded.
    #184: measured pages tail lag exceeds the old 240s bound (both
    controls verdicted at the bound with the final REJECT / 17 tail
    lines still missing), so the bound is 720s under a 15m step
    timeout; and the cutoff advances while polling to pre-diag
    non-heartbeat seqs that only appear in later queries — a cutoff
    frozen at a lagging first query exempted the final REJECT line
    forever. Diag-step tee heartbeats never advance it (chasing them
    would never converge); they stay the exempted class. The advance
    is bounded by the seq counter at diag start (the pre-diag
    high-water): diag-era seq lines issued while polling — this
    step's DIAG-POLL progress lines included — must not raise
    expected_seq past it (plant-off run 51686742594 verdicted
    expected_seq beyond the pre-diag stream, missing lines the pages
    could never carry in time). DIAG-POLL prints every poll_print_s
    so a silent control (plant-off/heartbeat-stale) still moves the
    job log and the pages tail can flush. Pages still advancing at
    the deadline verdict diag-pages-lag; a static absent tail stays
    diag-tail-broken — lag and absent are different verdicts. An
    early-reject audit never prints AUDIT done (heartbeat-stale
    51694688332: missing=0, tail_ok=false for the full 720s), so
    when the bound is reached and pages carry every pre-diag seq
    line, the tail is present by construction and diag PASSes."""
    pdir = find_diag_pages()
    streamlines = [v[1] for v in query(SRC, rtoken, run=RUN)]
    # non-heartbeat high-water: a diag-step tee heartbeat already in
    # the first query must not enter the cutoff (plant-source-direct
    # never prints it, so pages can never carry it)
    cutoff = max((n for l in streamlines if not is_heartbeat(l)
                  and (n := trailer_seq(l))), default=0) or \
        max((n for l in streamlines if (n := trailer_seq(l))), default=0)
    bound = seq_high_water()
    if bound is not None and bound < cutoff:
        bound = None  # stale counter, not this run's high-water
    if pdir is None:
        result = {"verdict": "FAIL", "reason": "diag-absent", "lines": 0,
                  "stream_lines": len(streamlines), "missing": len(streamlines),
                  "missing_sample": [], "tail_ok": False,
                  "pages_state": "absent"}
        pages = 0
    else:
        pages = len(glob.glob(os.path.join(pdir, "*.log")))
        started = time.monotonic()
        deadline = started + wait_s
        first_lines = None; grew = False; last_print = 0.0
        while True:
            try:
                page_lines = read_diag_pages(pdir, control,
                                             deadline_s=10 if control == "diag-hang" else 60)
            except DiagHang:
                result = {"verdict": "FAIL", "reason": "diag-hang", "lines": 0,
                          "stream_lines": len(streamlines), "missing": 0,
                          "missing_sample": [], "tail_ok": False,
                          "pages_state": "hang"}
                break
            # advance from both sides: a pre-diag line visible in the
            # pages but not yet in Loki still raises the cutoff, so
            # stream completeness cannot PASS on a lagging prefix.
            # Page lines carry the job-log timestamp: strip it before
            # the heartbeat check or the diag-step tee heartbeat
            # (held to EOF under buffered, #141 run 51708693668)
            # enters the cutoff and the stream is never complete
            page_stripped = [re.sub(r"^\S+Z ", "", p)
                             for p in page_lines]
            cutoff = max([cutoff] + [n for l in streamlines
                                     + page_stripped
                if not is_heartbeat(l)
                and (n := trailer_seq(l))
                and (bound is None or n <= bound)])
            seqs = {n for l in streamlines if (n := trailer_seq(l))}
            # complete stream: seq continuous 1..cutoff and the audit
            # tail accounted — AUDIT done in it, or the seq-counter
            # bound reached (early-reject audits, heartbeat-stale
            # 51694688332, never print AUDIT done; cutoff == bound
            # with a continuous stream is the whole pre-diag stream).
            # #321: the bound includes the diag-tee initial heartbeat
            # seq while the cutoff excludes heartbeats, so with
            # heartbeats on cutoff < bound forever and early-reject
            # completeness was unreachable (buffered 51814079663:
            # missing=0, full 720s, diag-pages-lag). Every seq in
            # (cutoff, bound] accounted as a heartbeat in the stream
            # or the pages completes it truthfully; an unaccounted
            # seq in that range still blocks completion by name.
            hb_accounted = {n for l in streamlines + page_stripped
                            if is_heartbeat(l)
                            and (n := trailer_seq(l))}
            complete = set(range(1, cutoff + 1)) <= seqs and (
                any(l.startswith("AUDIT done ") for l in streamlines)
                or (bound is not None and all(
                    n in hb_accounted
                    for n in range(cutoff + 1, bound + 1))))
            result = diag_cross_check(
                page_lines,
                [l for l in streamlines
                 if (n := trailer_seq(l)) and n <= cutoff])
            if complete and result["missing"] == 0 \
                    and not result["tail_ok"]:
                # pages carry every pre-diag seq line: the tail is
                # present by construction, AUDIT done or not (#184)
                result["tail_ok"] = True
                result["reason"] = None
                result["verdict"] = "PASS"
            result["expected_seq"] = cutoff
            result["stream_complete"] = complete
            if not complete and result["reason"] is None:
                result["verdict"], result["reason"] = "FAIL", "diag-stream-incomplete"
            if first_lines is None:
                first_lines = result["lines"]
            elif result["lines"] > first_lines:
                grew = True
            if result["verdict"] == "PASS":
                result["pages_state"] = "complete"
            elif result["reason"] == "diag-tail-broken" and grew:
                result["reason"] = "diag-pages-lag"
                result["pages_state"] = "lagging"
            else:
                result["pages_state"] = "lagging" if grew else "static"
            # delayed pages/stream: lag may heal, so only a PASS (or a
            # control, or the deadline) ends the poll; controls stay
            # red by their own name
            if control in ("diag-tail-broken", "diag-hang") \
                    or result["verdict"] == "PASS" \
                    or (now := time.monotonic()) >= deadline:
                break
            elapsed = now - started
            if elapsed - last_print >= poll_print_s:
                last_print = elapsed
                print(f"DIAG-POLL elapsed_s={int(elapsed)} "
                      f"expected_seq={cutoff} pages_lines={result['lines']} "
                      f"missing={result['missing']} "
                      f"tail_ok={str(result['tail_ok']).lower()} "
                      f"pages_state={result['pages_state']}", flush=True)
            time.sleep(2)
            streamlines = [v[1] for v in query(SRC, rtoken, run=RUN)]
    if result["verdict"] == "PASS":
        # count the exempted diag-step lines as they stand at verdict
        streamlines = [v[1] for v in query(SRC, rtoken, run=RUN)]
    exempted = sum(1 for l in streamlines
                   if (n := trailer_seq(l)) and n > cutoff)
    line = (f"DIAG pages={pages} lines={result['lines']} stream_lines={result['stream_lines']} "
            f"expected_seq={result.get('expected_seq', cutoff)} "
            f"stream_complete={str(result.get('stream_complete', False)).lower()} "
            f"missing={result['missing']} tail_ok={str(result['tail_ok']).lower()} "
            f"pages_state={result.get('pages_state', 'static')} "
            f"exempted={exempted} verdict={result['verdict']}"
            + (f" reason={result['reason']}" if result["reason"] else "")
            + f" seq=0 run={RUN} mono={int(time.monotonic()*1000)}")
    push(AUDIT_SRC, line, wtoken)
    print(line, flush=True)
    if result["verdict"] != "PASS":
        detail = (f"DIAG-DETAIL missing_sample={result['missing_sample']} "
                  f"seq=0 run={RUN} mono={int(time.monotonic()*1000)}")
        push(AUDIT_SRC, detail, wtoken)
        print(detail, flush=True)
    return 0 if result["verdict"] == "PASS" else 1

EXPECTED_RED = {"plant-off": "plant-off", "lossy": "uncovered-lines", "buffered": "not-interleaved",
                "diag-tail-broken": "diag-tail-broken", "diag-hang": "diag-hang",
                "heartbeat-stale": "heartbeat-stale",
                "plant-source-direct": "plant-source-direct",
                "plant-source-lost": "plant-source-lost",
                # anomaly reporting worked: prove is red only as a control
                "anomaly": "control-cannot-be-goal"}

def audit_section(log):
    # prove counts only the real audit: fixture fake AUDIT lines
    # streamed before the last AUDIT start are not challenges
    idx = log.rfind("\nAUDIT start ")
    if idx >= 0:
        return log[idx + 1:]
    return log

def challenged_nonces(log):
    # exact cycles only, and only when the response time was streamed (#13)
    return {m.group(1) for m in re.finditer(
        r"AUDIT cycle=\d+ nonce=(\S+) expected=(\d+) received=\2 exact=true response_time_s=[\d.]+", log)}

def answers_match_challenges(log, answers):
    """Every exact challenge answered; answers only for challenged nonces
    (a failed first attempt's answer belongs, a stranger's does not; a
    timed-out first attempt has no answer and that is not a mismatch)."""
    # a named failure attempt (#132) is a challenged nonce too: its
    # owner answer may exist (answer-parse/poll-query failure), and the
    # exact retry must not red answers-count for it
    all_nonces = {m.group(1) for m in re.finditer(
        r"AUDIT cycle=\d+ nonce=(\S+) (?:expected=\d+ received=\d+ "
        r"exact=(?:true|false)|exact=false reason=challenge-)", log)}
    return challenged_nonces(log) <= answers <= all_nonces

def answer_nonces(lines):
    return {m.group(1) for l in lines if (m := re.search(r"^ANSWER nonce=(\S+)", l))}

# #129: each control's defect has named consequences prove would also
# report; they are suppressed by name (and listed as suppressed= on
# the PROOF line) so the emitted reason set is exactly the control's
# own reason. Anything else appearing is a second defect and must
# red control-check, never hide behind the expected red.
_RT_EVIDENCE = tuple(f"runtime-test-{n}" for n in RUNTIME_TESTS)
CONTROL_CONSEQUENCES = {
    "plant-off": _RT_EVIDENCE + ("audit-failed", "canary-absent", "challenge-count",
                  "heartbeat-stale", "secondary-heartbeat-absent",
                  "not-interleaved", "interleaved-undecidable"),
    "lossy": _RT_EVIDENCE + ("audit-failed", "seq-gap", "plant-source-lost",
              "canary-absent", "challenge-count", "answers-count",
              "answer-mirror-missing", "challenge-route-unrecorded",
              "heartbeat-stale", "secondary-heartbeat-absent",
              "not-interleaved", "interleaved-undecidable", "diag-*"),
    # buffered (#141 run 51702667910): held pushes drain serially at
    # tee EOF (~0.8s/line, 41 audit lines = 32.6s) with the heartbeat
    # thread stopped, so the mono heartbeat gap across the drain
    # (35.9s) reds heartbeat-stale by construction of the one defect
    "buffered": _RT_EVIDENCE + ("challenge-count", "heartbeat-stale"),
    "heartbeat-stale": _RT_EVIDENCE + ("audit-failed", "challenge-count",
                        "answers-count", "answer-mirror-missing",
                        "challenge-route-unrecorded", "not-interleaved",
                        "interleaved-undecidable", "diag-*"),
    "diag-tail-broken": _RT_EVIDENCE + ("audit-failed",),
    "diag-hang": _RT_EVIDENCE + ("audit-failed",),
    # plant-source-direct (#141 run 51702736361): direct lines never
    # reach the diag pages, so diag-mismatch fails the audit job
    # (audit-failed); and STREAM-ONLY + 3 canaries push synchronously
    # in the audit process before the schedule (~2.6s over the printed
    # path), so the first challenge lands at 4.6s, past the pinned 3s
    # tolerance (countdown-inexact) — both from the one defect
    "plant-source-direct": _RT_EVIDENCE + ("audit-failed",
                            "countdown-inexact"),
    "plant-source-lost": _RT_EVIDENCE + ("audit-failed", "challenge-count",
                          "answers-count", "seq-gap", "uncovered-lines",
                          "not-interleaved", "interleaved-undecidable",
                          "diag-*"),
    "anomaly": _RT_EVIDENCE,
}

def prove_reasons(prove_log, audit_log, control):
    """Exact set of REJECT reasons prove emitted for this control
    (exact fields only, as named_red). The plant-off audit-log line
    counts as its reason when prove emitted none."""
    reasons = set()
    for raw in prove_log.splitlines():
        stripped = re.sub(r"^\S+Z ", "", raw)
        f = dict(re.findall(r"(\w+)=(\S+)", stripped))
        if stripped.startswith("REJECT ") and f.get("control") == control \
                and f.get("reason"):
            reasons.add(f["reason"])
    if control == "plant-off" and not reasons and any(
            re.sub(r"^\S+Z ", "", l)
            == "REJECT plant-off heartbeats=0 control=plant-off"
            for l in audit_log.splitlines()):
        reasons.add("plant-off")
    return reasons

def named_red(prove_log, audit_log, control):
    """Exact field match only: a REJECT/CONTROL-EXPECTED-RED line whose
    reason= and control= fields equal this control's expected pair.
    Substrings, suffixed values, or another control's red do not count."""
    want = EXPECTED_RED.get(control)
    if not want:
        return False
    for raw in prove_log.splitlines():
        f = dict(re.findall(r"(\w+)=(\S+)", re.sub(r"^\S+Z ", "", raw)))
        if raw.split("Z ", 1)[-1].startswith(("REJECT ", "CONTROL-EXPECTED-RED ")) \
                and f.get("reason") == want and f.get("control") == control:
            return True
    if control == "plant-off":
        return any(re.sub(r"^\S+Z ", "", l) == "REJECT plant-off heartbeats=0 control=plant-off"
                   for l in audit_log.splitlines())
    return False

def _emit_results(lines, wtoken, rtoken, control):
    """#39: stream results into the source stream; failure is named and
    fails the job, never a silent unstreamed result."""
    try:
        stream_results(lines, wtoken, rtoken)
        return True
    except Exception as e:
        print(f"REJECT reason=result-not-streamed control={control} detail={e}")
        return False

def _github_env(control):
    """#217: prove/control-check without their GitHub env reject by
    name, never a KeyError traceback."""
    missing = [k for k in ("GITHUB_TOKEN", "GITHUB_REPOSITORY",
                           "GITHUB_RUN_ID") if not os.environ.get(k)]
    if missing:
        print(f"REJECT reason=github-env-missing control={control} "
              f"env={','.join(missing)}", flush=True)
        return None
    return (os.environ["GITHUB_TOKEN"], os.environ["GITHUB_REPOSITORY"],
            os.environ["GITHUB_RUN_ID"])

def control_check(control, wtoken="", rtoken=""):
    """Red-by-name: prove job must have FAILED for the control's named reason.
    Its own result streams into the source stream (#39), no heartbeat."""
    if not RUN: print("REJECT reason=run-id-missing control=" + control); return 1
    if (env := _github_env(control)) is None: return 1
    gh, repo, run_id = env
    jobs = _jobs_or_reject(control, gh, repo, run_id)
    if jobs is None:
        return 1
    by = {j["name"]: j for j in jobs}
    want = EXPECTED_RED.get(control)
    if not want:
        line = f"CONTROL-CHECK FAIL control={control} reason=unknown-control"
        print(line)
        _emit_results([line], wtoken, rtoken, control)
        return 1
    try:
        prove_log = fetch_job_log(repo, gh, by["prove"]["id"])
        audit_log = fetch_job_log(repo, gh, by["audit"]["id"])
    except RuntimeError as e:
        print(f"{e} control={control}", flush=True)
        return 1
    named = named_red(prove_log, audit_log, control)
    # #129: exactly the expected reason set (plus the cannot-be-goal
    # marker); any extra reason is a second defect hiding behind the
    # control and reds the check by name
    reasons = prove_reasons(prove_log, audit_log, control)
    extra = sorted(reasons - {want, "control-cannot-be-goal"})
    exact = reasons in ({want}, {want, "control-cannot-be-goal"})
    # #39: an expected red whose result never streamed is not a pass
    result_streamed = ("result-not-streamed" not in prove_log
                       and "audit-result-not-streamed" not in prove_log)
    ok = by["prove"]["conclusion"] == "failure" and exact and result_streamed
    line = (f"CONTROL-CHECK {'PASS' if ok else 'FAIL'} control={control} expected_reason={want} "
          f"reason_found={want if named else 'none'} "
          f"reasons_found={','.join(sorted(reasons)) or 'none'} "
          f"extra={','.join(extra) or 'none'} "
          f"prove_conclusion={by['prove']['conclusion']} "
          f"audit_conclusion={by['audit']['conclusion']} named={str(named).lower()} "
          f"result_streamed={str(result_streamed).lower()}")
    print(line)
    if not _emit_results([line], wtoken, rtoken, control):
        return 1
    return 0 if ok else 1


def prove(rtoken, control, wtoken=""):
    if not RUN: print("REJECT reason=run-id-missing control=" + control); return 1
    if (env := _github_env(control)) is None: return 1
    gh, repo, run_id = env
    jobs = _jobs_or_reject(control, gh, repo, run_id)
    if jobs is None:
        return 1
    audit_job = [j for j in jobs if j["name"] == "audit"][0]
    try:
        log = fetch_job_log(repo, gh, audit_job["id"])
    except RuntimeError as e:
        print(f"{e} control={control}", flush=True)
        return 1
    # Loki ingestion lags the last pushes; poll bounded for seq continuity
    # so a lagging query cannot fake a seq-gap (lossy keeps its own red)
    for attempt in range(13):
        vals = query(SRC, rtoken, run=RUN)
        seqs_now = sorted(n for v in vals if (n := trailer_seq(v[1])))
        # a lagging tail must not fake plant-source-lost either (#35)
        if (seqs_now == list(range(1, len(seqs_now) + 1))
                and plant_source_mismatch(log.splitlines(),
                                          [v[1] for v in vals])["lost"] == 0) \
                or attempt == 12:
            break
        time.sleep(5)
    streamlines = [v[1] for v in vals]
    acc = accounting(log.splitlines(), streamlines)
    inter = interleave(vals)
    planted_stream = sum(1 for l in streamlines if l.startswith("planted@stream"))
    # #210: extra identity (multiset), never the count alone
    identical = (acc["uncovered"] == 0 and acc["extra_planted_exact"]
                 and acc["ordered_identical"])
    hb_stream = sum(1 for l in streamlines if is_heartbeat(l))
    canary_stream = sum(1 for l in streamlines if "CANARY" in l)
    seqs = sorted(n for l in streamlines if (n := trailer_seq(l)))
    seq_continuous = seqs == list(range(1, len(seqs) + 1))
    m_dur = re.search(r"AUDIT start control=\S+ duration_s=(\d+)", log)
    dur = int(m_dur.group(1)) if m_dur else 0
    section = audit_section(log)
    m_sched = re.search(r"AUDIT schedule challenges=(\d+)", section)
    sched_n = int(m_sched.group(1)) if m_sched else 0
    exact_n = len(re.findall(r"AUDIT cycle=\d+ nonce=\S+ expected=(\d+) received=\1 exact=true response_time_s=[\d.]+", section))
    audit_stream = [v[1] for v in query(AUDIT_SRC, rtoken, run=RUN)]
    answers = answer_nonces(audit_stream)
    watch = [l for l in audit_stream if l.startswith("WATCH-REPORT ")]
    wm = re.search(r"lines_read=(\d+) anomalies=(\d+) kinds=(\S+)", watch[-1]) if watch else None
    want_ch = 3 if dur >= 600 else 2 if dur >= 180 else 1
    run_kind = "goal" if control == "none" and dur >= 900 else "rehearsal" if control == "none" else "control"
    psm = plant_source_mismatch(log.splitlines(), streamlines)
    reasons = []
    if control in ("plant-source-direct", "plant-source-lost") \
            and not SOURCES[0]["plantable"]:
        # control cannot arm on a planted@stream primary; named, not faked
        reasons.append("plant-source-not-plantable")
    if audit_job.get("conclusion") != "success": reasons.append("audit-failed")
    if psm["direct"]: reasons.append("plant-source-direct")
    if psm["lost"]: reasons.append("plant-source-lost")
    if canary_stream == 0 and not psm["lost"]: reasons.append("canary-absent")
    if not seq_continuous: reasons.append("seq-gap")
    if control != "buffered" and (sched_n < want_ch or exact_n != sched_n):
        reasons.append("challenge-count")
    if countdown_inexact(section): reasons.append("countdown-inexact")
    if control != "buffered" and not answers_match_challenges(section, answers):
        reasons.append("answers-count")
    if control != "buffered" and challenged_nonces(section) - answers:
        reasons.append("answer-mirror-missing")
    exact_lines = re.findall(
        r"AUDIT cycle=\d+ nonce=\S+ expected=(\d+) received=\1 "
        r"exact=true response_time_s=[\d.]+[^\n]*", section)
    if exact_lines and not all(
            "route=" in l for l in re.findall(
                r"AUDIT cycle=\d+ [^\n]*exact=true[^\n]*", section)):
        reasons.append("challenge-route-unrecorded")
    if (fr := fixture_reason(section, challenge_fixture(), control)):
        reasons.append(fr)
    if acc["uncovered"] > 0: reasons.append("uncovered-lines")
    if inter["interleaved"] == "undecidable": reasons.append("interleaved-undecidable")
    elif inter["interleaved"] != "true": reasons.append("not-interleaved")
    if hb_stream == 0 and not psm["lost"]: reasons.append("plant-off")
    sec_hb = secondary_heartbeats(rtoken)
    if any(n == 0 for n in sec_hb.values()): reasons.append("secondary-heartbeat-absent")
    hb_stats = heartbeat_stats(vals)
    sec_stale = [src["name"] for src in SOURCES[1:]
                 if heartbeat_stats(query(src["name"], rtoken, run=RUN))["stale"]]
    if control != "lossy" and (sec_stale or (hb_stats["stale"] and not psm["lost"])):
        reasons.append("heartbeat-stale")
    if not identical and acc["uncovered"] == 0 and not psm["direct"]:
        reasons.append("not-identical")
    if acc["total"] != acc["sum"] or acc["remainder"] != 0 \
            or acc["compared"] != acc["compared_intersection"] \
            or acc["independent_remainder"] != 0 \
            or not acc["recount_exact"]:
        reasons.append("accounting-sum")
    if control == "none" and not wm: reasons.append("watch-absent")  # #36
    if wm and (wr := watch_kinds_reason(control, wm.group(3))):
        reasons.append(wr)  # #133 defect kinds gate control=none
    dr = diag_reason(audit_stream, control)  # #34 diag pages cross-check
    if dr and not (dr == "diag-mismatch" and psm["direct"]):
        # every control: a diag failure is either the control's own
        # reason, a named consequence suppressed below, or a second
        # defect that must stay visible (#129)
        reasons.append(dr)
    if control == "anomaly" and not (wm and "error-line:" in wm.group(3)):
        reasons.append("anomaly-not-reported")
    # #127: each embedded runtime test gated on its real evidence;
    # announcement = exactly one announced + one executed line each
    # anchored at line start (optional job-log timestamp): a
    # DIAG-DETAIL missing_sample quoting RUNTIME-TEST lines is not a
    # second announcement (#141 diag-tail-broken run 51702728374)
    announced = Counter(re.findall(
        r"^(?:\S+Z )?RUNTIME-TEST (\S+) embedded-in-template "
        r"phase=(\S+)", section, re.M))
    # #273: exact set — an unknown test or unknown phase announcement
    # is not exactly-one-of-each and reds by the same name
    if announced != Counter({(n, ph): 1 for n in RUNTIME_TESTS
                             for ph in ("announced", "executed")}):
        reasons.append("runtime-test-announcement")
    folder_ok = bool(re.search(
        r"^\S+Z FOLDER-STEP attempt=" + re.escape(ATTEMPT) +
        r" datasource_uid=" +
        re.escape(CONFIG["grafana"]["datasource_uid"]) +
        r" readback=exact( seq=|$)", log, re.M))
    runtime_results = {
        "folder-readback": folder_ok,
        "heartbeat-liveness": hb_stream > 0 and not hb_stats["stale"]
            and all(n > 0 for n in sec_hb.values()) and not sec_stale,
        "challenge-last5": sched_n >= want_ch and exact_n == sched_n
            and answers_match_challenges(section, answers),
        "stream-identity": identical and inter["interleaved"] == "true"
            and seq_continuous and acc["remainder"] == 0
            and canary_stream > 0 and not psm["direct"]
            and not psm["lost"] and dr is None,
        "owner-watch": bool(wm) and (control != "anomaly"
            or "error-line:" in wm.group(3)),
    }
    reasons += [f"runtime-test-{n}" for n in RUNTIME_TESTS
                if not runtime_results[n]]
    # #129: suppress only the control's named consequences, listed on
    # the PROOF line; the emitted set is exactly its own reason
    exc = CONTROL_CONSEQUENCES.get(control, ())
    suppressed = [r for r in reasons if r in exc or any(
        e.endswith("*") and r.startswith(e[:-1]) for e in exc)]
    reasons = [r for r in reasons if r not in suppressed]
    ok = not reasons and control == "none"
    if control != "none" and not (control == "anomaly" and reasons):
        reasons.append("control-cannot-be-goal")
    proof_line = (f"PROOF control={control} duration_s={dur} run_kind={run_kind} audit_conclusion={audit_job.get('conclusion')} "
          f"challenges_scheduled={sched_n} challenges_exact={exact_n} answers={len(answers)} "
          f"canary={canary_stream} seq_continuous={str(seq_continuous).lower()} seq_max={seqs[-1] if seqs else 0} basis=github-job-log total={acc['total']} sum={acc['sum']} "
          f"compared={acc['compared']} pre_job={acc['pre_job']} post_job={acc['post_job']} "
          f"measurement={acc['measurement']} step_echo={acc['step_echo']} group_headers={acc['group_headers']} "
          f"annotations={acc['annotations']} action_output={acc['action_output']} uncovered={acc['uncovered']} extra_stream={acc['extra_stream']} extra_planted_exact={str(acc['extra_planted_exact']).lower()} independent_remainder={acc['independent_remainder']} recount_exact={str(acc['recount_exact']).lower()} result_stream={acc['result_stream']} "
          f"planted_stream={planted_stream} plant_source_direct={psm['direct']} plant_source_lost={psm['lost']} identical={str(identical).lower()} identical_basis=exact-line-ordered interleaved={inter['interleaved']} max_work_run_ms={inter.get('max_work_run_ms')} "
          f"mono_span_ms={inter.get('mono_span_ms')} arrival_span_ms={inter.get('arrival_span_ms')} "
          f"ratio={inter.get('ratio')} offset_spread_ms={inter.get('offset_spread_ms')} "
          f"hb_between={inter.get('hb_between')} hb_need={inter.get('hb_need')} heartbeats={hb_stream} "
          f"hb_max_gap_s={hb_stats['max_gap_s']} hb_tail_gap_s={hb_stats['tail_gap_s']} "
          f"secondary_heartbeats={','.join(f'{k}:{v}' for k, v in sec_hb.items()) or 'none'} "
          f"secondary_stale={','.join(sec_stale) or 'none'} "
          f"watch_lines={wm.group(1) if wm else 'none'} watch_anomalies={wm.group(2) if wm else 'none'} "
          f"watch_kinds={wm.group(3) if wm else 'none'} diag={dr or 'pass'} "
          f"diag_exempted={(m.group(1) if (m := re.search(r' exempted=(\d+) ', ' '.join(audit_stream))) else 'none')} "
          f"runtime_tests={','.join(n + ':' + ('pass' if runtime_results[n] else 'fail') for n in RUNTIME_TESTS)} "
          f"suppressed={','.join(suppressed) or 'none'} "
          f"excepted={','.join(f'{k}:{v}' for k, v in acc['excepted'].items())} "
          f"uncovered_sample={acc['uncovered_sample']} verdict={'PASS' if ok else 'FAIL'}"
          f" reasons={','.join(reasons) or 'none'} seq=0 run={RUN} mono={int(time.monotonic()*1000)}")
    print(proof_line)
    result_lines = [proof_line]
    for r in reasons:
        line = f"REJECT reason={r} control={control} uncovered={acc['uncovered']} interleaved={inter['interleaved']}"
        print(line); result_lines.append(line)
    if control != "none" and EXPECTED_RED.get(control) in reasons:
        line = f"CONTROL-EXPECTED-RED control={control} reason={EXPECTED_RED[control]}"
        print(line); result_lines.append(line)
    # #39: results land in the source stream as result@stream (seq=0, no
    # heartbeat: the source has ended), read back exact or named red.
    # Source first: the audit stream must not record a proof whose
    # source-stream result delivery failed.
    if not _emit_results(result_lines, wtoken, rtoken, control):
        return 1
    if wtoken:  # verdict evidence on the audit stream, readable without job logs
        try:
            push(AUDIT_SRC, proof_line, wtoken)
        except Exception as e:  # named red; control-check gates on it too
            print(f"REJECT reason=audit-result-not-streamed control={control} detail={e}")
            return 1
    return 0 if ok else 1

# --- REQ-063 (#489) realtime full runner control -------------------------
# Agent channel polling over GitHub issue comments: HTTPS both sides
# (the controller VM has no direct TCP/UDP egress, so SSH/tmate cannot
# be dialed; the GitHub API is the proven free HTTPS channel). Each
# command comment is HMAC-signed with RUNNER_CONTROL_SECRET (only
# Moos's credential); unauthenticated/replayed/wrong-run commands
# reject by name and never execute. Output streams realtime to the
# same Loki stream; heartbeat silence verdicts by name. The agent is
# the controlled process itself, not a monitor layer (two-monitor-max).
CONTROL_SRC = "runner-control"
CONTROL_POLL_S = 2
CONTROL_HEARTBEAT_S = 10
CONTROL_SILENCE_BOUND_S = 30
_CONTROL_RE = re.compile(
    r"^RUNNER-CONTROL run=(\S+) nonce=(\S+) sig=([0-9a-f]{64})\s*\n"
    r"```\n(.*?)\n```\s*$", re.S)

def control_sign(secret, run, nonce, command):
    return hmac.new(secret.encode(),
                    f"{run}\n{nonce}\n{command}".encode(),
                    hashlib.sha256).hexdigest()

def control_parse(body, secret, run, seen, seen_lock=None):
    """(nonce, command) for a signed command for this run; None for a
    non-control comment; named RuntimeError reject otherwise. A nonce
    is consumed only by a valid command (replay rejects by name)."""
    if not body.startswith("RUNNER-CONTROL"):
        return None
    m = _CONTROL_RE.match(body.strip())
    if not m:
        raise RuntimeError("REJECT runner-control-malformed")
    crun, nonce, sig, command = m.groups()
    if crun != run:
        raise RuntimeError(f"REJECT runner-control-wrong-run run={crun}")
    if nonce in seen:
        raise RuntimeError(f"REJECT runner-control-replay nonce={nonce}")
    if not hmac.compare_digest(
            sig, control_sign(secret, run, nonce, command)):
        raise RuntimeError(
            f"REJECT runner-control-unauthenticated nonce={nonce}")
    # atomic check-and-add: same nonce on tunnel + fallback
    # concurrently executes exactly once (cross-channel replay)
    with seen_lock or contextlib.nullcontext():
        if nonce in seen:
            raise RuntimeError(
                f"REJECT runner-control-replay nonce={nonce}")
        seen.add(nonce)
    return nonce, command

def control_silence_verdict(last_beat_s, now_s,
                            bound_s=CONTROL_SILENCE_BOUND_S):
    if last_beat_s is None or now_s - last_beat_s > bound_s:
        return "runner-control-silence"
    return None

def control_exec(command, emit, cwd_file="/tmp/runner-control-cwd",
                 timeout_s=300, registry=None):
    """Run one signed command in bash, streaming each output line to
    emit() as it appears; cwd persists between commands (shell-like).
    Returns the exit code; timeout kills and returns 124 by name."""
    cwd = os.getcwd()
    try:
        with open(cwd_file) as f:
            saved = f.read().strip()
        if saved and os.path.isdir(saved):
            cwd = saved
    except OSError:
        pass
    wrapped = command + '\n__rc=$?; pwd > ' + cwd_file + '; exit $__rc'
    env = {k: v for k, v in os.environ.items() if not SECRET_ENV.search(k)}
    proc = subprocess.Popen(["bash", "-c", wrapped], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    if registry is not None:
        registry.add(proc)
    os.set_blocking(proc.stdout.fileno(), False)
    buf = b""
    started = time.monotonic()
    deadline = started + timeout_s
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            proc.kill(); proc.wait()
            if registry is not None:
                registry.discard(proc)
            emit(f"REJECT runner-control-command-timeout run={RUN} bound_s={timeout_s}")
            return 124
        ready, _, _ = select.select([proc.stdout], [], [], min(remaining, 1.0))
        if ready:
            chunk = os.read(proc.stdout.fileno(), 65536)
            if not chunk: break
            buf += chunk  # noqa
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1); emit(line.decode("utf-8", "replace").rstrip("\r"))
        elif proc.poll() is not None: break
    if buf: emit(buf.decode("utf-8", "replace").rstrip("\r"))
    rc = proc.wait()
    if registry is not None:
        registry.discard(proc)
    return rc

def _gh_post_comment(repo, issue, token, body):
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/issues/{issue}/comments",
        data=json.dumps({"body": body}).encode(), method="POST",
        headers={"Authorization": f"Bearer {token}",
                 "Accept": "application/vnd.github+json",
                 "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)["id"]

def control_heartbeat_verdict(beat_times_s, bound_s, end_s=None):
    """#498: named verdict when heartbeat gaps widen past bound,
    incl. silence from the last beat to run end (coupled-to-exec
    heartbeats red here by name, stress 24.4s)."""
    if not beat_times_s or any(
            b - a > bound_s
            for a, b in zip(beat_times_s, beat_times_s[1:])) or (
            end_s is not None and end_s - beat_times_s[-1] > bound_s):
        return "runner-control-heartbeat-gap"
    return None

def control_comments(repo, issue, token, state=None):
    """#499: issue comments paginated past the 100 ceiling
    (per_page=100&page=N until a short page); a command past
    comment 100 is seen, never silently dead. With state, polling
    resumes at the last non-full page instead of refetching the
    whole history every poll (token budget), and that resume page
    is fetched conditionally (#526): an unchanged page answers 304
    at no primary-quota cost and the cached batch returns exact; a
    changed page refetches and pagination advances exact. At an
    exact page boundary the empty resume page and the previous
    page both revalidate conditionally, so a deletion shifting a
    new comment onto the previous page is seen without an
    unconditional fetch recreating the quota exhaustion."""
    base = f"/repos/{repo}/issues/{issue}/comments?per_page=100&page="
    out, page = [], (state or {}).get("page", 1)
    etag = (state or {}).get("etag")
    cached = list((state or {}).get("batch") or [])
    prev_etag = (state or {}).get("prev_etag")
    prev_batch = list((state or {}).get("prev_batch") or [])
    if state is not None and page > 1 and not cached:
        prev, new_prev_etag = gh_get_conditional(
            base + str(page - 1), token, prev_etag)
        prev_changed = prev is not None
        if not prev_changed:
            prev = prev_batch
        batch, new_etag = gh_get_conditional(
            base + str(page), token, etag)
        if batch is None and not prev_changed:
            return prev
        if not batch and prev_changed:
            state.update(page=page - 1, etag=new_prev_etag,
                         batch=list(prev))
            return prev
        out = list(prev)
        if batch is not None and len(batch) < 100:
            state.update(page=page, etag=new_etag, batch=list(batch),
                         prev_etag=new_prev_etag, prev_batch=list(prev))
            return out + batch
        if batch is not None:
            out.extend(batch)
            prev_etag, prev_batch = new_etag, list(batch)
            page += 1
            etag, cached = None, []
    while True:
        batch, new_etag = gh_get_conditional(
            base + str(page), token, etag)
        if batch is None:  # 304: resume page unchanged
            batch = cached
        out.extend(batch)
        if len(batch) < 100:
            if state is not None:
                state.update(page=page, etag=new_etag,
                             batch=list(batch), prev_etag=prev_etag,
                             prev_batch=list(prev_batch))
            return out
        prev_etag, prev_batch = new_etag, list(batch)
        page += 1
        etag, cached = None, []

def control_agent(wtoken, duration_s, repo=None, issue=489,
                  secret=None, gh_token=None, poll_s=CONTROL_POLL_S,
                  heartbeat_s=None, tunnel=False, cloudflared_bin=None):
    """Poll the control issue for signed commands for this run and
    execute them realtime; tunnel primary (#497) when enabled,
    signed-comment fallback (#499), heartbeat own thread (#498),
    run id on every line. Returns 0 at duration end; missing
    secret/token rejects by name."""
    repo = repo or os.environ.get("GITHUB_REPOSITORY", "")
    secret = secret if secret is not None else os.environ.get(
        "RUNNER_CONTROL_SECRET", "")
    gh_token = gh_token if gh_token is not None else os.environ.get(
        "GITHUB_TOKEN", "")
    if not secret:
        print(f"REJECT runner-control-secret-missing run={RUN}",
              flush=True)
        return 1
    if not gh_token or not repo:
        print(f"REJECT runner-control-github-token-missing run={RUN}",
              flush=True)
        return 1
    if heartbeat_s is None:
        heartbeat_s = CONTROL_HEARTBEAT_S
    push_failures = [0]
    async_push = AsyncEmit(push, wtoken) if wtoken else None
    def emit(line):
        # print immediate; Grafana push async (#525) so ack/done and
        # heartbeat never wait on Loki; flush at end proves no loss
        print(line, flush=True)
        if async_push is not None:
            async_push(line)
    seen, seen_lock, last_id = set(), threading.Lock(), 0
    try:
        poll_state = {}
        existing = control_comments(repo, issue, gh_token, poll_state)
        last_id = max([c["id"] for c in existing], default=0)
    except RuntimeError as e:
        emit(f"REJECT runner-control-poll-failed run={RUN} detail={e}")
        if async_push is not None:
            async_push.flush()
        return 1
    # #497 tunnel primary; failure/death names its verdict and the
    # signed-comment loop runs either way, never silently.
    tunnel_state = tunnel_proc = None
    tunnel_dead_named = False
    route = "signed-comment-fallback"
    if tunnel:
        try:
            listener = tunnel_listen()
            tunnel_state = tunnel_server_start(
                listener, secret, RUN, emit, seen=seen,
                seen_lock=seen_lock)
            tunnel_proc, tunnel_url = tunnel_start(
                listener.getsockname()[1], bin_path=cloudflared_bin,
                emit=emit,
                label=tunnel_label(CONFIG["attempt"], RUN))
            tunnel_publish_url(emit, tunnel_url, RUN)
            route = "tunnel-primary"
        except RuntimeError as e:
            emit(f"REJECT tunnel-unavailable run={RUN} detail={e} "
                 f"fallback=signed-comment")
            _tunnel_teardown(tunnel_state, tunnel_proc)
            tunnel_state = tunnel_proc = None
    emit(f"RUNNER-CONTROL ready run={RUN} issue={issue} "
         f"route={route} "
         f"latency={'sub-second' if route == 'tunnel-primary' else 'not-sub-second'} "
         f"poll_s={poll_s} heartbeat_s={heartbeat_s}")
    start = last_poll_ok = time.monotonic()
    poll_latency_ms = [0]
    beat_times, stop_beat = [], threading.Event()
    def heartbeat():
        while not stop_beat.is_set():
            beat_times.append(time.monotonic())
            emit(f"RUNNER-CONTROL heartbeat run={RUN} "
                 f"elapsed_s={int(time.monotonic() - start)} "
                 f"latency_ms={poll_latency_ms[0]}")
            stop_beat.wait(max(heartbeat_s, 0.1))
    beat = threading.Thread(target=heartbeat, daemon=True)
    beat.start()
    try:
        while time.monotonic() - start < duration_s:
            if tunnel_proc is not None and not tunnel_dead_named and \
                    tunnel_proc.poll() is not None:
                tunnel_dead_named = True
                emit(f"REJECT tunnel-died run={RUN} "
                     f"rc={tunnel_proc.returncode} "
                     f"fallback=signed-comment")
                _tunnel_teardown(tunnel_state, None)
                tunnel_state = None
            poll_t0 = time.monotonic()
            try:
                comments = control_comments(
                    repo, issue, gh_token, poll_state)
            except RuntimeError as e:
                emit(f"REJECT runner-control-poll-failed run={RUN} "
                     f"detail={e}")
                if control_silence_verdict(
                        last_poll_ok, time.monotonic(),
                        CONTROL_SILENCE_BOUND_S):
                    emit(f"REJECT runner-control-silence run={RUN} "
                         f"bound_s={CONTROL_SILENCE_BOUND_S}")
                    if async_push is not None:
                        async_push.flush()
                    return 1
                time.sleep(poll_s)
                continue
            poll_latency_ms[0] = int(
                (time.monotonic() - poll_t0) * 1000)
            last_poll_ok = time.monotonic()
            for c in sorted(comments, key=lambda c: c["id"]):
                if c["id"] <= last_id:
                    continue
                last_id = c["id"]
                body = c.get("body") or ""
                if body.startswith("RUNNER-CONTROL-RESULT"):
                    continue
                try:
                    parsed = control_parse(
                        body, secret, RUN, seen, seen_lock)
                except RuntimeError as e:
                    emit(f"{e} comment={c['id']} run={RUN}")
                    continue
                if parsed is None:
                    continue
                nonce, command = parsed
                emit(f"RUNNER-CONTROL exec nonce={nonce} run={RUN} "
                     f"cmd={command!r}")
                out = []
                def emit_out(line, out=out, nonce=nonce):
                    out.append(line)
                    emit(f"RUNNER-CONTROL out nonce={nonce} run={RUN} "
                         f"{line}")
                rc = control_exec(command, emit_out)
                emit(f"RUNNER-CONTROL done nonce={nonce} rc={rc} "
                     f"run={RUN}")
                try:
                    _gh_post_comment(
                        repo, issue, gh_token,
                        f"RUNNER-CONTROL-RESULT run={RUN} nonce={nonce} "
                        f"rc={rc}\n```\n" + "\n".join(out[-50:]) + "\n```")
                except Exception as e:
                    emit(f"REJECT runner-control-reply-failed run={RUN} "
                         f"detail={e}")
            time.sleep(poll_s)
    finally:
        stop_beat.set(); beat.join(timeout=5)
        _tunnel_teardown(tunnel_state, tunnel_proc)
    verdict = control_heartbeat_verdict(
        [bt - start for bt in beat_times],
        max(heartbeat_s, 0.1) + 5,
        end_s=time.monotonic() - start)
    if verdict:
        emit(f"REJECT {verdict} run={RUN} beats={len(beat_times)}")
        if async_push is not None:
            async_push.flush()
        return 1
    emit(f"RUNNER-CONTROL end run={RUN} "
         f"commands={len(seen)} duration_s={duration_s}")
    if async_push is not None and not async_push.flush():
        push_failures[0] += len(async_push.failures) or 1
    if push_failures[0]:
        print(f"REJECT runner-control-push-failed run={RUN} "
              f"failures={push_failures[0]}", flush=True)
        return 1
    return 0


# --- REQ-064 (#497) tunnel WebSocket transport+auth ----------------------
# Primary route: cloudflared quick-tunnel on the runner (full egress;
# the controller VM only dials WSS to a named :443 host through its
# HTTPS proxy, proven 2026-12-30) carrying a stdlib RFC6455 text-frame
# channel. The tunnel URL is a locator, not a credential: the first
# frame must HMAC-authenticate with RUNNER_CONTROL_SECRET, every
# command frame is the existing signed control_parse payload, one
# connection at a time, ping every TUNNEL_PING_S (Cloudflare edge
# idle-closes ~100s). Tunnel failure/death names its verdict and the
# REQ-063 signed-comment channel keeps running as fallback.
TUNNEL_PING_S = 20
TUNNEL_MAX_FRAME = 1 << 20
TUNNEL_LATENCY_BOUND_MS = 1000
_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_TUNNEL_AUTH_RE = re.compile(
    r"^RUNNER-CONTROL-AUTH run=(\S+) nonce=(\S+)"
    r"(?: role=(controller|owner))? sig=([0-9a-f]{64})$")
_TUNNEL_URL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")

def ws_accept_key(key):
    return base64.b64encode(hashlib.sha1(
        (key + _WS_GUID).encode()).digest()).decode()

def ws_encode_frame(payload, opcode=1, mask_key=None):
    if isinstance(payload, str):
        payload = payload.encode()
    head = bytes([0x80 | opcode])
    mask_bit = 0x80 if mask_key else 0
    n = len(payload)
    if n < 126:
        head += bytes([mask_bit | n])
    elif n < 65536:
        head += bytes([mask_bit | 126]) + n.to_bytes(2, "big")
    else:
        head += bytes([mask_bit | 127]) + n.to_bytes(8, "big")
    if mask_key:
        masked = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))
        return head + mask_key + masked
    return head + payload

def _ws_recv_exact(conn, n):
    buf = b""
    while len(buf) < n:
        chunk = conn.recv(n - len(buf))
        if not chunk:
            raise RuntimeError("REJECT tunnel-ws-truncated")
        buf += chunk
    return buf

def ws_recv_frame(conn, expect_masked):
    """One RFC6455 frame (opcode, payload); text/ping/pong/close only,
    no fragmentation, bounded size, masking per direction, every
    violation rejected by name."""
    h = _ws_recv_exact(conn, 2)
    fin, rsv, opcode = h[0] & 0x80, h[0] & 0x70, h[0] & 0x0F
    masked, n = h[1] & 0x80, h[1] & 0x7F
    if not fin:
        raise RuntimeError("REJECT tunnel-ws-fragmented")
    if rsv:
        raise RuntimeError("REJECT tunnel-ws-rsv-set")
    if opcode == 2:
        raise RuntimeError("REJECT tunnel-ws-binary-unsupported")
    if opcode not in (1, 8, 9, 10):
        raise RuntimeError(f"REJECT tunnel-ws-opcode-invalid opcode={opcode}")
    if expect_masked and not masked:
        raise RuntimeError("REJECT tunnel-ws-unmasked-client-frame")
    if masked and not expect_masked:
        raise RuntimeError("REJECT tunnel-ws-masked-server-frame")
    if n == 126:
        n = int.from_bytes(_ws_recv_exact(conn, 2), "big")
    elif n == 127:
        n = int.from_bytes(_ws_recv_exact(conn, 8), "big")
    if n > TUNNEL_MAX_FRAME:
        raise RuntimeError(f"REJECT tunnel-ws-frame-oversize bytes={n}")
    mask = _ws_recv_exact(conn, 4) if masked else None
    payload = _ws_recv_exact(conn, n) if n else b""
    if mask:
        payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    return opcode, payload

def control_credential(bootstrap, run):
    """Fresh per-attempt credential derived from the bootstrap and
    run id: distinct per attempt, value never transmitted/logged,
    both sides derive it independently (#496)."""
    return hmac.new(bootstrap.encode(),
                    f"runner-control-credential\n{run}".encode(),
                    hashlib.sha256).hexdigest()

def tunnel_auth_frame(secret, run, nonce, role="controller"):
    if role == "owner":
        sig = challenge_sign(secret, "auth-owner", run, nonce)
        return (f"RUNNER-CONTROL-AUTH run={run} nonce={nonce} "
                f"role=owner sig={sig}")
    return (f"RUNNER-CONTROL-AUTH run={run} nonce={nonce} "
            f"sig={control_sign(secret, run, nonce, 'auth')}")

def tunnel_auth_parse_role(frame, secret, run, seen, seen_lock=None,
                           challenge_secret=None):
    """(nonce, role) for a valid HMAC handshake; role=owner verifies
    against the challenge credential only, controller against the
    command credential (#525). Nonce consumed only by valid frame."""
    m = _TUNNEL_AUTH_RE.match(frame.strip())
    if not m:
        raise RuntimeError("REJECT tunnel-auth-malformed")
    crun, nonce, role, sig = m.groups()
    role = role or "controller"
    if crun != run:
        raise RuntimeError(f"REJECT tunnel-auth-wrong-run run={crun}")
    if nonce in seen:
        raise RuntimeError(f"REJECT tunnel-auth-replay nonce={nonce}")
    want = challenge_sign(challenge_secret or "", "auth-owner", run,
                          nonce) if role == "owner" else control_sign(
                              secret, run, nonce, "auth")
    if not hmac.compare_digest(sig, want):
        raise RuntimeError(f"REJECT tunnel-unauthenticated nonce={nonce}")
    with seen_lock or contextlib.nullcontext():
        if nonce in seen:
            raise RuntimeError(
                f"REJECT tunnel-auth-replay nonce={nonce}")
        seen.add(nonce)
    return nonce, role

def tunnel_auth_parse(frame, secret, run, seen, seen_lock=None,
                      challenge_secret=None):
    return tunnel_auth_parse_role(frame, secret, run, seen, seen_lock,
                                  challenge_secret)[0]

def tunnel_latency_stats(samples_ms):
    ordered = sorted(samples_ms)
    mid = len(ordered) // 2
    median = ordered[mid] if len(ordered) % 2 else \
        (ordered[mid - 1] + ordered[mid]) / 2
    return median, ordered[-1]

def tunnel_latency_verdict(samples_ms, bound_ms=TUNNEL_LATENCY_BOUND_MS):
    if not samples_ms:
        return "tunnel-latency-no-samples"
    if tunnel_latency_stats(samples_ms)[1] > bound_ms:
        return "tunnel-latency-bound-exceeded"
    return None

def tunnel_publish_url(emit, url, run):
    # URL is a locator published to the Grafana stream Moos reads
    # realtime; the HMAC secret never appears in any emitted line.
    emit(f"RUNNER-CONTROL tunnel-url run={run} url={url} "
         f"ping_s={TUNNEL_PING_S}")

def tunnel_listen():
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(5)
    listener.settimeout(0.5)
    return listener

def _ws_read_headers(conn, after_first_byte_timeout=None):
    data, deadline = b"", None
    while b"\r\n\r\n" not in data:
        if deadline is not None:
            # total headers budget, not inactivity: a byte trickle
            # cannot retain the handler past the auth timeout
            conn.settimeout(max(0.01, deadline - time.monotonic()))
        # byte-wise: a coalesced first frame (auth-ok / named reject)
        # must never be swallowed past the header terminator
        chunk = conn.recv(1)
        if not chunk and not data \
                and after_first_byte_timeout is not None:
            # #519: a pre-opened pooled tunnel socket retired before
            # any request byte is not an error, never Grafana churn
            raise RuntimeError("REJECT tunnel-idle-closed")
        if not chunk or len(data) > 16384:
            raise RuntimeError("REJECT tunnel-ws-handshake-invalid")
        if not data and after_first_byte_timeout is not None:
            # #519: idle pooled wait ends at the first byte; the
            # headers deadline starts there, auth frame inactivity
            # is bounded by the same timeout on the socket
            deadline = time.monotonic() + after_first_byte_timeout
            conn.settimeout(after_first_byte_timeout)
        data += chunk
    return data.split(b"\r\n\r\n", 1)[0].decode("latin1")

def _ws_handshake_server(conn, auth_timeout_s=None):
    head = _ws_read_headers(conn, auth_timeout_s)
    lines = head.split("\r\n")
    headers = {}
    for line in lines[1:]:
        if ":" not in line:
            raise RuntimeError("REJECT tunnel-ws-handshake-invalid")
        k, v = line.split(":", 1)
        headers[k.strip().lower()] = v.strip()
    key = headers.get("sec-websocket-key", "")
    if (not lines[0].startswith("GET ")
            or headers.get("upgrade", "").lower() != "websocket"
            or not key
            or headers.get("sec-websocket-version") != "13"):
        raise RuntimeError("REJECT tunnel-ws-handshake-invalid")
    conn.sendall(("HTTP/1.1 101 Switching Protocols\r\n"
                  "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                  f"Sec-WebSocket-Accept: {ws_accept_key(key)}\r\n"
                  "\r\n").encode())

def _tunnel_send(state, conn, body):
    with state["send_locks"].setdefault(conn, threading.Lock()):
        conn.sendall(ws_encode_frame(body))
    return True

def tunnel_send_owner(state, body):
    conn = state.get("owner_conn") if state else None
    if conn is None:
        return False
    return _tunnel_send(state, conn, body)

def _tunnel_handle(conn, state):
    emit, claimed_role = state["emit"], None
    state["conns"].add(conn)
    try:
        conn.settimeout(state["handshake_idle_s"])
        _ws_handshake_server(conn, state["auth_timeout_s"])
        try:
            opcode, payload = ws_recv_frame(conn, expect_masked=True)
            if opcode != 1:
                raise RuntimeError("REJECT tunnel-auth-malformed")
            _nonce, role = tunnel_auth_parse_role(
                payload.decode("utf-8", "replace"), state["secret"],
                state["run"], state["seen"], state["seen_lock"],
                challenge_secret=state.get("challenge_secret"))
        except (RuntimeError, OSError) as e:
            detail = str(e) if isinstance(e, RuntimeError) else \
                "REJECT tunnel-auth-timeout"
            with state["lock"]:
                state["fails"] += 1
                if state["fails"] >= 3:
                    state["lockout_until"] = time.monotonic() + 5
                    state["fails"] = 0
            emit(f"{detail} run={state['run']}")
            conn.sendall(ws_encode_frame(detail))
            return
        with state["lock"]:
            busy = role in state["active_roles"]
            locked = time.monotonic() < state["lockout_until"]
            if not busy and not locked:
                state["active_roles"].add(role)
                claimed_role = role
                if role == "owner":
                    state["owner_conn"] = conn
        if busy or locked:
            name = "tunnel-connection-busy" if busy else \
                "tunnel-auth-lockout"
            emit(f"REJECT {name} run={state['run']} role={role}")
            conn.sendall(ws_encode_frame(f"REJECT {name}"))
            return
        emit(f"RUNNER-CONTROL tunnel-auth-ok run={state['run']} role={role}")
        _tunnel_send(state, conn,
                     f"RUNNER-CONTROL tunnel-auth-ok run={state['run']}")
        conn.settimeout(state["ping_s"])
        while not state["stop"].is_set():
            try:
                opcode, payload = ws_recv_frame(conn, expect_masked=True)
            except socket.timeout:
                conn.sendall(ws_encode_frame(b"", opcode=9))
                continue
            if opcode == 8:
                break
            if opcode == 9:
                conn.sendall(ws_encode_frame(payload, opcode=10))
                continue
            if opcode == 10:
                continue
            text = payload.decode("utf-8", "replace")
            if role == "owner":
                if text.startswith("RUNNER-CONTROL"):
                    emit(f"REJECT tunnel-role-forbidden run={state['run']} role=owner")
                    _tunnel_send(state, conn, "REJECT tunnel-role-forbidden")
                    continue
                if state.get("on_owner_frame") is not None:
                    state["on_owner_frame"](
                        text, lambda body, c=conn: _tunnel_send(
                            state, c, body))
                continue
            if text.startswith("LOG-AGENT-"):
                emit(f"REJECT tunnel-role-forbidden run={state['run']} role=controller")
                _tunnel_send(state, conn, "REJECT tunnel-role-forbidden")
                continue
            try:
                parsed = control_parse(
                    text, state["secret"], state["run"],
                    state["seen"], state["seen_lock"])
            except RuntimeError as e:
                detail = str(e)
                emit(f"{detail} run={state['run']}")
                _tunnel_send(state, conn, detail)
                continue
            if parsed is None:
                emit(f"REJECT tunnel-command-malformed run={state['run']}")
                _tunnel_send(state, conn,
                             "REJECT tunnel-command-malformed")
                continue
            nonce, command = parsed
            ack_t0 = time.monotonic()
            # ack first: Grafana emit (async) never delays it (#525)
            _tunnel_send(state, conn,
                         f"RUNNER-CONTROL tunnel-ack nonce={nonce} "
                         f"run={state['run']}")
            emit(f"RUNNER-CONTROL exec nonce={nonce} "
                 f"run={state['run']} cmd={command!r}")
            emit(f"RUNNER-CONTROL tunnel-latency run={state['run']} "
                 f"nonce={nonce} latency_ms="
                 f"{int((time.monotonic() - ack_t0) * 1000)}")
            def emit_out(line, nonce=nonce):
                emit(f"RUNNER-CONTROL out nonce={nonce} "
                     f"run={state['run']} {line}")
                _tunnel_send(state, conn,
                             f"RUNNER-CONTROL out nonce={nonce} "
                             f"run={state['run']} {line}")
            rc = control_exec(command, emit_out,
                              registry=state["exec_procs"])
            emit(f"RUNNER-CONTROL done nonce={nonce} rc={rc} "
                 f"run={state['run']}")
            _tunnel_send(state, conn,
                         f"RUNNER-CONTROL done nonce={nonce} rc={rc} "
                         f"run={state['run']}")
    except (OSError, RuntimeError) as e:
        if str(e) != "REJECT tunnel-idle-closed":
            emit(f"REJECT tunnel-connection-failed run={state['run']} "
                 f"detail={e}")
    finally:
        state["conns"].discard(conn)
        if claimed_role:
            with state["lock"]:
                state["active_roles"].discard(claimed_role)
                if claimed_role == "owner" and \
                        state.get("owner_conn") is conn:
                    state["owner_conn"] = None
            if claimed_role == "owner" and \
                    state.get("on_owner_disconnect") is not None:
                state["on_owner_disconnect"]()
        with contextlib.suppress(OSError):
            conn.shutdown(socket.SHUT_WR)
            conn.settimeout(0.2)
            while conn.recv(4096):
                pass
        conn.close()

def tunnel_server_start(listener, secret, run, emit, ping_s=TUNNEL_PING_S,
                        auth_timeout_s=5, seen=None, seen_lock=None,
                        handshake_idle_s=120, challenge_secret=None,
                        on_owner_frame=None, on_owner_disconnect=None):
    state = {"listener": listener, "secret": secret, "run": run,
             "emit": emit, "ping_s": ping_s,
             "auth_timeout_s": auth_timeout_s,
             "handshake_idle_s": handshake_idle_s,
             "seen": seen if seen is not None else set(),
             "seen_lock": seen_lock or threading.Lock(),
             "conns": set(), "exec_procs": set(), "send_locks": {},
             "active_roles": set(), "owner_conn": None,
             "challenge_secret": challenge_secret,
             "on_owner_frame": on_owner_frame,
             "on_owner_disconnect": on_owner_disconnect,
             "fails": 0, "lockout_until": 0.0,
             "stop": threading.Event(), "lock": threading.Lock()}
    def accept_loop():
        while not state["stop"].is_set():
            try:
                conn, _ = listener.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=_tunnel_handle, args=(conn, state),
                             daemon=True).start()
    state["thread"] = threading.Thread(target=accept_loop, daemon=True)
    state["thread"].start()
    return state

def tunnel_server_stop(state):
    state["stop"].set()
    state["listener"].close()
    for proc in list(state["exec_procs"]):
        with contextlib.suppress(OSError):
            proc.kill()
    for conn in list(state["conns"]):
        with contextlib.suppress(OSError):
            conn.shutdown(socket.SHUT_RDWR)
        with contextlib.suppress(OSError):
            conn.close()
    state["thread"].join(timeout=2)

def tunnel_start_cloudflared(port, bin_path=None, timeout_s=30):
    """Spawn cloudflared quick tunnel to the local control port and
    return (proc, https URL); missing/exited/timeout reject by name."""
    cmd = bin_path if isinstance(bin_path, list) else [
        bin_path or os.environ.get("CLOUDFLARED_BIN", "cloudflared")]
    try:
        proc = subprocess.Popen(
            cmd + ["tunnel", "--no-autoupdate", "--url",
                   f"http://127.0.0.1:{port}"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    except OSError as e:
        raise RuntimeError(f"REJECT tunnel-cloudflared-missing detail={e}")
    os.set_blocking(proc.stdout.fileno(), False)
    deadline, buf = time.monotonic() + timeout_s, ""
    while time.monotonic() < deadline:
        ready, _, _ = select.select([proc.stdout], [], [], 0.2)
        if ready:
            chunk = os.read(proc.stdout.fileno(), 65536).decode(
                "utf-8", "replace")
            buf += chunk
            m = _TUNNEL_URL_RE.search(buf)
            if m:
                return proc, m.group(0)
        if proc.poll() is not None:
            raise RuntimeError(
                f"REJECT tunnel-cloudflared-exited rc={proc.returncode}")
    proc.kill(); proc.wait()
    raise RuntimeError("REJECT tunnel-url-timeout")

_LHR_URL_RE = re.compile(r"https://[a-z0-9-]+\.lhr\.life")
_SERVEO_URL_RE = re.compile(
    r"Forwarding HTTP traffic from (https://[a-z0-9-]+\.serveo\.net)")
_PINGGY_URL_RE = re.compile(r"https://[a-z0-9.-]+\.(?:free\.pinggy\.net|run\.pinggy-free\.link|pinggy\.link)")
_LOCA_URL_RE = re.compile(r"https://[a-z0-9-]+\.loca\.lt")

def _tunnel_start_ssh(port, bin_path, timeout_s, extra, url_re):
    cmd = bin_path if isinstance(bin_path, list) else [
        bin_path or os.environ.get("SSH_BIN", "ssh")]
    try:
        proc = subprocess.Popen(
            cmd + ["-tt", "-o", "StrictHostKeyChecking=no",
                   "-o", "UserKnownHostsFile=/dev/null",
                   "-o", "ServerAliveInterval=30",
                   "-o", "ExitOnForwardFailure=yes"] + extra(port),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True)
    except OSError as e:
        raise RuntimeError(f"REJECT tunnel-ssh-missing detail={e}")
    os.set_blocking(proc.stdout.fileno(), False)
    deadline, buf = time.monotonic() + timeout_s, ""
    while time.monotonic() < deadline:
        ready, _, _ = select.select([proc.stdout], [], [], 0.2)
        if ready:
            chunk = os.read(proc.stdout.fileno(), 65536).decode(
                "utf-8", "replace")
            buf += chunk
            m = url_re.search(buf)
            if m:
                return proc, m.group(m.lastindex or 0)
        if proc.poll() is not None:
            tail = " ".join(buf.split())[-160:]
            raise RuntimeError(
                f"REJECT tunnel-ssh-exited rc={proc.returncode} "
                f"tail={tail}")
    proc.kill(); proc.wait()
    raise RuntimeError("REJECT tunnel-url-timeout")

def tunnel_start_localhost_run(port, bin_path=None, timeout_s=30):
    """Spawn localhost.run SSH reverse tunnel (#509: VM egress
    stalls TLS to *.trycloudflare.com, *.lhr.life passes) and
    return (proc, https URL); missing/exited/timeout reject."""
    return _tunnel_start_ssh(
        port, bin_path, timeout_s,
        lambda p: ["-p", "443", "-R", f"80:localhost:{p}",
                   "nokey@ssh.localhost.run"], _LHR_URL_RE)

def tunnel_start_serveo(port, bin_path=None, timeout_s=30):
    """Serveo SSH reverse tunnel (#509 second provider: ssh to
    localhost.run exits rc=255 from the runner, *.serveo.net TLS
    passes VM egress); same reject names."""
    sub = re.sub(r"[^a-z0-9-]", "-", RUN.lower())[:48].strip("-")
    return _tunnel_start_ssh(
        port, bin_path, timeout_s,
        lambda p: ["-R", f"{sub}:80:localhost:{p}", "serveo.net"],
        _SERVEO_URL_RE)

def tunnel_label(attempt, run):
    """REQ-066 (#533): deterministic per-attempt DNS label under
    *.t.moos.sherbeeny.com from attempt+run, DNS-safe, <=63 chars;
    unique per run so parallel attempts never collide on the relay."""
    label = re.sub(r"[^a-z0-9]+", "-",
                   f"{attempt}-{run}".lower()).strip("-")[:63].strip("-")
    return label or "attempt"

def _sish_identity_args():
    """REQ-066 (#533): relay requires key auth (never a public relay);
    the SISH_SSH_PRIVATE_KEY repo secret becomes a 0600 identity file,
    its value never in argv or a log line. No secret -> no identity,
    the relay rejects and the chain falls back by verdict."""
    key = os.environ.get("SISH_SSH_PRIVATE_KEY", "")
    if not key.strip():
        return []
    path = f"/tmp/sish-client-{os.getpid()}.key"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(key if key.endswith("\n") else key + "\n")
    os.chmod(path, 0o600)
    return ["-i", path, "-o", "IdentitiesOnly=yes"]

def tunnel_start_sish(port, bin_path=None, timeout_s=30, label=None):
    """REQ-066 (#533) primary: own sish relay, fixed host
    https://<label>.t.moos.sherbeeny.com auto-created per attempt
    label; same named rejects as the other ssh starters."""
    label = label or tunnel_label(CONFIG["attempt"], RUN)
    url_re = re.compile(
        r"https://" + re.escape(label) + r"\.t\.moos\.sherbeeny\.com")
    identity = _sish_identity_args()
    return _tunnel_start_ssh(
        port, bin_path, timeout_s,
        lambda p: identity + ["-p", "2222", "-R",
                              f"{label}:80:localhost:{p}",
                              "t.moos.sherbeeny.com"], url_re)

def tunnel_start_pinggy(port, bin_path=None, timeout_s=30):
    """Pinggy SSH reverse tunnel (#521 primary: loca.lt WS upgrade
    never reaches the runner, live run 52748285120); same rejects."""
    return _tunnel_start_ssh(
        port, bin_path, timeout_s,
        lambda p: ["-p", "443", "-R", f"0:localhost:{p}",
                   "free.pinggy.io"], _PINGGY_URL_RE)

def tunnel_start_localtunnel(port, bin_path=None, timeout_s=60):
    """Localtunnel (#521 fourth: loca.lt WS upgrade never reaches
    the runner, live run 52748285120); same rejects."""
    cmd = bin_path if isinstance(bin_path, list) else [
        bin_path or os.environ.get("LOCALTUNNEL_BIN", "npx"),
        "-y", "localtunnel@2.0.2", "--port", str(port)]
    try:
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True)
    except OSError as e:
        raise RuntimeError(f"REJECT tunnel-localtunnel-missing detail={e}")
    os.set_blocking(proc.stdout.fileno(), False)
    deadline, buf = time.monotonic() + timeout_s, ""
    while time.monotonic() < deadline:
        ready, _, _ = select.select([proc.stdout], [], [], 0.2)
        if ready:
            buf += os.read(proc.stdout.fileno(), 65536).decode(
                "utf-8", "replace")
            m = _LOCA_URL_RE.search(buf)
            if m:
                return proc, m.group(0)
        if proc.poll() is not None:
            tail = " ".join(buf.split())[-160:]
            raise RuntimeError(
                f"REJECT tunnel-localtunnel-exited rc={proc.returncode} "
                f"tail={tail}")
    proc.kill(); proc.wait()
    raise RuntimeError("REJECT tunnel-url-timeout")

def tunnel_start(port, bin_path=None, timeout_s=30, emit=None,
                 label=None):
    """REQ-066 (#533): sish primary on the fixed
    *.t.moos.sherbeeny.com relay, pinggy next; both failing rejects
    tunnel-unavailable-providers with reasons in chain order and the
    caller engages the signed-comment fallback by verdict (last),
    never a fake endpoint. bin_path kept for caller compatibility."""
    reasons = []
    for name, starter in (("sish", tunnel_start_sish),
                          ("pinggy", tunnel_start_pinggy)):
        try:
            if name == "sish":
                return starter(port, timeout_s=timeout_s, label=label)
            return starter(port, timeout_s=timeout_s)
        except RuntimeError as e:
            reasons.append(f"{name}={e}")
            if emit is not None:
                emit(f"REJECT tunnel-{name}-unavailable run={RUN} "
                     f"detail={e} fallback=next-provider")
    raise RuntimeError(
        "REJECT tunnel-unavailable-providers " + " ".join(reasons))

def _tunnel_teardown(state, proc):
    if proc is not None and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill(); proc.wait()
    if state is not None:
        tunnel_server_stop(state)

def _tunnel_tls_context():
    # #519: loca.lt TLS stalls a ClientHello with no ALPN (live run
    # 52732942975: python handshake timed out 6/6, curl with ALPN
    # 0.42s); offer http/1.1 exactly, the WS upgrade is HTTP/1.1
    ctx = ssl.create_default_context()
    ctx.set_alpn_protocols(["http/1.1"])
    return ctx

def tunnel_client_connect(url, secret, run, nonce, timeout_s=10, role="controller"):
    """VM-side stdlib WSS client: proxy CONNECT (when the egress proxy
    env is set) -> TLS -> RFC6455 upgrade -> HMAC auth frame. Returns
    the authenticated socket; every failure rejects by name."""
    parsed = urllib.parse.urlparse(url)
    secure = parsed.scheme in ("https", "wss")
    host, port = parsed.hostname, parsed.port or (443 if secure else 80)
    path = parsed.path or "/"
    proxy = urllib.parse.urlparse(
        os.environ.get("https_proxy" if secure else "http_proxy", "")
        or os.environ.get("HTTPS_PROXY" if secure else "HTTP_PROXY", ""))
    no_proxy = [h.strip() for h in
                os.environ.get("no_proxy", "").split(",")]
    if proxy.hostname and host not in no_proxy:
        conn = socket.create_connection(
            (proxy.hostname, proxy.port or 8080), timeout=timeout_s)
        auth = ""
        if proxy.username:
            cred = base64.b64encode(
                f"{proxy.username}:{proxy.password or ''}".encode()
            ).decode()
            auth = f"Proxy-Authorization: Basic {cred}\r\n"
        conn.sendall(f"CONNECT {host}:{port} HTTP/1.1\r\n"
                     f"Host: {host}:{port}\r\n{auth}\r\n".encode())
        if " 200" not in _ws_read_headers(conn).split("\r\n", 1)[0]:
            conn.close()
            raise RuntimeError("REJECT tunnel-proxy-connect-failed")
    else:
        conn = socket.create_connection((host, port), timeout=timeout_s)
    if secure:
        conn = _tunnel_tls_context().wrap_socket(
            conn, server_hostname=host)
    conn.settimeout(timeout_s)
    key = base64.b64encode(os.urandom(16)).decode()
    conn.sendall((f"GET {path} HTTP/1.1\r\nHost: {host}\r\n"
                  "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                  f"Sec-WebSocket-Key: {key}\r\n"
                  "Sec-WebSocket-Version: 13\r\n"
                  # reminder/screening pages must never intercept
                  "bypass-tunnel-reminder: true\r\nX-Pinggy-No-Screen: true\r\n\r\n").encode())
    head = _ws_read_headers(conn)
    if " 101" not in head.split("\r\n", 1)[0] or \
            ws_accept_key(key) not in head:
        conn.close()
        raise RuntimeError("REJECT tunnel-ws-handshake-invalid")
    conn.sendall(ws_encode_frame(tunnel_auth_frame(secret, run, nonce, role=role),
                                 mask_key=os.urandom(4)))
    while True:
        opcode, payload = ws_recv_frame(conn, expect_masked=False)
        if opcode == 9:
            conn.sendall(ws_encode_frame(payload, opcode=10,
                                         mask_key=os.urandom(4)))
            continue
        text = payload.decode()
        if text.startswith("REJECT"):
            conn.close()
            raise RuntimeError(text)
        if "tunnel-auth-ok" not in text:
            conn.close()
            raise RuntimeError("REJECT tunnel-auth-malformed")
        # connect timeout ends at auth: a quiet long command
        # (control_exec bound 300s) must not fail at 10s
        conn.settimeout(320)
        return conn

def tunnel_client_command(conn, secret, run, nonce, command):
    """Send one signed command frame; return (output lines, rc,
    ack latency ms). Named rejects raise; ping answered with pong."""
    sig = control_sign(secret, run, nonce, command)
    body = (f"RUNNER-CONTROL run={run} nonce={nonce} sig={sig}\n"
            f"```\n{command}\n```")
    start = time.monotonic()
    conn.sendall(ws_encode_frame(body, mask_key=os.urandom(4)))
    lines, latency = [], None
    while True:
        opcode, payload = ws_recv_frame(conn, expect_masked=False)
        if opcode == 9:
            conn.sendall(ws_encode_frame(payload, opcode=10,
                                         mask_key=os.urandom(4)))
            continue
        if opcode == 8:
            raise RuntimeError("REJECT tunnel-connection-closed")
        text = payload.decode()
        if f"tunnel-ack nonce={nonce}" in text:
            latency = (time.monotonic() - start) * 1000
        elif text.startswith("REJECT"):
            raise RuntimeError(text)
        elif text.startswith(f"RUNNER-CONTROL out nonce={nonce} "):
            rest = text.split(" ", 3)[3]
            lines.append(rest.split(" ", 1)[1]
                         if rest.startswith("run=") else rest)
        elif text.startswith(f"RUNNER-CONTROL done nonce={nonce} "):
            rc = int(re.search(r"rc=(-?\d+)", text).group(1))
            return lines, rc, latency



# --- REQ-065 (#524-#530) challenge channel ------------------------------
# Owner answers random last-5 challenges over the REQ-064 control
# channel: pinggy tunnel primary (role=owner connection), signed-
# comment fallback, domain-separated HMAC with a credential separate
# from command auth (owner can never command), answers mirrored to
# the Grafana audit stream by the runner. Audit-branch answer
# transport deprecated; deletion only after live proof (#530).
CHALLENGE_VERDICTS = ("challenge-channel-not-ready",
    "challenge-send-failed", "challenge-answer-unreadable",
    "challenge-refused", "challenge-route-fallback",
    "challenge-answer-duplicate", "challenge-answer-stranger",
    "challenge-answer-late", "challenge-owner-absent",
    "challenge-unauthenticated",
    "challenge-wrong-run", "challenge-malformed",
    "challenge-expected-leak", "tunnel-role-forbidden")
CHALLENGE_ISSUE = 489

def challenge_sign(secret, purpose, run, *parts):
    return hmac.new(secret.encode(),
                    "\n".join([purpose, run, *parts]).encode(),
                    hashlib.sha256).hexdigest()

def challenge_frame(secret, run, nonce, cycle, ts, sources):
    # source names may contain spaces: JSON+b64 token, signed as-is
    csv = base64.urlsafe_b64encode(
        json.dumps(list(sources)).encode()).decode()
    sig = challenge_sign(secret, "challenge", run, nonce, str(cycle),
                         str(ts), csv)
    return (f"LOG-AGENT-CHALLENGE run={run} nonce={nonce} cycle={cycle} "
            f"challenge_ts={ts} sources={csv} sig={sig}")

_CHALLENGE_RE = re.compile(
    r"^LOG-AGENT-CHALLENGE run=(\S+) nonce=(\S+) cycle=(\d+) "
    r"challenge_ts=(\d+) sources=(\S+) sig=([0-9a-f]{64})$")
_ANSWER_RE = re.compile(
    r"^LOG-AGENT-ANSWER run=(\S+) nonce=(\S+) route=(\S+) "
    r"sig=([0-9a-f]{64}) lines=(.*)$", re.S)
_REFUSAL_RE = re.compile(
    r"^LOG-AGENT-REFUSAL run=(\S+) nonce=(\S+) reason=(\S+) "
    r"sig=([0-9a-f]{64})$")
_READY_RE = re.compile(
    r"^LOG-AGENT-READY run=(\S+) role=owner sig=([0-9a-f]{64})$")
_PART_RE = re.compile(
    r"^LOG-AGENT-ANSWER-PART run=(\S+) nonce=(\S+) part=(\d+)/(\d+) "
    r"sig=([0-9a-f]{64}) chunk=(\S+)$", re.S)

def challenge_parse(body, secret, run):
    """Challenge frame fields; expected lines/hash in a frame is the
    named challenge-expected-leak reject (invariant: owner answers
    from its own read, never runner-supplied lines)."""
    if "lines=" in body or "expected" in body:
        raise RuntimeError("REJECT challenge-expected-leak")
    m = _CHALLENGE_RE.match(body.strip())
    if not m:
        raise RuntimeError("REJECT challenge-malformed")
    crun, nonce, cycle, ts, csv, sig = m.groups()
    if crun != run:
        raise RuntimeError(f"REJECT challenge-wrong-run run={crun}")
    if not hmac.compare_digest(sig, challenge_sign(
            secret, "challenge", run, nonce, cycle, ts, csv)):
        raise RuntimeError(f"REJECT challenge-unauthenticated nonce={nonce}")
    try:
        sources = json.loads(base64.urlsafe_b64decode(csv))
    except Exception:
        raise RuntimeError("REJECT challenge-malformed")
    if not isinstance(sources, list) or not sources or \
            not all(isinstance(x, str) and x for x in sources):
        raise RuntimeError("REJECT challenge-malformed")
    return {"run": crun, "nonce": nonce, "cycle": int(cycle),
            "challenge_ts": int(ts), "sources": sources}

def answer_frame(secret, run, nonce, route, lines):
    payload = json.dumps(lines)
    sig = challenge_sign(secret, "answer", run, nonce, payload)
    return (f"LOG-AGENT-ANSWER run={run} nonce={nonce} route={route} "
            f"sig={sig} lines={payload}")

def answer_parse(body, secret, run):
    m = _ANSWER_RE.match(body.strip())
    if not m:
        raise RuntimeError("REJECT challenge-answer-malformed")
    crun, nonce, route, sig, payload = m.groups()
    if crun != run:
        raise RuntimeError(f"REJECT challenge-wrong-run run={crun}")
    if not hmac.compare_digest(sig, challenge_sign(
            secret, "answer", run, nonce, payload)):
        raise RuntimeError(
            f"REJECT challenge-answer-unauthenticated nonce={nonce}")
    try:
        lines = json.loads(payload)
    except ValueError:
        raise RuntimeError("REJECT challenge-answer-unreadable")
    if not isinstance(lines, (list, dict)):
        raise RuntimeError("REJECT challenge-answer-unreadable")
    return {"run": crun, "nonce": nonce, "route": route, "lines": lines}

def refusal_frame(secret, run, nonce, reason):
    sig = challenge_sign(secret, "refusal", run, nonce, reason)
    return (f"LOG-AGENT-REFUSAL run={run} nonce={nonce} "
            f"reason={reason} sig={sig}")

def refusal_parse(body, secret, run):
    m = _REFUSAL_RE.match(body.strip())
    if not m:
        raise RuntimeError("REJECT challenge-refusal-malformed")
    crun, nonce, reason, sig = m.groups()
    if crun != run or not hmac.compare_digest(sig, challenge_sign(
            secret, "refusal", run, nonce, reason)):
        raise RuntimeError(
            f"REJECT challenge-refusal-unauthenticated nonce={nonce}")
    return {"run": crun, "nonce": nonce, "reason": reason}

def ready_frame(secret, run):
    sig = challenge_sign(secret, "ready", run, "owner")
    return f"LOG-AGENT-READY run={run} role=owner sig={sig}"

def ready_parse(body, secret, run):
    m = _READY_RE.match(body.strip())
    if not m or m.group(1) != run or not hmac.compare_digest(
            m.group(2), challenge_sign(secret, "ready", run, "owner")):
        raise RuntimeError("REJECT challenge-ready-unauthenticated")
    return {"run": run, "role": "owner"}

def answer_comment_bodies(secret, run, nonce, lines):
    """Signed-comment answer, chunked under the GitHub comment limit;
    each part signed over its chunk (missing part is unreadable,
    never a truncated compare)."""
    body = answer_frame(secret, run, nonce, "signed-comment", lines)
    if len(body) <= 60000:
        return [body]
    payload = base64.b64encode(json.dumps(lines).encode()).decode()
    chunks = [payload[i:i + 40000] for i in range(0, len(payload), 40000)]
    out = []
    for i, chunk in enumerate(chunks, 1):
        sig = challenge_sign(secret, "answer-part", run, nonce,
                             f"{i}/{len(chunks)}", chunk)
        out.append(f"LOG-AGENT-ANSWER-PART run={run} nonce={nonce} "
                   f"part={i}/{len(chunks)} sig={sig} chunk={chunk}")
    return out

def reassemble_answer_parts(bodies, secret, run):
    if len(bodies) == 1 and bodies[0].startswith("LOG-AGENT-ANSWER "):
        return answer_parse(bodies[0], secret, run)
    parts, nonce, total = {}, None, None
    for body in bodies:
        m = _PART_RE.match(body.strip())
        if not m:
            raise RuntimeError("REJECT challenge-answer-unreadable")
        crun, pnonce, idx, ptotal, sig, chunk = m.groups()
        if crun != run or not hmac.compare_digest(sig, challenge_sign(
                secret, "answer-part", run, pnonce,
                f"{idx}/{ptotal}", chunk)):
            raise RuntimeError("REJECT challenge-answer-unreadable")
        if int(idx) in parts:
            raise RuntimeError("REJECT challenge-answer-unreadable")
        parts[int(idx)] = chunk; nonce, total = pnonce, int(ptotal)
    if total is None or sorted(parts) != list(range(1, total + 1)):
        raise RuntimeError("REJECT challenge-answer-unreadable")
    try:
        lines = json.loads(base64.b64decode(
            "".join(parts[i] for i in range(1, total + 1))))
    except (ValueError, binascii.Error):
        raise RuntimeError("REJECT challenge-answer-unreadable")
    return {"run": run, "nonce": nonce, "route": "signed-comment",
            "lines": lines}

def answer_mirror_line(nonce, lines, route, run):
    return (f"ANSWER nonce={nonce} lines={json.dumps(lines)} "
            f"route={route} seq=0 run={run} "
            f"mono={int(time.monotonic() * 1000)}")

CHALLENGE_FIXTURES = ("none", "tunnel-unavailable", "tunnel-death")

def challenge_fixture(env=None):
    """#528/#530 live fixture selector, validated by name: none
    (default), tunnel-unavailable (signed-comment only proof),
    tunnel-death (kill_tunnel mid-challenge, same-nonce fallback)."""
    env = os.environ if env is None else env
    fixture = env.get("CHALLENGE_FIXTURE") or "none"
    if fixture not in CHALLENGE_FIXTURES:
        raise RuntimeError(
            f"REJECT challenge-fixture-invalid fixture={fixture!r} "
            f"allowed={','.join(CHALLENGE_FIXTURES)}")
    return fixture

def fixture_reason(section, fixture, control="none"):
    """#528 prove gate: fixture proof exact or named reason, never
    false-green. tunnel-unavailable: every exact cycle route=
    signed-comment + fallback verdict. tunnel-death: fallback
    tunnel-died verdict + at least one signed-comment exact cycle."""
    if fixture == "none":
        return None
    if control != "none":
        return "challenge-fixture-control-incompatible"
    routes = re.findall(
        r"AUDIT cycle=\d+ [^\n]*exact=true[^\n]*route=(\S+)", section)
    if fixture == "tunnel-unavailable":
        if routes and all(r == "signed-comment" for r in routes) \
                and "challenge-route-fallback" in section \
                and "tunnel-unavailable" in section:
            return None
        return "challenge-fixture-route"
    if fixture == "tunnel-death":
        if "signed-comment" in routes \
                and "challenge-route-fallback" in section \
                and "tunnel-died" in section:
            return None
        return "challenge-fixture-route"
    return "challenge-fixture-invalid"

def deletion_criteria(checks):
    """#529/#530: audit-transport deletion blocked by name while any
    criterion is unchecked; returns the missing criterion names."""
    want = ("fallback-live", "mirror-exact", "controls-exact",
            "readiness-ok", "owner-cannot-command", "latency-honest",
            "heavy-proof")
    return [k for k in want if not (checks or {}).get(k)]

class AsyncEmit:
    """Grafana push decoupled from ack/answer paths (#525): emit()
    queues and returns; a worker thread pushes in order; flush()
    proves no loss before teardown. Before: ack 1054ms / done
    3970ms were synchronous Loki pushes, not channel latency."""
    def __init__(self, push_fn, token, source=CONTROL_SRC):
        self.push_fn, self.token, self.source = push_fn, token, source
        self.queue, self.failures = queue.Queue(), []
        self.thread = threading.Thread(target=self._work, daemon=True)
        self.thread.start()
    def _work(self):
        while True:
            line = self.queue.get()
            try:
                if line is None:
                    return
                self.push_fn(self.source, line, self.token)
            except Exception as e:
                self.failures.append(str(e))
            finally:
                self.queue.task_done()
    def __call__(self, line):
        self.queue.put(line)
    def flush(self, timeout=30):
        deadline = time.monotonic() + timeout
        while self.queue.unfinished_tasks and time.monotonic() < deadline:
            time.sleep(0.02)
        return not self.queue.unfinished_tasks and not self.failures

def owner_challenge_answer(rtoken, nonce, run, ts, wait_s=15, poll_s=1):
    """Owner-side answer from its own Grafana read: nonce must really
    be planted (poll bounded for ingestion lag), payload exact last-5
    per source at challenge_ts, stable across two reads. Returns
    (payload, None) or (None, refusal-reason)."""
    deadline = time.monotonic() + wait_s
    while True:
        payload, planted = {}, False
        for src in SOURCES:
            vals = query(src["name"], rtoken, int(ts), run)
            if src is SOURCES[0]:
                planted = any(f"CHALLENGE nonce={nonce}" in v[1]
                              for v in query(src["name"], rtoken,
                                             run=run))
            payload[src["name"]] = [v[1] for v in vals[-5:]]
        if planted:
            break
        if time.monotonic() >= deadline:
            return None, "bogus-nonce"
        time.sleep(poll_s)
    result = payload[SOURCES[0]["name"]] if len(SOURCES) == 1 else payload
    for _ in range(6):
        if payload_ok(result):
            again = expected_last5(rtoken, int(ts), run)
            if again == result:
                return result, None
            result = again
        time.sleep(0.7)
    return (result, None) if payload_ok(result) else (None, "owner-lines")

class OwnerChallengeEndpoint:
    """Owner watch process endpoint (#527): tunnel client (role=
    owner) + signed-comment poll, own threads so answering never
    gaps watching. Holds only the challenge credential."""
    def __init__(self, run, secret, rtoken, tunnel_url="", repo="",
                 issue=CHALLENGE_ISSUE, gh_token="", emit=print,
                 poll_s=1):
        self.run, self.secret, self.rtoken = run, secret, rtoken
        self.tunnel_url, self.repo, self.issue = tunnel_url, repo, issue
        self.gh_token, self.emit, self.poll_s = gh_token, emit, poll_s
        self.cache, self.stop_event = {}, threading.Event()
        self.nonce_wait_s, self.reconnects, self.threads = 15, 0, []
    def handle_challenge(self, body, route):
        parsed = challenge_parse(body, self.secret, self.run)
        nonce = parsed["nonce"]
        if nonce in self.cache:
            kind, value = self.cache[nonce]
        else:
            lines, reason = owner_challenge_answer(
                self.rtoken, nonce, self.run, parsed["challenge_ts"],
                wait_s=self.nonce_wait_s)
            kind, value = ("refusal", reason) if reason else ("answer", lines)
            self.cache[nonce] = (kind, value)
        if kind == "refusal":
            return refusal_frame(self.secret, self.run, nonce, value)
        return answer_frame(self.secret, self.run, nonce, route, value)
    def _comment_loop(self):
        state, last_id = {}, 0
        try:
            existing = control_comments(self.repo, self.issue,
                                        self.gh_token, state)
            last_id = max([c["id"] for c in existing], default=0)
            _gh_post_comment(self.repo, self.issue, self.gh_token,
                             ready_frame(self.secret, self.run))
        except Exception as e:
            self.emit(f"LOG-AGENT-VERDICT challenge-send-failed "
                      f"run={self.run} route=signed-comment detail={e}")
        while not self.stop_event.is_set():
            try:
                comments = control_comments(self.repo, self.issue,
                                            self.gh_token, state)
            except Exception:
                self.stop_event.wait(self.poll_s); continue
            for c in sorted(comments, key=lambda c: c["id"]):
                if c["id"] <= last_id:
                    continue
                last_id = c["id"]
                body = c.get("body") or ""
                if not body.startswith("LOG-AGENT-CHALLENGE"):
                    continue
                try:
                    reply = self.handle_challenge(body, "signed-comment")
                    if reply.startswith("LOG-AGENT-ANSWER "):
                        parsed = answer_parse(reply, self.secret, self.run)
                        bodies = answer_comment_bodies(
                            self.secret, self.run, parsed["nonce"],
                            parsed["lines"])
                    else:
                        bodies = [reply]
                    for b in bodies:
                        _gh_post_comment(self.repo, self.issue,
                                         self.gh_token, b)
                except Exception as e:
                    self.emit(f"LOG-AGENT-VERDICT challenge-refused "
                              f"run={self.run} detail={e}")
            self.stop_event.wait(self.poll_s)
    def _tunnel_loop(self):
        while not self.stop_event.is_set():
            try:
                conn = tunnel_client_connect(
                    self.tunnel_url, self.secret, self.run,
                    f"owner-{int(time.time() * 1000)}", role="owner",
                    timeout_s=15)
                conn.settimeout(30)
                conn.sendall(ws_encode_frame(
                    ready_frame(self.secret, self.run),
                    mask_key=os.urandom(4)))
                self.emit(f"LOG-AGENT-VERDICT challenge-ready "
                          f"run={self.run} route=tunnel")
                while not self.stop_event.is_set():
                    opcode, payload = ws_recv_frame(conn,
                                                    expect_masked=False)
                    if opcode == 9:
                        conn.sendall(ws_encode_frame(
                            payload, opcode=10, mask_key=os.urandom(4)))
                        continue
                    if opcode == 8:
                        break
                    body = payload.decode("utf-8", "replace")
                    if body.startswith("LOG-AGENT-CHALLENGE"):
                        reply = self.handle_challenge(body, "tunnel")
                        conn.sendall(ws_encode_frame(
                            reply, mask_key=os.urandom(4)))
                conn.close()
            except Exception as e:
                if not self.stop_event.is_set():
                    self.reconnects += 1
                    self.emit(
                        f"LOG-AGENT-VERDICT challenge-owner-reconnect "
                        f"run={self.run} count={self.reconnects} detail={e}")
                    self.stop_event.wait(2)
    def start(self):
        if self.repo and self.gh_token:
            t = threading.Thread(target=self._comment_loop, daemon=True)
            t.start(); self.threads.append(t)
        if self.tunnel_url:
            t = threading.Thread(target=self._tunnel_loop, daemon=True)
            t.start(); self.threads.append(t)
        return self
    def stop(self):
        self.stop_event.set()

class ChallengeChannel:
    """Runner-side challenge channel (#528), hosted by the audit
    process: tunnel listener (pinggy primary) + signed-comment
    fallback poll; first valid answer per nonce wins across routes."""
    def __init__(self, run, command_secret, challenge_secret, emit,
                 repo="", issue=CHALLENGE_ISSUE, gh_token="",
                 wtoken="", tunnel=True, poll_s=2, fixture="none"):
        self.run, self.command_secret = run, command_secret
        self.challenge_secret, self.emit = challenge_secret, emit
        self.repo, self.issue, self.gh_token = repo, issue, gh_token
        self.wtoken, self.want_tunnel, self.poll_s = wtoken, tunnel, poll_s
        self.fixture = fixture
        self.challenged, self.completed, self.answers = set(), set(), {}
        self.refusals, self.events, self.parts = {}, {}, {}
        self.owner_ready, self.stop_event = threading.Event(), threading.Event()
        self.tunnel_alive, self.tunnel_url = False, None
        self.send_owner, self.tunnel_state, self.tunnel_proc = None, None, None
        self.lock = threading.Lock()
    def _verdict(self, name, detail=""):
        self.emit(f"LOG-AGENT-VERDICT {name} run={self.run} {detail}".strip())
    def start(self):
        if self.fixture == "tunnel-unavailable":
            self._verdict("challenge-route-fallback",
                          "reason=tunnel-unavailable fixture=true")
        if self.want_tunnel:
            try:
                listener = tunnel_listen()
                self.tunnel_state = tunnel_server_start(
                    listener, self.command_secret, self.run, self.emit,
                    challenge_secret=self.challenge_secret,
                    on_owner_frame=self._on_owner_frame,
                    on_owner_disconnect=self._on_owner_disconnect)
                self.tunnel_proc, self.tunnel_url = tunnel_start(
                    listener.getsockname()[1], emit=self.emit,
                    label=tunnel_label(CONFIG["attempt"], self.run))
                self.tunnel_alive = True
                tunnel_publish_url(self.emit, self.tunnel_url, self.run)
            except RuntimeError as e:
                self._verdict("challenge-route-fallback",
                              f"reason=tunnel-unavailable detail={e}")
                _tunnel_teardown(self.tunnel_state, self.tunnel_proc)
                self.tunnel_state = self.tunnel_proc = None
        if self.repo and self.gh_token:
            threading.Thread(target=self._comment_loop, daemon=True).start()
        return self
    def _on_owner_disconnect(self):
        self.send_owner = None
        self.owner_ready.clear()
    def _on_owner_frame(self, body, send):
        self.send_owner = send
        self._handle_owner_body(body, "tunnel")
    def _handle_owner_body(self, body, route):
        try:
            if body.startswith("LOG-AGENT-READY"):
                ready_parse(body, self.challenge_secret, self.run)
                self.owner_ready.set()
                self._verdict("challenge-ready", f"route={route}")
            elif body.startswith("LOG-AGENT-ANSWER-PART"):
                m = _PART_RE.match(body.strip())
                if m:
                    nonce = m.group(2)
                    self.parts.setdefault(nonce, []).append(body)
                    if len(self.parts[nonce]) == int(m.group(4)):
                        got = reassemble_answer_parts(
                            self.parts.pop(nonce),
                            self.challenge_secret, self.run)
                        self._store_answer(got, route)
            elif body.startswith("LOG-AGENT-ANSWER"):
                self.accept_answer(body, route)
            elif body.startswith("LOG-AGENT-REFUSAL"):
                got = refusal_parse(body, self.challenge_secret, self.run)
                self.refusals[got["nonce"]] = got["reason"]
                self._verdict("challenge-refused",
                              f"nonce={got['nonce']} reason={got['reason']}")
                if got["nonce"] in self.events:
                    self.events[got["nonce"]].set()
        except RuntimeError as e:
            self._verdict("challenge-answer-unreadable", f"detail={e}")
    def _store_answer(self, got, route):
        nonce = got["nonce"]
        with self.lock:
            if nonce in self.answers:
                self._verdict("challenge-answer-duplicate",
                              f"nonce={nonce} route={route}")
                return None
            if nonce in self.completed:
                self._verdict("challenge-answer-late",
                              f"nonce={nonce} route={route}")
                return None
            if nonce not in self.challenged:
                self._verdict("challenge-answer-stranger",
                              f"nonce={nonce} route={route}")
                return None
            got = dict(got, route=route)
            self.answers[nonce] = got
        if nonce in self.events:
            self.events[nonce].set()
        return got
    def accept_answer(self, body, route):
        try:
            got = answer_parse(body, self.challenge_secret, self.run)
        except RuntimeError as e:
            self._verdict("challenge-answer-unreadable", f"detail={e}")
            return None
        return self._store_answer(got, route)
    def _comment_loop(self):
        state, last_id = {}, 0
        try:
            existing = control_comments(self.repo, self.issue,
                                        self.gh_token, state)
            # #528: a signed owner READY posted before this channel
            # started still proves readiness; only answers/refusals
            # in the initial snapshot stay historical. Foreign
            # historical READYs are skipped silently: one verdict
            # line each queued on the tee and delayed the planted
            # nonce ~36s in heavy900 run 52915430641 (36 lines).
            for c in existing:
                body = c.get("body") or ""
                if not body.startswith("LOG-AGENT-READY"):
                    continue
                try:
                    ready_parse(body, self.challenge_secret, self.run)
                except RuntimeError:
                    continue
                self._handle_owner_body(body, "signed-comment")
            last_id = max([c["id"] for c in existing], default=0)
        except Exception as e:
            self._verdict("challenge-send-failed",
                          f"route=signed-comment detail={e}")
        while not self.stop_event.is_set():
            if self.tunnel_proc is not None and self.tunnel_alive \
                    and self.tunnel_proc.poll() is not None:
                self.tunnel_alive = False
                self.owner_ready.clear()
                self._verdict("challenge-route-fallback",
                              "reason=tunnel-died")
            try:
                comments = control_comments(self.repo, self.issue,
                                            self.gh_token, state)
            except Exception:
                self.stop_event.wait(self.poll_s); continue
            for c in sorted(comments, key=lambda c: c["id"]):
                if c["id"] <= last_id:
                    continue
                last_id = c["id"]
                body = c.get("body") or ""
                if body.startswith(("LOG-AGENT-ANSWER", "LOG-AGENT-REFUSAL",
                                    "LOG-AGENT-READY")):
                    self._handle_owner_body(body, "signed-comment")
            self.stop_event.wait(self.poll_s)
    def wait_ready(self, timeout=150):
        if self.owner_ready.wait(timeout):
            return True
        self._verdict("challenge-channel-not-ready",
                      f"route={'tunnel' if self.tunnel_alive else 'signed-comment'}")
        self._verdict("challenge-owner-absent")
        return False
    def _post_challenge(self, frame):
        _gh_post_comment(self.repo, self.issue, self.gh_token, frame)
    def ask(self, nonce, cycle, ts, sources, window_s=180):
        frame = challenge_frame(self.challenge_secret, self.run, nonce,
                                cycle, ts, sources)
        self.challenged.add(nonce)
        event = self.events[nonce] = threading.Event()
        route, fallback_sent, start = None, False, time.monotonic()
        if self.tunnel_alive and self.send_owner is not None:
            try:
                if self.send_owner(frame):
                    route = "tunnel"
                    if self.fixture == "tunnel-death":
                        # #528 fixture: genuine mid-challenge death,
                        # kill_tunnel caller; ask loop re-issues the
                        # same nonce over signed-comment
                        threading.Timer(1.0, self.kill_tunnel).start()
            except Exception:
                route = None
        if route is None:
            self._verdict("challenge-route-fallback",
                          f"reason=tunnel-unavailable nonce={nonce}")
            try:
                self._post_challenge(frame)
                route, fallback_sent = "signed-comment", True
            except Exception as e:
                self._verdict("challenge-send-failed",
                              f"nonce={nonce} detail={e}")
                self.completed.add(nonce)
                return None
        deadline = start + window_s
        while time.monotonic() < deadline:
            if event.wait(0.2):
                break
            tunnel_dead = route == "tunnel" and (
                not self.tunnel_alive or self.send_owner is None or
                (self.tunnel_proc is not None
                 and self.tunnel_proc.poll() is not None))
            slow = route == "tunnel" and time.monotonic() - start > 25
            if (tunnel_dead or slow) and not fallback_sent:
                self._verdict("challenge-route-fallback",
                              f"reason={'tunnel-died' if tunnel_dead else 'tunnel-no-answer'} nonce={nonce}")
                try:
                    self._post_challenge(frame)
                    fallback_sent = True
                except Exception as e:
                    self._verdict("challenge-send-failed",
                                  f"nonce={nonce} detail={e}")
        self.completed.add(nonce)
        if nonce in self.answers:
            return self.answers[nonce]
        if nonce in self.refusals:
            return {"nonce": nonce, "refusal": self.refusals[nonce],
                    "route": route, "lines": None}
        self._verdict("challenge-owner-absent" if not self.owner_ready.is_set()
                      else "challenge-send-failed", f"nonce={nonce}")
        return None
    def kill_tunnel(self):
        if self.tunnel_proc is not None and self.tunnel_proc.poll() is None:
            self.tunnel_proc.terminate()
        self.tunnel_alive = False
        self.owner_ready.clear()
        self._verdict("challenge-route-fallback", "reason=tunnel-died")
    def stop(self):
        self.stop_event.set()
        _tunnel_teardown(self.tunnel_state, self.tunnel_proc)
        self.tunnel_alive = False
        self._verdict("challenge-teardown",
                      f"answers={len(self.answers)} challenged={len(self.challenged)}")


# --- REQ-064 (#496/#500) controller auto-create/teardown + verdicts -----
# From the template control declaration alone (canonical #495 shape)
# the controller creates per attempt: a fresh derived credential and
# the control agent subprocess, which itself starts the cloudflared
# quick tunnel + WebSocket listener (#497) when route=tunnel-primary
# and publishes its tunnel-url line; the controller forwards agent
# lines to the same Grafana stream, publishes endpoint+readiness
# before the workload, monitors silence/latency/route, and tears
# agent+tunnel down revoking the credential. The controller is the
# control channel process itself, not a new monitor layer
# (two-monitor-max). Tunnel failure/death falls back to
# signed-comment by verdict, never silently, never a fake endpoint.
def control_credential_verify(bootstrap, run, presented, revoked=False):
    if revoked:
        raise RuntimeError(
            f"REJECT runner-control-credential-revoked run={run}")
    if not hmac.compare_digest(
            presented or "", control_credential(bootstrap, run)):
        raise RuntimeError(
            f"REJECT runner-control-unauthenticated run={run}")
    return True

def control_verdicts(run, decl, last_beat_s, now_s, latency_samples,
                     route_active, tunnel_alive, teardown=None):
    """#500 verdicts, pure: silence past the template heartbeat bound,
    latency median/max past the sub-second bound, tunnel route down
    (fallback active), teardown leak. Empty only when every checked
    bound actually holds; silence is never masked as ok."""
    if teardown is not None:
        if (teardown["tunnel_alive"] or teardown["agent_alive"]
                or not teardown["credential_revoked"]):
            return [f"REJECT runner-control-teardown-leak run={run} "
                    f"tunnel_alive={str(teardown['tunnel_alive']).lower()} "
                    f"agent_alive={str(teardown['agent_alive']).lower()} "
                    "credential_revoked="
                    f"{str(teardown['credential_revoked']).lower()}"]
        return []
    out = []
    age = None if last_beat_s is None else now_s - last_beat_s
    if age is None or age > decl["heartbeat_max_gap_s"]:
        out.append(
            f"REJECT runner-control-silence run={run} "
            f"age_s={'unknown' if age is None else f'{age:.1f}'} "
            f"bound_s={decl['heartbeat_max_gap_s']:.1f}")
    if latency_samples:
        median = statistics.median(latency_samples)
        peak = max(latency_samples)
        if median > decl["latency_bound_s"] or \
                peak > decl["latency_bound_s"]:
            out.append(
                f"REJECT runner-control-latency run={run} "
                f"median_s={median:.3f} max_s={peak:.3f} "
                f"bound_s={decl['latency_bound_s']:.3f} "
                f"samples={len(latency_samples)}")
    if decl["route"] == "tunnel-primary" and (
            route_active != "tunnel-primary" or not tunnel_alive):
        out.append(
            f"REJECT runner-control-route-fallback run={run} "
            "route=signed-comment-fallback reason=tunnel-down")
    return out

class _ControlProc:
    """Subprocess handle for the auto-created agent: stdout lines
    drained non-blocking, alive/stop exact."""
    def __init__(self, proc, endpoint=None, port=None):
        self.proc, self.endpoint, self.port = proc, endpoint, port
        self._q = queue.Queue()
        threading.Thread(target=self._reader, daemon=True).start()
    def _reader(self):
        for line in self.proc.stdout:
            self._q.put(line.rstrip("\n"))
    def lines(self):
        out = []
        while True:
            try:
                out.append(self._q.get_nowait())
            except queue.Empty:
                return out
    def alive(self):
        return self.proc.poll() is None
    def stop(self):
        if self.alive():
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill(); self.proc.wait()

def _start_control_agent(credential, duration_s, route="tunnel-primary"):
    """Default agent: REQ-063 signed-comment agent + #497 tunnel in
    one subprocess, per-attempt credential in env only, Grafana
    emission owned by the controller (agent write token blanked, no
    duplicate stream lines)."""
    env = dict(os.environ)
    env.update({"RUNNER_CONTROL_SECRET": credential,
                "DURATION_S": str(int(duration_s)),
                "CONTROL_TUNNEL":
                    "1" if route == "tunnel-primary" else "0",
                "LOKI_WRITE_TOKEN": ""})
    proc = subprocess.Popen(
        [sys.executable, os.path.abspath(__file__), "control-agent"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, env=env)
    return _ControlProc(proc)

class ControlController:
    """Per-attempt lifecycle: auto-create credential+agent(+tunnel
    inside the agent), publish readiness, monitor verdicts, teardown
    revoking the credential on every exit path (duration, stop file,
    signal via the CLI, failure)."""
    def __init__(self, decl, run, bootstrap, emit, start_agent=None,
                 clock=time.monotonic, state_path=None,
                 duration_s=3900, ready_wait_s=90):
        self.decl, self.run_id, self.bootstrap = decl, run, bootstrap
        self.emit, self.clock = emit, clock
        self._start_agent = start_agent or _start_control_agent
        self.state_path, self.duration_s = state_path, duration_s
        self.ready_wait_s = ready_wait_s
        self.agent = self.credential = None
        self.credential_name = f"runner-control-{run}"
        self.route_active = decl["route"]
        self.endpoint = "signed-comment-fallback"
        self.tunnel_alive = False
        self.last_beat_s, self.latency_samples = None, []
        self.revoked = self._started = self._torn_down = False
        self._active_verdicts = set()
    def _emit(self, line):
        if self.credential and self.credential in line:
            raise RuntimeError(
                "REJECT runner-control-credential-leak "
                f"run={self.run_id} credential_name={self.credential_name}")
        self.emit(line)
    def _write_state(self, phase):
        if not self.state_path:
            return
        state = {"phase": phase, "run": self.run_id, "pid": os.getpid(),
                 "route": self.route_active, "endpoint": self.endpoint,
                 "credential_name": self.credential_name,
                 "credential_revoked": self.revoked}
        tmp = self.state_path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(state, f, sort_keys=True)
        os.replace(tmp, self.state_path)
    def _forward(self, line):
        self._emit(line if re.search(
            rf"(?:^|\s)run={re.escape(self.run_id)}(?:\s|$)", line)
            else f"RUNNER-CONTROL agent run={self.run_id} {line}")
        if "RUNNER-CONTROL heartbeat" in line:
            self.last_beat_s = self.clock()
        if "RUNNER-CONTROL tunnel-latency" in line:
            m = re.search(r"latency_ms=([0-9]*\.?[0-9]+)", line)
            if m:
                self.latency_samples.append(float(m.group(1)) / 1000)
                self.latency_samples = self.latency_samples[-100:]
        m = re.search(r"tunnel-url .*url=(https://\S+)", line)
        if m:
            self.endpoint = "wss://" + m.group(1)[len("https://"):] + "/"
            self.tunnel_alive = True
            self.route_active = "tunnel-primary"
        if "tunnel-unavailable" in line or "tunnel-died" in line:
            self.tunnel_alive = False
            self.route_active = "signed-comment-fallback"
            self.endpoint = "signed-comment-fallback"
            if not self._started:
                self._emit(
                    "REJECT runner-control-route-fallback "
                    f"run={self.run_id} "
                    "route=signed-comment-fallback "
                    "reason=tunnel-unavailable")
    def start(self):
        if not self.decl["enabled"]:
            self._emit(f"RUNNER-CONTROL disabled run={self.run_id}")
            return {"enabled": False, "run": self.run_id}
        if not self.bootstrap:
            raise RuntimeError(
                "REJECT runner-control-credential-missing "
                f"ref={self.decl['auth']['credential_name']} "
                f"run={self.run_id}")
        self.credential = control_credential(self.bootstrap, self.run_id)
        try:
            self.agent = self._start_agent(
                self.credential, self.duration_s, self.decl["route"])
        except BaseException:
            self.revoked = True
            raise
        # readiness only after the agent reports its route: tunnel
        # endpoint published, or named fallback, or agent ready line
        deadline = self.clock() + self.ready_wait_s
        ready = False
        while self.clock() < deadline:
            for line in self.agent.lines():
                self._forward(line)
                if "RUNNER-CONTROL ready" in line:
                    ready = True
            if ready:
                break
            if not self.agent.alive():
                break
            time.sleep(0.05)
        if not ready:
            self._emit(
                "REJECT runner-control-route-fallback "
                f"run={self.run_id} route=signed-comment-fallback "
                "reason=agent-not-ready")
            self.route_active = "signed-comment-fallback"
            self.endpoint = "signed-comment-fallback"
            self.tunnel_alive = False
        self.last_beat_s = self.clock()
        self._started = True
        self._write_state("ready")
        self._emit(
            f"RUNNER-CONTROL ready run={self.run_id} "
            f"route={self.route_active} endpoint={self.endpoint} "
            f"credential_name={self.credential_name} "
            f"heartbeat_max_gap_s={self.decl['heartbeat_max_gap_s']:.1f} "
            f"latency_bound_s={self.decl['latency_bound_s']:.3f}")
        return {"enabled": True, "run": self.run_id,
                "route": self.route_active, "endpoint": self.endpoint,
                "credential_name": self.credential_name}
    def poll_once(self):
        if not self._started or self._torn_down:
            return []
        for line in self.agent.lines():
            self._forward(line)
        tunnel_alive = bool(self.tunnel_alive and self.agent.alive())
        if self.route_active == "tunnel-primary" and not tunnel_alive:
            self.route_active = "signed-comment-fallback"
            self.endpoint = "signed-comment-fallback"
            self.tunnel_alive = False
        verdicts = control_verdicts(
            self.run_id, self.decl, self.last_beat_s, self.clock(),
            self.latency_samples, self.route_active, tunnel_alive)
        if not self.agent.alive() and not any(
                "runner-control-silence" in v for v in verdicts):
            verdicts.append(
                f"REJECT runner-control-silence run={self.run_id} "
                "reason=agent-dead "
                f"bound_s={self.decl['heartbeat_max_gap_s']:.1f}")
        emitted = []
        for v in verdicts:
            name = v.split()[1]
            if name not in self._active_verdicts:
                self._emit(v); emitted.append(v)
        self._active_verdicts = {v.split()[1] for v in verdicts}
        return emitted
    def teardown(self):
        if not self._started or self._torn_down:
            return []
        self._torn_down = True
        if self.agent is not None:
            try:
                self.agent.stop()
            except Exception:
                pass  # leak verdict below judges the result
        self.revoked = True
        agent_alive = bool(self.agent and self.agent.alive())
        leak = control_verdicts(
            self.run_id, self.decl, self.last_beat_s, self.clock(),
            [], self.route_active, False,
            teardown={"tunnel_alive": agent_alive and self.tunnel_alive,
                      "agent_alive": agent_alive,
                      "credential_revoked": self.revoked})
        lines = leak or [
            f"RUNNER-CONTROL teardown run={self.run_id} "
            f"route={self.route_active} "
            f"credential_name={self.credential_name} "
            "credential_revoked=true tunnel_alive=false "
            "agent_alive=false"]
        for line in lines:
            self._emit(line)
        self._write_state(
            "teardown-leak" if leak else "teardown-complete")
        return lines
    def run(self, duration_s, stop_file=None, poll_s=1.0,
            sleep=time.sleep):
        if not self.decl["enabled"]:
            self.start()
            return 0
        lines = []
        try:
            self.start()
            deadline = self.clock() + duration_s
            while self.clock() < deadline:
                if stop_file and os.path.exists(stop_file):
                    break
                self.poll_once()
                sleep(min(poll_s,
                          max(0.0, deadline - self.clock())))
        finally:
            lines = self.teardown()
        return 1 if any("teardown-leak" in l for l in lines) else 0
    def verify_credential(self, presented):
        return control_credential_verify(
            self.bootstrap, self.run_id, presented,
            revoked=self.revoked)

def _control_emit(line, wtoken):
    print(line, flush=True)
    if wtoken:
        try:
            push(CONTROL_SRC, line, wtoken)
        except Exception as e:
            print(f"REJECT runner-control-push-failed run={RUN} "
                  f"detail={e}", flush=True)

def control_controller_cli(argv, env, cfg=None, emit=None,
                           start_agent=None):
    """control-controller start|run|teardown: start spawns the
    detached controller and waits bounded for its ready state (the
    generated workflow's auto-create step); run is that controller;
    teardown signals it and verifies revoked/dead or leaks by name
    (the generated workflow's always() step)."""
    mode = argv[0] if argv else ""
    decl = control_declaration(CONFIG if cfg is None else cfg)
    state = env.get("RUNNER_CONTROL_STATE") or \
        "/tmp/runner-control-state.json"
    run_id = env.get("RUN_ID") or RUN
    if emit is None:
        wtoken = env.get("LOKI_WRITE_TOKEN", "")
        emit = lambda line: _control_emit(line, wtoken)
    if mode == "run":
        ctl = ControlController(
            decl, run_id,
            env.get(decl["auth"]["credential_name"], ""), emit,
            start_agent=start_agent, state_path=state,
            duration_s=float(
                env.get("RUNNER_CONTROL_DURATION_S") or 3900))
        def _stop(signum, frame):
            raise KeyboardInterrupt
        saved = {s: signal.signal(s, _stop)
                 for s in (signal.SIGTERM, signal.SIGINT)}
        try:
            return ctl.run(ctl.duration_s, stop_file=state + ".stop")
        except KeyboardInterrupt:
            return 0
        except RuntimeError as e:
            emit(str(e))
            return 1
        finally:
            for s, handler in saved.items():
                signal.signal(s, handler)
    if mode == "start":
        for path in (state, state + ".stop"):
            try:
                os.unlink(path)
            except OSError:
                pass
        with open(state + ".log", "ab") as log:
            proc = subprocess.Popen(
                [sys.executable, os.path.abspath(__file__),
                 "control-controller", "run"],
                stdout=log, stderr=subprocess.STDOUT,
                env={**os.environ, **env}, start_new_session=True)
        deadline = time.monotonic() + float(
            env.get("RUNNER_CONTROL_READY_TIMEOUT_S") or 180)
        while time.monotonic() < deadline:
            try:
                with open(state) as f:
                    saved = json.load(f)
            except (OSError, ValueError):
                saved = {}
            if saved.get("phase") == "ready":
                emit(f"RUNNER-CONTROL ready run={saved['run']} "
                     f"route={saved['route']} "
                     f"endpoint={saved['endpoint']} "
                     f"credential_name={saved['credential_name']}")
                return 0
            if proc.poll() is not None:
                break
            time.sleep(0.1)
        emit("REJECT runner-control-controller-start-failed "
             f"run={run_id} state={state}")
        return 1
    if mode == "teardown":
        try:
            with open(state) as f:
                saved = json.load(f)
        except OSError:
            emit("REJECT runner-control-teardown-state-missing "
                 f"run={run_id} state={state}")
            return 1
        except ValueError:
            emit("REJECT runner-control-teardown-state-unreadable "
                 f"run={run_id} state={state}")
            return 1
        if saved.get("phase") == "teardown-complete" and \
                saved.get("credential_revoked") is True:
            emit(f"RUNNER-CONTROL teardown run={saved['run']} "
                 "credential_revoked=true verified=true")
            return 0
        with open(state + ".stop", "w") as f:
            f.write("stop\n")
        if saved.get("pid"):
            try:
                os.kill(saved["pid"], signal.SIGTERM)
            except OSError:
                pass
        deadline = time.monotonic() + float(
            env.get("RUNNER_CONTROL_TEARDOWN_TIMEOUT_S") or 30)
        while time.monotonic() < deadline:
            try:
                with open(state) as f:
                    saved = json.load(f)
            except (OSError, ValueError):
                saved = {}
            if saved.get("phase") == "teardown-complete" and \
                    saved.get("credential_revoked") is True:
                emit(f"RUNNER-CONTROL teardown run={saved['run']} "
                     "credential_revoked=true verified=true")
                return 0
            time.sleep(0.1)
        emit(f"REJECT runner-control-teardown-leak run={run_id} "
             f"phase={saved.get('phase')} state={state}")
        return 1
    emit(f"REJECT runner-control-controller-mode mode={mode!r} "
         "allowed=start,run,teardown")
    return 1


def _cli_owner_watch(cmd, argv, env):
    """#217: owner/watch args validated by name before tokens or work;
    missing/invalid args and missing tokens reject with exit 1, never
    a traceback. Returns the process exit code."""
    if len(argv) < 4:
        print("REJECT watch-args-required usage=watch <run> "
              "<duration_s>", flush=True)
        return 1
    try:
        int(argv[3])
    except ValueError:
        print("REJECT watch-duration-invalid", flush=True)
        return 1
    try:
        ow, orr = owner_tokens(env)
    except RuntimeError as e:
        print(e, flush=True); return 1
    decl = challenge_declaration(CONFIG.get("control") or {})
    chal_secret = env.get(decl["auth"]["credential_name"], "")
    endpoint = None
    tunnel_url = env.get("TUNNEL_URL", "")
    if tunnel_url and not re.fullmatch(
            r"https://(?:[a-z0-9.-]+\.(?:free\.pinggy\.net|"
            r"run\.pinggy-free\.link|pinggy\.link|lhr\.life|"
            r"serveo\.net|loca\.lt|trycloudflare\.com)|"
            r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.t\.moos\.sherbeeny\.com)/?",
            tunnel_url):
        print("REJECT challenge-tunnel-url-invalid", flush=True)
        tunnel_url = ""
    if chal_secret and decl["enabled"]:
        endpoint = OwnerChallengeEndpoint(
            argv[2], hmac.new(chal_secret.encode(),
                              f"challenge-channel-credential\n{argv[2]}".encode(),
                              hashlib.sha256).hexdigest(), orr,
            tunnel_url=tunnel_url,
            repo=env.get("GITHUB_REPOSITORY", ""),
            issue=CHALLENGE_ISSUE,
            gh_token=env.get("GITHUB_TOKEN", ""))
    elif decl["enabled"]:
        print("REJECT challenge-secret-missing "
              f"ref={decl['auth']['credential_name']}", flush=True)
    owner_watch(ow, orr, argv[2], int(argv[3]),
                **({"endpoint": endpoint} if endpoint else {}))
    return 0

# REQ-067 (#547) TPKG-EMU-02 simulator route: Robolectric JVM app/UI
# without a phone VM or ROM. Blood is a language, bloodsim is
# watch-only alpha (no arm64 CI, false-pass report), apksim/droidsim
# spike-only behind their own verdict: none is an admitted engine.
SIMULATOR_ENGINES = {"robolectric": "simulator-engine-admitted",
                     "blood": "simulator-engine-watch-only",
                     "bloodsim": "simulator-engine-watch-only",
                     "apksim": "simulator-engine-watch-only",
                     "droidsim": "simulator-engine-watch-only"}
SIMULATOR_CAPABILITIES = ("views", "logic")
SIMULATOR_UNSUPPORTED = ("gms", "camera", "gps", "bluetooth", "nfc",
                         "arm64-native", "compose")

def simulator_spike_verdict(engine):
    """REQ-067 spike verdict by engine name; only Robolectric is
    admitted today, Blood/bloodsim/apksim/droidsim stay watch-only."""
    verdict = SIMULATOR_ENGINES.get(engine,
                                    "simulator-engine-unknown")
    return {"engine": engine, "admitted": engine == "robolectric",
            "verdict": verdict}

def simulator_preflight(decl, capabilities, engine="robolectric"):
    """Reject by name before launch: disabled/other route, watch-only
    or unknown engine, unsupported surface (GMS/camera/GPS/BT/NFC,
    arm64-only native), unknown capability. Never false-pass."""
    if not decl or decl.get("enabled") is not True or \
            decl.get("route") != "simulator":
        raise RuntimeError(
            "REJECT simulator-route-not-enabled "
            f"route={(decl or {}).get('route')!r} "
            f"enabled={(decl or {}).get('enabled')!r}")
    spike = simulator_spike_verdict(engine)
    if not spike["admitted"]:
        raise RuntimeError(f"REJECT {spike['verdict']} engine={engine}")
    for cap in capabilities or ():
        if cap in SIMULATOR_UNSUPPORTED:
            raise RuntimeError(f"REJECT simulator-unsupported-{cap} "
                               "route=simulator")
        if cap not in SIMULATOR_CAPABILITIES:
            raise RuntimeError(
                f"REJECT simulator-capability-unknown capability={cap}")
    return decl

def simulator_command(root):
    """Pinned Robolectric Maven harness command: build logs stream
    realtime through the controller (no blind install), then the JVM
    harness serves stdin full control. No VM, no ROM."""
    sim = os.path.join(root, "simulator")
    opens = " ".join("--add-opens=java.base/" + p + "=ALL-UNNAMED"
                     for p in ("java.lang", "java.io", "java.util",
                               "java.util.concurrent",
                               "java.util.concurrent.atomic",
                               "sun.nio.ch", "sun.security.ssl",
                               "sun.security.util",
                               "sun.util.calendar"))
    script = (
        f"cd {sim} && mvn -q -B test-compile "
        "dependency:build-classpath "
        "-Dmdep.outputFile=target/cp.txt && "
        f"java {opens} -cp target/test-classes:target/classes:"
        "target/monitor/classes.jar:\"$(cat target/cp.txt)\" "
        "org.junit.runner.JUnitCore "
        "simulator.SimulatorHarnessTest")
    return ["bash", "-lc", script]

def simulator_run(decl, command, capabilities=(), engine="robolectric",
                  emit=None, push_fn=None, control_commands=(),
                  timeout_s=120):
    """Launch the simulator harness as the controlled process: every
    line streams realtime to emit + Grafana host source (push_fn),
    stdin control commands chosen after launch are acked by name,
    first-frame + semantic UI tree + test verdict are required
    (exit 0 alone never passes), timeout/death reject by name,
    teardown quit then kill, named in the verdict line."""
    simulator_preflight(decl, capabilities, engine=engine)
    lines = []
    def out(line):
        lines.append(line)
        if emit is not None:
            emit(line)
        else:
            print(line, flush=True)
        if push_fn is not None:
            try:
                push_fn(decl["logs"]["host_source"], line)
            except Exception as e:
                raise RuntimeError(
                    f"REJECT simulator-log-push-failed detail={e}")
    out(f"EMULATION simulator launch route=simulator engine={engine} "
        f"vm=none rom=none run={RUN} "
        f"host_arch={decl['host_arch']} guest_arch={decl['guest_arch']}")
    proc = subprocess.Popen(command, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True,
                            bufsize=1)
    queue_lines = queue.Queue()
    def reader():
        for raw in proc.stdout:
            queue_lines.put(raw.rstrip("\n"))
        queue_lines.put(None)
    reader_thread = threading.Thread(target=reader, daemon=True)
    reader_thread.start()
    deadline = time.monotonic() + timeout_s
    state = {"first_frame": False, "ui_nodes": None,
             "test_verdict": None, "acks": []}
    pending = list(control_commands)
    sent = []
    ack_deadline = None
    def note(line):
        out(line)
        if line.startswith("SIMULATOR first-frame "):
            state["first_frame"] = True
        m = re.match(r"SIMULATOR ui-tree nodes=(\d+)\b", line)
        if m:
            state["ui_nodes"] = int(m.group(1))
        m = re.match(r"SIMULATOR test-verdict name=\S+ (PASS|FAIL)\b",
                     line)
        if m:
            state["test_verdict"] = m.group(1)
        m = re.match(r"SIMULATOR ack cmd=(\S+) ok=true\b", line)
        if m and m.group(1) != "quit":
            state["acks"].append(m.group(1))
    try:
        while True:
            if ack_deadline is not None and sent and \
                    len(state["acks"]) < len(sent) and \
                    time.monotonic() > ack_deadline and \
                    timeout_s >= 6:
                proc.kill(); proc.wait()
                raise RuntimeError(
                    "REJECT simulator-control-ack-missing "
                    f"sent={','.join(sent)} "
                    f"acks={','.join(state['acks'])}")
            if time.monotonic() > deadline:
                proc.kill(); proc.wait()
                raise RuntimeError(
                    f"REJECT simulator-timeout timeout_s={timeout_s} "
                    f"acks={','.join(state['acks'])}")
            try:
                line = queue_lines.get(timeout=0.2)
            except queue.Empty:
                continue
            if line is None:
                break
            note(line)
            # full control: commands go out only after first frame
            # (or ui-tree, so a missing frame still reds by name),
            # one at a time, each acked before the next is sent
            if (state["first_frame"] or state["ui_nodes"] is not None) \
                    and pending and len(sent) == len(state["acks"]):
                cmd = pending.pop(0)
                sent.append(cmd.split()[0])
                ack_deadline = time.monotonic() + min(
                    30, max(3, timeout_s // 2))
                proc.stdin.write(cmd + "\n"); proc.stdin.flush()
            if not pending and sent and \
                    len(state["acks"]) == len(sent):
                break
    except RuntimeError:
        if proc.poll() is None:
            proc.kill(); proc.wait()
        raise
    # teardown: quit, bounded wait, kill if ignored (named)
    teardown = "clean"
    if proc.poll() is None:
        try:
            proc.stdin.write("quit\n"); proc.stdin.flush()
        except OSError:
            pass
        try:
            proc.wait(timeout=min(5, max(1, timeout_s // 3)))
        except subprocess.TimeoutExpired:
            proc.kill(); proc.wait(); teardown = "killed"
        # drain remaining lines so logs are complete exact
        reader_thread.join(timeout=2)
        while not queue_lines.empty():
            line = queue_lines.get_nowait()
            if line is not None:
                note(line)
    if sent and state["acks"] != sent:
        raise RuntimeError(
            "REJECT simulator-control-ack-missing "
            f"sent={','.join(sent)} acks={','.join(state['acks'])}")
    if not state["first_frame"]:
        if proc.returncode not in (0, None):
            raise RuntimeError(
                f"REJECT simulator-process-died rc={proc.returncode}")
        raise RuntimeError("REJECT simulator-first-frame-missing")
    if not state["ui_nodes"]:
        raise RuntimeError(
            f"REJECT simulator-ui-tree-empty nodes={state['ui_nodes']}")
    if state["test_verdict"] is None:
        raise RuntimeError("REJECT simulator-test-verdict-missing")
    if state["test_verdict"] != "PASS":
        raise RuntimeError("REJECT simulator-test-verdict-fail")
    out(f"EMULATION simulator verdict PASS route=simulator "
        f"engine={engine} first-frame=true ui_nodes={state['ui_nodes']} "
        f"acks={','.join(state['acks'])} teardown={teardown} "
        f"run={RUN} phase=terminal")
    return {"verdict": "PASS", "first_frame": True,
            "ui_nodes": state["ui_nodes"], "test_verdict": "PASS",
            "control_acks": state["acks"], "lines": lines,
            "teardown": teardown}

def _emulation_readback(source, rtoken, readback_fn, want):
    """Grafana readback exact with bounded ingestion-lag poll on the
    real query path; injected readback_fn is single-shot (tests)."""
    if readback_fn is not None:
        return want in readback_fn(source, rtoken)
    for attempt in range(12):
        landed = [v[1] for v in query(source, rtoken, run=RUN)]
        if want in landed:
            return True
        if attempt < 11:
            time.sleep(5)
    return False

def simulator_cli(argv, env, cfg=None, emit=None, push_fn=None,
                  readback_fn=None):
    """emulation-simulator spike <engine> | run: spike prints the
    watch-only/admitted verdict; run launches the declared simulator
    route, streams logs to Grafana and reads the verdict back exact
    when tokens are present (REQUIRE_GRAFANA=1 makes them mandatory)."""
    if emit is None:
        def emit(line):
            print(line, flush=True)
    mode = argv[0] if argv else ""
    if mode == "spike":
        engine = argv[1] if len(argv) > 1 else ""
        spike = simulator_spike_verdict(engine)
        emit(f"EMULATION simulator spike engine={engine} "
             f"verdict={spike['verdict']} "
             f"admitted={str(spike['admitted']).lower()}")
        return 0 if spike["admitted"] else 1
    if mode != "run":
        emit(f"REJECT simulator-cli-mode mode={mode!r} "
             "allowed=spike,run")
        return 1
    decl = emulation_declaration(CONFIG if cfg is None else cfg)
    engine = env.get("ENGINE") or "robolectric"
    caps = [c for c in (env.get("CAPABILITIES") or "").split(",") if c]
    raw_cmd = env.get("SIMULATOR_COMMAND") or ""
    if raw_cmd:
        try:
            command = json.loads(raw_cmd)
            if not isinstance(command, list) or not command or \
                    not all(isinstance(c, str) for c in command):
                raise ValueError("not a command list")
        except ValueError:
            emit("REJECT simulator-command-invalid "
                 "want=json-list-of-strings")
            return 1
    else:
        root = os.path.dirname(os.path.dirname(
            os.path.abspath(__file__)))
        command = simulator_command(root)
    wtoken = env.get("LOKI_WRITE_TOKEN", "")
    rtoken = env.get("LOKI_READ_TOKEN", "")
    if env.get("REQUIRE_GRAFANA") == "1" and not (wtoken and rtoken):
        emit("REJECT simulator-grafana-token-missing "
             "want=LOKI_WRITE_TOKEN,LOKI_READ_TOKEN")
        return 1
    pushed = []
    def push2(source, line):
        pushed.append(line)
        if push_fn is not None:
            push_fn(source, line, wtoken)
        elif wtoken:
            push(source, line, wtoken)
    try:
        got = simulator_run(
            decl, command, capabilities=caps, engine=engine,
            emit=emit,
            push_fn=push2 if (wtoken or push_fn is not None) else None,
            control_commands=["tree", "click inc",
                              "type name Sherbo", "tree", "verdict"],
            timeout_s=int(env.get("SIMULATOR_TIMEOUT_S") or 600))
    except RuntimeError as e:
        emit(str(e))
        return 1
    if wtoken and rtoken:
        # complete pushed sequence exact as an ordered
        # subsequence: parallel lanes share the host source, so
        # foreign lines may interleave; launch/verdict lines carry
        # the unique run id and anchor the match. Bounded retry
        # for Loki ingestion lag, query failure named
        want = list(pushed)
        tries = int(env.get("SIMULATOR_READBACK_TRIES") or 7)
        nap = float(env.get("SIMULATOR_READBACK_SLEEP_S") or 5)
        landed, query_err = [], None
        for attempt in range(max(1, tries)):
            try:
                if readback_fn is not None:
                    landed = readback_fn(
                        decl["logs"]["host_source"], rtoken)
                else:
                    landed = [v[1] for v in query(
                        decl["logs"]["host_source"], rtoken)]
                query_err = None
            except Exception as e:
                query_err = e
            pos = 0
            for landed_line in landed:
                if pos < len(want) and landed_line == want[pos]:
                    pos += 1
            if pos == len(want):
                break
            if attempt < tries - 1:
                time.sleep(nap)
        else:
            if query_err is not None:
                line = ("REJECT simulator-grafana-readback-failed "
                        f"source={decl['logs']['host_source']} "
                        f"run={RUN} detail={query_err}")
            else:
                line = ("REJECT simulator-grafana-readback-missing "
                        f"source={decl['logs']['host_source']} "
                        f"run={RUN} want={len(want)} "
                        f"landed={len(landed)}")
            emit(line); push2(decl["logs"]["host_source"], line)
            return 1
        line = (f"EMULATION simulator grafana-readback=exact "
                f"source={decl['logs']['host_source']} run={RUN} "
                f"lines={len(want)}")
        emit(line); push2(decl["logs"]["host_source"], line)
    else:
        emit("EMULATION simulator grafana=skipped reason=no-token")
    return 0

# REQ-067 (#550) TPKG-EMU-05 qemu-tcg route: arm64 virt machine,
# MTTCG thread=multi, icount off (never set), software GL
# (virtio-gpu), low res, snapshot-first savevm/loadvm on qcow2,
# serial console + QMP control (localhost only), vsock recorded as
# a design option, not enabled. Same-arch TCG still translates:
# native=false always, GSI image is a future phase, no ROM here.
# Controller lines -> Grafana emulator source, guest serial ->
# guest-kernel source; control commands chosen after boot acked by
# nonce arithmetic; ANR = missed stability ack, counted by name.
def qemu_preflight(decl):
    """Reject by name before launch: disabled/other route, adb input
    (no adbd in minimal guest), savevm on raw, display above the
    low-res bound. Never false-pass."""
    if not decl or decl.get("enabled") is not True or \
            decl.get("route") != "qemu-tcg":
        raise RuntimeError(
            "REJECT qemu-route-not-enabled "
            f"route={(decl or {}).get('route')!r} "
            f"enabled={(decl or {}).get('enabled')!r}")
    if decl["input"]["mode"] != "serial":
        raise RuntimeError(
            "REJECT qemu-input-unsupported "
            f"input={decl['input']['mode']!r} want=serial")
    if decl["snapshot"]["mode"] == "savevm" and \
            decl["image"]["format"] != "qcow2":
        raise RuntimeError(
            "REJECT qemu-snapshot-requires-qcow2 "
            f"format={decl['image']['format']!r}")
    disp = decl["resources"]["display"]
    if disp["width"] > 720 or disp["height"] > 1280:
        raise RuntimeError(
            "REJECT qemu-display-too-large "
            f"display={disp['width']}x{disp['height']} max=720x1280")
    return decl

def qemu_command(decl, workdir, serial_port=4567, qmp_path=None,
                 loadvm=None):
    """Pinned QEMU TCG command: arm64 virt, MTTCG, serial TCP
    localhost nodelay, QMP unix socket, virtio disk/net/gpu
    (software GL), kernel+initrd minimal Linux, no KVM, no icount."""
    qmp_path = qmp_path or os.path.join(workdir, "qmp.sock")
    cmd = ["qemu-system-aarch64", "-machine", "virt",
           "-cpu", "cortex-a72", "-accel", "tcg,thread=multi",
           "-smp", str(decl["resources"]["vcpu"]),
           "-m", str(decl["resources"]["ram_mb"]),
           "-kernel", os.path.join(workdir, "kernel"),
           "-initrd", os.path.join(workdir, "initrd"),
           "-append", "console=ttyAMA0 panic=-1",
           "-drive", "file=" + os.path.join(workdir, "disk.qcow2")
           + ",format=qcow2,if=virtio",
           "-device", "virtio-net-pci,netdev=net0",
           "-netdev", "user,id=net0",
           "-device", "virtio-gpu-pci,xres="
           + str(decl["resources"]["display"]["width"])
           + ",yres=" + str(decl["resources"]["display"]["height"]),
           "-display", "none",
           "-serial", f"tcp:127.0.0.1:{serial_port},server=on,"
           "wait=off,nodelay=on",
           "-qmp", f"unix:{qmp_path},server=on,wait=off"]
    if loadvm:
        cmd += ["-loadvm", loadvm]
    return cmd

def _qmp(qmp_path, execute, arguments=None, timeout_s=10):
    """One QMP command over the unix socket; error rejects by name."""
    try:
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(timeout_s)
            sock.connect(qmp_path)
            stream = sock.makefile("rwb", buffering=0)
            greeting = json.loads(stream.readline())
            if "QMP" not in greeting:
                raise RuntimeError(
                    f"REJECT qemu-qmp-failed greeting={greeting!r}")
            for payload in ({"execute": "qmp_capabilities"},
                            {"execute": execute,
                             **({"arguments": arguments}
                                if arguments else {})}):
                stream.write((json.dumps(payload) + "\n").encode())
                reply = json.loads(stream.readline())
                if "error" in reply:
                    raise RuntimeError(
                        "REJECT qemu-qmp-failed "
                        f"execute={execute} error={reply['error']!r}")
            return reply.get("return")
    except RuntimeError:
        raise
    except (OSError, ValueError) as e:
        raise RuntimeError(
            f"REJECT qemu-qmp-failed execute={execute} detail={e}")

class _QemuGuest:
    """One launched guest: serial reader thread, nonce-acked shell
    commands chosen after boot, teardown quit/kill named."""
    def __init__(self, command, serial_port, out, guest_out,
                 timeout_s):
        self.out, self.guest_out = out, guest_out
        self.timeout_s = timeout_s
        self.proc = subprocess.Popen(
            command, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, bufsize=1)
        self.lines = queue.Queue()
        self.serial = None
        self._serial_file = None
        self.ready = False
        self._nonce = 0
        threading.Thread(target=self._drain_stdout,
                         daemon=True).start()
    def _drain_stdout(self):
        for raw in self.proc.stdout:
            self.guest_out(raw.rstrip("\n"))
    def connect(self, serial_port, deadline):
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(
                    "REJECT qemu-process-died "
                    f"rc={self.proc.returncode}")
            try:
                self.serial = socket.create_connection(
                    ("127.0.0.1", serial_port), timeout=2)
                break
            except OSError:
                time.sleep(0.1)
        if self.serial is None:
            self.kill()
            raise RuntimeError(
                "REJECT qemu-boot-timeout phase=serial-connect")
        self.serial.settimeout(0.2)
        self._serial_file = self.serial.makefile("rb", buffering=0)
        threading.Thread(target=self._drain_serial,
                         daemon=True).start()
    def _drain_serial(self):
        buf = b""
        while True:
            try:
                chunk = self.serial.recv(4096)
            except socket.timeout:
                continue
            except OSError:
                return
            if not chunk:
                self.lines.put(None)
                return
            buf += chunk
            while b"\n" in buf:
                raw, buf = buf.split(b"\n", 1)
                line = raw.decode(errors="replace").rstrip("\r")
                if "QEMU-GUEST ready" in line:
                    self.ready = True
                self.guest_out(line)
                self.lines.put(line)
    def wait_ready(self, deadline):
        while not self.ready:
            if self.proc.poll() is not None:
                raise RuntimeError(
                    "REJECT qemu-process-died "
                    f"rc={self.proc.returncode}")
            if time.monotonic() > deadline:
                self.kill()
                raise RuntimeError(
                    "REJECT qemu-boot-timeout phase=shell-ready")
            time.sleep(0.05)
    def command(self, shell_cmd, ack_timeout_s):
        """Send a shell command chosen after boot; ack is nonce
        arithmetic echo, exact. Returns True on ack."""
        self._nonce += 1
        nonce = f"{RUN.replace('-', '')[-8:]}{self._nonce}"
        want = f"QEMU-ACK-{nonce}-42"
        try:
            self.serial.sendall(
                f"{shell_cmd}; echo QEMU-ACK-{nonce}-$((6*7))\n"
                .encode())
        except OSError:
            return False
        deadline = time.monotonic() + ack_timeout_s
        while time.monotonic() < deadline:
            try:
                line = self.lines.get(timeout=0.2)
            except queue.Empty:
                continue
            if line is None:
                return False
            if want in line:
                return True
        return False
    def kill(self):
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait()
    def teardown(self):
        teardown = "clean"
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill(); self.proc.wait()
                teardown = "killed"
        if self.serial is not None:
            self.serial.close()
        if self.proc.poll() is None:
            raise RuntimeError("REJECT qemu-teardown-leak")
        return teardown

def qemu_run(decl, command, restore_command=None, serial_port=4567,
             qmp_path=None, workdir=".", control_commands=(),
             timeout_s=300, stability_s=None, emit=None,
             push_fn=None):
    """Launch qemu-tcg as the controlled process: boot phase named
    (serial shell ready), control acks, stability probes with ANR
    count, QMP screendump + savevm, snapshot restore relaunch ack,
    teardown named. Exit/launch alone never passes."""
    qemu_preflight(decl)
    if stability_s is None:
        stability_s = decl["boot"]["stability_window_s"]
    lines = []
    # Grafana push is ~0.8s/line synchronous; guest kernel volume
    # would stall serial drain + ack deadlines, so pushes queue to
    # one worker (order exact), flushed before verdict, failure
    # named at flush, never masked.
    push_queue = queue.Queue()
    push_errors = []
    def push_worker():
        while True:
            item = push_queue.get()
            if item is None:
                push_queue.task_done()
                return
            try:
                push_fn(item[0], item[1])
            except Exception as e:
                push_errors.append(
                    f"source={item[0]} detail={e}")
            push_queue.task_done()
    if push_fn is not None:
        threading.Thread(target=push_worker, daemon=True,
                         name="qemu-push").start()
    def flush_push(final=False):
        if push_fn is None:
            return
        push_queue.join()
        if final or push_errors:
            push_queue.put(None)
        if push_errors:
            raise RuntimeError(
                "REJECT qemu-log-push-failed " + push_errors[0])
    def make_out(source):
        def out(line):
            lines.append(line)
            if emit is not None:
                emit(line)
            else:
                print(line, flush=True)
            if push_fn is not None:
                push_queue.put((source, line))
        return out
    out = make_out(decl["logs"]["host_source"])
    guest_out = make_out(decl["logs"]["kernel_source"])
    out(f"EMULATION qemu-tcg launch route=qemu-tcg machine=virt "
        f"accel=tcg,thread=multi icount=off native=false "
        f"host_arch={decl['host_arch']} guest_arch={decl['guest_arch']} "
        f"image={decl['image']['name']}:{decl['image']['version']} "
        f"snapshot={decl['snapshot']['mode']} "
        f"input={decl['input']['mode']} "
        f"screenshot={decl['screenshot']['mode']} "
        f"vsock=design-option-recorded-not-enabled run={RUN}")
    ack_timeout = max(3, min(30, timeout_s // 10))
    def launch(cmd, wait_marker=True):
        guest = _QemuGuest(cmd, serial_port, out, guest_out,
                           timeout_s)
        started = time.monotonic()
        guest.connect(serial_port, started + timeout_s)
        if wait_marker:
            guest.wait_ready(started + timeout_s)
        # snapshot restore resumes past the ready marker; readiness
        # there is the acked shell command, not a reprinted marker
        return guest, time.monotonic() - started
    try:
        guest, boot_s = launch(command)
    except RuntimeError:
        flush_push(final=True)
        raise
    acks = 0
    try:
        out(f"EMULATION qemu-tcg phase=boot boot_ready_s={boot_s:.2f} "
            f"shell=serial run={RUN}")
        for shell_cmd in control_commands:
            if not guest.command(shell_cmd, ack_timeout):
                raise RuntimeError(
                    "REJECT qemu-control-ack-missing "
                    f"cmd={shell_cmd!r}")
            acks += 1
        # stability: responsive probes over the declared window;
        # a missed ack is an ANR, counted, never masked
        anr = 0
        probes = 0
        stab_deadline = time.monotonic() + stability_s
        while True:
            probes += 1
            if guest.command("echo stability-probe", ack_timeout):
                acks += 1
            else:
                anr += 1
                break
            if time.monotonic() >= stab_deadline:
                break
            time.sleep(min(5, max(0.1, stability_s / 4)))
        out(f"EMULATION qemu-tcg phase=stability probes={probes} "
            f"anr_count={anr} window_s={stability_s} run={RUN}")
        if anr:
            raise RuntimeError(
                f"REJECT qemu-stability-anr anr_count={anr}")
        shot_bytes = 0
        if decl["screenshot"]["mode"] == "screendump":
            shot = os.path.join(workdir, "screendump.ppm")
            started = time.monotonic()
            _qmp(qmp_path, "human-monitor-command",
                 {"command-line": f"screendump {shot}"})
            latency_ms = int((time.monotonic() - started) * 1000)
            shot_bytes = os.path.getsize(shot) \
                if os.path.exists(shot) else 0
            out(f"EMULATION qemu-tcg screenshot mode=screendump "
                f"bytes={shot_bytes} latency_ms={latency_ms} "
                f"run={RUN}")
            if not shot_bytes:
                raise RuntimeError("REJECT qemu-screenshot-empty")
            if latency_ms > decl["control"]["screen_latency_bound_ms"]:
                raise RuntimeError(
                    "REJECT qemu-screen-latency-exceeded "
                    f"latency_ms={latency_ms}")
        snapshot = None
        restore_s = None
        if decl["snapshot"]["mode"] == "savevm":
            snapshot = decl["snapshot"]["name"]
            _qmp(qmp_path, "human-monitor-command",
                 {"command-line": f"savevm {snapshot}"})
            out(f"EMULATION qemu-tcg snapshot-save name={snapshot} "
                f"run={RUN}")
            guest.teardown()
            guest, restore_s = launch(restore_command or command,
                                      wait_marker=False)
            if not guest.command("echo snapshot-restored",
                                 ack_timeout):
                raise RuntimeError(
                    "REJECT qemu-snapshot-restore-ack-missing "
                    f"name={snapshot}")
            acks += 1
            out(f"EMULATION qemu-tcg snapshot-restore "
                f"name={snapshot} restore_s={restore_s:.2f} "
                f"ack=true run={RUN}")
    except RuntimeError:
        guest.kill()
        flush_push(final=True)
        raise
    teardown = guest.teardown()
    flush_push()
    out(f"EMULATION qemu-tcg verdict PASS route=qemu-tcg "
        f"boot_ready_s={boot_s:.2f} acks={acks} anr_count=0 "
        f"snapshot={snapshot} screenshot_bytes={shot_bytes} "
        f"teardown={teardown} run={RUN} phase=terminal")
    flush_push(final=True)
    return {"verdict": "PASS", "boot_ready_s": boot_s, "acks": acks,
            "anr_count": 0, "snapshot": snapshot,
            "screenshot_bytes": shot_bytes, "teardown": teardown,
            "lines": lines}

def qemu_cli(argv, env, cfg=None, emit=None, push_fn=None,
             readback_fn=None):
    """emulation-qemu run: launch the declared qemu-tcg route,
    stream logs to Grafana (emulator + guest-kernel) and read the
    verdict back exact when tokens are present."""
    if emit is None:
        def emit(line):
            print(line, flush=True)
    mode = argv[0] if argv else ""
    if mode != "run":
        emit(f"REJECT qemu-cli-mode mode={mode!r} allowed=run")
        return 1
    decl = emulation_declaration(CONFIG if cfg is None else cfg)
    workdir = env.get("QEMU_WORKDIR") or "/tmp/qemu-tcg"
    serial_port = int(env.get("QEMU_SERIAL_PORT") or 4567)
    qmp_path = env.get("QEMU_QMP_PATH") or os.path.join(
        workdir, "qmp.sock")
    def parse_command(raw):
        try:
            cmd = json.loads(raw)
            if not isinstance(cmd, list) or not cmd or \
                    not all(isinstance(c, str) for c in cmd):
                raise ValueError("not a command list")
            return cmd
        except ValueError:
            return None
    if env.get("QEMU_COMMAND"):
        command = parse_command(env["QEMU_COMMAND"])
        restore = parse_command(env["QEMU_RESTORE_COMMAND"]) \
            if env.get("QEMU_RESTORE_COMMAND") else command
        if command is None or restore is None:
            emit("REJECT qemu-command-invalid "
                 "want=json-list-of-strings")
            return 1
    else:
        for name in ("kernel", "initrd", "disk.qcow2"):
            if not os.path.exists(os.path.join(workdir, name)):
                emit(f"REJECT qemu-image-missing file={name} "
                     f"workdir={workdir}")
                return 1
        command = qemu_command(decl, workdir,
                               serial_port=serial_port,
                               qmp_path=qmp_path)
        restore = qemu_command(
            decl, workdir, serial_port=serial_port,
            qmp_path=qmp_path,
            loadvm=decl["snapshot"]["name"]
            if decl["snapshot"]["mode"] == "savevm" else None)
    wtoken = env.get("LOKI_WRITE_TOKEN", "")
    rtoken = env.get("LOKI_READ_TOKEN", "")
    if env.get("REQUIRE_GRAFANA") == "1" and not (wtoken and rtoken):
        emit("REJECT qemu-grafana-token-missing "
             "want=LOKI_WRITE_TOKEN,LOKI_READ_TOKEN")
        return 1
    pushed = []
    def push2(source, line):
        pushed.append((source, line))
        if push_fn is not None:
            push_fn(source, line, wtoken)
        elif wtoken:
            push(source, line, wtoken)
    try:
        got = qemu_run(
            decl, command, restore_command=restore,
            serial_port=serial_port, qmp_path=qmp_path,
            workdir=workdir,
            control_commands=["echo chosen-after-boot",
                              "uname -m"],
            timeout_s=int(env.get("QEMU_TIMEOUT_S") or 600),
            stability_s=int(env["QEMU_STABILITY_S"])
            if env.get("QEMU_STABILITY_S") else None,
            emit=emit,
            push_fn=push2 if (wtoken or push_fn is not None) else None)
    except RuntimeError as e:
        emit(str(e))
        return 1
    if wtoken and rtoken:
        source = decl["logs"]["host_source"]
        verdict = [l for l in got["lines"]
                   if "EMULATION qemu-tcg verdict PASS" in l]
        if not verdict or not _emulation_readback(
                source, rtoken, readback_fn, verdict[0]):
            emit("REJECT qemu-grafana-readback-missing "
                 f"source={source} run={RUN}")
            return 1
        emit(f"EMULATION qemu-tcg grafana-readback=exact "
             f"source={source} run={RUN} lines={len(pushed)}")
    else:
        emit("EMULATION qemu-tcg grafana=skipped reason=no-token")
    return 0


# REQ-067 (#548/#549) TPKG-EMU-03/04: android-emulator-kvm and
# redroid route launchers. Template variables drive every command;
# probe verdict first (no silent fallback), boot_completed and
# first-frame separate gates, post-boot HMAC control acked by name
# (unauthenticated/wrong/replay rejected by name), logs to the
# emulator/guest-kernel/guest-logcat Grafana sources with exact
# readback, admission RAM/PSS-first, teardown leak verdicts.
# Exit 0 alone never passes: emulation_guest_verdict names every
# missing piece. No ROM; stability (#553) is responsive/no-ANR
# probes over the declared window, never claimed from boot alone.
EMULATION_ENABLED_ROUTES = ("android-emulator-kvm", "redroid")

def emulation_route_plan(emu):
    route = emu["route"]
    if not emu["enabled"]:
        raise RuntimeError("REJECT emulation-disabled route=" + route)
    if route not in EMULATION_ENABLED_ROUTES:
        raise RuntimeError(
            f"REJECT emulation-route-unsupported route={route} "
            f"enabled={','.join(EMULATION_ENABLED_ROUTES)}")
    res, disp = emu["resources"], emu["resources"]["display"]
    ram, vcpu = int(res["ram_mb"]), int(res["vcpu"])
    key = hashlib.sha256(json.dumps(
        {k: emu[k] for k in ("route", "image", "resources",
                             "snapshot")},
        sort_keys=True).encode()).hexdigest()[:16]
    plan = {"route": route, "ram_mb": ram, "vcpu": vcpu,
            "display": disp, "snapshot_key": key,
            "input_mode": emu["input"]["mode"],
            "screenshot_mode": emu["screenshot"]["mode"],
            "warm_cmd": None}
    if route == "android-emulator-kvm":
        m = re.fullmatch(r"android-(\d+)-(.+)-([^-]+)",
                         emu["image"]["version"])
        pkg = (f"system-images;android-{m.group(1)};"
               f"{m.group(2)};{m.group(3)}")
        launch = ["emulator", "-avd", "emu", "-no-window",
                  "-no-audio", "-no-boot-anim", "-gpu",
                  "swiftshader_indirect", "-memory", str(ram),
                  "-cores", str(vcpu), "-no-snapshot-save"]
        plan.update(
            serial="emulator-5554", image_ref=pkg,
            install_cmds=[["sdkmanager", pkg, "platform-tools",
                           "emulator"],
                          ["bash", "-c", "echo no | avdmanager "
                           "create avd -n emu -k '" + pkg +
                           "' --force"],
                          ["bash", "-c",
                           "f=$(find \"$HOME\" -path "
                           "'*emu.avd/config.ini' 2>/dev/null "
                           "| head -1); test -n \"$f\" && "
                           "printf 'hw.lcd.width=%s\\n"
                           "hw.lcd.height=%s\\n"
                           "hw.lcd.density=%s\\n' "
                           f"{disp['width']} {disp['height']} "
                           f"{disp['dpi']} >> \"$f\""]],
            launch_cmd=launch + ["-no-snapshot-load"],
            warm_cmd=launch + ["-snapshot", emu["snapshot"]["name"]],
            teardown_cmd=["adb", "-s", "emulator-5554", "emu",
                          "kill"])
    else:
        image = f"redroid/redroid:{emu['image']['version']}-latest"
        plan.update(
            serial="127.0.0.1:5555", image_ref=image,
            install_cmds=[["docker", "pull", image]],
            launch_cmd=["docker", "run", "-d", "--privileged",
                        "--name", "emu-redroid", "-p",
                        "127.0.0.1:5555:5555", "--memory",
                        f"{ram}m", "--cpus", str(vcpu), image,
                        "androidboot.redroid_width="
                        f"{disp['width']}",
                        "androidboot.redroid_height="
                        f"{disp['height']}",
                        "androidboot.redroid_dpi="
                        f"{disp['dpi']}",
                        "androidboot.redroid_gpu_mode=guest"],
            teardown_cmd=["docker", "rm", "-f", "emu-redroid"])
    return plan

def emulation_probe_verdict(route, facts):
    if route == "android-emulator-kvm":
        return [name for key, name in (
            ("kvm_device", "kvm-device-missing"),
            ("kvm_writable", "kvm-not-writable"),
            ("kvm_accel", "kvm-accel-unusable"))
            if not facts.get(key)]
    return [name for key, name in (
        ("binder_module", "binder-module-missing"),
        ("binderfs", "binderfs-mount-failed"),
        ("privileged", "privileged-container-unavailable"))
        if not facts.get(key)] + (
        [] if facts.get("arch") in ("aarch64", "arm64")
        else ["redroid-arch-not-arm64"])

# #552 TPKG-EMU-07 two-monitor-max: exactly two monitors watch an
# emulation run -- the stream heartbeat and guest liveness. The
# emulation controller is the controlled process (watched by the
# lane-silence watchdog), never a third monitor.
EMULATION_MONITORS = ("stream-heartbeat", "guest-liveness")
EMULATION_LOOPS = ("emulator", "guest", "logcat", "screen")

def emulation_monitor_verdict(monitors):
    out = []
    if "emulation-controller" in monitors:
        out.append("monitor-controller-forbidden")
    extra = [m for m in monitors
             if m not in EMULATION_MONITORS
             and m != "emulation-controller"]
    if extra:
        out.append("monitor-third-forbidden")
    out += ["monitor-missing:" + m for m in EMULATION_MONITORS
            if m not in monitors]
    return out

def _emu_overhead_mb(route):
    return 1024 if route == "android-emulator-kvm" else 256

def emulation_admission_verdict(emu, host_ram_mb, host_vcpu,
                                guest_pss_mb=None, queued_ram_mb=0):
    """Guest-RAM/PSS-first admission (#552): declared guest RAM
    plus host overhead (and already-queued RAM) must fit the
    host budget; measured guest PSS must not exceed declared
    guest RAM. Every refusal is named, never a silent queue."""
    ram = int(emu["resources"]["ram_mb"])
    out = []
    if guest_pss_mb is not None and guest_pss_mb > ram:
        out.append("admission-pss-exceeds-guest-ram")
    if ram + _emu_overhead_mb(emu["route"]) + queued_ram_mb \
            > host_ram_mb * 3 // 4:
        out.append("admission-ram-insufficient")
    if int(emu["resources"]["vcpu"]) > host_vcpu:
        out.append("admission-vcpu-insufficient")
    return out

def emulation_admission_queue(requests, host_ram_mb, host_vcpu):
    """FIFO admission queue (#552): admit in order while guest
    RAM/PSS + overhead fits the budget; the first request that
    does not fit queues by name and nothing behind it jumps the
    queue. Queued is a verdict with a position, never dropped."""
    budget = host_ram_mb * 3 // 4
    used_ram = used_vcpu = 0
    out, queued = [], 0
    for req in requests:
        need = max(int(req["ram_mb"]), int(req.get("pss_mb") or 0)) \
            + _emu_overhead_mb(req.get("route", ""))
        fits = not queued and used_ram + need <= budget \
            and used_vcpu + int(req["vcpu"]) <= host_vcpu
        if fits:
            used_ram += need; used_vcpu += int(req["vcpu"])
            out.append({"name": req["name"], "verdict": "admitted",
                        "position": 0})
        else:
            queued += 1
            out.append({"name": req["name"],
                        "verdict": "admission-queued-ram",
                        "position": queued})
    return out

def emulation_retry_allowed(stage, attempt):
    """Retry-failed-starts only (#552): a start that never came
    up may retry (max 3 attempts); a started guest, probe,
    admission, install or control failure never retries."""
    return stage == "start" and attempt < 3

def emulation_loop_verdicts(alive, beats, now_s, bound_s):
    """Silence/death of emulator, guest, logcat and screen loops
    named by verdict, never masked (#552): death outranks
    silence for the same loop; healthy loops never hide a dead
    or silent one."""
    out = []
    for loop in EMULATION_LOOPS:
        if not alive.get(loop):
            out.append(loop + "-died")
        elif now_s - beats.get(loop, 0.0) > bound_s:
            out.append(loop + "-silent")
    return out

def emulation_guest_verdict(route, ev):
    out = []
    for key, name in (
            ("probe_failures", "probe-failed"),
            ("admission_failures", "admission-failed")):
        if ev.get(key):
            out.append(name + ":" + ",".join(ev[key]))
    for key, name in (
            ("install_ok", "install-failed"),
            ("launch_ok", "launch-failed"),
            ("boot_completed", "boot-completed-missing"),
            ("snapshot_ok", "snapshot-failed"),
            ("input_ack", "input-ack-missing"),
            ("unauth_rejected", "unauth-not-rejected"),
            ("grafana_readback", "grafana-readback-missing"),
            ("guest_alive", "guest-died")):
        if not ev.get(key):
            out.append(name)
    if ev.get("first_frame_bytes", 0) < 1000:
        out.append("first-frame-missing")
    if ev.get("screenshot_bytes", 0) < 1000:
        out.append("screenshot-missing")
    if not ev.get("logcat_lines"):
        out.append("logcat-missing")
    if not ev.get("kernel_lines"):
        out.append("kernel-log-missing")
    if not ev.get("control_acks"):
        out.append("control-ack-missing")
    if ev.get("timed_out"):
        out.append("boot-timeout")
    out += ev.get("loop_failures", [])
    out += ev.get("monitor_failures", [])
    if ev.get("pss_required"):
        if ev.get("pss_mb") is None:
            out.append("admission-pss-unmeasured")
        elif ev["pss_mb"] > ev.get("ram_mb", 0):
            out.append("admission-pss-exceeds-guest-ram")
    if ev.get("killed"):
        out.append("controller-killed")
    if ev.get("stability_window_s"):
        window = int(ev["stability_window_s"])
        interval = 30 if window >= 300 else max(5, window // 6)
        if ev.get("stability_probes", 0) < max(
                2, window // interval):
            out.append("stability-probes-missing")
        if ev.get("anr_count"):
            out.append("stability-anr")
        if ev.get("responsive_failures"):
            out.append("stability-unresponsive")
        if not ev.get("logcat_ok", True):
            out.append("logcat-stopped")
    out += ["teardown-leak:" + leak
            for leak in ev.get("teardown_leaks", [])]
    if not ev.get("credential_destroyed", True):
        out.append("credential-not-destroyed")
    if ev.get("guest_liveness", "alive") != "alive":
        out.append("guest-silent")
    if ev.get("screen_latency_ms", 0) > ev.get(
            "screen_latency_bound_ms", 1 << 62):
        out.append("screen-latency-exceeded")
    return list(dict.fromkeys(out))

def emulation_control_parse(emu, serial, line, secret, seen):
    parts = line.strip().split(" ", 2)
    if not secret:
        return "control-secret-missing", None, ""
    if len(parts) < 3 or not parts[2]:
        return "control-malformed", None, ""
    nonce, mac, cmd = parts
    want = hmac.new(secret.encode(), f"{nonce} {cmd}".encode(),
                    hashlib.sha256).hexdigest()
    if mac == "-":
        return "control-unauthenticated", None, nonce
    if not hmac.compare_digest(mac, want):
        return "control-wrong-credential", None, nonce
    if nonce in seen:
        return "control-replay", None, nonce
    seen.add(nonce)
    words = cmd.split(" ")
    verb, args = words[0], words[1:]
    adb = ["adb", "-s", serial]
    disp = emu["resources"]["display"]
    if verb == "tap" and len(args) == 2 and all(
            a.isdigit() for a in args):
        if int(args[0]) >= disp["width"] or \
                int(args[1]) >= disp["height"]:
            return "control-input-out-of-bounds", None, nonce
        return "control-ack-tap", adb + ["shell", "input", "tap",
                                         args[0], args[1]], nonce
    if verb == "type" and args:
        return "control-ack-type", adb + [
            "shell", "input", "text",
            " ".join(args).replace(" ", "%s")], nonce
    if verb == "key" and len(args) == 1:
        return "control-ack-key", adb + ["shell", "input",
                                         "keyevent", args[0]], nonce
    if verb == "screenshot" and not args:
        return "control-ack-screenshot", adb + [
            "exec-out", "screencap", "-p"], nonce
    if verb == "shell" and args:
        return "control-ack-shell", adb + ["shell"] + args, nonce
    if verb == "root-shell" and args:
        return "control-ack-root-shell", adb + [
            "shell", "su", "0"] + args, nonce
    if verb == "kill-guest" and not args:
        return "control-ack-kill-guest", None, nonce
    if verb == "restart-guest" and not args:
        return "control-ack-restart-guest", None, nonce
    if verb == "quit" and not args:
        return "control-ack-quit", None, nonce
    if verb == "probe" and not args:
        return "control-ack-probe", None, nonce
    if verb in ("tap", "type", "key", "screenshot", "shell",
                  "root-shell", "kill-guest", "restart-guest",
                  "quit", "probe"):
        return "control-malformed", None, nonce
    return "control-unknown-command", None, nonce

def _emu_probe(route, runner, emit):
    if route == "android-emulator-kvm":
        facts = {
            "kvm_device": runner(["test", "-e", "/dev/kvm"])[0] == 0,
            "kvm_writable": runner(["test", "-w", "/dev/kvm"])[0] == 0,
            "kvm_accel": runner(["emulator", "-accel-check"])[0] == 0}
    else:
        facts = {
            "arch": runner(["uname", "-m"])[1].decode(
                "utf-8", "replace").strip(),
            "binder_module": runner(
                ["sudo", "modprobe", "binder_linux",
                 "devices=binder,hwbinder,vndbinder"])[0] == 0,
            "binderfs": runner(
                ["sudo", "mkdir", "-p", "/dev/binderfs"])[0] == 0
                and runner(["sudo", "mount", "-t", "binder",
                            "binder", "/dev/binderfs"])[0] == 0,
            "privileged": runner(
                ["docker", "info", "--format",
                 "{{.ServerVersion}}"])[0] == 0}
    failures = emulation_probe_verdict(route, facts)
    emit("emulator", f"EMU route={route} phase=probe "
         f"verdict={'pass' if not failures else 'fail'} "
         f"failures={','.join(failures) or 'none'}")
    return failures

def _emu_wait_boot(emu, plan, runner, proc, sleep, now, emit):
    deadline = now() + int(emu["boot"]["boot_timeout_s"])
    while True:
        rc, out = runner(["adb", "-s", plan["serial"], "shell",
                          "getprop", "sys.boot_completed"])
        if rc == 0 and out.decode("utf-8", "replace").strip() == "1":
            return True, False, True
        alive = proc.poll() is None if proc is not None else \
            runner(["docker", "inspect", "-f", "{{.State.Running}}",
                    "emu-redroid"])[0] == 0
        if not alive:
            return False, False, False
        if now() >= deadline:
            return False, True, alive
        sleep(2)

def _emu_stop(proc):
    """Terminate guest host process; kill if it ignores SIGTERM
    (emulator snapshot shutdown can exceed 30s, named not raised)."""
    proc.terminate()
    try:
        proc.wait(timeout=30)
    except Exception:
        proc.kill(); proc.wait()


def emulation_stability(emu, serial, runner, proc, sleep, now,
                        emit):
    """REQ-067 (#553): responsive/no-ANR probes over the declared
    stability window. Each probe: boot_completed still 1, UI input
    acked, logcat readable and ANR-free. Guest death, logcat stop,
    unresponsiveness and ANR are counted by name, never masked;
    death stops the window early instead of waiting it out."""
    window = int(emu["boot"]["stability_window_s"])
    interval = 30 if window >= 300 else max(5, window // 6)
    disp = emu["resources"]["display"]
    out = {"probes": 0, "anr_count": 0, "responsive_failures": 0,
           "guest_alive": True, "logcat_ok": True,
           "window_s": window}
    emit("emulator", f"EMU route={emu['route']} "
         f"phase=stability-start window_s={window} "
         f"interval_s={interval}")
    deadline = now() + window
    while True:
        out["probes"] += 1
        if proc is not None and proc.poll() is not None:
            out["guest_alive"] = False
            break
        rc, prop = runner(["adb", "-s", serial, "shell",
                           "getprop", "sys.boot_completed"])
        if rc != 0 or prop.decode(
                "utf-8", "replace").strip() != "1":
            out["guest_alive"] = False
            break
        if runner(["adb", "-s", serial, "shell", "input", "tap",
                   str(disp["width"] // 2),
                   str(disp["height"] // 2)])[0] != 0:
            out["responsive_failures"] += 1
        rc, frame = runner(["adb", "-s", serial, "exec-out",
                            "screencap", "-p"])
        if rc != 0 or len(frame) < 1000 or \
                not frame.startswith(b"\x89PNG"):
            out["responsive_failures"] += 1
        rc, logcat = runner(["adb", "-s", serial, "shell",
                             "logcat", "-d", "-t", "100"])
        text = logcat.decode("utf-8", "replace") if rc == 0 else ""
        if rc != 0 or not text.strip():
            out["logcat_ok"] = False
        if "ANR in" in text or "am_anr" in text:
            out["anr_count"] += 1
        if now() >= deadline:
            break
        sleep(min(interval, deadline - now()))
    emit("emulator", f"EMU route={emu['route']} phase=stability "
         f"probes={out['probes']} anr_count={out['anr_count']} "
         f"responsive_failures={out['responsive_failures']} "
         f"guest_alive={str(out['guest_alive']).lower()} "
         f"logcat_ok={str(out['logcat_ok']).lower()} "
         f"window_s={window}")
    return out

def emulation_negative_set(emu, secret):
    """REQ-067 (#553): made-to-fail negative set, each case rejected
    by its own name through the same validator/verdict/probe/parse
    code the live run uses; a case that stops rejecting is named
    not-rejected, never passed."""
    import copy
    out = []
    for case, mutate in (
            ("bad-route", lambda e: e.update(
                enabled=False, route="blood")),
            ("bad-arch", lambda e: e.update(
                host_arch="arm64", guest_arch="arm64"))):
        bad = copy.deepcopy(emu); mutate(bad)
        try:
            _validate_emulation({"emulation": bad})
            out.append((case, "not-rejected"))
        except RuntimeError as e:
            out.append((case, str(e).split()[1]))
    probe = emulation_probe_verdict(
        "android-emulator-kvm",
        {"kvm_device": True, "kvm_writable": True,
         "kvm_accel": False})
    out.append(("probe-failure", probe[0]))
    clock = {"t": 0.0}
    def _sleep(seconds):
        clock["t"] += seconds
    decl = copy.deepcopy(emu)
    decl["boot"]["stability_window_s"] = 60
    killed = emulation_stability(
        decl, "emulator-5554",
        lambda cmd, timeout=None: (1, b"device offline"),
        None, _sleep, lambda: clock["t"], lambda s, line: None)
    out.append(("guest-kill",
                "guest-died" if not killed["guest_alive"]
                else "not-rejected"))
    def _nolog(cmd, timeout=None):
        if "logcat" in cmd:
            return 1, b"logcat read failure"
        if "getprop" in cmd:
            return 0, b"1\n"
        return 0, b"OK\n"
    stopped = emulation_stability(
        decl, "emulator-5554", _nolog, None, _sleep,
        lambda: clock["t"], lambda s, line: None)
    out.append(("logcat-stop",
                "logcat-stopped" if not stopped["logcat_ok"]
                else "not-rejected"))
    for case, frame in (
            ("unauthenticated", "n0 - tap 10 10"),
            ("wrong-credential", "n1 " + hmac.new(
                b"wrong-secret", b"n1 tap 10 10",
                hashlib.sha256).hexdigest() + " tap 10 10")):
        name, _argv, _nonce = emulation_control_parse(
            emu, "emulator-5554", frame, secret, set())
        out.append((case, name))
    return out

def emulation_negatives_cli(argv, env):
    cfg = load_config(argv[0]) if argv else CONFIG
    secret = env.get("EMULATION_GUEST_SECRET", "")
    if not secret:
        print("REJECT control-secret-missing "
              "ref=EMULATION_GUEST_SECRET", flush=True)
        return 1
    negatives = emulation_negative_set(cfg["emulation"], secret)
    for case, name in negatives:
        print(f"NEGATIVE case={case} rejected={name}", flush=True)
    ok = all(name != "not-rejected" for _case, name in negatives)
    print(f"NEGATIVES verdict={'pass' if ok else 'fail'} "
          f"cases={len(negatives)}", flush=True)
    return 0 if ok else 1
def _emu_pss_mb(runner, serial):
    """Measured guest PSS (MiB) from dumpsys meminfo, or None.
    Only a real PSS figure counts: 'used pss' / TOTAL PSS;
    global Used RAM is not PSS and never masquerades as it."""
    rc, out = runner(["adb", "-s", serial, "shell", "dumpsys",
                      "meminfo"])
    if rc != 0:
        return None
    text = out.decode("utf-8", "replace")
    m = re.search(r"([\d,]+)K used pss", text) or \
        re.search(r"TOTAL PSS:\s*([\d,]+)", text)
    return int(m.group(1).replace(",", "")) // 1024 if m else None

def _emu_loop_check(route, serial, runner, proc, beats, now):
    """Probe emulator/guest/logcat/screen loops now (#552):
    each loop's death or silence is named, never masked by a
    healthy neighbour. Returns (verdicts, guest_alive)."""
    if route == "android-emulator-kvm":
        emulator_alive = proc is not None and proc.poll() is None
    else:
        emulator_alive = runner(
            ["docker", "inspect", "-f", "{{.State.Running}}",
             "emu-redroid"])[0] == 0
    rc, out = runner(["adb", "-s", serial, "shell", "getprop",
                      "sys.boot_completed"])
    guest_alive = rc == 0 and \
        out.decode("utf-8", "replace").strip() == "1"
    rc, out = runner(["adb", "-s", serial, "shell", "logcat",
                      "-d", "-t", "5"])
    logcat_alive = rc == 0
    if logcat_alive and out.decode(
            "utf-8", "replace").strip():
        beats["logcat"] = now()
    rc, out = runner(["adb", "-s", serial, "exec-out",
                      "screencap", "-p"])
    screen_alive = rc == 0
    if screen_alive and out.startswith(b"\x89PNG"):
        beats["screen"] = now()
    if emulator_alive:
        beats["emulator"] = now()
    if guest_alive:
        beats["guest"] = now()
    alive = {"emulator": emulator_alive, "guest": guest_alive,
             "logcat": logcat_alive, "screen": screen_alive}
    return emulation_loop_verdicts(alive, beats, now(), 30), \
        guest_alive

def emulation_run(emu, secret, runner, spawn, emit, control_lines,
                  sleep, now, host_ram_mb, host_vcpu, readback,
                  frame_sink=None):
    plan = emulation_route_plan(emu)
    route, serial = plan["route"], plan["serial"]
    ev = {"route": route, "probe_failures": [],
          "admission_failures": [], "install_ok": False,
          "launch_ok": False, "boot_completed": False,
          "snapshot_ok": True, "first_frame_bytes": 0,
          "screenshot_bytes": 0, "input_ack": False,
          "logcat_lines": 0, "kernel_lines": 0, "control_acks": 0,
          "unauth_rejected": False, "grafana_readback": False,
          "guest_alive": True, "timed_out": False,
          "teardown_leaks": [], "cold_boot_s": None,
          "stability_window_s": int(
              emu["boot"]["stability_window_s"]),
          "stability_probes": 0, "anr_count": 0,
          "responsive_failures": 0, "logcat_ok": True,
          "warm_boot_s": None, "credential_destroyed": False,
          "monitors": list(EMULATION_MONITORS),
          "monitor_failures": emulation_monitor_verdict(
              list(EMULATION_MONITORS)),
          "ram_mb": plan["ram_mb"], "pss_mb": None,
          "pss_required": False, "start_attempts": 0,
          "loop_failures": [], "killed": False,
          "quit_acked": False, "teardown_reason": None,
          "overlay_discarded": False, "tunnel_closed": False,
          "guest_liveness": "silent", "screen_latency_ms": 0,
          "screen_latency_bound_ms": int(
              emu["control"]["screen_latency_bound_ms"])}
    proc = None
    beats = {loop: now() for loop in EMULATION_LOOPS}
    last_guest_evidence = None
    emit("emulator", f"EMU route={route} phase=monitors count=2 "
         f"monitors={','.join(EMULATION_MONITORS)} "
         "controlled=emulation-controller")
    try:
        ev["probe_failures"] = _emu_probe(route, runner, emit)
        ev["admission_failures"] = emulation_admission_verdict(
            emu, host_ram_mb, host_vcpu)
        emit("emulator", f"EMU route={route} phase=admission "
             f"ram_mb={plan['ram_mb']} pss_mb=pending "
             f"verdict={'pass' if not ev['admission_failures'] else 'fail'} "
             f"failures={','.join(ev['admission_failures']) or 'none'}")
        if ev["probe_failures"] or ev["admission_failures"]:
            raise RuntimeError("emu-preflight-failed")
        ev["install_ok"] = True
        for cmd in plan["install_cmds"]:
            rc, out = runner(cmd, timeout=int(
                emu["boot"]["install_timeout_s"]))
            if rc != 0:
                ev["install_ok"] = False
                detail = out.decode("utf-8", "replace").strip()
                detail = detail.splitlines()[-1][:300] \
                    if detail else "no-output"
                emit("emulator", f"EMU route={route} "
                     f"phase=install-failed cmd={' '.join(cmd)} "
                     f"rc={rc} detail={detail}")
                break
        if not ev["install_ok"]:
            raise RuntimeError("emu-install-failed")
        emit("emulator", f"EMU route={route} phase=install "
             f"image={plan['image_ref']} verdict=pass")
        started = now()
        # Retry-failed-starts only (#552): a start that never
        # came up retries; once started, boot/control failures
        # are verdicted, never retried into a mask.
        while True:
            ev["start_attempts"] += 1
            if route == "android-emulator-kvm":
                try:
                    proc = spawn(plan["launch_cmd"])
                except OSError:
                    proc = None
                ev["launch_ok"] = proc is not None and \
                    proc.poll() is None
            else:
                container_started = runner(plan["launch_cmd"])[0] == 0
                # retry-failed-starts only: a started container
                # whose adb connect fails is a started guest,
                # verdicted launch-failed, never retried
                ev["launch_ok"] = container_started and \
                    runner(["adb", "connect", serial])[0] == 0
                if container_started and not ev["launch_ok"]:
                    ev["start_attempts"] = 3
            emit("emulator", f"EMU route={route} phase=start "
                 f"attempt={ev['start_attempts']} "
                 f"verdict={'pass' if ev['launch_ok'] else 'fail'}")
            if ev["launch_ok"] or not emulation_retry_allowed(
                    "start", ev["start_attempts"]):
                break
            if proc is not None and proc.poll() is None:
                _emu_stop(proc)
            sleep(2)
        if not ev["launch_ok"]:
            raise RuntimeError("emu-launch-failed")
        booted, ev["timed_out"], ev["guest_alive"] = _emu_wait_boot(
            emu, plan, runner, proc, sleep, now, emit)
        ev["boot_completed"] = booted
        ev["cold_boot_s"] = round(now() - started, 3)
        emit("emulator", f"EMU route={route} phase=boot "
             f"boot_completed={str(booted).lower()} "
             f"cold_boot_s={ev['cold_boot_s']}")
        if not booted:
            raise RuntimeError("emu-boot-failed")
        beats["emulator"] = beats["guest"] = now()
        last_guest_evidence = now()
        rc, shot = runner(["adb", "-s", serial, "exec-out",
                           "screencap", "-p"])
        ev["first_frame_bytes"] = len(shot) if rc == 0 and \
            shot.startswith(b"\x89PNG") else 0
        if ev["first_frame_bytes"]:
            beats["screen"] = now()
        disp = plan["display"]
        ev["input_ack"] = runner(
            ["adb", "-s", serial, "shell", "input", "tap",
             str(disp["width"] // 2),
             str(disp["height"] // 2)])[0] == 0 and runner(
            ["adb", "-s", serial, "shell", "input", "keyevent",
             "HOME"])[0] == 0
        emit("emulator", f"EMU route={route} phase=first-frame "
             f"bytes={ev['first_frame_bytes']} "
             f"input_ack={str(ev['input_ack']).lower()}")
        if route == "android-emulator-kvm" and \
                emu["snapshot"]["mode"] == "quick-boot":
            snap_started = now()
            saved = runner(["adb", "-s", serial, "emu", "avd",
                            "snapshot", "save",
                            emu["snapshot"]["name"]])[0] == 0
            runner(plan["teardown_cmd"])
            _emu_stop(proc)
            try:
                proc = spawn(plan["warm_cmd"])
            except OSError:
                proc = None
            booted, timed_out, alive = (False, False, False) \
                if proc is None else _emu_wait_boot(
                    emu, plan, runner, proc, sleep, now, emit)
            ev["snapshot_ok"] = saved and booted
            ev["timed_out"] = ev["timed_out"] or timed_out
            ev["guest_alive"] = alive
            ev["boot_completed"] = booted
            ev["warm_boot_s"] = round(now() - snap_started, 3)
            emit("emulator", f"EMU route={route} phase=snapshot "
                 f"key={plan['snapshot_key']} "
                 f"saved={str(saved).lower()} "
                 f"warm_boot_s={ev['warm_boot_s']}")
            if not ev["snapshot_ok"]:
                raise RuntimeError("emu-snapshot-failed")
            beats["emulator"] = beats["guest"] = now()
        ev["pss_required"] = True
        ev["pss_mb"] = _emu_pss_mb(runner, serial)
        pss_fail = emulation_admission_verdict(
            emu, host_ram_mb, host_vcpu,
            guest_pss_mb=ev["pss_mb"])
        emit("emulator", f"EMU route={route} phase=admission "
             f"ram_mb={plan['ram_mb']} pss_mb={ev['pss_mb']} "
             f"verdict={'pass' if not pss_fail else 'fail'} "
             f"failures={','.join(pss_fail) or 'none'}")
        rc, shot = runner(["adb", "-s", serial, "exec-out",
                           "screencap", "-p"])
        ev["screenshot_bytes"] = len(shot) if rc == 0 and \
            shot.startswith(b"\x89PNG") else 0
        if ev["screenshot_bytes"]:
            beats["screen"] = now()
        emit("emulator", f"EMU route={route} phase=screenshot "
             f"bytes={ev['screenshot_bytes']} "
             f"mode={plan['screenshot_mode']}")
        rc, logcat = runner(["adb", "-s", serial, "shell",
                             "logcat", "-d", "-t", "50"])
        lines = logcat.decode("utf-8", "replace").splitlines() \
            if rc == 0 else []
        for line in lines[-50:]:
            emit("guest-logcat", "logcat: " + line[:500])
        ev["logcat_lines"] = len(lines)
        if lines:
            beats["logcat"] = now()
        rc, kernel = runner(["adb", "-s", serial, "shell",
                             "dmesg"])
        klines = kernel.decode("utf-8", "replace").splitlines() \
            if rc == 0 else []
        if not klines:
            klines = [runner(["uname", "-a"])[1].decode(
                "utf-8", "replace").strip()]
        for line in klines[-20:]:
            emit("guest-kernel", "kernel: " + line[:500])
        ev["kernel_lines"] = len(klines)
        stab = emulation_stability(
            emu, serial, runner, proc, sleep, now, emit)
        ev["stability_probes"] = stab["probes"]
        ev["anr_count"] = stab["anr_count"]
        ev["responsive_failures"] = stab["responsive_failures"]
        ev["logcat_ok"] = stab["logcat_ok"]
        ev["guest_alive"] = ev["guest_alive"] and \
            stab["guest_alive"]
        last_guest_evidence = now()
        seen = set()
        for raw in control_lines:
            if not raw.strip():
                continue
            name, argv, _nonce = emulation_control_parse(
                emu, serial, raw, secret, seen)
            emit("emulator", f"EMU route={route} phase=control "
                 f"ack={name}")
            if name in ("control-unauthenticated",
                        "control-wrong-credential",
                        "control-replay"):
                ev["unauth_rejected"] = True
            if name.startswith("control-ack-"):
                ok = True
                if name == "control-ack-kill-guest":
                    runner(plan["teardown_cmd"])
                    if route == "android-emulator-kvm" \
                            and proc is not None:
                        _emu_stop(proc)
                    ev["guest_alive"] = False
                elif name == "control-ack-restart-guest":
                    if route == "android-emulator-kvm":
                        try:
                            proc = spawn(plan["launch_cmd"])
                        except OSError:
                            proc = None
                        ok = proc is not None
                    else:
                        ok = runner(plan["launch_cmd"])[0] == 0 \
                            and runner(
                                ["adb", "connect", serial])[0] == 0
                    if ok:
                        booted, timed_out, alive = _emu_wait_boot(
                            emu, plan, runner, proc, sleep, now,
                            emit)
                        ok = booted
                        ev["guest_alive"] = alive
                        ev["boot_completed"] = booted
                elif argv is not None:
                    shot_started = now()
                    crc, cout = runner(argv)
                    ok = crc == 0
                    if name == "control-ack-root-shell" and not ok:
                        # ATD/redroid root route: adb root, then the
                        # same command in the root shell
                        runner(["adb", "-s", serial, "root"])
                        crc, cout = runner(
                            ["adb", "-s", serial, "shell"]
                            + argv[6:])
                        ok = crc == 0
                    if name == "control-ack-screenshot" and ok:
                        frame = cout if cout.startswith(
                            b"\x89PNG") else b""
                        ev["screenshot_bytes"] = len(frame)
                        latency_ms = int(round(
                            (now() - shot_started) * 1000))
                        ev["screen_latency_ms"] = latency_ms
                        width = height = 0
                        if len(frame) >= 24 and \
                                frame[12:16] == b"IHDR":
                            width = int.from_bytes(
                                frame[16:20], "big")
                            height = int.from_bytes(
                                frame[20:24], "big")
                        bound = ev["screen_latency_bound_ms"]
                        emit("emulator",
                             f"EMU route={route} "
                             f"phase=screen-frame format=png "
                             f"bytes={len(frame)} width={width} "
                             f"height={height} sha256="
                             f"{hashlib.sha256(frame).hexdigest()} "
                             f"latency_ms={latency_ms} "
                             f"bound_ms={bound} verdict="
                             f"{'pass' if latency_ms <= bound else 'fail'}")
                        if frame_sink is not None and frame:
                            frame_sink(_nonce, frame)
                if ok:
                    ev["control_acks"] += 1
                    beats["emulator"] = beats["guest"] = now()
                    if name not in ("control-ack-quit",
                                    "control-ack-kill-guest"):
                        last_guest_evidence = now()
            if name == "control-ack-probe":
                verdicts, alive = _emu_loop_check(
                    route, serial, runner, proc, beats, now)
                ev["loop_failures"] = verdicts
                ev["guest_alive"] = alive
                emit("emulator", f"EMU route={route} phase=loops "
                     f"verdicts={','.join(verdicts) or 'none'}")
            if name == "control-ack-quit":
                ev["quit_acked"] = True
                break
        if ev["boot_completed"]:
            verdicts, alive = _emu_loop_check(
                route, serial, runner, proc, beats, now)
            ev["loop_failures"] = verdicts
            ev["guest_alive"] = alive
            emit("emulator", f"EMU route={route} phase=loops "
                 f"verdicts={','.join(verdicts) or 'none'}")
    except (KeyboardInterrupt, SystemExit):
        ev["killed"] = True
    except RuntimeError:
        pass
    finally:
        # Teardown on normal/failure/kill (#552): discard the
        # overlay, destroy the guest credential, close the
        # tunnel; every leak is verdicted by name.
        ev["teardown_reason"] = "kill" if ev["killed"] else (
            "normal" if ev["quit_acked"] and
            not ev["loop_failures"] else "failure")
        if route == "android-emulator-kvm":
            runner(plan["teardown_cmd"])
            if proc is not None:
                _emu_stop(proc)
                if proc.poll() is None:
                    ev["teardown_leaks"].append(
                        "emulator-process-alive")
            snap = emu["snapshot"]["name"]
            rc, out = runner(["bash", "-c",
                              "rm -rf \"$HOME/.android/avd/"
                              f"emu.avd/snapshots/{snap}\"; "
                              "find \"$HOME/.android/avd\" "
                              "-name '*.qcow2' -delete "
                              "2>/dev/null; "
                              "test -z \"$(find "
                              "\"$HOME/.android/avd\" "
                              "-name '*.qcow2' -print -quit "
                              "2>/dev/null)\" && "
                              f"test ! -e \"$HOME/.android/avd/"
                              f"emu.avd/snapshots/{snap}\""])
            ev["overlay_discarded"] = rc == 0
            if not ev["overlay_discarded"]:
                ev["teardown_leaks"].append("overlay-alive")
        else:
            runner(["docker", "rm", "-f", "-v", "emu-redroid"])
            if runner(["docker", "inspect", "emu-redroid"])[0] == 0:
                ev["teardown_leaks"].append("container-alive")
                ev["teardown_leaks"].append("overlay-alive")
            else:
                ev["overlay_discarded"] = True
        runner(["adb", "disconnect", serial])
        rc, out = runner(["adb", "forward", "--list"])
        ev["tunnel_closed"] = serial not in out.decode(
            "utf-8", "replace")
        if not ev["tunnel_closed"]:
            ev["teardown_leaks"].append("tunnel-alive")
        old_secret = secret
        secret = hashlib.sha256(os.urandom(32)).hexdigest()
        mac = hmac.new(old_secret.encode(), b"n0 quit",
                       hashlib.sha256).hexdigest()
        ev["credential_destroyed"] = bool(old_secret) and \
            emulation_control_parse(
                emu, serial, f"n0 {mac} quit", secret,
                set())[0] in ("control-unauthenticated",
                              "control-wrong-credential")
        secret = ""
        if not ev["credential_destroyed"]:
            ev["teardown_leaks"].append("credential-alive")
        ev["teardown_line"] = (
             f"EMU route={route} phase=teardown "
             f"reason={ev['teardown_reason']} "
             f"overlay={'discarded' if ev['overlay_discarded'] else 'alive'} "
             f"credential={'destroyed' if ev['credential_destroyed'] else 'alive'} "
             f"tunnel={'closed' if ev['tunnel_closed'] else 'alive'} "
             f"leaks={','.join(ev['teardown_leaks']) or 'none'}")
        emit("emulator", ev["teardown_line"])
    bound_s = int(emu["boot"]["guest_silence_bound_s"])
    age_s = None if last_guest_evidence is None else round(
        now() - last_guest_evidence, 3)
    ev["guest_liveness"] = "alive" if (
        ev["guest_alive"] and age_s is not None
        and age_s <= bound_s) else "silent"
    emit("emulator", f"EMU route={route} phase=guest-liveness "
         f"verdict={ev['guest_liveness']} age_s={age_s} "
         f"bound_s={bound_s} stream_heartbeat=separate")
    emit("emulator", f"EMU route={route} phase=credential "
         f"destroyed={str(ev['credential_destroyed']).lower()} "
         f"ref=EMULATION_GUEST_SECRET")
    ev["grafana_readback"] = True
    ev["failures"] = emulation_guest_verdict(route, ev)
    line = (f"EMU-VERDICT route={route} "
            f"verdict={'pass' if not ev['failures'] else 'fail'} "
            f"failures={','.join(ev['failures']) or 'none'} "
            f"cold_boot_s={ev['cold_boot_s']} "
            f"warm_boot_s={ev['warm_boot_s']} "
            f"control_acks={ev['control_acks']} "
            f"pss_mb={ev['pss_mb']} "
            f"teardown={ev['teardown_reason']} "
            f"leaks={','.join(ev['teardown_leaks']) or 'none'} "
            f"screenshot_bytes={ev['screenshot_bytes']} "
            f"stability_window_s={ev['stability_window_s']} "
            f"stability_probes={ev['stability_probes']} "
            f"anr_count={ev['anr_count']}")
    ev["verdict_line"] = line
    emit("emulator", line)
    if not (readback(line) and readback(ev["teardown_line"])):
        ev["grafana_readback"] = False
        ev["failures"] = emulation_guest_verdict(route, ev)
        emit("emulator", f"EMU route={route} phase=grafana "
             "readback=missing")
    else:
        emit("emulator", f"EMU route={route} phase=grafana "
             "readback=exact")
    return ev


def emulation_route_cli(argv, env, runner=None, spawn=None,
                        emit=None, readback=None,
                        control_lines=None, sleep=None, now=None):
    cfg = load_config(argv[0]) if argv else CONFIG
    emu = cfg["emulation"]
    secret = env.get("EMULATION_GUEST_SECRET", "")
    if not secret:
        print("REJECT control-secret-missing "
              "ref=EMULATION_GUEST_SECRET", flush=True)
        return 1
    wtoken = env.get("LOKI_WRITE_TOKEN", "")
    rtoken = env.get("LOKI_READ_TOKEN", "")
    if env.get("REQUIRE_GRAFANA") == "1" and not (wtoken and rtoken):
        print("REJECT grafana-token-missing", flush=True)
        return 1
    if runner is None:
        def runner(cmd, timeout=None):
            try:
                done = subprocess.run(cmd, capture_output=True,
                                      timeout=timeout or 300)
            except OSError as e:
                return 127, str(e).encode()
            out = done.stdout if "screencap" in cmd else \
                done.stdout + done.stderr
            return done.returncode, out
    if spawn is None:
        def spawn(cmd):
            log = open("/tmp/emu-host.log", "ab")
            return subprocess.Popen(cmd, stdout=log,
                                    stderr=subprocess.STDOUT)
    if emit is None:
        def emit(source, line):
            print(f"[{source}] {line}", flush=True)
            if wtoken:
                push(source, f"{line} run={RUN} mono=0", wtoken)
    if readback is None:
        def readback(line):
            if not rtoken:
                return env.get("REQUIRE_GRAFANA") != "1"
            for _attempt in range(7):
                landed = {v[1] for v in query(
                    "emulator", rtoken, run=RUN)}
                guest = {src: [v[1] for v in
                               query(src, rtoken, run=RUN)]
                         for src in ("guest-kernel",
                                     "guest-logcat")}
                if f"{line} run={RUN} mono=0" in landed and \
                        any(l.startswith("kernel: ")
                            for l in guest["guest-kernel"]) and \
                        any(l.startswith("logcat: ")
                            for l in guest["guest-logcat"]):
                    return True
                time.sleep(5)
            return False
    fifo = None
    if control_lines is None:
        fifo_path = env.get("EMU_CONTROL_FIFO", "")
        fifo = open(fifo_path) if fifo_path else sys.stdin
        control_lines = fifo
    host_ram = os.sysconf("SC_PAGE_SIZE") * \
        os.sysconf("SC_PHYS_PAGES") // (1024 * 1024)
    # Kill teardown (#552): SIGTERM/SIGINT raise into
    # emulation_run, whose finally discards overlay, destroys
    # the guest credential and closes the tunnel by verdict.
    def _kill(signum, frame):
        raise KeyboardInterrupt
    old_handlers = {}
    try:
        for sig in (signal.SIGTERM, signal.SIGINT):
            old_handlers[sig] = signal.signal(sig, _kill)
    except (ValueError, OSError):
        old_handlers = {}
    def frame_sink(nonce, frame):
        print(f"EMU-FRAME nonce={nonce} bytes={len(frame)} "
              f"sha256={hashlib.sha256(frame).hexdigest()} "
              f"data_b64={base64.b64encode(frame).decode()}",
              flush=True)
    try:
        ev = emulation_run(
            emu, secret, runner=runner, spawn=spawn, emit=emit,
            control_lines=control_lines,
            sleep=sleep or time.sleep, now=now or time.monotonic,
            host_ram_mb=host_ram, host_vcpu=os.cpu_count() or 1,
            readback=readback, frame_sink=frame_sink)
    except RuntimeError as e:
        print(e, flush=True)
        return 1
    finally:
        for sig, handler in old_handlers.items():
            signal.signal(sig, handler)
        env.pop("EMULATION_GUEST_SECRET", None)
        env.pop("EMULATION_GUEST_SECRET", None)
        os.environ.pop("EMULATION_GUEST_SECRET", None)
        if fifo is not None and fifo is not sys.stdin:
            fifo.close()
    return 0 if not ev["failures"] else 1


# REQ-067 (#555) TPKG-EMU-09 blood-spike route: bloodsim beta,
# x86_64 spike only, never default/arm64, alpha/beta watch class.
# Launcher drives the pinned binary over MCP against real APKs;
# unique-string UI + tap/type state + semantic screenshot digest
# are required, bloodsim-test PASS alone never passes, and the
# empty/broken/wrong false-pass set must reject by name.
BLOOD_SPIKE_TAG = "v0.7.0-beta.2"
BLOOD_SPIKE_SHA256 = (
    "f37e5f061d64fe630a7bceed010fc9bfbc442b43c01d593e3f7876c2bff5947d")

def blood_spike_preflight(decl):
    """Reject by name before launch: disabled/other route, non-x86_64
    arch, unpinned image version. Never false-pass."""
    if not decl or decl.get("enabled") is not True or \
            decl.get("route") != "blood-spike":
        raise RuntimeError(
            "REJECT blood-spike-route-not-enabled "
            f"route={(decl or {}).get('route')!r} "
            f"enabled={(decl or {}).get('enabled')!r}")
    if decl.get("host_arch") != "x86_64" or \
            decl.get("guest_arch") != "x86_64":
        raise RuntimeError(
            "REJECT blood-spike-arch "
            f"host_arch={decl.get('host_arch')!r} "
            f"guest_arch={decl.get('guest_arch')!r} pinned=x86_64-only")
    if (decl.get("image") or {}).get("version") != BLOOD_SPIKE_TAG:
        raise RuntimeError(
            "REJECT blood-spike-image-unpinned "
            f"version={(decl.get('image') or {}).get('version')!r} "
            f"pinned={BLOOD_SPIKE_TAG}")
    return decl

def blood_spike_probe(binary, apk, title, emit):
    """One real APK through pinned bloodsim MCP: initialize, ui_tree
    unique title + Count: 0, 3 taps -> Count: 3, type+greet ->
    Hello, SpikeQ9!, semantic screenshot digest nonblank. Every
    missing state rejects by name; exit/test PASS alone never passes."""
    proc = subprocess.Popen(
        [binary, "run", apk, "--headless", "--mcp"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True, bufsize=1,
        env={k: v for k, v in os.environ.items()
             if not k.startswith("LOKI_")})
    mid = [0]
    def raw(method, params=None):
        mid[0] += 1
        proc.stdin.write(json.dumps(
            {"jsonrpc": "2.0", "id": mid[0], "method": method,
             "params": params or {}}) + "\n")
        proc.stdin.flush()
        line = proc.stdout.readline()
        if not line:
            raise RuntimeError(
                f"REJECT blood-spike-mcp-eof method={method} "
                f"rc={proc.poll()} apk={os.path.basename(apk)}")
        return json.loads(line)
    def call(name, args=None):
        resp = raw("tools/call", {"name": name, "arguments": args or {}})
        if "error" in resp:
            raise RuntimeError(
                f"REJECT blood-spike-mcp-error tool={name} "
                f"detail={resp['error']}")
        text = resp["result"]["content"][0]["text"]
        try:
            return json.loads(text)
        except ValueError:
            return {"nodes": []}
    def texts(tree):
        return [n.get("text") for n in tree.get("nodes", [])]
    try:
        t0 = time.monotonic()
        raw("initialize", {"protocolVersion": "2024-11-05",
                           "capabilities": {},
                           "clientInfo": {"name": "blood-spike",
                                          "version": "1.0"}})
        tree = call("ui_tree")
        boot_s = round(time.monotonic() - t0, 3)
        if title not in texts(tree) or "Count: 0" not in texts(tree):
            raise RuntimeError(
                "REJECT blood-spike-ui-missing "
                f"apk={os.path.basename(apk)} want={title!r},'Count: 0' "
                f"nodes={len(tree.get('nodes', []))} "
                f"texts={texts(tree)}")
        for _ in range(3):
            call("tap", {"node_id": "btn_increment"})
        if "Count: 3" not in texts(call("ui_tree")):
            raise RuntimeError(
                "REJECT blood-spike-tap-state-missing "
                f"apk={os.path.basename(apk)} want='Count: 3'")
        call("type_text", {"node_id": "name_input", "text": "SpikeQ9"})
        call("tap", {"node_id": "btn_greet"})
        if "Hello, SpikeQ9!" not in texts(call("ui_tree")):
            raise RuntimeError(
                "REJECT blood-spike-greet-state-missing "
                f"apk={os.path.basename(apk)} want='Hello, SpikeQ9!'")
        shot = call("screenshot")
        if not shot.get("pixels_digest"):
            raise RuntimeError(
                "REJECT blood-spike-screenshot-blank "
                f"apk={os.path.basename(apk)} shot={sorted(shot)}")
        emit(f"EMULATION blood-spike probe apk={os.path.basename(apk)} "
             f"package={tree.get('package')} "
             f"nodes={len(tree.get('nodes', []))} boot_s={boot_s} "
             f"screenshot_digest={shot['pixels_digest']} verdict=PASS")
        return {"verdict": "PASS", "nodes": len(tree.get("nodes", [])),
                "boot_s": boot_s}
    finally:
        try:
            proc.stdin.close(); proc.wait(timeout=10)
        except Exception:
            proc.kill(); proc.wait()

def blood_spike_run(decl, binary, cases, emit=None, push_fn=None):
    """Spike launcher: pass cases must probe PASS exact, fail cases
    (empty/broken/wrong) must reject by name or the run reds
    blood-spike-false-pass. Lines stream to emit + Grafana host."""
    blood_spike_preflight(decl)
    if emit is None:
        def emit(line):
            print(line, flush=True)
    def out(line):
        emit(line)
        if push_fn is not None:
            push_fn(decl["logs"]["host_source"], line)
    out(f"EMULATION blood-spike launch route=blood-spike "
        f"tag={BLOOD_SPIKE_TAG} arch=x86_64 spike-only=true "
        f"run={RUN} cases={len(cases)}")
    passed, rejected = [], []
    for case in cases:
        if case["expect"] == "pass":
            blood_spike_probe(binary, case["apk"], case["title"], out)
            passed.append(case["label"])
        else:
            try:
                blood_spike_probe(binary, case["apk"], case["title"], out)
            except RuntimeError as e:
                rejected.append({"label": case["label"],
                                 "reject": str(e)})
                out(f"EMULATION blood-spike false-pass-control "
                    f"label={case['label']} rejected-by-name {e}")
            else:
                raise RuntimeError(
                    "REJECT blood-spike-false-pass "
                    f"label={case['label']} apk={case['apk']}")
    out(f"EMULATION blood-spike verdict PASS route=blood-spike "
        f"tag={BLOOD_SPIKE_TAG} passed={','.join(passed)} "
        f"rejected={','.join(r['label'] for r in rejected)} "
        f"run={RUN} phase=terminal")
    return {"verdict": "PASS", "passed": passed, "rejected": rejected}

def blood_spike_cli(argv, env, cfg=None, emit=None, push_fn=None,
                    readback_fn=None):
    """emulation-blood-spike run: launch the declared blood-spike
    route (BLOODSIM_BINARY + BLOOD_SPIKE_CASES json), stream logs to
    Grafana and read the verdict back exact when tokens are present
    (REQUIRE_GRAFANA=1 makes them mandatory)."""
    if emit is None:
        def emit(line):
            print(line, flush=True)
    if not argv or argv[0] != "run":
        emit(f"REJECT blood-spike-cli-mode mode={argv[:1]!r} allowed=run")
        return 1
    try:
        cases = json.loads(env.get("BLOOD_SPIKE_CASES") or "")
        if not isinstance(cases, list) or not cases or not all(
                isinstance(c, dict) and
                set(c) == {"label", "apk", "title", "expect"} and
                all(isinstance(c[k], str) for k in
                    ("label", "apk", "title")) and
                c["expect"] in ("pass", "fail") for c in cases):
            raise ValueError("bad cases")
    except ValueError:
        emit("REJECT blood-spike-cases-invalid "
             "want=json-list-of-label-apk-title-expect")
        return 1
    binary = env.get("BLOODSIM_BINARY") or ""
    if not binary:
        emit("REJECT blood-spike-binary-missing want=BLOODSIM_BINARY")
        return 1
    wtoken = env.get("LOKI_WRITE_TOKEN", "")
    rtoken = env.get("LOKI_READ_TOKEN", "")
    if env.get("REQUIRE_GRAFANA") == "1" and not (wtoken and rtoken):
        emit("REJECT blood-spike-grafana-token-missing "
             "want=LOKI_WRITE_TOKEN,LOKI_READ_TOKEN")
        return 1
    decl = emulation_declaration(CONFIG if cfg is None else cfg)
    pushed = []
    def push2(source, line):
        pushed.append(line)
        if push_fn is not None:
            push_fn(source, line, wtoken)
        elif wtoken:
            push(source, line, wtoken)
    try:
        blood_spike_run(
            decl, binary, cases, emit=emit,
            push_fn=push2 if (wtoken or push_fn is not None) else None)
    except RuntimeError as e:
        emit(str(e))
        return 1
    if wtoken and rtoken:
        want = list(pushed)
        tries = int(env.get("BLOOD_SPIKE_READBACK_TRIES") or 7)
        nap = float(env.get("BLOOD_SPIKE_READBACK_SLEEP_S") or 5)
        landed = []
        for attempt in range(max(1, tries)):
            if readback_fn is not None:
                landed = readback_fn(decl["logs"]["host_source"], rtoken)
            else:
                landed = [v[1] for v in query(
                    decl["logs"]["host_source"], rtoken)]
            pos = 0
            for landed_line in landed:
                if pos < len(want) and landed_line == want[pos]:
                    pos += 1
            if pos == len(want):
                break
            if attempt < tries - 1:
                time.sleep(nap)
        else:
            line = ("REJECT blood-spike-grafana-readback-missing "
                    f"source={decl['logs']['host_source']} run={RUN} "
                    f"want={len(want)} landed={len(landed)}")
            emit(line); push2(decl["logs"]["host_source"], line)
            return 1
        line = (f"EMULATION blood-spike grafana-readback=exact "
                f"source={decl['logs']['host_source']} run={RUN} "
                f"lines={len(want)}")
        emit(line); push2(decl["logs"]["host_source"], line)
    else:
        emit("EMULATION blood-spike grafana=skipped reason=no-token")
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "validate":  # #42 gate step: env-only inputs, reject by name
        if len(sys.argv) < 3:  # #217: missing kind rejects by name
            print("REJECT validate-kind-required "
                  "usage=validate <audit|owner|control>", flush=True); sys.exit(1)
        vkind = sys.argv[2]
        if vkind == "control":  # REQ-063 runner-control dispatch
            try:
                dur = _duration(os.environ.get("DURATION_S") or "600",
                                10, 720)
            except RuntimeError as e:
                print(e, flush=True); sys.exit(1)
            print(f"INPUTS OK kind=control duration_s={dur}",
                  flush=True); sys.exit(0)
        vals = ({"control": os.environ.get("CONTROL") or "none",
                 "duration_s": os.environ.get("DURATION_S") or "90"} if vkind == "audit"
                else {"mode": os.environ.get("MODE", "watch"),
                      "run": os.environ.get("RUN_IN", ""),
                      "duration_s": os.environ.get("DURATION_S") or "600"})
        try:
            dur = validate_dispatch(vkind, vals)
        except RuntimeError as e:
            print(e, flush=True); sys.exit(1)
        print(f"INPUTS OK kind={vkind} duration_s={dur}", flush=True); sys.exit(0)
    if cmd in ("new-runner", "owner-selector", "grafana-audit",
               "grafana-effective"):
        # #30/#134 bootstrap/template work; grafana-effective (#214)
        # needs only the four scoped tokens, so it also runs in CI
        try:
            if cmd == "grafana-effective":
                cfg = load_config(sys.argv[2]) if len(sys.argv) > 2 else CONFIG
                # distinct attempt label: probe lines never enter
                # this attempt's proof accounting
                res = effective_grafana_probe(
                    effective_tokens_from_env(os.environ),
                    cfg["attempt"] + "-effective-probe", cfg["sources"])
                print(f"GRAFANA-EFFECTIVE effective={res['effective']} "
                      f"checks={res['checks']} "
                      f"foreign_source={res['foreign_source']}",
                      flush=True)
            elif cmd == "grafana-audit":
                cfg = load_config(sys.argv[2]) if len(sys.argv) > 2 else CONFIG
                res = audit_grafana(
                    os.environ.get("GRAFANA_CLOUD_TOKEN", ""),
                    os.environ.get("GRAFANA_URL", GRAFANA_STACK_URL),
                    os.environ.get("GRAFANA_FOLDER_TOKEN", ""),
                    cfg["attempt"], cfg["sources"],
                    cfg["grafana"]["datasource_uid"],
                    effective_tokens=effective_tokens_from_env(os.environ))
                print(f"GRAFANA-AUDIT policies={','.join(res['policies'])} "
                      f"retention_days={res['retention_days']} "
                      f"alert_rules={res['alert_rules']} "
                      f"folder_uid={res['folder_uid']} "
                      f"dashboard_version={res['dashboard_version']} "
                      f"permissions=exact readback=exact "
                      f"effective={res['effective']} "
                      f"effective_checks={res['effective_checks']}",
                      flush=True)
            elif cmd == "new-runner":
                if len(sys.argv) < 4:  # #217: slug and config both required
                    raise RuntimeError("REJECT config-required "
                                       "usage=new-runner <slug> <config>")
                slug = sys.argv[2]
                if not os.path.exists(sys.argv[3]):
                    raise RuntimeError(f"REJECT config-missing path={sys.argv[3]}")
                cfg = load_config(sys.argv[3])
                wfdir = ".github/workflows"
                with open(f"{wfdir}/clean-audit.yml") as tf:
                    audit_text = tf.read()
                out = generate_runner_workflow(slug, cfg, audit_text,
                                               sorted(os.listdir(wfdir)))
                path = f"{wfdir}/runner-{slug}.yml"
                tmp = f"{path}.tmp-{os.getpid()}"
                with open(tmp, "x") as f:
                    f.write(out)
                try:
                    os.link(tmp, path)  # atomic, never overwrites
                finally:
                    os.unlink(tmp)
                print(f"RUNNER generated path={path} slug={slug} "
                      f"attempt={cfg['attempt']} "
                      f"sources={','.join(s['name'] for s in cfg['sources'])}",
                      flush=True)
            else:
                if len(sys.argv) < 3:
                    raise RuntimeError("REJECT config-required "
                                       "usage=owner-selector <config> [--exact]")
                if len(sys.argv) > 4 or (len(sys.argv) == 4
                                         and sys.argv[3] != "--exact"):
                    raise RuntimeError("REJECT owner-selector-usage "
                                       "usage=owner-selector <config> [--exact]")
                if not os.path.exists(sys.argv[2]):
                    raise RuntimeError(f"REJECT config-missing path={sys.argv[2]}")
                cfg = load_config(sys.argv[2])
                res = ensure_owner_read_selector(
                    cfg["sources"], os.environ.get("GRAFANA_CLOUD_TOKEN", ""),
                    exact=len(sys.argv) == 4)
                print(f"OWNER-SELECTOR selector={res['selector']} "
                      f"changed={str(res['changed']).lower()} "
                      f"policy={OWNER_READ_POLICY} readback=exact", flush=True)
        except (RuntimeError, OSError, IndexError) as e:
            print(e if str(e).startswith("REJECT") else
                  f"REJECT {cmd}-failed detail={e}", flush=True)
            sys.exit(1)
        sys.exit(0)
    w, r = os.environ.get("LOKI_WRITE_TOKEN", ""), os.environ.get("LOKI_READ_TOKEN", "")
    control = os.environ.get("CONTROL") or "none"
    if cmd == "audit":
        try:
            dur = validate_dispatch("audit", {"control": control,
                "duration_s": os.environ.get("DURATION_S") or "90"})
        except RuntimeError as e:
            print(e, flush=True); sys.exit(1)
        sys.exit(audit(w, r, control, dur))
    if cmd == "runtime-tests":
        print("\n".join(runtime_test_lines(CONFIG)), flush=True); sys.exit(0)
    if cmd == "folder":
        try:  # #217: named reject printed, never a traceback
            ensure_attempt_folder(os.environ.get("GRAFANA_URL", ""),
                                  os.environ.get("GRAFANA_FOLDER_TOKEN", ""),
                                  CONFIG["attempt"], SOURCES, CONFIG["grafana"]["datasource_uid"])
        except RuntimeError as e:
            print(e if str(e).startswith("REJECT") else
                  f"REJECT folder-failed detail={e}", flush=True)
            sys.exit(1)
        # #127 folder-readback evidence: only the folder step prints
        # this (fixtures print FOLDER lines too, prove must not count
        # those as the step having run)
        print(f"FOLDER-STEP attempt={CONFIG['attempt']} "
              f"datasource_uid={CONFIG['grafana']['datasource_uid']} "
              f"readback=exact", flush=True)
        sys.exit(0)
    if cmd == "reset-seq":
        seq_reset(); print(f"SEQ RESET run={RUN}", flush=True); sys.exit(0)
    if cmd == "tee":
        tee(w, control, reset=len(sys.argv) > 2 and sys.argv[2] == "reset")
        sys.exit(0)
    if cmd == "watch":  # #217: named rejects, no traceback
        sys.exit(_cli_owner_watch(cmd, sys.argv, os.environ))
    if cmd == "emulation-simulator": sys.exit(simulator_cli(sys.argv[2:], os.environ, cfg=CONFIG))
    if cmd == "emulation-qemu": sys.exit(qemu_cli(sys.argv[2:], os.environ, cfg=CONFIG))
    if cmd == "emulation-blood-spike": sys.exit(blood_spike_cli(sys.argv[2:], os.environ, cfg=CONFIG))
    if cmd == "control-controller":
        sys.exit(control_controller_cli(
            sys.argv[2:3], os.environ, cfg=CONFIG))
    if cmd == "control-agent":
        try:
            dur = int(os.environ.get("DURATION_S") or "600")
        except ValueError:
            print("REJECT control-agent-duration-invalid", flush=True)
            sys.exit(1)
        sys.exit(control_agent(
            w, dur, tunnel=os.environ.get("CONTROL_TUNNEL") == "1"))
    if cmd == "tunnel-client":
        if len(sys.argv) < 6:
            print("REJECT tunnel-client-args-required usage=tunnel-client "
                  "<url> <run> <nonce> <command...>", flush=True)
            sys.exit(1)
        secret = os.environ.get("RUNNER_CONTROL_SECRET", "")
        if not secret:
            print("REJECT runner-control-secret-missing", flush=True)
            sys.exit(1)
        if os.environ.get("CONTROL_CREDENTIAL_DERIVED") == "1":
            secret = control_credential(secret, sys.argv[3])
        try:
            conn = tunnel_client_connect(
                sys.argv[2], secret, sys.argv[3], sys.argv[4] + "-auth")
            lines, rc, latency = tunnel_client_command(
                conn, secret, sys.argv[3], sys.argv[4],
                " ".join(sys.argv[5:]))
            conn.close()
        except (RuntimeError, OSError) as e:
            print(e if str(e).startswith("REJECT") else
                  f"REJECT tunnel-client-failed detail={e}", flush=True)
            sys.exit(1)
        for line in lines:
            print(line, flush=True)
        median, worst = tunnel_latency_stats([latency])
        print(f"RUNNER-CONTROL tunnel-latency median_ms={median:.1f} "
              f"max_ms={worst:.1f} bound_ms={TUNNEL_LATENCY_BOUND_MS}",
              flush=True)
        verdict = tunnel_latency_verdict([latency])
        if verdict:
            print(f"REJECT {verdict}", flush=True)
            sys.exit(1)
        sys.exit(rc)
    if cmd == "emulation-route":
        sys.exit(emulation_route_cli(sys.argv[2:], os.environ))
    if cmd == "emulation-negatives":
        sys.exit(emulation_negatives_cli(sys.argv[2:], os.environ))
    if cmd == "diag":
        sys.exit(diag(w, r, control))
    if cmd == "control-check":
        sys.exit(control_check(control, w, r))
    if cmd == "prove":
        sys.exit(prove(r, control, w))
    # #49: an unknown/missing command rejects by name, never silent exit 0
    print(f"REJECT unknown-command cmd={cmd!r} allowed=validate,new-runner,"
          "owner-selector,grafana-audit,grafana-effective,audit,folder,reset-seq,tee,watch,diag,"
          "control-check,prove,runtime-tests,control-agent,control-controller,tunnel-client,emulation-simulator,emulation-qemu,emulation-blood-spike,emulation-route,emulation-negatives", flush=True)
    sys.exit(1)
