"""One isolated Linux process per method/repetition, with unmodified scoring."""
import argparse
import hashlib
import json
import os
import random
import sys
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'vendor/FloorSet/iccad2026contest'),str(ROOT/'vendor/Trinity/src')]
from fair_configurations import CONFIGS, COMMON


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--method',required=True)
    parser.add_argument('--repeat',type=int,required=True)
    parser.add_argument('--cpu',type=int,required=True)
    parser.add_argument('--pilot',action='store_true')
    parser.add_argument('--attempt',type=int,default=1)
    args=parser.parse_args()
    config=next(v for v in CONFIGS if v['name']==args.method)
    os.sched_setaffinity(0,{args.cpu})
    for k in list(os.environ):
        if k.startswith(('FLOORPLAN_','FLOORSET_')):os.environ.pop(k)
    os.environ.update(COMMON)
    os.environ.update(config.get('env',{}))
    seed=20261206+args.repeat
    suffix='' if args.attempt==1 else f'_a{args.attempt}'
    folder=ROOT/'results/fair_comparison'/('pilot' if args.pilot else 'runs')/(f'{args.method}_r{args.repeat}'+suffix)
    folder.mkdir(parents=True,exist_ok=False)
    os.environ.update(FLOORPLAN_MODEL_DIR=str(ROOT/'models/Trinity/d192'),FLOORPLAN_SEED=str(seed),
                      FAIR_RUN_DIR=str(folder),HF_HOME=str(ROOT/'.cache/huggingface'),
                      TORCH_HOME=str(ROOT/'.cache/torch'),MPLCONFIGDIR=str(ROOT/'.cache/matplotlib'),
                      NUMBA_CACHE_DIR=str(ROOT/'.cache/fair-numba'))
    print(json.dumps({'phase':'importing_libraries','method':args.method}),flush=True)
    import numpy as np
    import torch
    from dataclasses import asdict
    from threadpoolctl import threadpool_limits, threadpool_info
    from iccad2026_evaluate import ContestEvaluator, evaluate_solution, compute_cost, compute_total_score
    from scripts.run_robustness import synthetic_input
    # Uniform preload avoids a different native-library import order by method.
    from solvers import trinity_adapter
    random.seed(seed);np.random.seed(seed);torch.manual_seed(seed)
    torch.set_num_threads(1);torch.set_num_interop_threads(1)
    limits=threadpool_limits(limits=1)
    print(json.dumps({'phase':'loading_public_inputs','method':args.method}),flush=True)
    official=ROOT/'vendor/FloorSet/iccad2026contest/iccad2026_evaluate.py'
    before_hash=digest(official)
    evaluator=ContestEvaluator(str(ROOT/'data'),verbose=False)
    evaluator._load_dataset()
    prepared={}
    for idx in range(100):
        sample=evaluator.dataset[idx]
        area,b2b,p2b,pins,flags=sample['input']
        n=int((area!=-1).sum().item())
        baseline,target=evaluator._extract_baseline(idx,sample['label'],b2b,p2b,pins,n)
        masked=torch.full((n,4),-1.)
        for i in range(n):
            if flags[i,1]!=0:masked[i]=torch.tensor(target[i])
            elif flags[i,0]!=0:masked[i,2:]=torch.tensor(target[i][2:])
        prepared[idx]=((n,area,b2b,p2b,pins,flags,masked),baseline,target)
    print(json.dumps({'phase':'initializing_optimizer','method':args.method}),flush=True)
    if 'alpha_steps' in config:
        # The wrapper module executes its upstream module when loaded below.
        # The upstream STEPS constant is changed only to the predeclared budget.
        import importlib.util
        source=ROOT/config['entry']
        spec=importlib.util.spec_from_file_location('optimizer_module',source)
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        module._base.module.STEPS=config['alpha_steps']
        load_start=time.perf_counter();optimizer=module.MyOptimizer(verbose=False)
    else:
        load_start=time.perf_counter();optimizer=evaluator._load_optimizer(str(ROOT/config['entry']))
    init_seconds=time.perf_counter()-load_start
    print(json.dumps({'phase':'warming_optimizer','method':args.method,'init_seconds':init_seconds}),flush=True)
    torch.set_num_threads(1)
    warm_start=time.perf_counter()
    optimizer.solve(*synthetic_input(21,903070,mode='mixed'))
    warm_seconds=time.perf_counter()-warm_start
    assert os.sched_getaffinity(0)=={args.cpu}
    native_pools=threadpool_info()
    if any(p.get('num_threads',1)>1 for p in native_pools):
        raise RuntimeError('Native thread pool exceeds one thread: '+str(native_pools))
    order=np.random.default_rng(88000+args.repeat).permutation(100).tolist()
    if args.pilot:order=[0,39,99]
    meta={'config':config,'seed':seed,'repeat':args.repeat,'case_order':order,
          'cpu_affinity':list(os.sched_getaffinity(0)),'native_pools':native_pools,
          'init_seconds':init_seconds,'warmup_seconds':warm_seconds,'python':sys.version,
          'python_executable':sys.executable,
          'torch':torch.__version__,'numpy':np.__version__,'official_sha256':before_hash,
          'environment':{k:os.environ[k] for k in (*COMMON.keys(),*config.get('env',{}).keys())},
          'protocol_sha256':digest(ROOT/'results/fair_comparison'/('PILOT_PROTOCOL.json' if args.pilot else 'PROTOCOL.json')),
          'timing':'Warm solve includes actual generation/search/legalization/QA repair. External grading and output IO excluded.',
          'quality':'Unmodified official compute_cost with RuntimeFactor=1; no cross-submission runtime score claimed'}
    (folder/'metadata.json').write_text(json.dumps(meta,indent=2))
    rows=[]
    began_epoch=time.time()
    stream=(folder/'cases.jsonl').open('w',buffering=1)
    for index,idx in enumerate(order):
        values,baseline,target=prepared[idx]
        supplied=tuple(v.clone() if isinstance(v,torch.Tensor) else v for v in values)
        before=[v.clone() for v in supplied[1:]]
        epoch=time.time();started=time.perf_counter();cpu_start=time.process_time()
        error=None
        try:
            positions=optimizer.solve(*supplied)
            elapsed=time.perf_counter()-started
            cpu_elapsed=time.process_time()-cpu_start
            unchanged=all(torch.equal(v,old) for v,old in zip(supplied[1:],before))
            out=np.asarray(positions,dtype=float)
            if out.shape!=(values[0],4) or not np.isfinite(out).all() or np.any(out[:,2:]<=0):
                raise ValueError('Output must contain exactly N finite, positive-size rectangles')
            # Grade pristine inputs, even if third-party code mutates its private
            # call copies. Such mutations cannot change constraints or area tests.
            metrics=evaluate_solution({'positions':positions,'runtime':elapsed},baseline,
                values[5],values[2],values[3],values[4],values[1],target,median_runtime=1.)
            nonnegative=bool(np.isfinite(out).all() and np.all(out[:,:2]>=-1e-9))
            cost=compute_cost(metrics.hpwl_gap,metrics.area_gap,metrics.violations_relative,1.,metrics.is_feasible)
            row={'test_id':idx,'block_count':values[0],'positions':positions,'cost':cost,
                 'is_feasible':metrics.is_feasible,'nonnegative_finite':nonnegative,
                 'hpwl_gap':metrics.hpwl_gap,'area_gap':metrics.area_gap,
                 'violations_relative':metrics.violations_relative,'input_unchanged':unchanged}
            if hasattr(optimizer,'last_wire_baseline'):
                paired_positions=optimizer.last_wire_baseline
                paired=evaluate_solution({'positions':paired_positions,'runtime':0.},baseline,
                    values[5],values[2],values[3],values[4],values[1],target,median_runtime=1.)
                row['same_call_baseline_positions']=paired_positions
                row['same_call_baseline_cost']=compute_cost(paired.hpwl_gap,paired.area_gap,
                    paired.violations_relative,1.,paired.is_feasible)
                row['wire_profile']=optimizer.last_wire_info
        except Exception as e:
            elapsed=time.perf_counter()-started;cpu_elapsed=time.process_time()-cpu_start
            row={'test_id':idx,'block_count':values[0],'positions':None,'cost':10.,'is_feasible':False,
                 'nonnegative_finite':False,'input_unchanged':False,'error':repr(e)}
        row.update(runtime_seconds=elapsed,parent_process_cpu_seconds=cpu_elapsed,start_epoch=epoch,end_epoch=time.time())
        rows.append(row);stream.write(json.dumps(row)+'\n')
        print(json.dumps({'method':args.method,'repeat':args.repeat,'done':index+1,'n':values[0],
                          'seconds':round(elapsed,4),'error':row.get('error')}),flush=True)
    stream.close()
    if hasattr(optimizer,'close'):optimizer.close()
    assert digest(official)==before_hash
    summary={'method':args.method,'repeat':args.repeat,'cases':len(rows),
             'total_score':compute_total_score([r['cost'] for r in rows],[r['block_count'] for r in rows]),
             'hard_feasible':sum(r['is_feasible'] for r in rows),
             'qa_feasible':sum(r['is_feasible'] and r['nonnegative_finite'] for r in rows),
             'errors':sum(bool(r.get('error')) for r in rows),'total_solve_seconds':sum(r['runtime_seconds'] for r in rows),
             'init_seconds':init_seconds,'warmup_seconds':warm_seconds,
             'start_epoch':began_epoch,'end_epoch':time.time()}
    (folder/'summary.json').write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary),flush=True)
    limits.restore_original_limits()
    # A solver failure is a scored outcome in the full comparison, not grounds
    # to discard a bad-quality run. The compatibility pilot still stops on it.
    return 1 if args.pilot and summary['errors'] else 0


if __name__=='__main__':raise SystemExit(main())
