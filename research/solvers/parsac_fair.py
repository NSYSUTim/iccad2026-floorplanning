"""Problem-C CA-SA port: native MIB shape moves, exact edge contacts, hard-only fallback.

No Trinity model, refiner or joint SOCP is used. A hard-feasible native output is
returned directly; integer rounding is corrected only when hard checks require it.
"""
import atexit
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
import numpy as np
from solvers import trinity_adapter as _adapter
from trinity.floorplan.legalize.pack_relations import restore
from trinity.floorplan.legalize.scale_pack import scale_pack_legalize
from trinity.floorplan.types import Placement

ROOT=Path(__file__).resolve().parents[1]


class MyOptimizer(_adapter.FloorplanOptimizer):
    def __init__(self,verbose=False):
        super().__init__(verbose)
        self.log=(Path(os.environ.get('FAIR_RUN_DIR',ROOT/'results/fair_comparison'))/'parsac_native.log').open('ab')
        self.worker=subprocess.Popen([sys.executable,'-u',str(ROOT/'scripts/parsac_fair_worker.py')],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=self.log,text=True,bufsize=1)
        ready=self.worker.stdout.readline()
        if not ready or not json.loads(ready).get('ready'):raise RuntimeError('PARSAC worker initialization failed')
        atexit.register(self.close)

    def close(self):
        if self.worker.poll() is None:
            self.worker.stdin.close()
            try:self.worker.wait(timeout=10)
            except subprocess.TimeoutExpired:self.worker.terminate()
        self.log.close()

    def solve(self,*args,**kwargs):
        inst=_adapter.input_instance(*args,**kwargs)
        _adapter._check_input_only(inst)
        initial=_adapter.shelf_fallback(inst)
        locked=(inst.is_fixed|inst.is_preplaced).copy()
        groups=np.zeros(inst.block_count,dtype=int)
        for g in np.unique(inst.mib_id[inst.mib_id>0]):
            ids=np.flatnonzero(inst.mib_id==g)
            if len(ids)>1 and np.ptp(inst.area_targets[ids])<1e-8:
                anchors=ids[locked[ids]]
                first=anchors[0] if len(anchors) else ids[0]
                initial[ids,2:]=initial[first,2:]
                groups[ids]=int(g)
                if len(anchors):locked[ids]=True
        units=min(100.,np.sqrt(2**30/max(float(np.prod(initial[:,2:],axis=1).sum()),1)))
        sizes=np.maximum(1,np.rint(initial[:,2:]*units)).astype(int)
        positions=np.maximum(0,np.rint(inst.target_positions[:,:2]*units)).astype(int)
        blocks=[[int(sizes[i,0]),int(sizes[i,1]),int(inst.boundary_code[i]),int(inst.cluster_id[i]),0,
                 int(locked[i]),int(inst.is_preplaced[i]),int(positions[i,0]),int(positions[i,1])]
                for i in range(inst.block_count)]
        fingerprint=hashlib.blake2b(digest_size=8)
        fingerprint.update(os.environ.get('FLOORPLAN_SEED','20261206').encode())
        for a in (inst.area_targets,inst.constraints,inst.b2b,inst.p2b,inst.pins_pos,inst.target_positions):
            fingerprint.update(a.tobytes())
        q={'blocks':blocks,'shape_groups':groups.tolist(),
           'nets':[[int(i),int(j)] for i,j,_ in inst.b2b]+[[int(b),inst.block_count+int(p)] for p,b,_ in inst.p2b],
           'weights':inst.b2b[:,2].tolist()+inst.p2b[:,2].tolist(),
           'pins':np.rint(inst.pins_pos*units).astype(int).tolist(),
           'seed':int.from_bytes(fingerprint.digest(),'little')%(2**30),
           'steps':int(os.environ.get('FLOORPLAN_PARSAC_STEPS','100000'))}
        self.worker.stdin.write(json.dumps(q)+'\n');self.worker.stdin.flush()
        reply=json.loads(self.worker.stdout.readline())
        if 'error' in reply:raise RuntimeError(reply['error'])
        boxes=np.asarray(reply['positions'],dtype=float)[:,:4]/units
        if not _adapter._valid(inst,boxes):
            boxes=restore(inst,boxes)
            if not _adapter._valid(inst,boxes):
                boxes=scale_pack_legalize(Placement(boxes,inst),reshape=False,
                    relation_transform=_adapter.repair_anchor_relations).xywh
                boxes=_adapter.nonnegative_repack(inst,boxes,repair_topology=True)
        if not _adapter._valid(inst,boxes):raise RuntimeError('No hard-feasible CA-SA output')
        return [tuple(float(v) for v in row) for row in boxes]
