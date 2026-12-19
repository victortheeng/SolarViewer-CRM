/* V600 motion layer: transitions and micro-interactions taken from the reference videos.
   Pure presentation. It never changes data, handlers or routes; it only animates what app.js renders.
   - page transition with staggered cards (V25 / Lucent)
   - sliding active pill in the menu, work tabs and sub-tabs (Lucent top nav)
   - click ripple and press (all)
   - count-up numbers on KPI cards (Solaris)
   - scroll reveal for cards below the fold (Relay)
   - 3D tilt on KPI and kanban cards (V25 / Relay)
   - modal and toast entrances */
(function(){
  const reduce={get matches(){try{return (localStorage.getItem('sv-motion')|| (matchMedia('(prefers-reduced-motion: reduce)').matches?'reduced':'full'))==='reduced'}catch{return false}}};
  const EASE='cubic-bezier(.2,.8,.2,1)',SPRING='cubic-bezier(.34,1.4,.64,1)';
  const app=()=>document.getElementById('app');
  const $=(s,r=document)=>r.querySelector(s),$$=(s,r=document)=>[...r.querySelectorAll(s)];

  /* ---------- Sliding pill ---------- */
  const PILLS=[
    {key:'side',sel:'#side a.nav-item[aria-current=page], #side summary[aria-current=true]',box:'#side',radius:'999px'},
    {key:'tabs',sel:'.v17-tabs > span.on',box:'.v17-tabs',radius:'999px'},
    {key:'sub',sel:'.content :is(.v18-subtabs,.sv409-overview-tabs) a[aria-current=page]',box:'.v18-subtabs',radius:'999px'},
  ];
  const lastRect={};
  function rememberPills(){for(const p of PILLS){const el=$(p.sel);lastRect[p.key]=el?el.getBoundingClientRect():null}}
  function slidePills(){
    for(const p of PILLS){
      const el=$(p.sel),from=lastRect[p.key];if(!el||!from)continue;
      const to=el.getBoundingClientRect();
      if(Math.abs(to.top-from.top)<1&&Math.abs(to.left-from.left)<1)continue;
      if(to.width<4||from.width<4)continue;
      const cs=getComputedStyle(el),box=el.closest(p.box);if(!box)continue;
      const br=box.getBoundingClientRect(),ox=box.scrollLeft-br.left-box.clientLeft,oy=box.scrollTop-br.top-box.clientTop;
      const ghost=document.createElement('div');ghost.className='sv-pill-ghost';
      Object.assign(ghost.style,{left:(from.left+ox)+'px',top:(from.top+oy)+'px',width:from.width+'px',height:from.height+'px',
        background:cs.backgroundColor,boxShadow:cs.boxShadow,borderRadius:p.radius});
      box.classList.add('sv-pill-box');box.prepend(ghost);
      el.classList.add('sv-pill-arriving');
      const dx=to.left-from.left,dy=to.top-from.top,sx=to.width/from.width,sy=to.height/from.height;
      const a=ghost.animate([{transform:'translate(0,0) scale(1,1)'},{transform:`translate(${dx}px,${dy}px) scale(${sx},${sy})`}],
        {duration:420,easing:SPRING,fill:'forwards'});
      ghost.style.transformOrigin='0 0';
      a.onfinish=()=>{el.classList.remove('sv-pill-arriving');ghost.animate([{opacity:1},{opacity:0}],{duration:140}).onfinish=()=>ghost.remove()};
    }
  }

  /* ---------- Page transition + reveal ---------- */
  const CARD_SEL=':is(.panel,.metric,.module-stat,.kanban-col,.ops-card,.v16-card,.v18-quick,.table-wrap,.sv-nova-hero,.card)';
  let io=null;
  function reveal(el,delay){
    el.animate([{opacity:0,transform:'translateY(16px) scale(.985)',filter:'blur(6px)'},{opacity:1,transform:'none',filter:'blur(0)'}],
      {duration:560,delay,easing:EASE,fill:'backwards'});
  }
  function pageIn(){
    const content=$('#app .layout .content');if(!content)return;
    const head=$$(':scope > :not(script)',content).slice(0,1);
    head.forEach(el=>el.animate([{opacity:0,transform:'translateY(10px)'},{opacity:1,transform:'none'}],{duration:420,easing:EASE,fill:'backwards'}));
    const cards=$$(CARD_SEL,content).filter(el=>!el.parentElement.closest(CARD_SEL));
    if(io)io.disconnect();
    io=new IntersectionObserver(entries=>{for(const e of entries){if(e.isIntersecting){io.unobserve(e.target);e.target.classList.remove('sv-pre-reveal');reveal(e.target,0)}}},{rootMargin:'0px 0px -6% 0px'});
    let i=0;const vh=innerHeight;
    for(const el of cards){
      const r=el.getBoundingClientRect();
      if(r.top<vh){reveal(el,60+Math.min(i++,12)*45)}
      else{el.classList.add('sv-pre-reveal');io.observe(el)}
    }
  }

  /* ---------- Count-up numbers ---------- */
  const NUM=/^(R\$\s?)?(-?[\d.]+(?:,\d+)?)(\s?%|\s?kWp|\s?kWh|\s?MWh)?$/;
  function countUp(root){
    for(const el of $$(':is(.metric,.module-stat,.sv-nova-hero,.kanban-header) :is(strong,b,big)',root)){
      if(el.children.length)continue;
      const txt=el.textContent.trim(),m=txt.match(NUM);if(!m)continue;
      const raw=m[2],dec=(raw.split(',')[1]||'').length,val=Number(raw.replace(/\./g,'').replace(',','.'));
      if(!isFinite(val)||val===0)continue;
      const pre=m[1]||'',suf=m[3]||'',fmt=v=>pre+v.toLocaleString('pt-BR',{minimumFractionDigits:dec,maximumFractionDigits:dec})+suf;
      const t0=performance.now(),dur=900;
      const step=now=>{if(!el.isConnected)return;const k=Math.min(1,(now-t0)/dur),e=1-Math.pow(1-k,3);
        if(k<1){el.textContent=fmt(val*e);requestAnimationFrame(step)}else el.textContent=txt};
      requestAnimationFrame(step);
    }
  }

  /* ---------- Ripple + press ---------- */
  const RIPPLE_SEL='.btn,.iconbtn,#side a.nav-item,#side summary,.v17-tabs a,.v18-subtabs a,.sv-dock a,.sv-accent-option';
  document.addEventListener('pointerdown',e=>{
    if(reduce.matches||e.button!==0)return;
    const el=e.target.closest(RIPPLE_SEL);if(!el)return;
    const r=el.getBoundingClientRect(),size=Math.max(r.width,r.height)*2.2;
    const s=document.createElement('span');s.className='sv-ripple';
    Object.assign(s.style,{width:size+'px',height:size+'px',left:(e.clientX-r.left)+'px',top:(e.clientY-r.top)+'px'});
    el.classList.add('sv-rippling');el.appendChild(s);
    setTimeout(()=>{s.remove();if(!el.querySelector('.sv-ripple'))el.classList.remove('sv-rippling')},650);
  },{passive:true});

  /* ---------- 3D tilt ---------- */
  const TILT_SEL='.content :is(.metric,.module-stat,.kanban-cards > *)';
  let tiltEl=null;
  document.addEventListener('pointermove',e=>{
    if(reduce.matches||e.pointerType!=='mouse')return;
    const el=e.target.closest(TILT_SEL);
    if(tiltEl&&tiltEl!==el){tiltEl.style.transform='';tiltEl=null}
    if(!el)return;tiltEl=el;
    const r=el.getBoundingClientRect(),x=(e.clientX-r.left)/r.width-.5,y=(e.clientY-r.top)/r.height-.5;
    el.style.transform=`perspective(900px) rotateX(${(-y*5).toFixed(2)}deg) rotateY(${(x*6).toFixed(2)}deg) translateY(-3px)`;
  },{passive:true});

  /* ---------- Modal + toast ---------- */
  function modalIn(){
    const box=$('#modal .modal-box');if(!box||box.dataset.svIn)return;box.dataset.svIn='1';
    box.animate([{opacity:0,transform:'translateY(18px) scale(.95)',filter:'blur(8px)'},{opacity:1,transform:'none',filter:'blur(0)'}],{duration:460,easing:SPRING});
    const ov=$('#modal .overlay');if(ov)ov.animate([{opacity:0},{opacity:1}],{duration:260,easing:EASE});
    $$('.modal-box :is(label,fieldset,.btn)',document).slice(0,14).forEach((el,i)=>el.animate([{opacity:0,transform:'translateY(8px)'},{opacity:1,transform:'none'}],{duration:380,delay:80+i*25,easing:EASE,fill:'backwards'}));
  }
  let toastWas='';
  function toastIn(){
    const t=$('#toast');if(!t)return;const on=t.classList.contains('show');
    if(on&&toastWas!==t.textContent){toastWas=t.textContent;t.animate([{opacity:0,transform:'translateY(16px) scale(.96)'},{opacity:1,transform:'none'}],{duration:420,easing:SPRING})}
    if(!on)toastWas='';
  }

  /* ---------- Wiring ---------- */
  /* A route change arms the page animation; it fires on the first render that has real cards
     (screens often render a loading state first), or gives up after 3 s. */
  let lastHash=null,scheduled=false,pending=0,lastContent=null;
  function afterRender(){
    scheduled=false;
    if(reduce.matches){rememberPills();return}
    if(location.hash!==lastHash){lastHash=location.hash;slidePills();pending=performance.now()}
    const content=$('#app .layout .content');
    if(pending&&content&&(content!==lastContent||$(CARD_SEL,content))&&$(CARD_SEL,content)){
      pending=0;lastContent=content;pageIn();countUp(content);
    }else if(pending&&performance.now()-pending>3000)pending=0;
    rememberPills();
  }
  function boot(){
    const a=app();if(!a)return;
    new MutationObserver(()=>{if(!scheduled){scheduled=true;requestAnimationFrame(afterRender)}}).observe(a,{childList:true,subtree:true});
    const m=$('#modal');if(m)new MutationObserver(()=>{if(!reduce.matches)modalIn()}).observe(m,{childList:true,subtree:true});
    const t=$('#toast');if(t)new MutationObserver(toastIn).observe(t,{attributes:true,attributeFilter:['class'],childList:true});
    requestAnimationFrame(afterRender);
  }
  document.readyState==='loading'?document.addEventListener('DOMContentLoaded',boot):boot();
})();
