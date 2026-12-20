"""Mechanical checks in KiCad XY mm, GLB Z=0 at the bottom surface."""
import ctypes as ct
import math
import numpy as np


def validate(case):
    def numeric(values):
        return all(type(n) in (float,int) and math.isfinite(n) and abs(n)<1e6 for n in values)
    def rect(r):
        return len(r)==4 and numeric(r) and r[0]<r[2] and r[1]<r[3]
    if not isinstance(case,dict) or not rect(case.get('bounds',[])):
        raise ValueError('X1 < X2, Y1 < Y2')
    if not numeric([case.get('top'),case.get('bottom')]) or min(case['top'],case['bottom'])<0:
        raise ValueError('F/B ≥ 0')
    for i,row in enumerate(case.get('posts',[]),1):
        if (len(row)!=6 or row[0] not in ('F','B') or not rect(row[1:5]) or
                not numeric(row[5:]) or row[5]<0 or row[5]>=case['top' if row[0]=='F' else 'bottom']):
            raise ValueError(f'#{i}: F/B · X1 Y1 X2 Y2 · 0 ≤ Z < F/B')


def fits(case,side,rect,height):
    if not case:
        return True
    x,y,u,v=rect
    a,b,c,d=case['bounds']
    if not (a<=x and b<=y and u<=c and v<=d and height<=case['top' if side=='F' else 'bottom']):
        return False
    return not any(s==side and x<r and l<u and y<h and t<v and height>z
                   for s,l,t,r,h,z in case.get('posts',[]))


def geometry(meshes,entry):
    group,ranges=entry
    return np.ascontiguousarray(np.concatenate([meshes[group][i:j] for i,j in ranges]),dtype=np.float32)


def limits(mesh):
    xyz=mesh[:,:9].reshape(-1,3)
    return xyz.min(axis=0),xyz.max(axis=0)


def evaluate(scene,meshes,library,case):
    """Narrow-phase crossings are distinct from unverified envelope overlaps."""
    if case is not None:
        validate(case)
    check=ct.CDLL(str(library)).intersects
    check.argtypes=[ct.c_void_p,ct.c_int]*2
    check.restype=ct.c_int
    top=scene['surface']
    bodies={}
    frames={}
    def solid(ref,lower,upper):
        if ref not in frames:
            return True
        return any(np.all(np.minimum(hi,upper)-np.maximum(lo,lower)>.001) for lo,hi in frames[ref])
    hits=[]
    for ref,entry in sorted(scene['ranges'].items()):
        m=geometry(meshes,entry)
        lo,hi=limits(m)
        proxy=entry[0]==2
        bodies[ref]=(lo,hi,proxy,m)
        if ref in scene.get('frames',[]):
            # Frame proxies consist of four boxes with an empty centre.
            frames[ref]=[limits(m[i:i+12]) for i in range(0,len(m),12)]
        if not case:
            continue
        x,y,z=lo
        r,b,h=hi
        left,front,right,back=case['bounds']
        if x<left-.001 or y<front-.001 or r>right+.001 or b>back+.001:
            hits.append((ref,'','wall'))
        if h>top+case['top']+.001:
            hits.append((ref,'','top'))
        if z<-case['bottom']-.001:
            hits.append((ref,'','bottom'))
        for i,(s,x0,y0,x1,y1,clear) in enumerate(case.get('posts',[]),1):
            lower=[x0,y0,top+clear if s=='F' else -case['bottom']]
            upper=[x1,y1,top+case['top'] if s=='F' else -clear]
            if (x<x1 and x0<r and y<y1 and y0<b and solid(ref,lower,upper) and
                    (h>top+clear+.001 if s=='F' else z<-clear-.001)):
                hits.append((ref,str(i),'post'))
    def subset(m,lower,upper):
        pts=m[:,:9].reshape(-1,3,3)
        keep=((pts.max(axis=1)>=lower)&(pts.min(axis=1)<=upper)).all(axis=1)
        return np.ascontiguousarray(m[keep])
    active=[]
    for ref in sorted(bodies,key=lambda name:bodies[name][0][0]):
        lo,hi,proxy,m=bodies[ref]
        active=[other for other in active if bodies[other][1][0]>lo[0]+.001]
        for other in active:
            a,b,p,n=bodies[other]
            lower=np.maximum(a,lo)
            upper=np.minimum(b,hi)
            if np.any(upper-lower<=.001) or not solid(ref,lower,upper) or not solid(other,lower,upper):
                continue
            kind='estimate'
            if not (proxy or p):
                one,two=subset(m,lower,upper),subset(n,lower,upper)
                if not len(one) or not len(two):
                    continue
                kind='cross' if check(one.ctypes.data,len(one),two.ctypes.data,len(two)) else 'bounds'
            hits.append((*sorted([ref,other]),kind))
        active.append(ref)
    return hits
