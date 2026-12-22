'use strict';
/* Página do cliente: mostra a etapa da obra e deixa confirmar datas, enviar o que falta e tirar dúvidas.
   O código do link vai só no cabeçalho dos pedidos, nunca no endereço enviado ao servidor. */
(function(){
  const token=location.hash.slice(1),$=s=>document.querySelector(s),app=$('#app');let data=null,busy=false,last='';
  const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const num=(n,d=2)=>new Intl.NumberFormat('pt-BR',{maximumFractionDigits:d}).format(Number(n)||0);
  const today=()=>new Intl.DateTimeFormat('en-CA',{timeZone:'America/Recife',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
  const long=d=>new Date(d+'T12:00:00').toLocaleDateString('pt-BR',{weekday:'long',day:'numeric',month:'long'}),short=d=>d?d.slice(8,10)+'/'+d.slice(5,7):'';
  const near=d=>{const n=Math.round((Date.parse(d+'T12:00:00Z')-Date.parse(today()+'T12:00:00Z'))/864e5);return n===0?'Hoje':n===1?'Amanhã':n>1&&n<31?'Em '+n+' dias':''};
  const svg=p=>`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${p}</svg>`;
  const I={check:svg('<path d="m5 12.5 4.5 4.5L19 7.5"/>'),chat:svg('<path d="M4 4h16v12H8l-4 4V4z"/>'),up:svg('<path d="M12 16V5M7 10l5-5 5 5M5 20h14"/>'),file:svg('<path d="M7 3h8l4 4v14H7z"/><path d="M15 3v5h4"/>'),star:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3.2l2.7 5.6 6.1.8-4.5 4.2 1.1 6.1L12 17l-5.4 2.9 1.1-6.100L3.2 9.600l6.1-.8z"/></svg>',sun:svg('<circle cx="12" cy="12" r="4"/><path d="M12 2.500v2M12 19.500v2M4.6 4.6 6 6M18 18l1.4 1.400M2.5 12h2M19.5 12h2M4.6 19.4 6 18M18 6l1.4-1.4"/>')};
  function toast(t,bad){const el=$('#toast');el.textContent=t;el.className='on'+(bad?' bad':'');clearTimeout(toast.t);toast.t=setTimeout(()=>el.className='',4200)}
  async function call(path='',o={}){const r=await fetch('/api/acompanhar'+path,{...o,cache:'no-store',headers:{'x-obra-token':token,...(typeof o.body==='string'?{'Content-Type':'application/json'}:{})}}),j=await r.json().catch(()=>({}));if(!r.ok)throw Object.assign(Error(typeof j.detail==='string'?j.detail:'Não foi possível abrir agora. Tente de novo em instantes.'),{status:r.status});return j}
  const send=(action,x={})=>call('/act',{method:'POST',body:JSON.stringify({action,data:x})});

  function appointment(kind,a){
    const name=kind==='visit'?'Visita técnica':'Instalação';
    return `<section class="card date"><div class="day"><small>${esc(new Date(a.date+'T12:00:00').toLocaleDateString('pt-BR',{month:'short'}).replace('.',''))}</small><b>${Number(a.date.slice(8))}</b></div><div><h2>${name}</h2><p>${esc(long(a.date))}${a.time?', às '+esc(a.time):''}${a.days>1?', '+a.days+' dias':''}${a.who?'<br>Com '+esc(a.who):''}</p></div>
      ${a.confirmed?`<p class="good">${I.check} Você confirmou</p>`:a.asked?'<p class="note">Recebemos seu pedido de outra data. Vamos responder por aqui.</p>':`<div class="acts"><button class="main" data-do="${kind}.confirm">Confirmar</button><button data-open="${kind}">Pedir outra data</button></div>`}
      <form hidden data-form="${kind}.other"><label>Qual dia e horário ficam melhor?<input name="text" required maxlength="200" autocomplete="off"></label><button class="main">Enviar pedido</button></form></section>`}
  const day=d=>new Date(d+'T12:00:00').toLocaleDateString('pt-BR',{day:'numeric',month:'long'}),mon=d=>new Date(d+'T12:00:00').toLocaleDateString('pt-BR',{month:'short'}).replace('.','');
  /* a obra inteira: o que foi feito, onde está e o que falta, cada etapa com a sua data */
  function timeline(d){
    const step=s=>{const when=s.date||s.plan,inside=s.parts.length?`<ul>${s.parts.map(p=>`<li class="${p.done?'ok':''}"><i>${p.done?I.check:''}</i><span>${esc(p.text)}</span>${p.date?`<small>${short(p.date)}</small>`:''}</li>`).join('')}</ul>`:'';
      const label=s.state==='feito'?(s.date?'Feito em '+short(s.date):'Feito'):s.set?'Marcado':when?'Previsão'+(s.state==='agora'&&near(when)?', '+near(when).toLowerCase():''):'';
      return `<li class="${s.state} ${s.set?'set':''}"><div class="dt">${when?`<b>${Number(when.slice(8))}</b><small>${esc(mon(when))}</small>`:s.state==='feito'?I.check:'<b>?</b>'}</div><details ${s.state==='agora'?'open':''} data-step="${s.id}"><summary><b>${esc(s.name)}</b><small>${esc(label)}</small></summary><p>${esc(s.about)}</p>${inside}</details></li>`};
    const part=(title,rows)=>rows.length?`<h3>${title}</h3><ol class="steps">${rows.map(step).join('')}</ol>`:'',by=k=>d.steps.filter(s=>s.state===k);
    return `<section class="card way"><h2>Sua obra do começo ao fim</h2>${part('Agora',by('agora'))}${part('O que falta',by('depois'))}${part('O que já foi feito',by('feito'))}<p class="tip">${d.finished?'Todas as etapas foram concluídas.':d.paused?'As datas voltam quando a obra for retomada.':'Toque em uma etapa para ver os detalhes. Se algo atrasar ou adiantar, as previsões mudam aqui sozinhas.'}</p></section>`}
  function render(){
    const kept=[...document.querySelectorAll('details[data-step]')].map(x=>[x.dataset.step,x.open]);
    const d=data,open=d.asks.filter(a=>!a.done);
    document.title=(d.finished?'Usina ligada':d.title)+' | '+d.company;
    if(/^#[0-9a-f]{6}$/i.test(d.color)&&d.color.toLowerCase()!=='#ffffff')document.documentElement.style.setProperty('--brand',d.color);
    app.innerHTML=`<header><div class="co">${/^[A-Za-z0-9+/=]+$/.test(d.logo||'')?`<img src="data:image/png;base64,${d.logo}" alt="${esc(d.company)}">`:`<b>${esc(d.company)}</b>`}</div><p>Olá, ${esc(d.name)}</p></header>
    <section class="hero ${d.finished?'end':''}"><div class="sun" style="--p:${d.percent}">${I.sun}</div><h1>${esc(d.title)}</h1><p>${esc(d.text)}</p>${d.when||d.finish?`<dl class="when">${d.when?`<div><dt>${d.set?'Marcado para':'Previsão desta etapa'}</dt><dd>${esc(d.set?long(d.when):day(d.when))}</dd><span>${near(d.when)}</span></div>`:''}${d.finish?`<div><dt>Usina ligada, previsão</dt><dd>${esc(day(d.finish))}</dd><span>${near(d.finish)}</span></div>`:''}</dl>`:''}<div class="bar" role="progressbar" aria-valuenow="${d.percent}" aria-valuemin="0" aria-valuemax="100" aria-label="Andamento da obra"><i style="width:${d.percent}%"></i></div><small class="pct">${d.finished?'Obra concluída':d.steps.filter(s=>s.state==='feito').length+' de 6 etapas prontas'}</small></section>
    ${open.length?`<section class="card need"><h2>${open.length===1?'Precisamos de você':'Precisamos de você em '+open.length+' itens'}</h2>${open.map(a=>`<div class="ask"><p>${esc(a.text)}</p>${a.kind==='arquivo'?`<label class="main up">${I.up}<span>Enviar foto ou PDF</span><input type="file" accept="image/*,application/pdf" data-ask="${esc(a.id)}"></label>`:`<button class="main" data-do="ask.done" data-id="${esc(a.id)}">Já resolvi</button>`}</div>`).join('')}</section>`:''}
    ${d.visit?appointment('visit',d.visit):''}${d.work?appointment('work',d.work):''}
    ${d.finished&&!d.rating?`<section class="card rate"><h2>Como foi a sua experiência?</h2><form data-form="rate"><div class="stars" role="radiogroup" aria-label="Nota de 1 a 5">${[5,4,3,2,1].map(n=>`<input type="radio" name="stars" id="s${n}" value="${n}" required><label for="s${n}" title="${n} de 5"><span>${n} de 5</span>${I.star}</label>`).join('')}</div><label>Quer contar mais? <small>opcional</small><textarea name="text" rows="2" maxlength="600"></textarea></label><button class="main">Enviar avaliação</button></form></section>`:d.rating?`<section class="card"><p class="good">${I.check} Obrigado pela sua avaliação</p></section>`:''}
    ${d.energy?`<section class="card kit"><h2>Sua usina gerando</h2><dl>${d.energy.total?`<div><dt>${d.energy.days===1?'No dia lido':'Em '+d.energy.days+' dias lidos'}</dt><dd>${num(d.energy.total,0)} kWh</dd></div>`:''}<div><dt>Última leitura${d.energy.lastDay?', '+short(d.energy.lastDay):''}</dt><dd>${num(d.energy.last,1)} kWh</dd></div></dl></section>`:''}
    ${timeline(d)}
    ${d.diary.length?`<section class="card"><h2>Fotos e novidades da obra</h2>${d.diary.map((e,i)=>`<article class="${i>2?'more':''}"><small>${esc(long(e.day))}</small>${e.text?`<p>${esc(e.text)}</p>`:''}${e.files.length?`<div class="pics">${e.files.map((f,n)=>`<button type="button" class="pic" data-pic="${esc(f)}" ${e.urls?.[n]?`data-url="${esc(e.urls[n])}"`:''} aria-label="Ampliar foto"></button>`).join('')}</div>`:''}</article>`).join('')}${d.diary.length>3?'<button data-more>Ver tudo</button>':''}</section>`:''}
    ${d.kwp?`<section class="card kit"><h2>Seu sistema</h2><dl><div><dt>Potência</dt><dd>${num(d.kwp)} kWp</dd></div>${d.panels?`<div><dt>Módulos</dt><dd>${esc(d.panels)}</dd></div>`:''}${d.inverter?`<div><dt>Inversor</dt><dd>${esc(d.inverter)}</dd></div>`:''}${d.contract?`<div><dt>Contrato${d.contract.number?' '+esc(d.contract.number):''}</dt><dd>${d.contract.signedAt?'Assinado em '+esc(d.contract.signedAt.split('-').reverse().join('/')):esc(d.contract.status)}</dd></div>`:''}</dl></section>`:''}
    ${d.files.length?`<section class="card"><h2>Documentos</h2>${d.files.map(f=>`<button type="button" class="doc" data-file="${esc(f.id)}" data-mime="${esc(f.mime)}" ${f.url?`data-url="${esc(f.url)}"`:''}>${I.file}<span>${esc(f.name)}</span></button>`).join('')}</section>`:''}
    <section class="card"><h2>${d.finished?'Precisa de algo na usina?':'Ficou com alguma dúvida?'}</h2>${d.questions.map(q=>`<div class="qa"><p>${esc(q.text)}</p>${q.answer?`<p class="ans">${esc(q.answer)}</p>`:'<small>Vamos responder em breve.</small>'}</div>`).join('')}<form data-form="question"><label class="sr" for="q">Sua dúvida</label><textarea id="q" name="text" rows="2" required maxlength="600" placeholder="Escreva aqui e a equipe responde"></textarea><div class="acts"><button class="main">Enviar dúvida</button>${d.phone.replace(/\D/g,'').length>=10?`<a class="btn" href="https://wa.me/${d.phone.replace(/\D/g,'').replace(/^(?=\d{10,11}$)/,'55')}" target="_blank" rel="noopener">${I.chat}<span>Falar no WhatsApp</span></a>`:''}</div></form></section>
    <footer>${esc(d.company)}</footer>`;
    for(const [k,o] of kept){const x=document.querySelector(`details[data-step="${k}"]`);if(x)x.open=o}
    pictures();
  }
  const cache=new Map();
  async function blob(id){if(cache.has(id))return cache.get(id);const r=await fetch('/api/acompanhar/files/'+encodeURIComponent(id),{headers:{'x-obra-token':token}});if(!r.ok)throw Error('Arquivo indisponível.');const u=URL.createObjectURL(await r.blob());cache.set(id,u);return u}
  const seen=new IntersectionObserver(list=>{for(const x of list)if(x.isIntersecting){seen.unobserve(x.target);const b=x.target;Promise.resolve(b.dataset.url||blob(b.dataset.pic)).then(u=>{b.dataset.src=u;b.style.backgroundImage=`url("${u.replace(/"/g,'%22')}")`}).catch(()=>{b.hidden=true})}},{rootMargin:'300px'});
  const pictures=()=>document.querySelectorAll('.pic').forEach(b=>seen.observe(b));
  function show(next,force){const s=JSON.stringify(next);data=next;if(!force&&s===last)return;last=s;render()}
  async function refresh(first){
    if(busy||document.querySelector('form:not([hidden]) :is(input,textarea):focus'))return;
    try{show(await call())}catch(e){if(first||e.status===401){clearInterval(timer);app.innerHTML=`<section class="card off"><h1>${e.status===401?'Link indisponível':'Sem conexão'}</h1><p>${esc(e.message)}</p>${e.status===401?'':'<button class="main" data-retry>Tentar de novo</button>'}</section>`}}}
  async function run(el,fn,ok){if(busy)return;busy=true;el.disabled=true;el.classList.add('wait');try{show(await fn(),true);toast(ok)}catch(e){toast(e.message,true)}finally{busy=false;el.disabled=false;el.classList.remove('wait')}}
  async function shrink(f){if(!f.type.startsWith('image/'))return f;try{const i=await createImageBitmap(f,{imageOrientation:'from-image'}),k=Math.min(1,1600/Math.max(i.width,i.height)),c=document.createElement('canvas');c.width=Math.round(i.width*k);c.height=Math.round(i.height*k);const g=c.getContext('2d');g.fillStyle='#fff';g.fillRect(0,0,c.width,c.height);g.drawImage(i,0,0,c.width,c.height);const b=await new Promise(r=>c.toBlob(r,'image/jpeg',.8));return new File([b],f.name.replace(/\.\w+$/,'')+'.jpg',{type:'image/jpeg'})}catch{return f}}
  const OK={'visit.confirm':'Visita confirmada','work.confirm':'Instalação confirmada','ask.done':'Obrigado, avisamos a equipe','visit.other':'Pedido enviado','work.other':'Pedido enviado',question:'Dúvida enviada',rate:'Obrigado pela avaliação'};
  document.addEventListener('click',async e=>{const t=e.target.closest('button,a');if(!t)return;
    if(t.dataset.do)return run(t,()=>send(t.dataset.do,{id:t.dataset.id}),OK[t.dataset.do]);
    if(t.dataset.open){const f=document.querySelector(`[data-form="${t.dataset.open}.other"]`);f.hidden=!f.hidden;if(!f.hidden)f.querySelector('input').focus();return}
    if(t.hasAttribute('data-more')){document.querySelectorAll('article.more').forEach(a=>a.classList.remove('more'));t.remove();pictures();return}
    if(t.hasAttribute('data-retry'))return refresh(true);
    if(t.hasAttribute('data-close'))return $('#view').close();
    if(t.dataset.pic&&t.dataset.src){$('#view img').src=t.dataset.src;$('#view').showModal();return}
    if(t.dataset.file){const w=t.dataset.mime==='application/pdf'?window.open('','_blank'):null;try{const u=t.dataset.url||await blob(t.dataset.file);if(w)w.location=u;else{$('#view img').src=u;$('#view').showModal()}}catch(err){w?.close();toast(err.message,true)}}});
  $('#view').addEventListener('click',e=>{if(e.target===$('#view'))$('#view').close()});
  document.addEventListener('submit',e=>{const f=e.target.closest('[data-form]');if(!f)return;e.preventDefault();const x=Object.fromEntries(new FormData(f));if(x.stars)x.stars=Number(x.stars);f.contains(document.activeElement)&&document.activeElement.blur();run(f.querySelector('button.main'),()=>send(f.dataset.form,x),OK[f.dataset.form])});
  document.addEventListener('change',e=>{const i=e.target;if(!i.dataset.ask||!i.files[0])return;const file=i.files[0];run(i.closest('label'),async()=>{const f=new FormData();f.append('ask',i.dataset.ask);const s=await shrink(file);f.append('file',s,s.name);return call('/files',{method:'POST',body:f})},'Arquivo enviado, obrigado')});
  const timer=setInterval(()=>{if(!document.hidden)refresh()},45000);
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh()});addEventListener('hashchange',()=>location.reload());
  if(!token){app.innerHTML='<section class="card off"><h1>Link incompleto</h1><p>Abra o link inteiro que a empresa enviou para você.</p></section>';clearInterval(timer)}else refresh(true);
})();
