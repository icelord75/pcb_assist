"""Resistive network in mm, A, V and ohms. Positive values denote voltage drops."""
import math
import numpy as np


def copper(temp):
    return 1.7241e-5*(1+.00393*(temp-20))


def barrel(drill,wall_um):
    thickness=wall_um/1000
    return math.pi*thickness*(drill+thickness)


def sparse_solve(ptr,indices,values,b):
    """Sorted, deduplicated CSC. Use SciPy or the SuiteSparse double/int ABI."""
    try:
        from scipy.sparse import csc_matrix
        from scipy.sparse.linalg import spsolve
    except ImportError:
        import ctypes as ct
        from ctypes.util import find_library
        path=find_library('umfpack')
        if not path:
            raise ValueError('Установите SciPy или libumfpack / Install scipy or libumfpack')
        lib=ct.CDLL(path)
        sym,num=ct.c_void_p(),ct.c_void_p()
        x=np.zeros_like(b)
        def call(name,*args):
            fn=getattr(lib,'umfpack_di_'+name)
            fn.restype=None if name.startswith('free') else ct.c_int
            status=fn(*(ct.c_void_p(a.ctypes.data) if isinstance(a,np.ndarray) else a for a in args))
            if status:
                raise ValueError(f'UMFPACK {name} · {status}')
        args=ptr,indices,values
        try:
            call('symbolic',len(b),len(b),*args,ct.byref(sym),None,None)
            call('numeric',*args,sym,ct.byref(num),None,None)
            call('solve',0,*args,x,b,num,None,None)
            return x
        finally:
            if num.value:
                call('free_numeric',ct.byref(num))
            if sym.value:
                call('free_symbolic',ct.byref(sym))
    mat=csc_matrix((values,indices,ptr),shape=(len(b),len(b)))
    return spsolve(mat,b,permc_spec='MMD_AT_PLUS_A')


def solve(a,b,r,source,loads):
    a,b=np.asarray(a,dtype=np.int32),np.asarray(b,dtype=np.int32)
    r=np.asarray(r,dtype=float)
    if not loads or not all(math.isfinite(i) and i>0 for i in loads.values()):
        raise ValueError('Нужны положительные токи / Positive loads required')
    if not len(r) or not np.all(np.isfinite(r)&(r>0)):
        raise ValueError('Нет проводящего пути / No conductive path')
    n=int(max(a.max(),b.max(),source,*loads))+1
    # Hook larger component roots to smaller roots, then compress paths.
    labels=np.arange(n,dtype=np.int32)
    while True:
        u,v=labels[a],labels[b]
        different=u!=v
        if not different.any():
            break
        u,v=u[different],v[different]
        np.minimum.at(labels,np.maximum(u,v),np.minimum(u,v))
        while not np.array_equal(labels,labels[labels]):
            labels=labels[labels]
    active=labels==labels[source]
    if not all(active[k] for k in loads):
        raise ValueError('Нет пути к нагрузке. Проверьте сетку и медь / Disconnected load. Check mesh and copper')
    ids=np.flatnonzero(active)
    ids=ids[ids!=source]
    drops=np.full(n,np.nan)
    drops[source]=0
    if len(ids):
        idx=np.full(n,-1,dtype=np.int32)
        idx[ids]=np.arange(len(ids))
        u,v=idx[a],idx[b]
        g=1/r
        diag=np.bincount(np.r_[a,b],weights=np.r_[g,g],minlength=n)[ids]
        m=len(ids)
        valid=(u>=0)&(v>=0)
        u,v=u[valid].astype(np.int64),v[valid].astype(np.int64)
        keys=np.r_[u*m+v,v*m+u,np.arange(m,dtype=np.int64)*(m+1)]
        values=np.r_[-g[valid],-g[valid],diag]
        order=np.argsort(keys)
        keys=keys[order]
        first=np.r_[0,np.flatnonzero(keys[1:]!=keys[:-1])+1]
        values=np.add.reduceat(values[order],first)
        cols,rows=np.divmod(keys[first],m)
        ptr=np.r_[0,np.cumsum(np.bincount(cols,minlength=m))].astype(np.int32)
        rhs=np.zeros(n)
        for k,i in loads.items():
            rhs[k]=i
        rhs=rhs[ids]
        if m<=256:
            mat=np.zeros((m,m))
            mat[rows,cols]=values
            drops[ids]=np.linalg.solve(mat,rhs)
        else:
            drops[ids]=sparse_solve(ptr,rows.astype(np.int32),values,rhs)
    currents=np.zeros(len(r))
    use=active[a]
    currents[use]=(drops[b[use]]-drops[a[use]])/r[use]
    delivered=sum(drops[k]*i for k,i in loads.items())
    loss=float(np.sum(currents**2*r))
    residual=np.bincount(b,weights=currents,minlength=n)-np.bincount(a,weights=currents,minlength=n)
    for k,i in loads.items():
        residual[k]-=i
        residual[source]+=i
    if (not np.isfinite(loss) or not math.isclose(loss,delivered,rel_tol=1e-6,abs_tol=1e-12)
            or np.max(abs(residual))>max(1e-9,sum(loads.values())*1e-6)):
        raise ValueError('Нет сходимости / Current or power balance failed')
    return drops,currents,loss
