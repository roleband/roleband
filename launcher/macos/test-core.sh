#!/usr/bin/env bash
set -euo pipefail

LAUNCHER_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TOOLCHAIN_BIN="$(dirname "$(xcrun --find swiftc)")"
TESTING_PLUGIN="$TOOLCHAIN_BIN/../lib/swift/host/plugins/testing/libTestingMacros.dylib"
TEST_OPTIONS=(--disable-xctest)
if [ -f "$TESTING_PLUGIN" ]; then
  TEST_OPTIONS+=(-Xswiftc -load-plugin-library -Xswiftc "$TESTING_PLUGIN")
fi
TESTS=(swift test --package-path "$LAUNCHER_ROOT" "${TEST_OPTIONS[@]}" "$@")

LOG="$(mktemp "${TMPDIR:-/tmp}/launcher-tests.XXXXXX")"
trap 'rm -f "$LOG"' EXIT
# On a terminal `script` keeps the tests on one, which they write to a line at a time.
if [ -t 1 ]; then
  script -q "$LOG" "${TESTS[@]}"
else
  "${TESTS[@]}" 2>&1 | tee "$LOG"
fi

# `swift test` passes when a test process exits with status 0 before its last test.
# Every built bundle must report, unless an argument may select tests or another build.
BUNDLES=()
WHOLE=1
for option in "$@"; do
  case "$option" in --parallel|--no-parallel|--skip-build|-v|--verbose) ;; *) WHOLE= ;; esac
done
if [ -n "$WHOLE" ]; then
  PRODUCTS="$(swift build --package-path "$LAUNCHER_ROOT" --show-bin-path)"
  BUNDLES=("$(find -L "$PRODUCTS" -maxdepth 1 -name '*.xctest' | wc -l)")
fi
python3 "$LAUNCHER_ROOT/Tools/whole_test_run.py" "$LOG" ${BUNDLES[@]+"${BUNDLES[@]}"}
