#!/usr/bin/env bash
# Build xgc-module-host for one distribution and architecture.
#
# Artifact interface:
#   --binary FILE   the xgc-module-host ELF. This script does not build or invent it. CI passes the
#                   output of ci_build_host.sh; a host release passes the final host build. The binary
#                   must be linked against glibc 2.27 so one host ELF serves bionic, focal and noble.
#   the four frame links are not an input. This script compiles them from modules/ against this
#                   tree's SDK 0.3.0 and installs only
#                   /usr/lib/xgc/modules/libxgc_{peer_link,peer_link_8k,shm_bridge,shm_bridge_8k}.so.
#                   ci_package.sh runs this inside the distro image, so each distro's package links
#                   its own libjsoncpp. Depends is dpkg-shlibdeps of the host ELF and those four libraries.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

usage() { echo 'usage: build_host_deb.sh --distribution D --architecture amd64|arm64 --binary FILE --output DIR [--rust-notices FILE]' >&2; exit 2; }
distribution=""; architecture=""; binary=""; output=""; rust_notices=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --distribution) distribution="${2:?}"; shift 2;;
    --architecture) architecture="${2:?}"; shift 2;;
    --binary) binary="${2:?}"; shift 2;;
    --output) output="${2:?}"; shift 2;;
    --rust-notices) rust_notices="${2:?}"; shift 2;;
    *) usage;;
  esac
done
[[ -n "$distribution" && -n "$architecture" && -n "$binary" && -n "$output" ]] || usage
[[ "$architecture" == amd64 || "$architecture" == arm64 ]] || usage
[[ -x "$binary" ]] || { echo "not an executable file: $binary" >&2; exit 2; }

package=xgc-module-host
version="$(apt_version "$distribution")"
mkdir -p -- "$output"
output="$(cd "$output" && pwd -P)"
work="$(mktemp -d)"
trap 'rm -rf -- "$work"' EXIT

tree="$work/package"
install -D -m 0755 -s "$binary" "$tree/usr/bin/xgc-module-host"
install -D -m 0644 "$root/process-definitions/xgc-module-host.json" \
  "$tree/usr/share/xgc/process-definitions/xgc-module-host.json"
install -D -m 0644 "$root/README.md" "$tree/usr/share/doc/$package/README.md"
for doc in architecture manifest control-api; do
  install -D -m 0644 "$root/docs/$doc.md" "$tree/usr/share/doc/$package/$doc.md"
done
install -D -m 0644 "$root/docs/examples/entity.toml" "$tree/usr/share/doc/$package/examples/entity.toml"
install_link_modules "$tree" "$work/modules"
depends="$(shlib_depends "$tree/usr/bin/xgc-module-host" \
  "$tree/usr/lib/xgc/modules/libxgc_peer_link.so" \
  "$tree/usr/lib/xgc/modules/libxgc_peer_link_8k.so" \
  "$tree/usr/lib/xgc/modules/libxgc_shm_bridge.so" \
  "$tree/usr/lib/xgc/modules/libxgc_shm_bridge_8k.so")"
for req in "$root/LICENSE" "$root/NOTICE"; do
  [[ -f "$req" && -s "$req" && ! -L "$req" ]] || { echo "missing, empty, or symlinked license/notice file: $req" >&2; exit 1; }
  ! LC_ALL=C grep -q $'\r' "$req" || { echo "CR found in $req" >&2; exit 1; }
  ! grep -Eiq '(^|[^A-Za-z0-9_])(PENDING|TODO|FIXME)([^A-Za-z0-9_]|$)|MISSING LICENSE|DO NOT PUBLISH|VERIFY BEFORE' "$req" || { echo "placeholder found in $req" >&2; exit 1; }
done
grep -Fq 'Apache License' "$root/LICENSE" && grep -Fq 'Version 2.0' "$root/LICENSE" || { echo "invalid Apache-2.0 LICENSE" >&2; exit 1; }
rust_notices="${rust_notices:-${binary}.third-party-notices.txt}"
[[ -f "$rust_notices" && -s "$rust_notices" && ! -L "$rust_notices" ]] || { echo "missing, empty, or symlinked Rust notices file: $rust_notices" >&2; exit 1; }
! LC_ALL=C grep -q $'\r' "$rust_notices" || { echo "CR found in Rust notices file: $rust_notices" >&2; exit 1; }
! grep -Eiq '(^|[^A-Za-z0-9_])(PENDING|TODO|FIXME)([^A-Za-z0-9_]|$)|MISSING LICENSE|DO NOT PUBLISH|VERIFY BEFORE' "$rust_notices" || { echo "placeholder found in Rust notices file: $rust_notices" >&2; exit 1; }
grep -Fq 'Files: rust-crate/' "$rust_notices" || { echo "Rust notices file lacks 'Files: rust-crate/' third-party entries: $rust_notices" >&2; exit 1; }

case "$architecture" in
  amd64) target=x86_64-unknown-linux-gnu ;;
  arm64) target=aarch64-unknown-linux-gnu ;;
esac
for marker in "Comment: Target $target" \
    " Host SHA256 $(sha256sum "$binary" | cut -d" " -f1)" \
    " Cargo.lock SHA256 $(sha256sum "$root/Cargo.lock" | cut -d" " -f1)" \
    " Notices SHA256 $(tail -n +6 "$rust_notices" | sha256sum | cut -d" " -f1)" \
    "Files: rust-stdlib/*" " --- COPYRIGHT-library.html ---" \
    " --- licenses/Apache-2.0.txt ---" " --- licenses/MIT.txt ---"; do
  grep -Fxq "$marker" "$rust_notices" || { echo "Rust attribution does not match the locked host" >&2; exit 1; }
done
grep -Fq "Files: rust-crate/xgc-xrpc-" "$rust_notices" || { echo "missing XRPC attribution" >&2; exit 1; }

mkdir -p "$tree/usr/share/doc/$package"
{
  printf 'Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/\n'
  printf 'Upstream-Name: xgc-module\n'
  printf 'Upstream-Contact: XGroundControl Maintainers <apt@xgroundcontrol.com>\n'
  printf 'Source: https://github.com/XGroundControl/xgc-module\n\n'
  printf 'Files: *\n'
  printf 'Copyright: 2026 XGC Team\n'
  printf 'License: Apache-2.0\n'
  printf 'Comment: Full Apache License 2.0 text appears in the standalone Apache-2.0 stanza below.\n'
  printf ' Current executable: /usr/bin/xgc-module-host. Original notice follows.\n'
  tr -d '\r' < "$root/NOTICE" | awk '{ if ($0 == "") print " ."; else print " " $0 }'
  printf '\n'
  cat "$rust_notices"
  printf '\nLicense: Apache-2.0\n'
  tr -d '\r' < "$root/LICENSE" | awk '{ if ($0 == "") print " ."; else print " " $0 }'
} > "$tree/usr/share/doc/$package/copyright"
chmod 0644 "$tree/usr/share/doc/$package/copyright"
mkdir -p "$tree/DEBIAN"
cat > "$tree/DEBIAN/control" <<CONTROL
Package: $package
Version: $version
Section: utils
Priority: optional
Architecture: $architecture
Maintainer: XGroundControl Maintainers <apt@xgroundcontrol.com>
Depends: $depends
Suggests: libxgc-module-dev
Description: Same-entity module host
 Runs the algorithm modules of one entity (one robot) in one process:
 typed zero-copy channels, an event-driven scheduler, step budgets with hang
 isolation, hot-plug and an XRPC control plane on a Unix socket. Installs the
 frame links peer_link and shm_bridge, each for the 2k and 8k frame classes.
CONTROL
reproducible "$tree"
deb="$output/${package}_${version}_${architecture}.deb"
install_deb "$tree" "$deb"
printf '%s\n' "$deb"
