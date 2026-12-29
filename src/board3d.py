"""KiCad 10 GLB snapshot and illustrative via sections. Coordinates in mm, Z up."""
import json
import math
import os
import re
from pathlib import Path
import struct
import subprocess
import sys

import numpy as np

from project_paths import NATIVE

MASK=(31,133,111)
COPPER=(248,157,73)
CORE=(75,141,183)
GOLD=(253,202,102)
PROXY=(232,137,66)


def prism(out,ring,z0,z1,color):
    lo=[(x,y,z0) for x,y in ring]
    hi=[(x,y,z1) for x,y in ring]
    for i in range(1,len(ring)-1):
        for pts in (lo,hi):
            out.append((*pts[0],*pts[i],*pts[i+1],*color))
    for i in range(len(ring)):
        out.extend([(*lo[i-1],*lo[i],*hi[i],*color),(*lo[i-1],*hi[i],*hi[i-1],*color)])


def block(out,box,z0,z1,color):
    a,b,c,d=box
    prism(out,[(a,b),(c,b),(c,d),(a,d)],z0,z1,color)


def layer_color(name):
    return MASK if name.endswith('.Mask') else COPPER if name.endswith('.Cu') else CORE


def section(rows,via):
    """Cut through a single barrel. Copper connections outside it are schematic."""
    out=[]
    height=sum(um for _,um in rows)/1000
    z=height/2
    first=last=-1
    r=0
    if via:
        _,_,_,diam,drill,top,bottom=via
        if not 0<drill<=diam:
            raise ValueError('Invalid via dimensions')
        names=[name for name,_ in rows]
        first,last=sorted((names.index(top),names.index(bottom)))
        r=drill/2
    half=max(height*.8,3*r)
    corners=np.linspace(0,math.pi,41)
    for i,(name,um) in enumerate(rows):
        z0=z-um/1000
        tone=layer_color(name)
        if um<=0:
            continue
        # Through holes are drawn open in adjacent mask layers.
        opening=via and (first<=i<=last or
            name.endswith('.Mask') and i in (first-1,last+1))
        if not opening:
            block(out,(-half,-half,half,0),z0,z,tone)
        else:
            barrel=r+.025
            pad=max(barrel,diam/2)
            width=pad if name.endswith('.Cu') else barrel
            for a,b in zip(corners,corners[1:]):
                def point(theta,radius):
                    return (math.cos(theta)*radius,-math.sin(theta)*radius)
                def band(inner,outer,color):
                    prism(out,[point(a,inner),point(b,inner),point(b,outer),point(a,outer)],z0,z,color)
                if first<=i<=last:
                    band(r,barrel,GOLD)
                if width>barrel:
                    band(barrel,width,GOLD)
                def edge(t):
                    return point(t,half/max(abs(math.cos(t)),math.sin(t)))
                prism(out,[point(a,width),point(b,width),edge(b),edge(a)],z0,z,tone)
        z=z0
    return np.asarray(out,dtype=np.float32)


def transform(node):
    if 'matrix' in node:
        return np.asarray(node['matrix']).reshape(4,4).T
    x,y,z,w=node.get('rotation',[0,0,0,1])
    t=np.eye(4)
    t[:3,:3]=np.array([[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],
                        [2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],
                        [2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]])*node.get('scale',[1,1,1])
    t[:3,3]=node.get('translation',[0,0,0])
    return t


def read_glb(path,refs):
    """Read only indexed triangle meshes from the local KiCad exporter."""
    with path.open('rb') as f:
        magic,version,size,n,kind=struct.unpack('<4s4I',f.read(20))
        if (magic,version,kind)!=(b'glTF',2,0x4e4f534a) or size!=path.stat().st_size:
            raise ValueError('Invalid GLB header')
        doc=json.loads(f.read(n))
        length,kind=struct.unpack('<2I',f.read(8))
        binary=f.read(length)
        if kind!=0x004e4942 or len(binary)!=length:
            raise ValueError('Invalid GLB binary')
    def array(idx):
        a=doc['accessors'][idx]
        v=doc['bufferViews'][a['bufferView']]
        dtype=np.dtype({5121:'u1',5123:'<u2',5125:'<u4',5126:'<f4'}[a['componentType']])
        dim={'VEC3':3,'SCALAR':1}[a['type']]
        return np.ndarray((a['count'],dim),dtype,buffer=binary,
            offset=v.get('byteOffset',0)+a.get('byteOffset',0),
            strides=(v.get('byteStride',dtype.itemsize*dim),dtype.itemsize))
    # KiCad names a node by the reference, or by the footprint without one. Position tells repeats apart.
    names={}
    for key,fp in refs.items():
        names.setdefault(fp.GetReference() or str(fp.GetFPID().GetLibItemName()),[]).append(
            (*(v/1e9 for v in fp.GetPosition()),key))
    meshes=[[],[]]
    found={}
    model_offset=0
    def visit(index,parent,ref=None):
        nonlocal model_offset
        node=doc['nodes'][index]
        matrix=parent@transform(node)
        # A model may contain nodes named like some footprint, so the outermost match owns the mesh.
        if ref is None and node.get('name') in names:
            x,_,y=matrix[:3,3]
            ref=min(names[node['name']],key=lambda p:math.hypot(p[0]-x,p[1]-y))[2]
        for child in node.get('children',[]):
            visit(child,matrix,ref)
        if 'mesh' not in node:
            return
        mesh=doc['meshes'][node['mesh']]
        for p in mesh['primitives']:
            if p.get('mode',4)!=4:
                continue
            indices=array(p['indices']).reshape(-1,3)
            if not len(indices):
                continue
            pts=array(p['attributes']['POSITION'])@matrix[:3,:3].T+matrix[:3,3]
            tri=np.empty((len(indices),12),np.float32)
            tri[:,:9]=(pts[:,[0,2,1]]*1000)[indices].reshape(-1,9)
            mat=doc['materials'][p['material']]['pbrMetallicRoughness']
            rgb=np.asarray(mat.get('baseColorFactor',[1,1,1,1])[:3])
            tri[:,9:]=np.clip(rgb,0,1)**(1/2.2)*255
            if ref is not None:
                found.setdefault(ref,[]).append((model_offset,model_offset+len(tri)))
                model_offset+=len(tri)
            elif mesh['name'].endswith('_PCB'):
                tri[:,9:]=MASK
            elif mesh['name'].endswith('_pad'):
                tri[:,9:]=GOLD
            meshes[int(ref is not None)].append(tri)
    for root in doc['scenes'][doc.get('scene',0)]['nodes']:
        visit(root,np.eye(4))
    if not meshes[0]:
        raise ValueError('Empty board mesh')
    return [np.concatenate(group) if group else np.empty((0,12),np.float32)
            for group in meshes],found


def model_paths(text,project,library=None):
    """Resolve local models on the snapshot only. Never guess by footprint name."""
    if library is None:
        library=Path(os.getenv('KICAD10_3DMODEL_DIR','/usr/share/kicad/3dmodels'))
    substitutions=0
    def resolve(match):
        nonlocal substitutions
        raw=match[2].strip('"')
        legacy=re.fullmatch(r'\$\{(KICAD[0-9]+_3DMODEL_DIR|KISYS3DMOD)\}/(.+)\.wrl',raw,re.I)
        if legacy:
            root=Path(os.getenv(legacy[1],str(library)))
            path=root/(legacy[2]+'.step')
            if not path.is_file():
                return match[0]
            substitutions+=1
        elif raw.startswith('${KIPRJMOD}/'):
            path=project/raw[len('${KIPRJMOD}/'):]
        elif not raw.startswith(('$','/')) and (project/raw).is_file():
            path=project/raw
        else:
            return match[0]
        return match[1]+json.dumps(str(path),ensure_ascii=False)
    fixed=re.sub(r'(?m)^([ \t]*\(model\s+)("[^"\n]+"|[^\s()"]+)',resolve,text)
    return fixed,substitutions


def prepare(src,folder):
    import pcbnew as k
    from assist import display_refs,box
    import stackup
    # Resolve project-relative models against the source, never save a board there.
    copy=folder/src.name
    text=src.read_text(encoding='utf-8')
    snapshot,substitutions=model_paths(text,src.parent)
    copy.write_text(snapshot,encoding='utf-8')
    b=k.LoadBoard(str(copy))
    info={'substitutions':substitutions,'rows':[],'vias':[],'fallback':'','stack_error':''}
    try:
        stack=stackup.Board(text)
        info['explicit']=stack.explicit
        info['rows']=[[r['name'],r['um']] for r in stack.rows]
    except ValueError as err:
        thickness=k.ToMM(b.GetDesignSettings().GetBoardThickness())
        n=b.GetCopperLayerCount()
        info['explicit']=False
        if n in (2,4,6,8) and thickness*1000>n*35:
            info['rows']=[[s,20 if s.endswith('.Mask') else 35 if s.endswith('.Cu')
                          else (thickness*1000-n*35)/(n-1)] for s in stackup.names(n)]
        else:
            info['stack_error']=str(err)
    for v in b.GetTracks():
        if v.GetClass()=='PCB_VIA':
            info['vias'].append([v.GetNetname(),*k.ToMM(v.GetPosition()),
                k.ToMM(v.GetWidth(v.TopLayer())),k.ToMM(v.GetDrillValue()),
                k.LayerName(v.TopLayer()),k.LayerName(v.BottomLayer())])
    parts=dict(display_refs(b))
    glb=folder/'scene.glb'
    try:
        with (folder/'export.log').open('w') as log:
            subprocess.run(['kicad-cli','pcb','export','glb','--subst-models','--include-pads',
                '--include-silkscreen','--cut-vias-in-body','-o',str(glb),str(copy)],
                stdout=log,stderr=subprocess.STDOUT,timeout=150,check=True)
        meshes,found=read_glb(glb,parts)
    except (OSError,subprocess.SubprocessError,ValueError,KeyError,IndexError,struct.error) as err:
        info['fallback']=type(err).__name__+' · '+str(err)[:240]
        bb=b.GetBoardEdgesBoundingBox()
        body=[]
        block(body,[k.ToMM(v) for v in (bb.GetLeft(),bb.GetTop(),bb.GetRight(),bb.GetBottom())],
              0,k.ToMM(b.GetDesignSettings().GetBoardThickness()),MASK)
        meshes=[np.asarray(body,np.float32),np.empty((0,12),np.float32)]
        found={}
    info['modeled']=sorted(found)
    info['ranges']={ref:[1,ranges] for ref,ranges in found.items()}
    info['frames']=[]
    bb=b.GetBoardEdgesBoundingBox()
    board_area=k.ToMM(bb.GetWidth())*k.ToMM(bb.GetHeight())
    proxies=[]
    info['missing']=[]
    top=float(meshes[0][:,[2,5,8]].max())
    info["surface"]=top
    for ref,fp in sorted(parts.items()):
        if ref in found or (not fp.GetPadCount() and not len(fp.Models())):
            continue
        a,b1,c,d=box(fp)
        height=min(4,max(.45,.45*min(c-a,d-b1)))
        z=0 if fp.IsFlipped() else top
        start=len(proxies)
        if (c-a)*(d-b1)>.55*board_area:
            # Board-sized LCD/contact footprints must not obscure the entire assembly.
            border=min(.35,(c-a)/5,(d-b1)/5)
            info['frames'].append(ref)
            for rect in [(a,b1,c,b1+border),(a,d-border,c,d),
                         (a,b1+border,a+border,d-border),(c-border,b1+border,c,d-border)]:
                block(proxies,rect,z,z+(-.3 if fp.IsFlipped() else .3),PROXY)
        else:
            if fp.GetPadCount()==1:
                height=.08
            block(proxies,(a,b1,c,d),z,z-height if fp.IsFlipped() else z+height,PROXY)
        info['ranges'][ref]=[2,[(start,len(proxies))]]
        info['missing'].append(ref)
    meshes.append(np.asarray(proxies,np.float32).reshape(-1,12))
    for i,mesh in enumerate(meshes):
        if not np.isfinite(mesh).all():
            raise ValueError('Invalid geometry')
        np.save(folder/f'{i}.npy',mesh)
    (folder/'scene.json').write_text(json.dumps(info))
    if os.name=='nt':
        return
    subprocess.run(['g++','-std=c++17','-O3','-shared','-fPIC',str(NATIVE/'view3d.cpp'),
                    '-o',str(folder/'draw.so')],check=True)


if __name__=='__main__':
    prepare(Path(sys.argv[1]).resolve(),Path(sys.argv[2]))
