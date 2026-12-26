#!/usr/bin/env python3
"""Mutmut silence watchdog + named heartbeat verdict (#362, #363).

Run 51863358813 went blind for >5 minutes (surface ages up to
571s) and only the 30-minute audit noticed: watching was
pull-based with no silence threshold, and the runner never judged
its own silence. This module is the judged contract:

- heartbeat_line: emitted every watch cycle per group, even with
  zero new mutant lines; age past the cadence bound is the named
  verdict mutmut-heartbeat-stale, never smoothed over.
- silence_alarm / WatchdogState: while a run is in_progress,
  surface-stream silence over the threshold raises the named
  MUTMUT_SURFACE_SILENCE alarm immediately, repeats on a bounded
  cadence, and recovery announces the blind interval by name.
"""
import argparse
import sys

SILENCE_THRESHOLD_S = 120
HEARTBEAT_BOUND_S = 120


def heartbeat_line(group, cycle, last_ship_ts, now,
                   bound_s=HEARTBEAT_BOUND_S):
    age = max(0, int(now) - int(last_ship_ts))
    verdict = "mutmut-heartbeat-stale" if age > bound_s else "ok"
    return (f"MUTMUT-HEARTBEAT group={group} cycle={cycle} "
            f"age_s={age} bound_s={bound_s} verdict={verdict}")


def silence_alarm(run_id, group, status, newest_ts, now,
                  threshold_s=SILENCE_THRESHOLD_S):
    if status != "in_progress":
        return None
    age = max(0, int(now) - int(newest_ts))
    if age <= threshold_s:
        return None
    return (f"MUTMUT_SURFACE_SILENCE run={run_id} group={group} "
            f"age_s={age} threshold_s={threshold_s}")


class WatchdogState:
    """Bounded-repeat alarm state for one (run, group) stream."""

    def __init__(self, threshold_s=SILENCE_THRESHOLD_S, repeat_s=120):
        self.threshold_s = threshold_s
        self.repeat_s = repeat_s
        self._alarming_since = None
        self._last_alarm_ts = None

    def observe(self, run_id, group, status, newest_ts, now):
        alarm = silence_alarm(run_id, group, status, newest_ts, now,
                              self.threshold_s)
        if alarm is None:
            if self._alarming_since is not None and status == "in_progress":
                blind = int(newest_ts) - self._alarming_since
                self._alarming_since = None
                self._last_alarm_ts = None
                return (f"MUTMUT_SURFACE_RECOVERED run={run_id} "
                        f"group={group} blind_s={blind}")
            self._alarming_since = None
            self._last_alarm_ts = None
            return None
        if self._alarming_since is None:
            self._alarming_since = int(newest_ts)
            self._last_alarm_ts = int(now)
            return alarm
        if int(now) - self._last_alarm_ts >= self.repeat_s:
            self._last_alarm_ts = int(now)
            return alarm
        return None


def main(argv=None):
    parser = argparse.ArgumentParser(prog="mutmut_watchdog")
    sub = parser.add_subparsers(dest="cmd", required=True)
    hb = sub.add_parser("heartbeat")
    hb.add_argument("--group", required=True)
    hb.add_argument("--cycle", type=int, default=0)
    hb.add_argument("--last-ship", type=int, required=True)
    hb.add_argument("--now", type=int, required=True)
    hb.add_argument("--bound-s", type=int, default=HEARTBEAT_BOUND_S)
    al = sub.add_parser("alarm")
    al.add_argument("--run-id", required=True)
    al.add_argument("--group", required=True)
    al.add_argument("--status", required=True)
    al.add_argument("--newest-ts", type=int, required=True)
    al.add_argument("--now", type=int, required=True)
    al.add_argument("--threshold-s", type=int,
                    default=SILENCE_THRESHOLD_S)
    args = parser.parse_args(argv)
    if args.cmd == "heartbeat":
        print(heartbeat_line(args.group, args.cycle, args.last_ship,
                             args.now, args.bound_s))
        return 0
    alarm = silence_alarm(args.run_id, args.group, args.status,
                          args.newest_ts, args.now, args.threshold_s)
    if alarm:
        print(alarm)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
