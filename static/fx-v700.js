/* V700 presentation layer, loaded after the other fx-*.js and before app.js.
   It only decorates what app.js renders and observes what already happens (fetch, toasts, clicks).
   It never changes data, responses, handlers or routes. Sections follow PLANO-VISUAL-V700.md. */
(function(){
  const $=(s,r=document)=>r.querySelector(s),$$=(s,r=document)=>[...r.querySelectorAll(s)];
  const reduced=()=>{try{return localStorage.getItem('sv-motion')==='reduced'}catch{return false}};
  const escapeHtml=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const EASE='cubic-bezier(.2,.8,.2,1)';
  const svg=(d,extra='')=>`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" ${extra}>${d}</svg>`;

  /* =========================== BLOCO 1 =========================== */

  /* ---------- 24. Text symbols become line icons ---------- */
  const ICONS={
    '＋':['plus',svg('<path d="M12 5v14M5 12h14"/>')],
    '+':['plus',svg('<path d="M12 5v14M5 12h14"/>')],
    '←':['back',svg('<path d="M19 12H5M11 6l-6 6 6 6"/>')],
    '☀':['sun',svg('<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M4.6 4.6l1.4 1.4M18 18l1.4 1.4M2.5 12h2M19.5 12h2M4.6 19.4L6 18M18 6l1.4-1.4"/>')],
    '☾':['moon',svg('<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>')],
    '☆':['star',svg('<path d="M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8L3.5 9.7l5.9-.9z"/>')],
    '★':['star-on',svg('<path d="M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8L3.5 9.7l5.9-.9z"/>')],
    '☰':['menu',svg('<path d="M4 7h16M4 12h16M4 17h10"/>')]
  };
  const ICON_HOST='button,a,summary,[role=button],.theme-option';
  function iconize(root){
    if(!root)return;
    const found=[],w=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);
    for(let n=w.nextNode();n;n=w.nextNode()){
      const t=n.nodeValue,c=t&&t.trimStart()[0];if(!c||!ICONS[c])continue;
      const p=n.parentElement;if(!p||!p.closest(ICON_HOST)||p.closest('svg,.sv-ic,option,select,textarea'))continue;
      /* "+" only counts when it starts a label such as "+ Novo" (never numbers like "+55") */
      if(c==='+'&&!/^\+\s+\p{L}/u.test(t.trimStart()))continue;
      if(n.previousSibling&&n.previousSibling.nodeType===1&&!n.previousSibling.classList?.contains('sv-ic')&&n.previousSibling.textContent.trim())continue;
      found.push(n);
    }
    for(const n of found){
      const t=n.nodeValue.trimStart(),c=t[0],rest=t.slice(1).replace(/^\s+/,''),[name,html]=ICONS[c];
      const s=document.createElement('span');s.className='sv-ic sv-ic-'+name+(rest.trim()?'':' sv-ic-only');s.innerHTML=html;
      n.parentNode.insertBefore(s,n);n.nodeValue=rest;
    }
  }

  /* ---------- 14. Progress bar while /api calls run (observes fetch, response untouched) ---------- */
  const bar=document.createElement('div');bar.id='sv-progress';bar.innerHTML='<i></i>';
  let active=0,showT=0,trickle=0,width=0;
  const setW=v=>{width=v;bar.firstChild.style.width=v+'%'};
  function apiStart(){
    active++;if(active>1)return;
    clearTimeout(showT);bar.classList.remove('done');
    showT=setTimeout(()=>{if(!active)return;if(!bar.isConnected)document.body.appendChild(bar);setW(8);bar.classList.add('on');
      clearInterval(trickle);trickle=setInterval(()=>setW(width+(90-width)*.12),260)},140);
  }
  function apiEnd(){
    active=Math.max(0,active-1);if(active)return;
    clearTimeout(showT);clearInterval(trickle);
    if(!bar.classList.contains('on'))return;
    bar.classList.add('done');setTimeout(()=>{if(active)return;bar.classList.remove('on');setTimeout(()=>{if(!active){bar.classList.remove('done');setW(0)}},380)},220);
  }
  const isApi=input=>{try{const u=new URL(typeof input==='string'?input:input.url,location.href);return u.origin===location.origin&&u.pathname.startsWith('/api/')}catch{return false}};
  const prevFetch=window.fetch;
  window.fetch=function(input,init){
    if(!isApi(input))return prevFetch.apply(this,arguments);
    apiStart();
    const method=String(init?.method||(typeof input!=='string'&&input?.method)||'GET').toUpperCase();
    window.dispatchEvent(new CustomEvent('sv-api-start',{detail:{method}}));
    let p;try{p=prevFetch.apply(this,arguments)}catch(e){apiEnd();throw e}
    return Promise.resolve(p).then(r=>{apiEnd();window.dispatchEvent(new CustomEvent('sv-api',{detail:{method,ok:r.ok,status:r.status}}));return r},
      e=>{apiEnd();window.dispatchEvent(new CustomEvent('sv-api',{detail:{method,ok:false,status:0}}));throw e});
  };

  /* ---------- 2. Skeleton in place of "Carregando..." ---------- */
  const LOADING=/^\s*(☀\s*)?Carregando/i;
  function skeletonPage(){
    return '<div class="sv-skel-page" aria-hidden="true"><div class="sv-skel-head"><i class="sv-skel-bar"></i><i class="sv-skel-bar"></i></div>'+
      '<div class="sv-skel-cards"><i class="sv-skel-bar"></i><i class="sv-skel-bar"></i><i class="sv-skel-bar"></i><i class="sv-skel-bar"></i></div>'+
      '<div class="sv-skel-table"><i class="sv-skel-bar"></i><i class="sv-skel-bar"></i><i class="sv-skel-bar"></i><i class="sv-skel-bar"></i><i class="sv-skel-bar"></i></div></div>';
  }
  function skeletons(root){
    for(const el of $$('.loading',root)){
      if(el.classList.contains('sv-skel')){if(!$('.sv-skel-page',el)&&!LOADING.test(el.textContent))el.classList.remove('sv-skel');continue}
      if(!LOADING.test(el.textContent)||el.children.length)continue;
      const txt=el.textContent;el.classList.add('sv-skel');el.setAttribute('aria-busy','true');
      el.innerHTML='<span class="sv-skel-text">'+txt.replace(/[<&]/g,c=>c==='<'?'&lt;':'&amp;')+'</span>'+skeletonPage();
    }
    for(const el of $$('.sv-skel-line',root))if(el.children.length||!LOADING.test(el.textContent))el.classList.remove('sv-skel-line');
    for(const el of $$('p,div,span',root)){
      if(el.children.length||el.classList.contains('sv-skel-line')||el.classList.contains('loading')||el.closest('button,select,option,label,.sv-skel,#toast,.startup')||el.classList.contains('startup'))continue;
      if(LOADING.test(el.textContent)&&el.textContent.length<60)el.classList.add('sv-skel-line');
    }
  }

  /* ---------- 3. Empty screens ---------- */
  const EMPTY_ART='<svg viewBox="0 0 132 96" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+
    '<ellipse cx="66" cy="88" rx="44" ry="4" stroke-opacity=".25"/>'+
    '<g class="sv-e-float"><rect x="30" y="22" width="72" height="54" rx="10" stroke-opacity=".9"/><path d="M30 36h72" stroke-opacity=".5"/>'+
    '<circle cx="39" cy="29" r="1.6" fill="currentColor" stroke="none"/><circle cx="45" cy="29" r="1.6" fill="currentColor" stroke="none" opacity=".6"/>'+
    '<path d="M42 50h30M42 60h48M42 68h20" stroke-opacity=".55"/></g>'+
    '<g stroke-opacity=".8"><circle cx="104" cy="16" r="6"/><path d="M104 4v3M104 25v3M92 16h3M113 16h3M95.5 7.5l2 2M110.5 22.5l2 2M95.5 24.5l2-2M110.5 9.5l2-2"/></g>'+
    '<path d="M16 30l3 3M19 30l-3 3M118 58l2.5 2.5M120.5 58l-2.5 2.5" stroke-opacity=".45"/></svg>';
  function empties(root){
    for(const el of $$('.empty',root)){
      if(el.classList.contains('sv-empty'))continue;
      el.classList.add('sv-empty');
      const first=el.firstElementChild;
      if(first&&first.tagName==='DIV'&&first.textContent.trim().length<=2){first.className='sv-empty-art';first.innerHTML=EMPTY_ART}
      const create=el.closest('.content')?$('.content .page-head .head-actions .btn.primary'):null;
      if(create&&!el.querySelector('.sv-empty-cta')){
        const b=document.createElement('button');b.type='button';b.className='btn primary sv-empty-cta';b.innerHTML=create.innerHTML;
        b.addEventListener('click',e=>{e.preventDefault();e.stopPropagation();const real=$('.content .page-head .head-actions .btn.primary');if(real)real.click()});
        el.appendChild(b);
      }
    }
  }

  /* ---------- 8. Toast timer bar + 73. saved check on the button that saved ---------- */
  let lastPress=null;
  const PRESS='button[type=submit],.btn.primary,button.primary,input[type=submit]';
  document.addEventListener('click',e=>{const b=e.target.closest(PRESS);if(b&&b.closest('#modal,.layout,.auth-layout'))lastPress={el:b,t:Date.now()}},true);
  document.addEventListener('submit',e=>{const b=e.submitter;if(b)lastPress={el:b,t:Date.now()}},true);
  function savedCheck(){
    const p=lastPress;lastPress=null;
    if(!p||Date.now()-p.t>8000||!p.el.isConnected||p.el.classList.contains('sv-saved')||!p.el.offsetParent)return;
    const el=p.el;el.classList.add('sv-saved');setTimeout(()=>el.classList.remove('sv-saved'),1300);
  }
  function watchToast(){
    const t=$('#toast');if(!t||t.dataset.sv700)return;t.dataset.sv700='1';
    const obs=new MutationObserver(()=>{
      if(t.classList.contains('show')&&!t.classList.contains('sv-t-run')){
        void t.offsetWidth;t.classList.add('sv-t-run');
        if(!t.classList.contains('bad'))savedCheck();else lastPress=null;
        window.dispatchEvent(new CustomEvent('sv-toast',{detail:{bad:t.classList.contains('bad'),text:t.textContent}}));
      }
      obs.takeRecords();
    });
    obs.observe(t,{attributes:true,attributeFilter:['class'],childList:true,characterData:true,subtree:true});
  }

  /* ---------- 13. Page entrance: same soft sequence on screens without cards ---------- */
  let armed=0;
  addEventListener('hashchange',()=>{armed=performance.now()});
  function entranceFallback(){
    if(!armed||reduced())return;
    const content=$('#app .layout .content');if(!content||$('.sv-skel,.sv-skel-line',content))return;
    if(performance.now()-armed<320)return;
    armed=0;
    if(content.getAnimations({subtree:true}).length)return;
    [...content.children].slice(0,8).forEach(el=>el.animate([{opacity:.88},{opacity:1}],{duration:100,easing:EASE}));
  }

  const hooks=[];
  /* =========================== BLOCO 2 =========================== */

  /* ---------- 1. Metric cards: line icons in place of the text glyphs ---------- */
  const GLYPHS={
    '♧':svg('<circle cx="9" cy="8" r="3.2"/><path d="M3.5 19a5.5 5.5 0 0 1 11 0"/><circle cx="17" cy="9" r="2.4"/><path d="M15.5 14.2A4.5 4.5 0 0 1 21 18.5"/>'),
    '▤':svg('<path d="M7 3.5h7l4 4V20a.5.5 0 0 1-.5.5h-10A.5.5 0 0 1 7 20z"/><path d="M14 3.5V8h4M9.5 12h6M9.5 15.5h6"/>'),
    '%':svg('<path d="M18 6L6 18"/><circle cx="7.5" cy="7.5" r="2.3"/><circle cx="16.5" cy="16.5" r="2.3"/>'),
    '◈':svg('<rect x="3" y="6" width="18" height="12" rx="2.5"/><circle cx="12" cy="12" r="2.6"/><path d="M6.5 9.5v.01M17.5 14.5v.01"/>'),
    '▦':svg('<rect x="3.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.5"/>'),
    '◷':svg('<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>'),
    '◎':svg('<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="4.5"/><circle cx="12" cy="12" r="1" fill="currentColor"/>'),
    '▢':svg('<rect x="3.5" y="5" width="17" height="15.5" rx="2.5"/><path d="M3.5 10h17M8 3v4M16 3v4"/>'),
    '⌕':svg('<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/>'),
    '✓':svg('<circle cx="12" cy="12" r="8.5"/><path d="M8.2 12.3l2.6 2.6 5-5.2"/>')
  };
  const GLYPH_HOST='.metric-ic,.dashboard-date,.panel-head h2,[title="Horário de Brasília"],.btn';
  function glyphs(root){
    const found=[],w=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);
    for(let n=w.nextNode();n;n=w.nextNode()){
      const t=n.nodeValue,c=t&&t.trimStart()[0];if(!c||!GLYPHS[c])continue;
      const p=n.parentElement;if(!p||!p.closest(GLYPH_HOST)||p.closest('svg,.sv-ic'))continue;
      if(c==='%'&&!p.classList.contains('metric-ic'))continue;
      found.push(n);
    }
    for(const n of found){
      const t=n.nodeValue.trimStart(),rest=t.slice(1).replace(/^[\s\u00a0]+/,'');
      const s=document.createElement('span');s.className='sv-ic sv-ic-glyph'+(rest.trim()?'':' sv-ic-only');s.innerHTML=GLYPHS[t[0]];
      n.parentNode.insertBefore(s,n);n.nodeValue=rest;
    }
  }

  /* ---------- 12. Greeting by time of day + summary of the day (data already on the page) ---------- */
  const greet=()=>{const h=new Date().getHours();return h<5?'Boa noite':h<12?'Bom dia':h<18?'Boa tarde':'Boa noite'};
  function greeting(){
    const line=$('#app .content .dashboard-heading .dashboard-date');if(!line)return;
    for(const n of [...line.childNodes]){
      if(n.nodeType!==3)continue;const m=n.nodeValue.match(/Olá,\s*([^!]+?)\s*!?\s*$/);if(!m)continue;
      const name=m[1].trim();n.nodeValue=n.nodeValue.slice(0,m.index);
      const b=document.createElement('b');b.className='sv-greet';b.textContent=greet()+', '+name;line.appendChild(b);
    }
    const head=line.closest('.dashboard-heading');if(!head||$('.sv-day-summary',head))return;
    const content=head.closest('.content'),today=new Date().toLocaleDateString('pt-BR');
    const pending=$('.task-stat-row .stat-amber strong',content),inst=$('.project-kpis > div:first-child strong',content);
    const dueToday=$$('.dashboard-grid .compact-row .date-pill',content).filter(x=>x.textContent.trim()===today).length;
    const parts=[];
    if(dueToday)parts.push(dueToday+(dueToday>1?' tarefas vencem hoje':' tarefa vence hoje'));
    if(pending){const v=parseInt(pending.textContent.replace(/\D/g,''),10)||0;parts.push(v?v+(v>1?' tarefas pendentes':' tarefa pendente'):'nenhuma tarefa pendente')}
    if(inst){const v=parseInt(inst.textContent.replace(/\D/g,''),10)||0;if(v)parts.push(v+(v>1?' instalações abertas':' instalação aberta'))}
    if(!parts.length)return;
    const p=document.createElement('p');p.className='sv-day-summary';
    p.innerHTML='<span class="sv-ic">'+GLYPHS['◷']+'</span><span>Hoje: '+parts.join(' · ')+'</span>';
    line.after(p);
  }

  /* ---------- 22. Money counting up + green or red when a number went up or down ---------- */
  const MONEY=/^R\$\s?(-?[\d.]+,\d{2})$/;
  const parseBR=t=>Number(String(t).replace(/[^\d,-]/g,'').replace(/\./g,'').replace(',','.'));
  function money(content){
    if(reduced())return;
    for(const el of $$(':is(.sv434-dashboard,.finance-snap,.sv434-funnel,.v18-recent) :is(strong,b,span)',content)){
      if(el.children.length||el.dataset.svCount)continue;
      const txt=el.textContent.trim(),m=txt.match(MONEY);if(!m)continue;el.dataset.svCount='1';
      const val=parseBR(m[1]);if(!isFinite(val)||!val)continue;
      const fmt=v=>'R$ '+v.toLocaleString('pt-BR',{minimumFractionDigits:2,maximumFractionDigits:2}),t0=performance.now();
      const step=now=>{if(!el.isConnected)return;const k=Math.min(1,(now-t0)/900),e=1-Math.pow(1-k,3);if(k<1){el.textContent=fmt(val*e);requestAnimationFrame(step)}else el.textContent=txt};
      requestAnimationFrame(step);
    }
  }
  let lastMetrics={},metricsLayout=null;
  function trends(content){
    const layout=content.closest('.layout');if(layout!==metricsLayout){metricsLayout=layout;lastMetrics={}}
    const last=lastMetrics;
    let dirty=false;
    for(const card of $$('.metrics .metric',content)){
      if(card.dataset.svTrend)continue;card.dataset.svTrend='1';
      const label=$('small',card)?.textContent.trim(),num=$('strong',card);if(!label||!num)continue;
      const v=parseBR(num.textContent);if(!isFinite(v))continue;
      if(label in last&&last[label]!==v){
        const up=v>last[label];num.classList.add(up?'sv-up':'sv-down');card.classList.add(up?'sv-went-up':'sv-went-down');
        setTimeout(()=>{num.classList.remove('sv-up','sv-down');card.classList.remove('sv-went-up','sv-went-down')},3200);
      }
      if(last[label]!==v){last[label]=v;dirty=true}
    }
    // Financial metrics are never persisted on shared browsers.
  }

  /* ---------- 78. First steps list on the dashboard (uses the "Finalize a configuração" notice) ---------- */
  const CHECK=svg('<path d="M5 12.5l4.5 4.5L19 7.5"/>','stroke-width="2.6"');
  function firstSteps(content){
    const heading=$('.dashboard-heading',content);if(!heading||$('.sv-first-steps',content))return;
    const metrics=$('.metrics',content);if(!metrics)return;
    const metricVal=label=>{const card=$$('.metric',metrics).find(c=>($('small',c)?.textContent||'').toLowerCase().includes(label));return card?parseBR($('strong',card).textContent)||0:null};
    const leads=metricVal('leads'),props=metricVal('propostas');
    const setup=$('.v240-setup',content),missingTxt=setup?($('p',setup)?.textContent||'').toLowerCase():'';
    const logoDone=!!$('#app .sv-workspace-logo-img');
    const steps=[
      ['Logo da empresa',logoDone,'#/branding'],
      ['Cores e prazos dos leads',setup?!missingTxt.includes('cores'):true,'#/settings'],
      ['Custos e premissas solares',setup?!missingTxt.includes('custos'):true,'#/settings'],
      ['Primeiro lead',leads==null?null:leads>0,'#/leads'],
      ['Primeira proposta',props==null?null:props>0,'#/proposals']
    ].filter(s=>s[1]!==null);
    const done=steps.filter(s=>s[1]).length;if(done===steps.length)return;
    const box=document.createElement('section');box.className='panel sv-first-steps';box.setAttribute('aria-label','Primeiros passos');
    box.innerHTML='<header><div><b>Primeiros passos</b><small>'+done+' de '+steps.length+' concluídos</small></div><i class="sv-fs-bar"><i style="width:'+Math.round(done*100/steps.length)+'%"></i></i></header><ol>'+
      steps.map(([t,ok,href])=>'<li class="'+(ok?'is-done':'')+'"><a href="'+href+'"><span class="sv-fs-dot">'+(ok?CHECK:'')+'</span><span>'+t+'</span></a></li>').join('')+'</ol>';
    if(setup){setup.classList.add('sv-has-steps');setup.after(box)}else heading.after(box);
  }

  function dashboard(){
    const content=$('#app .layout .content');if(!content||!$('.dashboard-heading',content))return;
    glyphs(content);greeting();money(content);
    /* wait for the count-up of the numbers to finish before reading them */
    const head=$('.dashboard-heading',content);
    if(!head.dataset.svDash){head.dataset.svDash='1';setTimeout(()=>{if(!head.isConnected)return;const c=head.closest('.content');trends(c)},1150)}
  }
  hooks.push(dashboard);
  hooks.push(()=>{const t=$('#app .topbar');if(t)glyphs(t)});
  /* V740: os ícones dos cartões de números viram desenho em todas as telas (antes só no painel; nas outras o quadrado ficava vazio) */
  hooks.push(()=>{const c=$('#app .layout .content');if(c)glyphs(c);const m=$('#modal');if(m)glyphs(m)});
  /* V750: telas sem desenho próprio mostravam o ícone genérico (círculo com +) no menu e na busca */
  const NAV_ICONS={
    adminops:'<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h4"/>',
    powers:'<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/><path d="M8 17c1.2-1.8 2.2-1.8 3 0s1.8 1.8 3 0"/>',
    'solar-financing':'<rect x="3" y="7" width="18" height="12" rx="2"/><path d="M3 11h18M16 15h2"/><path d="M8 3v2M5.5 4.5l1 1M10.5 4.5l-1 1"/>',
    operations:'<path d="M3 12h4l3-7 4 14 3-7h4"/>',
    'api-center':'<path d="M9 3v4M15 3v4"/><path d="M7 7h10v4a5 5 0 0 1-10 0z"/><path d="M12 16v5"/>',
    prospecting:'<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3.5"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3"/>'
  };
  function navIcons(){
    try{if(typeof iconPaths==='object')for(const k in NAV_ICONS)if(!iconPaths[k])iconPaths[k]=NAV_ICONS[k]}catch(e){}
    for(const svg of document.querySelectorAll('#app a[href^="#/"] svg,#app [data-route] svg')){
      if(svg.dataset.svNi||!svg.innerHTML.includes('M12 8v8M8 12h8'))continue;
      const a=svg.closest('a[href^="#/"],[data-route]');if(!a)continue;
      const k=(a.getAttribute('href')||'#/'+a.dataset.route).slice(2).split(/[?/]/)[0];
      if(NAV_ICONS[k]){svg.innerHTML=NAV_ICONS[k];svg.dataset.svNi='1'}
    }
  }
  hooks.push(navIcons);
  /* V750: a etiqueta verde pegava palavras como Desativado e Inativa (contêm "ativa"); estas ficam neutras */
  hooks.push(()=>{for(const t of document.querySelectorAll('#app .tag.green,#modal .tag.green')){if(/^\s*(desativ|inativ|não |nao |sem )/i.test(t.textContent)){t.classList.remove('green');t.classList.add('gray')}}});

  /* =========================== BLOCO 9 =========================== */
  const store={get:(k,d=null)=>{try{const v=localStorage.getItem(k);return v==null?d:v}catch{return d}},set:(k,v)=>{try{v==null?localStorage.removeItem(k):localStorage.setItem(k,v)}catch{}}};

  /* ---------- 51. Company logo (when registered) on the login and the loading screen ---------- */
  // The company logo belongs to the current authenticated workspace only.
  function rememberLogo(){}
  function logoImg(cls){const img=$('#app .layout .sv-workspace-logo-img');if(!img||!/^data:image\/(png|jpe?g);base64,/.test(img.src))return null;const i=new Image();i.className=cls;i.alt='Logotipo da empresa';i.src=img.src;return i}
  function startupLogo(){}

  /* ---------- 57. Phrases turning over the silk (no numbers) ---------- */
  const PHRASES=['Propostas com a sua marca, prontas para enviar.','Funil, agenda e financeiro no mesmo lugar.','Do primeiro contato ao pós-venda, sem planilhas.','Cada instalação acompanhada de perto.'];
  function rotator(story){
    if($('.sv-auth-rotator',story))return;
    const box=document.createElement('p');box.className='sv-auth-rotator';box.setAttribute('aria-live','off');
    box.innerHTML='<span class="sv-ic">'+svg('<path d="M12 3l2.2 5.6L20 9.3l-4.4 3.9 1.3 5.8L12 16l-4.9 3 1.3-5.8L4 9.3l5.8-.7z"/>')+'</span><span class="sv-rot-text"></span>';
    const txt=box.lastChild;let i=0;txt.textContent=PHRASES[0];
    const p=$('p',story);(p||story.lastElementChild).after(box);
    const id=setInterval(()=>{
      if(!box.isConnected){clearInterval(id);return}
      i=(i+1)%PHRASES.length;
      if(reduced()){txt.textContent=PHRASES[i];return}
      txt.animate([{opacity:1,transform:'none'},{opacity:0,transform:'translateY(-8px)'}],{duration:260,easing:EASE}).onfinish=()=>{txt.textContent=PHRASES[i];txt.animate([{opacity:0,transform:'translateY(8px)'},{opacity:1,transform:'none'}],{duration:360,easing:EASE})};
    },3400);
  }

  /* ---------- 53 Caps Lock, 54 error under the field, 55 last e-mail, 56 sliding card ---------- */
  let lastAuthRoute=null;
  const authRoute=()=>(location.hash.replace(/^#\/?/,'').split(/[/?]/)[0])||'';
  function auth(){
    rememberLogo();startupLogo();
    const layout=$('#app .auth-layout');
    const story=layout&&$('.auth-panel .sv-auth-story',layout);if(story)rotator(story);
    if(layout){for(const host of $$('.auth-panel > .brand, .sv-auth-mobile-brand',layout)){if(host.querySelector('.sv-auth-company-logo'))continue;const i=logoImg('sv-auth-company-logo');if(i)host.appendChild(i)}}
    const card=$('#app :is(#auth-form,.checkout-main > .panel)');
    const r=authRoute();
    if(card&&!card.dataset.svSlide){
      card.dataset.svSlide='1';
      const order=['entrar','esqueci','recuperar','cadastro'],from=order.indexOf(lastAuthRoute),to=order.indexOf(r);
      /* V710: a troca entre as telas agora some e reaparece (ver "Login: brilho ao digitar"), sem o deslize */
      void from;void to;
    }
    if(card)lastAuthRoute=r;
    const form=$('#auth-form');if(!form||form.dataset.sv700)return;form.dataset.sv700='1';
    const signup=!!form.querySelector('[name=invite]'),email=form.elements.email,pw=form.elements.password;
    if(!signup&&email)email.autocomplete='username';
    const field=pw&&pw.closest('label');if(!field)return;
    const caps=document.createElement('small');caps.className='sv-caps';caps.hidden=true;
    caps.innerHTML='<span class="sv-ic">'+svg('<path d="M12 4l7 8h-4v4H9v-4H5z"/><path d="M9 20h6"/>')+'</span>Caps Lock ligado';
    const err=document.createElement('small');err.className='sv-auth-err';err.hidden=true;err.setAttribute('role','alert');
    field.after(caps,err);
    const chk=e=>{if(e.getModifierState)caps.hidden=!e.getModifierState('CapsLock')};
    pw.addEventListener('keydown',chk);pw.addEventListener('keyup',chk);pw.addEventListener('blur',()=>{caps.hidden=true});
    form.addEventListener('input',()=>{if(!err.hidden){err.hidden=true;form.classList.remove('sv-auth-bad')}});
  }

  window.addEventListener('sv-toast',e=>{
    if(!e.detail.bad)return;const form=$('#auth-form'),err=form&&$('.sv-auth-err',form.parentNode)||form&&form.querySelector('.sv-auth-err');if(!err)return;
    err.textContent=e.detail.text;err.hidden=false;form.classList.add('sv-auth-bad');
  });
  hooks.push(auth);

  /* =========================== BLOCO 11 =========================== */
  const phone=()=>matchMedia('(max-width:900px)').matches;

  /* ---------- 30. Tables: each cell gets its column name, so the phone CSS can stack them as cards ---------- */
  function tableCards(content){
    for(const t of $$('table',content)){
      if(t.closest('#modal,.sv-no-cards')||!t.tHead)continue;
      const heads=[...t.tHead.rows[t.tHead.rows.length-1].cells].map(c=>c.textContent.trim());
      if(heads.length<2)continue;
      const sig=heads.join('|')+'#'+(t.tBodies[0]?.rows.length||0);if(t.dataset.svCards===sig)continue;t.dataset.svCards=sig;
      t.classList.add('sv-cards');
      for(const body of t.tBodies)for(const row of body.rows){let i=0;for(const cell of row.cells){if(!cell.hasAttribute('data-label'))cell.setAttribute('data-label',heads[i]||'');i+=cell.colSpan||1}}
    }
  }

  /* ---------- 29. Bottom sheet: drag the handle down to close (uses the modal's own close button) ---------- */
  function sheet(){
    const box=$('#modal .modal-box');if(!box||!phone()||$('.sv-sheet-handle',box))return;
    const h=document.createElement('div');h.className='sv-sheet-handle';h.setAttribute('aria-hidden','true');h.innerHTML='<i></i>';box.prepend(h);
    let y0=null,dy=0;
    h.addEventListener('pointerdown',e=>{y0=e.clientY;dy=0;h.setPointerCapture(e.pointerId);box.classList.add('sv-dragging')});
    h.addEventListener('pointermove',e=>{if(y0==null)return;dy=Math.max(0,e.clientY-y0);box.style.transform='translateY('+dy+'px)'});
    const end=()=>{if(y0==null)return;y0=null;box.classList.remove('sv-dragging');
      if(dy>110){const close=$('#modal .modal-head [data-act=close],#modal [data-close]:not(.overlay)');box.animate([{transform:'translateY('+dy+'px)'},{transform:'translateY(100%)'}],{duration:220,easing:'ease-in'}).onfinish=()=>{box.style.transform='translateY(100%)';if(close)close.click();else box.style.transform=''}}
      else{box.animate([{transform:'translateY('+dy+'px)'},{transform:'none'}],{duration:320,easing:'cubic-bezier(.34,1.56,.64,1)'});box.style.transform=''}};
    h.addEventListener('pointerup',end);h.addEventListener('pointercancel',end);
  }
  hooks.push(()=>{const c=$('#app .layout .content');if(c)tableCards(c);sheet()});

  /* =========================== BLOCO 10 =========================== */

  /* ---------- 40. Loading screen: the SolarViewer mark assembles itself ---------- */
  function startupMark(){
    const st=$('#app > .startup');if(!st||$('.sv-boot',st))return;
    const txt=st.textContent.replace(/^\s*☀\s*/,'').trim();
    const mark=document.createElement('div');mark.className='sv-boot';mark.setAttribute('aria-hidden','true');
    mark.innerHTML='<svg viewBox="0 0 64 64" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">'+
      '<circle class="sv-b-sun" cx="46" cy="16" r="6"/>'+
      '<path class="sv-b-ray" d="M46 4v3M46 25v3M34 16h3M55 16h3"/>'+
      '<path class="sv-b-panel" d="M10 30h34l8 22H18z"/><path class="sv-b-grid" d="M20 30l6 22M31 30l4 22M14 41h37"/></svg>';
    for(const n of [...st.childNodes])if(n.nodeType===3)n.remove();
    const label=document.createElement('span');label.className='sv-boot-text';label.textContent=txt||'Carregando SolarViewer CRM...';
    st.append(mark,label);st.classList.add('sv-boot-on');
  }

  /* ---------- 58, 59, 60, 62, 65, 68. Public site ---------- */
  let landingRaf=0;
  function onLandingScroll(){
    if(landingRaf)return;landingRaf=requestAnimationFrame(()=>{landingRaf=0;
      const land=$('#app .v8-landing');document.documentElement.classList.toggle('sv-scrolled',!!land&&scrollY>40);
      if(!land||reduced())return;
      const y=Math.min(scrollY,900),copy=$('.v8-hero-copy',land),screen=$('.v8-screen',land);
      if(copy)copy.style.translate='0 '+(y*-.07).toFixed(1)+'px';
      if(screen)screen.style.setProperty('--sv-par',(y*.05).toFixed(1)+'px');
    })}
  addEventListener('scroll',onLandingScroll,{passive:true});
  let countIo=null;
  const NUMBER=/^(R\$\s?)?(\d[\d.]*(?:,\d+)?)(\s?%|\+)?$/;
  function landingCounts(land){
    if(reduced()||!window.IntersectionObserver)return;
    if(!countIo)countIo=new IntersectionObserver(es=>{for(const e of es){if(!e.isIntersecting)continue;countIo.unobserve(e.target);
      const el=e.target,txt=el.dataset.svNum,m=txt.match(NUMBER);const raw=m[2],dec=(raw.split(',')[1]||'').length,val=Number(raw.replace(/\./g,'').replace(',','.'));
      const fmt=v=>(m[1]||'')+v.toLocaleString('pt-BR',{minimumFractionDigits:dec,maximumFractionDigits:dec})+(m[3]||''),t0=performance.now();
      const step=now=>{if(!el.isConnected)return;const k=Math.min(1,(now-t0)/1100),q=1-Math.pow(1-k,3);if(k<1){el.textContent=fmt(val*q);requestAnimationFrame(step)}else el.textContent=txt};requestAnimationFrame(step)}},{threshold:.6});
    for(const el of $$('section:not(#calculadora):not(#inicio) :is(strong,b,big)',land)){
      if(el.children.length||el.dataset.svNum)continue;const t=el.textContent.trim(),m=t.match(NUMBER);if(!m)continue;
      const v=Number(m[2].replace(/\./g,'').replace(',','.'));if(!isFinite(v)||v<2)continue;
      el.dataset.svNum=t;countIo.observe(el);
    }
  }
  const CMP=[['Planilha e WhatsApp',false,['Contatos e conversas espalhados em vários lugares','Propostas montadas à mão, uma por uma','Ninguém sabe em que etapa está cada cliente','Pós-venda depende da memória da equipe']],
    ['SolarViewer',true,['Leads, funil e propostas no mesmo lugar','Propostas em PDF com a identidade da empresa','Cada etapa visível, do lead à usina instalada','Histórico de manutenção e atendimento organizado']]];
  function compare(land){
    if($('#comparativo',land))return;const after=$('#problemas',land);if(!after)return;
    const sec=document.createElement('section');sec.id='comparativo';sec.className='v8-section sv-compare';
    sec.innerHTML='<div class="v8-wrap"><div class="v8-section-head"><span class="v8-kicker">ANTES E DEPOIS</span><h2>Do improviso para um processo.</h2><p>O que muda quando a rotina sai da planilha e do WhatsApp.</p></div><div class="sv-compare-grid">'+
      CMP.map(([t,good,items])=>'<article class="v8-card sv-cmp '+(good?'is-good':'is-old')+'"><h3>'+(good?'<span class="sv-ic">'+svg('<path d="M12 3l2.2 5.6L20 9.3l-4.4 3.9 1.3 5.8L12 16l-4.9 3 1.3-5.8L4 9.3l5.8-.7z"/>')+'</span>':'')+t+'</h3><ul>'+items.map(i=>'<li><span class="sv-ic">'+(good?svg('<path d="M5 12.5l4.5 4.5L19 7.5"/>','stroke-width="2.4"'):svg('<path d="M7 7l10 10M17 7L7 17"/>','stroke-width="2.2"'))+'</span>'+i+'</li>').join('')+'</ul></article>').join('')+'</div></div>';
    after.after(sec);
  }
  function footer(land){
    const f=$('.v8-footer .v8-wrap',land);if(!f||$('.sv-foot-links',f))return;
    const links=$$('.v8-header nav a',land).map(a=>'<a href="'+a.getAttribute('href')+'">'+a.textContent.trim()+'</a>').join('');
    const nav=document.createElement('nav');nav.className='sv-foot-links';nav.setAttribute('aria-label','Rodapé');
    nav.innerHTML='<div><b>Plataforma</b>'+links+'</div><div><b>Acesso</b><a href="#/entrar">Entrar no CRM</a><a href="#/cadastro">Ativar convite</a><a href="#/contratar">Falar com a gente</a></div>';
    f.classList.add('sv-foot-grid');f.appendChild(nav);
  }
  function landing(){
    startupMark();
    const land=$('#app .v8-landing');document.documentElement.classList.toggle('sv-landing-on',!!land);
    if(!land){document.documentElement.classList.remove('sv-scrolled');return}
    compare(land);footer(land);landingCounts(land);onLandingScroll();
  }
  hooks.push(landing);

  /* =========================== BLOCO 3 =========================== */

  /* ---------- 16. Floating labels: the label text rises when the field is focused or filled ---------- */
  const FL_SKIP='[type=checkbox],[type=radio],[type=file],[type=range],[type=color],[type=hidden]';
  function floatLabels(root){
    for(const label of $$('form label',root)){
      if(label.dataset.svFl||label.closest('.auth-layout,.sv-crm-brand,.v240-calc,[hidden]'))continue;
      const field=[...label.children].find(c=>c.matches('input,select,textarea'));
      if(!field||field.matches(FL_SKIP)||field.type==='date'){label.dataset.svFl='0';continue}
      const first=label.firstChild;
      let text=null;
      if(first&&first.nodeType===3&&first.nodeValue.trim())text=first;
      else if(first&&first.nodeType===1&&first.tagName==='SPAN'&&first.nextElementSibling===field&&!first.children.length)text=first;
      const others=[...label.children].filter(c=>c!==field&&c!==text);
      if(!text||others.length){label.dataset.svFl='0';continue}
      label.dataset.svFl='1';
      if(text.nodeType===3){const sp=document.createElement('span');sp.textContent=text.nodeValue.trim();text.replaceWith(sp);text=sp}
      text.classList.add('sv-fl-text');label.classList.add('sv-fl');
      if(field.tagName==='SELECT'||field.placeholder)label.classList.add('sv-fl-fixed');
      flState(label);
    }
    for(const l of $$('label.sv-fl',root))flState(l);
  }
  function flState(label){
    const f=label.querySelector('input,select,textarea');if(!f)return;
    const up=label.classList.contains('sv-fl-fixed')||document.activeElement===f||String(f.value||'')!=='';
    /* V767: nome do campo centralizado no próprio campo, mesmo quando a caixinha estica por causa do vizinho */
    if(f.offsetHeight){label.style.setProperty('--sv-fl-y0',f.offsetTop+'px');label.style.setProperty('--sv-fl-y',(f.tagName==='TEXTAREA'?f.offsetTop+22:f.offsetTop+f.offsetHeight/2)+'px')}
    label.classList.toggle('sv-fl-up',up);
  }
  for(const ev of ['focusin','focusout','input','change'])document.addEventListener(ev,e=>{const l=e.target.closest&&e.target.closest('label.sv-fl');if(l)setTimeout(()=>flState(l),0)},true);

  /* ---------- 18. Steps of Nova proposta (and other wizards) joined by a line that fills ---------- */
  function stepLines(){
    const m=$('#modal');if(!m)return;
    for(const bar of $$('.v18-quote-steps',m)){
      const form=bar.closest('form')||m,secs=$$('[data-qstep]',form);if(!secs.length)continue;
      const cur=Math.max(0,secs.findIndex(x=>!x.hidden&&x.offsetParent!==null));
      const btns=$$('button[data-index]',bar),p=btns.length>1?cur/(btns.length-1):0;
      if(bar.style.getPropertyValue('--sv-p')!==String(p))bar.style.setProperty('--sv-p',String(p));
      btns.forEach((b,i)=>{b.classList.toggle('sv-done',i<cur);b.classList.toggle('sv-cur',i===cur)});
      bar.classList.remove('sv-steps-line');
    }
    for(const w of $$('.v16-wizard',m)){
      const bar=$('.v16-steps',w);if(!bar)continue;const dots=$$('[data-step-dot]',bar),cur=+w.dataset.wizardStep||0,p=dots.length>1?cur/(dots.length-1):0;
      if(bar.style.getPropertyValue('--sv-p')!==String(p))bar.style.setProperty('--sv-p',String(p));
      dots.forEach((d,i)=>{d.classList.toggle('sv-done',i<cur);d.classList.toggle('sv-cur',i===cur)});
      bar.classList.add('sv-steps-line');
    }
  }

  /* ---------- 19. Upload: glass drop zone; the original file input still does the work ---------- */
  const UP=svg('<path d="M12 16V4M7 9l5-5 5 5"/><path d="M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"/>');
  function dropzones(root){
    for(const input of $$('input[type=file]',root)){
      /* V764: arquivo dentro de um botão (ex.: "+ Anexar" das pendências) fica como botão, sem quadro de arrastar dentro */
      if(input.dataset.svDrop||input.closest('.sv-dropzone,[hidden],label.btn,.btn,.sv274-upload,.eng-pick')||input.disabled)continue;input.dataset.svDrop='1';
      const zone=document.createElement('div');zone.className='sv-dropzone';zone.tabIndex=-1;
      const multi=input.multiple,acc=input.getAttribute('accept')||'';
      zone.innerHTML='<span class="sv-dz-ic">'+UP+'</span><span class="sv-dz-main">Arraste '+(multi?'os arquivos':'o arquivo')+' aqui ou <u>clique para escolher</u></span><small class="sv-dz-sub">'+(acc?acc.replace(/image\//g,'').replace(/application\//g,'').replace(/,/g,', ').toUpperCase():'')+'</small>';
      input.before(zone);input.classList.add('sv-file-native');
      /* V740: o CRM já tinha um quadro "Selecionar arquivo" em volta: fica só o quadro novo (antes apareciam os dois lado a lado) */
      input.closest('.sv434-upload')?.classList.add('sv-has-dz');
      const show=()=>{const n=input.files?.length||0;zone.classList.toggle('has-file',n>0);
        zone.querySelector('.sv-dz-main').innerHTML=n?(n>1?n+' arquivos selecionados':'<b></b>'):'Arraste '+(multi?'os arquivos':'o arquivo')+' aqui ou <u>clique para escolher</u>';
        if(n===1)zone.querySelector('.sv-dz-main b').textContent=input.files[0].name};
      zone.addEventListener('click',()=>input.click());
      input.addEventListener('change',show);
      for(const t of ['dragenter','dragover'])zone.addEventListener(t,e=>{e.preventDefault();zone.classList.add('is-over')});
      for(const t of ['dragleave','dragend'])zone.addEventListener(t,()=>zone.classList.remove('is-over'));
      zone.addEventListener('drop',e=>{e.preventDefault();zone.classList.remove('is-over');const files=e.dataTransfer?.files;if(!files||!files.length)return;
        try{const dt=new DataTransfer();for(const f of (multi?[...files]:[files[0]]))dt.items.add(f);input.files=dt.files;input.dispatchEvent(new Event('change',{bubbles:true}))}catch{}});
    }
  }
  hooks.push(()=>{const m=$('#modal'),c=$('#app .layout .content');for(const r of [m,c]){if(!r)continue;floatLabels(r);dropzones(r)}stepLines()});
  /* wizard steps change by attributes, not by new nodes */
  (function(){const m=document.getElementById('modal');if(!m)return;let t=0;new MutationObserver(()=>{if(t)return;t=requestAnimationFrame(()=>{t=0;stepLines()})}).observe(m,{attributes:true,subtree:true,attributeFilter:['hidden','data-wizard-step']})})();

  /* =========================== BLOCO 4 =========================== */

  /* ---------- 6. Initials of the client in list tables ---------- */
  const NAME_COL=/^(nome|cliente|lead|contato|cliente\s*\/\s*lead|respons[aá]vel)$/i;
  function initials(txt){const w=txt.trim().split(/\s+/).filter(x=>/\p{L}/u.test(x[0]||''));return ((w[0]?.[0]||'')+(w.length>1?w[w.length-1][0]:'')).toUpperCase()}
  function avatars(content){
    for(const t of $$('table',content)){
      if(!t.tHead||t.closest('#modal'))continue;
      const hs=[...t.tHead.rows[t.tHead.rows.length-1].cells],col=hs.findIndex(h=>NAME_COL.test(h.textContent.trim()));if(col<0)continue;
      for(const body of t.tBodies)for(const row of body.rows){
        const cell=row.cells[col];if(!cell||cell.dataset.svAv)continue;cell.dataset.svAv='1';
        const txt=cell.textContent.trim();if(!txt||txt==='—'||!/\p{L}/u.test(txt))continue;
        const ini=initials(txt);if(!ini)continue;
        const a=document.createElement('span');a.className='sv-avatar';a.setAttribute('aria-hidden','true');a.textContent=ini;
        let hue=0;for(const ch of txt)hue=(hue*31+ch.charCodeAt(0))%360;a.style.setProperty('--sv-h',hue);
        cell.classList.add('sv-has-avatar');cell.prepend(a);
      }
    }
  }

  /* ---------- 7. Funnel cards: lift and tilt while dragging, target column lit ---------- */
  let dragCard=null;
  document.addEventListener('dragstart',e=>{const c=e.target.closest&&e.target.closest('[data-drag]');if(!c)return;dragCard=c;c.classList.add('sv-drag-src');requestAnimationFrame(()=>c.classList.add('sv-drag-ghost'))},true);
  document.addEventListener('dragend',()=>{if(dragCard){dragCard.classList.remove('sv-drag-src','sv-drag-ghost');dragCard=null}$$('.sv-drop-target').forEach(x=>x.classList.remove('sv-drop-target'))},true);
  document.addEventListener('dragover',e=>{if(!dragCard)return;const col=e.target.closest&&e.target.closest('.kanban-col,[data-stage],[data-drop]');$$('.sv-drop-target').forEach(x=>{if(x!==col)x.classList.remove('sv-drop-target')});if(col&&!col.contains(dragCard))col.classList.add('sv-drop-target')},true);
  document.addEventListener('drop',()=>{$$('.sv-drop-target').forEach(x=>x.classList.remove('sv-drop-target'));const c=dragCard;if(c)setTimeout(()=>{const n=c.isConnected?c:null;if(n&&!reduced())n.animate([{transform:'scale(1.04)'},{transform:'none'}],{duration:320,easing:'cubic-bezier(.34,1.56,.64,1)'})},30)},true);

  /* ---------- 21. Charts: smooth lines, gradient area, glass tooltip (same data) ---------- */
  function smoothPath(pts){
    if(pts.length<2)return '';let d='M'+pts[0][0]+','+pts[0][1];
    for(let i=0;i<pts.length-1;i++){const p0=pts[i-1]||pts[i],p1=pts[i],p2=pts[i+1],p3=pts[i+2]||p2;
      const c1=[p1[0]+(p2[0]-p0[0])/6,p1[1]+(p2[1]-p0[1])/6],c2=[p2[0]-(p3[0]-p1[0])/6,p2[1]-(p3[1]-p1[1])/6];
      d+=' C'+c1.map(v=>v.toFixed(1)).join(',')+' '+c2.map(v=>v.toFixed(1)).join(',')+' '+p2.join(',')}
    return d;
  }
  let gid=0;
  function charts(content){
    for(const svgEl of $$('svg[role=img]',content)){
      if(svgEl.dataset.svChart)continue;const lines=$$('polyline',svgEl);if(!lines.length)continue;svgEl.dataset.svChart='1';
      const NS='http://www.w3.org/2000/svg',defs=document.createElementNS(NS,'defs'),id='svg-area-'+(++gid);
      defs.innerHTML='<linearGradient id="'+id+'" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="currentColor" stop-opacity=".32"/><stop offset="1" stop-color="currentColor" stop-opacity="0"/></linearGradient>';
      svgEl.prepend(defs);
      const vb=svgEl.viewBox.baseVal,bottom=vb&&vb.height?vb.y+vb.height*.857:200;
      lines.forEach((pl,k)=>{
        const pts=(pl.getAttribute('points')||'').trim().split(/\s+/).map(p=>p.split(',').map(Number)).filter(p=>p.length===2&&p.every(isFinite));if(pts.length<2)return;
        const path=document.createElementNS(NS,'path');path.setAttribute('d',smoothPath(pts));path.setAttribute('class',pl.getAttribute('class')||'');path.classList.add('sv-smooth');
        if(k===0){const area=document.createElementNS(NS,'path');const base=Math.max(...pts.map(p=>p[1]),bottom);
          area.setAttribute('d',smoothPath(pts)+' L'+pts[pts.length-1][0]+','+base+' L'+pts[0][0]+','+base+' Z');area.setAttribute('class','sv-area '+(pl.getAttribute('class')||''));area.setAttribute('fill','url(#'+id+')');pl.before(area)}
        pl.replaceWith(path);
      });
      for(const t of $$('title',svgEl)){const host=t.parentNode;if(host&&host.setAttribute){host.setAttribute('data-sv-tip',t.textContent);host.classList.add('sv-tip-host');t.remove()}}
    }
  }
  let tipEl=null;
  document.addEventListener('pointerover',e=>{
    const h=e.target.closest&&e.target.closest('[data-sv-tip]');
    if(!h){if(tipEl)tipEl.classList.remove('on');return}
    if(!tipEl){tipEl=document.createElement('div');tipEl.className='sv-chart-tip';tipEl.setAttribute('role','tooltip');document.body.appendChild(tipEl)}
    tipEl.textContent=h.getAttribute('data-sv-tip');tipEl.classList.add('on');
  });
  document.addEventListener('pointermove',e=>{if(tipEl&&tipEl.classList.contains('on')){tipEl.style.left=e.clientX+'px';tipEl.style.top=e.clientY+'px'}},{passive:true});
  hooks.push(()=>{const c=$('#app .layout .content');if(!c)return;avatars(c);charts(c)});

  /* =========================== BLOCO 5 =========================== */
  /* ---------- 4. Weekly agenda built from the month grid the CRM renders (same data, same clicks) ---------- */
  const CAL_KEY='sv-cal-view';
  let calWeek=null,calMonthSeen='',calWantLast=false;
  const WD=['Dom','Seg','Ter','Qua','Qui','Sex','Sáb'];
  function calendarWeek(content){
    const panel=$('.sv-calendar-panel',content),grid=panel&&$('.v16-calendar',panel);if(!grid)return;
    const days=$$('.v16-day:not(.blank)',grid).map(d=>({el:d,btn:$('[data-sv-date]',d),ev:$$('a[data-event-kind]',d)})).filter(d=>d.btn);
    if(!days.length)return;
    const month=days[0].btn.dataset.svDate.slice(0,7);
    let newMonth=false;if(month!==calMonthSeen){calMonthSeen=month;calWeek=null;newMonth=true}
    const view=store.get(CAL_KEY,'week');
    document.documentElement.classList.toggle('sv-cal-week',view==='week');
    let tog=$('.sv-cal-toggle',panel);
    if(!tog){tog=document.createElement('div');tog.className='sv-cal-toggle';tog.setAttribute('role','group');tog.setAttribute('aria-label','Visualização da agenda');
      tog.innerHTML='<button type="button" data-v="week">Semana</button><button type="button" data-v="month">Mês</button>';
      tog.addEventListener('click',e=>{const b=e.target.closest('[data-v]');if(!b)return;store.set(CAL_KEY,b.dataset.v);calendarWeek(content)});
      const head=$('.v16-heading',panel);(head||grid).before(tog)}
    for(const b of $$('[data-v]',tog))b.setAttribute('aria-pressed',String(b.dataset.v===view));
    let wk=$('.sv-week',panel);
    if(view!=='week'){if(wk)wk.hidden=true;return}
    /* weeks of this month, Sunday first, like the month grid */
    const firstDow=new Date(month+'-01T12:00:00').getDay(),weeks=Math.ceil((firstDow+days.length)/7);
    if(calWeek==null){if(newMonth&&calWantLast)calWeek=weeks-1;else{const t=days.findIndex(d=>d.el.classList.contains('today'));calWeek=t>=0?Math.floor((firstDow+t)/7):0}calWantLast=false}
    calWeek=Math.max(0,Math.min(weeks-1,calWeek));
    const cells=Array.from({length:7},(_,i)=>{const n=calWeek*7+i-firstDow;return n>=0&&n<days.length?days[n]:null});
    const sig=month+'#'+calWeek+'#'+cells.map(c=>c?c.btn.dataset.svDate+':'+c.ev.length:'-').join(',');
    if(!wk){wk=document.createElement('div');wk.className='sv-week';grid.after(wk)}
    wk.hidden=false;if(wk.dataset.sig===sig)return;wk.dataset.sig=sig;
    const first=cells.find(Boolean),last=[...cells].reverse().find(Boolean);
    const fmt=d=>new Date(d+'T12:00:00').toLocaleDateString('pt-BR',{day:'numeric',month:'short'});
    wk.innerHTML='<div class="sv-week-bar"><button type="button" class="btn outline sv-week-prev" aria-label="Semana anterior">'+svg('<path d="M15 6l-6 6 6 6"/>')+'</button><b>'+fmt(first.btn.dataset.svDate)+' a '+fmt(last.btn.dataset.svDate)+'</b><button type="button" class="btn outline sv-week-next" aria-label="Próxima semana">'+svg('<path d="M9 6l6 6-6 6"/>')+'</button></div>'+
      '<div class="sv-week-grid">'+cells.map((c,i)=>{
        if(!c)return '<div class="sv-wd sv-wd-out"><header><span>'+WD[i]+'</span></header></div>';
        const d=c.btn.dataset.svDate,today=c.el.classList.contains('today');
        return '<div class="sv-wd'+(today?' is-today':'')+'"><header><span>'+WD[i]+'</span><b>'+Number(d.slice(8))+'</b><button type="button" class="sv-wd-add" data-proxy-date="'+d+'" aria-label="Novo compromisso em '+fmt(d)+'">'+svg('<path d="M12 5v14M5 12h14"/>')+'</button></header><div class="sv-wd-body">'+
          (c.ev.length?c.ev.map((a,k)=>'<a class="sv-wev" data-kind="'+escapeHtml(a.dataset.eventKind)+'" data-proxy-ev="'+d+'#'+k+'" href="'+escapeHtml(a.getAttribute('href'))+'"><small>'+escapeHtml(a.getAttribute('title')||'')+'</small><span></span></a>').join(''):'<p class="sv-wd-empty">Livre</p>')+'</div></div>'}).join('')+'</div>';
    $$('.sv-wev',wk).forEach(n=>{const [d,k]=n.dataset.proxyEv.split('#');const src=cells.find(c=>c&&c.btn.dataset.svDate===d).ev[+k];n.querySelector('span').textContent=src.textContent});
    wk.querySelector('.sv-week-prev').onclick=()=>{if(calWeek>0){calWeek--;calendarWeek(content)}else{calWantLast=true;$('[data-v16="calendar-prev"]',panel)?.click()}};
    wk.querySelector('.sv-week-next').onclick=()=>{if(calWeek<weeks-1){calWeek++;calendarWeek(content)}else{calWantLast=false;$('[data-v16="calendar-next"]',panel)?.click()}};
    wk.onclick=e=>{
      const add=e.target.closest('[data-proxy-date]');if(add){e.preventDefault();$('[data-sv-date="'+add.dataset.proxyDate+'"]',grid)?.click();return}
      const ev=e.target.closest('[data-proxy-ev]');if(ev){e.preventDefault();const [d,k]=ev.dataset.proxyEv.split('#');const src=cells.find(c=>c&&c.btn.dataset.svDate===d)?.ev[+k];if(src)src.click()}
    };
  }
  hooks.push(()=>{const c=$('#app .layout .content');if(c)calendarWeek(c);else document.documentElement.classList.remove('sv-cal-week')});

  /* =========================== BLOCO 6 =========================== */

  /* ---------- 5. Work tabs inside the top bar ---------- */
  function tabsInTop(){
    const lay=$('#app > .layout');if(!lay||innerWidth<=900)return;
    const top=$('.topbar',lay),tabs=$('.v17-tabs',lay);if(!top||!tabs||tabs.parentElement===top)return;
    const right=top.lastElementChild;tabs.classList.add('sv-tabs-in-top');top.insertBefore(tabs,right);lay.classList.add('sv-tabs-top');
  }

  /* ---------- 27. Company logo in the top bar when the sidebar is hidden ---------- */
  function topLogo(){
    const top=$('#app > .layout .topbar');if(!top||$('.sv-top-logo',top))return;
    const left=top.firstElementChild;if(!left)return;
    const box=document.createElement('a');box.className='sv-top-logo';box.href='#/dashboard';box.setAttribute('aria-label','Início');
    const i=logoImg('sv-top-logo-img');
    if(i)box.appendChild(i);else box.innerHTML='<span class="sv-top-mark">'+GLYPHS['▦']+'</span><b>Solar<span>Viewer</span></b>';
    left.prepend(box);
  }

  /* Compact CRM2 header: the original name, company, role and clock remain
     available in the account menu, even when their full text is tucked away. */
  function compactAccount(){
    const top=$('#app > .layout .topbar'),trigger=top&&$('.sv-account-trigger',top),menu=top&&$('#sv-account-menu',top);
    if(!trigger||!menu||$('.sv-account-mobile-info',menu))return;
    const identity=$('.sv-account-identity',trigger),name=identity?.querySelector('b')?.textContent||'',details=identity?.querySelector('small')?.textContent||'';
    trigger.setAttribute('aria-label',name?'Minha conta: '+name:'Minha conta');
    const info=document.createElement('div');info.className='sv-account-mobile-info';
    const title=document.createElement('strong'),sub=document.createElement('span'),time=document.createElement('span');
    title.textContent=name;sub.textContent=details;
    const refreshClock=()=>{time.textContent='Brasília · '+($('#br-clock',top)?.textContent||'')};
    refreshClock();trigger.addEventListener('click',refreshClock);info.append(title,sub,time);menu.prepend(info);
  }
  hooks.push(compactAccount);

  /* ---------- 44. Saving and saved dot in the top bar (from the API calls that already happen) ---------- */
  let saving=0,saveT=0;
  function saveDot(){
    const top=$('#app > .layout .topbar');if(!top)return null;let d=$('.sv-save-dot',top);
    if(!d){d=document.createElement('span');d.className='sv-save-dot';d.setAttribute('role','status');d.setAttribute('aria-live','polite');d.innerHTML='<i></i><span></span>';
      const right=top.lastElementChild;right?right.prepend(d):top.appendChild(d)}
    return d;
  }
  const WRITE=m=>m!=='GET'&&m!=='HEAD'&&m!=='OPTIONS';
  addEventListener('sv-api-start',e=>{if(!WRITE(e.detail.method))return;saving++;const d=saveDot();if(!d)return;clearTimeout(saveT);d.dataset.state='saving';d.lastChild.textContent='Salvando…'});
  addEventListener('sv-api',e=>{if(!WRITE(e.detail.method))return;saving=Math.max(0,saving-1);const d=saveDot();if(!d)return;
    if(!e.detail.ok){d.dataset.state='error';d.lastChild.textContent='Não salvou';clearTimeout(saveT);saveT=setTimeout(()=>{d.dataset.state=''},4000);return}
    if(saving)return;d.dataset.state='saved';d.lastChild.textContent='Salvo';clearTimeout(saveT);saveT=setTimeout(()=>{d.dataset.state=''},2200)});

  /* ---------- 43. Notifications: grouped by today, yesterday and earlier ---------- */
  function noticeGroups(){
    const list=$('#modal .sv354-notice-list');if(!list||list.dataset.svGrouped)return;
    const items=$$(':scope > .sv354-notice',list);if(!items.length)return;list.dataset.svGrouped='1';
    const d=new Date(),today=d.toLocaleDateString('pt-BR');d.setDate(d.getDate()-1);const yest=d.toLocaleDateString('pt-BR');
    let last='';
    for(const it of items){
      const m=($('small',it)?.textContent||'').match(/(\d{2}\/\d{2}\/\d{4})/),day=m?m[1]:'';
      const g=day===today?'Hoje':day===yest?'Ontem':'Anteriores';
      if(g!==last){last=g;const h=document.createElement('h4');h.className='sv-notice-group';h.textContent=g;it.before(h)}
    }
    $('#modal .modal-box')?.classList.add('sv-notice-panel');
  }
  // Group notices synchronously with the modal render, before any user can click a shifted row.
  new MutationObserver(noticeGroups).observe(document.getElementById('modal'),{childList:true,subtree:true});

  /* V730: aba da tela atual sempre à vista e com o nome da tela (não o código da rota) */
  function tabsFix(){
    const tabs=$('#app > .layout .v17-tabs');if(!tabs)return;
    const title=$('#app .layout .content .page-head h1')?.textContent.trim();
    for(const a of $$('span > a',tabs)){const id=(a.getAttribute('href')||'').replace('#/','');if(a.textContent.trim()===id&&a.parentElement.classList.contains('on')&&title)a.textContent=title}
    const on=$('span.on',tabs),key=on&&$('a',on)?.getAttribute('href');if(!on||tabs.dataset.svOn===key)return;tabs.dataset.svOn=key;if(tabs.scrollWidth<=tabs.clientWidth)return;
    const l=on.getBoundingClientRect().left-tabs.getBoundingClientRect().left+tabs.scrollLeft,r=l+on.offsetWidth;
    if(l<tabs.scrollLeft)tabs.scrollLeft=l-8;else if(r>tabs.scrollLeft+tabs.clientWidth)tabs.scrollLeft=r-tabs.clientWidth+8;
  }
  hooks.push(()=>{tabsInTop();tabsFix();topLogo();noticeGroups();const box=$('#modal .modal-box');if(box&&$('#global-query',box))box.classList.add('sv-spotlight')});

  /* =========================== BLOCO 7 =========================== */
  /* Página "Aparência" em Configurações > Identidade do CRM. Tudo fica salvo no navegador de cada
     pessoa (localStorage), nunca na empresa. Tema e densidade usam os próprios botões do CRM. */
  const AP={auto:'sv-theme-auto',accent:'sv-accent-user',glass:'sv-glass',bg:'sv-bg',bgc:'sv-bg-color',font:'sv-font',contrast:'sv-contrast',sounds:'sv-sounds',modal:'sv-modal'};
  const H=document.documentElement;
  const pref=(k,d)=>store.get(AP[k],d);
  const actClick=(act,value)=>{const b=document.createElement('button');b.type='button';b.hidden=true;b.dataset.act=act;if(value!=null)b.dataset.value=value;document.body.appendChild(b);b.click();b.remove()};
  const v17Click=(a,id)=>{const host=$('#app .layout');if(!host)return false;const b=document.createElement('button');b.type='button';b.hidden=true;b.dataset.v17=a;b.dataset.id=id;host.appendChild(b);b.click();b.remove();return true};

  /* ---------- 52. Cor de destaque por usuário (a cor da empresa, usada nas propostas, não muda) ---------- */
  const USER_ACCENTS=[['#8b5cf6','Roxo'],['#3b82f6','Azul'],['#14b8a6','Turquesa'],['#22c55e','Verde'],['#f5b400','Amarelo'],['#f97316','Laranja'],['#ec4899','Rosa'],['#94a3b8','Grafite']];
  function accentVars(hex,dark){
    const n=parseInt(hex.slice(1),16),rgb=[n>>16&255,n>>8&255,n&255];
    const lum=c=>{c/=255;return c<=.03928?c/12.92:Math.pow((c+.055)/1.055,2.4)},L=.2126*lum(rgb[0])+.7152*lum(rgb[1])+.0722*lum(rgb[2]);
    const mix=(t,k)=>rgb.map(c=>Math.round(c+(t-c)*k));
    const txt=dark?(L<.25?mix(255,.25):rgb):(L>.45?mix(0,.35):rgb),hov=mix(dark?255:0,.12),dk=mix(0,.3);
    return `--accent:rgb(${txt})!important;--accent-rgb:${txt}!important;--accent-hover:rgb(${hov})!important;--accent-soft:rgba(${rgb},.14)!important;--accent-dark:rgb(${dk})!important`;
  }
  function applyAccent(){
    const hex=pref('accent');let st=$('#sv-ua-style');
    if(!/^#[0-9a-f]{6}$/i.test(hex||'')){H.classList.remove('sv-ua');st?.remove();return}
    if(!st){st=document.createElement('style');st.id='sv-ua-style';document.head.appendChild(st)}
    st.textContent=`html.sv-ua[data-theme=dark]{${accentVars(hex,true)}}html.sv-ua[data-theme=light]{${accentVars(hex,false)}}`;
    H.classList.add('sv-ua');
  }

  /* Cor do fundo: cada pessoa escolhe a cor; o tom se ajusta ao tema para o texto continuar legível. */
  const BG_COLORS=[['#1c1236','Roxo'],['#0f2140','Azul'],['#06302f','Turquesa'],['#0c2e1a','Verde'],['#33111d','Vinho'],['#33200d','Marrom'],['#23272e','Grafite'],['#000000','Preto']];
  const isHex=v=>/^#[0-9a-f]{6}$/i.test(v||'');
  function bgTone(hex,dark){
    let [r,g,b]=[1,3,5].map(i=>parseInt(hex.slice(i,i+2),16)/255);const hi=Math.max(r,g,b),lo=Math.min(r,g,b),d=hi-lo;let l=(hi+lo)/2,h=0,s=d?d/(1-Math.abs(2*l-1)):0;
    if(d)h=hi===r?((g-b)/d+6)%6:hi===g?(b-r)/d+2:(r-g)/d+4;
    if(dark){l=Math.min(l,.15);s=Math.min(s,.72)}else{l=l<.5?.86:Math.max(l,.84);s=Math.min(s,.5)}
    const c=(1-Math.abs(2*l-1))*s,x=c*(1-Math.abs(h%2-1)),m=l-c/2;[r,g,b]=[[c,x,0],[x,c,0],[0,c,x],[0,x,c],[x,0,c],[c,0,x]][Math.floor(h)%6];
    return [r,g,b].map(v=>Math.round((v+m)*255)).join(',');
  }
  function applyBgColor(){
    const hex=pref('bgc'),v=isHex(hex)?bgTone(hex,H.dataset.theme!=='light'):'';
    if(H.style.getPropertyValue('--sv-bgc-rgb')===v)return;
    if(v)H.style.setProperty('--sv-bgc-rgb',v);else H.style.removeProperty('--sv-bgc-rgb');H.classList.toggle('sv-bgc',!!v);
  }
  new MutationObserver(applyBgColor).observe(H,{attributes:true,attributeFilter:['data-theme']});

  /* ---------- 38, 39, 48, 49. Vidro, fundo, letra e contraste ---------- */
  let lastBg=null;
  function applyPrefs(){
    const g=pref('glass','normal'),b=pref('bg','silk'),f=pref('font','md');
    H.classList.toggle('sv-glass-light',g==='light');H.classList.toggle('sv-glass-solid',g==='solid');
    H.classList.toggle('sv-bg-still',b==='still');H.classList.toggle('sv-bg-plain',b==='plain');
    H.classList.toggle('sv-font-sm',f==='sm');H.classList.toggle('sv-font-lg',f==='lg');
    H.classList.toggle('sv-contrast',pref('contrast','off')==='on');
    H.classList.toggle('sv-modal-center',pref('modal','side')==='center');
    applyAccent();applyBgColor();
    if(lastBg!==null&&lastBg!==b)dispatchEvent(new Event('sv-bg-change'));lastBg=b;
  }
  applyPrefs();

  /* ---------- 47. Tema automático: claro de dia, escuro à noite, ou seguir o sistema ---------- */
  const mq=matchMedia('(prefers-color-scheme: dark)');
  function wantTheme(){const m=pref('auto','off');if(m==='system')return mq.matches?'dark':'light';return null}
  let autoBusy=false;
  function autoTheme(){
    const w=wantTheme();if(!w||H.dataset.theme===w)return;
    if(!$('#app > .layout'))return;
    autoBusy=true;try{actClick('set-theme',w)}finally{autoBusy=false}
  }
  mq.addEventListener?.('change',autoTheme);if(pref('auto')==='daynight')store.set(AP.auto,null);hooks.push(autoTheme);
  /* quem escolhe o tema na mão desliga o automático */
  document.addEventListener('click',e=>{if(autoBusy||!e.isTrusted)return;if(e.target.closest('[data-act=set-theme],[data-act=theme-toggle]')&&pref('auto','off')!=='off'){store.set(AP.auto,null);setTimeout(renderAp,60)}},true);

  /* ---------- 34. Sons sutis, ligados por padrão ---------- */
  let actx=null;
  function tone(freqs,len=.06,vol=.035,type='sine'){
    if(pref('sounds','on')==='off')return;
    try{actx=actx||new (window.AudioContext||window.webkitAudioContext)();if(actx.state==='suspended')actx.resume();
      const t=actx.currentTime;freqs.forEach((hz,i)=>{const o=actx.createOscillator(),g=actx.createGain(),at=t+i*.075;o.type=type;o.frequency.value=hz;
        g.gain.setValueAtTime(0,at);g.gain.linearRampToValueAtTime(vol,at+.008);g.gain.exponentialRampToValueAtTime(.0001,at+len);o.connect(g).connect(actx.destination);o.start(at);o.stop(at+len+.02)})}catch{}
  }
  document.addEventListener('pointerdown',e=>{if(e.isTrusted&&e.button===0&&e.target.closest('.btn,.iconbtn,.nav-item,.sv-dock a,.v17-tabs a,.sv-ap-chip,#app .auth-layout :is(button,a),.v8-landing :is(a,button)'))tone([1320],.04,.022,'triangle')},true);
  /* som de entrada no CRM: acorde que sobe com um brilho no fim */
  window.svSound=k=>{if(k==='enter'){tone([523.25,659.25,783.99,1046.5],.42,.05);setTimeout(()=>tone([1567.98,2093],.6,.022),330)}};
  addEventListener('sv-api',e=>{const d=e.detail||{};if(d.ok&&/^(POST|PUT|PATCH|DELETE)$/.test(d.method||''))tone([660,990],.12,.03)});
  addEventListener('sv-toast',e=>{if(e.detail?.bad)tone([330,247],.16,.035,'triangle')});

  document.addEventListener('mousedown',e=>{
    if(e.detail<2||e.target.closest('input,textarea,select,[contenteditable=""],[contenteditable=true]'))return;
    if(e.target.closest('#app .auth-layout,html.sv-public-on #app,#app .sv-nova-hero'))e.preventDefault();
  });
  /* ---------- 36. Modo foco: esconde lateral, abas e barra inferior. Sai com Esc ---------- */
  function focusMode(on){
    H.classList.toggle('sv-focus',on);let pill=$('#sv-focus-exit');
    if(on&&!pill){pill=document.createElement('button');pill.type='button';pill.id='sv-focus-exit';pill.innerHTML=svg('<path d="M9 3H5a2 2 0 0 0-2 2v4M15 3h4a2 2 0 0 1 2 2v4M9 21H5a2 2 0 0 1-2-2v-4M15 21h4a2 2 0 0 0 2-2v-4"/>')+'<span>Sair do modo foco</span><kbd>Esc</kbd>';pill.addEventListener('click',()=>focusMode(false));document.body.appendChild(pill)}
    if(!on)pill?.remove();
    setTimeout(()=>dispatchEvent(new Event('resize')),60);renderAp();
  }
  /* ---------- 35. Janela de atalhos ("?"): só atalhos que já existem ---------- */
  const SHORTCUTS=[['Ctrl + K','Abrir a busca em todos os módulos'],['Esc','Fechar janela, menu ou busca aberta'],['Esc','Sair do modo foco'],['Enter ou Espaço','Abrir o cartão ou filtro selecionado'],['Setas e + / −','Mover e aproximar o mapa e a vista 3D'],['?','Abrir esta lista de atalhos']];
  function shortcutsWin(){
    if($('#sv-keys'))return closeKeys();
    const w=document.createElement('div');w.id='sv-keys';w.setAttribute('role','dialog');w.setAttribute('aria-label','Atalhos do teclado');
    const mac=/Mac|iPhone|iPad/.test(navigator.platform||'');
    w.innerHTML='<div class="sv-keys-box"><header><h3>Atalhos do teclado</h3><button type="button" class="sv-keys-x" aria-label="Fechar">'+svg('<path d="M6 6l12 12M18 6L6 18"/>')+'</button></header><ul>'+SHORTCUTS.map(([k,t])=>'<li><span>'+t+'</span><span class="sv-keys-k">'+k.replace('Ctrl',mac?'⌘':'Ctrl').split(' + ').map(x=>'<kbd>'+x+'</kbd>').join('<i>+</i>')+'</span></li>').join('')+'</ul></div>';
    w.addEventListener('click',e=>{if(e.target===w||e.target.closest('.sv-keys-x'))closeKeys()});
    document.body.appendChild(w);w.querySelector('.sv-keys-x').focus();
  }
  function closeKeys(){$('#sv-keys')?.remove()}
  document.addEventListener('keydown',e=>{
    if(e.key==='Escape'){if($('#sv-keys')){closeKeys();return}if(H.classList.contains('sv-focus')&&!$('#modal')?.innerHTML.trim())focusMode(false);return}
    if(e.key!=='?'||e.ctrlKey||e.metaKey||e.altKey)return;
    const t=e.target;if(t.closest?.('input,textarea,select,[contenteditable=""],[contenteditable=true]'))return;
    e.preventDefault();shortcutsWin();
  });

  /* ---------- 46. Temas prontos (cor, vidro e fundo juntos) ---------- */
  const PRESETS={
    noite:{label:'Noite',theme:'dark',accent:'#8b5cf6',glass:'normal',bg:'silk',sw:['#0b0f13','#8b5cf6']},
    aurora:{label:'Aurora',theme:'dark',accent:'#14b8a6',glass:'light',bg:'silk',sw:['#071a1c','#14b8a6']},
    solar:{label:'Solar',theme:'light',accent:'#f5b400',glass:'normal',bg:'still',sw:['#f4efe3','#f5b400']},
    grafite:{label:'Grafite',theme:'dark',accent:'#94a3b8',glass:'solid',bg:'plain',sw:['#16191d','#94a3b8']}
  };
  function curPreset(){for(const [k,p] of Object.entries(PRESETS))if(H.dataset.theme===p.theme&&(pref('accent')||'')===p.accent&&pref('glass','normal')===p.glass&&pref('bg','silk')===p.bg&&!pref('bgc'))return k;return ''}
  function setPreset(k){const p=PRESETS[k];if(!p)return;store.set(AP.auto,null);store.set(AP.accent,p.accent);store.set(AP.glass,p.glass==='normal'?null:p.glass);store.set(AP.bg,p.bg==='silk'?null:p.bg);store.set(AP.bgc,null);applyPrefs();if(H.dataset.theme!==p.theme)actClick('set-theme',p.theme)}

  /* ---------- 50. Restaurar padrão ---------- */
  function restore(){
    for(const k of Object.values(AP))store.set(k,null);
    store.set('sv-motion',null);store.set('sv-side',null);store.set('sv-dock',null);
    H.classList.remove('sv-motion-reduced','sv-side-off');dispatchEvent(new Event('sv-motion-change'));dispatchEvent(new Event('sv-dock-change'));
    applyPrefs();if(H.classList.contains('sv-focus'))focusMode(false);
    if($('#app .layout')?.dataset.density==='compact')v17Click('density','comfortable');
  }

  /* ---------- 45. Seção "Aparência" com prévia ao vivo ---------- */
  const chips=(name,opts,cur)=>'<div class="sv-ap-chips" role="radiogroup">'+opts.map(([v,l])=>'<button type="button" class="sv-ap-chip" role="radio" data-sv-ap="'+name+'" data-v="'+v+'" aria-checked="'+(v===cur)+'">'+l+'</button>').join('')+'</div>';
  const sw=(name,on,label,hint)=>'<button type="button" class="sv-ap-switch" role="switch" data-sv-ap="'+name+'" aria-checked="'+on+'"><span><b>'+label+'</b>'+(hint?'<small>'+hint+'</small>':'')+'</span><i class="sv-switch"></i></button>';
  const row=(title,hint,body)=>'<div class="sv-ap-row"><div class="sv-ap-label"><b>'+title+'</b>'+(hint?'<small>'+hint+'</small>':'')+'</div><div class="sv-ap-ctl">'+body+'</div></div>';
  function apHTML(){
    const dark=H.dataset.theme!=='light',ua=pref('accent')||'',dens=$('#app .layout')?.dataset.density||'comfortable',cp=curPreset();
    const presets='<div class="sv-ap-presets">'+Object.entries(PRESETS).map(([k,p])=>'<button type="button" class="sv-ap-preset" data-sv-ap="preset" data-v="'+k+'" aria-pressed="'+(cp===k)+'" style="--p0:'+p.sw[0]+';--p1:'+p.sw[1]+'"><i></i><span>'+p.label+'</span></button>').join('')+'</div>';
    const accents='<div class="sv-ap-swatches"><button type="button" class="sv-ap-sw sv-ap-sw-co" data-sv-ap="accent" data-v="" aria-pressed="'+!ua+'" title="Cor da empresa"><span>Empresa</span></button>'+USER_ACCENTS.map(([h,l])=>'<button type="button" class="sv-ap-sw" data-sv-ap="accent" data-v="'+h+'" aria-pressed="'+(ua===h)+'" style="--sw:'+h+'" title="'+l+'" aria-label="'+l+'"></button>').join('')+'<label class="sv-ap-sw sv-ap-sw-pick" title="Outra cor" aria-pressed="'+(!!ua&&!USER_ACCENTS.some(a=>a[0]===ua))+'"><input type="color" data-sv-ap="accent-pick" value="'+(ua||'#8b5cf6')+'" aria-label="Escolher outra cor"></label></div>';
    const bc=(pref('bgc')||'').toLowerCase(),bgColors='<div class="sv-ap-swatches"><button type="button" class="sv-ap-sw sv-ap-sw-co" data-sv-ap="bgc" data-v="" aria-pressed="'+!bc+'"><span>Padrão</span></button>'+BG_COLORS.map(([h,l])=>'<button type="button" class="sv-ap-sw" data-sv-ap="bgc" data-v="'+h+'" aria-pressed="'+(bc===h)+'" style="--sw:rgb('+bgTone(h,dark)+')" title="'+l+'" aria-label="Fundo '+l.toLowerCase()+'"></button>').join('')+'<label class="sv-ap-sw sv-ap-sw-pick" title="Outra cor" aria-pressed="'+(!!bc&&!BG_COLORS.some(a=>a[0]===bc))+'"><input type="color" data-sv-ap="bgc-pick" value="'+(isHex(bc)?bc:'#1c1236')+'" aria-label="Escolher outra cor de fundo"></label></div>';
    return '<div class="panel-head"><div><h2>Aparência</h2><p class="sub">Vale só para você, neste navegador. A cor da empresa e as propostas não mudam.</p></div><button type="button" class="btn outline sv-ap-reset" data-sv-ap="reset">Restaurar padrão</button></div>'+
      '<div class="sv-ap-grid"><div class="sv-ap-opts">'+
      row('Temas prontos','Ajustam cor, vidro e fundo de uma vez.',presets)+
      row('Tema','Claro ou escuro, ou trocar sozinho.','<div class="sv-ap-chips"><button type="button" class="sv-ap-chip" data-act="set-theme" data-value="light" aria-checked="'+(!dark&&pref('auto','off')==='off')+'">Claro</button><button type="button" class="sv-ap-chip" data-act="set-theme" data-value="dark" aria-checked="'+(dark&&pref('auto','off')==='off')+'">Escuro</button>'+'<button type="button" class="sv-ap-chip" data-sv-ap="auto" data-v="system" aria-checked="'+(pref('auto','off')==='system')+'">Do sistema</button></div>')+
      row('Cor de destaque','Botões, ícones e realces só para você.',accents)+
      row('Vidro','Mais transparente ou mais sólido.',chips('glass',[['light','Transparente'],['normal','Normal'],['solid','Sólido']],pref('glass','normal')))+
      row('Cor do fundo','O tom se ajusta ao tema, para o texto continuar fácil de ler.',bgColors)+
      row('Luzes do fundo','Desligadas, fica só a cor lisa.',chips('bg',[['silk','Em movimento'],['still','Paradas'],['plain','Desligadas']],pref('bg','silk')))+
      row('Formulários de criar','Onde abrem o Novo lead e a Nova proposta no computador.',chips('modal',[['side','No canto direito'],['center','No meio']],pref('modal','side')))+
      row('Tamanho da letra','',chips('font',[['sm','Pequeno'],['md','Normal'],['lg','Grande']],pref('font','md')))+
      row('Densidade','Espaço entre linhas e cartões.','<div class="sv-ap-chips"><button type="button" class="sv-ap-chip" data-sv-ap="density" data-v="comfortable" aria-checked="'+(dens!=='compact')+'">Confortável</button><button type="button" class="sv-ap-chip" data-sv-ap="density" data-v="compact" aria-checked="'+(dens==='compact')+'">Compacto</button></div>')+
      '<div class="sv-ap-switches">'+
      sw('contrast',pref('contrast','off')==='on','Alto contraste','Vidro mais sólido e textos mais fortes.')+
      sw('solid',store.get('sv-solid','off')==='on','Caixas lisas (sem vidro)','Modais, formulários e painéis com fundo sólido.')+
      sw('sidebar',store.get('sv-side','on')!=='off','Menu lateral','')+
      sw('dock',store.get('sv-dock','on')!=='off','Barra de atalhos inferior','')+
      sw('motion',store.get('sv-motion','full')!=='reduced','Animações','')+
      sw('sounds',pref('sounds','on')!=='off','Sons sutis','Clique, salvar, erro e entrada.')+
      '</div><div class="sv-ap-actions"><button type="button" class="btn outline" data-sv-ap="focus">'+svg('<path d="M9 3H5a2 2 0 0 0-2 2v4M15 3h4a2 2 0 0 1 2 2v4M9 21H5a2 2 0 0 1-2-2v-4M15 21h4a2 2 0 0 0 2-2v-4"/>')+' Modo foco</button><button type="button" class="btn outline" data-sv-ap="keys">'+svg('<rect x="2.5" y="6" width="19" height="12" rx="2.5"/><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M7 14h10"/>')+' Atalhos do teclado</button></div>'+
      '</div><aside class="sv-ap-preview" aria-hidden="true"><div class="sv-ap-mini"><i class="sv-ap-mini-side"><b></b><u></u><u></u><u></u><u></u></i><div class="sv-ap-mini-main"><i class="sv-ap-mini-top"><u></u><b></b></i><div class="sv-ap-mini-cards"><i><u></u><b>R$ 48 mil</b></i><i><u></u><b>12</b></i><i><u></u><b>31%</b></i></div><i class="sv-ap-mini-list"><s></s><s></s><s></s></i><span class="sv-ap-mini-btn">Nova proposta</span></div><i class="sv-ap-mini-dock"></i></div><small>Prévia ao vivo</small></aside></div>';
  }
  function renderAp(){const s=$('#sv-aparencia');if(!s)return;const y=scrollY;s.innerHTML=apHTML();if(Math.abs(scrollY-y)>2)scrollTo(0,y)}
  function apSection(){
    const form=$('#app .layout .content #sv-crm-brand-form');if(!form||$('#sv-aparencia'))return;
    const host=form.closest('section')||form;const s=document.createElement('section');s.className='panel pad sv-aparencia';s.id='sv-aparencia';
    s.innerHTML=apHTML();host.after(s);
    if(sessionStorage.getItem('sv-goto-ap')){sessionStorage.removeItem('sv-goto-ap');setTimeout(()=>s.scrollIntoView({behavior:reduced()?'auto':'smooth',block:'start'}),120)}
  }
  hooks.push(apSection);
  document.addEventListener('click',e=>{
    const b=e.target.closest('[data-sv-ap]');if(!b||!b.closest('#sv-aparencia')||b.matches('input'))return;
    const k=b.dataset.svAp,v=b.dataset.v;
    if(k==='preset')setPreset(v);
    else if(k==='auto'){store.set(AP.auto,v);autoTheme()}
    else if(k==='accent'){store.set(AP.accent,v||null);applyAccent()}
    else if(k==='bgc'){store.set(AP.bgc,v||null);applyBgColor()}
    else if(['glass','bg','font','modal'].includes(k)){store.set(AP[k],(k==='glass'&&v==='normal')||(k==='bg'&&v==='silk')||(k==='font'&&v==='md')||(k==='modal'&&v==='side')?null:v);applyPrefs()}
    else if(k==='density'){if(($('#app .layout')?.dataset.density||'comfortable')!==v)v17Click('density',v);renderAp();return}
    else if(k==='solid'){const on=store.get('sv-solid','off')!=='on';store.set('sv-solid',on?'on':'off');H.classList.toggle('sv-solid',on)}
    else if(k==='contrast'){store.set(AP.contrast,pref('contrast','off')==='on'?null:'on');applyPrefs()}
    else if(k==='sounds'){const on=pref('sounds','on')==='off';store.set(AP.sounds,on?'on':'off');if(on)tone([660,990],.12,.03)}
    else if(k==='motion'){const red=store.get('sv-motion','full')!=='reduced';store.set('sv-motion',red?'reduced':'full');H.classList.toggle('sv-motion-reduced',red);dispatchEvent(new Event('sv-motion-change'))}
    else if(k==='sidebar'){const off=store.get('sv-side','on')!=='off';store.set('sv-side',off?'off':'on');if(off&&store.get('sv-dock','on')==='off'){store.set('sv-dock','on');dispatchEvent(new Event('sv-dock-change'))}H.classList.toggle('sv-side-off',off);setTimeout(()=>dispatchEvent(new Event('resize')),60)}
    else if(k==='dock'){const off=store.get('sv-dock','on')!=='off';store.set('sv-dock',off?'off':'on');if(off&&store.get('sv-side','on')==='off'){store.set('sv-side','on');H.classList.remove('sv-side-off')}dispatchEvent(new Event('sv-dock-change'))}
    else if(k==='focus'){focusMode(true);return}
    else if(k==='keys'){shortcutsWin();return}
    else if(k==='reset'){restore()}
    setTimeout(renderAp,40);
  });
  document.addEventListener('input',e=>{if(e.target.matches?.('#sv-aparencia [data-sv-ap=accent-pick]')){store.set(AP.accent,e.target.value.toLowerCase());applyAccent()}if(e.target.matches?.('#sv-aparencia [data-sv-ap=bgc-pick]')){store.set(AP.bgc,e.target.value.toLowerCase());applyBgColor()}});
  document.addEventListener('change',e=>{if(e.target.matches?.('#sv-aparencia :is([data-sv-ap=accent-pick],[data-sv-ap=bgc-pick])'))setTimeout(renderAp,40)});
  /* o tema mudou (botão do CRM, automático ou tema pronto): a seção mostra o estado novo */
  new MutationObserver(()=>setTimeout(renderAp,30)).observe(H,{attributes:true,attributeFilter:['data-theme']});

  /* ---------- Menu de cima (fx-ui) e janela "Preferências": link "Mais opções" ---------- */
  function goAp(){sessionStorage.setItem('sv-goto-ap','1');if(/^#\/branding(\?|$)/.test(location.hash)&&!/pdf=1|proposal=1/.test(location.hash)){const s=$('#sv-aparencia');if(s){sessionStorage.removeItem('sv-goto-ap');s.scrollIntoView({behavior:reduced()?'auto':'smooth'})}}else location.hash='/branding'}
  function moreLinks(root){
    if(!root||root.querySelector('.sv-ap-more'))return;
    const a=document.createElement('button');a.type='button';a.className='sv-ap-more';a.innerHTML=svg('<path d="M4 7h10M18 7h2M4 17h4M12 17h8"/><circle cx="16" cy="7" r="2"/><circle cx="10" cy="17" r="2"/>')+'<span>Cores, fundo e luzes</span>'+svg('<path d="M9 6l6 6-6 6"/>','class="sv-ap-more-go"');
    a.addEventListener('click',()=>{document.querySelector('.sv-menu')?.remove();if(root.closest('#modal'))$('#modal [data-act=close],#modal .modal-close')?.click();goAp()});
    root.appendChild(a);
  }
  new MutationObserver(()=>{const m=$('body > .sv-menu');if(m)moreLinks(m)}).observe(document.body,{childList:true});
  hooks.push(()=>{const ap=$('#modal .appearance-section');if(ap&&!ap.closest('.content'))moreLinks(ap);const st=$('.settings-grid .appearance-section');if(st)moreLinks(st)});
  /* fx-ui redesenha o menu a cada toque (innerHTML): devolve o link */
  document.addEventListener('click',e=>{if(e.target.closest('.sv-menu [data-sv-opt]'))setTimeout(()=>moreLinks($('body > .sv-menu')),60)});

  /* =========================== BLOCO 8: Tour =========================== */
  /* 77. Balões de vidro com "3 de 6", bolinhas, Voltar, Próximo e Pular; tela escurecida e o item iluminado. */
  const vis=el=>{if(!el)return false;const r=el.getBoundingClientRect(),cs=getComputedStyle(el);return r.width>4&&r.height>4&&cs.visibility!=='hidden'&&cs.display!=='none'};
  const pick=sel=>{for(const s of [].concat(sel)){const el=typeof s==='function'?s():$$(s).find(vis);if(el&&vis(el))return el}return null};
  let tour=null;
  function tourStart(steps,doneKey){
    tourEnd(false);
    const list=steps.map(s=>({...s,el:pick(s.sel)})).filter(s=>s.el);
    if(!list.length)return false;
    const o=document.createElement('div');o.id='sv-tour';o.setAttribute('role','dialog');o.setAttribute('aria-modal','true');o.setAttribute('aria-label','Tour do SolarViewer');
    o.innerHTML='<div class="sv-tour-hole"></div><div class="sv-tour-tip" tabindex="-1"><div class="sv-tour-head"><span class="sv-tour-count"></span><button type="button" class="sv-tour-skip">Pular</button></div><h4></h4><p></p><div class="sv-tour-foot"><span class="sv-tour-dots"></span><span class="sv-tour-btns"><button type="button" class="sv-tour-back">Voltar</button><button type="button" class="sv-tour-next">Próximo</button></span></div></div>';
    document.body.appendChild(o);
    tour={o,list,i:0,doneKey};
    o.addEventListener('click',e=>{if(e.target.closest('.sv-tour-skip'))tourEnd(true,true);else if(e.target.closest('.sv-tour-next'))tourGo(1);else if(e.target.closest('.sv-tour-back'))tourGo(-1);else if(e.target.closest('.sv-tour-dots i'))tourShow([...o.querySelectorAll('.sv-tour-dots i')].indexOf(e.target.closest('i')))});
    tourShow(0);return true;
  }
  function tourGo(d){if(!tour)return;const n=tour.i+d;if(n>=tour.list.length)return tourEnd(true);if(n>=0)tourShow(n)}
  function tourShow(i){
    if(!tour)return;tour.i=i;const s=tour.list[i],o=tour.o,n=tour.list.length;
    if(!s.el.isConnected||!vis(s.el))s.el=pick(s.sel)||s.el;
    s.el.scrollIntoView({block:'nearest',inline:'nearest',behavior:'auto'});
    o.querySelector('.sv-tour-count').textContent=(i+1)+' de '+n;
    o.querySelector('h4').textContent=s.title;o.querySelector('p').textContent=s.text;
    o.querySelector('.sv-tour-dots').innerHTML=tour.list.map((_,k)=>'<i class="'+(k===i?'on':k<i?'past':'')+'" aria-label="Passo '+(k+1)+'"></i>').join('');
    o.querySelector('.sv-tour-back').hidden=i===0;
    o.querySelector('.sv-tour-next').textContent=i===n-1?'Concluir':'Próximo';
    tourPlace();o.querySelector('.sv-tour-tip').focus({preventScroll:true});
  }
  function tourPlace(){
    if(!tour)return;const s=tour.list[tour.i],o=tour.o,hole=o.querySelector('.sv-tour-hole'),tip=o.querySelector('.sv-tour-tip');
    const r=s.el.getBoundingClientRect(),pad=8,vw=innerWidth,vh=innerHeight;
    Object.assign(hole.style,{left:(r.left-pad)+'px',top:(r.top-pad)+'px',width:(r.width+pad*2)+'px',height:(r.height+pad*2)+'px'});
    const tw=Math.min(340,vw-24),th=tip.offsetHeight||170;
    let top,left;
    if(r.bottom+pad+14+th<vh)top=r.bottom+pad+14;else if(r.top-pad-14-th>0)top=r.top-pad-14-th;else top=Math.max(12,Math.min(vh-th-12,r.top+r.height/2-th/2));
    left=r.left+r.width/2-tw/2;
    if(r.width>vw*.5&&r.height>vh*.5){top=vh-th-24;left=vw/2-tw/2}
    if(r.right+14+tw<vw&&r.height>vh*.45&&r.width<vw*.4){left=r.right+pad+14;top=Math.max(12,Math.min(vh-th-12,r.top+40))}
    tip.style.width=tw+'px';tip.style.left=Math.max(12,Math.min(vw-tw-12,left))+'px';tip.style.top=Math.max(12,top)+'px';
  }
  /* Pular encerra o tour inteiro que está aberto (todos os passos). Os mini tours das áreas continuam aparecendo na primeira vez. */
  function tourEnd(done){if(!tour)return;if(done&&tour.doneKey)store.set(tour.doneKey,'1');tour.o.remove();tour=null}
  store.set('sv-tour-off',null);
  addEventListener('resize',()=>tourPlace());addEventListener('scroll',()=>tourPlace(),{capture:true,passive:true});
  document.addEventListener('keydown',e=>{if(!tour)return;if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();tourEnd(true,true)}else if(e.key==='ArrowRight'){e.preventDefault();tourGo(1)}else if(e.key==='ArrowLeft'){e.preventDefault();tourGo(-1)}},true);

  /* ---------- 74. Tour de primeira vez ---------- */
  const MAIN_TOUR=[
    {sel:['#app .layout > #side'],title:'Menu lateral',text:'Todas as telas do CRM ficam aqui, separadas por área. Toque na logo para recolher ou abrir o menu.'},
    {sel:['.sv-dock','.sv359-mobile-nav'],title:'Barra de atalhos',text:'Atalhos para as telas que você mais usa. Ela pode ser ligada ou desligada em Aparência.'},
    {sel:['#app .topbar .top-search'],title:'Busca',text:'Procura clientes, propostas e registros em todos os módulos. No teclado, use Ctrl + K.'},
    {sel:['#app .topbar .v17-collapse'],title:'Aparência',text:'Ajustes rápidos do menu, da barra e das animações. Em Cores, fundo e luzes você muda cor, tema, vidro, fundo e letra.'}
  ];
  /* V710: o tour inicial passa pelas áreas do menu (visão geral, comercial, administrativo...) de forma resumida */
  const tourKey=()=>$('#app > .layout')&&window.svTourAccountKey?.();
  const tourMain=()=>tourStart([{sel:['.mobile-menu','#app .layout > #side','.topbar','.content'],title:'Conheça o novo SolarViewer',text:'Veja onde encontrar as áreas do CRM e como ajustar a aparência.'},...areaSteps(),...MAIN_TOUR.slice(1)],tourKey());
  /* V720: tours nunca aparecem no login, no site público, na proposta ou por cima de outra camada
     (boas-vindas do login, carregamento, janelas, busca, menus). O inicial espera o painel carregar. */
  function overlayBusy(){
    if(document.hidden||!$('#app > .layout .content')||$('#app > .startup'))return true;
    if($('.sv-auth-welcome,[data-sv-ghost],#sv-keys,body > .sv-menu,#sv-tour,#sv-silk.is-hold'))return true;
    if($('#modal')?.innerHTML.trim())return true;
    const acc=$('#sv-account-menu');if(acc&&!acc.hidden)return true;
    if($('#app .content :is(.loading,.sv-skel-page,.sv-skel-line)'))return true;
    return false;
  }
  window.svOverlayBusy=overlayBusy;
  const shown=new Set();
  let firstTimer=0,activeKey=null;
  function firstTour(){
    const key=tourKey();
    if(activeKey!==key){
      clearInterval(firstTimer);firstTimer=0;
      if(tour)tourEnd(false);
      activeKey=key;
    }
    if(!key||firstTimer||shown.has(key)||store.get(key))return;
    firstTimer=setInterval(()=>{
      if(key!==tourKey()||store.get(key)){clearInterval(firstTimer);firstTimer=0;return}
      /* só na visão geral, para não abrir por cima de outra página */
      if(overlayBusy()||$('#app > .layout')?.dataset.page!=='dashboard'||$('#sv-auth-transition')||!$('.content h1')||document.activeElement?.matches('input,textarea,select,[contenteditable=true]'))return;
      if(tourMain()){shown.add(key);clearInterval(firstTimer);firstTimer=0}
    },450);
  }
  hooks.push(firstTour);

  /* "Fazer tour" fixo no menu Aparência e no menu da conta */
  function tourLinks(){
    const m=$('body > .sv-menu');if(m&&!m.querySelector('.sv-tour-link')){const b=document.createElement('button');b.type='button';b.className='sv-tour-link';b.innerHTML=svg('<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .8-1 1.5v.4M12 17h.01"/>')+'<span>Fazer tour</span>';b.addEventListener('click',()=>{m.remove();setTimeout(tourMain,120)});const more=m.querySelector('.sv-ap-more');more?m.insertBefore(b,more):m.appendChild(b)}
    const acc=$('#sv-account-menu');if(acc&&!acc.querySelector('.sv-tour-link')){const b=document.createElement('button');b.type='button';b.className='sv-tour-link';b.innerHTML=svg('<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .8-1 1.5v.4M12 17h.01"/>',' width="17" height="17"')+' Fazer tour';b.addEventListener('click',()=>{acc.hidden=true;setTimeout(tourMain,120)});const hr=acc.querySelector('hr');hr?acc.insertBefore(b,hr):acc.appendChild(b)}
  }
  hooks.push(tourLinks);
  new MutationObserver(()=>{if($('body > .sv-menu'))tourLinks()}).observe(document.body,{childList:true});
  document.addEventListener('click',e=>{if(e.target.closest('.sv-menu [data-sv-opt]'))setTimeout(tourLinks,70)});

  /* ---------- 75. Tour por tela: botão "?" que explica os botões que já existem ali ---------- */
  const BTN_TEXT=[
    [/nov[oa] lead/,'Novo lead','Cadastra um lead com nome, contato e próximos passos.'],
    [/nova proposta/,'Nova proposta','Abre o passo a passo para montar uma proposta para o cliente.'],
    [/import/,'Importar','Traz vários registros de uma planilha de uma vez.'],
    [/export|baixar|csv/,'Exportar','Baixa os dados desta tela em arquivo.'],
    [/filtr/,'Filtros','Mostra só os itens que você quer ver.'],
    [/agend|compromisso|evento/,'Novo compromisso','Marca uma visita, reunião ou tarefa na agenda.'],
    [/config|regra|prefer|ajust/,'Ajustes','Muda as regras usadas nesta tela.'],
    [/^\+?\s*(nov[oa]|adicionar|cadastrar)/,'','Cadastra um novo item nesta tela.']
  ];
  function headSteps(){
    return $$('#app .layout .content .page-head .head-actions :is(a,button)').filter(b=>vis(b)&&!b.classList.contains('sv-tour-help')&&b.textContent.trim()).slice(0,4).map(b=>{
      const t=b.textContent.trim().replace(/\s+/g,' '),low=t.toLowerCase(),hit=BTN_TEXT.find(([re])=>re.test(low));
      return {sel:[()=>b],title:t,text:hit?hit[2]:'Abre '+t.toLowerCase()+'.'};
    });
  }
  const SCREEN={
    leads:()=>[...headSteps(),{sel:['#app .content .module-summary','#app .content .module-stat'],title:'Resumo',text:'Os números mostram quantos leads há em cada situação. Toque num deles para filtrar a lista.'},{sel:['#app .content input[type=search]','#app .content .table-tools input'],title:'Procurar',text:'Procura nesta lista enquanto você digita.'},{sel:['#app .content .table-wrap','#app .content .data-table'],title:'Lista de leads',text:'Toque numa linha para abrir o lead, ver o histórico e mudar a etapa.'}],
    pipeline:()=>[...headSteps(),{sel:['#app .content .kanban-col','#app .content .kanban-column','#app .content [class*=kanban] > *'],title:'Etapas do funil',text:'Cada coluna é uma etapa da venda. Arraste o cartão para a próxima etapa quando o cliente avançar.'},{sel:['#app .content .kanban-cards > *','#app .content .kanban-card'],title:'Cartão do cliente',text:'Toque no cartão para abrir a oportunidade com todos os dados.'}],
    proposals:()=>[...headSteps(),{sel:['#app .content .module-summary','#app .content .module-stat'],title:'Resumo',text:'Quantas propostas estão em cada situação. Toque num número para filtrar.'},{sel:['#app .content .v17-subtabs','#app .content .v18-subtabs','#app .content [role=tablist]'],title:'Abas',text:'Troca entre as listas desta área.'},{sel:['#app .content .table-wrap','#app .content .data-table'],title:'Lista de propostas',text:'Toque numa proposta para ver, compartilhar o link ou gerar o PDF.'}],
    calendar:()=>[...headSteps(),{sel:['#app .content .sv-cal-toggle'],title:'Semana ou mês',text:'Escolha ver a semana com os dias lado a lado ou o mês inteiro.'},{sel:['#app .content .sv-week-prev','#app .content [data-v16=calendar-prev]'],title:'Mudar o período',text:'As setas passam para a semana ou o mês anterior e o próximo.'},{sel:['#app .content .sv-week','#app .content .v16-calendar'],title:'Seus compromissos',text:'Cada compromisso aparece no seu dia. Toque nele para abrir.'}]
  };
  SCREEN.appointments=SCREEN.calendar;
  const routeName=()=>(location.hash.replace(/^#\/?/,'').split(/[/?]/)[0]||'dashboard');
  function helpButtons(){
    const r=routeName(),acts=$('#app .layout .content .page-head .head-actions');
    if(SCREEN[r]&&acts&&!acts.querySelector('.sv-tour-help')){
      const b=document.createElement('button');b.type='button';b.className='btn outline sv-tour-help';b.title='Como usar esta tela';b.setAttribute('aria-label','Como usar esta tela');b.textContent='?';
      b.addEventListener('click',()=>{if(!tourStart(SCREEN[r](),null))toast7('Nada para mostrar nesta tela agora.')});acts.prepend(b);
    }
    const q=$('#modal #v17-quote');
    if(q){const steps=$('.v18-quote-steps',q);if(steps&&!q.querySelector('.sv-tour-help')){const b=document.createElement('button');b.type='button';b.className='sv-tour-help sv-tour-help-q';b.title='Como preencher a proposta';b.setAttribute('aria-label','Como preencher a proposta');b.textContent='?';b.addEventListener('click',()=>quoteTour());steps.after(b)}
      if(store.get('sv-tour-auto')==='on'&&!store.get('sv-tour-quote-done')&&!store.get('sv-tour-off')&&!q.dataset.svTourAsked){q.dataset.svTourAsked='1';setTimeout(()=>{if(q.isConnected&&!tour&&!$('.sv-auth-welcome,[data-sv-ghost],#sv-keys,#sv-silk.is-hold'))quoteTour(true)},700)}}
  }
  hooks.push(helpButtons);
  function toast7(msg){const t=$('#toast');if(!t)return;t.textContent=msg;t.className='show';setTimeout(()=>t.classList.remove('show'),2600)}

  /* ---------- 76. Tour guiado da primeira Nova proposta, campo por campo ---------- */
  const FIELD_TIP=[
    [/nome do cliente/,'Digite o nome. Se o cliente já existe, ele aparece na lista para escolher; se não, o CRM cadastra junto com a proposta.'],
    [/telefone|whatsapp/,'Contato do cliente novo, usado para enviar a proposta.'],
    [/consumo|kwh/,'O consumo médio mensal da conta de luz. Ele define o tamanho do sistema.'],
    [/conta|valor da fatura|fatura/,'Valor médio da conta de luz, para calcular a economia.'],
    [/tarifa/,'Preço do kWh na concessionária do cliente.'],
    [/cidade|munic|entrega/,'Cidade da instalação. Ela define a irradiação solar e o frete.'],
    [/telhado|superf|estrutura|cobertura/,'Tipo de telhado, que define a estrutura de fixação dos painéis.'],
    [/fase|liga|padr/,'Tipo de ligação da casa, para escolher um inversor compatível.'],
    [/manual/,'Marque para montar a proposta sem kit obrigatório, com potência e preço definidos por você.']
  ];
  function quoteTour(auto){
    const q=$('#modal #v17-quote');if(!q)return;
    const sec=$$('[data-qstep]',q).find(s=>!s.hidden)||q;
    const fields=$$('label',sec).filter(l=>vis(l)&&l.querySelector('input:not([type=hidden]),select,textarea')).slice(0,7).map(l=>{
      const name=([...l.childNodes].find(n=>n.nodeType===3&&n.textContent.trim())?.textContent||l.querySelector('.sv-fl-text')?.textContent||l.textContent).trim().replace(/\s+/g,' ').slice(0,60);
      const low=name.toLowerCase(),hit=FIELD_TIP.find(([re])=>re.test(low));
      return {sel:[()=>l],title:name,text:hit?hit[1]:'Preencha este campo para seguir para a próxima etapa.'};
    });
    const steps=[{sel:['#modal .v18-quote-steps'],title:'Etapas da proposta',text:'A proposta é feita em etapas. Toque no número de uma etapa para voltar a ela quando quiser.'},...fields,
      {sel:['#modal #v17-quote [data-v18=quote-next]','#modal #v17-quote .v18-quote-actions .btn.primary','#modal #v17-quote button[type=submit]'],title:'Próxima etapa',text:'Quando terminar os campos, avance. Nada é enviado ao cliente até você gerar o link ou o PDF.'}];
    tourStart(steps,'sv-tour-quote-done');
    if(auto&&tour)tour.o.classList.add('sv-tour-auto');
  }
  window.svTour={main:tourMain,quote:quoteTour};

  /* =========================== BLOCO 13 =========================== */
  /* ---------- 79. Troca de tema em círculo a partir do botão (View Transitions) ---------- */
  let vtPass=false;
  document.addEventListener('click',e=>{
    if(vtPass||!e.isTrusted)return;
    const b=e.target.closest('[data-act=theme-toggle],[data-act=set-theme]');if(!b)return;
    const to=b.dataset.act==='theme-toggle'?(H.dataset.theme==='dark'?'light':'dark'):b.dataset.value;
    if(!to||to===H.dataset.theme||!document.startViewTransition||reduced())return;
    e.preventDefault();e.stopImmediatePropagation();
    const r=b.getBoundingClientRect(),x=e.clientX||r.left+r.width/2,y=e.clientY||r.top+r.height/2,R=Math.hypot(Math.max(x,innerWidth-x),Math.max(y,innerHeight-y));
    H.classList.add('sv-vt');
    const t=document.startViewTransition(()=>{vtPass=true;try{b.click()}finally{vtPass=false}});
    t.ready.then(()=>H.animate({clipPath:[`circle(0px at ${x}px ${y}px)`,`circle(${R}px at ${x}px ${y}px)`]},{duration:620,easing:'cubic-bezier(.4,0,.2,1)',pseudoElement:'::view-transition-new(root)'})).catch(()=>{});
    t.finished.finally(()=>H.classList.remove('sv-vt'));
  },true);

  // Production intentionally avoids a service worker: API and frontend updates stay network-only.

  /* =========================== V710: ajustes pedidos pelo dono =========================== */

  /* ---------- Tour por áreas do menu ---------- */
  const AREA_LEAD={'VISÃO GERAL':'O painel com os números do dia, avisos e atalhos.','COMERCIAL':'Tudo da venda','ADMINISTRATIVO':'A papelada do cliente','ENGENHARIA':'Do projeto à obra','FINANCEIRO':'O dinheiro da empresa','GESTÃO E PRODUTIVIDADE':'O dia a dia da equipe','PÓS-VENDA':'O cuidado depois da instalação','INTELIGÊNCIA E CRESCIMENTO':'Para buscar e atender clientes','AJUSTES':'Configurações da empresa, integrações e aparência.'};
  const ROUTE_TXT={dashboard:'O painel com os números do dia, avisos e atalhos.',insights:'Indicadores da área comercial.',solarcalc:'Dimensionamento de sistemas solares.',contacts:'Todos os contatos da empresa.',
    leads:'Os contatos que chegam do tráfego e do site. Cadastre, filtre e acompanhe cada lead.',pipeline:'As oportunidades em colunas, uma para cada etapa da venda. Arraste o cartão quando o cliente avançar.',
    proposals:'Todas as propostas, com link para o cliente e PDF.',marketplace:'Equipamentos e kits para montar as propostas.',adminops:'Documentos e contratos de cada cliente.',powers:'Procurações para a concessionária.',
    'solar-financing':'Simulações e pedidos de financiamento solar.',surveys:'A agenda das visitas. Crie, marque e arraste para outro horário.',engineering:'A mesa do projetista, com os documentos de cada obra.',homologations:'A linha do tempo dos pedidos na concessionária.',
    purchases:'A lista de compra das obras aprovadas.',deliveries:'O rastreio do material até a conferência.',installations:'A escala das equipes de instalação.',workorders:'Serviços fora das etapas da obra.',field:'O roteiro do dia do técnico.',
    transactions:'Entradas e saídas da empresa.',commissions:'Comissões da equipe de vendas.',financings:'Financiamentos dos clientes.',tasks:'Tarefas da equipe, com prazos.',goals:'Metas e o andamento de cada uma.',
    plants:'Usinas instaladas e a geração de cada uma.',maintenance:'Manutenções e chamados.',clientportal:'O acesso do cliente para acompanhar o projeto.',prospecting:'Busca de novos clientes.',
    assistant:'Assistente com inteligência artificial.',messages:'Conversas com clientes em um só lugar.',campaigns:'Campanhas de marketing.',settings:'Configurações da empresa, integrações e aparência.'};
  const groupLabel=d=>($('.sv410-group-label',d)?.textContent||'').trim();
  const groupItems=d=>$$('.v16-navlinks a.nav-item',d).map(a=>a.textContent.trim()).filter(Boolean);
  const listPt=a=>a.length<2?a.join(''):a.slice(0,-1).join(', ')+' e '+a[a.length-1];
  function areaSteps(){
    if(!vis($('#app .layout > #side')))return [];
    return $$('#side details[data-navgroup]').filter(d=>vis(d.querySelector('summary'))).map(d=>{
      const label=groupLabel(d),items=groupItems(d),lead=AREA_LEAD[label]||'';
      const title=label.charAt(0)+label.slice(1).toLowerCase();
      const text=items.length?(lead&&!lead.endsWith('.')?lead+': ':lead?lead+' ':'Aqui ficam: ')+listPt(items)+'.':(lead||'Abra para ver as telas desta área.');
      return {sel:[()=>d.querySelector('summary')],title,text};
    });
  }
  /* mini tour na primeira vez que a pessoa clica em cada área: no menu lateral, na barra de baixo ou no menu do celular */
  const areaKey=label=>'sv-tour-area-'+label.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/[^a-z0-9]+/g,'-');
  function areaTour(label,links,anchor){
    const key=areaKey(label);if(!label||store.get(key)||tour)return false;
    const steps=links.map(l=>({sel:[()=>vis(l.el)?l.el:anchor],title:l.label,text:ROUTE_TXT[l.route]||('Abre '+l.label.toLowerCase()+'.')}));
    if(!steps.length)return false;
    const t=label.charAt(0)+label.slice(1).toLowerCase();steps[0].title=t+': '+steps[0].title;
    if(tourStart(steps,null)){store.set(key,'1');return true}return false;
  }
  /* igual ao overlayBusy, mas a barra de baixo e o menu do celular podem estar abertos */
  const overlayBusyFor=()=>document.hidden||!$('#app > .layout .content')||!!$('.sv-auth-welcome,[data-sv-ghost],#sv-keys,body > .sv-menu,#sv-tour,#sv-silk.is-hold')||!!$('#modal')?.innerHTML.trim();
  function tryArea(fn,n=0){setTimeout(()=>{if(tour)return;if(overlayBusyFor()){if(n<8)tryArea(fn,n+1);return}fn()},n?350:420)}
  document.addEventListener('click',e=>{
    if(!e.isTrusted||tour||store.get('sv-tour-auto')!=='on')return;
    const sum=e.target.closest('#side details[data-navgroup] > summary');
    if(sum){const d=sum.parentElement;if(d.dataset.navgroup==='0'||$('#app .layout.v17-collapsed'))return;const label=groupLabel(d);if(store.get(areaKey(label)))return;
      tryArea(()=>{const fresh=$$('#side details[data-navgroup]').find(x=>groupLabel(x)===label)||d;
        areaTour(label,$$('.v16-navlinks a.nav-item',fresh).map(a=>({el:a,label:a.textContent.trim(),route:a.dataset.nav})),fresh.querySelector('summary'))});return}
    const g=e.target.closest('.sv-dock button[data-g]');
    if(g){const d=$('#side details[data-navgroup="'+CSS.escape(g.dataset.g)+'"]');if(!d||g.dataset.g==='0')return;const label=groupLabel(d);if(store.get(areaKey(label)))return;
      tryArea(()=>areaTour(label,$$('.v16-navlinks a.nav-item',d).map(a=>{const el=$('.sv-dock-pop a[href="#/'+a.dataset.nav+'"]');return {el:vis(el)?el:g,label:a.textContent.trim(),route:a.dataset.nav}}),g))}
  });

  /* ---------- Saudação mais visível, na cor do texto e não em branco puro ---------- */
  function greetBig(){
    const head=$('#app .content .dashboard-heading');if(!head)return;const b=$('.dashboard-date .sv-greet',head);if(!b||$('.sv-greet-big',head))return;
    const m=b.textContent.match(/^(.*?),\s*(.+)$/);if(!m)return;
    const h=document.createElement('p');h.className='sv-greet-big';h.innerHTML='<span></span> <b></b>';h.firstChild.textContent=m[1]+',';h.lastChild.textContent=m[2];
    b.remove();(head.querySelector('.dashboard-date')||head.firstElementChild).before(h);
    if(!reduced()&&window.svTypeIn&&!h.dataset.svOnce){h.dataset.svOnce='1';h.animate([{opacity:0,filter:'blur(8px)',transform:'translateY(8px)'},{opacity:1,filter:'blur(0)',transform:'none'}],{duration:700,easing:'cubic-bezier(.16,1,.3,1)'})}
  }
  hooks.push(greetBig);

  /* ---------- Primeiros passos: configuração essencial, cada passo abre a tela certa ---------- */
  const SETUP=[
    ['pricing','Custos e premissas solares','Precificação comercial','[data-v236="rules"]'],
    ['alerts','Alertas de leads','Prazos e cores dos leads','[data-v23="prefs"]'],
    ['timing','Validade e temperatura das propostas','Quando a proposta esfria e vence','[data-sv-proposal-timing]'],
    ['brand','Identidade do CRM','Logo e cor do sistema','#/branding'],
    ['fortlev','Integração Fortlev','Kits e preços oficiais','[data-ft="connect"]'],
    ['clicksign','Integração Clicksign','Assinatura dos contratos','[data-sv273-click-config]']
  ];
  const setupDone=()=>{try{return JSON.parse(store.get('sv-setup-steps','{}'))||{}}catch{return {}}};
  const markSetup=k=>{const d=setupDone();if(d[k])return;d[k]=1;store.set('sv-setup-steps',JSON.stringify(d));$('.sv-setup-steps')?.remove();later()};
  let setupOpen=null;
  function openSetup(k){
    const st=SETUP.find(x=>x[0]===k);if(!st)return;
    if(st[3].startsWith('#')){setupOpen=k;location.hash=st[3].slice(1);return}
    const go=()=>{const b=$('#app .content '+st[3]);if(b){setupOpen=k;b.click();return true}return false};
    if(routeName()==='settings'&&go())return;
    location.hash='/settings';let n=0;const t=setInterval(()=>{if(go()||++n>40){clearInterval(t);if(n>40)toast7('Esta opção não aparece para o seu acesso.')}},100);
  }
  /* abrir a tela e fechar, mudar algo ou sair dela conta como feito */
  document.addEventListener('click',e=>{if(!e.isTrusted)return;for(const st of SETUP){if(!st[3].startsWith('#')&&e.target.closest('#app .content '+st[3])){setupOpen=st[0];return}}},true);
  new MutationObserver(()=>{if(setupOpen&&setupOpen!=='brand'&&!$('#modal')?.innerHTML.trim()){markSetup(setupOpen);setupOpen=null}}).observe(document.getElementById('modal')||document.body,{childList:true});
  let wasBrand=false;
  addEventListener('hashchange',()=>{const r=routeName(),q=location.hash;const isBrand=r==='branding'&&!/pdf=1|proposal=1/.test(q);if(wasBrand&&!isBrand)markSetup('brand');wasBrand=isBrand});
  document.addEventListener('change',e=>{if(e.target.closest?.('#sv-crm-brand-form'))markSetup('brand')});
  function setupSteps(){
    const content=$('#app .layout .content');const heading=content&&$('.dashboard-heading',content);if(!heading)return;
    $('.sv-first-steps:not(.sv-setup-steps)',content)?.remove();
    if(store.get('sv-setup-hidden')||$('.sv-setup-steps',content))return;
    wasBrand=wasBrand||(routeName()==='branding');
    const d=setupDone(),done=SETUP.filter(x=>d[x[0]]).length;if(done===SETUP.length)return;
    const box=document.createElement('section');box.className='panel sv-first-steps sv-setup-steps';box.setAttribute('aria-label','Primeiros passos');
    box.innerHTML='<header><div><b>Primeiros passos</b><small>'+done+' de '+SETUP.length+' · não é obrigatório</small></div><i class="sv-fs-bar"><i style="width:'+Math.round(done*100/SETUP.length)+'%"></i></i><button type="button" class="sv-setup-hide" title="Ocultar primeiros passos" aria-label="Ocultar primeiros passos">'+svg('<path d="M6 6l12 12M18 6L6 18"/>')+'</button></header><ol>'+
      SETUP.map(([k,t,h])=>'<li class="'+(d[k]?'is-done':'')+'"><a href="#/settings" data-sv-setup="'+k+'"><span class="sv-fs-dot">'+(d[k]?CHECK:'')+'</span><span><b>'+t+'</b><small>'+h+'</small></span></a></li>').join('')+'</ol>';
    box.addEventListener('click',e=>{const a=e.target.closest('[data-sv-setup]');if(a){e.preventDefault();openSetup(a.dataset.svSetup);return}if(e.target.closest('.sv-setup-hide')){store.set('sv-setup-hidden','1');box.remove()}});
    const setup=$('.v240-setup',content);if(setup){setup.classList.add('sv-has-steps');setup.after(box)}else heading.after(box);
  }
  hooks.push(setupSteps);

  /* ---------- V740: menu lateral do celular fecha ao tocar fora, com Esc e ao deslizar para a esquerda ---------- */
  let scrim=null;
  const sideOpen=()=>{const s=$('#app #side');return s&&s.classList.contains('mobile-open')&&innerWidth<=1000?s:null};
  const closeSide=()=>{const s=$('#app #side');if(s)s.classList.remove('mobile-open');syncScrim()};
  function syncScrim(){
    const side=sideOpen(),on=!!side;
    /* o fundo fica junto do menu (mesma camada), assim o menu continua por cima dele */
    if(on&&(!scrim||scrim.parentElement!==side.parentElement)){scrim?.remove();scrim=document.createElement('div');scrim.className='sv-side-scrim';scrim.setAttribute('aria-hidden','true');
      scrim.addEventListener('click',e=>{e.preventDefault();e.stopPropagation();closeSide()});side.parentElement.insertBefore(scrim,side)}
    if(scrim)requestAnimationFrame(()=>scrim&&scrim.classList.toggle('is-on',!!sideOpen()));
  }
  document.addEventListener('click',()=>setTimeout(syncScrim,0));
  addEventListener('resize',syncScrim,{passive:true});
  addEventListener('hashchange',()=>{if(sideOpen())closeSide()});
  document.addEventListener('keydown',e=>{if(e.key==='Escape'&&sideOpen()){closeSide()}});
  let swX=null,swY=0;
  document.addEventListener('touchstart',e=>{const s=sideOpen();if(!s||!e.touches[0])return;swX=e.touches[0].clientX;swY=e.touches[0].clientY},{passive:true});
  document.addEventListener('touchend',e=>{if(swX==null)return;const t=e.changedTouches[0],dx=t.clientX-swX,dy=t.clientY-swY;swX=null;if(dx<-60&&Math.abs(dy)<Math.abs(dx)*.7&&sideOpen())closeSide()},{passive:true});
  hooks.push(syncScrim);
  /* no celular a conta vira só o círculo com a inicial: o leitor de tela continua lendo o nome */
  hooks.push(()=>{const b=$('#app .topbar .sv-account-trigger');if(b&&!b.hasAttribute('aria-label')){const t=[...$$('.sv-account-identity > *',b)].map(e=>e.textContent.trim()).filter(Boolean).join(' · ');if(t)b.setAttribute('aria-label','Minha conta · '+t)}});

  /* ---------- Banner do painel: céu estrelado, estrela ao clicar ---------- */
  let heroAcc=null;new MutationObserver(()=>{heroAcc=null}).observe(H,{attributes:true,attributeFilter:['style','class','data-theme','data-accent']});
  function heroSky(){
    const hero=$('#app .content .sv-nova-hero');if(!hero||hero.querySelector('.sv-hero-sky'))return;
    $$('.sv-nova-array > i',hero).forEach((n,i)=>n.style.setProperty('--sv-i',i));
    const c=document.createElement('canvas');c.className='sv-hero-sky';c.setAttribute('aria-hidden','true');hero.prepend(c);
    const x=c.getContext('2d'),dust=[],sparks=[],rings=[],stars=[];let raf=0,W=0,Hh=0,dpr=Math.min(2,devicePixelRatio||1);
    const size=()=>{const r=hero.getBoundingClientRect();W=r.width;Hh=r.height;c.width=W*dpr;c.height=Hh*dpr;x.setTransform(dpr,0,0,dpr,0,0)};size();
    for(let i=0;i<55;i++)dust.push({x:Math.random(),y:Math.random(),s:Math.random()*1.3+.3,p:Math.random()*6.28,v:Math.random()*.00012+.00004});
    /* V730: a cor de destaque é lida uma vez e só de novo quando o tema ou a cor mudam (antes era lida a cada quadro) */
    const col=()=>heroAcc||(heroAcc=getComputedStyle(H).getPropertyValue('--accent-rgb').trim()||'150,110,230');
    const light=()=>H.dataset.theme==='light';
    function frame(now){
      if(!c.isConnected){cancelAnimationFrame(raf);return}if(!seen){raf=0;return}raf=requestAnimationFrame(frame);
      if(document.hidden||$('#modal .modal-box'))return;
      x.clearRect(0,0,W,Hh);const a=col(),L=light();
      for(const d of dust){if(!reduced())d.y-=d.v;if(d.y<0)d.y=1;const al=.22+.38*Math.sin(now/700+d.p);x.fillStyle=L?`rgba(${a},${al*.8})`:`rgba(235,225,255,${al})`;x.beginPath();x.arc(d.x*W,d.y*Hh,d.s,0,6.283);x.fill()}
      for(let i=sparks.length-1;i>=0;i--){const k=sparks[i];k.life+=k.dl;if(k.life>=1){sparks.splice(i,1);continue}k.x+=k.vx;k.y+=k.vy;k.vx*=.955;k.vy=k.vy*.955+.04;k.rot+=k.vr;
        const sz=k.s*(1-k.life*.5);x.save();x.translate(k.x,k.y);x.rotate(k.rot);x.globalAlpha=1-k.life;x.fillStyle=k.c;x.shadowColor=k.c;x.shadowBlur=8;x.beginPath();
        for(let j=0;j<8;j++){const rr=j%2?sz*.32:sz,an=j*Math.PI/4;x.lineTo(Math.cos(an)*rr,Math.sin(an)*rr)}x.closePath();x.fill();x.restore()}
      for(let i=rings.length-1;i>=0;i--){const g=rings[i];g.life+=.03;if(g.life>=1){rings.splice(i,1);continue}const e=1-Math.pow(1-g.life,3);x.strokeStyle=`rgba(${a},${(1-g.life)*.7})`;x.lineWidth=2*(1-g.life)+.5;x.beginPath();x.arc(g.x,g.y,8+e*70,0,6.283);x.stroke()}
      for(let i=stars.length-1;i>=0;i--){const s=stars[i];s.life+=s.k;if(s.life>=1){stars.splice(i,1);continue}const e=s.life,px=s.x+s.dx*e,py=s.y+s.dy*e,len=110*(1-Math.abs(e-.5)*1.6),Ln=Math.hypot(s.dx,s.dy),ux=s.dx/Ln,uy=s.dy/Ln;
        const gr=x.createLinearGradient(px,py,px-ux*len,py-uy*len);gr.addColorStop(0,L?`rgba(${a},${1-e})`:`rgba(255,255,255,${1-e})`);gr.addColorStop(1,`rgba(${a},0)`);x.strokeStyle=gr;x.lineWidth=2;x.lineCap='round';x.beginPath();x.moveTo(px,py);x.lineTo(px-ux*len,py-uy*len);x.stroke()}
      if(reduced()&&!sparks.length&&!rings.length&&!stars.length){cancelAnimationFrame(raf);raf=0}
    }
    /* V730: o céu do banner para de desenhar quando o banner sai da tela e volta quando ele aparece */
    let seen=true;if(window.IntersectionObserver)new IntersectionObserver(es=>{seen=es[es.length-1].isIntersecting;if(seen&&!raf&&c.isConnected)raf=requestAnimationFrame(frame)}).observe(hero);
    raf=requestAnimationFrame(frame);
    new ResizeObserver(size).observe(hero);

  }
  hooks.push(heroSky);

  /* ---------- Login: brilho ao digitar, explosão ao apertar, troca de tela que some e reaparece ---------- */
  let kc=null,kx=null,kp=[],kraf=0;
  function keySpark(inp){
    if(reduced())return;
    if(!kc){kc=document.createElement('canvas');kc.className='sv-key-fx';kc.setAttribute('aria-hidden','true');document.body.appendChild(kc);kx=kc.getContext('2d')}
    if(kc.width!==innerWidth||kc.height!==innerHeight){kc.width=innerWidth;kc.height=innerHeight}
    const r=inp.getBoundingClientRect(),cs=getComputedStyle(inp);kx.font=cs.font;
    const shown=inp.type==='password'?'•'.repeat(inp.value.length):inp.value;
    const px=Math.min(r.right-14,r.left+parseFloat(cs.paddingLeft)+kx.measureText(shown).width-inp.scrollLeft),py=r.top+r.height/2;
    for(let i=0;i<5;i++){const an=-Math.PI/2+(Math.random()-.5)*2.2,v=.8+Math.random()*1.8;kp.push({x:px,y:py,vx:Math.cos(an)*v,vy:Math.sin(an)*v,life:0,s:1+Math.random()*1.6,h:255+Math.random()*45})}
    inp.animate([{boxShadow:'0 0 0 0 rgba(var(--accent-rgb),.0)'},{boxShadow:'0 0 0 3px rgba(var(--accent-rgb),.35),0 0 24px -4px rgba(var(--accent-rgb),.6)'},{boxShadow:'0 0 0 0 rgba(var(--accent-rgb),0)'}],{duration:420,easing:'ease-out'});
    if(!kraf)kraf=requestAnimationFrame(function f(){kx.clearRect(0,0,kc.width,kc.height);kp=kp.filter(p=>p.life<1);
      for(const p of kp){p.life+=.035;p.x+=p.vx;p.y+=p.vy;p.vy+=.03;kx.fillStyle=`hsla(${p.h},95%,82%,${1-p.life})`;kx.beginPath();kx.arc(p.x,p.y,p.s*(1-p.life*.5),0,6.283);kx.fill()}
      kraf=kp.length?requestAnimationFrame(f):0;if(!kraf)kx.clearRect(0,0,kc.width,kc.height)});
  }
  document.addEventListener('input',e=>{const t=e.target;if(e.isTrusted&&t.matches?.('#app .auth-layout input:not([type=checkbox]):not([type=radio])'))keySpark(t)});
  document.addEventListener('pointerdown',e=>{
    const b=e.isTrusted&&e.button===0&&e.target.closest('#app .auth-layout :is(button[type=submit],.btn.primary)');if(!b||reduced())return;
    const r=b.getBoundingClientRect();window.svSilk?.burst?.(r.left+r.width/2,r.top+r.height/2);
    b.animate([{transform:'scale(1)'},{transform:'scale(.94)'},{transform:'scale(1.03)'},{transform:'scale(1)'}],{duration:480,easing:'cubic-bezier(.34,1.56,.64,1)'});
  },true);
  /* troca entre entrar, esqueci e cadastro: a tela atual se desfaz e a nova se monta (como no vídeo de referência) */
  addEventListener('hashchange',e=>{
    if(reduced())return;const card=$('#app .auth-layout .auth-card');if(!card)return;
    const AUTH=/#\/(entrar|esqueci|recuperar|cadastro)\b/;if(!AUTH.test(e.oldURL)||!AUTH.test(e.newURL))return;
    const r=card.getBoundingClientRect(),ghost=card.cloneNode(true);ghost.querySelectorAll('[id]').forEach(n=>n.removeAttribute('id'));ghost.removeAttribute('id');ghost.inert=true;
    const layout=card.closest('.auth-layout'),area=card.parentElement,w1=document.createElement('div'),w2=document.createElement('div');
    w1.className=layout.className;w1.style.display='contents';w2.className=area.className;w2.style.display='contents';
    Object.assign(ghost.style,{position:'fixed',left:r.left+'px',top:r.top+'px',width:r.width+'px',height:r.height+'px',margin:0,zIndex:50,pointerEvents:'none'});
    w2.appendChild(ghost);w1.appendChild(w2);document.body.appendChild(w1);
    /* a tela atual vira poeira (efeito do V610), mais rápido que na entrada */
    (window.svAuthFx?window.svAuthFx.disintegrate(ghost,750):Promise.resolve()).then(()=>w1.remove());
    authSwap=true;
  });
  let authSwap=false;
  /* a nova tela se monta em fx-auth.js, com as partículas e o efeito do vídeo por cima */

  /* CRM route entrances are handled once by fx-motion.js. */

  /* ---------- Wiring ---------- */
  window.svV700={hook:fn=>hooks.push(fn),$,$$,svg,reduced};
  let tm=0,lastRun=0,entT=0;
  function run(){
    tm=0;lastRun=performance.now();
    const a=$('#app'),m=$('#modal');
    for(const r of [a,m]){if(!r)continue;iconize(r);skeletons(r);empties(r)}
    watchToast();
    for(const fn of hooks){try{fn()}catch(e){console.warn('sv700',e)}}
    clearTimeout(entT);entT=setTimeout(entranceFallback,340);
  }
  /* throttled: count-up numbers and other animations mutate the DOM every frame */
  const later=()=>{if(tm)return;const wait=Math.max(16,120-(performance.now()-lastRun));tm=setTimeout(()=>requestAnimationFrame(run),wait)};
  function boot(){
    // Apply structural decorations before the first paint, even for nested form updates.
    const m=$('#modal');
    if(m)new MutationObserver(records=>{
      if(!m.firstElementChild||!records.some(r=>[...r.addedNodes].some(n=>n.nodeType===1&&
        (n.matches('form,.overlay,label,input,select,textarea')||n.querySelector('form,label,input,select,textarea')))))return;
      floatLabels(m);dropzones(m);sheet();stepLines();
    }).observe(m,{childList:true,subtree:true});
    const opts={childList:true,subtree:true};
    for(const id of ['app','modal']){const el=document.getElementById(id);if(el)new MutationObserver(later).observe(el,opts)}
    try{startupMark();startupLogo()}catch{}
    later();
  }
  document.readyState==='loading'?document.addEventListener('DOMContentLoaded',boot):boot();
})();
