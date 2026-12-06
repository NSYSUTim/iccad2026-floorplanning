"""Build a documented Problem-C port of PARSAC without changing vendor sources."""
import hashlib
import json
import os
import shlex
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def engine():
    os.environ['PATH']=str(Path(sys.executable).parent)+os.pathsep+os.environ.get('PATH','')
    import torch.utils.cpp_extension as cpp
    target = ROOT / '.cache/fair-parsac'
    target.mkdir(parents=True, exist_ok=True)
    source = (ROOT/'vendor/parsac/src/c_src/ca_sa.cpp').read_text()
    start = source.index('bool BlocksTouching(int i,int j)')
    stop = source.index('bool BlockTouchingCluster', start)
    source = source[:start] + '''bool BlocksTouching(int i,int j) {
      auto &a=hardblocks[i]; auto &b=hardblocks[j];
      int ox=std::min(a.x+a.width,b.x+b.width)-std::max(a.x,b.x);
      int oy=std::min(a.y+a.height,b.y+b.height)-std::max(a.y,b.y);
      return (ox>0 && oy==0) || (oy>0 && ox==0) || (ox>0 && oy>0);
    }
    ''' + source[stop:]
    source = source.replace('void ARAdjust(int node,double suggested_adjust = 0.0)',
                            'std::vector<int> fair_shape_groups;\nvoid ARAdjust_impl(int node,double suggested_adjust = 0.0)', 1)
    marker = 'void Rotate(int node)'
    wrapper = '''void ARAdjust(int node,double suggested_adjust = 0.0) {
      if(hardblocks[node].fixed_block) return;
      int group = node < fair_shape_groups.size() ? fair_shape_groups[node] : 0;
      if(group>0) for(int i=0;i<num_hardblocks;i++)
        if(fair_shape_groups[i]==group && hardblocks[i].fixed_block) return;
      ARAdjust_impl(node,suggested_adjust);
      if(group>0) for(int i=0;i<num_hardblocks;i++) if(fair_shape_groups[i]==group) {
        hardblocks[i].width=hardblocks[node].width;
        hardblocks[i].height=hardblocks[node].height;
      }
    }
    '''
    source = source.replace(marker, wrapper+marker, 1)
    marker = 'PYBIND11_MODULE(TORCH_EXTENSION_NAME, m) {'
    source = source.replace(marker, marker+'''
      m.def("read_shape_groups", [](std::vector<int> groups) { fair_shape_groups=groups; });
      m.def("blocks_touching", &BlocksTouching);
    ''', 1)
    path = target/'ca_sa_fair.cpp'
    if not path.exists() or path.read_text()!=source:
        path.write_text(source)
    os.environ['MAX_JOBS']='1'
    original = cpp.TORCH_LIB_PATH
    try:
        cpp.TORCH_LIB_PATH=shlex.quote(original)
        return cpp.load(name='ca_sa_fair', sources=[str(path)], build_directory=str(target),
                        extra_cflags=['-O3'], verbose=False)
    finally:
        cpp.TORCH_LIB_PATH=original


if __name__=='__main__':
    import sys
    sys.path.insert(0,str(ROOT/'vendor/parsac'))
    from src.sa_config import SAConfig
    ca=engine()
    SAConfig(ca).set_config({'alpha':.5,'T0':.001,'ws_ratio':0.,'chip_ar':1.,'inverse':0,
                            'ar_search':False,'ws_threshold':10,'beta':1.,'beta_cluster':1.,
                            'beta_preplaced':10.,'fixing_prob':1e-4,'ar_increment':.1})
    ca.read_nets([]); ca.read_net_weights([]); ca.read_terminals([])
    ca.read_blocks([[100,100,0,1,0,0,0,0,0],[100,100,0,1,0,0,0,0,0]],False)
    ca.read_shape_groups([1,1]); ca.initialize(1)
    ca.ar_adjust(0,.5)
    result=ca.get_bpos()
    assert result[0][2:4]==result[1][2:4],result
    assert result[0][2:4]!=[100,100],result
    # A diagonal corner is not a grouping connection in this task port.
    ca.read_blocks([[100,100,0,1,0,1,1,0,0],[100,100,0,1,0,1,1,100,100]],False)
    assert not ca.blocks_touching(0,1)
    ca.read_blocks([[100,100,0,1,0,1,1,0,0],[100,100,0,1,0,1,1,100,0]],False)
    assert ca.blocks_touching(0,1)
    record={'compiler_flags':['-O3'],'mib_synchronized_move_test':True,
            'native_corner_rejected_edge_accepted_test':True,
            'task_changes':['Weighted nets (existing patch)','Exact edge contact instead of corner contact',
                            'Synchronized compatible MIB shape perturbation'],
            'native_source_sha256':hashlib.sha256((ROOT/'.cache/fair-parsac/ca_sa_fair.cpp').read_bytes()).hexdigest()}
    (ROOT/'results/fair_comparison/setup/parsac_build.json').write_text(json.dumps(record,indent=2))
    print(json.dumps(record),flush=True)
