"""Offline locale controls for reports. Never interpret board strings as UI text."""
import base64
import hashlib
from html import escape
import json
from functools import lru_cache
from project_paths import ASSETS
from ui_language import catalog


@lru_cache(maxsize=1)
def words():
    return {**catalog(), **json.loads((ASSETS/'html-locales.json').read_text(encoding='utf-8'))}


def attribute(ru,en):
    return 'data-local="'+escape(json.dumps([ru,en,*words()[en]],ensure_ascii=False))+'"'


def tr(ru, en):
    """Emit a text-only label. Data next to a label is escaped by the caller."""
    return f'<span {attribute(ru,en)}>{escape(ru)}</span>'


def pair(value):
    ru, sep, en = value.partition(' / ')
    return tr(ru,en) if sep and en in words() else escape(value)


SCRIPT = """(()=>{
 const select=document.getElementById('pcb-lang'), root=document.documentElement;
 const languages=['ru','en','de','zh'];
 function apply(code){
   const i=languages.indexOf(code);
   select.value=code;
   root.lang=code==='zh'?'zh-Hans':code;
   document.querySelectorAll('[data-local]').forEach(node=>{
     const text=JSON.parse(node.dataset.local)[i];
     if(node.matches('input')) node.placeholder=text;
     else node.textContent=text;
   });
   document.querySelectorAll('a[href$=".html"],a[data-report]').forEach(link=>{
     link.dataset.report='';
     link.hash=code;
   });
   document.dispatchEvent(new Event('pcb-language'));
 }
 select.onchange=()=>{apply(select.value);location.hash=select.value};
 function fromHash(){
   const code=location.hash.slice(1).toLowerCase().split('-')[0];
   apply(languages.includes(code)?code:select.dataset.initial);
 }
 addEventListener('hashchange',fromHash);
 fromHash();
})();"""


def repeats_note(html):
    """Name repeated references above the part details. The template stays the same for other boards."""
    title = json.dumps(['Повторяющиеся обозначения','Repeated references',*words()['Repeated references']],
                       ensure_ascii=False)
    head,end,tail = html.rpartition('</script>')
    return head+"""{
 const row=document.createElement('p'),title="""+title+""";
 const some=(list,n)=>list.slice(0,n).map(safe).join(', ')+(list.length>n?' …':'');
 const write=()=>row.innerHTML='△ '+title[languages.indexOf(language)]+data.active.repeats.map(r=>
  '<br>'+safe(r.ref||'—')+' ×'+r.parts.length+' · '+some(r.parts,8)+(r.nets.length?' · '+some(r.nets,6):'')).join('');
 row.style.color='#ffae68';$('info').before(row);uiNodes.push(write);write();
}
"""+end+tail


def gaps_note(html):
    """Name the wide gaps that are lost, above the part details."""
    title = json.dumps(['Широкий зазор уменьшился','A wide gap has shrunk',*words()['A wide gap has shrunk']],ensure_ascii=False)
    head,end,tail = html.rpartition('</script>')
    return head+"""{
 const row=document.createElement('p'),title="""+title+""";
 const write=()=>row.innerHTML='△ '+title[languages.indexOf(language)]+data.active.gaps.map(g=>
  '<br>'+g.nets.map(safe).join(' ↔ ')+' · '+g.mm.toFixed(2)+' &lt; '+g.least.toFixed(2)+' mm').join('');
 row.style.color='#ffae68';$('info').before(row);uiNodes.push(write);write();
}
"""+end+tail


def pours_note(html):
    """Name above the part details the pieces of copper areas that the tracks have cut off for good, and the ties that are too narrow."""
    texts = {'left':('Заливка отрезана дорожками','Copper areas cut off by the tracks'),
             'narrow':('Заливка соединена слишком узкой дорожкой, проверьте ток','Copper areas joined with too narrow a track, check the current'),
             'failed':('Отрезанные куски заливки не проверены','Copper areas were not checked for cut off pieces')}
    titles = json.dumps({key:[ru,en,*words()[en]] for key,(ru,en) in texts.items()},ensure_ascii=False)
    head,end,tail = html.rpartition('</script>')
    return head+"""{
 const titles="""+titles+""",pours=data.active.widths.router.pours,rows={left:pours.left,narrow:pours.tied.filter(p=>p.narrow),failed:pours.failed?[pours.failed]:[]};
 for(const [key,cut] of Object.entries(rows))if(cut.length){
  const row=document.createElement('p');
  const write=()=>row.innerHTML='△ '+titles[key][languages.indexOf(language)]+cut.slice(0,12).map(p=>'<br>'+(p.net===undefined?safe(p):
   safe(p.net)+' · '+p.layers.map(safe).join(' + ')+' · '+p.mm2.toFixed(0)+' mm²'+(key=='narrow'?' · '+p.width_mm+' mm':' · '+safe(p.why)))).join('')+(cut.length>12?'<br>…':'');
  row.style.color='#ffae68';$('info').before(row);uiNodes.push(write);write();
 }
}
"""+end+tail


def side_note(html):
    """Name above the part details that the single side of the board was not enough for its tracks."""
    en = 'One side was not enough, the board is routed on both. Vias: '
    title = json.dumps(['На одной стороне не получилось, разведено на двух. Переходных: ',en,*words()[en]],ensure_ascii=False)
    head,end,tail = html.rpartition('</script>')
    return head+"""{
 const title="""+title+""",row=document.createElement('p'),write=()=>row.textContent='△ '+title[languages.indexOf(language)]+data.active.vias.length;
 row.style.color='#ffae68';$('info').before(row);uiNodes.push(write);write();
}
"""+end+tail


def limit_note(html):
    """Say above the part details that KiCad has cut a list of findings."""
    title = json.dumps([[ru,en,*words()[en]] for ru,en in (('Возможен лимит выдачи KiCad','KiCad listing may be capped'),
                        ('Ошибки дорожек тоже могут быть скрыты','Errors of tracks may be hidden as well'))],ensure_ascii=False)
    head,end,tail = html.rpartition('</script>')
    return head+"""{
 const row=document.createElement('p'),title="""+title+""",cut=data.active.drc.limited;
 const write=()=>{const i=languages.indexOf(language);
  row.innerHTML='△ '+title[0][i]+' · '+cut.types.map(safe).join(', ')+(cut.hidden.length?' · '+title[1][i]:'')};
 row.style.color='#ffae68';$('info').before(row);uiNodes.push(write);write();
}
"""+end+tail


def page(html, lang='RU', *, restricted=False):
    lang = lang.lower()
    if lang not in ('ru','en','de','zh'):
        lang = 'ru'
    if restricted:
        digest = base64.b64encode(hashlib.sha256(SCRIPT.encode()).digest()).decode()
        html = html.replace("default-src 'none';",f"default-src 'none';script-src 'sha256-{digest}';",1)
    picker = (f'<div style="text-align:right;margin:0 0 10px"><select aria-label="Language" '
              f'id="pcb-lang" data-initial="{lang}" style="font:15px system-ui;padding:6px;'
              'background:#153348;color:white;border:1px solid #4e7784;border-radius:6px">'
              '<option value="ru">Русский</option><option value="en">English</option>'
              '<option value="de">Deutsch</option><option value="zh">简体中文</option></select></div>')
    # After the stylesheet, outside tables and before the first report element.
    if '</style>' not in html:
        raise ValueError('Missing report stylesheet')
    html = html.replace('</style>', '</style>'+picker, 1)
    return html.removesuffix('</html>')+'<script>'+SCRIPT+'</script></html>'
