#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p dist
export CARGO_TARGET_DIR="$PWD/target"
(cd vendor/bairelay && CARGO_PROFILE_RELEASE_OPT_LEVEL=2 cargo build --locked --release --bin bairelay)
install -m755 target/release/bairelay dist/bairelay
