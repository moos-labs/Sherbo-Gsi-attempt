#!/usr/bin/env python3
"""Spike probe: pinned bloodsim vs a real APK via MCP. Prints every
observed node text/tag; exit 0 only if expected unique texts are present
AND tap/type interactions change state as expected. Fail-closed."""
import json, subprocess, sys, time

def main():
    binary, apk, title = sys.argv[1], sys.argv[2], sys.argv[3]
    for cmd in (["compat", apk, "--json"], ["test", apk], ["info", apk]):
        try:
            p = subprocess.run([binary] + cmd, capture_output=True, text=True, timeout=60)
            print(f"PROBE {cmd[0]} rc={p.returncode} out={(p.stdout + p.stderr).strip()[:600]!r}", flush=True)
        except Exception as e:
            print(f"PROBE {cmd[0]} error={e}", flush=True)
    proc = subprocess.Popen([binary, "run", apk, "--headless", "--mcp"],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, bufsize=1)
    mid = [0]
    def raw(method, params=None):
        mid[0] += 1
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": mid[0],
                                     "method": method, "params": params or {}}) + "\n")
        proc.stdin.flush()
        line = proc.stdout.readline()
        if not line:
            raise RuntimeError(f"MCP EOF {method} rc={proc.poll()} "
                               f"stderr={proc.stderr.read(1000)!r}")
        return json.loads(line)
    def call(name, args=None):
        resp = raw("tools/call", {"name": name, "arguments": args or {}})
        if "error" in resp:
            raise RuntimeError(f"MCP error {name}: {resp['error']}")
        text = resp["result"]["content"][0]["text"]
        try:
            return json.loads(text)
        except Exception:
            return {"_raw": text[:800]}
    def texts(tree):
        return [(n.get("test_tag"), n.get("text")) for n in tree.get("nodes", [])]
    ok = False
    try:
        t0 = time.perf_counter()
        raw("initialize", {"protocolVersion": "2024-11-05", "capabilities": {},
                           "clientInfo": {"name": "blood-spike-probe", "version": "1.0"}})
        tree = call("ui_tree")
        print(f"PROBE boot_s={time.perf_counter()-t0:.3f} package={tree.get('package')} "
              f"activity={tree.get('activity')} nodes={len(tree.get('nodes', []))} "
              f"texts={texts(tree)}", flush=True)
        flat = [t for _, t in texts(tree) if t]
        if title not in flat or "Count: 0" not in flat:
            print(f"PROBE VERDICT FAIL ui-missing want={title!r},'Count: 0' got={flat}", flush=True)
            return 1
        for i in range(3):
            r = call("tap", {"node_id": "btn_increment"})
            print(f"PROBE tap{i} {r}", flush=True)
        tree = call("ui_tree")
        print(f"PROBE after-taps texts={texts(tree)}", flush=True)
        if "Count: 3" not in [t for _, t in texts(tree) if t]:
            print("PROBE VERDICT FAIL tap-state-missing want='Count: 3'", flush=True)
            return 1
        r = call("type_text", {"node_id": "name_input", "text": "SpikeQ9"})
        print(f"PROBE type {r}", flush=True)
        r = call("tap", {"node_id": "btn_greet"})
        print(f"PROBE greet-tap {r}", flush=True)
        tree = call("ui_tree")
        print(f"PROBE after-greet texts={texts(tree)}", flush=True)
        if "Hello, SpikeQ9!" not in [t for _, t in texts(tree) if t]:
            print("PROBE VERDICT FAIL greet-state-missing want='Hello, SpikeQ9!'", flush=True)
            return 1
        shot = call("screenshot")
        print(f"PROBE screenshot keys={sorted(shot)} "
              f"digest={shot.get('pixels_digest')} w={shot.get('width')} h={shot.get('height')}", flush=True)
        ok = True
        print("PROBE VERDICT PASS", flush=True)
        return 0
    except Exception as e:
        print(f"PROBE VERDICT FAIL error={type(e).__name__}: {e}", flush=True)
        return 1
    finally:
        try:
            proc.stdin.close(); proc.wait(timeout=10)
        except Exception:
            proc.kill(); proc.wait()
        print(f"PROBE mcp_exit_rc={proc.returncode} ok={ok}", flush=True)

if __name__ == "__main__":
    sys.exit(main())
