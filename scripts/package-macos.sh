#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ "$(uname -s)" == Darwin ]] || { echo "This build requires macOS" >&2; exit 1; }
arch="$(uname -m)"
case "$arch" in
  arm64) uv_arch=aarch64 ;;
  x86_64) uv_arch=x86_64 ;;
  *) echo "Unsupported architecture: $arch" >&2; exit 1 ;;
esac
root="$PWD"
toolchain="$root/.build/python-download"
package="$root/.build/package-$arch"
runtime="$package/engine-runtime"
mkdir -p "$toolchain" "$runtime" "$root/artifacts"
uv python install --install-dir "$toolchain" --no-bin 3.11.15
python_base="$toolchain/cpython-3.11.15-macos-$uv_arch-none"
if [[ ! -x "$runtime/python/bin/python3" || "$root/uv.lock" -nt "$runtime/.lock-installed" ]]; then
  mkdir -p "$runtime/python"
  echo "Preparing Python wheel environment"
  new_python="$package/python-new"
  rm -rf "$new_python"
  ditto "$python_base" "$new_python"
  uv export --locked --no-dev --no-emit-project --format requirements-txt -o "$package/requirements.txt" >/dev/null
  uv pip install --python "$new_python/bin/python3" --target "$new_python/lib/python3.11/site-packages" \
    --require-hashes -r "$package/requirements.txt"
  rm -rf "$runtime/python"
  mv "$new_python" "$runtime/python"
  touch "$runtime/.lock-installed"
fi
mkdir -p "$runtime/engine" "$runtime/models" "$runtime/exiftool/lib"
rsync -a --delete --exclude '__pycache__' "$root/engine/" "$runtime/engine/"
cp "$root/models/manifest.json" "$runtime/models/"
swiftc -O -target "$arch-apple-macos13.0" engine/thumbnails/macos/DecodeHEIF.swift -o "$runtime/momentcull-heif"
exif_prefix="$(brew --prefix exiftool)"
# ExifTool uses a relative lib directory. The packaged Perl libraries are pure Perl.
cp "$exif_prefix/libexec/bin/exiftool" "$runtime/exiftool/exiftool"
chmod u+w "$runtime/exiftool/exiftool"
sed -i '' '1s|^#!.*|#!/usr/bin/perl|' "$runtime/exiftool/exiftool"
rsync -a "$exif_prefix/libexec/lib/perl5/Image/" "$runtime/exiftool/lib/Image/"
rsync -a "$exif_prefix/libexec/lib/perl5/File/" "$runtime/exiftool/lib/File/"
cp "$exif_prefix/README" "$runtime/exiftool/README"
"$runtime/exiftool/exiftool" -ver
cp "$root/models/NOTICE.md" "$runtime/models/"
cp "$root/docs/third-party.md" "$root/docs/LICENSE-shadcn-ui.txt" "$runtime/"
cp "$root/models/APACHE-2.0.txt" "$runtime/models/"

(cd apps/desktop && npm run tauri -- build --bundles app -- --locked)
app="$root/apps/desktop/src-tauri/target/release/bundle/macos/MomentCull.app"
"$runtime/python/bin/python3" "$root/scripts/collect_notices.py" "$root" "$runtime" "$arch"
ditto "$runtime" "$app/Contents/Resources/engine-runtime"
codesign --force --sign - "$app"
codesign --verify --strict "$app"
local_artifact="$root/artifacts/MomentCull.app"
rm -rf "$local_artifact"
ditto "$app" "$local_artifact"
if [[ "${1:-}" == "--dmg" ]]; then
  version="$(/usr/libexec/PlistBuddy -c 'Print CFBundleShortVersionString' "$app/Contents/Info.plist")"
  image="MomentCull-$version-$arch.dmg"
  stage="$(mktemp -d)"
  trap 'rm -rf "$stage"' EXIT
  ditto "$app" "$stage/MomentCull.app"
  ln -s /Applications "$stage/Applications"
  hdiutil create -ov -volname MomentCull -srcfolder "$stage" -format UDZO "$root/artifacts/$image"
  (cd "$root/artifacts" && shasum -a 256 "$image" > "$image.sha256")
fi
