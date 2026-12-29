#!/usr/bin/env bash
# The XGC2 build image of an Ubuntu release, one place for the CI scripts: ci_image.sh bionic|focal|noble
# The images carry the compilers, cmake, the packaging tools and the Rust toolchain; CI installs nothing.
set -euo pipefail
case "${1:-}" in
  bionic) echo ghcr.io/xgc-team/xgc2-images/xgc2-build-bionic-dev:1.0.6@sha256:82c3260eefd4b1c200549c72807974d60f206faa878ed289c06d1f566fcba568 ;;
  focal) echo ghcr.io/xgc-team/xgc2-images/xgc2-build-focal-dev:1.0.0@sha256:d41236a6f40b6da579558d0d28ff6065eb1b796b043b29d1baafc3f1f6ab4208 ;;
  noble) echo ghcr.io/xgc-team/xgc2-images/xgc2-build-noble-dev:1.0.0@sha256:c6d65f38a18bf53c3c8826e3bb852775cc7e14d437ec20ec59f4064f83f49f0e ;;
  *) echo 'usage: ci_image.sh bionic|focal|noble' >&2; exit 2 ;;
esac
