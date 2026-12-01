#!/usr/bin/env bash
# The Python tools in requirements.txt. Called from icpp-pro's siblings-verify,
# ICPP_PRO_REF and ICPP_CANDID_REF name the icpp-pro and icpp-candid commits to
# build and test with, in place of the pinned releases.
set -euo pipefail

pip install -r requirements.txt
if [ -n "${ICPP_PRO_REF:-}" ]; then
  # Forced: pip keeps an installed release that has the same version number
  pip install --force-reinstall --no-deps \
    "icpp-candid @ git+https://github.com/icppWorld/icpp-candid@${ICPP_CANDID_REF:?}" \
    "icpp-pro @ git+https://github.com/icppWorld/icpp-pro@${ICPP_PRO_REF}"
  pip freeze | grep -E '^icpp-(pro|candid) @ ' # the commits installed
fi
icpp --version
