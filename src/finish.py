"""Run guarded finishing passes on a new KiCad snapshot. No implicit cutout consent."""
import argparse
from collections import Counter
import hashlib
from html import escape
from html_ui import page, pair
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys

import pcbnew as k
import contacts
import drc_key
import finish_ground as ground
import stitch
from area import records
import barriers
from assist import snapshot, view, with_ids
from board_rules import resolve
from freeze import verify, check_connections
from optimize import bad_masks, check_key, mask_copper, metrics, same_fills, uid, violations
from reroute4 import locked_signature, verify_locks


def send(kind, **kw):
    print('@finish '+json.dumps(dict(event=kind,**kw)),flush=True)


def save(path,data):
    path.write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n')


def clone(src, folder):
    folder.mkdir()
    p=snapshot(src,folder)
    for name in ('footprint-source.json',):
        if (src.parent/name).is_file():
            shutil.copy2(src.parent/name,folder/name)
    return p


def audit(p, save_board=True):
    dst=p.parent/('drc.json' if save_board else 'reopened.json')
    args=['kicad-cli','pcb','drc','--all-track-errors','--severity-all','--format','json','-o',dst]
    if save_board:
        args.extend(['--refill-zones','--save-board'])
    if p.with_suffix('.kicad_sch').exists():
        args.append('--schematic-parity')
    pro=p.with_suffix('.kicad_pro')
    original=pro.read_bytes() if pro.exists() else None
    drc_key.run([*args,p],stdout=subprocess.DEVNULL,timeout=240)
    if original is not None and pro.read_bytes()!=original:
        pro.write_bytes(original)
    data=drc_key.load(dst)
    if not p.with_suffix('.kicad_sch').exists():
        data.pop('schematic_parity',None)
    return data


def stats(board, report):
    return dict(**metrics(board,set()),opens=len(report['unconnected_items']),
                parity=len(report['schematic_parity']) if 'schematic_parity' in report else None,
                errors=sum(v['severity']=='error' for v in report['violations']),
                warnings=sum(v['severity']=='warning' for v in report['violations']),
                types=dict(Counter(v['type'] for v in report['violations'])))


def signature(report, masks):
    return Counter(check_key(v,masks) for v in violations(report))


def extra(report, before, masks, compare=drc_key.extra):
    known=dict(guarded=masks) if compare is drc_key.extra else {}
    return compare(report,before,lambda r:signature(r,masks),**known)


def fixed(b,profile):
    data=view(b,profile)
    return (data['contours'],data['pad_shapes'],data['issues'],
            {r: [f[key] for key in ('side','angle','pads','xy','value')]
             for r,f in data['parts'].items()})


def load(p):
    return k.LoadBoard(str(p))


class Finish:
    def __init__(self, src, root, opts):
        steps=opts.get('steps',[])
        if not isinstance(steps,list) or any(s not in ('ground','smooth','silk','library') for s in steps):
            raise ValueError('Unknown finishing steps')
        self.root=root
        root.mkdir(parents=True)
        self.options=opts
        self.history=[]
        self.source=src
        self.current=clone(src,root/'baseline')
        self.copper=False  # whether an accepted stage has changed copper
        if opts.get('sha256') and opts['sha256']!=hashlib.sha256(self.current.read_bytes()).hexdigest():
            raise ValueError('Board changed since preview')
        self.current=with_ids(self.current,root/'converted')
        original=load(self.current)
        original_geometry=fixed(original,{})
        original_locks=locked_signature(original)
        original_records=records(original)
        del original
        self.report=audit(self.current)
        b=load(self.current)
        verify_locks(b,original_locks)
        if original_geometry!=fixed(b,{}) or original_records!=records(b):
            raise ValueError('Input geometry changed during refill')
        self.layers=b.GetCopperLayerCount()
        if self.layers not in (2,4):
            raise ValueError('Expected 2 or 4 layers')
        self.rules=opts.get('grid') or {}
        self.cfg=resolve(b,self.rules,self.layers)
        self.window=stitch.window_rules(b,self.rules) if self.rules.get('contact_refs') else None
        self.profile=opts.get('profile') or {}
        self.frozen=opts.get('critical') or {}
        self.locks=locked_signature(b)
        self.skip=set(self.frozen.get('copper',{}))
        for key in ('power','digital','sensitive','pair','partial'):
            self.skip.update(self.rules.get(key,[]))
        self.skip.update(self.profile.get('power_widths',{}))
        self.skip.update(t.GetNetname() for t in b.GetTracks() if t.IsLocked())
        self.geometry=fixed(b,self.profile)
        self.gaps=dict(gaps=barriers.report(b))
        self.masks=bad_masks(b,self.report)
        self.masks.update(contacts.stored(b))
        self.masks.update(contacts.windows(b,self.rules.get('contact_refs',[])))
        self.held,self.fills=mask_copper(b,self.masks)
        if self.window:
            contacts.audit(b,self.window,root/'contacts-before.json')
        self.initial=records(b)
        self.before=self.now=stats(b,self.report)
        self.vias=set()
        self.guard(b,self.report,set())
        self.log('baseline','ok',metrics=self.before)

    def log(self,stage,status,**info):
        row=dict(stage=stage,status=status,**info)
        self.history.append(row)
        save(self.root/'stages.json',self.history)
        send('stage',**row)

    def guard(self,b,drc,vias):
        verify_locks(b,self.locks)
        if self.frozen:
            verify(b,self.frozen)
            check_connections(b,self.frozen['copper'],drc)
        if fixed(b,self.profile)!=self.geometry:
            raise ValueError('Placement, pads, profile checks or outline changed')
        if barriers.worse(self.gaps,dict(gaps=barriers.report(b))):
            raise ValueError('A wide gap between nets would shrink')
        if self.masks:
            ids,fills=mask_copper(b,self.masks)
            actual=records(b)
            if ids!=self.held or not same_fills(self.fills,fills) or any(
                    actual[i]!=self.initial[i] for i in ids):
                raise ValueError('Contact window changed')
        if self.window:
            if any(row['vias'] or row['foreign_tracks'] or row['fill_mm2']
                   for row in contacts.inspect(b,self.window)):
                raise ValueError('Contact protection failed')
        if vias:
            stitch.verify_bridges(b,'GND',vias)

    def trial(self,stage,edit,*,target=None,base=None,accept=True):
        p=clone(base or self.current,self.root/stage)
        b=load(p)
        prior=records(b)
        old_vias={uid(t):prior[uid(t)] for t in b.GetTracks() if t.GetClass()=='PCB_VIA'}
        info=edit(b,p)
        if not info:
            self.log(stage,'skip')
            return
        expected=records(b)
        added=set(info.get('vias',[]))
        if {uid(t):expected[uid(t)] for t in b.GetTracks()
                if t.GetClass()=='PCB_VIA' and uid(t) not in added}!=old_vias:
            raise ValueError('Existing via changed')
        if not stage.startswith('smooth'):
            if {i:v for i,v in expected.items() if i not in added}!=prior:
                raise ValueError('Unexpected copper edit')
        else:
            for i,v in prior.items():
                if v[0] in self.skip and expected.get(i)!=v:
                    raise ValueError('Protected track changed')
        if not info.get('text'):
            k.SaveBoard(str(p),b)
        del b
        report=audit(p)
        saved=load(p)
        result=stats(saved,report)
        copper=stage not in ('silk','text','library')  # the others move tracks, vias or fills
        reasons=sorted({v[0] for v in extra(report,self.report,self.masks,drc_key.extra if copper else drc_key.new)})
        if records(saved)!=expected:
            reasons.append('copper')
        try:
            self.guard(saved,report,self.vias|added)
        except ValueError as exc:
            reasons.append(str(exc))
        if copper and barriers.intruders(base or self.current,saved):
            reasons.append('A wide gap between nets would shrink')
        if target and sum(result['types'].get(t,0) for t in target)>=sum(
                self.now['types'].get(t,0) for t in target):
            reasons.append('no improvement')
        if stage.startswith('smooth') and (result['teeth']>=self.now['teeth'] or
                result['short']>self.now['short'] or result['length']>self.now['length']):
            reasons.append('no improvement')
        if accept and not reasons:
            self.current,self.report,self.now=p,report,result
            self.copper|=copper
            self.vias.update(added)
        self.log(stage,('rejected' if reasons else 'accepted') if accept else 'probe',
                 reasons=reasons,metrics=result,details=info)
        return p,report,reasons

    def thermal(self, confirm):
        if 'GND' in self.skip or not self.now['types'].get('starved_thermal'):
            return
        from finish_preview import preview
        cfg=self.cfg
        limit=self.profile.get('via_limit',self.rules.get('via_limit'))
        limit=8 if limit is None else min(8,max(0,limit-self.now['vias']))
        width=max(.32,cfg['gap_mm'],cfg['width_mm'])
        def adjust(b,p):
            pads={uid(pad) for pad,z in ground.targets(b,self.report)
                  if width<=min(k.ToMM(z.GetThermalReliefGap()),k.ToMM(z.GetThermalReliefSpokeWidth()))
                  and k.FromMM(width)>=z.GetMinThickness()}
            old=p.read_text()
            new=ground.thermal_text(old,pads,width)
            if old!=new:
                p.write_text(new)
                return dict(text=True,width=width,pads=sorted(pads))
        target=['starved_thermal']
        first=self.trial('thermals',adjust,target=target)
        base,drc=first[:2] if first else (self.current,self.report)
        if first and any(t!='starved_thermal' for t in first[2] if t!='no improvement'):
            base,drc=self.current,self.report
        if self.layers!=2:
            return
        probe=load(base)
        sites=ground.via_sites(probe,drc,cfg,limit)
        del probe
        def bridge(b,p):
            pts=[s['xy'] for s in sites]
            return dict(vias=sorted(stitch.insert(b,'GND',cfg,pts)),sites=sites)
        if sites:
            test=self.trial('bridges',bridge,base=base,target=target,accept=False)
            before={i['uuid'] for row in drc['violations'] if row['type']=='starved_thermal' for i in row['items']}
            after={i['uuid'] for row in test[1]['violations'] if row['type']=='starved_thermal' for i in row['items']}
            tried=load(test[0])
            near=barriers.intruders(base,tried)
            spots=[k.ToMM(t.GetPosition()) for t in tried.GetTracks() if uid(t) in near]
            sites=[s for s in sites if s['pad'] in before-after and not any(math.dist(s['xy'],p)<1e-4 for p in spots)]
        if sites:
            test=self.trial('stitches',bridge,base=base,target=target)
            if test and not test[2]:
                base,drc=self.current,self.report
                sites=[]
            elif test and set(test[2])<={'starved_thermal','no improvement'}:
                drc=test[1]
            else:
                base,drc=self.current,self.report
                sites=[]
        board=load(base)
        digest=hashlib.sha256(base.read_bytes()+json.dumps(sites).encode()).hexdigest()
        cuts=ground.proposals(board,drc,digest)
        if not cuts:
            return
        preview(board,cuts,self.root)
        del board
        approved=confirm(cuts)
        self.log('preview','reviewed',cuts=cuts,approved=approved)
        if approved:
            def cut(b,p):
                ground.apply_cuts(b,cuts,approved)
                return dict(**(bridge(b,p) if sites else {}),approved=approved)
            self.trial('cutouts',cut,base=base,target=target)

    def run(self,confirm):
        from finish_art import clip, recover, SILK
        from finish_tracks import simplify
        enabled=self.options.get('steps',['ground','silk','smooth','library'])
        if 'ground' in enabled:
            self.thermal(confirm)
        if 'silk' in enabled and SILK.intersection(self.now['types']):
            self.trial('silk',lambda b,p:clip(b,self.report),target=SILK)
        if 'silk' in enabled and self.now['types'].get('text_height'):
            from silkscreen import adjust
            def text(b,p):
                settings=b.GetDesignSettings()
                changes,_=adjust(b,dict(silk_height_mm=k.ToMM(settings.m_MinSilkTextHeight)))
                return dict(labels=list(changes)) if changes else None
            self.trial('text',text,target=['text_height'])
        if 'smooth' in enabled and self.now['teeth']:
            avoid,away=[],set()
            for n in range(3):
                result=self.trial('smooth-'+str(n),lambda b,p:simplify(b,self,avoid,away))
                if not result or not result[2]:
                    break
                added=extra(result[1],self.report,self.masks)
                points=[tuple(k.FromMM(i['pos'][axis]) for axis in ('x','y'))
                        for row in violations(result[1]) if check_key(row,self.masks) in added
                        for i in drc_key.known(row) if 'pos' in i]
                close=set(barriers.intruders(self.current,load(result[0])).values())
                if not set(points)-set(avoid) and not close-away:
                    break
                away|=close
                avoid.extend(points)
        if 'library' in enabled and 'lib_footprint_issues' in self.now['types']:
            self.trial('library',lambda b,p:recover(b,p.parent,self.report),
                       target=['lib_footprint_issues'])
        p=clone(self.current,self.root/'result')
        drc=audit(p,False)
        b=load(p)
        self.guard(b,drc,self.vias)
        if extra(drc,self.report,self.masks,drc_key.extra if self.copper else drc_key.new):
            raise ValueError('New diagnostics after reopening')
        if self.window:
            contacts.audit(b,self.window,self.root/'contacts-after.json')
        if self.frozen:
            save(p.parent/'critical.json',self.frozen)
        if self.rules:
            save(p.parent/('grid2.json' if self.layers==2 else 'grid.json'),self.rules)
        if self.profile:
            save(p.parent/'profile.json',self.profile)
        result=dict(board=str(p),before=self.before,after=stats(b,drc),history=self.history)
        save(self.root/'summary.json',result)
        report_page(self.root,result)
        send('done',board=str(p),metrics=result['after'])
        return result


def report_page(root,result):
    html=['<!DOCTYPE html><meta charset="utf-8"><title>PCB Assist · Finish</title>',
          '<style>body{background:#101c25;color:#e5f4fa;font:16px system-ui;max-width:1050px;margin:3em auto}a,h1{color:#69dcc3}td,th{padding:8px;border-bottom:1px solid #374951;text-align:left}</style>',
          '<h1>'+pair('Доводка платы / Board finishing')+'</h1>',escape(Path(result['board']).name),
          '<p><a href="baseline/drc.json">'+pair('Исходный DRC / Baseline')+'</a> · <a href="result/reopened.json">'+pair('Итоговый DRC / Final')+'</a> · <a href="stages.json">'+pair('Журнал / Log')+'</a></p>',
          '<table><tr><th>'+pair('Этап / Stage')+'</th><th>'+pair('Решение / Decision')+'</th><th>DRC</th><th>⚠</th><th>'+pair('Обрывы / Opens')+'</th><th>'+pair('Зигзаги / Teeth')+'</th><th>Via</th></tr>']
    labels={
        'baseline':'Исходная плата / Baseline',
        'ok':'Готово / OK',
        'skip':'Пропуск / Skipped',
        'rejected':'Отклонено / Rejected',
        'accepted':'Принято / Accepted',
        'probe':'Проба / Probe',
        'preview':'Просмотр / Preview',
        'reviewed':'Проверено / Checked',
        'result':'Результат / Result',
        'saved':'Сохранено / Saved',
        'thermals':'Термобарьеры / Thermal reliefs',
        'bridges':'Мостики / Bridges',
        'stitches':'Прошивка переходами / Via stitching',
        'cutouts':'Вырезы / Cutouts',
        'silk':'Шелкография / Silkscreen',
        'text':'Текст / Text',
        'smooth':'Сглаживание / Smoothing',
        'library':'Библиотека / Library',
    }
    def label(key):
        name,_,suffix=key.partition('-')
        return pair(labels.get(name,name))+escape(' '+suffix if suffix else '')
    for row in result['history']+[dict(stage='result',status='saved',metrics=result['after'])]:
        m=row.get('metrics',{})
        fields=[label(row['stage']),label(row['status'])+' '+escape(', '.join(row.get('reasons',[])))]
        fields.extend(escape(str(m.get(k,'—'))) for k in ('errors','warnings','opens','teeth','vias'))
        html.append('<tr>'+''.join('<td>'+v+'</td>' for v in fields)+'</tr>')
    html.append('</table>')
    if result['after']['parity'] is None:
        html.append('<p>'+pair('Схема не проверена / Schematic not checked')+'</p>')
    else:
        html.append('<p>'+pair('Расхождения со схемой / Schematic differences')+' · '+str(result['after']['parity'])+'</p>')
    if (root/'result/footprint-source.json').exists():
        html.append('<p><a href="result/footprint-source.json">'+pair('Локальные копии с платы / Board-derived footprints')+'</a> · '+pair('Без сверки с оригиналом / Upstream not verified')+'</p>')
    applied={key for item in result['history'] if item['stage']=='cutouts' and item['status']=='accepted'
             for key in item['details']['approved']}
    for row in result['history']:
        for cut in row.get('cuts',[]):
            status='Применён / Applied' if cut['id'] in applied else 'Не применён / Not applied'
            html.append('<p>'+pair(status)+' · '+escape(cut['ref'])+' · '+escape(cut['layer'])+f" · {2*cut['r']:.3f} mm</p>"+'<img width="300" src="'+cut['image']+'">')
    (root/'index.html').write_text(page('\n'.join(html)),encoding='utf-8')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('board',type=Path)
    parser.add_argument('out',type=Path)
    parser.add_argument('--options',type=Path)
    parser.add_argument('--interactive',action='store_true')
    args=parser.parse_args()
    def confirm(cuts):
        send('preview',cuts=cuts)
        if not args.interactive:
            return []
        response=sys.stdin.readline()
        return json.loads(response) if response.strip() else []
    opts=json.loads(args.options.read_text()) if args.options else {}
    Finish(args.board.resolve(),args.out.resolve(),opts).run(confirm)


if __name__=='__main__':
    main()
