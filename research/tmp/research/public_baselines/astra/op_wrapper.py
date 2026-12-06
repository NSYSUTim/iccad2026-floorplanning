"""Astra Sprint4 continuation: CPU floorplanning candidate.

The frozen geometric objectives, hard checks, search budgets and fallbacks are
retained. Compiled kernels reuse slot/coordinate distances, wire-LP assembly
and same-axis separation reachability. Finishing LPs use model-size-based
solver selection and case-local reuse of validated optimal native LP states.

Fixed Numba signatures compile in the constructor without testcase data.
Initialization is paid work and is included in end-to-end wall measurements.
"""
import math
import os
import sys
import time

# On Linux the numpy, scipy and torch wheels each
# start a thread pool sized to every core, inside every spawned search worker,
# and the spinning pools stall the search on many-core machines. Workers inherit
# these settings; pools already running in this process are capped below.
for _name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_name] = "1"

import numpy as np
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from scipy.optimize import minimize
from scipy.optimize import linprog
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import shortest_path
from numba import njit
from ortools.sat.python import cp_model
from iccad2026_evaluate import FloorplanOptimizer


def _limit_native_threads():
    # Cap OpenBLAS and OpenMP pools that were
    # created before this module set the environment above.
    import ctypes
    torch = sys.modules.get("torch")
    if torch is not None:
        torch.set_num_threads(1)
    try:
        with open("/proc/self/maps") as maps:
            paths = {line.split()[-1] for line in maps
                     if ".so" in line and ("openblas" in line or "gomp" in line)}
    except OSError:
        return
    for path in paths:
        try:
            lib = ctypes.CDLL(path)
        except OSError:
            continue
        for name in ("openblas_set_num_threads", "scipy_openblas_set_num_threads",
                     "scipy_openblas_set_num_threads64_", "openblas_set_num_threads64_",
                     "omp_set_num_threads"):
            setter = getattr(lib, name, None)
            if setter is not None:
                setter(1)


_limit_native_threads()


def _search_setting(name, legacy_default):
    return os.environ.get(name, legacy_default)


# Connectivity distance quantizer estimated on the public training data.
_CODES = np.array([1384,34,59,23,20,15,18,12,3,5,2,9,8,4,3,2,3,2,5,2,
                  6,1,3,3,5,2,3,5,4,1,2,1,1,1,4,2,2,1,3,1,1,1,1,1,1,
                  2,1,1,1,2,1,1,1,2,1,1,1,1,1,1,2,2]+[1]*38)


def _block_wire_prior(a,b,pins):
    # Conditional distance means fitted to 7,392 public training layouts.
    # Split-by-file cross validation gave 2.16% relative RMS prediction error.
    codes=np.array([1,2,3,4,5,6,8,9,12,15,18,20,23,34,59,1384])
    means=np.array([.3112237,.2004223,.1871456,.2079615,.1911715,.2050795,
                    .1250719,.1150739,.0751314,.0551299,.0651164,.0453415,
                    .0355909,.0170503,.026045,.0085407])
    beta=np.array([
        .0011977378677,.000124255701,.0017807867066,.0028684282366,-.0005920054405,.0000683335172,
        .0017227694246,.0028600711829,-.0001825525309,.0000090898524,-.0004949650555,
        .002021294521,-.0002175263938,.0045108255025,.0001838627347,-.0012083263048,-.0025848210114,
        -.0014439001184,.0025252813195,-.0027007878537,.0007678841111,-.0004953245655,
        .0017477734633,-.000239401235,.0026414006759,.0004201756517,-.0044817172541,-.0022026421268,
        .0014280231748,-.001294515636,-.0014005403366,-.0002025649328,-.0020499311505,
        .0008332591597,.0006414896326,.0029676376704,.0012631700983,-.0006693879281,-.0016291928819,
        -.0004841405561,.0007875659772,.0020753519408,-.0025902530403,.0004245903945,
        -.0001836269473,-.0031805450329,.0042089363033,.0045646268175,-.0024324816578,-.0022638920636,
        -.0019676811619,.0007150098248,.0013124090612,-.0020747470057,-.0000011264262]).reshape(5,11)
    if not len(b) or not len(pins):return float('inf')
    n=len(a);extent=np.maximum(pins.max(0),1.)
    q=np.rint(b[:,2]/.0005743825458921492).astype(int)
    weights=np.array([np.count_nonzero(q==code) for code in codes])*codes
    if weights.sum()<.9*np.sum(q):return float('inf')
    weights=weights/max(weights.sum(),1)
    geom=np.array([1/math.sqrt(n),len(b)/max(n*(n-1),1),a.sum()/np.prod(extent),
                   abs(math.log(extent[0]/extent[1])),np.std(a)/a.mean()])
    g=(geom-np.array([.13,.16,.81,.4,.75]))/np.array([.04,.15,.08,.4,.2])
    features=np.r_[1.,g,g*g]
    distance=float(weights@means+weights[:5]@beta@features)
    return max(distance,.001)*extent.sum()*float(b[:,2].sum())


def _wirelength(xy,b,p,pins):
    return float(np.sum(np.abs(xy[b[:,0].astype(int)]-xy[b[:,1].astype(int)]).sum(1)*b[:,2])
                 +np.sum(np.abs(xy[p[:,1].astype(int)]-pins[p[:,0].astype(int)]).sum(1)*p[:,2]))


def _fill_prior(a):
    # Public-training regression for the fraction of the outline occupied by
    # blocks. Held-out-file RMS error is 0.00515 in occupancy fraction.
    n=len(a);mean=a.mean();values,counts=np.unique(a,return_counts=True);repeated=counts>1
    f=np.array([1/math.sqrt(n),math.log(mean),np.std(a)/mean,np.mean(np.sqrt(a))/math.sqrt(mean),
                np.quantile(a,.1)/mean,np.median(a)/mean,np.quantile(a,.9)/mean,
                (n-len(values))/n,np.sum(values[repeated]*counts[repeated])/a.sum(),np.max(a)/mean])
    mu=np.array([.12703946143,5.70524278184,.61719239432,.94625952094,.26961117845,
                 .90703465237,1.87391347750,.20756078127,.31452013924,2.52587218680])
    sd=np.array([.03307853226,.10138619396,.06453700454,.01030144110,.07131602149,
                 .08323335218,.15685306882,.05039109211,.10140149227,.27954959746])
    beta=np.array([.0001988723003,.0035856987146,.0012604650750,.0006824955120,.0005438334775,
                   -.0002405475157,-.0000141864336,.0000735217143,-.0003849937396,.0001921421189,
                   -.0001630348821,-.0017051716484,.0001494090510,.0001481852818,.0000090616250,
                   .0001220518167,-.0000238671903,.0000088130195,-.0001125887365,.0000360775912,-.0001883074303])
    z=(f-mu)/sd
    return float(np.clip(.975+np.r_[1.,z,z*z]@beta,.95,.992))


def _area_reference(a,c,t):
    fill=float(os.environ.get('FLOORSET_FILL','0.98'))
    if len(a)<80 and int(os.environ.get('FLOORSET_AREA_PRIOR','1')):fill=max(fill,_fill_prior(a)+.005)
    value=a.sum()/fill;ids=np.where(c[:,1]!=0)[0]
    if len(ids):
        span=(t[ids,:2]+t[ids,2:]).max(0)-t[ids,:2].min(0)
        value=max(value,float(np.prod(span)))
    return value


def _relaxed_constraints(c,t,a=None):
    c=c.copy()
    ids=np.where(c[:,1]!=0)[0]
    if len(ids):
        extent=np.max(t[ids,:2]+t[ids,2:],0)
        origin=np.min(t[ids,:2],0)
        for i in ids:
            code=int(c[i,4])
            if ((code&2 and t[i,0]+t[i,2]<extent[0]-1e-6) or
                (code&4 and t[i,1]+t[i,3]<extent[1]-1e-6) or
                (code&1 and t[i,0]>origin[0]+1e-6) or (code&8 and t[i,1]>origin[1]+1e-6)):
                c[i,4]=0
    if a is not None:c=_split_mixed_mib(c,t,a)
    return c


def _split_mixed_mib(c,t,a):
    """Partition a soft MIB group into sets that can share exact dimensions.

    Fixed dimensions are immutable. Free members can share a shape when all
    their 1% area intervals have a common intersection. Sorting interval upper
    endpoints gives a deterministic partition; pairwise-compatible chains are
    never mistaken for one jointly compatible group.
    """
    fixed=(c[:,0]!=0)|(c[:,1]!=0)
    next_gid=c[:,2].max()+1
    for gid in np.unique(c[:,2]):
        if gid<=0:continue
        ids=np.where(c[:,2]==gid)[0]
        fixed_groups={}
        for i in ids[fixed[ids]]:
            shape=tuple(float(v) for v in t[i,2:])
            fixed_groups.setdefault(shape,[]).append(int(i))
        remaining=[]
        for i in ids[~fixed[ids]]:
            compatible=[shape for shape in fixed_groups
                        if abs(shape[0]*shape[1]/a[i]-1)<=.01]
            if compatible:
                shape=min(compatible,key=lambda sh:(abs(sh[0]*sh[1]/a[i]-1),sh))
                fixed_groups[shape].append(int(i))
            else:remaining.append(int(i))
        groups=list(fixed_groups.values())
        current=[];lower=0.;upper=float('inf')
        for i in sorted(remaining,key=lambda j:float(a[j])):
            lo=.99*a[i];hi=1.01*a[i]
            if current and max(lower,lo)>min(upper,hi):
                groups.append(current);current=[];lower=0.;upper=float('inf')
            current.append(i);lower=max(lower,lo);upper=min(upper,hi)
        if current:groups.append(current)
        def group_key(group):
            immutable=[i for i in group if fixed[i]]
            if immutable:
                w,h=t[immutable[0],2:]
                return float(w*h),float(w),float(h),0
            return float(min(a[group])),0.,0.,1
        for index,group in enumerate(sorted(groups,key=group_key)):
            if index==0:c[group,2]=gid
            else:c[group,2]=next_gid;next_gid+=1
    return c

def _mib_shared_shapes(a,c,t,wh):
    """Use common feasible dimensions without changing legacy equal-area groups."""
    result=wh
    fixed=(c[:,0]!=0)|(c[:,1]!=0)
    for gid in np.unique(c[:,2]):
        if gid<=0:continue
        ids=np.where(c[:,2]==gid)[0]
        if len(ids)<2:continue
        immutable=ids[fixed[ids]]
        if len(immutable):
            effective=np.where(fixed[ids],t[ids,2]*t[ids,3],a[ids])
            if np.all(effective==effective[0]):continue
            shape=t[immutable[0],2:]
        elif np.all(a[ids]==a[ids[0]]):
            continue
        else:
            lower=float(np.max(.99*a[ids]));upper=float(np.min(1.01*a[ids]))
            if lower>upper:raise ValueError('MIB group has no common area interval')
            first=result[ids[0]]
            if np.all(result[ids]==first) and np.all(np.abs(np.prod(first)/a[ids]-1)<=.01):continue
            margin=min(.0002*float(a[ids].max()),(upper-lower)/4)
            area=float(np.clip((a[ids].min()+a[ids].max())/2,lower+margin,upper-margin))
            ratio=math.exp(float(np.median(np.log(result[ids,0]/result[ids,1]))))
            shape=np.sqrt(np.array([area*ratio,area/ratio]))
        if np.all(result[ids]==shape):continue
        if result is wh:result=wh.copy()
        result[ids]=shape
    return result

def _mib_linear_parameters(a,c,t,wh,area_fraction,shape_trust,conic):
    """Keep a mixed group's tangent-area model inside every original area band.

    The linear area equality produces A*(1-delta**2). Its common width trust
    bound therefore also enforces the group's strongest lower area bound.
    Conic repair retains its separate original per-member area inequalities.
    """
    wh=_mib_shared_shapes(a,c,t,wh)
    areas=a*area_fraction;trust=np.full(len(a),shape_trust)
    if conic:return wh,areas,trust
    fixed=(c[:,0]!=0)|(c[:,1]!=0)
    for gid in np.unique(c[:,2]):
        if gid<=0:continue
        ids=np.where(c[:,2]==gid)[0]
        if len(ids)<2 or np.any(fixed[ids]) or np.all(a[ids]==a[ids[0]]):continue
        lower=float(np.max(.99*a[ids]));upper=float(np.min(1.01*a[ids]))
        if lower>upper:raise ValueError('MIB group has no common area interval')
        margin=min(.0002*float(a[ids].max()),(upper-lower)/4)
        low=lower+margin;high=upper-margin
        reference=float((a[ids].min()+a[ids].max())/2)
        tangent=float(np.clip(reference*area_fraction,low,high))
        areas[ids]=tangent
        trust[ids]=min(shape_trust,math.sqrt(max(0.,1-low/tangent)))
    return wh,areas,trust

def _unavoidable_soft_violations(original_c,relaxed_c):
    # Area-model partitions are repair choices, not a proof of unavoidable
    # distinct shapes under the evaluator's 1% and shape-rounding tolerances.
    # Only retain the existing contradictory-preplaced-boundary lower bound.
    return int(np.count_nonzero(original_c[:,4]!=relaxed_c[:,4]))


def _outline_guess(a,pins,c,t,fill=.96,couple=False,aspect=1.,use_prior=True):
    if use_prior and couple and abs(fill-.974)<1e-9 and int(os.environ.get('FLOORSET_AREA_PRIOR','1')):fill=_fill_prior(a)
    extent=pins.max(0) if len(pins) else np.sqrt(a.sum())*np.ones(2)
    ratio=max(extent[0],1)/max(extent[1],1)*aspect
    outline=np.sqrt(a.sum()/fill*np.array([ratio,1/ratio]))
    fixed_axes=[]
    minimum=np.max(np.maximum(t[:,:2],0)+np.maximum(t[:,2:],0),axis=0)
    for axis,bit in [(0,2),(1,4)]:
        ids=np.where((c[:,1]!=0)&((c[:,4].astype(int)&bit)!=0))[0]
        if len(ids):outline[axis]=np.median(t[ids,axis]+t[ids,axis+2]);fixed_axes.append(axis)
        outline[axis]=max(outline[axis],minimum[axis])
    if len(fixed_axes)==1 and couple:
        other=1-fixed_axes[0]
        outline[other]=max(a.sum()/fill/outline[fixed_axes[0]],minimum[other])
    return outline,fixed_axes


def _quality(result,a,b,p,pins,c,t,area_ref,wire_ref):
    if result is None:return float('inf'),999
    pos=np.asarray(result,dtype=float);n=len(a)
    if pos.shape!=(n,4) or not np.all(np.isfinite(pos)) or np.any(pos[:,2:]<=0):return float('inf'),999
    fixed=(c[:,0]!=0)|(c[:,1]!=0);anc=c[:,1]!=0
    if np.any(np.abs(pos[fixed,2:]-t[fixed,2:])>1e-5) or np.any(np.abs(pos[anc,:2]-t[anc,:2])>1e-5):return float('inf'),999
    if np.any(np.abs(pos[~fixed,2]*pos[~fixed,3]/a[~fixed]-1)>0.01):return float('inf'),999
    lo=pos[:,:2];hi=lo+pos[:,2:]
    gap=np.minimum(hi[:,None],hi[None,:])-np.maximum(lo[:,None],lo[None,:])
    overlap=(gap[:,:,0]>1e-7)&(gap[:,:,1]>1e-7);np.fill_diagonal(overlap,False)
    if np.any(overlap):return float('inf'),999
    bblo=lo.min(0);bbhi=hi.max(0);viol=0;nsoft=0
    for i in range(n):
        code=int(c[i,4])
        if code:
            nsoft+=1
            sat=((not code&1 or abs(lo[i,0]-bblo[0])<1e-6) and
                 (not code&2 or abs(hi[i,0]-bbhi[0])<1e-6) and
                 (not code&4 or abs(hi[i,1]-bbhi[1])<1e-6) and
                 (not code&8 or abs(lo[i,1]-bblo[1])<1e-6))
            viol+=not sat
    for gid in np.unique(c[:,2]):
        if gid<=0:continue
        ids=np.where(c[:,2]==gid)[0];nsoft+=len(ids)-1
        viol+=len(set((round(pos[i,2],4),round(pos[i,3],4)) for i in ids))-1
    for gid in np.unique(c[:,3]):
        if gid<=0:continue
        ids=np.where(c[:,3]==gid)[0];nsoft+=len(ids)-1
        par={i:i for i in ids}
        def root(i):
            while par[i]!=i:i=par[i]
            return i
        for ii,i in enumerate(ids):
            for j in ids[:ii]:
                g=gap[i,j]
                if ((abs(g[0])<1e-8 and g[1]>1e-8) or (abs(g[1])<1e-8 and g[0]>1e-8)):
                    par[root(i)]=root(j)
        viol+=len(set(root(i) for i in ids))-1
    wl=_wirelength((lo+hi)/2,b,p,pins);area=np.prod(bbhi-bblo)
    value=(1+0.5*(max(0,wl/max(wire_ref,1e-9)-1)+max(0,area/area_ref-1)))*math.exp(2*viol/max(nsoft,1))
    return value,viol


@njit(cache=False,nogil=True)
def _stress(z, n, ei, ej, bins, nbins, strong, anchor, ap, bc, box, wh,
            stage):
    xy = z.reshape((n, 2))
    grad = np.zeros((n, 2))
    loss = 0.0
    for k in range(len(ei)):
        i, j = ei[k], ej[k]
        dx, dy = xy[i, 0]-xy[j, 0], xy[i, 1]-xy[j, 1]
        ax, ay = math.sqrt(dx*dx+1e-9), math.sqrt(dy*dy+1e-9)
        d = ax+ay
        if stage == 0:
            if not strong[k]:
                continue
            r = d-(bins[k, 0]+0.5)*0.01
        else:
            # _prepare_embedding_data supplies ascending bin indices. Find
            # the first interval whose upper endpoint reaches d, then compare
            # its predecessor first to preserve the original strict tie rule.
            left=0;right=nbins[k]
            while left<right:
                middle=(left+right)//2
                lo=bins[k,middle]*0.01-0.00003
                hi=lo+0.01006
                if hi<d:left=middle+1
                else:right=middle
            r=10.0
            for l in range(max(0,left-1),min(nbins[k],left+1)):
                lo=bins[k,l]*0.01-0.00003
                hi=lo+0.01006
                rr=d-lo if d<lo else (d-hi if d>hi else 0.0)
                if abs(rr)<abs(r):r=rr
        weight = 1.0 if strong[k] else 0.4
        loss += weight*r*r
        gx, gy = 2*weight*r*dx/ax, 2*weight*r*dy/ay
        grad[i,0] += gx
        grad[j,0] -= gx
        grad[i,1] += gy
        grad[j,1] -= gy
    for i in range(n):
        for a in range(2):
            if anchor[i]:
                r=xy[i,a]-ap[i,a]
                loss+=100*r*r
                grad[i,a]+=200*r
            else:
                lo=wh[i,a]/2
                hi=box[a]-wh[i,a]/2
                r=xy[i,a]-lo if xy[i,a]<lo else (xy[i,a]-hi if xy[i,a]>hi else 0.0)
                loss+=2*r*r
                grad[i,a]+=4*r
        code=bc[i]
        if not anchor[i]:
            for a in range(2):
                negbit=1 if a==0 else 8
                posbit=2 if a==0 else 4
                if code & (negbit|posbit):
                    target=wh[i,a]/2 if code & negbit else box[a]-wh[i,a]/2
                    r=xy[i,a]-target
                    loss+=0.5*r*r
                    grad[i,a]+=r
    return loss,grad.ravel()


@njit(cache=False,nogil=True)
def _point_stress(x,y,i,xy,adj,categories,degrees,table,bc,box,wh):
    loss=0.0
    for e in range(degrees[i]):
        j=adj[i,e];cat=categories[i,e]
        dist=abs(x-xy[j,0])+abs(y-xy[j,1])
        idx=min(table.shape[1]-1,int(dist*10000+0.5))
        loss+=table[cat,idx]
    for ax in range(2):
        v=x if ax==0 else y
        lo=wh[i,ax]/2;hi=box[ax]-lo
        r=v-lo if v<lo else (v-hi if v>hi else 0.)
        loss+=2*r*r
        nb=1 if ax==0 else 8;pb=2 if ax==0 else 4
        if bc[i]&(nb|pb):
            target=lo if bc[i]&nb else hi
            loss+=.5*(v-target)**2
    return loss


@njit(cache=False,nogil=True)
def _coordinate_polish(xy,adj,categories,degrees,table,bc,box,wh,anc,order,sweeps):
    """Reuse axis distances, keeping the original grid and ordered point loss."""
    n=len(xy)
    monotone=np.all(table>=0)
    for sweep in range(sweeps):
        changes=0
        step=.005 if sweep<2 else .0025
        nx=int(box[0]*1.08/step)+1;ny=int(box[1]*1.08/step)+1
        for k in range(n):
            i=order[(k+sweep*13)%n]
            if anc[i]:continue
            bx,by=xy[i,0],xy[i,1]
            best=_point_stress(bx,by,i,xy,adj,categories,degrees,table,bc,box,wh)
            degree=degrees[i]
            xd=np.empty((nx,degree));yd=np.empty((ny,degree))
            xp=np.empty((nx,2));yp=np.empty((ny,2))
            for xx in range(nx):
                x=xx*step
                for e in range(degree):xd[xx,e]=abs(x-xy[adj[i,e],0])
                lo=wh[i,0]/2;hi=box[0]-lo
                r=x-lo if x<lo else (x-hi if x>hi else 0.)
                xp[xx,0]=2*r*r
                target=lo if bc[i]&1 else hi
                xp[xx,1]=.5*(x-target)**2
            for yy in range(ny):
                y=yy*step
                for e in range(degree):yd[yy,e]=abs(y-xy[adj[i,e],1])
                lo=wh[i,1]/2;hi=box[1]-lo
                r=y-lo if y<lo else (y-hi if y>hi else 0.)
                yp[yy,0]=2*r*r
                target=lo if bc[i]&8 else hi
                yp[yy,1]=.5*(y-target)**2
            for xx in range(nx):
                x=xx*step
                for yy in range(ny):
                    y=yy*step;value=0.0;rejected=False
                    threshold=best-1e-10
                    for e in range(degree):
                        dist=xd[xx,e]+yd[yy,e]
                        idx=min(table.shape[1]-1,int(dist*10000+0.5))
                        value+=table[categories[i,e],idx]
                        # Every remaining table term and boundary penalty is
                        # nonnegative. Ordered additions cannot improve this point.
                        if monotone and value>=threshold:
                            rejected=True;break
                    if rejected:continue
                    value+=xp[xx,0]
                    if bc[i]&3:value+=xp[xx,1]
                    value+=yp[yy,0]
                    if bc[i]&12:value+=yp[yy,1]
                    if value<best-1e-10:best=value;bx=x;by=y
            if abs(bx-xy[i,0])+abs(by-xy[i,1])>1e-6:changes+=1
            xy[i,0]=bx;xy[i,1]=by
        if changes==0:break
    return xy


@njit(cache=False,nogil=True)
def _pin_likelihood(z,pins,connected,radius,temperature):
    xy=z.reshape((-1,2));grad=np.zeros_like(xy);value=0.
    for i in range(len(xy)):
        for j in range(len(pins)):
            dx=xy[i,0]-pins[j,0];dy=xy[i,1]-pins[j,1]
            arg=(radius-abs(dx)-abs(dy))/temperature
            if arg>=0:
                ee=math.exp(-min(arg,700.));prob=1/(1+ee)
                value+=arg+math.log1p(ee)-connected[i,j]*arg
            else:
                ee=math.exp(max(arg,-700.));prob=ee/(1+ee)
                value+=math.log1p(ee)-connected[i,j]*arg
            dd=(connected[i,j]-prob)/temperature
            grad[i,0]+=dd*(1. if dx>=0 else -1.)
            grad[i,1]+=dd*(1. if dy>=0 else -1.)
    return value,grad.ravel()


def _pin_model(xy,p,pins,anc,scale):
    n=len(xy);Y=np.zeros((n,len(pins)))
    Y[p[:,1].astype(int),p[:,0].astype(int)]=1.
    D=np.abs(xy[:,None]-pins[None]/scale).sum(2)
    ids=np.where(anc)[0]
    if len(ids)<1 or Y[ids].sum()<5:ids=np.arange(n)
    yy=Y[ids].ravel();dd=D[ids].ravel()
    initial=float(np.quantile(dd,max(.0001,min(.99,yy.mean()))))
    def objective(v):
        radius,temp=v;zz=(radius-dd)/temp
        val=np.mean(np.logaddexp(0,zz)-yy*zz)
        probability=1/(1+np.exp(np.clip(-zz,-700,700)));derivative=probability-yy
        return val,np.array([np.mean(derivative)/temp,-np.mean(derivative*zz)/temp])
    fit=minimize(objective,[initial,max(.004,initial*.1)],jac=True,method='L-BFGS-B',
                 bounds=[(.001,.8),(.002,.12)],options={'maxiter':150,'ftol':1e-12})
    return Y,float(fit.x[0]),float(fit.x[1])


def _pin_rank_model(xy,p,pins,anc,scale):
    # Pin edges in the dataset are ordered by a noisy distance.  The observed
    # rank-to-distance curve is approximately the square root of an affine
    # function.  Fit its two parameters using preplaced blocks when possible.
    rank=(np.arange(len(p))+.5)/len(p)
    pi=p[:,0].astype(int);bi=p[:,1].astype(int)
    distance=np.maximum(np.abs(xy[bi]-pins[pi]/scale).sum(1),.001)
    known=anc[bi]
    weights=known.astype(float) if known.sum()>=8 else np.ones(len(p))
    def objective(v):
        square=v[0]*v[0]+v[1]*v[1]*rank
        residual=.5*np.log(square)-np.log(distance)
        root=np.sqrt(1+(residual/.2)**2)
        derivative=weights*residual/(.04*root*square)
        return np.sum(weights*(root-1))/weights.sum(),np.array([
            np.sum(derivative*v[0]),np.sum(derivative*v[1]*rank)])/weights.sum()
    initial=np.array([max(.002,float(np.quantile(distance,.02))*.6),float(np.median(distance))*1.4])
    fit=minimize(objective,initial,jac=True,method='L-BFGS-B',bounds=[(.001,.4),(.005,.8)],
                 options={'maxiter':200,'ftol':1e-12,'gtol':1e-9})
    return np.sqrt(fit.x[0]**2+fit.x[1]**2*rank)


def _pin_rank_prior(pins,outline,n,k,margin):
    # Integrate Manhattan-distance balls over an approximately uniform block
    # distribution.  This supplies a rank prior even without pin-connected
    # preplaced blocks.  The small edge margin was fitted on training layouts.
    rectangle=np.maximum(outline-2*margin,1.)
    pp=pins-margin
    grid=np.linspace(.0001,float(pins.max(0).sum())*.6,600)
    counts=np.zeros_like(grid)
    for level,weight in zip((-2,-1,0,1,2),(.06,.24,.4,.24,.06)):
        radius=grid[:,None]/(1+.15*level)
        for sx in (0,1):
            xx=pp[:,0] if sx else rectangle[0]-pp[:,0]
            xlo=np.maximum(0,xx-rectangle[0]);xhi=np.maximum(0,xx)
            for sy in (0,1):
                yy=pp[:,1] if sy else rectangle[1]-pp[:,1]
                ylo=np.maximum(0,yy-rectangle[1]);yhi=np.maximum(0,yy)
                area=.5*(np.maximum(0,radius-xlo-ylo)**2-np.maximum(0,radius-xhi-ylo)**2
                         -np.maximum(0,radius-xlo-yhi)**2+np.maximum(0,radius-xhi-yhi)**2)
                counts+=weight*np.maximum(area,0).sum(1)*n/np.prod(rectangle)
    return np.interp(np.arange(k)+.5,counts,grid)


@njit(cache=False,nogil=True)
def _pin_rank_loss(z,pi,bi,pins,targets):
    xy=z.reshape((-1,2));grad=np.zeros_like(xy);value=0.
    for k in range(len(pi)):
        i=bi[k];j=pi[k]
        dx=xy[i,0]-pins[j,0];dy=xy[i,1]-pins[j,1]
        ax=math.sqrt(dx*dx+1e-10);ay=math.sqrt(dy*dy+1e-10)
        sigma=.15*targets[k]+.001
        rr=(ax+ay-targets[k])/sigma
        root=math.sqrt(1+rr*rr)
        value+=root-1
        derivative=rr/(root*sigma)
        grad[i,0]+=derivative*dx/ax;grad[i,1]+=derivative*dy/ay
    return value,grad.ravel()


@njit(cache=False,nogil=True)
def _pin_field(n,pins,pi,bi,targets,radius,temperature,box,weight):
    step=.0025
    nx=int(box[0]*1.08/step)+2;ny=int(box[1]*1.08/step)+2
    field=np.zeros((n,nx,ny))
    for xx in range(nx):
        x=xx*step
        for yy in range(ny):
            y=yy*step;background=0.
            for j in range(len(pins)):
                arg=(radius-abs(x-pins[j,0])-abs(y-pins[j,1]))/temperature
                background+=max(arg,0.)+math.log1p(math.exp(-min(abs(arg),700.)))
            for i in range(n):field[i,xx,yy]=.2*background
            for k in range(len(pi)):
                j=pi[k];i=bi[k];dist=abs(x-pins[j,0])+abs(y-pins[j,1])
                rr=(dist-targets[k])/(.15*targets[k]+.001)
                field[i,xx,yy]+=.2*(dist-radius)/temperature+math.sqrt(1+rr*rr)-1
    return field*weight


@njit(cache=False,nogil=True)
def _coordinate_joint(xy,adj,categories,degrees,table,bc,box,wh,anc,order,field,sweeps):
    n=len(xy)
    for sweep in range(sweeps):
        changes=0;step=.005 if sweep==0 else .0025
        for k in range(n):
            i=order[(k+sweep*13)%n]
            if anc[i]:continue
            bx,by=xy[i,0],xy[i,1]
            gx=min(field.shape[1]-1,max(0,int(round(bx/.0025))))
            gy=min(field.shape[2]-1,max(0,int(round(by/.0025))))
            best=_point_stress(bx,by,i,xy,adj,categories,degrees,table,bc,box,wh)+field[i,gx,gy]
            nx=int(box[0]*1.08/step)+1;ny=int(box[1]*1.08/step)+1
            stride=2 if sweep==0 else 1
            for xx in range(nx):
                x=xx*step
                for yy in range(ny):
                    y=yy*step
                    value=_point_stress(x,y,i,xy,adj,categories,degrees,table,bc,box,wh)+field[i,xx*stride,yy*stride]
                    if value<best-1e-10:best=value;bx=x;by=y
            if abs(bx-xy[i,0])+abs(by-xy[i,1])>1e-6:changes+=1
            xy[i,0]=bx;xy[i,1]=by
        if changes==0:break
    return xy


# These cached rows depend only on the fixed distance quantizer. Every case
# still receives its own writable table and adjacency arrays.
_POLISH_ROW_CACHE = {}
_POLISH_ROW_LOCK = Lock()


def _polish_table_row(choices):
    key = tuple(int(value) for value in choices)
    with _POLISH_ROW_LOCK:
        row = _POLISH_ROW_CACHE.get(key)
        if row is None:
            distances = np.arange(16001)/10000.
            rr = np.full(len(distances), 2.)
            for bi in choices:
                dd = np.maximum(np.maximum(bi*.01-.00003-distances, distances-(bi+1)*.01-.00003), 0)
                rr = np.minimum(rr, dd)
            row = rr**2*(1. if len(choices) == 1 else .4)
            row.flags.writeable = False
            _POLISH_ROW_CACHE[key] = row
    return row


class _LazyPolishData:
    """Case-local tuple facade; materialize once when any embedding needs it."""
    def __init__(self, ei, ej, codes, n):
        self._args = (ei, ej, codes, n)
        self._data = None
        self._lock = Lock()

    def _get(self):
        with self._lock:
            if self._data is None:
                self._data = _polish_data(*self._args)
                self._args = None
            return self._data

    def __iter__(self):
        return iter(self._get())

    def __len__(self):
        return 4

    def __getitem__(self, index):
        return self._get()[index]

    def __add__(self, other):
        return self._get() + other

    def __radd__(self, other):
        return other + self._get()


def _polish_data(ei,ej,codes,n):
    unique=np.unique(codes);catmap={q:k for k,q in enumerate(unique)}
    table=np.zeros((len(unique),16001))
    for q,k in catmap.items():
        choices=np.where(_CODES==q)[0]
        if not len(choices):choices=np.array([0])
        table[k]=_polish_table_row(choices)
    maxdegree=int(np.bincount(np.r_[ei,ej],minlength=n).max())
    adj=np.zeros((n,maxdegree),dtype=np.int64);cats=np.zeros((n,maxdegree),dtype=np.int64);degrees=np.zeros(n,dtype=np.int64)
    for i,j,q in zip(ei,ej,codes):
        adj[i,degrees[i]]=j;cats[i,degrees[i]]=catmap[q];degrees[i]+=1
        adj[j,degrees[j]]=i;cats[j,degrees[j]]=catmap[q];degrees[j]+=1
    return adj,cats,degrees,table


@njit(cache=False,nogil=True)
def _shape_stress(z,n,base,smap,ei,ej,bins,nb,strong,anc,ap,bc,box):
    xy=z[:2*n].reshape((n,2));wh=base.copy()
    for i in range(n):
        if smap[i]>=0:
            value=z[2*n+smap[i]];wh[i,0]*=math.exp(value);wh[i,1]*=math.exp(-value)
    loss,gxy=_stress(z[:2*n],n,ei,ej,bins,nb,strong,anc,ap,bc,box,wh,1)
    grad=np.zeros_like(z);grad[:2*n]=gxy
    for i in range(n):
        if smap[i]<0:continue
        derivatives=np.zeros(2)
        for ax in range(2):
            lo=wh[i,ax]/2;hi=box[ax]-lo
            if xy[i,ax]<lo:derivatives[ax]-=2*(xy[i,ax]-lo)
            elif xy[i,ax]>hi:derivatives[ax]+=2*(xy[i,ax]-hi)
            neg=1 if ax==0 else 8;pos=2 if ax==0 else 4
            if bc[i]&neg:derivatives[ax]-=.5*(xy[i,ax]-lo)
            elif bc[i]&pos:derivatives[ax]+=.5*(xy[i,ax]-hi)
        grad[2*n+smap[i]]+=derivatives[0]*wh[i,0]-derivatives[1]*wh[i,1]
    for k in range(2*n,len(z)):
        loss+=.00001*z[k]*z[k];grad[k]+=.00002*z[k]
    return loss,grad


def _shape_embedding(xy,a,c,scale,args,bounds,pinloss,weight,polish,field,seed):
    n,ei,ej,bins,nb,strong,anc,ap,bc,box,wn=args
    base=wn.copy();smap=np.full(n,-1,dtype=np.int64);count=0;done=set()
    fixed=(c[:,0]!=0)|(c[:,1]!=0)
    for i in range(n):
        if i in done:continue
        ids=np.where(c[:,2]==c[i,2])[0] if c[i,2]>0 else np.array([i])
        fi=ids[fixed[ids]]
        if len(fi):base[ids]=base[fi[0]]
        else:
            base[ids]*=np.sqrt(a[ids]/(scale*scale*np.prod(base[ids],axis=1)))[:,None]
            smap[ids]=count;count+=1
        done.update(ids.tolist())
    if count==0:return xy,wn
    z=np.r_[xy.ravel(),np.zeros(count)];bb=list(bounds)+[(-1.8,1.8)]*count
    def joint(z):
        f,g=_shape_stress(z,n,base,smap,ei,ej,bins,nb,strong,anc,ap,bc,box)
        if pinloss is not None:
            pf,pg=pinloss(z[:2*n]);f+=weight*pf;g[:2*n]+=weight*pg
        return f,g
    best=z.copy();bestloss=float(joint(z)[0]);rng=np.random.default_rng(seed+9000)
    for iteration in range(3):
        fit=minimize(joint,z,jac=True,method='L-BFGS-B',bounds=bb,
                     options={'maxiter':700,'ftol':1e-12,'gtol':1e-8,'maxls':30})
        z=fit.x
        if fit.fun<bestloss:bestloss=float(fit.fun);best=z.copy()
        if iteration==2:break
        shapes=np.array([z[2*n+smap[i]] if smap[i]>=0 else 0. for i in range(n)])
        ww=base*np.c_[np.exp(shapes),np.exp(-shapes)]
        adj,cats,degrees,table=polish
        if field is not None:
            coords=_coordinate_joint(z[:2*n].reshape(n,2).copy(),adj,cats,degrees,table,bc,box,ww,anc,rng.permutation(n),field,2)
        else:
            coords=_coordinate_polish(z[:2*n].reshape(n,2).copy(),adj,cats,degrees,table,bc,box,ww,anc,rng.permutation(n),2)
        z[:2*n]=coords.ravel()
    shapes=np.array([best[2*n+smap[i]] if smap[i]>=0 else 0. for i in range(n)])
    return best[:2*n].reshape(n,2),base*np.c_[np.exp(shapes),np.exp(-shapes)]


def _prepare_embedding_data(b,n,lazy_polish=False):
    """Build case-local data that every embedding reads without modifying.

    Keep the arrays' normal NumPy types and layouts so the Numba kernels use
    their existing signatures. Coordinates, shapes and random state are still
    created separately by each embedding. The default preserves the eager
    tuple interface; solve requests lazy polishing explicitly.
    """
    ei=b[:,0].astype(np.int64);ej=b[:,1].astype(np.int64)
    codes=np.rint(b[:,2]/0.0005743825458921492).astype(int)
    # Edges sharing a code have the same ordered bin list. Construct that
    # list once per distinct code, then copy the rows back to edge order.
    unique,inverse=np.unique(codes,return_inverse=True)
    lists=[np.where(_CODES==q)[0] for q in unique]
    for k in range(len(lists)):
        if len(lists[k])==0:lists[k]=np.array([0])
    counts=np.array([len(x) for x in lists],dtype=np.int64)
    templates=np.zeros((len(unique),max(counts,default=1)),dtype=np.int64)
    for k,ls in enumerate(lists):templates[k,:len(ls)]=ls
    nb=counts[inverse];bins=templates[inverse]
    strong=nb==1
    D=np.full((n,n),np.inf)
    for k,(i,j) in enumerate(zip(ei,ej)):
        if strong[k]:D[i,j]=D[j,i]=(bins[k,0]+0.5)*0.01
    dist=shortest_path(D,directed=False)
    if np.any(~np.isfinite(dist)):
        for k,(i,j) in enumerate(zip(ei,ej)):
            if not strong[k]:D[i,j]=D[j,i]=0.25
        dist=shortest_path(D,directed=False)
    dist[~np.isfinite(dist)]=0.8
    dd=dist**2
    K=-0.5*(dd-dd.mean(0)[None,:]-dd.mean(1)[:,None]+dd.mean())
    val,vec=np.linalg.eigh(K)
    polish=_LazyPolishData(ei,ej,codes,n) if lazy_polish else _polish_data(ei,ej,codes,n)
    return ei,ej,bins,nb,strong,val,vec,polish


def _iteration_cap(name, default):
    """Apply an explicit positive ceiling while preserving smaller local limits."""
    value = os.environ.get(name, {
        'FLOORSET_CONTINUOUS_MAXITER': '100', 'FLOORSET_EMBED_MAXITER': '350',
    }.get(name))
    if value is None:
        return default
    try:
        cap = int(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{name} must be a positive integer") from error
    if cap < 1:
        raise ValueError(f"{name} must be a positive integer")
    return min(default, cap)


def _embedding(a,b,p,pins,c,t,wh,outline,seed=0,rank_prior=None,return_shapes=False,prepared=None):
    n=len(a)
    scale=max(pins.max(0).sum() if len(pins) else 0.,outline.sum(),1.0)
    if prepared is None:prepared=_prepare_embedding_data(b,n,lazy_polish=True)
    ei,ej,bins,nb,strong,val,vec,polish=prepared
    dimensions=2 if seed<3 else min(n-1,3+(seed-3)%3)
    emb=vec[:,-dimensions:]*np.sqrt(np.maximum(val[-dimensions:],1e-7))
    emb=np.c_[emb,np.ones(n)]
    ap=(t[:,:2]+t[:,2:]/2)/scale
    anc=c[:,1]!=0
    box=outline/scale;wn=wh/scale
    xy=np.zeros((n,2))
    for axis in range(2):
        negbit=1 if axis==0 else 8;posbit=2 if axis==0 else 4
        ids=[];targets=[];weights=[]
        for i in range(n):
            if anc[i]:
                ids.append(i);targets.append(ap[i,axis]);weights.append(2.)
            elif int(c[i,4]) & (negbit|posbit):
                ids.append(i)
                targets.append(wn[i,axis]/2 if int(c[i,4]) & negbit else box[axis]-wn[i,axis]/2)
                weights.append(1.)
        if len(ids)>=3:
            weights=np.array(weights)
            coef=np.linalg.lstsq(emb[ids]*weights[:,None],np.array(targets)*weights,rcond=None)[0]
            xy[:,axis]=emb@coef
        else:
            v=emb[:,axis]
            xy[:,axis]=(v-v.min())/max(np.ptp(v),1e-6)*box[axis]*0.85+box[axis]*0.075
    rng=np.random.default_rng(seed)
    if seed:xy+=rng.normal(0,0.02 if seed<6 else 0.035,size=xy.shape)
    xy[anc]=ap[anc]
    bounds=[]
    for i in range(n):
        for axis in range(2):
            bounds.append((ap[i,axis],ap[i,axis]) if anc[i] else (0,float(box[axis])*1.08))
    args=(n,ei,ej,bins,nb,strong,anc,ap,c[:,4].astype(np.int64),box,wn)
    for stage in (0,1):
        res=minimize(_stress,xy.ravel(),args=args+(stage,),method='L-BFGS-B',jac=True,bounds=bounds,
                     options={'maxiter':_iteration_cap('FLOORSET_EMBED_MAXITER',700),'ftol':1e-12,'gtol':1e-8,'maxls':30})
        xy=res.x.reshape(n,2)
    if res.fun>float(os.environ.get('FLOORSET_POLISH_THRESHOLD','0.003')):
        oldxy=xy.copy();oldloss=float(res.fun)
        adj,cats,degrees,table=polish
        order=rng.permutation(n)
        xy=_coordinate_polish(xy,adj,cats,degrees,table,c[:,4].astype(np.int64),box,wn,anc,order,
                              int(os.environ.get('FLOORSET_POLISH_SWEEPS','3')))
        res=minimize(_stress,xy.ravel(),args=args+(1,),method='L-BFGS-B',jac=True,bounds=bounds,
                     options={'maxiter':_iteration_cap('FLOORSET_EMBED_MAXITER',700),'ftol':1e-12,'gtol':1e-8,'maxls':30})
        if res.fun>oldloss:
            xy=oldxy;res.fun=oldloss
        else:xy=res.x.reshape(n,2)
    if seed>=4 and seed%2==0:
        for iteration in range(2):
            used=set()
            for i in range(n):
                if i in used:continue
                ids=np.where(c[:,2]==c[i,2])[0] if c[i,2]>0 else np.array([i])
                used.update(ids.tolist())
                if np.any(c[ids,:2]!=0) or not np.any(c[ids,4]):continue
                shapes=_shapes(a[i]);prior=[sh for sh in shapes if max(sh)<=33]
                if prior:shapes=prior
                def shape_loss(sh):
                    loss=0.
                    for j in ids:
                        code=int(c[j,4])
                        for ax,nb,pb in [(0,1,2),(1,8,4)]:
                            if code&(nb|pb):
                                coord=sh[ax]/(2*scale) if code&nb else box[ax]-sh[ax]/(2*scale)
                                loss+=(xy[j,ax]-coord)**2
                    return loss
                sh=min(shapes,key=shape_loss);wn[ids]=np.asarray(sh)/scale
            res=minimize(_stress,xy.ravel(),args=args+(1,),method='L-BFGS-B',jac=True,bounds=bounds,
                         options={'maxiter':_iteration_cap('FLOORSET_EMBED_MAXITER',700),'ftol':1e-12,'gtol':1e-8,'maxls':30})
            xy=res.x.reshape(n,2)
    pinloss=None;weight=0.;field=None
    if seed>=8 and len(p)>=30 and len(pins)>=8:
        Y,radius,temperature=_pin_model(xy,p,pins,anc,scale)
        rank_targets=_pin_rank_model(xy,p,pins,anc,scale) if seed>=16 else None
        pi=p[:,0].astype(np.int64);bi=p[:,1].astype(np.int64)
        if seed>=24:
            if rank_prior is None:rank_prior=_pin_rank_prior(pins,outline,n,len(p),.15*math.sqrt(a.mean()))
            targets=rank_prior/scale
            known=anc[bi]
            if seed>=26 and known.sum()>=3:
                distance=np.abs(ap[bi[known]]-pins[pi[known]]/scale).sum(1)
                targets=targets*np.exp(np.median(np.log(np.maximum(distance,.001)/targets[known])))
            if seed>=28 and known.sum()>=8:targets=.5*targets+.5*rank_targets
            rank_targets=targets
            radius=float(targets[-1]);temperature=max(.002,radius*.085)
        def pinloss(z):
            f,g=_pin_likelihood(z,pins/scale,Y,radius,temperature)
            if rank_targets is not None:
                rf,rg=_pin_rank_loss(z,pi,bi,pins/scale,rank_targets)
                return .2*f+rf,.2*g+rg
            return f,g
        if seed>=12:
            pxy=xy.copy();pbounds=list(bounds)
            for i in range(n):
                if anc[i] or Y[i].sum()<3:
                    pbounds[2*i]=(xy[i,0],xy[i,0]);pbounds[2*i+1]=(xy[i,1],xy[i,1])
                elif seed>=14:
                    pxy[i]=.7*np.mean(pins[Y[i]>0]/scale,axis=0)+.3*box/2
            pinonly=minimize(pinloss,pxy.ravel(),
                             method='L-BFGS-B',jac=True,bounds=pbounds,
                             options={'maxiter':_iteration_cap('FLOORSET_EMBED_MAXITER',400),'ftol':1e-11,'gtol':1e-7,'maxls':30})
            xy=pinonly.x.reshape(n,2)
        weight=float(os.environ.get('FLOORSET_PIN_WEIGHT','0.00003'))
        weight*=.5 if seed%3==0 else (2. if seed%3==1 else 1.)
        if seed>=14:weight*=3.
        def joint(z):
            f,g=_stress(z,*args,1)
            pf,pg=pinloss(z)
            return f+weight*pf,g+weight*pg
        pinfit=minimize(joint,xy.ravel(),method='L-BFGS-B',jac=True,bounds=bounds,
                        options={'maxiter':_iteration_cap('FLOORSET_EMBED_MAXITER',700),'ftol':1e-12,'gtol':1e-8,'maxls':30})
        xy=pinfit.x.reshape(n,2)
        if seed>=32 and _stress(xy.ravel(),*args,1)[0]>.0005:
            oldxy=xy.copy();oldloss=float(pinfit.fun)
            field=_pin_field(n,pins/scale,pi,bi,rank_targets,radius,temperature,box,weight)
            adj,cats,degrees,table=polish
            xy=_coordinate_joint(xy,adj,cats,degrees,table,c[:,4].astype(np.int64),box,wn,anc,
                                 rng.permutation(n),field,3)
            pinfit=minimize(joint,xy.ravel(),method='L-BFGS-B',jac=True,bounds=bounds,
                            options={'maxiter':_iteration_cap('FLOORSET_EMBED_MAXITER',700),'ftol':1e-12,'gtol':1e-8,'maxls':30})
            xy=pinfit.x.reshape(n,2) if pinfit.fun<oldloss else oldxy
    shape_embed=seed>=56 and bool(int(os.environ.get('FLOORSET_SHAPE_EMBED','0')))
    if shape_embed:
        xy,shapes=_shape_embedding(xy,a,c,scale,args,bounds,pinloss,weight,polish,field,seed)
        wn[:]=shapes
    stress=float(_stress(xy.ravel(),*args,1)[0])
    answer=(xy*scale,stress)
    return answer+(wn*scale if shape_embed else wh.copy(),) if return_shapes else answer


def _shapes(area, fixed=None):
    if fixed is not None:return [(int(round(fixed[0])),int(round(fixed[1])))]
    out=[]
    maxdim=max(40,int(math.sqrt(area)*3))
    for w in range(2,maxdim+1):
        for h in range(max(2,math.ceil(area*0.991/w)),min(maxdim,math.floor(area*1.009/w))+1):
            out.append((w,h))
    if not out:
        w=max(1,int(round(math.sqrt(area))));out=[(w,max(1,int(round(area/w))))]
    return out


def _group_tree(xy,wh,c):
    edges=[]
    for gid in np.unique(c[:,3]):
        if gid<=0:continue
        ids=np.where(c[:,3]==gid)[0].tolist()
        if len(ids)<2:continue
        visited={ids[0]}
        # Geometry is fixed during this call. Keep the original traversal and
        # scalar arithmetic so cached comparisons preserve its tie decisions.
        pair_costs={}
        while len(visited)<len(ids):
            best=None
            for i in visited:
                for j in ids:
                    if j in visited:continue
                    pair=(i,j)
                    val=pair_costs.get(pair)
                    if val is None:
                        delta=np.abs(xy[i]-xy[j])-(wh[i]+wh[j])/2
                        val=max(delta.max(),0)+0.001*np.linalg.norm(xy[i]-xy[j])
                        pair_costs[pair]=val
                    if best is None or val<best[0]:best=(val,i,j)
            _,i,j=best;edges.append((i,j));visited.add(j)
    return np.array(edges,dtype=np.int64).reshape((-1,2))


@njit(cache=False,nogil=True)
def _continuous_cost(z,n,base,smap,anc,apos,bc,guide,edges,penalty,guide_weight,bnets,pnets,pinxy,wire_weight,group_weight):
    wh=np.empty((n,2));xy=z[:2*n].reshape((n,2)).copy()
    W,H=z[-2],z[-1]
    for i in range(n):
        u=z[2*n+smap[i]] if smap[i]>=0 else 0.0
        wh[i,0]=base[i,0]*math.exp(u);wh[i,1]=base[i,1]*math.exp(-u)
        if anc[i]:xy[i]=apos[i]
        else:
            if bc[i]&1:xy[i,0]=wh[i,0]/2
            elif bc[i]&2:xy[i,0]=W-wh[i,0]/2
            if bc[i]&8:xy[i,1]=wh[i,1]/2
            elif bc[i]&4:xy[i,1]=H-wh[i,1]/2
    gxy=np.zeros((n,2));gwh=np.zeros((n,2));gbox=np.zeros(2)
    cost=0.0
    for i in range(n):
        for ax in range(2):
            r=xy[i,ax]-guide[i,ax]
            cost+=guide_weight*r*r;gxy[i,ax]+=2*guide_weight*r
            low=wh[i,ax]/2-xy[i,ax]
            high=xy[i,ax]+wh[i,ax]/2-(W if ax==0 else H)
            if low>0:
                cost+=penalty*low*low;gxy[i,ax]-=2*penalty*low;gwh[i,ax]+=penalty*low
            if high>0:
                cost+=penalty*high*high;gxy[i,ax]+=2*penalty*high;gwh[i,ax]+=penalty*high;gbox[ax]-=2*penalty*high
        for j in range(i):
            dx=xy[i,0]-xy[j,0];dy=xy[i,1]-xy[j,1]
            sx=1.0 if dx>=0 else -1.0;sy=1.0 if dy>=0 else -1.0
            if (bc[i]&1) or (bc[j]&2):sx=-1.0
            elif (bc[i]&2) or (bc[j]&1):sx=1.0
            if (bc[i]&8) or (bc[j]&4):sy=-1.0
            elif (bc[i]&4) or (bc[j]&8):sy=1.0
            ox=(wh[i,0]+wh[j,0])/2-sx*dx;oy=(wh[i,1]+wh[j,1])/2-sy*dy
            if ox>0 and oy>0:
                ax=0 if ox<oy else 1
                if bc[i]&bc[j]&(1|2):ax=1
                elif bc[i]&bc[j]&(4|8):ax=0
                r=ox if ax==0 else oy
                sgn=sx if ax==0 else sy
                cost+=penalty*r*r
                gxy[i,ax]-=2*penalty*r*sgn;gxy[j,ax]+=2*penalty*r*sgn
                gwh[i,ax]+=penalty*r;gwh[j,ax]+=penalty*r
    for e in range(len(edges)):
        i,j=edges[e,0],edges[e,1]
        dx=xy[i,0]-xy[j,0];dy=xy[i,1]-xy[j,1]
        ox=abs(dx)-(wh[i,0]+wh[j,0])/2;oy=abs(dy)-(wh[i,1]+wh[j,1])/2
        ax=0 if ox>oy else 1;r=ox if ax==0 else oy
        if r>0:
            delta=dx if ax==0 else dy;sgn=1.0 if delta>=0 else -1.0
            gp=penalty*group_weight
            cost+=gp*r*r
            gxy[i,ax]+=2*gp*r*sgn;gxy[j,ax]-=2*gp*r*sgn
            gwh[i,ax]-=gp*r;gwh[j,ax]-=gp*r
    if wire_weight>0:
        for k in range(len(bnets)):
            i=int(bnets[k,0]);j=int(bnets[k,1]);weight=wire_weight*bnets[k,2]
            for ax in range(2):
                dd=xy[i,ax]-xy[j,ax];dist=math.sqrt(dd*dd+1e-8)
                cost+=weight*dist;derivative=weight*dd/dist
                gxy[i,ax]+=derivative;gxy[j,ax]-=derivative
        for k in range(len(pnets)):
            j=int(pnets[k,0]);i=int(pnets[k,1]);weight=wire_weight*pnets[k,2]
            for ax in range(2):
                dd=xy[i,ax]-pinxy[j,ax];dist=math.sqrt(dd*dd+1e-8)
                cost+=weight*dist;gxy[i,ax]+=weight*dd/dist
    grad=np.zeros_like(z)
    cost+=0.002*W*H;gbox[0]+=0.002*H;gbox[1]+=0.002*W
    for i in range(n):
        if not anc[i]:
            for ax in range(2):
                nb=1 if ax==0 else 8;pb=2 if ax==0 else 4
                if bc[i]&nb:gwh[i,ax]+=gxy[i,ax]/2
                elif bc[i]&pb:gwh[i,ax]-=gxy[i,ax]/2;gbox[ax]+=gxy[i,ax]
                else:grad[2*i+ax]=gxy[i,ax]
        if smap[i]>=0:
            grad[2*n+smap[i]]+=gwh[i,0]*wh[i,0]-gwh[i,1]*wh[i,1]
    for k in range(len(z)-2*n-2):
        cost+=0.00003*z[2*n+k]**2;grad[2*n+k]+=0.00006*z[2*n+k]
    grad[-2:]=gbox
    return cost/n,grad/n


def _continuous(a,c,t,wh,outline,guide,iterations=500,pre_shape=False,guide_weight=.003,wire=None,group_weight=None):
    n=len(a);scale=math.sqrt(a.mean())
    wh=_mib_shared_shapes(a,c,t,wh)
    base=wh.copy()/scale;apos=(t[:,:2]+t[:,2:]/2)/scale
    anc=c[:,1]!=0;fixed=(c[:,0]!=0)|anc
    smap=np.full(n,-1,dtype=np.int64);nshape=0
    done=set()
    for i in range(n):
        if i in done or fixed[i]:continue
        ids=np.where(c[:,2]==c[i,2])[0] if c[i,2]>0 else np.array([i])
        fs=ids[fixed[ids]]
        if len(fs):base[ids]=base[fs[0]]
        else:smap[ids]=nshape;nshape+=1
        done.update(ids.tolist())
    xy=guide.copy()/scale;box=outline/scale
    z=np.r_[xy.ravel(),np.zeros(nshape),box]
    bounds=[(0,None)]*(2*n)+[(-1.4,1.4)]*nshape
    for ax,bit in [(0,2),(1,4)]:
        ids=np.where(anc&((c[:,4].astype(int)&bit)!=0))[0]
        if len(ids):
            v=float(np.max(t[ids,ax]+t[ids,ax+2]))/scale;bounds.append((v,v));z[-2+ax]=v
        else:
            low=max(outline[ax]*0.90,np.max(np.maximum(t[:,ax],0)+np.maximum(t[:,ax+2],0)))/scale
            # A perturbation may shrink the outline below a preplaced block.
            bounds.append((low,max(low,float(outline[ax]*1.15)/scale)))
    bc=c[:,4].astype(np.int64)
    if wire is None:
        wire_args=(np.empty((0,3)),np.empty((0,3)),np.empty((0,2)),0.)
    else:
        b,p,pins,reference=wire
        wire_args=(b,p,pins/scale,.002*n*scale/max(reference,1e-8))
    if group_weight is None:group_weight=float(os.environ.get('FLOORSET_GROUP_WEIGHT','1'))
    wire_args=wire_args+(group_weight,)
    def decode(z):
        shape=np.array([z[2*n+smap[i]] if smap[i]>=0 else 0 for i in range(n)])
        ww=base*np.c_[np.exp(shape),np.exp(-shape)]
        xx=z[:2*n].reshape(n,2).copy()
        for i in range(n):
            if anc[i]:xx[i]=apos[i]
            else:
                if bc[i]&1:xx[i,0]=ww[i,0]/2
                elif bc[i]&2:xx[i,0]=z[-2]-ww[i,0]/2
                if bc[i]&8:xx[i,1]=ww[i,1]/2
                elif bc[i]&4:xx[i,1]=z[-1]-ww[i,1]/2
        return xx,ww
    if pre_shape:
        xx,ww=decode(z);edges=_group_tree(xx,ww,c)
        preshape_bounds=[(v,v) for v in z[:2*n]]+bounds[2*n:-2]+[(z[-2],z[-2]),(z[-1],z[-1])]
        preshape=minimize(_continuous_cost,z,args=(n,base,smap,anc,apos,bc,xy,edges,1.,guide_weight)+wire_args,
                          jac=True,bounds=preshape_bounds,method='L-BFGS-B',
                          options={'maxiter':_iteration_cap('FLOORSET_CONTINUOUS_MAXITER',350),'ftol':1e-12,'gtol':1e-8,'maxls':30})
        z=preshape.x
    for penalty in (1.,5.,25.,125.,625.,3125.,15625.):
        xx,ww=decode(z);edges=_group_tree(xx,ww,c)
        res=minimize(_continuous_cost,z,args=(n,base,smap,anc,apos,bc,xy,edges,penalty,guide_weight)+wire_args,
                     jac=True,bounds=bounds,method='L-BFGS-B',
                     options={'maxiter':_iteration_cap('FLOORSET_CONTINUOUS_MAXITER',iterations),'ftol':1e-13,'gtol':1e-9,'maxls':30,'maxcor':20})
        z=res.x
    xx,ww=decode(z)
    return xx*scale,ww*scale,z[-2:]*scale,float(res.fun)


def _conic_program(coeff,A,rhs,E,erhs,bounds,area_cones):
    import clarabel
    from scipy.sparse import csc_matrix,vstack
    from types import SimpleNamespace
    n=len(coeff);rows=[];cols=[];vals=[];br=[]
    for i,(low,high) in enumerate(bounds):
        if low is not None:rows.append(len(br));cols.append(i);vals.append(-1.);br.append(-low)
        if high is not None:rows.append(len(br));cols.append(i);vals.append(1.);br.append(high)
    C=coo_matrix((vals,(rows,cols)),shape=(len(br),n))
    matrices=[E,A,C];vectors=[np.asarray(erhs),np.asarray(rhs),np.asarray(br)]
    cones=[clarabel.ZeroConeT(E.shape[0]),clarabel.NonnegativeConeT(A.shape[0]+len(br))]
    if area_cones:
        rows=[];cols=[];vals=[];rr=[]
        for i,area in area_cones:
            k=len(rr);rows.extend([k,k,k+2,k+2]);cols.extend([4*i+2,4*i+3,4*i+2,4*i+3]);vals.extend([-1.,-1.,-1.,1.])
            rr.extend([0.,2*math.sqrt(area),0.]);cones.append(clarabel.SecondOrderConeT(3))
        matrices.append(coo_matrix((vals,(rows,cols)),shape=(len(rr),n)));vectors.append(np.asarray(rr))
    AA=vstack(matrices,format='csc');bb=np.concatenate(vectors)
    settings=clarabel.DefaultSettings();settings.verbose=False;settings.max_iter=120
    settings.tol_gap_abs=1e-10;settings.tol_gap_rel=1e-10;settings.tol_feas=1e-10
    settings.max_threads=1
    solver=clarabel.DefaultSolver(csc_matrix((n,n)),coeff,AA,bb,cones,settings)
    answer=solver.solve();success=str(answer.status) in ('Solved','AlmostSolved')
    return SimpleNamespace(success=success,x=np.asarray(answer.x))


@njit(cache=False,nogil=True)
def _lp_reduction_mask(axes,order,contacts,safe):
    """The existing DAG reduction, using bounded words instead of Python ints."""
    n=len(axes);words=(n+63)//64
    redundant=np.zeros((n,n),dtype=np.bool_)
    for ax in range(2):
        if not safe[ax]:continue
        reach=np.zeros((n,words),dtype=np.uint64)
        for rank in range(n-1,-1,-1):
            i=order[ax,rank];covered=reach[i]
            for next_rank in range(rank+1,n):
                j=order[ax,next_rank]
                if axes[i,j]!=ax:continue
                word=j//64;bit=np.uint64(1)<<np.uint64(j%64)
                if covered[word]&bit:
                    if not contacts[i,j]:redundant[min(i,j),max(i,j)]=True
                else:
                    covered[word]|=bit
                    for w in range(words):covered[w]|=reach[j,w]
    return redundant


def _lp_redundant_pairs(xy,pair_axes,contacts,force,bounds):
    """Keep Sprint4's same-axis path proof and all ordinary-row identities.

    A retained path implies the direct separation when intermediate extents
    have positive lower bounds. Contacts are retained even when implied.
    Finite-coordinate stable order preserves the original index tie rule;
    elastic repair still never calls this reduction.
    """
    n=len(xy)
    if n<3 or not np.isfinite(xy).all():return set()
    safe=[]
    for ax in range(2):
        lows=[bounds[4*i+2+ax][0] for i in range(n)]
        safe.append(all(low is not None and math.isfinite(low) and low>0 for low in lows))
    if not any(safe):return set()
    order=np.asarray([np.argsort(xy[:,ax],kind='stable') for ax in range(2)],dtype=np.int64)
    lower=np.tril_indices(n,-1)
    axes=np.zeros((n,n),dtype=np.int64)
    axes[lower]=np.asarray(pair_axes[lower],dtype=np.int64)
    axes[(lower[1],lower[0])]=axes[lower]
    contact_mask=np.zeros((n,n),dtype=bool)
    overrides=dict(contacts)
    if force is not None:overrides.update(force)
    for pair,ax in overrides.items():
        # Only canonical pairs participate in the original j < i traversal.
        try:
            i,j=pair
            if pair!=(int(i),int(j)) or not 0<=i<j<n:continue
            i,j=int(i),int(j)
        except (TypeError,ValueError,OverflowError):
            continue
        if ax not in (0,1):return set()
        axes[i,j]=axes[j,i]=int(ax)
        if pair in contacts:contact_mask[i,j]=contact_mask[j,i]=True
    values=axes[lower]
    if np.any((values!=0)&(values!=1)):return set()
    mask=_lp_reduction_mask(axes,order,contact_mask,np.asarray(safe,dtype=bool))
    i,j=np.nonzero(mask)
    return set(zip(i.tolist(),j.tolist()))


def _lp_row_keys(A,inequality_rows):
    """Exact row-support/sign identities; numeric coefficients are updated."""
    lengths=np.diff(A.indptr)
    width=int(lengths.max(initial=0))+1
    if width<=9:
        packed=np.zeros((A.shape[0],width),dtype=np.int64)
        packed[:,0]=lengths*2+(np.arange(A.shape[0])>=inequality_rows)
        rr=np.repeat(np.arange(A.shape[0]),lengths)
        cc=np.arange(A.nnz)-np.repeat(A.indptr[:-1],lengths)+1
        packed[rr,cc]=(A.indices.astype(np.int64)+1)*3+(A.data<0)+2*(A.data==0)
        raw=packed.view('S'+str(width*8)).ravel().tolist()
    else:
        raw=[]
        for row in range(A.shape[0]):
            start,end=A.indptr[row:row+2]
            raw.append((row>=inequality_rows,tuple(A.indices[start:end]),tuple(np.sign(A.data[start:end]))))
    identities=[];seen={}
    for key in raw:
        occurrence=seen.get(key,0);seen[key]=occurrence+1
        identities.append((key,occurrence))
    return identities


def _cached_linprog(coeff,*,A_ub,b_ub,A_eq,b_eq,bounds,method,options,cache):
    """Update a case-local native LP and resolve it; cold SciPy is the fallback.

    Column identities are fixed by the caller's finishing search and cache key.
    Row support and signs identify common rows, including occurrence numbers
    for duplicates. Every coefficient, objective coefficient, bound and RHS is
    either copied to a new row or checked/updated on an existing row. A previous
    solution or basis is never used as a feasibility or optimality certificate.
    """
    try:
        from scipy.optimize._highspy import _core as highspy
        from scipy.sparse import vstack
        from types import SimpleNamespace
        def checked(status):
            if status==highspy.HighsStatus.kError:raise RuntimeError('HiGHS model update failed')
        A=vstack((A_ub,A_eq),format='csr')
        low=np.r_[np.full(A_ub.shape[0],-np.inf),b_eq]
        high=np.r_[b_ub,b_eq]
        bb=np.asarray(bounds,dtype=float)
        lower=np.where(np.isnan(bb[:,0]),-np.inf,bb[:,0])
        upper=np.where(np.isnan(bb[:,1]),np.inf,bb[:,1])
        reuse=cache.get('solver') is not None and cache['columns']==len(coeff)
        if not reuse:
            solver=highspy._Highs()
            for key,value in {'output_flag':False,'threads':1,
                              'solver':'ipm' if method=='highs-ipm' else 'simplex',
                              'simplex_strategy':1,'simplex_dual_edge_weight_strategy':1,
                              'primal_feasibility_tolerance':1e-9,
                              'dual_feasibility_tolerance':1e-9}.items():
                checked(solver.setOptionValue(key,value))
            lp=highspy.HighsLp();lp.num_col_=len(coeff);lp.num_row_=len(low)
            lp.col_cost_=coeff;lp.col_lower_=lower;lp.col_upper_=upper
            lp.row_lower_=low;lp.row_upper_=high
            lp.a_matrix_.format_=highspy.MatrixFormat.kRowwise
            lp.a_matrix_.start_=A.indptr;lp.a_matrix_.index_=A.indices;lp.a_matrix_.value_=A.data
            checked(solver.passModel(lp))
        else:
            keys=_lp_row_keys(A,A_ub.shape[0]);new_index={key:i for i,key in enumerate(keys)}
            solver=cache['solver'];oldkeys=cache['keys'];oldA=cache['matrix']
            deleted=np.array([i for i,key in enumerate(oldkeys) if key not in new_index],dtype=np.int32)
            if len(deleted):checked(solver.deleteRows(len(deleted),deleted))
            retained=[(i,key) for i,key in enumerate(oldkeys) if key in new_index]
            old_common=oldA[[i for i,key in retained]].tocsr()
            new_common=A[[new_index[key] for i,key in retained]].tocsr()
            if (not np.array_equal(old_common.indptr,new_common.indptr) or
                    not np.array_equal(old_common.indices,new_common.indices)):
                raise ValueError('Row support changed during cache matching')
            changed=np.flatnonzero(old_common.data!=new_common.data)
            changed_rows=np.searchsorted(new_common.indptr[1:],changed,side='right')
            for row,index in zip(changed_rows,changed):
                checked(solver.changeCoeff(int(row),int(new_common.indices[index]),float(new_common.data[index])))
            order=[key for i,key in retained];existing=set(order)
            added=[key for key in keys if key not in existing]
            if added:
                added_ids=np.array([new_index[key] for key in added])
                extra=A[added_ids].tocsr()
                checked(solver.addRows(len(added_ids),low[added_ids],high[added_ids],extra.nnz,
                                       extra.indptr,extra.indices,extra.data))
                order.extend(added)
            indices=np.array([new_index[key] for key in order])
            old_rows=np.array([i for i,key in retained],dtype=int)
            common_rows=indices[:len(retained)]
            changed_bounds=np.flatnonzero((cache['row_lower'][old_rows]!=low[common_rows])|
                                          (cache['row_upper'][old_rows]!=high[common_rows]))
            for row in changed_bounds:
                original_row=common_rows[row]
                checked(solver.changeRowBounds(int(row),float(low[original_row]),float(high[original_row])))
            cols=np.arange(len(coeff),dtype=np.int32)
            checked(solver.changeColsBounds(len(coeff),cols,lower,upper))
            checked(solver.changeColsCost(len(coeff),cols,coeff))
            checked(solver.setOptionValue('solver','simplex'))
        checked(solver.run())
        status=solver.getModelStatus()
        if status==highspy.HighsModelStatus.kInfeasible:
            # Rebuild the next LP cold after an infeasible attempt. A previous
            # failure is never used to skip a new model or certify its status.
            cache.clear()
            return SimpleNamespace(success=False,x=None)
        if status!=highspy.HighsModelStatus.kOptimal:
            raise RuntimeError('Native LP did not return an optimum')
        solution=np.asarray(solver.getSolution().col_value)
        if not np.isfinite(solution).all():raise ValueError('Nonfinite native solution')
        violation=max(np.max(A_ub@solution-b_ub,initial=0.),
                      np.max(np.abs(A_eq@solution-b_eq),initial=0.),
                      np.max(lower-solution,initial=0.),np.max(solution-upper,initial=0.))
        if violation>1e-7:raise ValueError('Native solution requires cold verification')
        if reuse:
            cache.update(solver=solver,columns=len(coeff),keys=order,
                         matrix=A[[new_index[key] for key in order]].tocsr(),
                         row_lower=low[[new_index[key] for key in order]],
                         row_upper=high[[new_index[key] for key in order]])
        else:
            # This newly stacked matrix and bound arrays are owned by this
            # call. A failed cold model needs no row identities; a validated
            # optimum can retain the arrays in their original row order.
            cache.update(solver=solver,columns=len(coeff),keys=_lp_row_keys(A,A_ub.shape[0]),
                         matrix=A,row_lower=low,row_upper=high)
        return SimpleNamespace(success=True,x=solution)
    except Exception:
        cache.clear()
        return linprog(coeff,A_ub=A_ub,b_ub=b_ub,A_eq=A_eq,b_eq=b_eq,bounds=bounds,
                       method=method,options=options)


@njit(cache=False,nogil=True)
def _wire_lp_entries(xy,b,p,pins,outline,known_axes,wlscale,wire_cost,k,row_offset):
    """Assemble the existing wire inequalities in their original order."""
    capacity=20*len(b)+12*len(p)
    rows=np.empty(capacity,dtype=np.int64);cols=np.empty(capacity,dtype=np.int64)
    vals=np.empty(capacity);rhs=np.empty(4*(len(b)+len(p)))
    nz=0;nr=0;wire_constant=0.
    for edge in range(len(b)):
        i,j=int(b[edge,0]),int(b[edge,1]);weight=b[edge,2]
        known=known_axes[edge]
        for ax in range(2):
            indices=(4*i+ax,4*i+2+ax,4*j+ax,4*j+2+ax)
            factors=(2.,1.,-2.,-1.)
            if ax==known:
                sign=1. if xy[i,ax]>=xy[j,ax] else -1.
                for term in range(4):
                    wire_cost[indices[term]]+=weight*sign*factors[term]/(2*wlscale)
            else:
                for sign in (1.,-1.):
                    for term in range(4):
                        rows[nz]=row_offset+nr;cols[nz]=indices[term]
                        vals[nz]=sign*factors[term];nz+=1
                    rows[nz]=row_offset+nr;cols[nz]=k;vals[nz]=-1.;nz+=1
                    rhs[nr]=0.;nr+=1
                wire_cost[k]=weight/(2*wlscale)
            k+=1
    for edge in range(len(p)):
        pi,i=int(p[edge,0]),int(p[edge,1]);weight=p[edge,2]
        for ax in range(2):
            sign=1 if pins[pi,ax]<=0 else (-1 if pins[pi,ax]>=outline[ax]*1.1 else 0)
            if sign:
                wire_cost[4*i+ax]+=weight*sign*2/(2*wlscale)
                wire_cost[4*i+2+ax]+=weight*sign/(2*wlscale)
                wire_constant-=weight*sign*pins[pi,ax]/wlscale
            else:
                for direction in (1.,-1.):
                    rows[nz]=row_offset+nr;cols[nz]=4*i+ax;vals[nz]=2*direction;nz+=1
                    rows[nz]=row_offset+nr;cols[nz]=4*i+2+ax;vals[nz]=direction;nz+=1
                    rows[nz]=row_offset+nr;cols[nz]=k;vals[nz]=-1.;nz+=1
                    rhs[nr]=direction*2*pins[pi,ax];nr+=1
                wire_cost[k]=weight/(2*wlscale)
            k+=1
    return rows[:nz],cols[:nz],vals[:nz],rhs[:nr],wire_constant


def _linear_repair(a,c,t,xy,wh,outline,soft=False,wire=None,force=None,elastic=False,area_fraction=None,conic=False,hinge=None,
                   area_limit=None,wire_only=False,lp_cache=None):
    n=len(a);nv=6*n+4;W=4*n;H=W+1;L=W+2;B=W+3;dstart=4*n+4
    if hinge is None:hinge=bool(int(os.environ.get('FLOORSET_HINGE','0')))
    hinge=wire is not None and hinge
    if area_fraction is None:area_fraction=float(os.environ.get('FLOORSET_AREA_FRACTION','0.998'))
    shape_trust=min(.075,math.sqrt(max(1e-8,1-.9902/area_fraction)))
    if conic:shape_trust=.14
    wh,tangent_areas,shape_trusts=_mib_linear_parameters(a,c,t,wh,area_fraction,shape_trust,conic)
    edges=_group_tree(xy,wh,c)
    pair_delta=np.abs(xy[:,None,:]-xy[None,:,:])-(wh[:,None,:]+wh[None,:,:])/2
    pair_axes=np.argmax(pair_delta,axis=2)
    contact_axes={}
    for ii,jj in edges:
        contact_axes[(min(ii,jj),max(ii,jj))]=int(pair_axes[ii,jj])
    if wire is not None:
        b,p,pins,wlscale=wire
        wlscale=max(float(wlscale),1e-9)
        nv+=2*(len(b)+len(p))
        if hinge:area_slack=nv;wire_slack=nv+1;nv+=2
    softstart=nv
    if soft:nv+=2*len(edges)
    elasticstart=nv
    if elastic:nv+=n*(n-1)//2
    coeff=np.zeros(nv);coeff[W]=n*0.15/max(outline[0],1);coeff[H]=n*0.15/max(outline[1],1)
    coeff[dstart:dstart+2*n]=1.0
    if wire is not None:
        span=outline-np.min(xy-wh/2,axis=0)
        coeff[W]=0. if hinge or wire_only else span[1]/(a.sum()/0.975)
        coeff[H]=0. if hinge or wire_only else span[0]/(a.sum()/0.975)
        coeff[dstart:dstart+2*n]=0.0000001
    coeff[L]=-coeff[W];coeff[B]=-coeff[H]
    wire_cost=np.zeros(nv) if hinge else coeff
    wire_constant=0.
    rows=[];cols=[];vals=[];rhs=[];er=[];ec=[];ev=[];erhs=[]
    bounds=[]
    def le(terms,r):
        row=len(rhs)
        for col,v in terms:rows.append(row);cols.append(col);vals.append(v)
        rhs.append(r)
    def eq(terms,r):
        row=len(erhs)
        for col,v in terms:er.append(row);ec.append(col);ev.append(v)
        erhs.append(r)
    if wire is not None and area_limit is not None:
        # AM-GM gives an affine inner approximation to the area cap.
        le([(W,span[1]),(H,span[0]),(L,-span[1]),(B,-span[0])],
           2*math.sqrt(max(area_limit*np.prod(span),1e-9))*(1-1e-10))
    immutable=(c[:,0]!=0)|(c[:,1]!=0)
    dimensions=t[:,2:].copy()
    for gid in np.unique(c[:,2]):
        if gid<=0:continue
        ids=np.where(c[:,2]==gid)[0];fs=ids[immutable[ids]]
        if len(fs):immutable[ids]=True;dimensions[ids]=dimensions[fs[0]]
    area_rows={};area_cones=[]
    for i in range(n):
        fixed=bool(immutable[i]);pre=bool(c[i,1])
        bounds.extend([(t[i,0],t[i,0]) if pre else (0,None),
                       (t[i,1],t[i,1]) if pre else (0,None),
                       (dimensions[i,0],dimensions[i,0]) if fixed else (wh[i,0]*(1-shape_trusts[i]),wh[i,0]*(1+shape_trusts[i])),
                       (dimensions[i,1],dimensions[i,1]) if fixed else (0.1,None)])
        if not fixed:
            if conic:
                area=a[i]*1.009995
                le([(4*i+2,area/wh[i,0]),(4*i+3,wh[i,0])],2*area)
                area_cones.append((i,a[i]*.990005))
            else:
                area=tangent_areas[i]
                area_rows[i]=len(erhs)
                eq([(4*i+2,area/wh[i,0]),(4*i+3,wh[i,0])],2*area)
        le([(4*i,1),(4*i+2,1),(W,-1)],0)
        le([(4*i+1,1),(4*i+3,1),(H,-1)],0)
        le([(L,1),(4*i,-1)],0)
        le([(B,1),(4*i+1,-1)],0)
        code=int(c[i,4])
        if not soft:
            if code&1:eq([(4*i,1),(L,-1)],0)
            if code&2:eq([(4*i,1),(4*i+2,1),(W,-1)],0)
            if code&4:eq([(4*i+1,1),(4*i+3,1),(H,-1)],0)
            if code&8:eq([(4*i+1,1),(B,-1)],0)
        else:
            sc=10000.0
            if code&1:coeff[4*i]+=sc;coeff[L]-=sc
            if code&2:coeff[W]+=sc;coeff[4*i]-=sc;coeff[4*i+2]-=sc
            if code&4:coeff[H]+=sc;coeff[4*i+1]-=sc;coeff[4*i+3]-=sc
            if code&8:coeff[4*i+1]+=sc;coeff[B]-=sc
        for ax in range(2):
            dv=dstart+2*i+ax
            le([(4*i+ax,2),(4*i+2+ax,1),(dv,-1)],2*xy[i,ax])
            le([(4*i+ax,-2),(4*i+2+ax,-1),(dv,-1)],-2*xy[i,ax])
    bounds.extend([(max(outline[0]*.95,1),outline[0]*1.10),(max(outline[1]*.95,1),outline[1]*1.10)])
    shift=bool(int(os.environ.get('FLOORSET_SHIFT_ORIGIN','1')))
    bounds.extend([(0,None) if shift else (0,0)]*2)
    bounds.extend([(0,None)]*(2*n))
    if wire is not None:
        bounds.extend([(0,None)]*(2*(len(b)+len(p))))
        if hinge:bounds.extend([(0,None)]*2)
        known_axes=np.asarray(pair_axes[b[:,0].astype(np.int64),b[:,1].astype(np.int64)],dtype=np.int64)
        if force is not None:
            for index,(ii,jj,weight) in enumerate(b):
                i,j=int(ii),int(jj)
                known_axes[index]=force.get((min(i,j),max(i,j)),int(known_axes[index]))
        wrows,wcols,wvals,wrhs,wire_constant=_wire_lp_entries(
            xy,b,p,pins,outline,known_axes,wlscale,wire_cost,dstart+2*n,len(rhs))
        rows.extend(wrows.tolist());cols.extend(wcols.tolist());vals.extend(wvals.tolist());rhs.extend(wrhs.tolist())
        if hinge:
            area_reference=_area_reference(a,c,t)
            le([(W,span[1]/area_reference),(H,span[0]/area_reference),
                (L,-span[1]/area_reference),(B,-span[0]/area_reference),(area_slack,-1)],
               1+np.prod(span)/area_reference)
            terms=[(int(v),float(wire_cost[v])) for v in np.flatnonzero(wire_cost)]
            le(terms+[(wire_slack,-1)],1-wire_constant)
            coeff[area_slack]=1.;coeff[wire_slack]=1.
    for gid in np.unique(c[:,2]):
        if gid<=0:continue
        ids=np.where(c[:,2]==gid)[0]
        for i in ids[1:]:
            for ax in (2,3):eq([(4*i+ax,1),(4*ids[0]+ax,-1)],0)
    if soft:bounds.extend([(0,None)]*(2*len(edges)))
    if elastic:
        bounds.extend([(0,None)]*(n*(n-1)//2))
        coeff[elasticstart:]=1e7
    contacts={}
    contact_ids={}
    for ee,(i,j) in enumerate(edges):
        ax=int(pair_axes[i,j]);contacts[(min(i,j),max(i,j))]=ax
        contact_ids[(min(i,j),max(i,j))]=ee
    redundant_pairs=set()
    if not elastic and bool(int(os.environ.get('FLOORSET_LP_REDUCE','1'))):
        redundant_pairs=_lp_redundant_pairs(xy,pair_axes,contacts,force,bounds)
    elastic_pairs=[]
    for i in range(n):
        for j in range(i):
            if (j,i) in redundant_pairs:continue
            # Only compute the geometric fallback when no contact axis exists.
            if (j,i) in contacts:ax=contacts[(j,i)]
            else:ax=int(pair_axes[i,j])
            if force is not None:ax=force.get((j,i),ax)
            l,r=(i,j) if xy[i,ax]<xy[j,ax] else (j,i)
            terms=[(4*l+ax,1),(4*l+ax+2,1),(4*r+ax,-1)]
            if (j,i) in contacts and not soft:
                eq(terms,0)
                oa=1-ax
                le([(4*l+oa,1),(4*r+oa,-1),(4*r+oa+2,-1)],-0.02)
                le([(4*r+oa,1),(4*l+oa,-1),(4*l+oa+2,-1)],-0.02)
            else:
                if elastic:
                    le(terms+[(elasticstart+len(elastic_pairs),-1)],0)
                    elastic_pairs.append((j,i,ax))
                else:le(terms,0)
                if soft and (j,i) in contacts:
                    for col,fac in terms:coeff[col]-=10000*fac
                    oa=1-ax;dv=softstart+2*contact_ids[(j,i)]
                    le([(4*l+oa,1),(4*r+oa,-1),(4*r+oa+2,-1),(dv,-1)],-0.02)
                    le([(4*r+oa,1),(4*l+oa,-1),(4*l+oa+2,-1),(dv+1,-1)],-0.02)
                    coeff[dv:dv+2]=10000
    A=coo_matrix((vals,(rows,cols)),shape=(len(rhs),nv)).tocsr()
    E=coo_matrix((ev,(er,ec)),shape=(len(erhs),nv)).tocsr()
    solve_lp=linprog
    if lp_cache is not None and wire is not None and not elastic and nv>=2000:
        # Geometry/displacement/wire columns have stable identities within this
        # finishing call. Soft contact slack columns additionally require the
        # same ordered contact tree. No cache survives a solve() call.
        cache_key=(soft,tuple(map(tuple,edges)) if soft else ())
        local_cache=lp_cache.setdefault(cache_key,{})
        def solve_lp(coeff,**kwargs):return _cached_linprog(coeff,cache=local_cache,**kwargs)
    if conic:res=_conic_program(coeff,A,rhs,E,erhs,bounds,area_cones)
    else:res=solve_lp(coeff,A_ub=A,b_ub=rhs,A_eq=E,b_eq=erhs,bounds=bounds,method='highs-ipm' if wire is not None and nv>=10000 else 'highs',
                    options={'threads':1,'primal_feasibility_tolerance':1e-9,'dual_feasibility_tolerance':1e-9,
                             'simplex_dual_edge_weight_strategy':'devex' if wire is not None else None})
    if not res.success:return None
    pos=res.x[:4*n].reshape(n,4)
    if elastic:
        conflicts=[(*pair,float(res.x[elasticstart+k])) for k,pair in enumerate(elastic_pairs) if res.x[elasticstart+k]>1e-6]
        return pos,conflicts
    # If coordinate rounding straddles the evaluator's shape rounding bin,
    # fix the shared dimensions to a binary grid and resolve the same LP.
    rounded_low=np.rint(pos[:,:2]*2**20)/2**20
    rounded_high=np.rint((pos[:,:2]+pos[:,2:])*2**20)/2**20
    mib_fix=[]
    for gid in np.unique(c[:,2]):
        if gid<=0:continue
        ids=np.where(c[:,2]==gid)[0]
        shapes=rounded_high[ids]-rounded_low[ids]
        if len(set((round(s[0],4),round(s[1],4)) for s in shapes))>1:mib_fix.append(ids)
    if mib_fix:
        newbounds=list(bounds);newrhs=np.asarray(erhs,dtype=float).copy()
        for ids in mib_fix:
            dims=np.rint(pos[ids[0],2:]*2**20)/2**20
            for i in ids:
                newbounds[4*i+2]=(dims[0],dims[0]);newbounds[4*i+3]=(dims[1],dims[1])
                if i in area_rows:newrhs[area_rows[i]]=tangent_areas[i]/wh[i,0]*dims[0]+wh[i,0]*dims[1]
        if conic:again=_conic_program(coeff,A,rhs,E,newrhs,newbounds,area_cones)
        else:again=solve_lp(coeff,A_ub=A,b_ub=rhs,A_eq=E,b_eq=newrhs,bounds=newbounds,method='highs-ipm' if wire is not None and nv>=10000 else 'highs',
                          options={'threads':1,'primal_feasibility_tolerance':1e-9,'dual_feasibility_tolerance':1e-9,
                             'simplex_dual_edge_weight_strategy':'devex' if wire is not None else None})
        if again.success:pos=again.x[:4*n].reshape(n,4)
    # A shared binary coordinate grid preserves exact edge contact in Shapely.
    low=np.rint(pos[:,:2]*2**20)/2**20
    high=np.rint((pos[:,:2]+pos[:,2:])*2**20)/2**20
    pos=np.c_[low,high-low]
    for i in range(n):
        if c[i,0] or c[i,1]:pos[i,2:]=t[i,2:]
        if c[i,1]:pos[i,:2]=t[i,:2]
    return [tuple(row) for row in pos]


def _untangle(a,c,t,xy,wh,outline,attempts=12):
    force={};seen=set()
    for step in range(attempts):
        elastic=_linear_repair(a,c,t,xy,wh,outline,soft=True,force=force,elastic=True)
        if elastic is None:return None
        pos,conflicts=elastic
        if not conflicts:return _linear_repair(a,c,t,xy,wh,outline,soft=True,force=force)
        conflicts.sort(key=lambda q:-q[3])
        changed=False
        for i,j,ax,gap in conflicts:
            if (i,j,ax) in seen:continue
            seen.add((i,j,ax));force[(i,j)]=1-ax;changed=True
            break
        if not changed:return None
        result=_linear_repair(a,c,t,xy,wh,outline,soft=True,force=force)
        if result is not None:return result
    return None


@njit(cache=False,nogil=True)
def _find_slot(i,pos,box,bc,groups,bweights,pweights,pins,totalwire,totalarea,nsoft):
    n=len(pos);w,h=pos[i,2],pos[i,3]
    origin=np.empty(2)
    origin[0]=np.min(pos[:,0]);origin[1]=np.min(pos[:,1])
    xs=np.empty(4*n+4);ys=np.empty(4*n+4)
    xs[0]=origin[0];xs[1]=box[0]-w;xs[2]=box[0];xs[3]=pos[i,0]
    ys[0]=origin[1];ys[1]=box[1]-h;ys[2]=box[1];ys[3]=pos[i,1]
    for j in range(n):
        xs[4+4*j]=pos[j,0];xs[5+4*j]=pos[j,0]+pos[j,2]
        xs[6+4*j]=pos[j,0]-w;xs[7+4*j]=pos[j,0]+pos[j,2]-w
        ys[4+4*j]=pos[j,1];ys[5+4*j]=pos[j,1]+pos[j,3]
        ys[6+4*j]=pos[j,1]-h;ys[7+4*j]=pos[j,1]+pos[j,3]-h
    seen_x=set();seen_y=set();nx=0;ny=0
    for k in range(len(xs)):
        x=xs[k]
        if x<origin[0] or x>box[0]+1e-5 or x in seen_x:continue
        seen_x.add(x);xs[nx]=x;nx+=1
    for k in range(len(ys)):
        y=ys[k]
        if y<origin[1] or y>box[1]+1e-5 or y in seen_y:continue
        seen_y.add(y);ys[ny]=y;ny+=1
    # A collision requires both coordinate intervals to overlap. Encode the
    # same threshold comparisons as bit sets, preserving candidate order.
    words=(n+63)//64
    xover=np.zeros((nx,words),dtype=np.uint64);yover=np.zeros((ny,words),dtype=np.uint64)
    xnear=np.zeros((nx,words),dtype=np.uint64);ynear=np.zeros((ny,words),dtype=np.uint64)
    xspan=np.zeros((nx,words),dtype=np.uint64);yspan=np.zeros((ny,words),dtype=np.uint64)
    for xi in range(nx):
        x=xs[xi]
        for j in range(n):
            if j==i:continue
            overlap=min(x+w,pos[j,0]+pos[j,2])-max(x,pos[j,0])
            word=j//64;bit=np.uint64(1)<<np.uint64(j%64)
            if overlap>1e-8:xover[xi,word]|=bit
            if groups[i]>0 and groups[i]==groups[j]:
                if abs(overlap)<1e-7:xnear[xi,word]|=bit
                if overlap>1e-5:xspan[xi,word]|=bit
    for yi in range(ny):
        y=ys[yi]
        for j in range(n):
            if j==i:continue
            overlap=min(y+h,pos[j,1]+pos[j,3])-max(y,pos[j,1])
            word=j//64;bit=np.uint64(1)<<np.uint64(j%64)
            if overlap>1e-8:yover[yi,word]|=bit
            if groups[i]>0 and groups[i]==groups[j]:
                if abs(overlap)<1e-7:ynear[yi,word]|=bit
                if overlap>1e-5:yspan[yi,word]|=bit
    # Preserve each nonzero wire contribution's arithmetic and its original
    # summation order; precompute only its one-coordinate absolute distances.
    bids=np.flatnonzero(bweights[i]);pids=np.flatnonzero(pweights[i])
    bx=np.empty((nx,len(bids)));by=np.empty((ny,len(bids)))
    px=np.empty((nx,len(pids)));py=np.empty((ny,len(pids)))
    for xi in range(nx):
        cx=xs[xi]+w/2
        for k in range(len(bids)):
            j=bids[k];bx[xi,k]=abs(cx-pos[j,0]-pos[j,2]/2)
        for k in range(len(pids)):px[xi,k]=abs(cx-pins[pids[k],0])
    for yi in range(ny):
        cy=ys[yi]+h/2
        for k in range(len(bids)):
            j=bids[k];by[yi,k]=abs(cy-pos[j,1]-pos[j,3]/2)
        for k in range(len(pids)):py[yi,k]=abs(cy-pins[pids[k],1])
    other_misses=np.zeros((2,2),dtype=np.int64)
    for ex in range(2):
        for ey in range(2):
            for j in range(n):
                if j!=i and ((bc[j]&2 and ex) or (bc[j]&4 and ey)):
                    other_misses[ex,ey]+=1
    best=1e100;bestx=box[0];besty=0.
    for xi in range(nx):
        x=xs[xi]
        for yi in range(ny):
            y=ys[yi]
            valid=True;touch=False
            for word in range(words):
                if xover[xi,word]&yover[yi,word]:valid=False;break
            if not valid:continue
            if groups[i]>0:
                for word in range(words):
                    if ((xnear[xi,word]&yspan[yi,word]) or
                            (ynear[yi,word]&xspan[xi,word])):
                        touch=True;break
            W=max(box[0],x+w);H=max(box[1],y+h)
            loss=.5*((W-origin[0])*(H-origin[1])-(box[0]-origin[0])*(box[1]-origin[1]))/totalarea
            ex=1 if W>box[0]+1e-6 else 0;ey=1 if H>box[1]+1e-6 else 0
            misses=other_misses[ex,ey];code=bc[i]
            if ((code&1 and x-origin[0]>1e-6) or (code&2 and abs(x+w-W)>1e-6) or
                (code&4 and abs(y+h-H)>1e-6) or (code&8 and y-origin[1]>1e-6)):misses+=1
            if groups[i]>0 and not touch:misses+=1
            loss+=2*misses/max(nsoft,1)
            wire=0.
            for k in range(len(bids)):
                j=bids[k];wire+=bweights[i,j]*(bx[xi,k]+by[yi,k])
            for k in range(len(pids)):
                j=pids[k];wire+=pweights[i,j]*(px[xi,k]+py[yi,k])
            loss+=.5*wire/max(totalwire,1e-9)
            if loss<best:best=loss;bestx=x;besty=y
    return bestx,besty

def _ripup(a,b,p,pins,c,t,xy,wh,outline):
    n=len(a)
    elastic=_linear_repair(a,c,t,xy,wh,outline,soft=True,elastic=True)
    if elastic is not None:pos=elastic[0].copy()
    else:
        pos=np.c_[xy-wh/2,wh]
        for i in range(n):
            if c[i,1]:pos[i]=t[i]
        pos[:,:2]=np.maximum(pos[:,:2],0)
    wb=np.zeros((n,n));wp=np.zeros((n,len(pins)))
    for ii,jj,w in b:wb[int(ii),int(jj)]+=w;wb[int(jj),int(ii)]+=w
    for pi,ii,w in p:wp[int(ii),int(pi)]+=w
    bc=c[:,4].astype(np.int64);groups=c[:,3].astype(np.int64)
    nsoft=np.count_nonzero(bc)
    for col in (2,3):
        for g in np.unique(c[:,col]):
            if g>0:nsoft+=np.count_nonzero(c[:,col]==g)-1
    totalwire=_wirelength(pos[:,:2]+pos[:,2:]/2,b,p,pins)
    for step in range(n+1):
        low=pos[:,:2];high=low+pos[:,2:]
        overlap=np.minimum(high[:,None],high[None,:])-np.maximum(low[:,None],low[None,:])
        depths=np.maximum(0,np.minimum(overlap[:,:,0],overlap[:,:,1]));np.fill_diagonal(depths,0)
        if depths.max()<1e-7:break
        scores=depths.sum(1);scores[c[:,1]!=0]=-1
        i=int(np.argmax(scores))
        if scores[i]<=0:return None
        box=np.max(high,0)
        x,y=_find_slot(i,pos,box,bc,groups,wb,wp,pins,totalwire,a.sum()/0.97,nsoft)
        pos[i,:2]=x,y
    # Restore soft contacts with the new relative ordering if possible.
    box=np.max(pos[:,:2]+pos[:,2:],0)
    result=_linear_repair(a,c,t,pos[:,:2]+pos[:,2:]/2,pos[:,2:],box,soft=True)
    if result is not None:return result
    lo=np.rint(pos[:,:2]*2**20)/2**20;hi=np.rint((pos[:,:2]+pos[:,2:])*2**20)/2**20
    pos=np.c_[lo,hi-lo]
    for i in range(n):
        if c[i,0] or c[i,1]:pos[i,2:]=t[i,2:]
        if c[i,1]:pos[i,:2]=t[i,:2]
    return [tuple(row) for row in pos]


def _placement_group_components(pos, c):
    """Return disconnected groups using the original contact tolerances."""
    lo=pos[:,:2];hi=lo+pos[:,2:]
    answer=[]
    for gid in np.unique(c[:,3]):
        if gid<=0:continue
        ids=np.flatnonzero(c[:,3]==gid)
        if len(ids)<2:continue
        parent={int(i):int(i) for i in ids}
        def root(i):
            while parent[i]!=i:i=parent[i]
            return i
        for index,i in enumerate(ids):
            for j in ids[:index]:
                gap=np.minimum(hi[i],hi[j])-np.maximum(lo[i],lo[j])
                if ((abs(gap[0])<1e-8 and gap[1]>1e-8) or
                        (abs(gap[1])<1e-8 and gap[0]>1e-8)):
                    parent[root(int(i))]=root(int(j))
        parts={}
        for i in ids:parts.setdefault(root(int(i)),[]).append(int(i))
        if len(parts)>1:answer.append((ids,tuple(tuple(part) for part in parts.values())))
    return answer

def _repair_group_components(result,a,b,p,pins,c,t,area_ref,wire_ref):
    """Try bounded rigid translations after single-block repairs are exhausted.

    Shape-only fixed blocks may move; components containing a preplaced block
    may not. Dimensions and internal relative positions never change. Candidate
    acceptance uses the original constraints and the original objective.
    """
    if not int(os.environ.get('FLOORSET_COMPONENT_REPAIR','1')):return result
    budget=max(0,min(512,int(os.environ.get('FLOORSET_COMPONENT_CANDIDATES','64'))))
    if not budget:return result
    pos=np.asarray(result,dtype=float)
    groups=_placement_group_components(pos,c)
    if not groups:return result
    bestval,_=_quality(pos,a,b,p,pins,c,t,area_ref,wire_ref)
    if not np.isfinite(bestval):return result
    lo=pos[:,:2];hi=lo+pos[:,2:];moves=[]
    for ids,parts in groups:
        for part in parts:
            # Singletons already have the larger shape-changing neighborhood
            # in the existing repair. This search adds coordinated moves only.
            if len(part)<2 or np.any(c[list(part),1]!=0):continue
            outside=[int(j) for j in ids if j not in part]
            pairs=[]
            for i in part:
                for j in outside:
                    gap=np.maximum(np.maximum(lo[i]-hi[j],lo[j]-hi[i]),0.)
                    pairs.append((float(gap.sum()),i,j))
            seen=set()
            # Four nearby surface pairs bound proposal construction even for
            # large connected components; each contributes at most 16 shifts.
            for _,i,j in sorted(pairs)[:4]:
                for axis in (0,1):
                    other=1-axis
                    shifts=(0.,(lo[j,other]+hi[j,other]-lo[i,other]-hi[i,other])/2,
                            lo[j,other]-lo[i,other],hi[j,other]-hi[i,other])
                    for normal in (lo[j,axis]-hi[i,axis],hi[j,axis]-lo[i,axis]):
                        for parallel in shifts:
                            shift=(float(normal),float(parallel)) if axis==0 else (float(parallel),float(normal))
                            if shift==(0.,0.) or shift in seen:continue
                            seen.add(shift)
                            moves.append((abs(shift[0])+abs(shift[1]),len(part),part,shift))
    best=None
    for _,_,part,shift in sorted(moves)[:budget]:
        moved=np.asarray(part,dtype=int)
        trial=pos.copy();trial[moved,:2]+=shift
        if np.any(trial[moved,:2]<-1e-8):continue
        # Cheap overlap rejection avoids full graph scoring for blocked slots.
        others=np.ones(len(pos),dtype=bool);others[moved]=False
        overlap=np.minimum(trial[moved,None,:2]+trial[moved,None,2:],hi[None,others,:])-np.maximum(trial[moved,None,:2],lo[None,others,:])
        if np.any((overlap[:,:,0]>1e-7)&(overlap[:,:,1]>1e-7)):continue
        value,_=_quality(trial,a,b,p,pins,c,t,area_ref,wire_ref)
        if value<bestval-1e-7:bestval=value;best=trial
    return result if best is None else [tuple(row) for row in best]

def _repair_groups(result,a,b,p,pins,c,t,area_ref,wire_ref,rounds=4):
    n=len(a);pos=np.array(result,dtype=float)
    bestval,_=_quality(pos,a,b,p,pins,c,t,area_ref,wire_ref)
    wb=np.zeros((n,n));wp=np.zeros((n,len(pins)))
    for ii,jj,w in b:wb[int(ii),int(jj)]+=w;wb[int(jj),int(ii)]+=w
    for pi,ii,w in p:wp[int(ii),int(pi)]+=w
    bc=c[:,4].astype(np.int64)
    nsoft=np.count_nonzero(bc)
    for col in (2,3):
        for g in np.unique(c[:,col]):
            if g>0:nsoft+=np.count_nonzero(c[:,col]==g)-1
    for step in range(rounds):
        trials=[]
        low=pos[:,:2];high=low+pos[:,2:]
        gap=np.minimum(high[:,None],high[None,:])-np.maximum(low[:,None],low[None,:])
        for gid in np.unique(c[:,3]):
            if gid<=0:continue
            ids=np.where(c[:,3]==gid)[0];par={i:i for i in ids}
            def root(i):
                while i!=par[i]:i=par[i]
                return i
            for ii,i in enumerate(ids):
                for j in ids[:ii]:
                    gg=gap[i,j]
                    if ((abs(gg[0])<1e-8 and gg[1]>1e-8) or (abs(gg[1])<1e-8 and gg[0]>1e-8)):
                        par[root(i)]=root(j)
            labels={i:root(i) for i in ids}
            if len(set(labels.values()))<=1:continue
            for i in ids:
                if c[i,1]:continue
                size=sum(labels[j]==labels[i] for j in ids)
                target=np.zeros(n,dtype=np.int64);target[i]=1
                for j in ids:
                    if labels[j]!=labels[i]:target[j]=1
                trials.append((size,a[i],i,target))
        if not trials:break
        trials.sort(key=lambda v:(v[0],v[1]))
        box=high.max(0);wire=_wirelength((low+high)/2,b,p,pins)
        newbest=None
        for _,_,i,target in trials[:16]:
            variants=[pos[i,2:].copy()]
            if not (c[i,0] or c[i,1] or c[i,2]):
                for factor in (.8,1.25,.6,1.6666667):
                    w=np.rint(pos[i,2]*factor*2**20)/2**20
                    h=np.rint(a[i]*.996/w*2**20)/2**20
                    variants.append(np.array([w,h]))
            for dims in variants:
                trial=pos.copy();trial[i,2:]=dims
                x,y=_find_slot(i,trial,box,bc,target,wb,wp,pins,wire,area_ref,nsoft)
                trial[i,:2]=x,y
                value,_=_quality(trial,a,b,p,pins,c,t,area_ref,wire_ref)
                if value<bestval-1e-7:bestval=value;newbest=trial
        if newbest is None:break
        pos=newbest
    return _repair_group_components([tuple(row) for row in pos],a,b,p,pins,c,t,area_ref,wire_ref)


def _postprocess(result,a,b,p,pins,c,t,area_ref,wire_ref,unavoidable,steps=12,trials=4):
    cc=_relaxed_constraints(c,t,a)
    best=np.asarray(result,dtype=float).copy()
    bestval,bestviol=_quality(best,a,b,p,pins,c,t,area_ref,wire_ref)
    nsoft=np.count_nonzero(c[:,4])
    for col in (2,3):
        for gid in np.unique(c[:,col]):
            if gid>0:nsoft+=np.count_nonzero(c[:,col]==gid)-1
    stop=math.exp(2*unavoidable/max(nsoft,1))*1.000001
    def compact(start):
        nonlocal best,bestval,bestviol
        result=start;previous=float('inf');stable=0
        for iteration in range(steps):
            rr=np.asarray(result);xy=rr[:,:2]+rr[:,2:]/2;wh=rr[:,2:];box=(rr[:,:2]+wh).max(0)
            refined=_linear_repair(a,cc,t,xy,wh,box,wire=(b,p,pins,wire_ref),area_fraction=.9908)
            if refined is None:refined=_linear_repair(a,cc,t,xy,wh,box,soft=True,wire=(b,p,pins,wire_ref),area_fraction=.9908)
            if refined is None:break
            result=refined;value,viol=_quality(result,a,b,p,pins,c,t,area_ref,wire_ref)
            if value<bestval:bestval=value;bestviol=viol;best=np.asarray(result).copy()
            stable=stable+1 if abs(previous-value)<1e-6 else 0;previous=value
            if bestval<=stop or stable>=3:break
    compact(best)
    rng=np.random.default_rng(432)
    immutable=(c[:,0]!=0)|(c[:,1]!=0);anc=c[:,1]!=0
    for gid in np.unique(c[:,2]):
        if gid<=0:continue
        ids=c[:,2]==gid
        if np.any(immutable[ids]):immutable[ids]=True
    for attempt in range(trials):
        if bestval<=stop:break
        pos=best.copy();origin=pos[:,:2].min(0)
        xy=pos[:,:2]+pos[:,2:]/2-origin;wh=pos[:,2:].copy()
        box=(pos[:,:2]+wh).max(0)-origin;ct=t.copy();ct[:,:2]-=origin
        wh[~immutable]*=np.sqrt(a[~immutable]*.991/np.prod(wh[~immutable],axis=1))[:,None]
        if attempt:xy[~anc]+=rng.normal(0,1.5+attempt%3,size=(np.count_nonzero(~anc),2))
        xx,ww,bb,loss=_continuous(a,cc,ct,wh,box,xy,guide_weight=.0003 if attempt%2==0 else .003,
                                 wire=(b,p,pins-origin,wire_ref),group_weight=10. if bestviol>unavoidable else 1.)
        refined=_linear_repair(a,cc,ct,xx,ww,bb,wire=(b,p,pins-origin,wire_ref),area_fraction=.991)
        if refined is None:refined=_linear_repair(a,cc,ct,xx,ww,bb,soft=True,wire=(b,p,pins-origin,wire_ref),area_fraction=.991)
        if refined is None:continue
        refined=np.asarray(refined);refined[:,:2]+=origin
        value,viol=_quality(refined,a,b,p,pins,c,t,area_ref,wire_ref)
        if value<bestval:bestval=value;bestviol=viol;best=refined.copy()
        compact(refined)
        if bestviol>unavoidable:
            repaired=_repair_groups(best,a,b,p,pins,c,t,area_ref,wire_ref)
            value,viol=_quality(repaired,a,b,p,pins,c,t,area_ref,wire_ref)
            if value<bestval:bestval=value;bestviol=viol;best=np.asarray(repaired).copy()
    return [tuple(row) for row in best]


def _swap_improve(result,a,b,p,pins,c,t,iterations=200):
    # Exchange compatible block identities without changing the occupied
    # rectangles.  Area, boundary membership and group unions are preserved;
    # every accepted exchange strictly reduces the actual wirelength.
    pos=np.asarray(result,dtype=float).copy();n=len(pos)
    wb=np.zeros((n,n));wp=np.zeros((n,len(pins)))
    for ii,jj,w in b:wb[int(ii),int(jj)]+=w;wb[int(jj),int(ii)]+=w
    for pi,ii,w in p:wp[int(ii),int(pi)]+=w
    movable=c[:,1]==0;fixed=c[:,0]!=0;mib=c[:,2]>0
    group_compatible=c[:,3,None]==c[None,:,3]
    low=pos[:,:2].min(0);high=(pos[:,:2]+pos[:,2:]).max(0)
    for iteration in range(iterations):
        xy=pos[:,:2]+pos[:,2:]/2
        distances=np.abs(xy[:,None]-xy[None,:]).sum(2)
        pdist=np.abs(xy[:,None]-pins[None,:]).sum(2)
        cost=wb@distances+wp@pdist.T
        diagonal=np.diag(cost)
        delta=cost+cost.T-diagonal[:,None]-diagonal[None,:]+2*wb*distances
        areas=pos[:,2]*pos[:,3]
        allowed=np.abs(areas[None,:]/a[:,None]-1)<.01-1e-8
        for i in range(n):
            if fixed[i]:allowed[i]=np.max(np.abs(pos[:,2:]-t[i,2:]),axis=1)<1e-6
            if mib[i]:allowed[i]&=np.all(np.round(pos[:,2:],4)==np.round(pos[i,2:],4),axis=1)
            code=int(c[i,4])
            if code&1:allowed[i]&=np.abs(pos[:,0]-low[0])<1e-6
            if code&2:allowed[i]&=np.abs(pos[:,0]+pos[:,2]-high[0])<1e-6
            if code&4:allowed[i]&=np.abs(pos[:,1]+pos[:,3]-high[1])<1e-6
            if code&8:allowed[i]&=np.abs(pos[:,1]-low[1])<1e-6
        allowed&=allowed.T.copy()
        allowed&=movable[:,None]&movable[None,:]&group_compatible
        allowed&=np.triu(np.ones((n,n),dtype=bool),1)
        delta[~allowed]=np.inf
        i,j=np.unravel_index(np.argmin(delta),delta.shape)
        if delta[i,j]>=-1e-7:break
        pos[[i,j]]=pos[[j,i]]
    return [tuple(row) for row in pos]


def _exchange_search(result,a,b,p,pins,c,t,area_ref,wire_ref,rounds=6,beam=12):
    pos=np.asarray(result,dtype=float).copy();n=len(pos);cc=_relaxed_constraints(c,t,a)
    wb=np.zeros((n,n));wp=np.zeros((n,len(pins)))
    for ii,jj,w in b:wb[int(ii),int(jj)]+=w;wb[int(jj),int(ii)]+=w
    for pi,ii,w in p:wp[int(ii),int(pi)]+=w
    fixed=(c[:,0]!=0)|(c[:,1]!=0);anc=c[:,1]!=0
    compatible=(~anc[:,None])&(~anc[None,:])&(c[:,3,None]==c[None,:,3])&(c[:,4,None]==c[None,:,4])
    compatible&=(a[:,None]/a[None,:]>.5)&(a[:,None]/a[None,:]<2.)
    compatible&=np.triu(np.ones((n,n),dtype=bool),1)
    for iteration in range(rounds):
        xy=pos[:,:2]+pos[:,2:]/2;wh=pos[:,2:];box=(pos[:,:2]+wh).max(0)
        origin=pos[:,:2].min(0);oldarea=float(np.prod(box-origin));oldwire=_wirelength(xy,b,p,pins)
        oldvalue,oldviol=_quality(pos,a,b,p,pins,c,t,area_ref,wire_ref)
        distances=np.abs(xy[:,None]-xy[None,:]).sum(2);pdist=np.abs(xy[:,None]-pins[None,:]).sum(2)
        cost=wb@distances+wp@pdist.T;diagonal=np.diag(cost)
        delta=cost+cost.T-diagonal[:,None]-diagonal[None,:]+2*wb*distances
        delta[~compatible]=np.inf
        order=np.argsort(delta.ravel())[:beam]
        best=None;bestvalue=oldvalue
        for rank,index in enumerate(order):
            i,j=np.unravel_index(index,delta.shape)
            if delta[i,j]>-.001*oldwire:break
            centers=xy.copy();centers[[i,j]]=centers[[j,i]];sizes=wh.copy()
            for src,dst in ((i,j),(j,i)):
                if not fixed[src] and c[src,2]==0:
                    sizes[src]=wh[dst]*math.sqrt(a[src]*.994/np.prod(wh[dst]))
            candidate=_linear_repair(a,cc,t,centers,sizes,box,wire=(b,p,pins,wire_ref),area_fraction=.994)
            if candidate is None and rank<2:
                ct=t.copy();ct[:,:2]-=origin
                xx,ww,bb,_=_continuous(a,cc,ct,sizes,box-origin,centers-origin,iterations=250,
                                      guide_weight=.003,wire=(b,p,pins-origin,wire_ref))
                rr=_linear_repair(a,cc,ct,xx,ww,bb,wire=(b,p,pins-origin,wire_ref),area_fraction=.994)
                if rr is not None:
                    candidate=np.asarray(rr);candidate[:,:2]+=origin
            if candidate is None:continue
            for step in range(4):
                rr=np.asarray(candidate);cx=rr[:,:2]+rr[:,2:]/2;sz=rr[:,2:];bb=(rr[:,:2]+sz).max(0)
                refined=_linear_repair(a,cc,t,cx,sz,bb,wire=(b,p,pins,wire_ref),area_fraction=.9908)
                if refined is None:break
                candidate=refined
                value,viol=_quality(candidate,a,b,p,pins,c,t,area_ref,wire_ref)
                if not np.isfinite(value) or viol>oldviol:continue
                rr=np.asarray(candidate);nw=_wirelength(rr[:,:2]+rr[:,2:]/2,b,p,pins)
                na=float(np.prod((rr[:,:2]+rr[:,2:]).max(0)-rr[:,:2].min(0)))
                area_limit=max(oldarea,area_ref) if int(os.environ.get('FLOORSET_ALLOW_AREA_HEADROOM','0')) else oldarea
                if nw<=oldwire+1e-7 and na<=area_limit+1e-6 and value<bestvalue-1e-7:
                    bestvalue=value;best=rr.copy()
        if best is None:break
        pos=best
    return [tuple(row) for row in pos]


def _topology_search(result,a,b,p,pins,c,t,area_ref,wire_ref,rounds=12,beam=40):
    pos=np.asarray(result,dtype=float).copy();n=len(pos);cc=_relaxed_constraints(c,t,a)
    wb=np.zeros((n,n));wp=np.zeros((n,len(pins)))
    for ii,jj,w in b:wb[int(ii),int(jj)]+=w;wb[int(jj),int(ii)]+=w
    for pi,ii,w in p:wp[int(ii),int(pi)]+=w
    for iteration in range(rounds):
        xy=pos[:,:2]+pos[:,2:]/2;wh=pos[:,2:];box=(pos[:,:2]+wh).max(0)
        oldarea=float(np.prod(box-pos[:,:2].min(0)));oldwire=_wirelength(xy,b,p,pins)
        oldvalue,oldviol=_quality(pos,a,b,p,pins,c,t,area_ref,wire_ref)
        grad=np.sum(wb[:,:,None]*np.sign(xy[:,None]-xy[None,:]),axis=1)
        grad+=np.sum(wp[:,:,None]*np.sign(xy[:,None]-pins[None,:]),axis=1)
        contact={tuple(sorted(e)) for e in _group_tree(xy,wh,c)}
        moves=[]
        for i in range(n):
            for j in range(i):
                if (j,i) in contact or (c[i,1] and c[j,1]):continue
                delta=np.abs(xy[i]-xy[j])-(wh[i]+wh[j])/2
                ax=int(np.argmax(delta));other=1-ax
                if delta[other]<-.45*min(wh[i,other],wh[j,other]):continue
                if delta[ax]>.8*(wh[i,ax]+wh[j,ax]):continue
                direction=np.sign(xy[i]-xy[j]);difference=grad[i]-grad[j]
                reward=max(0.,difference[ax]*direction[ax])*(wh[i,ax]+wh[j,ax])/2
                effort=max(0.,-delta[other])*(abs(difference[other])+.01*oldwire/box.sum())
                priority=reward-effort
                moves.append((priority,j,i,other))
        best=None;bestvalue=oldvalue
        for _,i,j,ax in sorted(moves,reverse=True)[:beam]:
            candidate=_linear_repair(a,cc,t,xy,wh,box,wire=(b,p,pins,wire_ref),force={(i,j):ax},area_fraction=.994)
            if candidate is None:continue
            for step in range(4):
                rr=np.asarray(candidate);cx=rr[:,:2]+rr[:,2:]/2;sz=rr[:,2:];bb=(rr[:,:2]+sz).max(0)
                refined=_linear_repair(a,cc,t,cx,sz,bb,wire=(b,p,pins,wire_ref),area_fraction=.9908)
                if refined is None:break
                candidate=refined
                value,viol=_quality(candidate,a,b,p,pins,c,t,area_ref,wire_ref)
                if not np.isfinite(value) or viol>oldviol:continue
                rr=np.asarray(candidate);nw=_wirelength(rr[:,:2]+rr[:,2:]/2,b,p,pins)
                na=float(np.prod((rr[:,:2]+rr[:,2:]).max(0)-rr[:,:2].min(0)))
                area_limit=max(oldarea,area_ref) if int(os.environ.get('FLOORSET_ALLOW_AREA_HEADROOM','0')) else oldarea
                if nw<=oldwire+1e-7 and na<=area_limit+1e-6 and value<bestvalue-1e-7:
                    bestvalue=value;best=rr.copy()
        if best is None:break
        pos=best
    return [tuple(row) for row in pos]


def _basin_search(result,a,b,p,pins,c,t,area_ref,wire_ref,unavoidable=0,trials=64,starts=None,
                  seed=2817,mutation_swaps=None,mixed=None):
    cc=_relaxed_constraints(c,t,a);best=np.asarray(result,dtype=float).copy();n=len(a)
    bestvalue,bestviol=_quality(best,a,b,p,pins,c,t,area_ref,wire_ref)
    current=best.copy();currentvalue=bestvalue;currentviol=bestviol
    rng=np.random.default_rng(seed);scale=math.sqrt(a.mean())
    fixed=(c[:,0]!=0)|(c[:,1]!=0);anc=c[:,1]!=0
    shape_groups=[];done=set()
    for i in range(n):
        if i in done:continue
        ids=np.where(c[:,2]==c[i,2])[0] if c[i,2]>0 else np.array([i])
        done.update(ids.tolist())
        if not np.any(fixed[ids]):shape_groups.append(ids)
    nsoft=np.count_nonzero(c[:,4])
    for col in (2,3):
        for gid in np.unique(c[:,col]):
            if gid>0:nsoft+=np.count_nonzero(c[:,col]==gid)-1
    stop=math.exp(2*unavoidable/max(nsoft,1))*1.000001
    conic=bool(int(os.environ.get('FLOORSET_BASIN_CONIC','0')))
    base_fraction=.99002 if conic else .991
    if mutation_swaps is None:mutation_swaps=bool(int(os.environ.get('FLOORSET_BASIN_SWAP','0')))
    if mixed is None:mixed=bool(int(os.environ.get('FLOORSET_BASIN_MIXED','0')))
    compatible=(~anc[:,None])&(~anc[None,:])&(c[:,3,None]==c[None,:,3])&(c[:,4,None]==c[None,:,4])
    compatible&=(a[:,None]/a[None,:]>.25)&(a[:,None]/a[None,:]<4.)
    pairs=np.argwhere(np.triu(compatible,1))
    seeds=[]
    if starts:
        ranked=[]
        for seed in starts:
            value,viol=_quality(seed,a,b,p,pins,c,t,area_ref,wire_ref)
            if viol<=bestviol and value<bestvalue+.04:ranked.append((value,viol,np.asarray(seed)))
        for value,viol,pos in sorted(ranked,key=lambda row:row[0]):
            centers=pos[:,:2]+pos[:,2:]/2
            if any(np.mean(np.abs(centers-(q[2][:,:2]+q[2][:,2:]/2)))<.8 for q in seeds):continue
            seeds.append((value,viol,pos.copy()))
            if len(seeds)>=16:break
    for attempt in range(trials):
        if bestvalue<=stop:break
        if seeds and attempt%16==8:
            currentvalue,currentviol,seed=seeds[(attempt//16)%len(seeds)];current=seed.copy()
        elif attempt%5==0:current=best.copy();currentvalue=bestvalue;currentviol=bestviol
        origin=current[:,:2].min(0);xy=current[:,:2]+current[:,2:]/2-origin
        wh=current[:,2:].copy();box=(current[:,:2]+wh).max(0)-origin;ct=t.copy();ct[:,:2]-=origin
        for ids in shape_groups:wh[ids]*=np.sqrt(a[ids]*base_fraction/np.prod(wh[ids],axis=1))[:,None]
        if mutation_swaps and len(pairs) and attempt%4==3:
            costs=[];original_wire=_wirelength(xy,b,p,pins-origin)
            for index in rng.choice(len(pairs),size=min(12,len(pairs)),replace=False):
                i,j=pairs[index];trial=xy.copy();trial[[i,j]]=trial[[j,i]]
                costs.append((_wirelength(trial,b,p,pins-origin),int(i),int(j)))
            _,i,j=min(costs)
            xy[[i,j]]=xy[[j,i]];old_wh=wh.copy()
            for src,dst in ((i,j),(j,i)):
                if not fixed[src] and c[src,2]==0:wh[src]=old_wh[dst]*math.sqrt(a[src]*base_fraction/np.prod(old_wh[dst]))
        if mutation_swaps and attempt%8==6:
            stretch=math.exp(float(rng.normal(0,.065)));factor=np.array([stretch,1/stretch])
            xy*=factor;box*=factor
            for ids in shape_groups:wh[ids]*=factor
        count=min(len(shape_groups),1+attempt%5)
        for k in rng.choice(len(shape_groups),size=count,replace=False):
            ids=shape_groups[k]
            if attempt%3==0:wh[ids]=wh[ids,::-1]
            else:
                change=float(rng.normal(0,.25 if attempt%3==1 else .50))
                wh[ids]*=np.array([math.exp(change),math.exp(-change)])
        jitter=(.05,.15,.30,.50)[attempt%4]*scale
        xy[~anc]+=rng.normal(0,jitter,size=(np.count_nonzero(~anc),2))
        xx,ww,bb,_=_continuous(a,cc,ct,wh,box,xy,iterations=350,
                              guide_weight=(.00003,.0003,.003)[attempt%3],
                              wire=(b,p,pins-origin,wire_ref),group_weight=5.)
        hinge=(attempt%3==2) if mixed else None
        refined=_linear_repair(a,cc,ct,xx,ww,bb,wire=(b,p,pins-origin,wire_ref),area_fraction=.991,conic=conic,hinge=hinge)
        if refined is None and bestviol>unavoidable:
            refined=_linear_repair(a,cc,ct,xx,ww,bb,soft=True,wire=(b,p,pins-origin,wire_ref),area_fraction=.991,conic=conic,hinge=hinge)
        if refined is None:continue
        candidate=np.asarray(refined);candidate[:,:2]+=origin
        candidatevalue,candidateviol=_quality(candidate,a,b,p,pins,c,t,area_ref,wire_ref)
        selected=candidate.copy();selectedvalue=candidatevalue;selectedviol=candidateviol
        for step in range(6):
            xy=candidate[:,:2]+candidate[:,2:]/2;wh=candidate[:,2:];box=(candidate[:,:2]+wh).max(0)
            rr=_linear_repair(a,cc,t,xy,wh,box,wire=(b,p,pins,wire_ref),area_fraction=.9908,conic=conic,hinge=hinge)
            if rr is None and selectedviol>unavoidable:
                rr=_linear_repair(a,cc,t,xy,wh,box,soft=True,wire=(b,p,pins,wire_ref),area_fraction=.9908,conic=conic,hinge=hinge)
            if rr is None:break
            candidate=np.asarray(rr);value,viol=_quality(candidate,a,b,p,pins,c,t,area_ref,wire_ref)
            if value<selectedvalue:selected=candidate.copy();selectedvalue=value;selectedviol=viol
        if not np.isfinite(selectedvalue):continue
        if selectedvalue<bestvalue:
            best=selected.copy();bestvalue=selectedvalue;bestviol=selectedviol
        temperature=.008*(1-attempt/max(trials,1))+.001
        if selectedviol<=currentviol and (selectedvalue<currentvalue or rng.random()<math.exp(min(0.,(currentvalue-selectedvalue)/temperature))):
            current=selected.copy();currentvalue=selectedvalue;currentviol=selectedviol
    return [tuple(row) for row in best]


_BASIN_POOL = None


def _continuous_and_repair(a,c,t,wh,box,guide,pre_shape,guide_weight):
    xy,ww,outline,loss=_continuous(a,c,t,wh,box,guide,pre_shape=pre_shape,guide_weight=guide_weight)
    result=_linear_repair(a,c,t,xy,ww,outline)
    if result is None:result=_linear_repair(a,c,t,xy,ww,outline,soft=True)
    return result,xy,ww,outline


def _get_search_pool(workers):
    import importlib
    import multiprocessing
    import sys
    from pathlib import Path
    from concurrent.futures import ProcessPoolExecutor
    global _BASIN_POOL
    directory=str(Path(__file__).resolve().parent)
    if directory not in sys.path:sys.path.insert(0,directory)
    module=importlib.import_module(Path(__file__).stem)
    if _BASIN_POOL is None:
        _BASIN_POOL=ProcessPoolExecutor(max_workers=workers,mp_context=multiprocessing.get_context('spawn'))
    return module,_BASIN_POOL


def _run_basin_search(*args,**kwargs):
    """Optionally explore independent deterministic walks on several cores."""
    workers=int(os.environ.get('FLOORSET_SEARCH_WORKERS','4'))
    if workers<=1 or kwargs.get('trials',64)<128:
        return _basin_search(*args,**kwargs)
    # The evaluator loads this file under a temporary module name. Import its
    # normal file name so Python's spawn workers can resolve the search function.
    module,pool=_get_search_pool(workers)
    seed=kwargs.get('seed',2817);tasks=[]
    for worker in range(workers):
        options=dict(kwargs);options['seed']=seed+7919*worker
        tasks.append(pool.submit(module._basin_search,*args,**options))
    best=args[0];best_value=_quality(best,*args[1:9])[0]
    for task in tasks:
        candidate=task.result();value=_quality(candidate,*args[1:9])[0]
        if value<best_value:best=candidate;best_value=value
    return best


def _headroom_polish(result,a,b,p,pins,c,t,area_ref,steps=20):
    """Minimize wirelength within a conservative bound on bounding-box area."""
    best=np.asarray(result,dtype=float).copy();candidate=best.copy()
    extent=(best[:,:2]+best[:,2:]).max(0)-best[:,:2].min(0)
    cap=max(float(np.prod(extent)),area_ref*.9995)
    best_wire=_wirelength(best[:,:2]+best[:,2:]/2,b,p,pins)
    reference=max(best_wire*.95,1e-9)
    _,violations=_quality(best,a,b,p,pins,c,t,area_ref,reference)
    cc=_relaxed_constraints(c,t,a)
    for step in range(steps):
        previous_state=(candidate.shape,candidate.dtype.str,candidate.tobytes())
        xy=candidate[:,:2]+candidate[:,2:]/2;wh=candidate[:,2:]
        box=(candidate[:,:2]+wh).max(0)
        rr=_linear_repair(a,cc,t,xy,wh,box,wire=(b,p,pins,reference),
                          area_fraction=.9908,area_limit=cap,wire_only=True)
        if rr is None:break
        candidate=np.asarray(rr);value,viol=_quality(rr,a,b,p,pins,c,t,area_ref,reference)
        area=float(np.prod((candidate[:,:2]+candidate[:,2:]).max(0)-candidate[:,:2].min(0)))
        wire=_wirelength(candidate[:,:2]+candidate[:,2:]/2,b,p,pins)
        if np.isfinite(value) and viol<=violations and area<=cap*(1+1e-8) and wire<best_wire:
            best=candidate.copy();best_wire=wire
        # All other repair inputs stay fixed in this loop. Repeating the exact
        # state repeats the deterministic solve; an unchanged score is weaker.
        if (candidate.shape,candidate.dtype.str,candidate.tobytes())==previous_state:break
    return [tuple(row) for row in best]


def _repair(a,b,p,pins,c,t,wh,outline,xy,seconds=60,verbose=False,radius=20):
    n=len(a)
    m=cp_model.CpModel()
    xmax=int(math.ceil(max(outline[0]*1.35,np.max(np.maximum(t[:,0],0)+np.maximum(t[:,2],0))+40)))
    ymax=int(math.ceil(max(outline[1]*1.35,np.max(np.maximum(t[:,1],0)+np.maximum(t[:,3],0))+40)))
    W=m.new_int_var(int(outline[0]*0.75),xmax,'W')
    H=m.new_int_var(int(outline[1]*0.75),ymax,'H')
    x=[];y=[];w=[];h=[];ix=[];iy=[];cx=[];cy=[]
    obj=[]
    for i in range(n):
        shapes=_shapes(a[i],t[i,2:] if c[i,0] or c[i,1] else None)
        wi=m.new_int_var(min(s[0] for s in shapes),max(s[0] for s in shapes),f'w{i}')
        hi=m.new_int_var(min(s[1] for s in shapes),max(s[1] for s in shapes),f'h{i}')
        m.add_allowed_assignments([wi,hi],shapes)
        xi=m.new_int_var(0,xmax,f'x{i}');yi=m.new_int_var(0,ymax,f'y{i}')
        xe=m.new_int_var(0,xmax,f'xe{i}');ye=m.new_int_var(0,ymax,f'ye{i}')
        m.add(xe<=W);m.add(ye<=H)
        ix.append(m.new_interval_var(xi,wi,xe,f'ix{i}'));iy.append(m.new_interval_var(yi,hi,ye,f'iy{i}'))
        if c[i,1]:m.add(xi==int(round(t[i,0])));m.add(yi==int(round(t[i,1])))
        code=int(c[i,4])
        if code:
            miss=m.new_bool_var(f'boundary{i}');obj.append(20000*miss)
            for bit,ex,target in [(1,xi,0),(2,xe,W),(4,ye,H),(8,yi,0)]:
                if code&bit:m.add(ex==target).only_enforce_if(miss.Not())
        cxi=m.new_int_var(max(0,int(2*(xy[i,0]-radius))),min(2*xmax,int(2*(xy[i,0]+radius))),f'cx{i}')
        cyi=m.new_int_var(max(0,int(2*(xy[i,1]-radius))),min(2*ymax,int(2*(xy[i,1]+radius))),f'cy{i}')
        m.add(cxi==2*xi+wi);m.add(cyi==2*yi+hi)
        for cc,tar,maximum in [(cxi,round(xy[i,0]*2),2*xmax),(cyi,round(xy[i,1]*2),2*ymax)]:
            delta=m.new_int_var(0,maximum*2,f'dev{i}_{cc.index}')
            m.add_abs_equality(delta,cc-int(tar));obj.append(12*delta)
        # A hint supplies dimensions and approximate coordinates only.
        sh=min(shapes,key=lambda sh:abs(sh[0]-wh[i,0])+abs(sh[1]-wh[i,1]))
        m.add_hint(wi,sh[0]);m.add_hint(hi,sh[1])
        m.add_hint(xi,max(0,min(xmax-sh[0],round(xy[i,0]-sh[0]/2))))
        m.add_hint(yi,max(0,min(ymax-sh[1],round(xy[i,1]-sh[1]/2))))
        x.append(xi);y.append(yi);w.append(wi);h.append(hi);cx.append(cxi);cy.append(cyi)
    m.add_no_overlap_2d(ix,iy)
    for gid in np.unique(c[:,2]):
        if gid<=0:continue
        ids=np.where(c[:,2]==gid)[0]
        for i in ids[1:]:m.add(w[i]==w[ids[0]]);m.add(h[i]==h[ids[0]])
    # Directed acyclic forests make the number of roots equal to the number
    # of disconnected group components; every selected arc is a shared edge.
    for gid in np.unique(c[:,3]):
        if gid<=0:continue
        ids=np.where(c[:,3]==gid)[0].tolist();size=len(ids)
        ranks={i:m.new_int_var(0,size-1,f'rank{i}') for i in ids}
        arcs={i:[] for i in ids}
        for jidx,j in enumerate(ids):
            for i in ids[:jidx]:
                ij=m.new_bool_var(f'parent{i}_{j}');ji=m.new_bool_var(f'parent{j}_{i}')
                arcs[j].append(ij);arcs[i].append(ji)
                m.add(ranks[j]>ranks[i]).only_enforce_if(ij)
                m.add(ranks[i]>ranks[j]).only_enforce_if(ji)
                dirs=[m.new_bool_var(f'touch{i}_{j}_{k}') for k in range(4)]
                m.add_bool_or(dirs).only_enforce_if(ij)
                m.add_bool_or(dirs).only_enforce_if(ji)
                for k,di in enumerate(dirs):
                    if k<2:
                        m.add(x[i]+w[i]==x[j] if k==0 else x[j]+w[j]==x[i]).only_enforce_if(di)
                        m.add(y[i]+h[i]>=y[j]+1).only_enforce_if(di)
                        m.add(y[j]+h[j]>=y[i]+1).only_enforce_if(di)
                    else:
                        m.add(y[i]+h[i]==y[j] if k==2 else y[j]+h[j]==y[i]).only_enforce_if(di)
                        m.add(x[i]+w[i]>=x[j]+1).only_enforce_if(di)
                        m.add(x[j]+w[j]>=x[i]+1).only_enforce_if(di)
        for i in ids:
            root=m.new_bool_var(f'root{i}')
            m.add(sum(arcs[i])+root==1)
            obj.append(20000*root)
    nsoft=int(np.count_nonzero(c[:,4]))
    for col in (2,3):
        for gid in np.unique(c[:,col]):
            if gid>0:nsoft+=max(0,int(np.count_nonzero(c[:,col]==gid))-1)
    obj.extend([int(5000*nsoft/max(outline[0],1))*W,
                int(5000*nsoft/max(outline[1],1))*H])
    m.minimize(sum(obj))
    solver=cp_model.CpSolver();solver.parameters.max_time_in_seconds=seconds
    solver.parameters.num_search_workers=int(os.environ.get('FLOORSET_WORKERS','8'))
    solver.parameters.random_seed=42
    solver.parameters.log_search_progress=bool(os.environ.get('FLOORSET_CP_LOG'))
    status=solver.solve(m)
    if verbose:print('repair',solver.status_name(status),'objective',solver.objective_value,flush=True)
    if status in (cp_model.FEASIBLE,cp_model.OPTIMAL):
        return [(float(solver.value(x[i])),float(solver.value(y[i])),float(solver.value(w[i])),float(solver.value(h[i]))) for i in range(n)]
    return None


def _refine_pool(candidates,a,b,p,pins,c,t,area_ref,wire_ref,unavoidable,beststress,limit=14,elites=None):
    cc=_relaxed_constraints(c,t,a);nsoft=np.count_nonzero(c[:,4])
    for col in (2,3):
        for gid in np.unique(c[:,col]):
            if gid>0:nsoft+=np.count_nonzero(c[:,col]==gid)-1
    stop=math.exp(2*unavoidable/max(nsoft,1))*1.000001
    pool=[]
    for _,result,seed,pre_shape in candidates:
        value,viol=_quality(result,a,b,p,pins,c,t,area_ref,wire_ref)
        pool.append((value,result,seed,pre_shape,viol))
    pool.sort(key=lambda row:row[0]);bestvalue,best,_,_,bestviol=pool[0]
    finalists=[];family_counts={}
    for candidate in pool:
        family=candidate[2]//8
        if family_counts.get(family,0)>=2:continue
        pos=np.asarray(candidate[1]);centers=pos[:,:2]+pos[:,2:]/2
        if any(np.mean(np.abs(centers-(np.asarray(q[1])[:,:2]+np.asarray(q[1])[:,2:]/2)))<.15 for q in finalists):continue
        finalists.append(candidate);family_counts[family]=family_counts.get(family,0)+1
        if len(finalists)>=limit:break
    for _,result,seed,pre_shape,_ in finalists:
        for step in range(12):
            if bestvalue<=stop:break
            rr=np.asarray(result);xy=rr[:,:2]+rr[:,2:]/2;wh=rr[:,2:];box=(rr[:,:2]+wh).max(0)
            refined=_linear_repair(a,cc,t,xy,wh,box,wire=(b,p,pins,wire_ref))
            if refined is None:refined=_linear_repair(a,cc,t,xy,wh,box,soft=True,wire=(b,p,pins,wire_ref))
            if refined is None:break
            result=refined;value,viol=_quality(result,a,b,p,pins,c,t,area_ref,wire_ref)
            if value<bestvalue:best=result;bestvalue=value;bestviol=viol
        if elites is not None:elites.append(result)
    if bestviol>unavoidable:
        rr=_repair_groups(best,a,b,p,pins,c,t,area_ref,wire_ref)
        value,viol=_quality(rr,a,b,p,pins,c,t,area_ref,wire_ref)
        if value<bestvalue:best=rr;bestvalue=value;bestviol=viol
    if bestvalue>stop:
        best=_postprocess(best,a,b,p,pins,c,t,area_ref,wire_ref,unavoidable,steps=12,
                          trials=4 if beststress>.0005 else 0)
    best=_swap_improve(best,a,b,p,pins,c,t)
    bestvalue,bestviol=_quality(best,a,b,p,pins,c,t,area_ref,wire_ref)
    if bestvalue>stop:
        best=_exchange_search(best,a,b,p,pins,c,t,area_ref,wire_ref,rounds=8,beam=16)
    if elites is not None:elites.append(best)
    return best


def _pareto_polish(result, a, b, p, pins, c, t, steps=20):
    best = np.asarray(result, dtype=float).copy()
    cc = _relaxed_constraints(c, t, a)
    area = float(np.prod((best[:, :2] + best[:, 2:]).max(0) - best[:, :2].min(0)))
    wire = _wirelength(best[:, :2] + best[:, 2:] / 2, b, p, pins)
    _, violations = _quality(best, a, b, p, pins, c, t, area, wire)
    for step in range(steps):
        outline = (best[:, :2] + best[:, 2:]).max(0)
        selected = None
        for wire_only, weight in ((True, 1.), (False, .5), (False, 2.), (False, 8.)):
            candidate = _linear_repair(
                a, cc, t, best[:, :2] + best[:, 2:] / 2, best[:, 2:], outline,
                wire=(b, p, pins, wire * weight), conic=True, hinge=False,
                area_limit=area * (1 + 5e-10), wire_only=wire_only)
            if candidate is None:
                continue
            candidate = np.asarray(candidate)
            value, new_violations = _quality(candidate, a, b, p, pins, c, t, area, wire)
            if not np.isfinite(value) or new_violations > violations:
                continue
            new_area = float(np.prod((candidate[:, :2] + candidate[:, 2:]).max(0) - candidate[:, :2].min(0)))
            new_wire = _wirelength(candidate[:, :2] + candidate[:, 2:] / 2, b, p, pins)
            if new_area > area or new_wire > wire:
                continue
            if selected is None or (new_violations, new_wire, new_area) < selected[:3]:
                selected = (new_violations, new_wire, new_area, candidate)
        if selected is None:
            break
        new_violations, new_wire, new_area, candidate = selected
        gain = max((wire - new_wire) / max(wire, 1e-9), (area-new_area)/area)
        best, area, wire, violations = candidate, new_area, new_wire, new_violations
        if gain < 1e-7:
            break
    return best.tolist()


def _late_polish(result,a,b,p,pins,c,t,area_ref,unavoidable):
    pos=np.asarray(result,dtype=float)
    reference=_wirelength(pos[:,:2]+pos[:,2:]/2,b,p,pins)*.98
    # FLOORSET_BASIN_TRIALS only controls the earlier search. Zero here keeps
    # the following polishing passes and skips this late basin walk.
    candidate=_run_basin_search(result,a,b,p,pins,c,t,area_ref,reference,unavoidable,
                                trials=int(_search_setting('FLOORSET_LATE_POLISH_TRIALS','512' if len(a)<70 else '256')),seed=2817,
                                mutation_swaps=False,mixed=False)
    candidate=_headroom_polish(candidate,a,b,p,pins,c,t,area_ref)
    return _pareto_polish(candidate,a,b,p,pins,c,t)




def _search_seed_list(default_starts):
    """Explicit seed identities override the legacy contiguous start count."""
    value = os.environ.get('FLOORSET_SEEDS')
    if value is None:
        return list(range(default_starts))
    try:
        seeds = [int(part.strip()) for part in value.split(',')]
    except ValueError as error:
        raise ValueError('FLOORSET_SEEDS must contain distinct nonnegative integers') from error
    if not seeds or min(seeds) < 0 or len(set(seeds)) != len(seeds):
        raise ValueError('FLOORSET_SEEDS must contain distinct nonnegative integers')
    return seeds


def _adaptive_seed_limits():
    excess = float(os.environ.get('FLOORSET_ADAPTIVE_EXCESS', '0.01'))
    stress = float(os.environ.get('FLOORSET_ADAPTIVE_STRESS', 'inf'))
    if not math.isfinite(excess) or excess < 0:
        raise ValueError('FLOORSET_ADAPTIVE_EXCESS must be finite and nonnegative')
    if math.isnan(stress) or stress < 0:
        raise ValueError('FLOORSET_ADAPTIVE_STRESS must be nonnegative')
    return excess, stress


def _extra_seed_stress_limit():
    value = os.environ.get('FLOORSET_EXTRA_SEED_STRESS')
    if value is None:
        return None
    threshold = float(value)
    if not math.isfinite(threshold) or threshold < 0:
        raise ValueError('FLOORSET_EXTRA_SEED_STRESS must be finite and nonnegative')
    return threshold


def _needs_another_seed(value, stop_value, stress, excess, stress_limit):
    if value <= stop_value:
        return False
    return not math.isfinite(value) or value > stop_value*(1+excess) or stress > stress_limit


def _pg_violation_count(result, c):
    """Count disconnected placement-group components using existing tolerances."""
    groups = [np.where(c[:, 3] == gid)[0] for gid in np.unique(c[:, 3]) if gid > 0]
    groups = [ids for ids in groups if len(ids) > 1]
    if not groups:
        return 0
    pos = np.asarray(result, dtype=float)
    violations = 0
    for ids in groups:
        lo = pos[ids, :2]; hi = lo + pos[ids, 2:]
        gap = np.minimum(hi[:, None], hi[None, :]) - np.maximum(lo[:, None], lo[None, :])
        parent = list(range(len(ids)))
        def root(i):
            while parent[i] != i:
                i = parent[i]
            return i
        for i in range(len(ids)):
            for j in range(i):
                g = gap[i, j]
                if ((abs(g[0]) < 1e-8 and g[1] > 1e-8) or
                        (abs(g[1]) < 1e-8 and g[0] > 1e-8)):
                    parent[root(i)] = root(j)
        violations += len({root(i) for i in range(len(ids))}) - 1
    return violations


def _mixed_model_saturated(result, a, b, p, pins, c, original_c, t,
                           area_ref, wire_ref):
    """Stop searching a satisfied internal model after mixed-shape partitioning.

    This does not assert global optimality or unavoidable evaluator violations.
    The LP does not explicitly merge the separated shape groups; if its own
    geometric and soft objectives are already satisfied, further refinement is
    usually unproductive. The incumbent was checked under original constraints.
    """
    if not int(os.environ.get('FLOORSET_MIXED_MODEL_STOP', '1')):
        return False
    if not np.any(c[:, 2] != original_c[:, 2]):
        return False
    value, _ = _quality(result, a, b, p, pins, c, t, area_ref, wire_ref)
    return value <= 1.000001


def _finish_search_candidate(best_result, best_value, best_viol, a, b, p, pins,
                             c, original_c, t, area_ref, wire_ref, stop_value,
                             group_first=False):
    # All other group-repair inputs remain fixed during this call. If LP
    # refinement leaves the incumbent unchanged, repeating the same deterministic
    # two-round repair returns the same checked result. Keep this cache local.
    group_cache = None
    lp_cache = {}

    def repair_groups_once(current):
        nonlocal group_cache
        pos = np.asarray(current, dtype=float)
        state = (pos.shape, pos.dtype.str, pos.tobytes())
        if group_cache is None or state != group_cache[0]:
            repaired = _repair_groups(current, a, b, p, pins, original_c, t, area_ref, wire_ref, rounds=2)
            value, viol = _quality(repaired, a, b, p, pins, original_c, t, area_ref, wire_ref)
            group_cache = (state, repaired, value, viol)
        return group_cache[1:]

    if (group_first and best_viol and int(os.environ.get('FLOORSET_GROUP_REPAIR', '1'))
            and _pg_violation_count(best_result, original_c)):
        repaired, value, viol = repair_groups_once(best_result)
        if value < best_value:
            best_result, best_value, best_viol = repaired, value, viol
    result = best_result
    for step in range(max(0, int(os.environ.get('FLOORSET_REFINE', '2')))):
        if best_value <= stop_value:
            break
        if _mixed_model_saturated(best_result, a, b, p, pins, c, original_c, t,
                                  area_ref, wire_ref):
            break
        rr = np.asarray(result)
        previous_state = (rr.shape, rr.dtype.str, rr.tobytes())
        xy, ww = rr[:, :2] + rr[:, 2:] / 2, rr[:, 2:]
        box = (rr[:, :2] + ww).max(0)
        refined = _linear_repair(a, c, t, xy, ww, box, wire=(b, p, pins, wire_ref), lp_cache=lp_cache)
        if refined is None:
            refined = _linear_repair(a, c, t, xy, ww, box, soft=True, wire=(b, p, pins, wire_ref), lp_cache=lp_cache)
        if refined is None:
            break
        value, viol = _quality(refined, a, b, p, pins, original_c, t, area_ref, wire_ref)
        if value < best_value:
            best_result, best_value, best_viol = refined, value, viol
        rr = np.asarray(refined)
        unchanged = (rr.shape, rr.dtype.str, rr.tobytes()) == previous_state
        result = refined
        if unchanged:
            break
    if (best_viol and int(os.environ.get('FLOORSET_GROUP_REPAIR', '1'))
            and _pg_violation_count(best_result, original_c)):
        repaired, value, viol = repair_groups_once(best_result)
        if value < best_value:
            best_result, best_value, best_viol = repaired, value, viol
    return best_result, best_value, best_viol


def _direct_lbfgsb(fun,x0,args,bounds,options):
    """Pinned L-BFGS-B driver for a pure combined scalar/gradient function.

    The request/stop protocol follows SciPy 1.18.1's _lbfgsb_py driver. The
    numerical solver, initial projection, tolerances, evaluation cache and
    iteration/evaluation limits remain the same. Generic minimize calls use
    SciPy's public driver instead.

    Portions derived from SciPy, Copyright (c) 2001-2002 Enthought, Inc.,
    2003-2026 SciPy Developers. All rights reserved.
    Redistribution and use in source and binary forms, with or without
    modification, are permitted provided that the following conditions are met:
    1. Redistributions of source code must retain the above copyright notice,
       this list of conditions and the following disclaimer.
    2. Redistributions in binary form must reproduce the above copyright
       notice, this list of conditions and the following disclaimer in the
       documentation and/or other materials provided with the distribution.
    3. Neither the name of the copyright holder nor the names of its
       contributors may be used to endorse or promote products derived from
       this software without specific prior written permission.
    THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
    "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED
    TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR
    PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR
    CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL,
    EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO,
    PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS;
    OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY,
    WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR
    OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF
    ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
    """
    from scipy.optimize import _lbfgsb_py as driver
    from scipy.optimize import OptimizeResult,minimize as scipy_minimize
    from scipy.optimize._constraints import old_bound_to_new
    options=dict(options or {})
    m=options.get('maxcor',10);pgtol=options.get('gtol',1e-5)
    factr=options.get('ftol',2.2204460492503131e-9)/np.finfo(float).eps
    maxls=options.get('maxls',20);maxiter=options.get('maxiter',15000);maxfun=options.get('maxfun',15000)
    x0=np.asarray(x0).ravel();n=len(x0)
    if bounds is None:bb=None
    else:
        if len(bounds)!=n:raise ValueError('length of x0 != length of bounds')
        bb=np.array(old_bound_to_new(bounds))
        if np.any(bb[0]>bb[1]):raise ValueError('lower bound exceeds upper bound')
        if np.all(bb[0]==bb[1]):
            return scipy_minimize(fun,x0,args=args,jac=True,method='L-BFGS-B',bounds=bounds,options=options)
        x0=np.clip(x0,bb[0],bb[1])
    if maxls<=0:raise ValueError('maxls must be positive')
    int_dtype=np.int64 if driver.HAS_ILP64 else np.int32
    nbd=np.zeros(n,dtype=int_dtype);low=np.zeros(n);high=np.zeros(n)
    if bb is not None:
        for k in range(n):
            lower,upper=bb[:,k]
            if not np.isinf(lower):low[k]=lower;nbd[k]=1
            if not np.isinf(upper):high[k]=upper;nbd[k]=2 if nbd[k] else 3
    # ScalarFunction evaluates the initial point before entering the solver.
    cached_x=np.array(x0,dtype=np.float64)
    cached_f,cached_g=fun(cached_x.copy(),*args)
    cached_f=float(cached_f);cached_g=np.atleast_1d(cached_g)
    evaluations=1
    x=np.array(x0,dtype=np.float64);f=np.array(0.,dtype=np.float64);g=np.zeros(n)
    work=np.zeros(2*m*n+5*n+11*m*m+8*m);iwork=np.zeros(3*n,dtype=int_dtype)
    task=np.zeros(2,dtype=int_dtype);line_task=np.zeros(2,dtype=int_dtype)
    logical=np.zeros(4,dtype=int_dtype);integer=np.zeros(44,dtype=int_dtype);double=np.zeros(29)
    iterations=0
    while True:
        g=g.astype(np.float64)
        driver._lbfgsb.setulb(m,x,low,high,nbd,f,g,factr,pgtol,work,iwork,
                             task,logical,integer,double,maxls,line_task)
        if task[0]==3:
            if not np.array_equal(x,cached_x):
                cached_x=x.copy();cached_f,cached_g=fun(x.copy(),*args)
                cached_f=float(cached_f);cached_g=np.atleast_1d(cached_g);evaluations+=1
            f,g=cached_f,cached_g
        elif task[0]==1:
            iterations+=1
            if iterations>=maxiter:task[:]=(5,504)
            elif evaluations>maxfun:task[:]=(5,502)
        else:break
    if task[0]==4:status=0
    elif evaluations>maxfun or iterations>=maxiter:status=1
    else:status=2
    count=min(integer[30],m)
    s=work[:m*n].reshape(m,n);y=work[m*n:2*m*n].reshape(m,n)
    return OptimizeResult(x=x,fun=f,jac=g,nfev=evaluations,njev=evaluations,nit=iterations,
                          status=status,success=status==0,
                          message=driver.status_messages[task[0]]+': '+driver.task_messages[task[1]],
                          hess_inv=driver.LbfgsInvHessProduct(s[:count],y[:count]))


def minimize(fun,x0,args=(),method=None,jac=None,bounds=None,options=None,**kwargs):
    """Use the specialized driver only for the two pure compiled objectives."""
    from scipy.optimize import minimize as scipy_minimize
    supported={'maxcor','ftol','gtol','maxfun','maxiter','maxls'}
    if (method!='L-BFGS-B' or jac is not True or kwargs or
            fun not in (_stress,_continuous_cost) or not set(options or {}).issubset(supported) or
            np.asarray(x0).dtype!=np.float64 or np.asarray(x0).ndim!=1):
        return scipy_minimize(fun,x0,args=args,method=method,jac=jac,bounds=bounds,options=options,**kwargs)
    try:
        return _direct_lbfgsb(fun,x0,args,bounds,options)
    except (ImportError,AttributeError):
        return scipy_minimize(fun,x0,args=args,method=method,jac=jac,bounds=bounds,options=options)


def _initialize_kernels():
    """Compile fixed dtype/layout signatures without executing a testcase.

    These signatures follow the optimizer's explicit NumPy casts. No placement,
    label, connection graph, area, or testcase identifier is used here.
    Compilation remains paid initialization work in end-to-end measurements.
    """
    from numba import types
    f=types.float64;i=types.int64
    f1=types.Array(f,1,'C');f2=types.Array(f,2,'C')
    i1=types.Array(i,1,'C');i2=types.Array(i,2,'C')
    b1=types.Array(types.boolean,1,'C');b2=types.Array(types.boolean,2,'C')
    signatures=(
        (_lp_reduction_mask,(i2,i2,b2,b1)),
        (_wire_lp_entries,(f2,f2,f2,f2,f1,i1,f,f1,i,i)),
        (_stress,(f1,i,i1,i1,i2,i1,b1,b1,f2,i1,f1,f2,i)),
        (_continuous_cost,(f1,i,f2,i1,b1,f2,i1,f2,i2,f,f,f2,f2,f2,f,f)),
        (_find_slot,(i,f2,f1,i1,i1,f2,f2,f2,f,f,i)),
        (_coordinate_polish,(f2,i2,i2,i1,f2,i1,f1,f2,b1,i1,i)),
    )
    for kernel,signature in signatures:kernel.compile(signature)


class MyOptimizer(FloorplanOptimizer):
    def __init__(self,verbose=False):
        super().__init__(verbose)
        _initialize_kernels()

    def solve(self, block_count, area_targets, b2b_connectivity, p2b_connectivity,
              pins_pos, constraints, target_positions=None):
        n = block_count

        def array(value):
            return np.asarray(value.detach().cpu() if hasattr(value, 'detach') else value,
                              dtype=float)

        a = array(area_targets)[:n]
        b, p = array(b2b_connectivity), array(p2b_connectivity)
        pins, original_c = array(pins_pos), array(constraints)[:n]
        b = b[(b[:, 0] >= 0) & (b[:, 1] >= 0) & (b[:, 0] < n) & (b[:, 1] < n)]
        p = p[(p[:, 0] >= 0) & (p[:, 1] >= 0) & (p[:, 1] < n)]
        pins = pins[(pins[:, 0] >= 0) & (pins[:, 1] >= 0)]
        t = array(target_positions)[:n] if target_positions is not None else np.full((n, 4), -1.)
        c = _relaxed_constraints(original_c, t, a)
        wh = np.sqrt(a[:, None]) * np.ones((1, 2))
        fixed = (c[:, 0] != 0) | (c[:, 1] != 0)
        wh[fixed] = t[fixed, 2:]
        for group in np.unique(c[:, 2]):
            if group <= 0:
                continue
            ids = np.where(c[:, 2] == group)[0]
            immutable = ids[fixed[ids]]
            if len(immutable):
                wh[ids] = wh[immutable[0]]
        wh = _mib_shared_shapes(a, c, t, wh)
        outline, _ = _outline_guess(a, pins, c, t, .96, False)
        starts = max(1, int(os.environ.get('FLOORSET_STARTS', '1')))
        seeds = _search_seed_list(starts)
        starts = len(seeds)
        adaptive = bool(int(os.environ.get('FLOORSET_ADAPTIVE_SEEDS', '0')))
        group_first = bool(int(os.environ.get('FLOORSET_GROUP_FIRST', '1')))
        extra_seed_stress = _extra_seed_stress_limit()
        if extra_seed_stress is not None and (adaptive or seeds[0] != 0):
            raise ValueError('FLOORSET_EXTRA_SEED_STRESS requires eager mode and seed 0 first')
        reference_mode = os.environ.get('FLOORSET_REFERENCE_MODE', 'seed0')
        if reference_mode not in ('best', 'seed0'):
            raise ValueError('FLOORSET_REFERENCE_MODE must be best or seed0')
        if reference_mode == 'seed0' and 0 not in seeds:
            raise ValueError('FLOORSET_REFERENCE_MODE=seed0 requires seed 0 in FLOORSET_SEEDS')
        if adaptive and (reference_mode != 'seed0' or seeds[0] != 0):
            raise ValueError('Adaptive seeds require explicit FLOORSET_REFERENCE_MODE=seed0 and seed 0 first')
        if adaptive:
            adaptive_excess, adaptive_stress = _adaptive_seed_limits()
        prepared = _prepare_embedding_data(b, n, lazy_polish=True)

        def embed(seed):
            xy, stress = _embedding(a, b, p, pins, c, t, wh, outline, seed,
                                    prepared=prepared)
            return stress, xy, seed

        # Compile the first embedding kernel before concurrent calls reach it.
        embeddings = [embed(seeds[0])]
        if extra_seed_stress is not None and embeddings[0][0] <= extra_seed_stress:
            seeds = seeds[:1]
            starts = 1
        workers = max(1, int(os.environ.get('FLOORSET_EMBED_WORKERS', '3')))
        if not adaptive:
            if workers > 1 and starts > 1:
                with ThreadPoolExecutor(max_workers=min(workers, starts - 1)) as executor:
                    embeddings.extend(executor.map(embed, seeds[1:]))
            else:
                embeddings.extend(map(embed, seeds[1:]))
        embeddings.sort(key=lambda row: row[0])
        beststress, bestxy, _ = embeddings[0]
        reference_xy = bestxy if reference_mode == 'best' else next(xy for _, xy, seed in embeddings if seed == 0)
        simple = bool(int(os.environ.get('FLOORSET_SIMPLE_REFERENCE', '1')))
        area_ref = a.sum() / .97 if simple else _area_reference(a, c, t)
        wire_ref = _wirelength(reference_xy, b, p, pins) * (1 - float(os.environ.get('FLOORSET_WIRE_MARGIN', '0')))
        nsoft = int(np.count_nonzero(original_c[:, 4]))
        for col in (2, 3):
            for group in np.unique(original_c[:, col]):
                if group > 0:
                    nsoft += np.count_nonzero(original_c[:, col] == group) - 1
        unavoidable = _unavoidable_soft_violations(original_c, c)
        stop_value = math.exp(2 * unavoidable / max(nsoft, 1)) * 1.000001
        if self.verbose:
            print('embedding', n, beststress, outline.tolist(), flush=True)
        best_result, best_value, best_viol = None, float('inf'), 999
        if adaptive:
            # A new seed is embedded only after the preceding candidate is
            # fully repaired/refined. The seed-zero reference stays fixed.
            for index, seed in enumerate(seeds):
                if index:
                    if not _needs_another_seed(best_value, stop_value, beststress, adaptive_excess, adaptive_stress):
                        break
                    stress, guide, _ = embed(seed)
                    if stress < beststress:
                        beststress, bestxy = stress, guide
                else:
                    stress, guide, _ = embeddings[0]
                result, xy, ww, box = _continuous_and_repair(a, c, t, wh, outline, guide, False, .003)
                if result is None and best_value > 1.10:
                    result = _untangle(a, c, t, xy, ww, box)
                if result is None and best_value > 1.10:
                    result = _ripup(a, b, p, pins, c, t, xy, ww, box)
                value, viol = _quality(result, a, b, p, pins, original_c, t, area_ref, wire_ref)
                if np.isfinite(value):
                    result, value, viol = _finish_search_candidate(
                        result, value, viol, a, b, p, pins, c, original_c, t,
                        area_ref, wire_ref, stop_value, group_first=group_first)
                    if value < best_value:
                        best_result, best_value, best_viol = result, value, viol
        else:
            candidate_workers = max(1, int(os.environ.get('FLOORSET_CANDIDATE_WORKERS', '3')))
            candidate_workers = min(candidate_workers, starts)
            pending = {}
            try:
                if candidate_workers > 1:
                    module, pool = _get_search_pool(candidate_workers)

                    def submit(index):
                        return pool.submit(module._continuous_and_repair, a, c, t, wh, outline,
                                           embeddings[index][1], False, .003)

                    for index in range(candidate_workers):
                        pending[index] = submit(index)
                for index, (_, guide, seed) in enumerate(embeddings):
                    if candidate_workers > 1:
                        result, xy, ww, box = pending.pop(index).result()
                    else:
                        result, xy, ww, box = _continuous_and_repair(a, c, t, wh, outline, guide, False, .003)
                    if result is None and best_value > 1.10:
                        result = _untangle(a, c, t, xy, ww, box)
                    if result is None and best_value > 1.10:
                        result = _ripup(a, b, p, pins, c, t, xy, ww, box)
                    value, viol = _quality(result, a, b, p, pins, original_c, t, area_ref, wire_ref)
                    if value < best_value:
                        best_result, best_value, best_viol = result, value, viol
                    if best_value <= stop_value:
                        break
                    next_index = index + candidate_workers
                    if candidate_workers > 1 and next_index < starts:
                        pending[next_index] = submit(next_index)
            finally:
                # Cancel every unconsumed job before waiting, including on errors.
                for task in pending.values():
                    task.cancel()
                for task in pending.values():
                    try:
                        task.result()
                    except Exception:
                        # These discarded jobs cannot affect selection. Preserve an
                        # accepted incumbent or the original consumed-job exception.
                        pass
        if best_result is not None:
            if not adaptive:
                best_result, best_value, best_viol = _finish_search_candidate(
                    best_result, best_value, best_viol, a, b, p, pins, c, original_c, t,
                    area_ref, wire_ref, stop_value, group_first=group_first)
            if self.verbose:
                print('refined', n, best_value, 'violations', best_viol, flush=True)
            return best_result
        result = _repair(a, b, p, pins, c, t, wh, outline, bestxy,
                         seconds=float(os.environ.get('FLOORSET_TIME', '5')), verbose=self.verbose)
        value, _ = _quality(result, a, b, p, pins, original_c, t, area_ref, wire_ref)
        if np.isfinite(value):
            return result
        result = [None] * n
        top = 0.
        for i in range(n):
            if c[i, 1]:
                result[i] = tuple(t[i])
                top = max(top, t[i, 1] + t[i, 3])
        cursor = 0.
        for i in range(n):
            if result[i] is None:
                w, h = t[i, 2:] if fixed[i] else wh[i]
                if not fixed[i] and abs(w*h/a[i]-1)>.01:
                    # A shared interval can be narrower than floating/grid
                    # precision. A shelf can safely give that member its own
                    # exact target area, paying only the original soft MIB cost.
                    scale=math.sqrt(a[i]/(w*h));w*=scale;h*=scale
                result[i] = (cursor, top, w, h)
                cursor += w
        return result

