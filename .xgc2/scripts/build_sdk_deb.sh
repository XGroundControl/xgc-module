#!/usr/bin/env bash
# Build libxgc-module-dev (the header-only SDK, architecture all) for one distribution.
# No compiler is involved, so the bytes are the same for every distribution; only the version
# suffix differs.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

usage() { echo 'usage: build_sdk_deb.sh --distribution bionic|focal|noble --output DIR' >&2; exit 2; }
distribution=""; output=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --distribution) distribution="${2:?}"; shift 2;;
    --output) output="${2:?}"; shift 2;;
    *) usage;;
  esac
done
[[ -n "$distribution" && -n "$output" ]] || usage

package=libxgc-module-dev
version="$(apt_version "$distribution")"
mkdir -p -- "$output"
output="$(cd "$output" && pwd -P)"
work="$(mktemp -d)"
trap 'rm -rf -- "$work"' EXIT

# CMake 3.10 (Ubuntu 18.04) has neither -S/-B nor --install: configure from the build directory and
# install through the build tool.
mkdir -p "$work/build"
(cd "$work/build" && cmake "$root/sdk" -DCMAKE_INSTALL_PREFIX=/usr > /dev/null)
DESTDIR="$work/package" cmake --build "$work/build" --target install > /dev/null
for req in "$root/LICENSE" "$root/NOTICE"; do
  [[ -f "$req" && -s "$req" && ! -L "$req" ]] || { echo "missing, empty, or symlinked license/notice file: $req" >&2; exit 1; }
  ! LC_ALL=C grep -q $'\r' "$req" || { echo "CR found in $req" >&2; exit 1; }
  ! grep -Eiq '(^|[^A-Za-z0-9_])(PENDING|TODO|FIXME)([^A-Za-z0-9_]|$)|MISSING LICENSE|DO NOT PUBLISH|VERIFY BEFORE' "$req" || { echo "placeholder found in $req" >&2; exit 1; }
done
grep -Fq 'Apache License' "$root/LICENSE" && grep -Fq 'Version 2.0' "$root/LICENSE" || { echo "invalid Apache-2.0 LICENSE" >&2; exit 1; }
mkdir -p "$work/package/usr/share/doc/$package"
{
  printf 'Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/\n'
  printf 'Upstream-Name: xgc-module\n'
  printf 'Upstream-Contact: XGroundControl Maintainers <apt@xgroundcontrol.com>\n'
  printf 'Source: https://github.com/XGroundControl/xgc-module\n\n'
  printf 'Files: *\n'
  printf 'Copyright: 2026 XGC Team\n'
  printf 'License: Apache-2.0\n'
  printf 'Comment: Header-only SDK. sdk/include/xgc/sdk/json_config.hpp references\n'
  printf ' optional external consumer dependency jsoncpp (not bundled here).\n'
  tr -d '\r' < "$root/NOTICE" | awk '{ if ($0 == "") print " ."; else print " " $0 }'
  printf ' .\n'
  tr -d '\r' < "$root/LICENSE" | awk '{ if ($0 == "") print " ."; else print " " $0 }'
} > "$work/package/usr/share/doc/$package/copyright"
chmod 0644 "$work/package/usr/share/doc/$package/copyright"
mkdir -p "$work/package/DEBIAN"
cat > "$work/package/DEBIAN/control" <<CONTROL
Package: $package
Version: $version
Section: libdevel
Priority: optional
Architecture: all
Maintainer: XGroundControl Maintainers <apt@xgroundcontrol.com>
Description: xgc-module SDK: the module ABI header
 Header-only C and C++ SDK for modules of the xgc2-module host. Installs
 <xgc/module.h> (the ABI), <xgc/frame.h> (byte frames), the C++ module SDK
 <xgc/sdk/*.hpp> (host view, JSON configuration, in-test host) and the
 xgc_module CMake package with the imported target xgc_module::sdk. No
 library, no runtime.
CONTROL
reproducible "$work/package"
deb="$output/${package}_${version}_all.deb"
install_deb "$work/package" "$deb"
printf '%s\n' "$deb"
