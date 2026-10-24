#!/usr/bin/env bash
# Download PyFLP's GPL-3.0 test assets (real FL Studio files) for the optional fixture tests.
# They are not committed here. Tests look in packages/translator/tests/assets/pyflp by default,
# or wherever NODAW_PYFLP_ASSETS points.
set -euo pipefail
REF="${PYFLP_REF:-master}"
BASE="https://raw.githubusercontent.com/demberto/PyFLP/${REF}/tests/assets"
DEST="${NODAW_PYFLP_ASSETS:-$(cd "$(dirname "$0")/.." && pwd)/packages/translator/tests/assets/pyflp}"
mkdir -p "$DEST/fst"
curl -fsSL "$BASE/FL%2020.8.4.flp" -o "$DEST/FL 20.8.4.flp"
for f in soundgoodizer fruity-wrapper fruity-soft-clipper fruity-fast-dist fruity-balance fruity-send fruity-stereo-enhancer fruity-blood-overdrive; do
  curl -fsSL "$BASE/plugins/$f.fst" -o "$DEST/fst/$f.fst"
done
echo "Fixtures in $DEST"
