'use strict';
const languages = ['en','ru','de','zh'];
const strings = {
  ...lessonLabels, ...replayLabels,
  demo:['Demo','Демо','Demo','演示'],
  lab:['Try it in your browser','Попробовать в браузере','Im Browser testen','在线体验'],
  download:['Download','Скачать','Download','下载'],
  title:['PCB routing','Разводка плат','PCB-Routing','PCB 布线'],
  accent:['for KiCad','для KiCad','für KiCad','适用于 KiCad'],
  lead:['Watch 81 SMD parts move from the tray onto a four-layer board. Then follow the traces and check the result in KiCad.',
        'Сначала 81 SMD-компонент за контуром. Затем автоматическая расстановка, повороты и трассировка четырёхслойной платы. Посмотрите весь путь до проверки в KiCad.',
        '81 SMD-Bauteile wandern aus der Ablage auf eine vierlagige Platine. Verfolge die automatische Platzierung, das Routing und die Prüfung in KiCad.',
        '看 81 个贴片元件如何从板框外自动移入四层板，旋转就位，再完成布线和 KiCad 检查。'],
  trailer:['Trailer','Трейлер','Trailer','预告片'],
  compare:['Compare','Сравнение','Vergleich','对比'],
  heat:['Trace density','Плотность трасс','Leiterbahndichte','走线密度'],
  before:['Before','До','Vorher','之前'],after:['After','После','Nachher','之后'],
  drag:['Drag to compare','Сдвиньте разделитель','Regler verschieben','拖动滑块对比'],
  low:['Low','Низкая','Gering','低'],high:['High','Высокая','Hoch','高'],
  browser:['Hands-on · No install','Демо · Без установки','Demo · Ohne Installation','互动演示 · 无需安装'],
  explain:['PA–01 illustrates routing and local trace density. Explore a real two-layer voltage divider below. Routing runs in the desktop app.',
           'На иллюстрации PA–01 можно сравнить разводку и оценить плотность дорожек. Ниже — реальный двухслойный делитель напряжения. Сама трассировка выполняется в приложении.',
           'Die Grafik PA–01 zeigt das Routing und die lokale Leiterbahndichte. Unten kannst du einen echten zweilagigen Spannungsteiler untersuchen. Das Routing läuft in der Desktop-App.',
           'PA–01 示意图展示布线前后对比和局部走线密度。下方可查看真实的双层分压器电路板。实际布线在桌面应用中完成。'],
  report:['Explore the board','Посмотреть плату','Platine erkunden','查看电路板'],
  drc:['Select a net, flip the board and inspect the KiCad report. Five open connections became zero, with no DRC errors.',
       'Выберите цепь, переверните плату и изучите отчёт KiCad. Из пяти обрывов не осталось ни одного. Ошибок DRC нет.',
       'Wähle ein Netz, drehe die Platine um und prüfe den KiCad-Bericht. Alle fünf Verbindungen sind hergestellt, ohne DRC-Fehler.',
       '选择网络、翻转电路板并查看 KiCad 报告。5 处未连接项全部布通，DRC 错误为零。'],
  solder:['Solder step by step','Паять по шагам','Schritt für Schritt löten','分步焊接'],
  steps:['Locate each part and mark it as fitted. Your progress stays in this browser.',
         'Найдите деталь на плате и отметьте её как установленную. Прогресс сохраняется в этом браузере.',
         'Finde jedes Bauteil und markiere es als bestückt. Dein Fortschritt bleibt in diesem Browser.',
         '定位元件并标记为已安装。进度保存在当前浏览器中。'],
  guide:['Watch the guide','Видеоруководство','Videoanleitung','视频教程'],
  chapters:['18 chapters in 41 minutes on YouTube. Follow the process from installation to fabrication.',
            '18 глав за 41 минуту на YouTube. Пройдите весь путь от установки до подготовки к производству.',
            '18 Kapitel in 41 Minuten auf YouTube. Von der Installation bis zur Vorbereitung der Fertigung.',
            'YouTube 上的 18 章教程，全长 41 分钟。从安装软件到准备生产文件。'],
  versions:['Requires KiCad 10. Packages include English and Russian. Source builds also include German and Simplified Chinese. Windows packages are unsigned.',
            'Требуется KiCad 10. В пакетах доступны русский и английский. В исходниках есть также немецкий и упрощённый китайский. Сборки Windows без цифровой подписи.',
            'KiCad 10 erforderlich. Die Pakete enthalten Englisch und Russisch. Der Quellcode unterstützt auch Deutsch und vereinfachtes Chinesisch. Die Windows-Pakete sind unsigniert.',
            '需要 KiCad 10。安装包支持英语和俄语，源码版还支持德语和简体中文。Windows 软件包未经数字签名。'],
  docs:['Installation guide ↗','Инструкция по установке ↗','Installationsanleitung ↗','安装指南 ↗'],
  close:['Close','Закрыть','Schließen','关闭'],
  lang:['Language','Язык','Sprache','语言']
};
const $=s=>document.querySelector(s);
const repo='https://github.com/icelord75/pcb_assist';
const player=$('video'), modal=$('#movie'), slider=$('#slider');
function localize(code){
  const i=languages.indexOf(code);
  document.documentElement.lang=code==='zh'?'zh-Hans':code;
  $('#lang').value=code;
  for(const n of document.querySelectorAll('[data-t]'))n.textContent=strings[n.dataset.t][i];
  document.title='PCB Assist · '+strings.title[i]+' '+strings.accent[i];
  $('#lang').ariaLabel=strings.lang[i];
  $('#movie button').ariaLabel=strings.close[i];
  $('#slider').ariaLabel=strings.drag[i];
  $('#board').ariaLabel='PA–01 · '+strings.compare[i]+' / '+strings.heat[i];
  $('#video').href='https://youtu.be/'+['qaHU3awlMLg','7cOzL9xGvRI','5PxOMhJqsL0','lwwNzAFbDik'][i];
  $('#docs').href=repo+'/blob/main/README'+['','.ru','.de','.zh-CN'][i]+'.md';
  $('#report').href='report.html#'+code;
  $('#solder').href='soldering/solder.html?board=demo/divider.solder.js#'+code;
  showLesson(i);
  replayLanguage(i);
  player.src='video-guide/trailers/'+(code==='zh'?'zh-Hans':code)+'.mp4';
}
function pickLanguage(){
  let saved;
  try{saved=localStorage.getItem('pcb-assist:lang')}catch{}
  return [new URL(location.href).searchParams.get('lang'),saved,navigator.language.split('-')[0],'en'].find(x=>languages.includes(x));
}
$('#lang').onchange=e=>{
  const lang=e.target.value;
  localize(lang);
  try{localStorage.setItem('pcb-assist:lang',lang)}catch{}
  const url=new URL(location.href);
  url.searchParams.set('lang',lang);
  history.replaceState(null,'',url);
};
localize(pickLanguage());
for(const n of document.querySelectorAll('[data-file]'))
  n.href=repo+'/releases/download/v0.1.0/PCB-Assist-0.1.0-'+n.dataset.file;
$('#play').onclick=()=>{modal.showModal();player.play().catch(()=>{});};
modal.onclose=()=>player.pause();
modal.onclick=e=>{if(e.target===modal)modal.close()};
for(let i=0;i<54;i++){
  const a=4+Math.abs(Math.sin(i*.39)*Math.cos(i*.125))*36;
  const bar=document.createElementNS('http://www.w3.org/2000/svg','path');
  bar.setAttribute('d','M'+(i*6)+' '+(60-a)+'v'+2*a);
  $('#signal').append(bar);
}
let heat=false;
function render(){
  $('#divider').style.left=slider.value+'%';
  drawBoard($('#board'),heat,Number(slider.value));
}
for(const btn of document.querySelectorAll('[data-mode]'))btn.onclick=()=>{
  heat=btn.dataset.mode==='heat';
  for(const other of document.querySelectorAll('[data-mode]'))other.setAttribute('aria-pressed',String(btn===other));
  $('#divider').hidden=slider.hidden=$('#comparison').hidden=heat;
  $('#density').hidden=!heat;
  render();
};
slider.oninput=render;
render();
