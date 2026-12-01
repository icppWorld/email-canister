#!/usr/bin/env bash
# What a pull request's changed files, one per line on stdin, ask of CI:
#   run-tests=false when only docs changed;
#   toolchain=true when the Docker toolchain or the release build changed,
#   which only reproducible-build builds. docker/.env carries the icpp-pro pin,
#   .dockerignore what the image's build copies.
set -euo pipefail
export LC_ALL=C # a name that is not UTF-8 is still a line, not binary

files=$(cat)
code=$(grep -vE '^docs/|\.md$' <<<"$files" || true)
run=true
if [ -n "$files" ] && [ -z "$code" ]; then run=false; fi
toolchain=false
if grep -qE '^(docker/|\.dockerignore$|scripts/build_(wasm|webmail)_docker\.sh$|scripts/make-release-zip\.sh$)' <<<"$code"; then
  toolchain=true
fi
echo "run-tests=$run"
echo "toolchain=$toolchain"
