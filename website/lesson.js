'use strict';
const lessonLabels={
  first:['First PCB in five minutes','Первая плата за пять минут','Die erste Platine in fünf Minuten','五分钟完成第一块电路板'],
  tutorial:['DIY · Guided project','DIY · Практикум','DIY · Praxisprojekt','DIY · 动手实践'],
  requires:[
    'Follow along with KiCad 10 and PCB Assist installed. Replay the saved route below. The four parts are already in place.',
    'Для занятия установите KiCad 10 и PCB Assist заранее. Ниже можно посмотреть запись результата трассировки. Все четыре детали уже на местах.',
    'Installiere zuerst KiCad 10 und PCB Assist. Spiele unten das gespeicherte Routing ab. Die vier Teile sind bereits platziert.',
    '请提前安装 KiCad 10 和 PCB Assist。下方可回放已保存的布线结果。四个元件已放置好。'],
  previous:['Back','Назад','Zurück','上一步'],
  restart:['Start over','Сначала','Von vorn','重新开始'],
  all:['All nets','Все цепи','Alle Netze','全部网络'],
  animate:['▶ Show routing','▶ Показать разводку','▶ Routing zeigen','▶ 显示布线']
};
const lessons=[
  [
    ['Open a copy','Откройте копию','Kopie öffnen','打开副本'],
    ['In PCB Assist choose Demos → Divider · placement and routing → Open copy. Pick the first example, the rectangular board.',
     'В PCB Assist выберите «Демо» → «Делитель · расстановка и трассировка» → «Открыть копию». Нужен первый пример с прямоугольной платой.',
     'Wähle in PCB Assist Demos → Spannungsteiler · Platzieren und Routen → Kopie öffnen. Nimm das erste Beispiel mit rechteckiger Platine.',
     '在 PCB Assist 中选择“演示 → 分压器 · 放置与布线 → 打开副本”。请选择第一个矩形板示例。'],
    ['Version 0.1.0 offers EN and RU. Each demo opens in its own folder.',
     'В версии 0.1.0 есть русский и английский. Для каждой копии создаётся отдельная папка.',
     'Version 0.1.0 hat nur EN und RU. Auf Englisch wähle Demos → Divider · placement and routing → Open copy.',
     '0.1.0 版本只有英语和俄语。英文界面请选择 Demos → Divider · placement and routing → Open copy。']
  ],[
    ['Keep the four parts in place','Оставьте детали на местах','Positionen beibehalten','保持四个元件的位置'],
    ['Find input J1, two 10 kΩ resistors R1 and R2 and the 100 nF capacitor C1. Turn Placement off so the layout matches this example.',
     'Найдите вход J1, два резистора R1 и R2 по 10 кОм и конденсатор C1 на 100 нФ. Снимите галочку «Расстановка», чтобы сохранить позиции как в примере.',
     'Suche J1, die beiden 10-kΩ-Widerstände R1 und R2 und C1 mit 100 nF. Schalte Platzierung (Placement) aus, damit die Positionen dem Beispiel entsprechen.',
     '找到输入端 J1、两个 10 kΩ 电阻 R1 和 R2 以及 100 nF 电容 C1。取消勾选“元件放置”（Placement），使位置与示例一致。'],
    ['Select MID below the illustration. It connects R1 to R2 and is the divider output.',
     'Выберите MID под рисунком. Это выход делителя между R1 и R2.',
     'Wähle MID unter der Grafik. Dieser Ausgang des Spannungsteilers verbindet R1 und R2.',
     '点击图下的 MID。它连接 R1 和 R2，是分压器的输出端。']
  ],[
    ['Route the board','Запустите трассировку','Routing starten','开始布线'],
    ['Enable Routing, leave Optimize copper off and set Router seed to 7. Click Run and wait for the KiCad checks to finish.',
     'Включите «Трассировка», оставьте «Оптимизация меди» выключенной. В поле «Seed поиска» укажите 7. Нажмите «Запустить» и дождитесь окончания проверок KiCad.',
     'Aktiviere Routing und lass Kupfer optimieren (Optimize copper) aus. Setze Startwert (Router seed) auf 7. Klicke auf Start (Run) und warte auf die KiCad-Prüfungen.',
     '勾选“布线”（Routing），关闭“优化铜箔”（Optimize copper）。将“随机种子”（Router seed）设为 7，点击“运行”（Run），等待 KiCad 检查完成。'],
    ['Select RET to see the via between the top (orange) and bottom (blue) tracks. The browser displays a saved run.',
     'Нажмите RET и найдите переход между верхней оранжевой и нижней синей дорожками. Здесь показан сохранённый результат.',
     'Wähle RET und finde das Via zwischen Oberseite (orange) und Unterseite (blau). Hier siehst du einen gespeicherten Lauf.',
     '点击 RET，找到顶层（橙色）和底层（蓝色）走线之间的过孔。此处显示的是已保存的运行结果。']
  ],[
    ['Check the result','Проверьте результат','Ergebnis prüfen','核对结果'],
    ['Open HTML report. Compare Before and After. Five open connections should become zero. Look for zero DRC errors and zero schematic mismatches.',
     'Откройте «HTML-отчёт». Сравните «До» и «После». Было пять обрывов, должно стать ноль. Проверьте, что ошибок DRC и расхождений со схемой тоже нет.',
     'Öffne den HTML-Bericht (HTML report). Vergleiche Vorher und Nachher. Aus fünf offenen Verbindungen sollten null werden. Prüfe auch DRC-Fehler und Schaltplanabweichungen.',
     '打开“HTML 报告”（HTML report），比较布线前后。未连接项应从 5 降到 0。确认 DRC 错误和原理图差异也为零。'],
    ['The desktop profile flags C1. Its first pad is over 4 mm from J1 pin 1. The sample report checks routing only. Investigate any differences before continuing.',
     'Профиль приложения отмечает C1. От первой площадки C1 до первого вывода J1 больше допустимых по профилю 4 мм. В отчёте по ссылке проверена только разводка. Разберите расхождения до продолжения.',
     'Das Desktop-Profil markiert C1. Pad 1 liegt weiter als die erlaubten 4 mm von J1.1 entfernt. Der Beispielbericht prüft nur das Routing. Kläre Abweichungen vor dem nächsten Schritt.',
     '桌面配置会提示 C1 的第一个焊盘距 J1 的 1 脚超过规定的 4 mm。下方示例报告只检查布线。请先查明差异再继续。']
  ],[
    ['Try the soldering guide','Попробуйте помощник по пайке','Lötassistent ausprobieren','试用焊接助手'],
    ['Choose Open in KiCad to inspect the copy. Open the practice guide below, find R1 and R2 and mark a part as fitted. Use the arrows to move between parts.',
     'Нажмите «Открыть в KiCad» и осмотрите копию. Откройте учебный помощник по ссылке ниже, найдите R1 и R2 и отметьте деталь как установленную. Стрелки переключают шаги.',
     'Prüfe die Kopie mit In KiCad öffnen (Open in KiCad). Öffne unten die Lötübung, finde R1 und R2 und markiere ein Bauteil als bestückt. Wechsle mit den Pfeilen weiter.',
     '点击“在 KiCad 中打开”（Open in KiCad）查看副本。打开下方焊接练习，找到 R1 和 R2，标记一个元件为已安装。用箭头切换步骤。'],
    ['This is a training board. Before ordering a real board, review component placement, clearances and fabrication rules.',
     'Это учебный пример. Перед заказом реальной платы проверьте расстановку, зазоры и требования завода.',
     'Das ist eine Übungsplatine. Prüfe vor einer Bestellung Platzierung, Abstände und Fertigungsregeln.',
     '这是练习板。实际下单前请检查元件布局、间距和生产规则。']
  ],[
    ['Lesson complete','Урок пройден','Übung abgeschlossen','教程已完成'],
    ['You have followed a saved project through routing, inspection and assembly. Next, try the second demo with arcs and a cutout.',
     'Вы прошли путь от проекта до проверки разводки и сборки. Теперь попробуйте второй пример с дугами и вырезом.',
     'Du hast Routing, Prüfung und Montage kennengelernt. Probiere als Nächstes die zweite Demo mit Bögen und Ausschnitt.',
     '你已体验了布线、检查和装配。接下来可尝试带圆弧和开槽的第二个示例。'],
    ['Progress is local to this browser.','Прогресс хранится в этом браузере.','Dein Fortschritt bleibt in diesem Browser.','进度保存在此浏览器中。']
  ]
];
const lessonKey='pcb-assist:divider:v1';
let step=0, locale=0, focusNet='';
try {
  const saved=Number(localStorage.getItem(lessonKey));
  if(Number.isInteger(saved)&&saved>=0&&saved<=5)step=saved;
} catch {}
function showLesson(i){
  locale=i;
  const [title,body,note]=lessons[step];
  $('#lesson-title').textContent=title[i];
  $('#instruction').textContent=body[i];
  $('#tip').textContent=note[i];
  $('#lesson-progress').value=step;
  $('#lesson-progress').ariaLabel=lessonLabels.first[i];
  $('#counter').textContent=[['Step','Шаг','Schritt','步骤'][i],Math.min(step+1,5),'/ 5'].join(' ');
  $('#previous').disabled=step===0;
  $('#forward').hidden=step===5;
  $('#forward').textContent=(step===4?['Finish','Завершить','Abschließen','完成']:['Next','Далее','Weiter','下一步'])[i]+' →';
  const link=$('#lesson-open');
  link.hidden=step<3;
  link.href=$(step===3?'#report':'#solder').getAttribute('href');
  link.textContent=strings[step===3?'report':'solder'][i]+' ↗';
  $('#stage-info').textContent=step===0?['Illustration','Иллюстрация','Illustration','示意图'][i]:
    step===1?strings.before[i]:strings.after[i]+' · Grid 2';
  $('#assemble').hidden=step!==0;
  $('#nets').hidden=step===0;
  drawLesson(false);
}
function advance(to){
  step=to;
  focusNet='';
  try {localStorage.setItem(lessonKey,String(step))} catch {}
  showLesson(locale);
}

const geometry=JSON.parse(document.getElementById('geometry').textContent);
const svg=document.getElementById('lesson-board');
const x=v=>(v-100)*20, y=v=>(v-50)*20;
function shape(type,attrs,text){
  const el=document.createElementNS('http://www.w3.org/2000/svg',type);
  for(const [k,v] of Object.entries(attrs)) el.setAttribute(k,v);
  if(text) el.textContent=text;
  svg.append(el);
  return el;
}
function drawLesson(replay){
  svg.replaceChildren();
  svg.dataset.focus=focusNet;
  document.querySelectorAll('#nets button').forEach(button=>{
    button.setAttribute('aria-pressed',String(button.dataset.net===focusNet));
  });
  shape('rect',{width:400,height:280,rx:5,fill:'#145347',stroke:'#4dbb98','stroke-width':2});
  const opacity=net=>!focusNet||net===focusNet?1:.22;
  if(step>=2||replay){
    geometry.traces.forEach(([net,layer,a,b,d,e,width],i)=>{
      const trace=shape('line',{x1:x(a),y1:y(b),x2:x(d),y2:y(e),stroke:layer==='F.Cu'?'#ffae52':'#67baff',
        'stroke-linecap':'round','stroke-width':width*20,opacity:opacity(net),pathLength:1});
      if(replay&&!matchMedia('(prefers-reduced-motion: reduce)').matches){
        trace.style.strokeDasharray='1';
        trace.animate([{strokeDashoffset:1},{strokeDashoffset:0}],{duration:400,delay:i*140,fill:'both'});
      }
    });
    for(const [net,a,b] of geometry.vias)
      shape('circle',{cx:x(a),cy:y(b),r:5,stroke:'#ffd692','stroke-width':4,fill:'#102b2d',opacity:opacity(net)});
  }
  for(const [ref,part] of Object.entries(geometry.parts)){
    const [cx,cy]=part.xy;
    const selected=step===3&&['C1','J1'].includes(ref);
    const [l,t,r,b]=part.box;
    shape('rect',{x:x(l),y:y(t),width:(r-l)*20,height:(b-t)*20,rx:4,fill:'none',stroke:selected?'#ffdf78':'#a8d5c6','stroke-width':selected?3:1});
    for(const [,net,a,b,w,h] of part.pads){
      shape('rect',{x:x(a)-w*10,y:y(b)-h*10,width:w*20,height:h*20,rx:3,fill:'#ffdb8b',opacity:opacity(net)});
      if(ref==='J1')shape('circle',{cx:x(a),cy:y(b),r:10,fill:'#102b2d'});
    }
    if(step>=4&&ref!=='J1')
      shape('rect',{x:x(cx)-13,y:y(cy)-9,width:26,height:18,rx:2,fill:ref==='C1'?'#c28349':'#0c2227',stroke:'#e0dfbf'});
    shape('text',{x:x(cx),y:y(t)-9,fill:'#edfff8','text-anchor':'middle'},ref);
  }
  shape('text',{x:20,y:244,fill:'#a6d9c7','font-size':13},'R1 · R2   10 kΩ');
  shape('text',{x:20,y:263,fill:'#a6d9c7','font-size':13},'C1        100 nF');
}
document.getElementById('assemble').onclick=()=>drawLesson(true);
document.getElementById('forward').onclick=()=>advance(Math.min(step+1,5));
document.getElementById('previous').onclick=()=>advance(Math.max(step-1,0));
document.getElementById('restart').onclick=()=>advance(0);
document.querySelectorAll('#nets button').forEach(button=>{
  button.onclick=()=>{focusNet=button.dataset.net;drawLesson(false)};
});
