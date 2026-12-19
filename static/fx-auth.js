/* V610 sign-in effects over the purple silk (fx-silk.js). V720 keeps every V610 effect and adds the ones from the
   owner's reference video on top: typed titles with a caret, pieces that fill in from a frosted outline one after
   another, bars that grow, a burst on the button and a typed "Bem-vindo ao CRM".
   Card materialises from particles; wrong password -> red storm + shake; right password -> the card
   disintegrates into dust, "Bem-vindo ao CRM" appears and disintegrates too, then the CRM shows.
   Login logic is untouched: the result is read from a clone of the existing /api/auth/login response. */
(function(){
  const reduce={get matches(){try{return localStorage.getItem('sv-motion')==='reduced'}catch{return false}}};
  const silk=()=>window.svSilk||{storm(){},flash(){},hold(){}};
  const fxCanvas=()=>{const c=document.createElement('canvas');c.className='sv-auth-fx';c.width=innerWidth;c.height=innerHeight;document.body.appendChild(c);return c};
  const OUT='cubic-bezier(.16,1,.3,1)';

  /* ---------- V720 (video): a piece shows as a faint frosted outline, then fills in; pieces come one after another ---------- */
  function materialise(els,delay=0,gap=60){
    if(reduce.matches)return;
    els.filter(Boolean).forEach((el,i)=>el.animate([
      {opacity:.25,transform:'translateY(4px)'},
      {opacity:1,transform:'none'}],
      {duration:260,delay:Math.min(delay+i*gap,260),easing:OUT,fill:'backwards'}));
  }
  /* ---------- V720 (video): title typed letter by letter behind a blinking caret ---------- */
  function typeIn(el,delay=0,step=36){
    if(!el||reduce.matches||el.dataset.svTyped)return;const txt=el.textContent;if(!txt.trim()||el.children.length)return;
    el.dataset.svTyped='1';el.setAttribute('aria-label',txt);
    const box=document.createElement('span');box.className='sv-tw';box.setAttribute('aria-hidden','true');
    const ghost=document.createElement('span');ghost.className='sv-tw-ghost';ghost.textContent=txt;
    const live=document.createElement('span');live.className='sv-tw-live';const text=document.createTextNode('');const caret=document.createElement('i');caret.className='sv-caret';
    live.append(text,caret);box.append(ghost,live);el.textContent='';el.appendChild(box);
    let t0=0;
    const tick=now=>{if(!el.isConnected)return;if(!t0)t0=now;const n=Math.max(0,Math.min(txt.length,Math.floor((now-t0-delay)/step)));text.nodeValue=txt.slice(0,n);
      if(n<txt.length)requestAnimationFrame(tick);else setTimeout(()=>{if(el.isConnected){el.textContent=txt;el.removeAttribute('aria-label')}},700)};
    requestAnimationFrame(tick);
  }
  function parts(card,delay=0){
    if(reduce.matches||!card)return;
    materialise([...card.children].filter(n=>!n.matches('[hidden],script')&&n.getBoundingClientRect().height>0),delay,55);
    typeIn(card.querySelector('h1,h2'),delay+60);
  }
  function story(layout,delay=0){
    if(reduce.matches||!layout)return;
    const st=layout.querySelector('.sv-auth-story');if(!st)return;
    materialise([layout.querySelector('.auth-panel > .brand'),...st.children],delay,80);
    const prev=st.querySelector('.sv-auth-preview');
    if(prev){materialise([...prev.querySelectorAll('.sv-auth-preview-metrics > div,.sv-auth-preview-chart')],delay+380,90);
      prev.querySelectorAll('.sv-auth-bars i').forEach((b,i)=>b.animate([{transform:'scaleY(0)',opacity:.2},{transform:'scaleY(1)',opacity:1}],{duration:900,delay:delay+700+i*55,easing:OUT,fill:'backwards'}))}
  }

  /* ---------- Card materialises ---------- */
  let introDone=false;
  /* ---------- 1. The card materialises from top to bottom: a bright edge goes down, dust sparkles on it ----------
     ---------- 2. When it is done, a band of light passes over the card ---------- */
  function assemble(card,swap=false){
    if(reduce.matches||card.dataset.svIn||(introDone&&!swap))return;card.dataset.svIn='1';introDone=true;
    if(!swap)story(card.closest('.auth-layout'),0);
    const r=card.getBoundingClientRect();if(r.width<50)return;
    const c=fxCanvas(),x=c.getContext('2d'),P=[],D=swap?850:1250,t0=performance.now();
    const rad=getComputedStyle(card).borderRadius||'24px';
    const live=()=>{const c2=document.querySelector('#app .auth-layout .auth-card');if(c2&&c2!==card){c2.dataset.svIn='1';card.style.clipPath='';card=c2}return card};
    const mask=v=>{live().style.clipPath=`inset(0 0 ${Math.max(0,Math.min(100,100-v))}% 0 round ${rad})`};
    mask(-10);
    (function f(now){
      if(activeTransition){card.style.clipPath="";c.remove();return}
      if(!card.isConnected&&!document.querySelector('#app .auth-layout .auth-card')){c.remove();return}
      const k=Math.min(1,(now-t0)/D),e=k<.5?4*k*k*k:1-Math.pow(-2*k+2,3)/2,v=e*100,y=r.top+r.height*Math.min(1,Math.max(0,v/100));
      if(k<1)mask(v);
      if(k<1)for(let i=0;i<5;i++)P.push({x:r.left+Math.random()*r.width,y:y+(Math.random()-.5)*6,vx:(Math.random()-.5)*.6,vy:-(.2+Math.random()*.9),life:0,s:.8+Math.random()*1.8,h:255+Math.random()*50});
      x.clearRect(0,0,c.width,c.height);
      if(k<1){const g=x.createLinearGradient(0,y-8,0,y+1);g.addColorStop(0,'rgba(210,190,255,0)');g.addColorStop(1,'rgba(230,218,255,.2)');x.fillStyle=g;x.fillRect(r.left+12,y-8,r.width-24,9)}
      for(let i=P.length-1;i>=0;i--){const p=P[i];p.life+=.028;if(p.life>=1){P.splice(i,1);continue}p.x+=p.vx;p.y+=p.vy;
        x.fillStyle=`hsla(${p.h},95%,84%,${1-p.life})`;x.beginPath();x.arc(p.x,p.y,p.s*(1-p.life*.4),0,6.283);x.fill()}
      if(k<1||P.length)requestAnimationFrame(f);else c.remove();
      if(k>=1&&card.style.clipPath){card.style.clipPath='';shine(card);typeIn(card.querySelector('h1,h2'),80)}
    })(t0);
  }
  function shine(card){
    if(reduce.matches||!card.isConnected)return;const r=card.getBoundingClientRect(),cs=getComputedStyle(card);
    const box=document.createElement('div');box.className='sv-shine';box.setAttribute('aria-hidden','true');
    Object.assign(box.style,{left:r.left+'px',top:r.top+'px',width:r.width+'px',height:r.height+'px',borderRadius:cs.borderRadius});
    const band=document.createElement('i');box.appendChild(band);document.body.appendChild(box);
    band.animate([{transform:'translateX(-120%) skewX(-18deg)'},{transform:'translateX(260%) skewX(-18deg)'}],{duration:1050,easing:'cubic-bezier(.45,0,.2,1)'}).onfinish=()=>box.remove();
  }
  /* ---------- 5. Leaving: the card breaks up from the bottom to the top, the dust rises ---------- */
  function disintegrate(el,dur=1300,dir='up'){
    return new Promise(done=>{
      const r=el.getBoundingClientRect();if(r.width<10||reduce.matches){el.style.opacity='0';return done()}
      const c=fxCanvas(),x=c.getContext('2d'),P=[],step=Math.max(3,Math.sqrt(r.width*r.height/2600)|0),up=dir==='up';
      for(let py=r.top;py<r.bottom;py+=step)for(let px=r.left;px<r.right;px+=step){
        const u=up?(r.bottom-py)/r.height:(px-r.left)/r.width;
        P.push({x:px,y:py,vx:up?(Math.random()-.5)*2.4:1.2+Math.random()*3.2,vy:-(.6+Math.random()*2.4)*(up?1.5:1),dl:u*.62+Math.random()*.12,s:1+Math.random()*1.6,l:78+Math.random()*18,h:255+Math.random()*45})}
      const t0=performance.now();
      (function f(now){
        if(!el.isConnected||!c.isConnected){c.remove();return done()}
        const k=(now-t0)/dur;x.clearRect(0,0,c.width,c.height);
        const edge=Math.min(1,k/.78)*100;
        el.style.clipPath=up?`inset(0 0 ${Math.max(0,edge)}% 0)`:`inset(0 0 0 ${Math.max(0,edge)}%)`;
        let alive=0;
        for(const p of P){const q=(k-p.dl)/.45;if(q<0||q>1)continue;alive++;
          const px=p.x+p.vx*q*(up?40:90)+Math.sin(q*9+p.y*.05)*6,py=p.y+p.vy*q*70;
          x.fillStyle=`hsla(${p.h},90%,${p.l}%,${1-q})`;x.fillRect(px,py,p.s,p.s)}
        if(k<1.2||alive)requestAnimationFrame(f);else{c.remove();done()}
        if(k>=.9)el.style.opacity='0';
      })(t0);
    });
  }
  document.addEventListener('mousedown',e=>{
    const l=e.target.closest('#app .auth-layout #auth-form label');
    if(l&&!e.target.closest('input,select,textarea,a,button'))e.preventDefault();
  },true);
  document.addEventListener('click',e=>{
    const l=e.target.closest('#app .auth-layout #auth-form label');
    if(l&&e.isTrusted&&!e.target.closest('input,select,textarea,a,button'))e.preventDefault();
  },true);
  /* ---------- 3. Click on a field, button or link: rings spread like a drop falling on water ---------- */
  document.addEventListener('pointerdown',e=>{
    if(!e.isTrusted||e.button!==0||reduce.matches)return;
    if(!e.target.closest('#app .auth-layout #auth-form button[type=submit]'))return; /* só no botão de entrar */
    for(let i=0;i<3;i++){const ring=document.createElement('i');ring.className='sv-drop';ring.style.left=e.clientX+'px';ring.style.top=e.clientY+'px';document.body.appendChild(ring);
      ring.animate([{transform:'translate(-50%,-50%) scale(.15)',opacity:0},{transform:'translate(-50%,-50%) scale(.5)',opacity:.8,offset:.15},{transform:'translate(-50%,-50%) scale(2.6)',opacity:0}],
        {duration:900,delay:i*130,easing:'cubic-bezier(.22,.8,.3,1)',fill:'backwards'}).onfinish=()=>ring.remove()}
  },true);

  function welcome(name){
    const w=document.createElement('div');w.className='sv-auth-welcome';
    w.innerHTML='<p><span class="sv-w-a"></span><span class="sv-w-n">, <b></b></span></p><small>Abrindo seu painel</small>';
    const a=w.querySelector('.sv-w-a'),b=w.querySelector('b'),tail=w.querySelector('.sv-w-n');if(name)b.textContent=name;else tail.remove();
    a.textContent='Bem-vindo ao CRM';
    document.body.appendChild(w);
    /* 6. letters come in on a wave, one after another; the name follows */
    if(!reduce.matches){let n=0;
      const wave=node=>{for(const t of [...node.childNodes]){if(t.nodeType===3){const frag=document.createDocumentFragment();
          for(const ch of t.nodeValue){const sp=document.createElement('span');sp.className='sv-wave';sp.textContent=ch;sp.style.animationDelay=(120+n++*45)+'ms';frag.appendChild(sp)}t.replaceWith(frag)}
        else if(t.nodeType===1)wave(t)}};
      const p=w.querySelector('p');p.setAttribute('aria-label',p.textContent);wave(p);
      w.querySelector('small')?.animate([{opacity:0,transform:'translateY(8px)'},{opacity:.7,transform:'none'}],{duration:600,delay:400+n*45,easing:OUT,fill:'both'})}
    if(reduce.matches)w.animate([{opacity:0},{opacity:1}],{duration:400,fill:'forwards'});
    return w;
  }
  const wait=ms=>new Promise(r=>setTimeout(r,ms));

  function fireworks(card){
    const sk=window.svSilk;if(!sk||!sk.burst||reduce.matches)return;const r=card.getBoundingClientRect(),b=card.querySelector('button[type=submit],.btn.primary');
    const br=b?b.getBoundingClientRect():r,cx=br.left+br.width/2,cy=br.top+br.height/2;
    sk.burst(cx,cy);setTimeout(()=>sk.burst(cx-r.width*.28,cy-r.height*.35),180);setTimeout(()=>sk.burst(cx+r.width*.26,cy-r.height*.5),340);
  }
  function pageGhost(card){
    const layout=card.closest('.auth-layout');if(!layout)return null;const r=layout.getBoundingClientRect();
    const g=layout.cloneNode(true);g.querySelectorAll('[id]').forEach(n=>n.removeAttribute('id'));g.querySelectorAll('input').forEach(n=>{n.value='';n.removeAttribute('value')});g.inert=true;g.dataset.svGhost='1';g.setAttribute('aria-hidden','true');
    g.querySelector('.auth-card')?.style.setProperty('visibility','hidden');
    Object.assign(g.style,{position:'fixed',left:r.left+'px',top:r.top+'px',width:r.width+'px',height:r.height+'px',margin:'0',zIndex:'84',pointerEvents:'none',overflow:'hidden'});
    document.body.appendChild(g);
    return g;
  }
  function cardBurst(card){
    if(reduce.matches)return;const r=card.getBoundingClientRect(),c=fxCanvas(),x=c.getContext('2d');
    const rgb=(getComputedStyle(document.documentElement).getPropertyValue('--accent-rgb').trim()||'139,92,246').split(',').map(Number);
    const cx=r.left+r.width/2,cy=r.top+r.height/2,P=[];
    for(let i=0;i<170;i++){const edge=Math.random()<.7,a=Math.random()*6.283;
      const sx=edge?cx+Math.cos(a)*r.width*.5:cx+(Math.random()-.5)*r.width*.6,sy=edge?cy+Math.sin(a)*r.height*.5:cy+(Math.random()-.5)*r.height*.6,v=2+Math.random()*6;
      P.push({x:sx,y:sy,vx:Math.cos(a)*v,vy:Math.sin(a)*v,life:0,dl:.012+Math.random()*.012,s:1.2+Math.random()*2.6,l:62+Math.random()*30})}
    let ring=0;
    (function f(){x.clearRect(0,0,c.width,c.height);ring+=.035;
      if(ring<1){x.strokeStyle=`rgba(${rgb},${(1-ring)*.6})`;x.lineWidth=3*(1-ring)+.5;x.beginPath();x.ellipse(cx,cy,r.width*.5+ring*140,r.height*.5+ring*110,0,0,6.283);x.stroke()}
      let alive=0;for(const p of P){if(p.life>=1)continue;alive++;p.life+=p.dl;p.x+=p.vx;p.y+=p.vy;p.vx*=.95;p.vy=p.vy*.95+.05;
        x.fillStyle=`rgba(${rgb.map(v=>Math.round(v+(255-v)*(p.l-62)/40))},${1-p.life})`;x.shadowColor=`rgba(${rgb},.8)`;x.shadowBlur=6;
        x.beginPath();x.arc(p.x,p.y,p.s*(1-p.life*.5),0,6.283);x.fill()}
      if(alive||ring<1)requestAnimationFrame(f);else c.remove()})();
  }
  let activeTransition=null;
  function beginTransition(){
    if(activeTransition)return null;
    const cover=document.createElement('div');cover.id='sv-auth-transition';cover.setAttribute('aria-hidden','true');
    // Promote the already-rendered silk before covering the previous frame.
    // The cover and the silk switch layers in the same task, before response parsing.
    silk().hold(true);
    document.body.appendChild(cover);document.documentElement.classList.add('sv-auth-transitioning');
    const transition={cover,timer:null};
    activeTransition=transition;
    transition.timer=setTimeout(()=>finishTransition(transition),12000);
    return transition;
  }
  function finishTransition(t){
    if(activeTransition!==t)return;
    clearTimeout(t.timer);
    document.querySelectorAll('[data-sv-ghost],.sv-auth-welcome,.sv-auth-fx,.sv-drop,.sv-shine').forEach(n=>n.remove());
    silk().hold(false);
    for(const id of ['sv-silk','sv-sky'])document.getElementById(id)?.getAnimations().forEach(a=>a.cancel());
    document.documentElement.classList.remove('sv-auth-transitioning','sv-auth-reveal');
    t.cover.remove();activeTransition=null;
  }
  const fade=(el,ms)=>{if(!el)return Promise.resolve();const a=el.animate([{opacity:1},{opacity:0}],{duration:ms,easing:'ease',fill:'forwards'});return Promise.race([a.finished.catch(()=>{}),wait(ms+100)])};
  async function success(card,name,t){
    const s=silk();let ghost=null,page=null,w=null;
    try{
      if(activeTransition!==t)return;
      s.hold(true);s.flash(.18);window.svSound?.('enter');
      if(card&&!reduce.matches){
        const r=card.getBoundingClientRect();ghost=card.cloneNode(true);ghost.classList.add('sv-auth-ghost');
        Object.assign(ghost.style,{left:r.left+'px',top:r.top+'px',width:r.width+'px',height:r.height+'px',clipPath:'none'});
        ghost.querySelectorAll('[id]').forEach(n=>n.removeAttribute('id'));ghost.removeAttribute('id');
        ghost.querySelectorAll('input[type=password]').forEach(n=>{n.value='';n.removeAttribute('value')});ghost.inert=true;ghost.setAttribute('aria-hidden','true');
        const layout=card.closest('.auth-layout'),area=card.parentElement;
        const w1=document.createElement('div');w1.className=layout?layout.className:'auth-layout';w1.style.display='contents';
        const w2=document.createElement('div');w2.className=area?area.className:'';w2.style.display='contents';
        w2.appendChild(ghost);w1.appendChild(w2);w1.dataset.svGhost='1';document.body.appendChild(w1);
        page=pageGhost(card);
        ghost.animate([{transform:'none'},{transform:'translateY(-8px) scale(1.035)',offset:.45},{transform:'translateY(2px) scale(.985)',offset:.75},{transform:'none'}],{duration:460,easing:'cubic-bezier(.34,1.56,.64,1)'});
        setTimeout(()=>{if(ghost.isConnected)cardBurst(ghost)},170);fireworks(ghost);
        await wait(240);
        if(activeTransition!==t)return;
        await Promise.race([Promise.all([disintegrate(ghost,620,'up'),page?disintegrate(page,620,'up'):null]),wait(950)]);
        ghost.closest('[data-sv-ghost]')?.remove();page?.remove();
      }
      if(activeTransition!==t)return;
      if(!reduce.matches){
        w=welcome(name);s.flash(.08);
        await wait(3200);
        await fade(w,700);w.remove();
      }
      if(activeTransition!==t)return;
      // Reveal the app only after the welcome has left. The opaque cover also
      // prevents a flash on devices without WebGL or when the silk is disabled.
      // Keep the last purple frame above the app while its real backdrop repaints.
      const silkCanvas=document.getElementById('sv-silk');
      if(silkCanvas&&silkCanvas.offsetWidth){
        const still=document.createElement('canvas');still.width=silkCanvas.width;still.height=silkCanvas.height;
        still.style.cssText='width:100%;height:100%;display:block';
        still.getContext('2d').drawImage(silkCanvas,0,0);t.cover.appendChild(still);
      }
      s.hold(false);
      document.documentElement.classList.add('sv-auth-reveal');
      await Promise.race([new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve()))),wait(150)]);
      await fade(t.cover,reduce.matches?100:450);
    }finally{finishTransition(t)}
  }
  function failure(card){
    silk().storm();
    if(card&&!reduce.matches){
      card.animate([{transform:'translateX(0)'},{transform:'translateX(-12px)'},{transform:'translateX(10px)'},{transform:'translateX(-7px)'},{transform:'translateX(4px)'},{transform:'translateX(0)'}],{duration:520,easing:'ease-out'});
      card.animate([{boxShadow:'0 0 0 0 rgba(255,80,80,0)'},{boxShadow:'0 0 0 2px rgba(255,90,90,.8),0 0 60px -10px rgba(255,80,80,.8)'},{boxShadow:'0 0 0 0 rgba(255,80,80,0)'}],{duration:1200,easing:'ease-out'});
    }
  }

  /* ---------- Read the login result (clone; the CRM gets the original response) ---------- */
  const realFetch=window.fetch;
  window.fetch=async function(input,init){
    const res=await realFetch.apply(this,arguments);
    try{
      const url=typeof input==='string'?input:input.url;
      if(/\/api\/auth\/(login|signup)$/.test(new URL(url,location.href).pathname)&&document.querySelector('#app .auth-layout')){
        const card=document.querySelector('#app .auth-layout .auth-card');
        if(res.ok){const t=beginTransition();if(t){let name='';try{const body=await res.clone().json();name=(body.user&&body.user.name)||''}catch{}success(card,name,t).catch(()=>finishTransition(t))}}
        else failure(card);
      }
    }catch{}
    return res;
  };

  window.svAuthFx={assemble,disintegrate,parts,typeIn,materialise};window.svTypeIn=typeIn;window.svMat=materialise;

  /* V720: going between entrar, esqueci and cadastro builds the new card the same way, a little faster */
  let swapPending=false;
  addEventListener('hashchange',e=>{if(document.querySelector('#app .auth-layout')&&/#\/(entrar|esqueci|recuperar|cadastro)\b/.test(e.newURL))swapPending=true});
  function sync(){
    const auth=document.querySelector('#app .auth-layout');
    if(auth){const card=auth.querySelector('.auth-card');if(card){if(swapPending&&introDone&&!card.dataset.svIn){swapPending=false;assemble(card,true)}else assemble(card)}}else introDone=false;
  }
  const boot=()=>{new MutationObserver(sync).observe(document.getElementById('app'),{childList:true});sync()};
  document.readyState==='loading'?document.addEventListener('DOMContentLoaded',boot):boot();
})();
