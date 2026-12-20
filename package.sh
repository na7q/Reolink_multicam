#!/bin/bash
# Create a release from committed source and the local amd64 build.
set -euo pipefail
cd "$(dirname "$0")"
test -x dist/bairelay
git diff --quiet HEAD -- || { echo 'Commit changes before packaging'; exit 1; }
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
git archive HEAD --prefix=reolink-multicam/ | tar xf - -C "$stage"
tree=$stage/reolink-multicam
install -Dm755 dist/bairelay "$tree/dist/bairelay"
git rev-parse HEAD >"$tree/REVISION"
(cd "$tree"; find . -type f ! -name SHA256SUMS -print0 | LC_ALL=C sort -z | xargs -0 sha256sum >SHA256SUMS)
name=reolink-multicam-v1.0.0-debian-amd64.tar.gz
tar --owner=0 --group=0 --mtime="@$(git log -1 --format=%ct)" -czf "../$name" -C "$stage" reolink-multicam
(cd ..; sha256sum "$name" >"$name.sha256")
