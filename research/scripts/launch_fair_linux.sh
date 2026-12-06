#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
# A single WSL session keeps the declared environment alive for the whole suite.
bash scripts/prepare_fair_native.sh
exec bash scripts/run_fair_comparison.sh
