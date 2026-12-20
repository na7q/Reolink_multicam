"""Synthetic end-to-end FFmpeg check. No cameras or network needed."""

import json
import os
import runpy
import subprocess as sp
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.chdir(Path(__file__).resolve().parent.parent)
os.environ["AUDIO_CAMERA"] = "2"
cli = runpy.run_path("bin/multicam")
w = runpy.run_path("worker.py")
original = sp.Popen
colors = ["red", "blue", "lime", "yellow"]


def fake(cmd, **kwargs):
    if "-allowed_media_types" in cmd:
        assert cmd[cmd.index("-i") + 1] == "blue/main"
        cmd = [
            "ffmpeg",
            "-loglevel",
            "error",
            "-re",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=550:duration=5",
            "-f",
            "s16le",
            "pipe:1",
        ]
    elif "-rtsp_transport" in cmd:
        color = cmd[cmd.index("-i") + 1].split("/")[0]
        size = ["640x360", "640x480", "960x270", "480x360"][colors.index(color)]
        cmd = (
            cmd[: cmd.index("-rtsp_transport")]
            + ["-re", "-f", "lavfi", "-i", f"color={color}:size={size}:r=20"]
            + cmd[cmd.index("-map") :]
        )
    else:
        assert cmd[-1] == str(out)
    return original(cmd, **kwargs)


with TemporaryDirectory() as tmp:
    cfg = Path(tmp) / "test.toml"
    cli["write_private"](
        cfg,
        cli["render"]([(f"TEST00000000000{i}", "admin", 'a"b\\c') for i in range(4)]),
    )
    assert cfg.stat().st_mode & 0o777 == 0o600
    sp.run(["dist/bairelay", "-c", cfg, "check-config"], check=True)
    out = Path(tmp) / "test.flv"
    assert w["choose"](10, (1, b"last")) == ("holding", b"last")
    assert w["choose"](10, (0, b"")) == ("offline", w["BLACK"])
    with patch.object(sp, "Popen", fake):
        assert w["grid"]([c + "/main" for c in colors], "", str(out)) == 0
    info = json.loads(
        sp.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", out])
    )
    video, audio = info["streams"][:2]
    assert (
        video["width"],
        video["height"],
        video["codec_name"],
        video["r_frame_rate"],
    ) == (1920, 1080, "h264", "30/1")
    assert audio["codec_name"] == "aac"
    frame = sp.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-ss",
            "3",
            "-i",
            out,
            "-frames:v",
            "1",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "-",
        ]
    )
    for i, expected in enumerate([(1, 0, 0), (0, 0, 1), (0, 1, 0), (1, 1, 0)]):
        for x, y in [(5, 5), (480, 270), (950, 530)]:
            j = 3 * ((i // 2 * 540 + y) * 1920 + i % 2 * 960 + x)
            assert tuple(int(v > 120) for v in frame[j : j + 3]) == expected
    pcm = sp.check_output(
        ["ffmpeg", "-v", "error", "-i", out, "-t", "4", "-f", "s16le", "-"]
    )
    assert any(pcm)
print("PASS: 1080p30, four filled tiles, camera 2 audio, offline and hold behavior.")
