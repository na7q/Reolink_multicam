#!/usr/bin/python3
import os
import re
import subprocess as sp
import time
from pathlib import Path

MIC = int(os.getenv("AUDIO_CAMERA", "2"))
if MIC not in range(1, 5):
    raise SystemExit("AUDIO_CAMERA must be 1 through 4")
BASE = "rtmps://a.rtmps.youtube.com:443/live2/"


def output_options(output, seconds):
    cmd = [
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-b:v",
        "8000k",
        "-minrate",
        "8000k",
        "-maxrate",
        "8000k",
        "-bufsize",
        "16000k",
        "-g",
        "60",
        "-keyint_min",
        "60",
        "-sc_threshold",
        "0",
        "-c:a",
        "aac",
        "-ar",
        "44100",
        "-ac",
        "2",
        "-b:a",
        "128k",
        "-shortest",
    ]
    if seconds:
        cmd += ["-t", str(seconds)]
    return cmd + ["-f", "flv", "-flvflags", "no_duration_filesize", output]


# Four independent decoders keep a stalled camera from blocking the other three.
PIXELS = 960 * 540
BLACK = bytes([16]) * PIXELS + bytes([128]) * (PIXELS // 2)


def tile_filter():
    # Fit the shorter axis to the tile, then take a centered 16:9 window.
    # Normalize raw pipe timestamps only. The output clock is independent.
    return (
        "scale=w='max(960,ceil(540*dar/2)*2)':h='max(540,ceil(960/dar/2)*2)':flags=fast_bilinear,"
        "format=yuv420p,setsar=1,crop=960:540:(iw-960)/2:(ih-540)/2,"
        "settb=1/30,setpts=N"
    )


def choose(now, main):
    ts, frame = main
    if not ts:
        return "offline", BLACK
    # Hold the exact last complete frame until the main decoder supplies another.
    return ("main" if now - ts < 2 else "holding"), frame


def report_decoder(pipe, label):
    errors = 0
    reset = time.monotonic() + 30
    for raw in pipe:
        msg = raw.decode(errors="replace").strip()
        if time.monotonic() > reset:
            errors = 0
            reset = time.monotonic() + 30
        if "Video:" in msg and "rawvideo" not in msg:
            print(label, msg[:220], flush=True)
        elif errors < 5 and re.search(
            "illegal temporal|cabac|cu_qp|failed|error|timeout|refused|unavailable|invalid|not found|unauthorized|denied|could not",
            msg,
            re.I,
        ):
            print(label, msg[:220], flush=True)
            errors += 1


def camera_loop(i, source, latest, stop, children):
    import select
    import threading

    base, stream = source.rsplit("/", 1)
    delay = 1
    while not stop.is_set():
        label = f"cam{i + 1}/{stream}"
        print(label, "connecting", flush=True)
        cmd = [
            "ffmpeg",
            "-nostdin",
            "-hide_banner",
            "-nostats",
            "-loglevel",
            "info",
            "-filter_threads",
            "1",
            "-threads",
            "3" if i == 0 else "2",
            "-rtsp_transport",
            "tcp",
            "-timeout",
            "40000000",
            "-i",
            base + "/" + stream,
            "-map",
            "0:v:0",
            "-vf",
            tile_filter(),
            "-fps_mode",
            "passthrough",
            "-enc_time_base:v",
            "1:30",
            "-threads",
            "1",
            "-f",
            "rawvideo",
            "pipe:1",
        ]
        try:
            with sp.Popen(cmd, stdout=sp.PIPE, stderr=sp.PIPE) as proc:
                children[i] = proc
                log = threading.Thread(
                    target=report_decoder, args=(proc.stderr, label), daemon=True
                )
                log.start()
                try:
                    deadline = time.monotonic() + 44
                    first = True
                    frame = bytearray()
                    while not stop.is_set():
                        if time.monotonic() >= deadline:
                            print(
                                label, "timed out waiting for decoded video", flush=True
                            )
                            break
                        if not select.select([proc.stdout], [], [], 1)[0]:
                            continue
                        data = os.read(proc.stdout.fileno(), len(BLACK) - len(frame))
                        if not data:
                            break
                        frame.extend(data)
                        if len(frame) == len(BLACK):
                            if first:
                                print(label, "decoded video", flush=True)
                                first = False
                                delay = 1
                            latest[i] = (time.monotonic(), bytes(frame))
                            frame.clear()
                            deadline = time.monotonic() + 10
                finally:
                    if proc.poll() is None:
                        proc.kill()
                    log.join(timeout=1)
        except OSError as err:
            print(label, err, flush=True)
        if not stop.is_set():
            print(label, "disconnected. Retry in", delay, "seconds", flush=True)
            stop.wait(delay)
            delay = min(12, delay * 2)


# Independent local RTSP subscriber. Always clock PCM to the encoder, including
# during RTSP setup and reconnects. Drop stale audio instead of building delay.
def read_mic(url, chunks, stop, children):
    import select

    cmd = [
        "ffmpeg",
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-rtsp_transport",
        "tcp",
        "-timeout",
        "40000000",
        "-allowed_media_types",
        "audio",
        "-i",
        url,
        "-map",
        "0:a:0",
        "-vn",
        "-ac",
        "1",
        "-ar",
        "44100",
        "-f",
        "s16le",
        "pipe:1",
    ]
    while not stop.is_set():
        try:
            with sp.Popen(cmd, stdout=sp.PIPE) as mic:
                children[4] = mic
                deadline = time.monotonic() + 45
                pending = bytearray()
                first = True
                try:
                    while not stop.is_set() and time.monotonic() < deadline:
                        if not select.select([mic.stdout], [], [], 0.5)[0]:
                            continue
                        data = os.read(mic.stdout.fileno(), 8192)
                        if not data:
                            break
                        pending.extend(data)
                        deadline = time.monotonic() + 10
                        while len(pending) >= 1764:
                            chunks.append(bytes(pending[:1764]))
                            del pending[:1764]
                            if first:
                                print(f"cam{MIC} audio live", flush=True)
                                first = False
                finally:
                    if mic.poll() is None:
                        mic.kill()
        except OSError as exc:
            print(f"cam{MIC} audio read error", exc, flush=True)
        if not stop.is_set():
            print(f"cam{MIC} audio unavailable. Retrying in 10 seconds.", flush=True)
            stop.wait(10)


def feed_mic(fd, chunks, stop):
    silence = bytes(1764)
    tick = time.monotonic()
    playing = False
    try:
        with os.fdopen(fd, "wb", buffering=0) as pipe:
            while not stop.is_set():
                if len(chunks) >= 6:
                    playing = True
                if not chunks:
                    playing = False
                pipe.write(chunks.popleft() if playing else silence)
                tick = max(tick + 0.02, time.monotonic() - 0.30)
                stop.wait(max(0, tick - time.monotonic()))
    except BrokenPipeError:
        pass


def grid(sources, key, preview=None):
    import threading
    from collections import deque

    stop = threading.Event()
    latest = [(0, BLACK)] * 4
    children = [None] * 5
    threads = []
    for i, url in enumerate(sources):
        thread = threading.Thread(
            target=camera_loop, args=(i, url, latest, stop, children), daemon=True
        )
        threads.append(thread)
        thread.start()

    def select_tiles():
        now = time.monotonic()
        return list(zip(*(choose(now, sample) for sample in latest)))

    try:
        deadline = time.monotonic() + 75
        while all(status == "offline" for status in select_tiles()[0]):
            if time.monotonic() > deadline:
                print("No camera decoded within 75 seconds", flush=True)
                return 1
            time.sleep(0.2)
        chunks = deque(maxlen=30)
        microphone = threading.Thread(
            target=read_mic,
            args=(sources[MIC - 1], chunks, stop, children),
            daemon=True,
        )
        microphone.start()
        threads.append(microphone)
        audio_fd, writer_fd = os.pipe()
        # Feed four sequential tiles per output frame, in row-major order.
        cmd = [
            "ffmpeg",
            "-y",
            "-nostdin",
            "-loglevel",
            "error",
            "-nostats",
            "-stats_period",
            "5",
            "-progress",
            "pipe:1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "yuv420p",
            "-s",
            "960x540",
            "-framerate",
            "120",
            "-thread_queue_size",
            "8",
            "-probesize",
            "32",
            "-analyzeduration",
            "1",
            "-i",
            "pipe:0",
            "-thread_queue_size",
            "32",
            "-f",
            "s16le",
            "-ar",
            "44100",
            "-ac",
            "1",
            "-probesize",
            "32",
            "-analyzeduration",
            "1",
            "-i",
            f"pipe:{audio_fd}",
            "-map",
            "0:v",
            "-map",
            "1:a",
            "-vf",
            "tile=2x2,setsar=1",
            "-r",
            "30",
        ]
        options = output_options(preview or BASE + key, 10 if preview else None)
        options[options.index("veryfast")] = "ultrafast"
        options[options.index("-c:a") : options.index("-c:a")] = [
            "-tune",
            "zerolatency",
            "-threads:v",
            "3",
            "-x264-params",
            "nal-hrd=cbr:force-cfr=1",
        ]
        cmd += options
        with sp.Popen(
            cmd,
            pass_fds=(audio_fd,),
            stdin=sp.PIPE,
            stdout=sp.PIPE,
            stderr=sp.STDOUT,
            env={k: v for k, v in os.environ.items() if k != "FFREPORT"},
        ) as proc:
            os.close(audio_fd)
            feeder = threading.Thread(
                target=feed_mic, args=(writer_fd, chunks, stop), daemon=True
            )
            feeder.start()
            threads.append(feeder)

            def logs():
                for line in proc.stdout:
                    msg = line.decode(errors="replace").strip()
                    if "=" not in msg or msg.startswith(
                        ("frame=", "speed=", "bitrate=", "out_time=")
                    ):
                        print(
                            msg.replace(key, "[redacted]") if key else msg, flush=True
                        )

            reader = threading.Thread(target=logs, daemon=True)
            reader.start()
            tick = time.monotonic()
            previous = None
            count = 0
            try:
                while proc.poll() is None:
                    now = time.monotonic()
                    state, tiles = select_tiles()
                    if previous != state or not count % 900:
                        print(
                            " | ".join(
                                f"cam{i + 1} {status}" for i, status in enumerate(state)
                            ),
                            flush=True,
                        )
                        previous = state
                    for tile in tiles:
                        proc.stdin.write(tile)
                    count += 1
                    tick = max(tick + 1 / 30, now)
                    time.sleep(max(0, tick - time.monotonic()))
            except BrokenPipeError:
                pass
            finally:
                stop.set()
                try:
                    proc.stdin.close()
                except BrokenPipeError:
                    pass
                try:
                    proc.wait(timeout=10)
                except sp.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                reader.join(timeout=2)
            return proc.returncode or int(preview is not None and count < 300)
    finally:
        stop.set()
        for child in children:
            if child is not None and child.poll() is None:
                child.kill()
        for thread in threads:
            thread.join(timeout=1)


if __name__ == "__main__":
    import sys

    if sys.argv[1:] == ["--check"]:
        raise SystemExit(
            grid(
                [f"rtsp://127.0.0.1:8556/cam{i}/main" for i in range(1, 5)],
                "",
                "/dev/null",
            )
        )
    if sys.argv[1:]:
        raise SystemExit("Expected no arguments or --check")
    key = (
        (Path(os.environ["CREDENTIALS_DIRECTORY"]) / "youtube.key").read_text().strip()
    )
    if not re.fullmatch("[a-zA-Z0-9_-]{8,200}", key):
        raise SystemExit("Invalid YouTube key")
    raise SystemExit(
        grid([f"rtsp://127.0.0.1:8556/cam{i}/main" for i in range(1, 5)], key)
    )
