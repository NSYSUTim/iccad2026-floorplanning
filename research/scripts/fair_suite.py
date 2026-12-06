"""Serial, host-load-gated driver for resource-controlled method comparisons."""
import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from fair_configurations import CONFIGS, COMMON
OUT=ROOT/'results/fair_comparison'


def host_samples(start=0.,end=float('inf')):
    path=OUT/'host_cpu.jsonl'
    if not path.exists():return []
    rows=[]
    for line in path.read_text().splitlines():
        try:r=json.loads(line)
        except json.JSONDecodeError:continue
        if start<=r['epoch']<=end:rows.append(r['busy_percent'])
    return rows


def wait_quiet():
    start=time.time()
    while True:
        values=host_samples(time.time()-6)
        if len(values)>=4 and sum(values)/len(values)<=20:return
        print(json.dumps({'status':'waiting_for_quiet_host','seconds':round(time.time()-start)}),flush=True)
        if time.time()-start>600:raise RuntimeError('Host not sufficiently idle; no timing claim made')
        time.sleep(5)


def freeze_protocol(pilot=False):
    OUT.mkdir(parents=True,exist_ok=True)
    files=list((ROOT/'solvers').glob('*.py'))+[ROOT/'scripts'/n for n in
        ['fair_configurations.py','fair_worker.py','fair_suite.py','fair_host_monitor.py',
         'build_fair_parsac.py','parsac_fair_worker.py']]
    files += [ROOT/'scripts/run_robustness.py',ROOT/'vendor/parsac/src/sa_config.py']
    files += list((ROOT/'vendor/Trinity/src').rglob('*.py'))
    files += [p for p in (ROOT/'vendor/FloorSet/iccad2026contest').glob('*.py')
              if p.name!='iccad2026_evaluate.py']
    for name in ['alpha','astra','opc']:
        files+=list((ROOT/'tmp/research/public_baselines'/name).glob('*.py'))
    files += [ROOT/'vendor/FloorSet/iccad2026contest/iccad2026_evaluate.py',
              ROOT/'vendor/parsac/src/c_src/ca_sa.cpp',ROOT/'scripts/bootstrap_fair_linux.sh',
              ROOT/'scripts/run_fair_comparison.sh',OUT/'setup/inputs_manifest.json']
    files += [ROOT/'scripts/prepare_fair_native.sh',ROOT/'scripts/launch_fair_linux.sh']
    if (OUT/'setup/native_environment.json').exists():files.append(OUT/'setup/native_environment.json')
    files.append(OUT/'setup/host_system.json')
    host_cpu_count=json.loads((OUT/'setup/host_system.json').read_text())['logical_cpu_count']
    solver_share=100./host_cpu_count
    files += sorted((OUT/'setup').glob('requirements*.txt'))
    if (OUT/'setup/parsac_build.json').exists():files.append(OUT/'setup/parsac_build.json')
    sources={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    protocol={'version':1,'configs':CONFIGS,'common_environment':COMMON,'repeats':3,
              'seeds':[20261206,20261207,20261208],'dataset':'Existing official public validation100; no new quality data',
              'resource':'One identical allowed Linux logical CPU for every solver and descendants; CPU-only',
              'order':'Method order rotated by 4 configurations per repetition; shared randomized case order per repetition',
              'warmup':'One identical synthetic21 case (seed903070), not included in timed quality cases; costs separately recorded',
              'quality':'Unmodified official quality at R=1, plus original QA nonnegativity audit',
              'comparison':'Joint quality/time tables and empirical Pareto fronts across declared presets. No quality-only algorithm ranking across unequal time.',
              'budgets':'Steps are method-specific. Two predeclared search levels for tunable related methods; actual end-to-end solve time is measured.',
              'native_threads':1,'extra_workers':1,
              'host_load_gate':{'pre_mean_max':20,'background_mean_allowance':20,'background_p95_allowance':35,
                'accepted_total_mean_max':20+solver_share,'accepted_total_p95_max':35+solver_share,
                'nominal_single_solver_core_percent':solver_share,
                'interpretation':'During solve, total host thresholds include the one CPU already granted to the solver; raw total load is retained. This is a nominal capacity allowance, not an exact external-load measurement.',
                'window':'Union of actual solve intervals. Cold initialization and external grading excluded; full-process load separately retained.'},
              'source_sha256':sources,
              'limitations':['The 100 cases have already been used for development; this controls resources, not generalization.',
                             'WSL logical CPU affinity is not a claim of a physically isolated bare-metal core.',
                             'Baseline capabilities and Problem-C ports are disclosed; full parallel original-paper results are not claimed.',
                             'No equal historical hyperparameter-tuning effort is claimed.'],
              'parsac_port':['Single native CA-SA worker with O3','Weighted nets','Exact edge-contact grouping',
                             'Synchronized MIB shape moves','Hard-only rounding/legalization fallback; no Trinity model or joint SOCP']}
    expected='76d8690728697eac9632654bc4b28b8fa21703082ca0490ac6bf6c2166cea797'
    assert sources['vendor/FloorSet/iccad2026contest/iccad2026_evaluate.py']==expected
    path=OUT/('PILOT_PROTOCOL.json' if pilot else 'PROTOCOL.json')
    if path.exists():
        old=json.loads(path.read_text())
        if old!=protocol:
            if not pilot:raise RuntimeError('Frozen protocol/source changed; record a new protocol version instead of overwrite')
            archive=OUT/('PILOT_PROTOCOL_'+hashlib.sha256(path.read_bytes()).hexdigest()[:12]+'.json')
            archive.write_bytes(path.read_bytes());path.write_text(json.dumps(protocol,indent=2))
    else:path.write_text(json.dumps(protocol,indent=2))
    snapshot=OUT/('pilot_source_snapshot' if pilot else 'source_snapshot')
    for p in files:
        target=snapshot/p.relative_to(ROOT);target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(p.read_bytes())
    return protocol


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--pilot',action='store_true');parser.add_argument('--freeze-only',action='store_true')
    args=parser.parse_args()
    protocol=freeze_protocol(pilot=args.pilot)
    if args.freeze_only:print('Protocol and source hashes frozen',flush=True);return
    cpu=min(os.sched_getaffinity(0))
    system=OUT/'setup/system.json'
    if not system.exists():
        system.write_text(json.dumps({'platform':platform.platform(),'uname':list(platform.uname()),
            'python':sys.version,'selected_logical_cpu':cpu,'allowed_cpus':sorted(os.sched_getaffinity(0)),
            'lscpu':subprocess.run(['lscpu'],capture_output=True,text=True).stdout,
            'memory':Path('/proc/meminfo').read_text()},indent=2))
    repetitions=range(1) if args.pilot else range(3)
    progress=OUT/('pilot_progress.jsonl' if args.pilot else 'progress.jsonl')
    for repeat in repetitions:
        shift=(4*repeat)%len(CONFIGS)
        order=CONFIGS[shift:]+CONFIGS[:shift]
        for config in order:
            kind='pilot' if args.pilot else 'runs'
            prefix=f"{config['name']}_r{repeat}"
            prior=sorted((OUT/kind).glob(prefix+'*')) if (OUT/kind).exists() else []
            accepted=[]
            for previous in prior:
                if (previous/'acceptance.json').exists():
                    a=json.loads((previous/'acceptance.json').read_text())
                    if a['returncode']==0 and (a['resource_ok'] or
                            (args.pilot and a.get('functional_compatibility_ok',False))):accepted.append(previous)
            if accepted:continue
            attempt=len(prior)+1
            directory=OUT/kind/(prefix+('' if attempt==1 else f'_a{attempt}'))
            wait_quiet()
            if directory.exists():raise RuntimeError('Partial run preserved; inspect before restarting: '+str(directory))
            log=OUT/f"{kind}_{directory.name}.log"
            started=time.time()
            print(json.dumps({'status':'starting','method':config['name'],'repeat':repeat,'pilot':args.pilot}),flush=True)
            command=[sys.executable,'-u',str(ROOT/'scripts/fair_worker.py'),'--method',config['name'],
                     '--repeat',str(repeat),'--cpu',str(cpu),'--attempt',str(attempt)]
            if args.pilot:command.append('--pilot')
            with log.open('w') as stream:
                process=subprocess.Popen(command,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                                         text=True,bufsize=1,env=dict(os.environ))
                for line in process.stdout:
                    stream.write(line);stream.flush()
                    try:status=json.loads(line)
                    except json.JSONDecodeError:continue
                    if 'phase' in status or ('done' in status and (args.pilot or status['done']%10==0)):
                        print(json.dumps(status),flush=True)
                returncode=process.wait()
            ended=time.time()
            full_samples=sorted(host_samples(started,ended))
            if not full_samples:raise RuntimeError('Missing host load telemetry')
            cases=directory/'cases.jsonl'
            intervals=[]
            if cases.exists():
                for line in cases.read_text().splitlines():
                    row=json.loads(line)
                    intervals.append((row['start_epoch'],row['start_epoch']+row['runtime_seconds']))
            samples=sorted(v for begin,end in intervals for v in host_samples(begin,end))
            telemetry_ok=len(samples)>=3
            if not samples:samples=full_samples
            average=sum(samples)/len(samples);p95=samples[min(len(samples)-1,int(.95*len(samples)))]
            acceptance={'host_mean_percent':average,'host_p95_percent':p95,'sample_count':len(samples),
                        'returncode':returncode,'process_wall_seconds':ended-started,
                        'functional_compatibility_ok':bool(args.pilot and returncode==0),
                        'full_process_host_mean_percent':sum(full_samples)/len(full_samples),
                        'full_process_host_p95_percent':full_samples[min(len(full_samples)-1,int(.95*len(full_samples)))],
                        'cpu_affinity':[cpu],
                        'host_mean_limit':protocol['host_load_gate']['accepted_total_mean_max'],
                        'host_p95_limit':protocol['host_load_gate']['accepted_total_p95_max'],
                        'resource_ok':telemetry_ok and average<=protocol['host_load_gate']['accepted_total_mean_max']
                                      and p95<=protocol['host_load_gate']['accepted_total_p95_max']}
            directory.mkdir(parents=True,exist_ok=True)
            (directory/'acceptance.json').write_text(json.dumps(acceptance,indent=2))
            with progress.open('a') as stream:stream.write(json.dumps({'method':config['name'],'repeat':repeat,**acceptance})+'\n')
            if returncode:
                raise RuntimeError('Run not accepted; retained for diagnosis: '+str(directory))
            if not acceptance['resource_ok'] and not args.pilot:
                print(json.dumps({'status':'rejected_host_load','directory':str(directory)}),flush=True)
                return 2
            print(json.dumps({'status':'completed','method':config['name'],'repeat':repeat,**acceptance}),flush=True)
            time.sleep(5)
    print('ALL PILOTS COMPLETE' if args.pilot else 'ALL CONTROLLED RUNS COMPLETE',flush=True)


if __name__=='__main__':raise SystemExit(main())
