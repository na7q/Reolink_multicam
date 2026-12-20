#!/usr/bin/python3
"""Read-only counters for the running Reolink worker. No raw log messages or command lines are printed."""

import json
import os
import re
import subprocess as sp
import time
from collections import Counter
from pathlib import Path


def metrics():
    result = {}
    sockets = sp.check_output(
        ["ss", "-HtinpO", "state", "established", "( dport = :8556 )"], text=True
    )
    for line in sockets.splitlines():
        pid = re.search(r"pid=(\d+)", line)
        rx = re.search(r"bytes_received:(\d+)", line)
        if not pid:
            continue
        path = Path("/proc") / pid[1]
        try:
            args = (path / "cmdline").read_bytes().split(b"\0")
            if b"rawvideo" not in args:
                continue
            cam = (
                next(
                    x
                    for x in args
                    if re.fullmatch(rb"rtsp://127.0.0.1:8556/cam[1-4]/main", x)
                )
                .decode()
                .split("/")[-2]
            )
            w = int(re.search(r"wchar:\s*(\d+)", (path / "io").read_text())[1])
            stat = (path / "stat").read_text().split()
            result[cam] = (
                pid[1],
                int(rx[1]) if rx else None,
                w,
                int(stat[13]) + int(stat[14]),
                line.split()[0],
            )
        except (OSError, StopIteration, IndexError, TypeError):
            continue
    return result


def events():
    labels = [
        "relay success",
        "remote discovery success",
        "map success",
        "local discovery success",
        "keepalive failed",
        "grace period expired",
        "watchdog requested",
        "authentication failed",
        "connection failed",
        "connection timed out",
        "pacer queue full",
        "subscriber lagged",
        "provider error during DESCRIBE",
        "503 service unavailable",
        "start_video failed",
        "start_video timed out",
        "timed out waiting",
        "disconnected",
        "decoded video",
        "could not find ref",
        "illegal temporal",
        "cabac",
        "cu_qp_delta",
        "non monotonically",
        "broken pipe",
        "connection reset",
        "connection closed",
        "translator task ended",
        "audio live",
        "audio unavailable",
    ]
    counts = Counter()
    lines = []
    cmd = [
        "journalctl",
        "-u",
        "reolink-live",
        "-u",
        "reolink-youtube",
        "--since",
        "20 minutes ago",
        "--no-pager",
        "-o",
        "json",
        "-n",
        "8000",
    ]
    with sp.Popen(cmd, stdout=sp.PIPE) as p:
        for line in p.stdout:
            obj = json.loads(line)
            msg = str(obj.get("MESSAGE", "")).lower()
            src = (
                "relay"
                if obj.get("_SYSTEMD_UNIT") == "reolink-live.service"
                else "worker"
            )
            cam = re.search(r"\bcam[1-4]\b", msg)
            event = next((x for x in labels if x.lower() in msg), None)
            if not event:
                continue
            if "pacer queue full" in msg:
                event += (
                    " audio" if "audio" in msg else " video" if "video" in msg else ""
                )
            name = src + " " + (cam[0] if cam else "?") + " " + event
            counts[name] += 1
            lines.append(
                time.strftime(
                    "%H:%M:%S", time.localtime(int(obj["__REALTIME_TIMESTAMP"]) / 1e6)
                )
                + " "
                + name
            )
    print("Recent events (last 20 min, at most 8000 log lines)")
    for k, v in counts.most_common():
        print(v, k)
    print("Latest events")
    print(*lines[-25:], sep="\n")


if __name__ == "__main__":
    print(
        "Each camera: incoming RTSP Mbit/s, estimated decoder fps, CPU % of one core, receive queue bytes",
        flush=True,
    )
    prev = metrics()
    then = time.monotonic()
    for _ in range(20):
        time.sleep(3)
        now = metrics()
        t = time.monotonic()
        dt = t - then
        fields = []
        for cam in ["cam1", "cam2", "cam3", "cam4"]:
            a, b = prev.get(cam), now.get(cam)
            if not b:
                val = "no RTSP socket"
            elif not a or a[0] != b[0]:
                val = "new socket"
            else:
                mbps = (
                    f"{(b[1] - a[1]) * 8 / dt / 1e6:.2f}"
                    if None not in (a[1], b[1])
                    else "?"
                )
                val = f"{mbps}/{(b[2] - a[2]) / 777600 / dt:.1f}/{(b[3] - a[3]) * 100 / os.sysconf('SC_CLK_TCK') / dt:.0f}%/{b[4]}"
            fields.append(cam + " " + val)
        print(time.strftime("%H:%M:%S"), " | ".join(fields), flush=True)
        prev, then = now, t
    events()
