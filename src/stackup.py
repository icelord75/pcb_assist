"""KiCad 10 stack editor and coated differential microstrip worker."""
from pathlib import Path
import hashlib
import json
import math
import re
import shutil
import subprocess
import desktop_runtime
import sys
import tempfile

from project_paths import NATIVE

TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|[()]')
NUMBER = r'([0-9]+(?:\.[0-9]+)?)'


def end(text, start):
    depth = 0
    for token in TOKEN.finditer(text,start):
        if token[0]=='(':
            depth += 1
        elif token[0]==')':
            depth -= 1
            if depth==0:
                return token.end()
    raise ValueError('KiCad · незакрытый блок / unclosed section')


def total(rows):
    return round(sum(r['um'] for r in rows if not r['name'].endswith('.Mask')),3)


def require(valid, msg):
    if not valid:
        raise ValueError(msg)


def names(n):
    return (['F.Mask','F.Cu'] +
            [item for i in range(1,n) for item in (f'dielectric {i}',f'In{i}.Cu')][:-1]
            + ['B.Cu','B.Mask'])


def template(n, nominal):
    core = nominal-35*n-100*(n-2)
    require(core>0, 'Нужен более тонкий стек / Board too thin for template')
    parts = ['(stackup']
    for name in names(n):
        if name.endswith('.Cu'):
            kind,um = 'copper',35
        elif name.endswith('.Mask'):
            kind,um = ('Top' if name[0]=='F' else 'Bottom')+' Solder Mask',20
        elif name==f'dielectric {n//2}':
            kind,um = 'core',core
        else:
            kind,um = 'prepreg',100
        fields = [f'(type "{kind}")',f'(thickness {um/1000:.6f})']
        if name.startswith('dielectric'):
            fields.extend(['(material "FR4")','(epsilon_r 4.2)'])
        parts.append('\t\t\t(layer "'+name+'"\n\t\t\t\t'+'\n\t\t\t\t'.join(fields)+'\n\t\t\t)')
    return '\n'.join(parts+['\t\t)'])


class Board:
    """Patch only the stackup and general thickness in KiCad's saved format."""
    def __init__(self,text):
        self.text = text
        require(text.startswith('(kicad_pcb') and '(generator "pcbnew")' in text[:256],
                'Откройте и сохраните в KiCad / Save in KiCad first')
        def section(key):
            m = re.search(r'^\s*\('+key+r'(?=\s)',text,re.M)
            require(m, 'KiCad · '+key)
            start = text.index('(',m.start())
            return start,end(text,start)
        a,b = section('general')
        m = re.search(r'\(thickness '+NUMBER+r'\)',text[a:b])
        require(m,'KiCad · general/thickness')
        self.nominal = round(float(m[1])*1000,3)
        self.thick = (a+m.start(1),a+m.end(1))
        a,b = section('layers')
        cu = re.findall(r'\(\d+ "([^"]+\.Cu)"',text[a:b])
        self.n = len(cu)
        require(self.n in (2,4,6,8) and cu==[x for x in names(self.n) if x.endswith('.Cu')],
                'Слои 2, 4, 6, 8 / Expected 2, 4, 6 or 8 layers')
        a,b = section('setup')
        start = a+len('(setup')
        blocks = list(re.finditer(r'\(stackup(?=\s)',text[start:b]))
        require(len(blocks)<=1,'KiCad · duplicate stackup')
        self.explicit = bool(blocks)
        if blocks:
            i = start+blocks[0].start()
            j = end(text,i)
            self.stack = text[i:j]
            self.prefix = ''
        else:
            i=j=start
            self.stack = template(self.n,self.nominal)
            self.prefix = '\n\t\t'
        self.span = i,j
        # Ignore only indentation immediately preceding a newly inserted block.
        u,v = self.thick
        self.rest = text[:u]+text[v:i].rstrip()+text[j:]
        self.rows = []
        self.locations = []
        for m in re.finditer(r'\(layer "([^"]+)"',self.stack):
            name = m[1]
            if name in ('F.SilkS','B.SilkS','F.Paste','B.Paste'):
                continue
            block = self.stack[m.start():end(self.stack,m.start())]
            attrs = {}
            for key in ('thickness','epsilon_r'):
                found = list(re.finditer(r'\('+key+' '+NUMBER+r'\)',block))
                require(len(found)==block.count('('+key) and len(found)<=1,
                        name+' · '+key+' · неподдерживаемый формат / unsupported format')
                if found:
                    attrs[key] = (found[0][1],m.start()+found[0].start(1),m.start()+found[0].end(1))
            require('thickness' in attrs and 'addsublayer' not in block,
                    name+' · составной слой / compound layer')
            dk = None if name.endswith('.Cu') else float(attrs.get('epsilon_r',
                    (3.5 if name.endswith('.Mask') else 4.2,))[0])
            material = re.search(r'\(material "([^"]*)"',block)
            self.rows.append(dict(name=name,um=round(float(attrs['thickness'][0])*1000,3),
                                  dk=dk,assumed=dk is not None and 'epsilon_r' not in attrs,
                                  material=material[1] if material else ''))
            self.locations.append(attrs)
        require([r['name'] for r in self.rows]==names(self.n),
                'Неподдерживаемый порядок слоёв / Unsupported layer sequence')

    def render(self):
        changes = []
        for row,attrs in zip(self.rows,self.locations,strict=True):
            um,dk = row['um'],row['dk']
            require(0<=um<=10000 and (um>0 or row['name'].endswith('.Mask')),row['name']+' · µm')
            if dk is not None:
                require(1<=dk<=30,row['name']+' · Dk')
            for key,value in [('thickness',um/1000),('epsilon_r',dk)]:
                if value is None:
                    continue
                if key in attrs:
                    raw,a,b = attrs[key]
                    if abs(float(raw)-value)>1e-10:
                        changes.append((a,b,f'{value:.9g}'))
                else:
                    if row['assumed']:
                        continue
                    pos = attrs['thickness'][2]+1
                    changes.append((pos,pos,f'\n\t\t\t\t(epsilon_r {value:.9g})'))
        stack = self.stack
        for a,b,value in sorted(changes,reverse=True):
            stack = stack[:a]+value+stack[b:]
        i,j = self.span
        u,v = self.thick
        return self.text[:u]+f'{total(self.rows)/1000:.9g}'+self.text[v:i]+self.prefix+stack+self.text[j:]


def search(evaluate,w,g,target,mode,step=5):
    """Nearest sampled geometry in a bounded range, never extrapolate impedance."""
    require(mode in ('check','width','gap') and 1<=target<=500,'Ω')
    best = w,g,evaluate(w,g)
    if mode=='check':
        return best
    variable = w if mode=='width' else g
    low = max(1,math.ceil(variable/2/step))
    high = math.floor(variable*2/step)
    while low<=high and abs(best[2]-target)>.01:
        mid = (low+high)//2
        x,y = (mid*step,g) if mode=='width' else (w,mid*step)
        z = evaluate(x,y)
        if abs(z-target)<abs(best[2]-target):
            best = x,y,z
        if (z>target)==(mode=='width'):
            low = mid+1
        else:
            high = mid-1
    return best


def calculate(job, cancelled=lambda: False):
    mask,cu,substrate = job['rows'][:3] if job['front'] else job['rows'][::-1][:3]
    h,t,m = substrate['um'],cu['um'],mask['um']
    w,g = job['width'],job['gap']
    mode = job['mode']
    extent = (2*w if mode=='width' else w)+(g if mode=='gap' else g/2)
    box = max(job['domain'],5*h,extent+3*h+m,h+t+m+100)
    step = max(2.5,math.ceil(box/600*2)/2)
    require(min(w,g,h,t)>=2*step and (not m or m>=step) and box<=20000
            and (mode!='width' or w>=4*step) and (mode!='gap' or g>=4*step),
            'Недостаточное разрешение сетки / Insufficient grid resolution')
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp)/'pair'
        exe=desktop_runtime.program(NATIVE/'microstrip.cpp',exe,timeout=60)
        cache = {}
        def solve(x,y):
            if cancelled():
                raise InterruptedError
            if (x,y) not in cache:
                args = (x,y,h,t,m,substrate['dk'],mask['dk'],step,box)
                print(f'{x:g} / {y:g} µm …',flush=True)
                result = subprocess.check_output([exe,*map(str,args)],text=True,timeout=90)
                z = float(result.split()[0])
                require(math.isfinite(z) and z>0,'Ω')
                cache[x,y] = z
            return cache[x,y]
        x,y,z = search(solve,w,g,job['target'],mode,2*step)
        return dict(width=x,gap=y,ohm=z,initial=cache[w,g],step=step,box=box)


def save(job):
    from assist import snapshot,k,drc
    src = Path(job['path'])
    root = Path(job['output'])
    root.mkdir(parents=True,exist_ok=False)
    pcb = snapshot(src,root)
    data = pcb.read_bytes()
    require(hashlib.sha256(data).hexdigest()==job['digest'],'Плата изменилась / Board changed')
    board = Board(data.decode())
    donor_data = Path(job['donor']).read_bytes()
    require(hashlib.sha256(donor_data).hexdigest()==job['donor_digest'],'Стек изменился / Stack changed')
    donor = Board(donor_data.decode())
    require(board.n==donor.n,'Layer count')
    require([r['name'] for r in job['rows']]==names(board.n),'Layer sequence')
    board.locations,board.stack = donor.locations,donor.stack
    board.rows = job['rows']
    changed = board.render()
    checked = Board(changed)
    require(checked.rest==board.rest and checked.render()==changed,'Unexpected board change')
    from datetime import date
    shutil.copy2(pcb,str(pcb)+date.today().strftime('.bak-%Y%m%d-stack'))
    before = drc(pcb,'before')
    pcb.write_bytes(changed.encode())
    loaded = k.LoadBoard(str(pcb))
    require(loaded.GetCopperLayerCount()==board.n and
            abs(k.ToMM(loaded.GetDesignSettings().GetBoardThickness())*1000-checked.nominal)<.01,
            'KiCad · thickness')
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/'check.kicad_pcb'
        k.SaveBoard(str(path),loaded)
        reread = Board(path.read_text())
        require(reread.explicit and all(
            a['name']==b['name'] and abs(a['um']-b['um'])<.001 and
            (a['dk'] is None or abs(a['dk']-b['dk'])<.00001)
            for a,b in zip(checked.rows,reread.rows,strict=True)),
            'KiCad · стек не сохранился / stackup round-trip failed')
    after = drc(pcb,'after')
    result = dict(path=str(pcb),before=before,after=after)
    (root/'stackup.json').write_text(json.dumps(dict(**result,rows=checked.rows,
        geometry=job['geometry']),ensure_ascii=False,indent=2))
    return result


if __name__=='__main__':
    import select
    def cancelled():
        if desktop_runtime.WINDOWS:
            import ctypes,msvcrt
            handle=ctypes.c_void_p(msvcrt.get_osfhandle(sys.stdin.fileno()))
            return not ctypes.windll.kernel32.PeekNamedPipe(handle,None,0,None,None,None)
        return bool(select.select([sys.stdin],[],[],0)[0])
    job = json.loads(sys.stdin.readline())
    try:
        result = save(job) if job['mode']=='save' else calculate(
            job, cancelled)
        print(json.dumps(result))
    except InterruptedError:
        print(json.dumps({'cancelled': True}))
