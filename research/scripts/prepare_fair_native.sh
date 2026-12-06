#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
TARGET=/var/tmp/iccad-fair-20261206
mkdir -p "$TARGET"
tar -xf tmp/research/fair-linux-python.tar -C "$TARGET"
BASE="$TARGET/cpython-3.13.18-linux-x86_64-gnu"
chmod +x "$BASE/bin/python3.13"
"$BASE/bin/python3.13" -m venv --without-pip "$TARGET/venv"
tar -xf tmp/research/fair-linux-site.tar -C "$TARGET/venv/lib/python3.13"
cp "$ROOT/.venv-fair-linux/bin/ninja" "$TARGET/venv/bin/ninja"
chmod +x "$TARGET/venv/bin/ninja"
echo "$TARGET/venv/bin/python" > results/fair_comparison/setup/native_python.txt
"$TARGET/venv/bin/python" - <<'PY'
import sys,json,importlib.metadata as m,hashlib,subprocess
from pathlib import Path
root=Path.cwd()
record={'executable':sys.executable,'python':sys.version,
        'packages':{d.metadata['Name']:d.version for d in m.distributions()},
        'compiler':subprocess.run(['c++','--version'],capture_output=True,text=True).stdout,
        'archive_sha256':{p.name:hashlib.file_digest(p.open('rb'),'sha256').hexdigest()
          for p in [root/'tmp/research/fair-linux-python.tar',root/'tmp/research/fair-linux-site.tar']}}
normalize=lambda s:s.lower().replace('_','-')
installed={normalize(k):v for k,v in record['packages'].items()}
for line in (root/'results/fair_comparison/setup/requirements.linux.lock.txt').read_text().splitlines():
    if '==' in line:
        name,version=line.strip().split('==',1)
        assert installed[normalize(name)]==version,(name,version,installed.get(normalize(name)))
record['all_locked_package_versions_identical']=True
(root/'results/fair_comparison/setup/native_environment.json').write_text(json.dumps(record,indent=2,sort_keys=True))
print(json.dumps({'python':sys.executable,'packages':len(record['packages'])}),flush=True)
PY
