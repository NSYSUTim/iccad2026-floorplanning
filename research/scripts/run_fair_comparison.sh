#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
export PYTHONUNBUFFERED=1
export PYTHONPATH="$ROOT/vendor/Trinity/src:$ROOT/vendor/FloorSet/iccad2026contest:$ROOT${PYTHONPATH:+:$PYTHONPATH}"
PYTHON=.venv-fair-linux/bin/python
if [[ -f results/fair_comparison/setup/native_python.txt ]]; then
    candidate="$(cat results/fair_comparison/setup/native_python.txt)"
    if [[ ! -x "$candidate" ]]; then
        echo 'Declared native environment missing; rerun launch_fair_linux.sh' >&2
        exit 3
    fi
    PYTHON="$candidate"
fi
"$PYTHON" scripts/build_fair_parsac.py > results/fair_comparison/setup/parsac_build.log 2>&1
FLOORPLAN_SOLVER_THREADS=1 "$PYTHON" -m pytest tests/test_native_socp.py tests/test_exact_area.py tests/test_quality_bound.py tests/test_input_equivalence.py -q --capture=sys > results/fair_comparison/setup/validation.log 2>&1
run_suite() {
    for attempt in 1 2 3; do
        if "$PYTHON" -u scripts/fair_suite.py "$@"; then return 0; else status=$?; fi
        if [[ "$status" != 2 ]]; then return "$status"; fi
    done
    return 2
}
run_suite --pilot
run_suite
