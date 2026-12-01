#!/usr/bin/env bash
# What a pull request's changed files, one per line on stdin, ask of CI:
#   run-tests=false when only docs changed;
#   toolchain=true when the toolchain pins or the Docker build changed, which
#   only reproducible-build builds.
set -euo pipefail

files=$(cat)
run=true
if [ -n "$files" ] && ! grep -qvE '^docs/|\.md$' <<<"$files"; then run=false; fi
toolchain=false
if grep -qE '^(requirements\.txt$|docker/)' <<<"$files"; then toolchain=true; fi
echo "run-tests=$run"
echo "toolchain=$toolchain"
