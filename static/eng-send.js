/* Engenharia V813: o que antes obrigava a sair do CRM. Mensagem pronta para técnico, fornecedor, projetista e transportadora, convite na agenda,
   rota, portais e previsão de chuva. Nada aqui envia sozinho: abre o serviço preenchido e a pessoa confere. */
self.EngSend=function(K){
  'use strict';
  const {S,C,app,btn,esc,uiIcon,modal,close,toast,copy,request,plural,kwp,num,dm,maps,companyName,svNorm,manager,WEEK=['dom','seg','ter','qua','qui','sex','sáb']}=K,$=s=>document.querySelector(s);
  const E=encodeURIComponent,cfg=()=>S.board.settings,crm=(route,id)=>location.origin+'/#/'+route+(id?'?obra='+E(id):''),day=d=>`${WEEK[new Date(d+'T12:00:00').getDay()]}, ${C.br(d)}`;
  const KIND={equipe:'Equipe',fornecedor:'Fornecedor',outro:'Outro'};
  const phoneOf=v=>{const t=String(v||'').replace(/\D/g,'').replace(/^0+/,'');return t.length===10||t.length===11?'55'+t:t};
  const fake=p=>/^55\d\d9?0{6,}$/.test(p);
  /* abre a conversa já escrita. Sem número, o próprio WhatsApp pergunta para quem */
  function whats(phone,text){if(fake(phone)){toast('Este é um contato de exemplo, com número que não existe. Com um número de verdade o WhatsApp abre aqui.',true);return false}window.open('https://wa.me/'+(phone||'')+'?text='+E(text),'_blank','noopener');return true}
  function mail(to,subject,text){const a=document.createElement('a');a.href='mailto:'+E(to||'').replace(/%40/g,'@')+'?subject='+E(subject)+'&body='+E(text.replace(/\n/g,'\r\n'));a.click()}
  const people=kind=>[...(cfg().contacts||[]).filter(c=>c.kind===kind),...(kind==='fornecedor'?S.board.suppliers||[]:[])].filter((c,i,a)=>a.findIndex(q=>svNorm(q.name)===svNorm(c.name))===i);
  async function remember(c){const s=cfg(),list=[...(s.contacts||[]).filter(q=>svNorm(q.name)!==svNorm(c.name)),c],r=await request('/api/eng-settings',{...s,contacts:list},'PUT');S.board.settings=r.settings}

  /* ---------- janela de mensagem ---------- */
  function compose(o){
    const list=people(o.kind),at=list.findIndex(c=>o.name&&svNorm(c.name)===svNorm(o.name)),pick=at>=0?at:o.name?'new':list.length?0:'new';
    modal(`<form id="eng-send" class="form eng-form"><div class="eng-field"><b>Para quem</b><div class="eng-chips">${list.map((c,i)=>`<label><input type="radio" name="to" value="${i}" ${pick===i?'checked':''}><span>${esc(c.name)}</span></label>`).join('')}<label><input type="radio" name="to" value="new" ${pick==='new'?'checked':''}><span>${list.length?'Outro contato':'Novo contato'}</span></label></div></div>
    <div class="eng-send-new" ${pick==='new'?'':'hidden'}><label>Nome<input name="name" maxlength="80" value="${esc(pick==='new'?o.name||'':'')}" autocomplete="off"></label><label>WhatsApp<input name="phone" type="tel" maxlength="20" placeholder="81 99999-0000" autocomplete="off"></label><label>E-mail<input name="email" type="email" maxlength="120" autocomplete="off"></label><p class="sub">${manager()?'O CRM guarda o contato para a próxima vez. ':''}Sem número, o WhatsApp abre e pergunta para quem mandar.</p></div>
    <label class="eng-field"><b>Mensagem</b><textarea name="text" rows="${Math.min(12,o.text.split('\n').length+1)}" maxlength="3000">${esc(o.text)}</textarea></label>
    ${o.event?`<div class="eng-send-cal"><b>Pôr na agenda</b>${btn('Google Agenda','cal-google',' ','outline','calendar')}${btn('iPhone ou Outlook','cal-file',' ','outline','calendar')}</div>`:''}
    <div class="eng-form-end"><button type="button" class="btn outline" data-eng="send-copy">Copiar</button><button type="submit" class="btn outline" value="mail">E-mail</button><button type="submit" class="btn primary" value="wa">${uiIcon('messages',17)}<span>Abrir no WhatsApp</span></button></div></form>`,o.title);
    S.event=o.event||null;const f=$('#eng-send'),N=f.elements;
    f.addEventListener('change',e=>{if(e.target.name==='to')f.querySelector('.eng-send-new').hidden=e.target.value!=='new'});
    f.addEventListener('submit',async e=>{e.preventDefault();e.stopPropagation();const v=f.querySelector('[name=to]:checked')?.value,novo=v==='new',c=novo?{name:N.name.value.trim(),kind:o.kind,phone:phoneOf(N.phone.value),email:N.email.value.trim()}:{...list[Number(v)]},how=e.submitter?.value||'wa';
      if(novo&&c.phone&&(c.phone.length<12||c.phone.length>15))return toast('Confira o WhatsApp: falta o DDD ou algum número.',true);
      if(how==='mail')mail(c.email,o.subject||o.title,N.text.value);else if(!whats(phoneOf(c.phone),N.text.value))return;
      close();
      try{if(novo&&manager()&&c.name&&(c.phone||c.email))await remember(c);if(o.after)await o.after(c)}catch(err){toast(err.message,true)}});
  }

  /* ---------- textos ---------- */
  const one=id=>S.board.obras.find(o=>o.id===id),place=o=>o.address||o.city||'',sign=()=>companyName()?'\n'+companyName():'';
  const lines=a=>a.filter(Boolean).join('\n').replace(/^ $/gm,''),qty=i=>`${num(Number(i.qty)||0,Number(i.qty)%1?1:0)} ${i.unit||'un'} ${i.name}`;
  const events={
    visita:o=>o.visit.date&&{title:'Visita técnica: '+o.name,date:o.visit.date,time:o.visit.time||'08:00',hours:1.5,place:place(o),notes:lines([o.phone&&'Cliente: +'+o.phone,crm('surveys',o.id)])},
    instalacao:o=>o.work.date&&{title:'Instalação: '+o.name,date:o.work.date,days:o.work.days||1,place:place(o),notes:lines([`${kwp(o.kwp)}${o.panels?', '+plural(o.panels,'módulo','módulos'):''}`,o.phone&&'Cliente: +'+o.phone,crm('installations',o.id)])},
    ordem:r=>r.scheduled&&{title:(r.type||'Serviço')+': '+r.name,date:r.scheduled.slice(0,10),time:r.scheduled.slice(11,16)||'08:00',hours:2,place:r.address||'',notes:lines([r.notes,crm('field')])}};
  const SEND={
    visita(id){const o=one(id),e=events.visita(o);if(!e)throw Error('Marque o dia da visita antes.');compose({title:'Avisar o técnico',kind:'equipe',name:o.visit.tech,event:e,subject:e.title,text:lines([`Visita técnica: ${o.name}`,`${day(e.date)} às ${e.time}`,place(o),place(o)&&'Rota: '+maps(place(o)),o.phone&&!fake(o.phone)&&'Cliente: +'+o.phone,' ','Medidas e fotos direto no CRM:',crm('field')])})},
    instalacao(id){const o=one(id),e=events.instalacao(o);if(!e)throw Error('Marque a data da instalação antes.');const kit=(o.goods.list||[]).slice(0,14);compose({title:'Avisar a equipe',kind:'equipe',name:o.work.team,event:e,subject:e.title,text:lines([`Instalação: ${o.name}`,`Começa ${day(e.date)}, ${plural(e.days,'dia','dias')}`,place(o),place(o)&&'Rota: '+maps(place(o)),o.phone&&!fake(o.phone)&&'Cliente: +'+o.phone,kit.length&&'\nMaterial:',...kit.map(i=>'- '+qty(i)),' ','Lista de serviço e fotos no CRM:',crm('field')])})},
    ordem(id){const r=S.orders.find(q=>q.id===id),e=events.ordem(r);compose({title:'Avisar o técnico',kind:'equipe',name:r.technician,event:e,subject:'Serviço: '+r.name,text:lines([`${r.type||'Serviço'}: ${r.name}`,e&&`${day(e.date)}${r.scheduled.slice(11,16)?' às '+e.time:''}`,r.address,r.address&&'Rota: '+maps(r.address),r.notes,' ','Abrir no CRM:',crm('field')])})},
    projeto(id){const x=K.X(),o=one(id);const data=[...document.querySelectorAll('.pj-data div')].map(d=>d.children[0].textContent+': '+d.children[1].textContent);compose({title:'Mandar para o projetista',kind:'equipe',name:o.project.owner,subject:'Projeto: '+o.name,text:lines([`Projeto: ${o.name}`,o.project.due&&'Entrega: '+day(o.project.due),' ',...data,' ',x.view.docs.some(d=>!d.ok)&&'Falta: '+x.view.docs.filter(d=>!d.ok).map(d=>d.name).join(', '),'Fotos da visita e envio dos arquivos:',crm('engineering',id)])})},
    cotar(){const l=S.shopping||[],to=K.V().buying().filter(o=>!S.pg.off[o.id]).map(o=>o.city).filter(Boolean);if(!l.length)throw Error('A lista está vazia.');compose({title:'Pedir preço',kind:'fornecedor',name:S.pg.buy.supplier,subject:'Cotação de material solar',text:lines(['Olá! Pode me passar preço e prazo destes itens?',' ',...l.map(i=>'- '+qty(i)),' ',to.length&&'Entrega em '+[...new Set(to)].join(' e ')+'.'])+sign(),after:async c=>{if(c.name&&!S.pg.buy.supplier){S.pg.buy.supplier=c.name;K.paint()}}})},
    pedido(id,list){const o=one(id);compose({title:'Mandar o pedido',kind:'fornecedor',name:o.goods.supplier,subject:'Pedido de material: '+o.name,text:lines(['Olá! Pode confirmar este pedido?',' ',...(list||o.goods.list.filter(i=>!i.have)).map(i=>'- '+qty(i)),' ',o.goods.eta&&'Preciso receber até '+C.br(o.goods.eta)+'.',place(o)&&'Entrega: '+place(o)])+sign()})},
    entrega(id){const o=one(id),g=o.goods;compose({title:'Cobrar a entrega',kind:'fornecedor',name:g.supplier,subject:'Entrega do pedido: '+o.name,text:lines([`Olá! Preciso de uma posição da entrega para ${o.city||o.name}.`,g.tracking&&'Rastreio: '+g.tracking,g.eta&&(g.eta<K.today()?'Estava prevista para ':'Previsão: ')+C.br(g.eta)+'.',g.issue&&'O que faltou: '+g.issue])+sign()})},
    cobrar(id){const o=one(id),g=o.grid,r=g.rounds.at(-1)||{},late=g.due&&g.due<K.today();compose({title:'Cobrar a concessionária',kind:'outro',name:g.utility||o.utility,subject:'Protocolo '+(g.protocol||''),text:lines([`Prezados, solicito a posição do pedido de conexão de ${o.name}.`,g.protocol&&'Protocolo: '+g.protocol,r.sentAt&&'Enviado em '+C.br(r.sentAt)+'.',late&&`O prazo de resposta venceu em ${C.br(g.due)}, há ${plural(C.diff(g.due,K.today()),'dia','dias')}.`,late&&'Peço a emissão do parecer ou a justificativa por escrito.'])+sign()})}
  };

  /* ---------- agenda ---------- */
  const pad=n=>String(n).padStart(2,'0'),stamp=(d,t,plus=0)=>{const x=new Date(`${d}T${t}:00`);x.setMinutes(x.getMinutes()+plus);return `${x.getFullYear()}${pad(x.getMonth()+1)}${pad(x.getDate())}T${pad(x.getHours())}${pad(x.getMinutes())}00`},flat=d=>d.replace(/-/g,'');
  function google(e){const when=e.days?`${flat(e.date)}/${flat(C.addDays(e.date,e.days))}`:`${stamp(e.date,e.time)}/${stamp(e.date,e.time,e.hours*60)}`;window.open('https://calendar.google.com/calendar/render?action=TEMPLATE&text='+E(e.title)+'&dates='+when+(e.days?'':'&ctz=America/Recife')+'&details='+E(e.notes)+'&location='+E(e.place),'_blank','noopener')}
  function file(e){const t=s=>String(s).replace(/\\/g,'\\\\').replace(/\n/g,'\\n').replace(/([,;])/g,'\\$1'),ics=['BEGIN:VCALENDAR','VERSION:2.0','PRODID:-//SolarViewer CRM//Engenharia//PT','BEGIN:VEVENT','UID:'+Date.now()+'@solarviewer','DTSTAMP:'+new Date().toISOString().replace(/[-:]|\.\d+/g,''),...(e.days?['DTSTART;VALUE=DATE:'+flat(e.date),'DTEND;VALUE=DATE:'+flat(C.addDays(e.date,e.days))]:['DTSTART:'+stamp(e.date,e.time),'DTEND:'+stamp(e.date,e.time,e.hours*60)]),'SUMMARY:'+t(e.title),'LOCATION:'+t(e.place),'DESCRIPTION:'+t(e.notes),'BEGIN:VALARM','TRIGGER:-PT2H','ACTION:DISPLAY','DESCRIPTION:'+t(e.title),'END:VALARM','END:VEVENT','END:VCALENDAR'].join('\r\n'),a=document.createElement('a');a.href=URL.createObjectURL(new Blob([ics],{type:'text/calendar'}));a.download='agenda.ics';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),4000);toast('Abra o arquivo baixado para salvar na agenda')}

  /* ---------- rastreio, rota e portais ---------- */
  const track=code=>{const s=String(code||'').trim();return /^https?:\/\/\S+$/i.test(s)?s:''};
  /* endereços aceitos pela documentação do Google Maps: destino e até 3 paradas no celular, 9 no computador */
  function route(stops){const max=matchMedia('(pointer:coarse)').matches?4:10,s=stops.slice(0,max);return {url:('https://www.google.com/maps/dir/?api=1&destination='+E(s.at(-1))+(s.length>1?'&waypoints='+E(s.slice(0,-1).join('|')):'')).replace(/%20/g,'+'),n:s.length}}
  const site=k=>(cfg().links||{})[k]||'';

  /* ---------- chuva ---------- */
  let geo=null,wait={};const LIMIT=4;
  const spot=async city=>{geo??=fetch('/static/municipios.json').then(r=>r.json());const [n,uf]=String(city).split(/\s+-\s+|\//),k=svNorm(n),all=await geo,st=(uf||'').trim().toUpperCase(),list=all[k]||Object.entries(all).filter(([q])=>q.startsWith(k+' ')).flatMap(([,v])=>v).filter(x=>x[0]===st).slice(0,1);if(!k||!list.length)return null;return list.find(x=>x[0]===st)||(list.length===1?list[0]:null)};
  /* previsão do instituto MET Norway, aberta para uso comercial com crédito. Guarda 3 horas para não repetir a consulta */
  function rain(city){const k=svNorm(city);return wait[k]??=(async()=>{
    try{const o=JSON.parse(localStorage.getItem('sv-eng-rain-'+k)||'null');if(o&&Date.now()-o.at<108e5)return o.days}catch{}
    const p=await spot(city);if(!p)return null;const r=await fetch(`https://api.met.no/weatherapi/locationforecast/2.0/compact?lat=${p[1]}&lon=${p[2]}`);if(!r.ok)return null;const days={};
    for(const t of (await r.json()).properties.timeseries){const d=new Date(t.time),h=d.getHours(),k=`${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())}`,n=t.data.next_1_hours||t.data.next_6_hours;if(!n)continue;const span=t.data.next_1_hours?1:6;days[k]??=0;if(h+span>7&&h<18)days[k]+=n.details?.precipitation_amount||0}
    try{localStorage.setItem('sv-eng-rain-'+k,JSON.stringify({at:Date.now(),days}))}catch{}
    return days})().catch(()=>null)}
  const spanRain=(city,from,to)=>city&&from?`<span class="eng-rain" data-rain="${esc(city)}" data-from="${from}" data-to="${to||from}"></span>`:'';
  async function weather(root=document){
    const list=[...root.querySelectorAll('.eng-rain:not([data-ok])')];let any=false;
    await Promise.all(list.map(async el=>{el.dataset.ok='1';const d=await rain(el.dataset.rain);if(!d||!el.isConnected)return;let bad=null,seen=0;for(let x=el.dataset.from,i=0;x<=el.dataset.to&&i<20;x=C.addDays(x,1),i++)if(d[x]!=null){seen++;if(d[x]>=LIMIT&&(!bad||d[x]>d[bad]))bad=x}if(!seen)return;any=true;el.classList.add(bad?'wet':'dry');el.innerHTML=uiIcon(bad?'eng-rain':'eng-sun',14)+(bad?`Chuva ${el.dataset.from===el.dataset.to?'prevista':WEEK[new Date(bad+'T12:00:00').getDay()]+' '+dm(bad)}: ${Math.round(d[bad])} mm`:'Sem chuva forte')}));
    const note=root.querySelector('.eng-rain-by');if(note&&any)note.hidden=false}
  const by='<p class="eng-rain-by" hidden>Previsão de chuva: <a href="https://www.met.no/en" target="_blank" rel="noopener">MET Norway</a>, para os próximos 9 dias.</p>';

  return {compose,whats,mail,SEND,events,google,file,track,route,site,spanRain,weather,by,phoneOf,fake,KIND,
    run:{'send-copy':()=>copy($('#eng-send [name=text]').value,'Mensagem copiada'),'cal-google':()=>google(S.event),'cal-file':()=>file(S.event),send:b=>SEND[b.dataset.kind](b.dataset.id)}};
};
