"""Search one existing signal layer at a time with Grid 2 in planar mode."""
from project_paths import NATIVE
from pathlib import Path
import shutil
import subprocess
import desktop_runtime


class Planar:
    def __init__(self,folder):
        self.folder=folder
        self.cache={}
        self.exe=None
        self.disabled=not desktop_runtime.WINDOWS and not shutil.which('g++')

    def __call__(self,space,t,layer,start,end):
        from optimize import cells
        name=t.GetNetname()
        width=t.GetWidth()
        tick=50000
        dx,dy=(b-a for a,b in zip(start,end))
        if (self.disabled or width%1000 or not 1000<=width<=2000000
                or max(abs(dx),abs(dy))>30000000):
            return []
        ix,iy=round(dx/tick),round(dy/tick)
        if not (ix or iy):
            return []
        key=name,width,layer,start,end
        if key in self.cache:
            return self.cache[key]
        if len(self.cache)>=128:
            return []
        if not self.exe:
            self.folder.mkdir()
            self.exe=self.folder/'planar'
            self.exe=desktop_runtime.program(NATIVE/'grid2.cpp',self.exe,opt='-O2')
        dest=self.folder/str(len(self.cache))
        self.cache[key]=[]
        gap=max(1,space.floor,round(space.classes.get(t.GetNetClassName(),{}).get('clearance',0)*1e6))
        if gap>1000000:
            return []
        # Translate a local rectangle to the start point. Only the selected
        # layer is projected. The returned lines still need exact checks.
        data=[f'{min(0,dx/1e6)-2} {max(0,dx/1e6)+2} {min(0,dy/1e6)-2} {max(0,dy/1e6)+2}','planar']
        seen=set()
        for cell in cells(start,end,2000000+space.gap+width//2):
            for entry in space.index.get((layer,cell),()):
                net,a,b,r,g,rect=entry
                if net==name or entry in seen:
                    continue
                seen.add(entry)
                radius=r+max(g,space.edge_floor if net is None else space.floor,gap)-gap
                if radius>5000000:
                    return []
                coords=' '.join(str((v-o)/tick) for p in (a,b) for v,o in zip(p,start))
                data.append(f's -1 0 0 {coords} {radius/1e6} {int(rect)} 0')
        data.extend(['n 1 0 VIA','p 0 0 0 A',f'p {ix} {iy} 0 B'])
        run=subprocess.run([self.exe,dest,'0',str(width//1000),str(gap/1e6),'.5','.2','.05','1'],
                           input='\n'.join(data)+'\n',capture_output=True,text=True,timeout=30)
        if run.returncode==2:
            return []
        run.check_returncode()
        rows=dest.read_text().splitlines()
        if len(rows)!=1:
            return []
        _,w,*coords=rows[0].split()
        if int(w)*1000!=width or len(coords)%3:
            return []
        path=[]
        for i in range(0,len(coords),3):
            x,y,z=map(int,coords[i:i+3])
            if z!=0:
                return []
            path.append((start[0]+x*tick,start[1]+y*tick))
        if path and path[-1]==start:
            path.reverse()
        if len(path)>=2 and path[0]==start:
            if path[-1]!=end:
                path=finish(path,end,lambda a,b:space.clear(t,layer,a,b,width))
            self.cache[key]=path
        return self.cache[key]


def finish(path,end,clear):
    """Restore an off-grid endpoint with exact 45-degree legs."""
    from optimize import alternatives,length
    import math
    candidates=[]
    for i in range(max(0,len(path)-5),len(path)-1):
        for tail in alternatives(path[i],end):
            if any(math.dist(a,b)<100000 or not clear(a,b) for a,b in zip(tail,tail[1:])):
                continue
            if i:
                a,b,c=path[i-1],tail[0],tail[1]
                if sum((v-u)*(w-v) for u,v,w in zip(a,b,c))<=0:
                    continue
            candidates.append(path[:i]+tail)
    return min(candidates,key=lambda q:(length(q),len(q)),default=[])
