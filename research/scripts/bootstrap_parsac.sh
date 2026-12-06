#!/usr/bin/env bash
# A project-local Linux environment for the author's C++ PARSAC implementation.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export UV_CACHE_DIR="$ROOT/.cache/uv-linux"
export PIP_CACHE_DIR="$ROOT/.cache/pip-linux"
export TORCH_EXTENSIONS_DIR="$ROOT/.cache/torch-extensions-linux"
export MAX_JOBS=2
export PYTHONUNBUFFERED=1
mkdir -p "$UV_CACHE_DIR" "$TORCH_EXTENSIONS_DIR" "$ROOT/results/parsac_setup"
if [[ ! -f "$ROOT/.tools/uv-linux/uv/__main__.py" ]]; then
    python3 -m pip install --target "$ROOT/.tools/uv-linux" --cache-dir "$PIP_CACHE_DIR" uv==0.13.13
fi
export PYTHONPATH="$ROOT/.tools/uv-linux"
if [[ ! -f "$ROOT/.venv-parsac/pyvenv.cfg" ]]; then
    python3 -m uv venv --python /usr/bin/python3 "$ROOT/.venv-parsac"
fi
export PATH="$ROOT/.venv-parsac/bin:$ROOT/.tools/uv-linux/bin:$PATH"
python3 -m uv pip install --python "$ROOT/.venv-parsac/bin/python" \
    torch==2.7.1 --index-url https://download.pytorch.org/whl/cpu
python3 -m uv pip install --python "$ROOT/.venv-parsac/bin/python" \
    numpy==2.0.1 hydra-core==1.3.2 omegaconf==2.3.0 ninja
cd "$ROOT/vendor/parsac"
export PYTHONPATH="$ROOT/vendor/parsac"
"$ROOT/.venv-parsac/bin/python" -c \
    'import torch; print("Torch:",torch.__version__,flush=True); from src.c_src import ca_sa; print("PARSAC C++ import OK",flush=True)'
"$ROOT/.tools/uv-linux/bin/uv" pip freeze --python "$ROOT/.venv-parsac/bin/python" > "$ROOT/results/parsac_setup/requirements.lock.txt"
