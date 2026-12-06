"""Low-overhead Windows host CPU sampling; no application inventory or data."""
import ctypes
import json
import os
import time
from pathlib import Path
from ctypes import wintypes

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'results/fair_comparison'


def times():
    values=[wintypes.FILETIME() for _ in range(3)]
    if not ctypes.windll.kernel32.GetSystemTimes(*(ctypes.byref(v) for v in values)):
        raise ctypes.WinError()
    return [v.dwHighDateTime*2**32+v.dwLowDateTime for v in values]


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    (OUT/'setup').mkdir(parents=True,exist_ok=True)
    (OUT/'setup/host_system.json').write_text(json.dumps({'logical_cpu_count':os.cpu_count()},indent=2))
    (OUT/'host_monitor_pid.txt').write_text(str(os.getpid()))
    stop=OUT/'monitor.stop'
    old=times(); stamp=time.perf_counter()
    with (OUT/'host_cpu.jsonl').open('a',encoding='utf-8',buffering=1) as stream:
        while not stop.exists():
            time.sleep(1)
            now=times(); elapsed=time.perf_counter()-stamp; stamp=time.perf_counter()
            idle,kernel,user=[a-b for a,b in zip(now,old)];old=now
            total=kernel+user
            row={'epoch':time.time(),'busy_percent':100*(1-idle/max(total,1)),
                 'sample_seconds':elapsed}
            stream.write(json.dumps(row)+'\n')


if __name__=='__main__':main()
