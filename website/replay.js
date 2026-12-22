'use strict';
const replayLabels={
  replayTitle:['81 SMDs to a routed board','От 81 SMD до разведённой платы','Von 81 SMDs zur Platine','从 81 个贴片元件到完成布线'],
  replayNote:['Real CLI run · 4 layers · 8 fixed positions','Реальный прогон CLI · 4 слоя · 8 фиксированных позиций','CLI-Lauf · 4 Lagen · 8 feste Positionen','命令行实测 · 4 层 · 8 个固定位置'],
  replayCheck:['0 opens · 0 DRC errors · 213 warnings','0 обрывов · 0 ошибок DRC · 213 предупреждений','0 offene Verbindungen · 0 DRC-Fehler · 213 Warnungen','0 处未连接 · 0 个 DRC 错误 · 213 条警告'],
  replayDetails:[
    'PCB Assist, 2026-12-22. We kept the USB port, buttons, mounting holes and marking. The CLI chose positions and angles for 81 parts, rotating 59. Seed 42 took 14 passes. KiCad found no schematic mismatches. Warnings cover text height (84), silkscreen over copper (56) and footprint libraries (73). We removed five local pours before rerouting. Review power and signal integrity before fabrication. The tray and timing are illustrative. Pads and traces follow the result.',
    'PCB Assist, 22.12.2026. На месте остались USB, кнопки, крепёжные отверстия и маркировка. Скрипт выбрал позиции и углы 81 детали, повернул 59. При seed 42 понадобилось 14 проходов. Расхождений со схемой нет. Предупреждения касаются высоты текста (84), шелкографии поверх меди (56) и библиотек посадочных мест (73). Перед переразводкой убрали пять локальных заливок. До производства нужно проверить питание и целостность сигналов. Лоток и темп анимации условные. Площадки и дорожки взяты из результата.',
    'PCB Assist, 22.12.2026. USB, Taster, Bohrungen und Markierung blieben fest. Das Skript platzierte 81 Bauteile und drehte 59 davon. Seed 42 brauchte 14 Durchläufe. Keine Abweichung vom Schaltplan. Warnungen betreffen Texthöhe (84), Siebdruck über Kupfer (56) und Bibliotheken (73). Vor dem Routing wurden fünf lokale Kupferflächen entfernt. Vor der Fertigung Stromversorgung und Signalintegrität prüfen. Ablage und Zeitablauf sind schematisch. Pads und Leiterbahnen stammen aus dem Ergebnis.',
    'PCB Assist，2026-12-22。USB 接口、按键、安装孔和标记保持原位。脚本自动放置了 81 个元件，其中 59 个发生旋转。种子 42，共 14 轮。与原理图一致。警告涉及文字高度（84）、丝印覆盖铜箔（56）及封装库（73）。重新布线前移除了 5 个局部覆铜区。生产前须检查供电和信号完整性。元件托盘和动画节奏为示意，焊盘和走线采用实际结果。'],
  placing:['Placement','Расстановка','Platzierung','布局'],
  routing:['Routing','Трассировка','Routing','布线'],
  done:['Connected','Связность','Verbunden','连通率'],
  playRun:['Play','Пуск','Start','播放'],pauseRun:['Pause','Пауза','Pause','暂停'],again:['Replay','Повтор','Nochmal','重播'],
  viasRun:['Vias','Переходы','Vias','过孔'],lengthRun:['Length, mm','Длина, мм','Länge, mm','长度 (mm)']
};

const replayLanguage=(()=>{
  const data=JSON.parse(document.getElementById('trellis-data').textContent);
  const canvas=document.getElementById('trellis');
  const c=canvas.getContext('2d'), bar=document.getElementById('timeline'), btn=document.getElementById('run');
  const clamp=n=>Math.min(1,Math.max(0,n));
  const ease=n=>n*n*(3-2*n);
  const label=key=>replayLabels[key][lang];
  let lang=0,frame=0,start=0;
  function dot(x,y,r,color){
    c.fillStyle=color;c.beginPath();c.arc(x,y,r,0,Math.PI*2);c.fill();
  }
  function part([x,y,angle,[l,t,r,b],pads],i,p){
    c.save();
    const tx=500+(i%9)*27,ty=149+Math.floor(i/9)*30;
    c.translate(tx+(240+(x-75)*8.6-tx)*p,ty+(240+(y-75)*8.6-ty)*p);
    c.rotate((1-p)*(angle>180?angle-360:angle)*Math.PI/180);
    const scale=8.6*p+(1-p)*Math.min(11,23/Math.max(r-l,b-t));
    c.scale(scale,scale);
    if(pads.length>1){
      c.fillStyle=p<1?'#19605a':'#10262e';c.strokeStyle='#678e8e';c.lineWidth=.09;
      c.fillRect(l-x,t-y,r-l,b-t);c.strokeRect(l-x,t-y,r-l,b-t);
    }
    for(const [u,v,w,h,a,drill] of pads){
      c.save();c.translate(u-x,v-y);c.rotate(-a*Math.PI/180);
      c.fillStyle='#ffce7d';
      if(drill){dot(0,0,w/2,'#aacbc3');dot(0,0,drill/2,'#08191c')}
      else c.fillRect(-w/2,-h/2,w,h);
      c.restore();
    }
    c.restore();
  }
  function draw(){
    const time=Number(bar.value)/1000, count=data.parts.length;
    const placed=clamp(time/.58), routed=clamp((time-.58)/.42);
    c.setTransform(2,0,0,2,0,0);c.clearRect(0,0,750,480);
    c.save();c.translate(240,240);c.scale(8.6,8.6);c.translate(-75,-75);
    c.beginPath();for(const [x,y] of data.outline)c.lineTo(x,y);
    c.closePath();c.fillStyle='#134b46';c.fill();c.strokeStyle='#67c7aa';c.lineWidth=.2;c.stroke();
    c.restore();
    data.fixed.forEach(f=>part(f,0,1));
    let done=0;
    data.parts.forEach((f,i)=>{
      const p=ease(clamp((placed*(count+10)-i)/11));
      if(p===1)done++;
      part(f,i,p);
    });
    c.save();c.translate(240,240);c.scale(8.6,8.6);c.translate(-75,-75);
    c.lineCap='round';
    const n=routed*data.tracks.length;
    for(let i=0;i<n;i++){
      const [layer,x,y,u,v,w]=data.tracks[i],k=Math.min(1,n-i);
      c.strokeStyle=layer==='F.Cu'?'#ff9663':layer==='B.Cu'?'#76baff':'#b7f990';
      c.lineWidth=w;c.beginPath();c.moveTo(x,y);c.lineTo(x+k*(u-x),y+k*(v-y));c.stroke();
    }
    for(const [x,y] of data.vias.slice(0,Math.floor(routed*data.vias.length))){
      dot(x,y,.275,'#ffd67c');dot(x,y,.15,'#092323');
    }
    c.restore();
    function metric(title,value,y){
      c.fillStyle='#a8c5c3';c.font='500 24px system-ui';c.fillText(label(title),490,y,235);
      c.fillStyle='#79f0d4';c.font='bold 42px monospace';c.fillText(value,490,y+50,230);
    }
    metric(time===1?'done':routed?'routing':'placing',time===1?'100%':routed?Math.floor(routed*100)+'%':done+' / '+count,55);
    if(placed===1){
      metric('lengthRun',data.mm.toLocaleString(['en','ru','de','zh'][lang]),198);
      metric('viasRun',data.vias.length,345);
    }
    btn.textContent=label(frame?'pauseRun':time===1?'again':'playRun');
  }
  function tick(now){
    bar.value=Math.min(1000,(now-start)/13);
    frame=bar.valueAsNumber<1000?requestAnimationFrame(tick):0;
    draw();
  }
  function stop(){cancelAnimationFrame(frame);frame=0;draw()}
  function play(){
    if(bar.valueAsNumber===1000)bar.value=0;
    start=performance.now()-bar.valueAsNumber*13;
    frame=requestAnimationFrame(tick);draw();
  }
  bar.oninput=stop;
  btn.onclick=()=>frame?stop():play();
  if(matchMedia('(prefers-reduced-motion: reduce)').matches)bar.value=1000;
  else new IntersectionObserver(([entry],observer)=>{
    if(entry.isIntersecting){observer.disconnect();if(!bar.valueAsNumber&&!frame)play()}
  }).observe(canvas);
  return i=>{lang=i;bar.ariaLabel=canvas.ariaLabel=label('replayTitle');draw()};
})();
