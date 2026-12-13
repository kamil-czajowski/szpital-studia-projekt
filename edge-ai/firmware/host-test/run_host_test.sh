#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
OUT="${TMPDIR:-/tmp}/smartmed-edge-ai-host-test"
c++ -std=c++11 -O2 -Wall -Wextra "$ROOT/firmware/host-test/host_test.cpp" -o "$OUT"
"$OUT"
