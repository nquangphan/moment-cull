#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
for item in uv node npm cargo exiftool swiftc; do
  command -v "$item" >/dev/null || { echo "Missing dependency: $item" >&2; exit 1; }
done
uv sync --locked --python 3.11
npm ci --prefix apps/desktop --no-audit --no-fund
cargo fetch --locked --manifest-path apps/desktop/src-tauri/Cargo.toml
mkdir -p .build
swiftc -O -target "$(uname -m)-apple-macos13.0" engine/thumbnails/macos/DecodeHEIF.swift -o .build/momentcull-heif
