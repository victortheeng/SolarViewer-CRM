/* V610 Silk background (style of the "Lucent" reference) with the interactions of the "Aurora Login" demo.
   - CRM: tinted by the accent colour, subtle (colour lives in highlights, not in the whole cloth)
   - Login and public pages: always purple
   - Mouse bends the folds, typing sends a wave, clicks on the empty background shoot a star (login/public)
   - svSilk.storm()/flash()/hold() drive the login feedback (fx-auth.js)
   Low resolution + CSS upscale; pauses when the tab is hidden; one still frame with "Reduzir animações". */
(function(){
  const VS='attribute vec2 p;void main(){gl_Position=vec4(p,0.,1.);}';
  const FS=`precision mediump float;
uniform vec2 r;uniform float t;uniform vec3 acc;uniform float light;uniform vec2 mo;uniform float ms;uniform float pulse;uniform float tone;uniform float flash;uniform float vivid;uniform vec4 bg;
vec2 M;
float h(vec2 q){
  vec2 d=q-M;float k=exp(-dot(d,d)*1.4)*ms;
  vec2 w=q+vec2(sin(q.y*1.25+t*.10),sin(q.x*1.05-t*.08))*.65+d*k*.55;
  w+=vec2(sin(w.y*2.1-t*.05),sin(w.x*1.7+t*.07))*.18;
  float wave=pulse*sin((q.y+q.x*.3)*5.+t*6.)*.12;
  return sin(w.x*2.0+w.y*1.15)*.55+sin(-w.x*1.05+w.y*2.6+t*.06)*.32+sin((w.x+w.y)*4.4+t*.09)*.07+wave;
}
void main(){
  vec2 uv=gl_FragCoord.xy/r;vec2 asp=vec2(r.x/r.y,1.);
  vec2 q=(uv-.5)*asp*2.9+(mo-.5)*asp*.18;M=(mo-.5)*asp*2.9;
  vec3 ac=acc/max(max(acc.r,acc.g),max(acc.b,.001));
  ac=mix(ac,vec3(1.,.28,.24),tone);
  float e=.01;
  vec3 n=normalize(vec3(h(q-vec2(e,0.))-h(q+vec2(e,0.)),h(q-vec2(0.,e))-h(q+vec2(0.,e)),e*3.2));
  vec3 L=normalize(vec3(-.45,.65,.6));vec3 V=vec3(0.,0.,1.);
  float dif=clamp(dot(n,L),0.,1.);
  float rv=clamp(dot(reflect(-L,n),V),0.,1.);float spec=min(pow(rv,7.)*.55+pow(rv,40.)*.6,.9);
  float sheen=pow(1.-abs(n.z),2.)*.6;
  vec3 col;
  if(light>.5){
    vec3 base=mix(vec3(.90,.91,.93),ac,.09);
    col=base*(.74+.30*dif)+vec3(1.)*spec*.34+ac*sheen*.08;
    col=mix(col,vec3(.97),.25*(1.-uv.y));
  }else{
    vec3 base=mix(vec3(.030,.032,.040),ac*mix(.26,.30,vivid),mix(.24,.42,vivid)+tone*.45);
    col=base*(mix(.52,.36,vivid)+mix(1.2,1.3,vivid)*dif*dif)+mix(ac,vec3(1.),mix(.74,.62,vivid))*spec*mix(.36,.42,vivid)+ac*sheen*mix(.07,.11,vivid);
    col*=.78+.30*smoothstep(0.,1.,uv.y);
  }
  /* cor do fundo escolhida em Aparência: a luz passa por cima dela */
  if(bg.a>.5)col=light>.5?min(bg.rgb*col/.9,1.):bg.rgb+max(col-.045,0.)*(1.-bg.rgb);
  col=mix(col,vec3(1.,.97,1.),flash*.55)+ac*flash*.25;
  gl_FragColor=vec4(col,1.);
}`;
  const PURPLE=[139/255,92/255,246/255];
  let cv,gl,u={},raf=0,last=0,acc=PURPLE.slice(),isLight=false,running=false,mode='off';
  let bgc=null;
  let mx=.5,my=.5,tx=.5,ty=.5,mStr=0,mStrT=0,pulse=0,tone=0,toneT=0,flash=0,flashT=0,hold=false;
  const reduce={get matches(){try{return localStorage.getItem('sv-motion')==='reduced'}catch{return false}}};
  function readAccent(){
    isLight=mode==='crm'&&!hold&&document.documentElement.dataset.theme==='light';
    bgc=null;if(mode!=='crm'||hold){acc=PURPLE.slice();return}
    const cs=getComputedStyle(document.documentElement),b=cs.getPropertyValue('--sv-bgc-rgb').trim().split(',').map(Number);
    if(b.length===3&&b.every(n=>n>=0))bgc=b.map(n=>n/255);
    const v=cs.getPropertyValue('--accent-rgb').trim().split(',').map(Number);
    if(v.length===3&&v.every(n=>n>=0))acc=v.map(n=>n/255);
  }
  function setup(){
    cv=document.createElement('canvas');cv.id='sv-silk';cv.setAttribute('aria-hidden','true');
    gl=cv.getContext('webgl',{antialias:false,alpha:false,premultipliedAlpha:false,preserveDrawingBuffer:true,powerPreference:'low-power'});
    if(!gl){document.documentElement.classList.add('sv-no-silk');cv=null;gl=null;return false}
    const sh=(type,src)=>{const s=gl.createShader(type);gl.shaderSource(s,src);gl.compileShader(s);return s};
    const pr=gl.createProgram();gl.attachShader(pr,sh(gl.VERTEX_SHADER,VS));gl.attachShader(pr,sh(gl.FRAGMENT_SHADER,FS));gl.linkProgram(pr);
    if(!gl.getProgramParameter(pr,gl.LINK_STATUS)){document.documentElement.classList.add('sv-no-silk');cv=null;gl=null;return false}
    gl.useProgram(pr);
    const b=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,b);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),gl.STATIC_DRAW);
    const loc=gl.getAttribLocation(pr,'p');gl.enableVertexAttribArray(loc);gl.vertexAttribPointer(loc,2,gl.FLOAT,false,0,0);
    for(const k of ['r','t','acc','light','mo','ms','pulse','tone','flash','vivid','bg'])u[k]=gl.getUniformLocation(pr,k);
    document.body.prepend(cv);resize();
    cv.addEventListener('webglcontextlost',ev=>{ev.preventDefault();stop();document.documentElement.classList.add('sv-no-silk');cv.style.visibility='hidden'});
    cv.addEventListener('webglcontextrestored',()=>{cv.remove();cv=null;gl=null;u={};document.documentElement.classList.remove('sv-no-silk');sync()},{once:true});

    return true;
  }
  addEventListener('resize',resize);
  new MutationObserver(()=>{readAccent();if(!running&&cv&&cv.style.display!=='none')draw(20000)}).observe(document.documentElement,{attributes:true,attributeFilter:['style','data-theme','class']});
  function resize(){if(!cv||!gl||gl.isContextLost())return;const s=innerWidth<=900?.22:.34;
    const w=Math.max(160,innerWidth*s|0),h=Math.max(90,innerHeight*s|0);
    if(cv.width!==w||cv.height!==h){cv.width=w;cv.height=h;gl.viewport(0,0,w,h);readAccent();draw(last||performance.now())}}
  function draw(ms){
    if(!cv||!gl||gl.isContextLost())return;
    mx+=(tx-mx)*.06;my+=(ty-my)*.06;mStr+=(mStrT-mStr)*.05;mStrT*=.985;
    pulse*=.965;tone+=(toneT-tone)*.08;flash+=(flashT-flash)*.08;
    gl.uniform2f(u.r,cv.width,cv.height);gl.uniform1f(u.t,ms/1000);
    gl.uniform3f(u.acc,acc[0],acc[1],acc[2]);gl.uniform1f(u.light,isLight?1:0);
    gl.uniform2f(u.mo,mx,1-my);gl.uniform1f(u.ms,mStr);gl.uniform1f(u.pulse,pulse);gl.uniform1f(u.tone,tone);gl.uniform1f(u.flash,flash);gl.uniform1f(u.vivid,mode==='crm'&&!hold?0:1);gl.uniform4f(u.bg,...(bgc||[0,0,0]),bgc?1:0);
    gl.drawArrays(gl.TRIANGLES,0,3);
  }
  function loop(ms){raf=requestAnimationFrame(loop);
    // The modal keeps a stable, already-rendered backdrop; no repaint behind a form.
    if(mode==='crm'&&!hold&&document.querySelector('#modal .modal-box'))return;
    if(ms-last<(innerWidth<=900?40:33))return;last=ms;draw(ms)}
  /* V700 item 39: fundo seda animada, seda parada ou liso (só dentro do CRM) */
  const bgPref=()=>{try{return localStorage.getItem('sv-bg')||'silk'}catch{return 'silk'}};
  function start(){if(running||!gl||gl.isContextLost())return;if(reduce.matches||(mode==='crm'&&!hold&&bgPref()==='still')){draw(20000);return}running=true;draw(last||performance.now());raf=requestAnimationFrame(loop)}
  function stop(){running=false;cancelAnimationFrame(raf)}

  /* ---------- Shooting stars + glitter (login and public pages) ---------- */
  let sc=null,sx=null,stars=[],dust=[],sparks=[],rings=[],sraf=0;
  function starsOn(on){
    if(on&&!sc){sc=document.createElement('canvas');sc.id='sv-sky';sc.setAttribute('aria-hidden','true');document.body.prepend(sc);sx=sc.getContext('2d');sizeSky();
      for(let i=0;i<70;i++)dust.push({x:Math.random(),y:Math.random(),s:Math.random()*1.4+.4,p:Math.random()*6.28,v:Math.random()*.00015+.00005});
    }
    if(on&&sc&&!reduce.matches&&!document.hidden){if(!sraf)sraf=requestAnimationFrame(sky)}
    else{cancelAnimationFrame(sraf);sraf=0;stars=[];sparks=[];rings=[];if(sx)sx.clearRect(0,0,sc.width,sc.height)}
    if(!on&&sc){sc.remove();sc=null;sx=null;dust=[]}
  }
  function sizeSky(){if(!sc)return;sc.width=innerWidth;sc.height=innerHeight}
  addEventListener('resize',sizeSky);
  function sky(now){
    sraf=0;if(!sx||reduce.matches||document.hidden)return;sraf=requestAnimationFrame(sky);sx.clearRect(0,0,sc.width,sc.height);
    for(const d of dust){d.y-=d.v;if(d.y<0)d.y=1;const a=.25+.35*Math.sin(now/700+d.p);sx.fillStyle=`rgba(225,210,255,${a})`;sx.beginPath();sx.arc(d.x*sc.width,d.y*sc.height,d.s,0,6.283);sx.fill()}
    sparks=sparks.filter(k=>k.life<1);
    for(const k of sparks){k.life+=k.dl;k.x+=k.vx;k.y+=k.vy;k.vx*=.955;k.vy=k.vy*.955+.045;k.rot+=k.vr;
      const a=1-k.life,sz=k.s*(1-k.life*.5);sx.save();sx.translate(k.x,k.y);sx.rotate(k.rot);sx.globalAlpha=a;
      sx.fillStyle=k.c;sx.shadowColor=k.c;sx.shadowBlur=8;sx.beginPath();
      for(let i=0;i<8;i++){const rr=i%2?sz*.32:sz,ang=i*Math.PI/4;sx.lineTo(Math.cos(ang)*rr,Math.sin(ang)*rr)}
      sx.closePath();sx.fill();sx.restore()}
    rings=rings.filter(g=>g.life<1);
    for(const g of rings){g.life+=.03;const e=1-Math.pow(1-g.life,3);sx.strokeStyle=`rgba(210,190,255,${(1-g.life)*.7})`;sx.lineWidth=2*(1-g.life)+.5;
      sx.beginPath();sx.arc(g.x,g.y,8+e*90,0,6.283);sx.stroke()}
    stars=stars.filter(s=>s.life<1);
    for(const s of stars){
      s.life+=s.k;const e=s.life,x=s.x+s.dx*e,y=s.y+s.dy*e,len=140*(1-Math.abs(e-.5)*1.6),L=Math.hypot(s.dx,s.dy),ux=s.dx/L,uy=s.dy/L;
      const g=sx.createLinearGradient(x,y,x-ux*len,y-uy*len);
      g.addColorStop(0,`rgba(255,255,255,${1-e})`);g.addColorStop(1,'rgba(190,160,255,0)');
      sx.strokeStyle=g;sx.lineWidth=2;sx.lineCap='round';sx.beginPath();sx.moveTo(x,y);sx.lineTo(x-ux*len,y-uy*len);sx.stroke();
      if(e<.25){const b=1-e*4;sx.fillStyle=`rgba(255,255,255,${b})`;sx.beginPath();sx.arc(s.x,s.y,6*b+1,0,6.283);sx.fill()}
    }
  }
  function shoot(x,y){if(!sc||reduce.matches)return;const a=Math.PI*(.15+Math.random()*.2),d=380+Math.random()*260;stars.push({x,y,dx:Math.cos(a)*d,dy:Math.sin(a)*d,life:0,k:.018+Math.random()*.01})}
  const COLS=['#ffffff','#e9e1ff','#c4b5fd','#a78bfa','#f0abfc'];
  function burst(x,y){
    if(!sc||reduce.matches)return;
    for(let i=0;i<22;i++){const a=Math.random()*6.283,v=2+Math.random()*5.5;
      sparks.push({x,y,vx:Math.cos(a)*v,vy:Math.sin(a)*v-1.2,s:3+Math.random()*5,rot:Math.random()*3,vr:(Math.random()-.5)*.3,life:0,dl:.016+Math.random()*.014,c:COLS[i%COLS.length]})}
    rings.push({x,y,life:0});shoot(x,y);setTimeout(()=>shoot(x+(Math.random()-.5)*60,y+(Math.random()-.5)*40),140);
  }

  /* ---------- Input ---------- */
  addEventListener('pointermove',e=>{if(mode==='off')return;tx=e.clientX/innerWidth;ty=e.clientY/innerHeight;mStrT=Math.min(1,mStrT+Math.hypot(e.movementX||0,e.movementY||0)/80)},{passive:true});
  addEventListener('keydown',()=>{if(mode==='off')return;pulse=Math.min(1.2,pulse+.45)},{passive:true});
  addEventListener('pointerdown',e=>{
    if((mode!=='auth'&&mode!=='public')||e.button!==0)return;
    if(e.target.closest('a,button,input,select,textarea,label,form,summary,details,.auth-card,.sv-auth-preview,[role=button],.v8-card,.v8-screen,.v8-header,.v8-footer,.sv-demo-layout,.v8-roi-controls,.v8-roi-result,.checkout-pending,.v8-journey > *'))return;
    if(reduce.matches)return;
    starsOn(true);
    burst(e.clientX,e.clientY);pulse=Math.min(1.2,pulse+.6);mStrT=1;
  },{passive:true});

  /* ---------- Public API (used by fx-auth.js and tests) ---------- */
  window.svSilk={
    frame:(s)=>{if(gl){stop();readAccent();draw(s*1000)}},
    storm:()=>{toneT=1;setTimeout(()=>toneT=0,1700)},
    flash:(v=1)=>{flashT=v},
    hold:(on)=>{hold=on;if(cv){cv.classList.toggle('is-hold',on);if(on){readAccent();draw(last||performance.now());cv.style.display='block';start()}}if(!on){flashT=0;stop();sync()}},
    shoot,burst
  };
  function sync(){
    const crm=!!document.querySelector('#app > .layout'),auth=!!document.querySelector('#app .auth-layout');
    const pub=!crm&&!auth&&!!document.querySelector('#app > :not(.startup)');
    const next=crm?'crm':auth?'auth':pub?'public':'off';
    const changed=next!==mode;mode=next;
    if(changed&&mode==='crm'&&!hold){mx=my=tx=ty=.5;mStr=mStrT=pulse=tone=toneT=flash=flashT=0;}
    document.documentElement.classList.toggle('sv-auth-on',auth);
    document.documentElement.classList.toggle('sv-public-on',pub);
    starsOn(auth||pub||hold);
    if(mode!=='off'&&!cv&&!document.documentElement.classList.contains('sv-no-silk')&&!setup())return;
    if(!cv)return;
    readAccent();
    const show=(mode!=='off'&&!(mode==='crm'&&bgPref()==='plain'))||hold;if(changed&&show)draw(last||performance.now());cv.style.display=show?'block':'none';
    if(show&&!document.hidden){if(reduce.matches){stop();draw(20000)}else start()}else stop();
  }
  document.addEventListener('visibilitychange',sync);
  addEventListener('sv-bg-change',()=>{stop();sync()});
  addEventListener('sv-motion-change',()=>{stop();sync()});
  const boot=()=>{new MutationObserver(sync).observe(document.getElementById('app'),{childList:true});sync()};
  document.readyState==='loading'?document.addEventListener('DOMContentLoaded',boot):boot();
})();
