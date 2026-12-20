#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
mode=${1:-install}
case "$mode" in install|--migrate|--restore) ;; *) echo 'Usage: bash install.sh [--migrate|--restore]'; exit 2;; esac
[[ $EUID == 0 && $(dpkg --print-architecture) == amd64 && -d /run/systemd/system ]] || { echo 'Requires root on Debian amd64 with systemd'; exit 1; }
app=/opt/reolink-multicam
conf=/etc/reolink-live
units=/etc/systemd/system
save=/var/backups/reolink-multicam-legacy
files=(reolink-live.service reolink-youtube.service reolink-live.service.d/85-clear-transport.conf reolink-live.service.d/95-zoom.conf reolink-live.service.d/98-hevc-relay.conf)
if [[ $mode == --restore ]]; then
    [[ -f "$save/ready" ]] || { echo 'No legacy backup found'; exit 1; }
    for file in "${files[@]}"; do
        if [[ -f "$save/$file" ]]; then install -D -m644 "$save/$file" "$units/$file"; fi
    done
    systemctl daemon-reload
    echo 'Old service definitions restored. Apply with systemctl restart reolink-live reolink-youtube when ready.'
    exit 0
fi
if [[ -f SHA256SUMS ]]; then sha256sum --quiet -c SHA256SUMS; fi
[[ -x dist/bairelay ]] || { echo 'Use the Debian release tarball or build first with bash build.sh'; exit 1; }
./dist/bairelay --version
legacy=0
for service in reolink-live reolink-youtube; do
    file="$units/$service.service"
    if [[ -e "$file" ]] && ! grep -qx '# Managed by reolink-multicam' "$file"; then
        if ! grep -q '^ExecStart=/.*opt/bairelay-live-1cae319/' "$file"; then echo "Unrecognized unit $file. Stopping."; exit 1; fi
        legacy=1
    fi
done
if (( legacy )); then
    if [[ $mode != --migrate ]]; then echo 'Existing installation detected. Read README.md and use --migrate to keep credentials.'; exit 1; fi
    [[ ! -e "$save" ]] || { echo 'Legacy backup already exists. Refusing to overwrite it.'; exit 1; }
fi
if ! command -v ffmpeg >/dev/null || ! command -v python3 >/dev/null || ! command -v ss >/dev/null || [[ ! -s /etc/ssl/certs/ca-certificates.crt ]]; then
    apt-get update
    apt-get install -y --no-install-recommends ffmpeg python3 iproute2 ca-certificates
fi
/usr/bin/python3 -I -c 'import tomllib'
ffmpeg -hide_banner -encoders 2>/dev/null | grep -w libx264 >/dev/null
ffmpeg -hide_banner -protocols 2>/dev/null | grep -w rtmps >/dev/null
if ! id bairelay-live >/dev/null 2>&1; then
    useradd --system --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin bairelay-live
fi
install -d -m700 "$conf"
install -d -m755 "$app" /usr/local/sbin
for file in bairelay worker.py monitor.py; do
    src="$file"
    if [[ "$file" == bairelay ]]; then src=dist/bairelay; fi
    install -m755 "$src" "$app/$file.new"
    mv -f "$app/$file.new" "$app/$file"
done
install -m755 bin/multicam /usr/local/sbin/multicam
if (( legacy )); then
    install -d -m700 "$save"
    for file in "${files[@]}"; do
        if [[ -f "$units/$file" ]]; then install -D -m600 "$units/$file" "$save/$file"; fi
    done
    touch "$save/ready"
    for file in "${files[@]:2}"; do
        if [[ -f "$save/$file" ]]; then rm -- "$units/$file"; fi
    done
    if [[ ! -e "$conf/options" ]]; then
        (umask 077; printf '%s\n' BAIRELAY_TRACKMIX_ZOOM=cam1 BAIRELAY_HEVC_PRIORITY=1 BAIRELAY_KNOWN_HEVC=cam1 AUDIO_CAMERA=2 >"$conf/options")
    fi
fi
for service in reolink-live reolink-youtube; do
    install -m644 "systemd/$service.service" "$units/$service.service"
done
systemctl daemon-reload
echo 'Installed. No service restart requested.'
if (( legacy )); then
    echo 'Run multicam restart when ready for a brief broadcast interruption.'
else
    echo 'Run multicam setup, multicam check, then multicam start when ready.'
fi
