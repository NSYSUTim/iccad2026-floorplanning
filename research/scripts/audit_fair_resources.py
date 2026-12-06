"""Read-only spot check of this benchmark's solver and native-child affinities.

Does not import numerical packages, attach debuggers, or change any process.
Its source digest is recorded independently of the frozen solver protocol.
"""
import argparse
import datetime
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'results/fair_comparison'


def cpus(value):
    result=set()
    for item in value.split(','):
        bounds=item.split('-')
        result.update(range(int(bounds[0]),int(bounds[-1])+1))
    return result


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--require-sa',action='store_true')
    args=parser.parse_args()
    expected=json.loads((OUT/'setup/system.json').read_text())['selected_logical_cpu']
    wanted={str(ROOT/'scripts/fair_worker.py'):'solver_parent',
            str(ROOT/'scripts/parsac_fair_worker.py'):'native_sa_child'}
    processes=[]
    for directory in Path('/proc').iterdir():
        if not directory.name.isdigit():continue
        try:
            argv=(directory/'cmdline').read_bytes().decode(errors='replace').split('\0')
            roles=[wanted[a] for a in argv if a in wanted]
            if not roles:continue
            threads=[]
            for task in (directory/'task').iterdir():
                try:
                    status=dict(line.split(':',1) for line in (task/'status').read_text().splitlines() if ':' in line)
                    allowed=status['Cpus_allowed_list'].strip()
                    threads.append({'tid':int(task.name),'allowed_cpus':allowed,
                                    'matches_one_cpu':cpus(allowed)=={expected}})
                except FileNotFoundError:continue
            processes.append({'pid':int(directory.name),'role':roles[0],'threads':threads})
        except (FileNotFoundError,ProcessLookupError,PermissionError):continue
    assert processes,'No benchmark solver active at audit time'
    if args.require_sa:assert any(p['role']=='native_sa_child' for p in processes),'SA child not active'
    assert all(p['threads'] and all(t['matches_one_cpu'] for t in p['threads']) for p in processes)
    record={'utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'expected_cpu':expected,
            'processes':processes,'all_observed_solver_threads_match':True,
            'audit_source_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    with (OUT/'setup/process_affinity_audits.jsonl').open('a') as stream:stream.write(json.dumps(record)+'\n')
    print(json.dumps(record),flush=True)


if __name__=='__main__':main()
