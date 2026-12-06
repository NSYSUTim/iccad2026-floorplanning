"""Serial native worker for the common Linux resource-controlled comparison."""
import json
import os
import sys
import time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'vendor/parsac'))
protocol=os.fdopen(os.dup(1),'w',buffering=1,encoding='utf-8')
os.dup2(2,1)
from build_fair_parsac import engine
from src.sa_config import SAConfig
ca=engine(); cfg=SAConfig(ca)
protocol.write(json.dumps({'ready':True})+'\n')
schedule={0:1e-3,10:5e-4,30:2e-4,50:1e-4,70:5e-5,90:1e-5,95:1e-6}
for line in sys.stdin:
    try:
        q=json.loads(line)
        cfg.set_config({'alpha':.5,'T0':.001,'ws_ratio':0.,'chip_ar':1.,'inverse':0,
                        'ar_search':False,'ws_threshold':10,'beta':1.,'beta_cluster':1.,
                        'beta_preplaced':10.,'fixing_prob':1e-4,'ar_increment':.1})
        ca.set_seed(q['seed']); ca.reset_cost_normalization()
        ca.set_floorplan_boundaries(0,0,0.,False)
        ca.read_nets(q['nets']); ca.read_net_weights(q['weights']); ca.read_terminals(q['pins'])
        ca.read_blocks(q['blocks'],False); ca.read_shape_groups(q['shape_groups'])
        ca.hard_preplace_constraints(True); ca.initialize(1)
        passes=1 if all(b[5] for b in q['blocks']) else 2
        per=max(10,q['steps']//(100*passes))
        for stage in range(100):
            if stage in schedule:ca.set_T0(schedule[stage])
            for ar in range(passes):
                ca.ar_search(bool(ar)); ca.clear_trajectory(); ca.set_step_limit(per); ca.sa_refine()
        ca.go_to_min_cost_sol()
        protocol.write(json.dumps({'positions':ca.get_bpos(),'actual_steps':per*100*passes})+'\n')
    except Exception as e:protocol.write(json.dumps({'error':str(e)})+'\n')
