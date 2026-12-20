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
