#!/usr/bin/env bash
# Retain only the checked Debian packages and manifests on the public runner.
set -euo pipefail
version="$(awk '/^version:/ {print $2;exit}' .xgc2/product.yml)"
[[ -n "$version" && "$(git rev-parse HEAD)" = "$GITHUB_SHA" ]]
binary="${RUNNER_TEMP:?}/host/xgc-module-host"
[[ -x "$binary" && -s "${binary}.third-party-notices.txt" ]]
for distribution in bionic focal noble; do
  stage=".ci/artifacts/$distribution"
  .xgc2/scripts/ci_package.sh --distribution "$distribution" --architecture "$ARCHITECTURE" \
    --binary "$binary" --output "$stage/debs"
  python3 .xgc2/scripts/xgc2_artifact_manifest.py build \
    --deb-dir "$stage/debs" --output-dir "$stage/manifests" \
    --product xgc-module --product-version "$version" \
    --distribution "$distribution" --architecture "$ARCHITECTURE" \
    --source-sha "$GITHUB_SHA" --ci-run-id "$GITHUB_RUN_ID" \
    --ci-workflow "$GITHUB_WORKFLOW" --ci-workflow-ref "$GITHUB_WORKFLOW_REF"
done
