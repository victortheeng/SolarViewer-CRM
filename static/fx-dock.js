/* V620 floating dock: the sidebar groups at the bottom of the screen.
   Visão geral opens the dashboard; every other group (Comercial, Administrativo, Engenharia, Financeiro,
   Gestão e produtividade, Pós-venda, Inteligência e crescimento) opens a glass panel above it on hover
   (or click/tap) with the screens of that group; slide up and pick one.
   Everything is read from the sidebar the CRM rendered, so permissions are respected, and links only change
   location.hash like the sidebar does. Desktop only (mobile has its own bar). On/off: top Aparência menu. */
(function(){
  const KEY='sv-dock';
  const FALLBACK='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="12" cy="12" r="8"/></svg>';
  let dock=null,pop=null,built='',openKey=null,closeT=0;
  const on=()=>{try{return localStorage.getItem(KEY)!=='off'}catch{return true}};
  const route=()=>(location.hash.replace(/^#\/?/,'').split(/[/?]/)[0]||'dashboard').replace(/^subscriptions$/,'transactions');
  const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
  const title=s=>{s=s.trim().toLowerCase();return s.charAt(0).toUpperCase()+s.slice(1)};
  function groups(){
    const side=document.getElementById('side');if(!side)return [];
    return [...side.querySelectorAll('details[data-navgroup]')].map(d=>{
      const sm=d.querySelector(':scope>summary');if(!sm)return null;
      const svg=sm.querySelector('svg');
      const links=[...d.querySelectorAll('a.nav-item[href^="#/"]')].map(a=>({href:a.getAttribute('href'),r:a.getAttribute('href').slice(2),label:a.textContent.trim(),icon:a.querySelector('svg')?.outerHTML||FALLBACK}));
      const key=d.dataset.navgroup,label=title(sm.textContent);
      if(!links.length&&key!=='0')return null;
      return {key,label,icon:svg?svg.outerHTML:FALLBACK,links:links.length?links:[{href:'#/dashboard',r:'dashboard',label}],direct:!links.length};
    }).filter(Boolean);
  }
  let data=[];
  function build(){
    const layout=document.querySelector('#app > .layout');
    if(!layout||innerWidth<=900){if(dock)dock.hidden=true;closePop(true);document.documentElement.classList.remove('sv-dock-on');return}
    data=groups();const sig=data.map(g=>g.key+':'+g.links.map(l=>l.r).join('.')).join(',')+'|'+on();
    if(!dock){dock=document.createElement('nav');dock.className='sv-dock';dock.setAttribute('aria-label','Atalhos');document.body.appendChild(dock);
      dock.addEventListener('pointermove',magnify);dock.addEventListener('pointerleave',()=>{reset();scheduleClose()});
      dock.addEventListener('pointerover',e=>{const g=e.target.closest('[data-g]');if(g&&e.pointerType==='mouse')openPop(g.dataset.g)});
      dock.addEventListener('click',e=>{const g=e.target.closest('button[data-g]');if(!g)return;openKey===g.dataset.g?closePop(true):openPop(g.dataset.g)})}
    dock.hidden=!data.length||!on();
    if(sig!==built){built=sig;closePop(true);
      dock.innerHTML=data.map(g=>g.direct
        ?`<a href="${esc(g.links[0].href)}" data-g="${esc(g.key)}" data-direct="1" aria-label="${esc(g.label)}"><span class="sv-dock-ic">${g.icon}</span><span class="sv-dock-tip">${esc(g.label)}</span></a>`
        :`<button type="button" data-g="${esc(g.key)}" aria-label="${esc(g.label)}" aria-haspopup="menu" aria-expanded="false"><span class="sv-dock-ic">${g.icon}</span><span class="sv-dock-tip">${esc(g.label)}</span></button>`).join('');
    }
    document.documentElement.classList.toggle('sv-dock-on',on()&&data.length>0);
    const cur=route();
    for(const el of dock.querySelectorAll('[data-g]')){const g=data.find(x=>x.key===el.dataset.g);el.classList.toggle('on',!!g&&g.links.some(l=>l.r===cur))}
    if(pop&&openKey)renderPop();
  }
  /* ---------- Group panel ---------- */
  function renderPop(){
    const g=data.find(x=>x.key===openKey),btn=dock&&dock.querySelector(`[data-g="${CSS.escape(openKey)}"]`);if(!g||!btn||g.direct){closePop(true);return}
    const cur=route();
    pop.innerHTML=`<h4>${esc(g.label)}</h4>`+g.links.map((l,i)=>`<a href="${esc(l.href)}" class="${l.r===cur?'on':''}" style="--i:${i}">${l.icon}<span>${esc(l.label)}</span></a>`).join('');
    const r=btn.getBoundingClientRect(),w=Math.max(240,pop.offsetWidth);
    pop.style.left=Math.min(innerWidth-w-12,Math.max(12,r.left+r.width/2-w/2))+'px';
    pop.style.bottom=(innerHeight-r.top+14)+'px';
    pop.style.setProperty('--ax',(r.left+r.width/2-parseFloat(pop.style.left))+'px');
  }
  function openPop(key){
    clearTimeout(closeT);const g=data.find(x=>x.key===key);
    if(!g||g.direct){if(pop&&openKey!==key)closePop(true);return}
    if(openKey===key&&pop)return;
    if(!pop){pop=document.createElement('div');pop.className='sv-dock-pop';pop.setAttribute('role','menu');document.body.appendChild(pop);
      pop.addEventListener('pointerenter',()=>clearTimeout(closeT));pop.addEventListener('pointerleave',scheduleClose);
      pop.addEventListener('click',e=>{if(e.target.closest('a'))setTimeout(()=>closePop(true),60)})}
    openKey=key;pop.classList.remove('out');renderPop();
    pop.getAnimations().forEach(a=>a.cancel());pop.style.animation='none';void pop.offsetWidth;pop.style.animation='';
    for(const b of dock.querySelectorAll('button[data-g]'))b.setAttribute('aria-expanded',String(b.dataset.g===key));
  }
  function scheduleClose(){clearTimeout(closeT);closeT=setTimeout(()=>closePop(),220)}
  function closePop(now){
    clearTimeout(closeT);if(!pop)return;
    if(dock)for(const b of dock.querySelectorAll('button[data-g]'))b.setAttribute('aria-expanded','false');
    const p=pop;pop=null;openKey=null;
    if(now||document.documentElement.classList.contains('sv-motion-reduced')){p.remove();return}
    p.classList.add('out');setTimeout(()=>p.remove(),180);
  }
  document.addEventListener('pointerdown',e=>{if(pop&&!e.target.closest('.sv-dock,.sv-dock-pop'))closePop()},true);
  document.addEventListener('keydown',e=>{if(e.key==='Escape')closePop()});
  /* ---------- Magnify ---------- */
  function magnify(e){
    if(document.documentElement.classList.contains('sv-motion-reduced'))return;
    for(const a of dock.querySelectorAll('[data-g]')){
      const r=a.getBoundingClientRect(),d=Math.abs(e.clientX-(r.left+r.width/2));
      a.style.setProperty('--s',(1+Math.max(0,1-d/130)*.4).toFixed(3));
    }
  }
  function reset(){for(const a of dock.querySelectorAll('[data-g]'))a.style.setProperty('--s','1')}
  let raf=0;const later=()=>{cancelAnimationFrame(raf);raf=requestAnimationFrame(build)};
  addEventListener('hashchange',later);addEventListener('resize',later);addEventListener('sv-dock-change',()=>{built='';later()});
  const boot=()=>{new MutationObserver(later).observe(document.getElementById('app'),{childList:true});build()};
  document.readyState==='loading'?document.addEventListener('DOMContentLoaded',boot):boot();
})();
