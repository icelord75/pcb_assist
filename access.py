"""Top-view millimetres. Face is specified at zero KiCad rotation on the mounted side."""
import math

FACES='NESW'


def validate(data):
    def numbers(values):
        return all(type(v) in (int,float) and math.isfinite(v) and abs(v)<2147 for v in values)
    if not isinstance(data,dict) or not isinstance(data.get('ports',{}),dict) or not isinstance(data.get('zones',[]),list):
        raise ValueError('Invalid access profile')
    if type(data.get('rotate',True))!=bool:
        raise ValueError('Invalid access rotation flag')
    for z in data.get('zones',[]):
        if (not isinstance(z,list) or len(z)!=5 or z[0] not in ('F','B','*') or
                not numbers(z[1:]) or z[1]>=z[3] or z[2]>=z[4]):
            raise ValueError('Invalid placement zone')
    for name,s in data.get('ports',{}).items():
        if (not isinstance(s,dict) or s.get('face') not in tuple(FACES) or
                not numbers([s.get(key) for key in ('width','depth','inset')]) or
                min(s['width'],s['depth'])<=0 or s['inset']<0 or type(s.get('auto',False))!=bool):
            raise ValueError(f'{name}: invalid connector settings')


def facing(spec,angle):
    turns=round(angle/90)
    if abs(angle-90*turns)>.001:
        raise ValueError('Connector angle must be a multiple of 90°')
    return FACES[(FACES.index(spec['face'])-turns)%4]


def corridor(box,angle,spec):
    x,y,r,b=box
    u,v=(x+r)/2,(y+b)/2
    w=spec['width']/2
    start,end=spec['inset'],spec['depth']
    return {'N':[u-w,y-end,u+w,y+start], 'S':[u-w,b-start,u+w,b+end],
            'E':[r-start,v-w,r+end,v+w], 'W':[x-end,v-w,x+start,v+w]}[facing(spec,angle)]


def slices(ring,axis,lo,hi):
    # Clip each contour segment to the full width of the plug.
    for a,b in zip(ring,ring[1:]+ring[:1]):
        u,v=a[1-axis],b[1-axis]
        if max(u,v)<lo or min(u,v)>hi:
            continue
        if u==v:
            yield sorted((a[axis],b[axis]))
        else:
            yield sorted(a[axis]+(p-u)*(b[axis]-a[axis])/(v-u)
                         for p in (max(lo,min(u,v)),min(hi,max(u,v))))


def blocked_edge(rect,face,rings):
    if not rings:
        return True
    axis=int(face in 'NS')
    lo,hi=rect[1-axis],rect[3-axis]
    start,end=rect[axis],rect[axis+2]
    outer=list(slices(rings[0],axis,lo,hi))
    if not outer or any(a<start if face in 'NW' else b>end for a,b in outer):
        return True
    for hole in rings[1:]:
        cuts=list(slices(hole,axis,lo,hi))
        if cuts and min(a for a,b in cuts)<=end and max(b for a,b in cuts)>=start:
            return True
    return False
