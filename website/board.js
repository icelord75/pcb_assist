// Illustrative PA-01, drawn locally. Density is sampled from its visible paths.
function drawBoard(canvas, heat, split) {
  const c = canvas.getContext('2d');
  const gold = '#ffcd78', mint = '#55e5b2', silk = '#b9edda';
  const bins = new Float32Array(30*20);
  c.clearRect(0,0,canvas.width,canvas.height);
  c.save();
  c.scale(2,2);
  function box(x,y,w,h,r,fill,stroke,lw=1) {
    c.beginPath(); c.roundRect(x,y,w,h,r);
    if(fill){ c.fillStyle=fill; c.fill(); }
    if(stroke){ c.lineWidth=lw;c.strokeStyle=stroke;c.stroke(); }
  }
  function dot(x,y,r,fill,stroke,w) { box(x-r,y-r,r*2,r*2,r,fill,stroke,w); }
  function text(s,x,y,size=12,color=silk) {
    c.font='bold '+size+'px monospace';c.fillStyle=color;c.fillText(s,x,y);
  }
  function line(points,color,width=3,count=false) {
    c.beginPath();c.strokeStyle=color;c.lineWidth=width;c.lineJoin=c.lineCap='round';
    c.moveTo(...points[0]);
    for(let i=1;i<points.length;i++){
      const [x,y]=points[i], [a,b]=points[i-1];
      c.lineTo(x,y);
      if(count){
        const n=Math.ceil(Math.hypot(x-a,y-b));
        for(let k=0;k<n;k++){
          const ix=Math.floor((a+(x-a)*k/n)/25),iy=Math.floor((b+(y-b)*k/n)/24);
          bins[iy*30+ix]+=width;
        }
      }
    }
    c.stroke();
  }
  function via(x,y){dot(x,y,4,'#08272d',gold,2)}
  function passive(x,y,vertical=false){
    c.save();c.translate(x,y);if(vertical)c.rotate(Math.PI/2);
    box(-15,-8,30,16,2,gold);box(-12,-7,24,14,2,'#e1e2cb');
    box(-7,-7,14,14,1,'#363d42');c.restore();
  }
  function ic(x,y,w,h,n){
    box(x-5,y-5,w+10,h+10,4,null,silk,1.5);
    for(let i=0;i<n;i++){
      const t=(i+.5)/n;
      for(let s of [-1,1]){
        const yy=y+h/2+s*(h/2+7),xx=x+w/2+s*(w/2+7);
        box(x+w*t-2.8,yy-10,5.6,20,1.2,gold);
        box(xx-10,y+h*t-2.8,20,5.6,1.2,gold);
        box(x+w*t-2,yy-6,4,12,1,'#dce5d9');
        box(xx-6,y+h*t-2,12,4,1,'#dce5d9');
      }
    }
    box(x,y+3,w,h,5,'#041e24');box(x,y,w,h,5,'#101f28','#657779',1.5);
    box(x+5,y+5,w-10,h-10,3,'#192831');dot(x+13,y+13,4,'#08171e','#526066');
  }
  // Screen-space targets around the board.
  for(const x of [26,724])for(const y of [23,457]){
    line([[x-6,y],[x+6,y]],'#87b3aa',1.4);line([[x,y-6],[x,y+6]],'#87b3aa',1.4);
  }
  box(50,37,650,413,27,'#061619');
  box(50,31,650,413,27,'#155149','#43aa90',2);
  c.save();c.clip();
  for(let y=44;y<444;y+=22)for(let x=64;x<700;x+=22)dot(x,y,1.25,'#27635b');
  c.save();
  c.beginPath();c.rect(0,0,heat?0:split*7.5,480);c.clip();
  c.globalAlpha=.58;
  c.setLineDash([4,6]);
  for(let i=0;i<12;i++){
    for(const bottom of [false,true]){
      line([[306+i*12,bottom?324:155],[144+i*42,bottom?408:67]],'#87afbf',1.6);
      line([[302,167+i*12],[85,116+i*19]],'#87afbf',1.5);
    }
  }
  c.restore();
  c.save();c.beginPath();c.rect(heat?0:split*7.5,0,750,480);c.clip();
  function track(points,tone=mint,w=3){line(points,tone,w,true)}
  for(let i=0;i<12;i++){
    for(let flip of [false,true]){
      const y=v=>flip?475-v:v;
      const x=306+i*12, end=144+i*42, l=140-Math.min(i,11-i)*10;
      const d=Math.sign(end-x)*Math.min(Math.abs(x-end)/2,16);
      track([[x,y(161)],[x,y(l+Math.abs(d))],[x+d,y(l)],[end-d,y(l)],[end,y(l-Math.abs(d))],[end,y(67)]],flip?'#44cea9':'#54e9bc',3.1);
    }
  }
  for(let k=0;k<7;k++){
    const x=184+k*10;
    track([[296,225+k*12],[x+25,225+k*12],[x,250+k*12],[x,310+k*9],[x+31,341+k*9],[292+k*10,341+k*9]],'#55c3f1',3);
    via(292+k*10,341+k*9);
  }
  for(let i=0;i<12;i++){
    const y=167+i*12,up=i<6,dy=(up?-1:1)*(48-Math.min(i,11-i)*5);
    const x=465+Math.min(i,11-i)*12;
    track([[448,y],[x,y],[x+Math.abs(dy),y+dy],[576,y+dy],[594,y+dy+(up?18:-18)],[660,y+dy+(up?18:-18)]],i%3===1?'#ffb558':mint,3.4);
    via(660,y+dy+(up?18:-18));
    const bx=218+Math.abs(i-6)*9;
    track([[302,y],[bx,y],[bx-32,y+(up?-32:32)],[130,y+(up?-32:32)]],mint,3);
    via(130,y+(up?-32:32));
  }
  for(let k=0;k<4;k++){
    track([[88,112+10*k],[160,112+10*k],[198,150+10*k],[198,226+10*k],[175,249+10*k],[104,249+10*k]],'#f4b764',3.5);
    track([[680-k*9,378],[680-k*9,311],[620-k*9,251],[620-k*9,152],[575-k*9,107],[484,107+k*9]],'#66bdf1',3);
  }
  c.restore();
  for(let y of [67,408]){
    for(let i=0;i<12;i++){
      const x=144+i*42;dot(x,y,13,'#102c2c',silk,1);
      dot(x,y,9,'#081d25',gold,5);
    }
    for(let x of [84,666])dot(x,y,17,'#081b22','#bdc9bd',6);
  }
  for(let y of [126,177,294,346]){
    dot(85,y,8,'#081921',gold,5);
    text(y<240?'IN':'IO',100,y+4,11);
  }
  ic(300,161,144,144,12);
  text('PCB',337,227,32,'#f0f4ed');text('ASSIST',337,250,21,'#89dec6');
  text('U1',284,146);text('PA–01',330,279,13,'#90a5a4');
  ic(536,194,72,72,6);text('U2',539,172);text('IO',559,238,21,'#afc5bf');
  for(let x of [165,206,247]){passive(x,128);passive(x,346)}
  for(let x of [485,519,553,587,621]){passive(x,146,true);passive(x,324,true)}
  for(let y of [194,222,250,278])passive(247,y);
  box(48,198,103,80,7,'#253a41',silk);
  box(45,203,96,70,4,'#c2d1cb','#829a9f',2);
  for(let y of [212,254])box(65,y,32,9,3,'#52666b');
  box(46,207,7,62,2,'#354852');text('USB',76,242,14,'#384e52');
  text('J1',105,191);text('C1',148,110);text('R4',603,125);
  for(const x of [509,538,567,596,625])dot(x,366,6,'#0d282c',gold,4);
  if(heat){
    c.fillStyle='#081f3099';c.fillRect(0,0,750,480);
    const max=Math.max(...bins);
    bins.forEach((v,i)=>{
      if(!v)return;
      const a=Math.sqrt(v/max);
      c.fillStyle='hsla('+(196-191*a)+',95%,55%,0.79)';
      c.fillRect(i%30*25,Math.floor(i/30)*24,24,23);
    });
  }
  c.restore();c.restore();
}
