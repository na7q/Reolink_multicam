# Reolink Multicam

Run a four-camera YouTube Live broadcast from Debian 12 or 13 on amd64. The server connects to each camera by UID with its device login. No Android device is required. This is an unofficial project using a modified [Bairelay](https://github.com/mgc8/bairelay) and FFmpeg.

| Top left | Top right |
| --- | --- |
| cam1 • selectable TrackMix telephoto | cam2 • default microphone |
| cam3 • bottom left | cam4 • bottom right |

Each camera supplies its main feed. The worker center-crops to 960×540 without stretching and sends a 1920×1080, 30 fps H.264 grid at 8 Mbps with AAC audio over RTMPS. The output clock stays at 30 fps even when cameras deliver fewer frames. A disconnected camera holds its last frame indefinitely, with no warning overlay. A camera that has never delivered video is black. Lost microphone audio is replaced with silence.

## Fresh installation

Use a dedicated, trusted machine with systemd and outbound DNS, UDP and TCP 443. Four CPU cores and 8 GB RAM are a starting point. Actual load depends on resolution, frame rates and CPU speed. An 8 Mbps broadcast alone uses roughly 2.6 TB of outgoing traffic per 30 days.

Download the **Debian release tarball**, then put it in /root. Run as root.

```sh
cd /root
tar xzf reolink-multicam-v1.0.0-debian-amd64.tar.gz
cd reolink-multicam
bash install.sh
multicam setup
multicam check
```

The installer verifies the release files and installs missing Debian packages. Setup prompts for four UIDs in grid order, a shared or individual device login, the YouTube stream key and camera options. Use the camera password. The Reolink account password is separate. Enter the key alone from YouTube Studio.

The check starts the loopback RTSP service and encodes ten seconds locally without sending to YouTube. Look for four cameras marked main, audio live, 300 frames and speed near 1x. The encoder can succeed with a single camera, so check the individual statuses. A check during a live broadcast adds CPU load.

**The next command sends video and microphone audio to YouTube.** Verify visibility and automatic start in Studio first. Stop any old server using the same key.

```sh
multicam start
```

Both services survive SSH logout. Run `multicam enable` to start at boot. Verify the preview and stream health in YouTube Studio.

## Existing installation

Already have /etc/reolink-live/cameras.toml and youtube.key on a fresh machine? Install and run `multicam setup` to keep those values and enter only missing settings. Copy the files with SCP or another private channel, owned by root with mode 600. Keep them out of Git.

If this machine uses the earlier /opt/bairelay-live-1cae319 services, extract the release and run these commands from its directory.

```sh
bash install.sh --migrate
multicam restart
```

Migration backs up the legacy units and known 85, 95 and 98 overrides under /var/backups/reolink-multicam-legacy. It keeps the old binaries and credentials. It defaults to cam1 zoom, cam2 audio and H.265 priority if no options file exists. Restart briefly interrupts the stream. Check Studio Auto-stop before restarting. To restore the saved legacy units, use `bash install.sh --restore`, then `systemctl restart reolink-live reolink-youtube`. The legacy restore covers unit files, not subsequent credential edits. For later upgrades rerun `bash install.sh` and then `multicam restart`.

## Operations

| Command | Effect |
| --- | --- |
| `multicam status` | Relay and publisher service states |
| `multicam logs` | Follow both journals. Ctrl+C leaves services running |
| `multicam monitor` | One minute of per-camera RTSP throughput, estimated decoded FPS, CPU and queue size |
| `multicam cameras` | Edit camera UIDs and logins |
| `multicam key` | Replace the YouTube key |
| `multicam options` | Set TrackMix zoom, audio camera and H.265 relay preference |
| `multicam restart` | Apply saved changes and start broadcasting |
| `multicam stop` | Stop both services |
| `multicam disable` | Disable boot startup without stopping the current stream |

The live input URL on this machine is `rtsp://127.0.0.1:8556/cam1/main` through `cam4/main`. The local feeds have no RTSP password. Camera connections wake on demand. If a tile freezes, compare `multicam monitor` with `multicam logs`. A 503 may indicate upstream startup or a camera timeout. The publisher will retry. Check the camera app and outbound UDP access if registration repeatedly fails.

## Relay behavior

Optional H.265 priority tries 172.232.160.170, then .172, then .160 using fresh relay service addresses from the configured device lookups. Reference lookups reflect this deployment's previous assignments (cam2/cam4, cam3 and cam1 respectively). Each camera registers with its own credentials and session. Availability and throughput depend on Reolink. Turn priority off under `multicam options` if these addresses are unavailable in your region. The priority list is experimental and may change.

TrackMix zoom uses only channel 1 main on cam1. With zoom enabled, cam1 starts with the H.265 hint. Other cameras start with normal discovery, then reconnect once if their main video headers indicate H.265. A finished reader or around 25 seconds without incoming video triggers failover. Low FPS alone does not. Healthy fallback sessions stay connected. An explicit authentication failure stops retries until corrected and restarted.

## Security

Root-only files live under /etc/reolink-live. Systemd provides camera and YouTube credentials to separate services. Keep the machine private. Local users with process-list access may see the stream key in FFmpeg arguments, and local processes can view loopback feeds. Protect logs as they may include relay addresses and partial UIDs. Never post the credentials, keys, private recordings or unredacted process listings.

## Development

The release includes the complete build sources. The Git checkout excludes the prebuilt binary. To build from a checkout on Debian amd64, install build-essential, pkg-config and a Rust toolchain manager with Rust 1.94.1. Run `bash build.sh` as an unprivileged user, then `python3 tests/check.py` with FFmpeg installed. The test generates four solid-color inputs and audio, checks the four corners and centers, verifies output codecs and tests the last-frame behavior without accessing cameras or YouTube.

The vendored Rust code is based on [mgc8/bairelay at 6fc5359](https://github.com/mgc8/bairelay/tree/6fc5359b6f8a086e4041c61f4e2782379ad81171) with changes for remote streaming, TrackMix telephoto selection, UDP handling, HEVC framing and relay priority. Upstream test fixtures are included. The upstream HA lab and its authentication fixture are excluded. See LICENSE for AGPL-3.0-or-later terms and vendor/bairelay/src-font-license.txt for the bundled font.
