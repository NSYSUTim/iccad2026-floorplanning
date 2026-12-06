#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
export UV_CACHE_DIR="$ROOT/.cache/uv-fair-linux"
export UV_PYTHON_INSTALL_DIR="$ROOT/.tools/python-fair-linux"
export PYTHONPATH="$ROOT/.tools/uv-linux"
export PYTHONUNBUFFERED=1
mkdir -p "$ROOT/results/fair_comparison/setup"
python3 -m uv python install 3.13.18
if [[ ! -f .venv-fair-linux/pyvenv.cfg ]]; then
    python3 -m uv venv --python 3.13.18 .venv-fair-linux
fi
python3 -m uv pip install --python .venv-fair-linux/bin/python torch==2.15.0 torchvision==0.29.2 --index-url https://download.pytorch.org/whl/cpu
python3 -m uv pip install --python .venv-fair-linux/bin/python -r results/fair_comparison/setup/requirements.input.txt
python3 -m uv pip freeze --python .venv-fair-linux/bin/python > results/fair_comparison/setup/requirements.linux.lock.txt
.venv-fair-linux/bin/python -c 'import sys,torch,numpy,scipy,cvxpy,numba; print(sys.version); print(torch.__version__,numpy.__version__,scipy.__version__,cvxpy.__version__,numba.__version__)'
