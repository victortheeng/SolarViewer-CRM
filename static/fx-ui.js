/* V610 UI helpers. Presentation only: every action reuses an existing CRM control or setting.
   - Sidebar logo toggles the menu by clicking the CRM's own collapse button
   - Top button opens an "Aparência" menu: menu recolhido, barra inferior, animações
   - Tooltips with the screen name in the collapsed sidebar
   - Cursor spotlight: glowing edge that follows the mouse over cards, buttons and the login card
   - Instant colour preview in Identidade do CRM (saving still goes through the CRM's form) */
(function(){
  const $=(s,r=document)=>r.querySelector(s);
  const store={get:(k,d)=>{try{const v=localStorage.getItem(k);return v==null?d:v}catch{return d}},set:(k,v)=>{try{localStorage.setItem(k,v)}catch{}}};
  const motionReduced=()=>store.get('sv-motion','full')==='reduced';
  const applyMotion=()=>{document.documentElement.classList.toggle('sv-motion-reduced',motionReduced());dispatchEvent(new Event('sv-motion-change'))};
  applyMotion();
  /* Sidebar fully hidden (desktop); the bottom bar stays as navigation */
  const sideOff=()=>store.get('sv-side','on')==='off';
  const applySide=()=>{document.documentElement.classList.toggle('sv-side-off',sideOff());setTimeout(()=>window.dispatchEvent(new Event('resize')),60)};
  applySide();
  const applySolid=()=>document.documentElement.classList.toggle('sv-solid',store.get('sv-solid','off')==='on');
  applySolid();

  /* ---------- Collapse via the CRM's own button ---------- */
  let passCollapse=false;
  /* Grupos abertos antes de recolher: o CRM abre todos no modo recolhido; ao expandir, voltam como estavam */
  const groupsKey='sv-side-groups';
  const groupName=d=>(d.querySelector('summary')?.textContent||'').trim();
  function saveGroups(){try{sessionStorage.setItem(groupsKey,JSON.stringify([...document.querySelectorAll('#side details[data-navgroup]')].filter(d=>d.open).map(groupName)))}catch{}}
  function restoreGroups(){let open=null;try{open=JSON.parse(sessionStorage.getItem(groupsKey)||'null')}catch{}if(!open)return;
    for(const d of document.querySelectorAll('#side details[data-navgroup]')){const want=open.includes(groupName(d))||!!d.querySelector('a.nav-item.active,a[aria-current=page]');if(d.open!==want)d.open=want}}
  let wasCollapsed=null;
  function watchGroups(){const c=isCollapsed();if(wasCollapsed===true&&!c)restoreGroups();wasCollapsed=c}
  function collapse(){const b=$('[data-v17=collapse]');if(!b)return;if(!isCollapsed())saveGroups();passCollapse=true;b.click();passCollapse=false;setTimeout(()=>{watchGroups();window.dispatchEvent(new Event('resize'))},50)}
  const isCollapsed=()=>!!$('#app .layout.v17-collapsed');

  /* ---------- Appearance menu ---------- */
  const ICON='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M4 7h10M18 7h2M4 17h4M12 17h8"/><circle cx="16" cy="7" r="2"/><circle cx="10" cy="17" r="2"/></svg>';
  const I={side:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="3" y="4" width="18" height="16" rx="3"/><path d="M9 4v16"/></svg>',
    hide:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><rect x="3" y="4" width="18" height="16" rx="3"/><path d="M9 4v16M5 9l2 3-2 3"/></svg>',
    dock:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="3" y="4" width="18" height="16" rx="3"/><rect x="7" y="14" width="10" height="3" rx="1.5"/></svg>',
    motion:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M4 12h4l3-7 4 14 3-7h2"/></svg>'};
  let menu=null;
  function closeMenu(){if(!menu)return;menu.remove();menu=null;const b=$('.topbar .v17-collapse');if(b)b.setAttribute('aria-expanded','false')}
  function row(key,label,icon,on){return `<button type="button" role="menuitemcheckbox" data-sv-opt="${key}" aria-checked="${on}">${icon}<span>${label}</span><i class="sv-switch"></i></button>`}
  function renderMenu(){
    if(!menu)return;
    menu.innerHTML='<h4>Aparência</h4>'+row('sidebar','Menu lateral',I.hide,!sideOff())+(sideOff()?'':row('side','Menu lateral recolhido',I.side,isCollapsed()))+row('dock','Barra de atalhos inferior',I.dock,store.get('sv-dock','on')!=='off')+'<hr>'+row('solid','Caixas lisas (sem vidro)',I.side,store.get('sv-solid','off')==='on')+row('motion','Animações',I.motion,!motionReduced());
  }
  function openMenu(btn){
    closeMenu();menu=document.createElement('div');menu.className='sv-menu';menu.setAttribute('role','menu');document.body.appendChild(menu);renderMenu();
    const r=btn.getBoundingClientRect();menu.style.left=Math.max(8,r.left)+'px';menu.style.top=(r.bottom+10)+'px';btn.setAttribute('aria-expanded','true');
    menu.addEventListener('click',e=>{const o=e.target.closest('[data-sv-opt]');if(!o)return;const k=o.dataset.svOpt;
      if(k==='side')collapse();
      if(k==='solid'){store.set('sv-solid',store.get('sv-solid','off')==='on'?'off':'on');applySolid()}
      if(k==='sidebar'){store.set('sv-side',sideOff()?'on':'off');if(sideOff()&&store.get('sv-dock','on')==='off'){store.set('sv-dock','on');window.dispatchEvent(new Event('sv-dock-change'))}applySide()}
      if(k==='dock'){store.set('sv-dock',store.get('sv-dock','on')==='off'?'on':'off');if(store.get('sv-dock')==='off'&&sideOff()){store.set('sv-side','on');applySide()}window.dispatchEvent(new Event('sv-dock-change'))}
      if(k==='motion'){store.set('sv-motion',motionReduced()?'full':'reduced');applyMotion()}
      setTimeout(renderMenu,30)});
  }
  document.addEventListener('click',e=>{
    const btn=e.target.closest('.topbar .v17-collapse');
    if(btn&&!passCollapse){e.preventDefault();e.stopImmediatePropagation();menu?closeMenu():openMenu(btn);return}
    const top=e.target.closest('#side .side-top');
    if(top&&innerWidth>900&&!e.target.closest('button:not(.v17-collapse),input,select')){e.preventDefault();e.stopImmediatePropagation();collapse();return}
    if(menu&&!e.target.closest('.sv-menu'))closeMenu();
  },true);
  document.addEventListener('keydown',e=>{if(e.key==='Escape')closeMenu()});

  function decorate(){
    const b=$('.topbar .v17-collapse');
    if(b&&!b.dataset.svUi){b.dataset.svUi='1';b.innerHTML=ICON;b.title='Aparência';b.setAttribute('aria-label','Aparência');b.setAttribute('aria-haspopup','menu');b.setAttribute('aria-expanded',menu?'true':'false')}
    const top=$('#side .side-top');if(top&&!top.title)top.title='Recolher ou expandir menu';
  }

  /* ---------- Tooltips in the collapsed sidebar ---------- */
  let tip=null;
  document.addEventListener('pointerover',e=>{
    const a=e.target.closest('#app .layout.v17-collapsed #side a.nav-item');
    if(!a){if(tip&&!e.target.closest('#side')){tip.remove();tip=null}return}
    const text=a.textContent.trim();if(!text)return;
    if(!tip){tip=document.createElement('div');tip.className='sv-side-tip';document.body.appendChild(tip)}
    tip.textContent=text;const r=a.getBoundingClientRect();tip.style.left=(r.right+12)+'px';tip.style.top=(r.top+r.height/2-15)+'px';
    tip.style.animation='none';void tip.offsetWidth;tip.style.animation='';
  });
  document.addEventListener('pointerout',e=>{if(tip&&e.target.closest('#side a.nav-item')&&!e.relatedTarget?.closest?.('#side a.nav-item')){tip.remove();tip=null}});

  /* ---------- Cursor spotlight ---------- */
  const SPOT='.content :is(.panel,.metric,.module-stat,.kanban-col,.kanban-cards > *,.ops-card,.v16-card,.table-wrap), :is(.layout,#modal) :is(.btn,.iconbtn), .sv-dock a, .auth-card, .sv-auth-preview, .auth-layout :is(button[type=submit],.btn), .sv-landing-glass';
  const spot=document.createElement('div');spot.className='sv-spot';
  const glow=document.createElement('div');glow.className='sv-spot-glow';
  let cur=null,lastEv=null;
  function place(){
    if(!cur||!cur.isConnected||motionReduced()){spot.classList.remove('on');glow.classList.remove('on');cur=null;return}
    const r=cur.getBoundingClientRect(),cs=getComputedStyle(cur);
    for(const el of [spot,glow]){Object.assign(el.style,{left:r.left+'px',top:r.top+'px',width:r.width+'px',height:r.height+'px'});
      el.style.setProperty('--r',cs.borderRadius||'22px');
      if(lastEv){el.style.setProperty('--x',(lastEv.clientX-r.left)+'px');el.style.setProperty('--y',(lastEv.clientY-r.top)+'px')}}
  }
  document.addEventListener('pointermove',e=>{
    if(e.pointerType!=='mouse'||document.querySelector('#app > .layout')){cur=null;spot.classList.remove('on');glow.classList.remove('on');return}lastEv=e;
    const el=e.target.closest?.(SPOT)||null;
    if(el!==cur){cur=el;spot.classList.toggle('on',!!el);glow.classList.toggle('on',!!el)}
    if(!spot.isConnected){document.body.appendChild(glow);document.body.appendChild(spot)}
    place();
  },{passive:true});
  addEventListener('scroll',place,{passive:true,capture:true});

  /* ---------- Instant colour preview (Identidade do CRM) ----------
     Sets the same CSS variables the CRM's applyAppearance() sets; saving the form applies the exact values. */
  function preview(hex){
    const n=parseInt(hex.slice(1),16),rgb=[n>>16&255,n>>8&255,n&255],R=document.documentElement.style;
    const lum=c=>{c/=255;return c<=.03928?c/12.92:Math.pow((c+.055)/1.055,2.4)},L=.2126*lum(rgb[0])+.7152*lum(rgb[1])+.0722*lum(rgb[2]);
    const dark=document.documentElement.dataset.theme==='dark',mix=(t,k)=>rgb.map(c=>Math.round(c+(t-c)*k));
    const txt=dark?(L<.25?mix(255,.25):rgb):(L>.45?mix(0,.35):rgb),hov=mix(dark?255:0,.12),dk=mix(0,.3),ink=L>.5?'#111':'#fff';
    R.setProperty('--accent','rgb('+txt.join(',')+')');R.setProperty('--accent-rgb',txt.join(','));R.setProperty('--accent-hover','rgb('+hov.join(',')+')');
    R.setProperty('--accent-soft','rgba('+rgb.join(',')+',.14)');R.setProperty('--accent-dark','rgb('+dk.join(',')+')');
    R.setProperty('--brand-secondary',hex);R.setProperty('--brand-secondary-rgb',rgb.join(','));R.setProperty('--sv-brand-fill',hex);R.setProperty('--sv-brand-fill-ink',ink);R.setProperty('--brand-ink',ink);
    document.documentElement.dataset.companyBrand='true';
  }
  document.addEventListener('change',e=>{
    if(e.target.name!=='svAccent'||!e.target.closest('#sv-crm-brand-form'))return;
    preview(e.target.value);
  });

  /* ---------- Back button: browser history inside the CRM (no new function) ---------- */
  const BACK='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 6l-6 6 6 6"/></svg>';
  let trail=[];try{trail=JSON.parse(sessionStorage.getItem('sv-trail')||'[]')}catch{}
  const routeKey=()=>location.hash.replace(/^#\/?/,'')||'dashboard';
  function track(){const r=routeKey();if(trail[trail.length-1]===r)return;if(trail[trail.length-2]===r)trail.pop();else trail.push(r);trail=trail.slice(-30);try{sessionStorage.setItem('sv-trail',JSON.stringify(trail))}catch{}}
  addEventListener('hashchange',track);track();
  function backButton(){
    const hint=$('#app .layout .content .page-head .section-hint');if(!hint||hint.previousElementSibling?.classList.contains('sv-back'))return;
    if(routeKey().split(/[/?]/)[0]==='dashboard'||trail.length<2)return;
    if([...document.querySelectorAll('#app .layout .content .page-head .head-actions :is(a,button)')].some(x=>/voltar/i.test(x.textContent)))return;
    const prev=trail[trail.length-2]||'dashboard';
    const b=document.createElement('button');b.type='button';b.className='sv-back';b.innerHTML=BACK+'<span>Voltar</span>';b.title='Voltar para a tela anterior';
    b.addEventListener('click',()=>{if(history.length>1)history.back();else location.hash='/'+prev});
    hint.before(b);
  }
  /* glow must not stay on an element that is gone or no longer under the mouse */
  function checkSpot(){if(cur&&(!cur.isConnected||!cur.matches(':hover'))){cur=null;spot.classList.remove('on');glow.classList.remove('on')}}
  addEventListener('hashchange',()=>{cur=null;spot.classList.remove('on');glow.classList.remove('on')});

  let raf=0;const later=()=>{cancelAnimationFrame(raf);raf=requestAnimationFrame(()=>{decorate();watchGroups();backButton();checkSpot();if(menu&&!$('.topbar .v17-collapse'))closeMenu()})};
  const boot=()=>{new MutationObserver(()=>{backButton();later()}).observe(document.getElementById('app'),{childList:true,subtree:true});later()};
  document.readyState==='loading'?document.addEventListener('DOMContentLoaded',boot):boot();
})();
