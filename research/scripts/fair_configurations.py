"""Predeclared configurations; steps across algorithms are not equivalent budgets."""
CONFIGS = [
    {'name':'ours_C','entry':'solvers/joint_exact.py'},
    {'name':'ours_D_full','entry':'solvers/joint_wire_polish.py'},
    {'name':'trinity_LP_100','entry':'solvers/trinity_model.py','env':{'FLOORPLAN_REFINE_STEPS':'100'}},
    {'name':'trinity_LP_400','entry':'solvers/trinity_model.py','env':{'FLOORPLAN_REFINE_STEPS':'400'}},
    {'name':'astra_default','entry':'tmp/research/public_baselines/astra/input_only_optimizer.py'},
    {'name':'astra_starts4','entry':'tmp/research/public_baselines/astra/input_only_optimizer.py',
     'env':{'FLOORSET_STARTS':'4'}},
    {'name':'opc_QA','entry':'tmp/research/public_baselines/opc/repaired_optimizer.py'},
    {'name':'alpha_100_QA','entry':'tmp/research/public_baselines/alpha/repaired_optimizer.py','alpha_steps':100},
    {'name':'alpha_400_QA','entry':'tmp/research/public_baselines/alpha/repaired_optimizer.py','alpha_steps':400},
    {'name':'parsac_20k','entry':'solvers/parsac_fair.py','env':{'FLOORPLAN_PARSAC_STEPS':'20000'}},
    {'name':'parsac_100k','entry':'solvers/parsac_fair.py','env':{'FLOORPLAN_PARSAC_STEPS':'100000'}},
]

COMMON = {
    'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','MKL_NUM_THREADS':'1','BLIS_NUM_THREADS':'1',
    'NUMEXPR_NUM_THREADS':'1','VECLIB_MAXIMUM_THREADS':'1','MKL_DYNAMIC':'FALSE',
    'RAYON_NUM_THREADS':'1','FLOORPLAN_SOLVER_THREADS':'1',
    'FLOORSET_WORKERS':'1','FLOORSET_CANDIDATE_WORKERS':'1','FLOORSET_EMBED_WORKERS':'1',
    'FLOORSET_SEARCH_WORKERS':'1','NUMBA_NUM_THREADS':'1',
    'FLOORPLAN_SAMPLES':'1','FLOORPLAN_SAMPLING_STEPS':'8','FLOORPLAN_REFINE_STEPS':'0',
    'FLOORPLAN_SOCP_BACKEND':'native','FLOORPLAN_REDUCE_RELATIONS':'1',
    'FLOORPLAN_TOPOLOGY_REPAIR':'1','FLOORPLAN_TOPOLOGY_POLICY':'raw',
    'FLOORPLAN_RESHAPE':'1','FLOORPLAN_ANCHOR_REPAIR':'1','FLOORPLAN_EXACT_CONTACTS':'1',
    'FLOORPLAN_POLISH_STEPS':'2','FLOORPLAN_POLISH_MIN_V':'.1','FLOORPLAN_POLISH_MIN_AREA_RATIO':'1.01',
    'FLOORPLAN_WIRE_WEIGHT':'0','WANDB_MODE':'disabled','HF_HUB_OFFLINE':'1',
    'HF_HUB_DISABLE_TELEMETRY':'1',
}
