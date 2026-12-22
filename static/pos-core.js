/* Produtividade e pós-venda V820: as regras. Só conta e texto, sem tela e sem rede.
   O servidor (pos_core.py) repete a parte da saúde da usina; tests/test_pos_core.py confere se os dois dão o mesmo resultado. */
(function(root){
  'use strict';
  const DAY=864e5,ts=d=>Date.parse(String(d).slice(0,10)+'T12:00:00Z'),iso=t=>new Date(t).toISOString().slice(0,10);
  const diff=(a,b)=>Math.round((ts(b)-ts(a))/DAY),addDays=(d,n)=>iso(ts(d)+n*DAY),br=d=>d?d.slice(8,10)+'/'+d.slice(5,7):'';
  const addMonths=(d,n)=>{const y=Number(d.slice(0,4)),m=Number(d.slice(5,7))-1+n,day=Number(d.slice(8,10)),Y=y+Math.floor(m/12),M=((m%12)+12)%12,last=new Date(Date.UTC(Y,M+1,0)).getUTCDate();return `${Y}-${String(M+1).padStart(2,'0')}-${String(Math.min(day,last)).padStart(2,'0')}`};
  const norm=s=>String(s??'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().trim();
  const wday=d=>new Date(ts(d)).getUTCDay(),mean=a=>a.length?a.reduce((x,y)=>x+y,0)/a.length:0;
  const plural=(n,a,b)=>n+' '+(n===1?a:b),N=(v,d=0)=>Number(v||0).toLocaleString('pt-BR',{minimumFractionDigits:d,maximumFractionDigits:d});
  const money=v=>Number(v||0).toLocaleString('pt-BR',{style:'currency',currency:'BRL',maximumFractionDigits:0});
  /* 'Seu Antônio' continua Seu Antônio; empresa não é chamada pelo primeiro nome */
  const first=n=>{const w=String(n||'').replace(/\(.*?\)/g,'').trim().split(/\s+/);return /^(seu|dona|sr|sra|dr|dra|padre|pastor|pastora)\.?$/i.test(w[0])?w.slice(0,2).join(' '):/^(padaria|cl[íi]nica|mercad\w*|supermercado|loja|escola|col[ée]gio|casa|igreja|posto|restaurante|farm[áa]cia|academia|hotel|pousada|condom[íi]nio|s[íi]tio|fazenda|oficina|bar|grupo|empresa|usina|sal[ãa]o|pizzaria|hospital|laborat[óo]rio|associa\S*|residencial|f[áa]brica|ind[úu]stria)$/i.test(w[0])?'':w[0]||''};
  const hello=n=>{const f=first(n);return f?`Oi, ${f}!`:'Oi!'};
  const settings=s=>({low:70,clean:6,check:12,quote:3,lead:1,tariff:.95,careOwner:'',...(s||{}),off:{...(s?.off||{})}});

  /* ---------- quanto a usina devia gerar ----------
     Sol médio por região (kWh/m2 por dia) e o jeito do ano. É estimativa: com o servidor ligado, o sol da cidade vem da NASA (plant.sun). */
  const SUN={N:4.9,NE:5.5,CO:5.4,SE:5.1,S:4.6},UFS={N:'AC AP AM PA RO RR TO',NE:'AL BA CE MA PB PE PI RN SE',CO:'DF GO MT MS',SE:'ES MG RJ SP',S:'PR RS SC'};
  const YEAR={N:[.95,.95,.96,.95,.97,1,1.05,1.12,1.1,1.04,.98,.93],NE:[1.06,1.05,1.03,.95,.86,.81,.84,.95,1.05,1.12,1.15,1.13],CO:[1.03,1.03,1,.97,.92,.89,.94,1.05,1.03,1.06,1.05,1.03],SE:[1.15,1.17,1.04,.94,.81,.75,.8,.95,.98,1.08,1.15,1.18],S:[1.32,1.24,1.08,.89,.71,.6,.65,.8,.9,1.11,1.32,1.38]};
  const PR=.78,region=uf=>Object.keys(UFS).find(r=>UFS[r].split(' ').includes(String(uf||'').toUpperCase()))||'NE';
  const sunOf=(p,m)=>Array.isArray(p.sun)&&p.sun[m]>0?p.sun[m]:SUN[region(p.uf)]*YEAR[region(p.uf)][m];
  function expected(p,d){const m=Number(d.slice(5,7))-1;if(Number(p.targetKwh)>0){const all=Array.from({length:12},(_,i)=>sunOf(p,i));return Number(p.targetKwh)/30.4*(sunOf(p,m)/mean(all))}return Number(p.kwp||0)*sunOf(p,m)*PR}

  /* ---------- saúde da usina ---------- */
  const HEALTH={
    stop:{name:'Parada',tone:'red',rank:0},low:{name:'Geração baixa',tone:'amber',rank:1},mute:{name:'Sem sinal',tone:'amber',rank:2},
    dirty:{name:'Perdendo rendimento',tone:'amber',rank:3},none:{name:'Sem leitura',tone:'gray',rank:4},ok:{name:'Gerando bem',tone:'green',rank:5}};
  /* days: [[dia, kWh, origem]], do mais antigo ao mais novo. near: quanto as usinas da mesma cidade renderam no dia, para não culpar a usina por tempo fechado */
  function health(p,today,cfg,near){
    cfg=settings(cfg);const rows=(p.days||[]).filter(r=>r[0]<today).map(r=>{const e=expected(p,r[0]);return {d:r[0],k:r[1],e,r:e>0?r[1]/e:0}});
    const month=rows.filter(r=>r.d>=addDays(today,-30)),out={id:'none',since:'',ratio:month.length?mean(month.map(r=>r.r)):null,lost:0,last:rows.at(-1)?.d||''};
    if(!rows.length)return out;
    const auto=!!p.portal,gap=diff(out.last,today)-1,sky=d=>near?.[d]>0&&near[d]<.7,streak=test=>{let i=rows.length;while(i>0&&test(rows[i-1]))i--;return rows.slice(i)},sum=a=>a.reduce((s,r)=>s+Math.max(0,r.e-r.k),0);
    if(gap>=(auto?2:35)||(auto&&p.online===false&&gap>=1)){return {...out,id:'mute',since:addDays(out.last,1)}}
    const dead=streak(r=>r.r<.05);if(dead.length)return {...out,id:'stop',since:dead[0].d,lost:sum(dead)};
    const weak=streak(r=>r.r<cfg.low/100||sky(r.d)),real=weak.filter(r=>!sky(r.d));if(real.length>=3)return {...out,id:'low',since:real[0].d,lost:sum(real)};
    const fair=rows.filter(r=>!sky(r.d));if(fair.length>=40){const a=mean(fair.slice(-10).map(r=>r.r)),b=mean(fair.slice(-50,-20).map(r=>r.r));if(b>0&&a<.9&&a/b<.88)return {...out,id:'dirty',since:fair.at(-10).d,drop:1-a/b,lost:fair.slice(-10).reduce((s,r)=>s+Math.max(0,r.e*b-r.k),0)}}
    return {...out,id:'ok'}}
  function neighbors(plants,today){const by={};for(const p of plants)for(const r of (p.days||[]).slice(-30)){const e=expected(p,r[0]);if(e>0&&r[0]<today)((by[norm(p.city)]??={})[r[0]]??=[]).push([p.id,r[1]/e])}
    return p=>{const out={},c=by[norm(p.city)]||{};if(!norm(p.city))return out;for(const d in c){const v=c[d].filter(x=>x[0]!==p.id).map(x=>x[1]).sort((a,b)=>a-b);if(v.length>=2)out[d]=v[v.length>>1]}return out}}

  /* o que fazer em cada situação, do mais simples ao que precisa de visita */
  const GUIDE={
    stop:{why:'O portal ou a leitura mostra geração zero em dia de sol.',steps:['Confirmar com o cliente se a casa está com energia','Pedir foto da tela ou da luz do inversor','Ver se o disjuntor do inversor no quadro está ligado','Religar o inversor na ordem do manual do fabricante'],msg:(n,p,h,co)=>`${hello(n)} Aqui é da ${co}. Acompanhamos sua usina e ela está sem gerar desde ${br(h.since)}. Pode ver se o disjuntor do inversor está ligado e me mandar uma foto da tela dele? Se não voltar, a gente vai até aí.`},
    low:{why:'Gera, mas bem abaixo do que o sol da região permite, e as usinas vizinhas não caíram junto.',steps:['Pedir foto do telhado: sujeira, folha ou sombra nova','Conferir no aplicativo do inversor se todas as entradas geram','Ver se apareceu código de erro no inversor'],msg:(n,p,h,co)=>`${hello(n)} Aqui é da ${co}. Sua usina está gerando menos que o normal desde ${br(h.since)}. Pode me mandar uma foto do telhado, mesmo que do chão? Quero ver se tem sujeira ou alguma sombra nova.`},
    mute:{why:'A usina pode estar gerando normalmente. O que parou foi o envio dos dados.',steps:['Perguntar se trocou o roteador ou a senha do Wi-Fi','Ver a luz do módulo Wi-Fi do inversor','Reconectar pelo aplicativo do fabricante','Enquanto isso, digitar a geração que aparece na tela do inversor'],msg:(n,p,h,co)=>`${hello(n)} Aqui é da ${co}. Sua usina parou de mandar os dados para a internet desde ${br(h.since)}. Você trocou o roteador ou a senha do Wi-Fi? Me avisa que eu te ajudo a reconectar, leva poucos minutos.`},
    dirty:{why:'Queda lenta e contínua, sem parar. Quase sempre é sujeira nos módulos.',steps:['Pedir foto do telhado','Ver quando foi a última limpeza','Marcar a limpeza'],msg:(n,p,h,co)=>`${hello(n)} Aqui é da ${co}. Sua usina vem perdendo rendimento, cerca de ${Math.round((h.drop||.12)*100)}% nas últimas semanas. Costuma ser sujeira nos módulos. Quer que eu marque uma limpeza?`}};

  /* ---------- manutenção ---------- */
  const CARE={Limpeza:'clean',Revisão:'check'},ENDED=['Concluída','Cancelada'];
  const kindOf=m=>m.type==='Limpeza'?'Limpeza':['Preventiva','Vistoria','Revisão'].includes(m.type)?'Revisão':'';
  function plan(p,recs,cfg){cfg=settings(cfg);return Object.entries(CARE).filter(([,k])=>Number(cfg[k])>0).map(([type,k])=>{
    const mine=recs.filter(m=>m.plantId===p.id&&kindOf(m)===type&&m.status!=='Cancelada'),done=mine.filter(m=>m.status==='Concluída').map(m=>(m.doneAt||m.due||m.updated||'').slice(0,10)).filter(Boolean).sort(),open=mine.find(m=>m.status!=='Concluída'),base=done.at(-1)||p.installedAt||'';
    return {type,months:Number(cfg[k]),last:done.at(-1)||'',done,open,next:open?.due?open.due.slice(0,10):base?addMonths(base,Number(cfg[k])):''}})}
  /* os casos abertos: o que o monitoramento viu, o que o cliente pediu e o que venceu */
  function cases(data,today){
    const cfg=settings(data.settings),near=neighbors(data.plants,today),out=[],recs=data.care||[];
    for(const p of data.plants){
      const h=health(p,today,cfg,near(p)),open=recs.filter(m=>m.plantId===p.id&&!ENDED.includes(m.status));
      /* acabou de ser resolvido: espera a próxima leitura antes de acusar de novo */
      const fresh=recs.some(m=>m.plantId===p.id&&m.origin==='monitor'&&m.status==='Concluída'&&m.doneAt>=h.last&&diff(m.doneAt,today)<=2);
      if(GUIDE[h.id]&&!fresh&&!open.some(m=>m.origin==='monitor'||(h.id==='dirty'&&kindOf(m)==='Limpeza')))out.push({id:'m-'+p.id,origin:'monitor',plant:p,h,type:h.id==='dirty'?'Limpeza':'Corretiva',title:HEALTH[h.id].name,since:h.since,rank:h.id==='stop'?0:h.id==='low'?1:2});
      for(const x of plan(p,recs,cfg))if(!x.open&&x.next&&x.next<=addDays(today,15)&&!(x.type==='Limpeza'&&h.id==='dirty'))out.push({id:'p-'+p.id+'-'+x.type,origin:'plano',plant:p,h,type:x.type,title:x.type==='Limpeza'?'Limpeza dos módulos':'Revisão da usina',due:x.next,last:x.last,rank:x.next<today?3:5});
    }
    for(const m of recs)if(!ENDED.includes(m.status)){const p=data.plants.find(x=>x.id===m.plantId)||null,order=(data.orders||[]).find(o=>o.id===m.orderId)||null,h=p?health(p,today,cfg,near(p)):null;
      out.push({id:m.id,rec:m,origin:m.origin||'cliente',plant:p,h,type:m.type||'Corretiva',title:m.origin==='monitor'?(HEALTH[m.found]?.name||m.type):m.origin==='plano'?(m.type==='Limpeza'?'Limpeza dos módulos':'Revisão da usina'):m.name,due:(order?.scheduled||m.due||'').slice(0,10),time:(order?.scheduled||'').slice(11,16),who:order?.technician||m.owner||'',order,since:(m.created||'').slice(0,10),back:m.origin==='monitor'&&h?.id==='ok',rank:order||m.due?6:m.origin==='monitor'?1:2})}
    for(const q of data.questions||[])out.push({id:'q-'+q.id,origin:'cliente',question:q,plant:data.plants.find(x=>x.id===q.plantId)||null,type:'Corretiva',title:q.text,since:q.at,name:q.name,rank:2});
    return out.sort((a,b)=>a.rank-b.rank||String(a.since||a.due||'').localeCompare(String(b.since||b.due||'')))}

  /* ---------- tarefas que nascem sozinhas ---------- */
  const SOURCES={
    lead:['Retorno combinado','Quando chega o dia do próximo contato de um cliente'],novo:['Cliente novo esperando','Lead que entrou e ninguém chamou ainda'],proposta:['Proposta sem resposta','Proposta enviada e parada'],agenda:['Compromisso do dia','Reunião ou visita marcada na agenda'],
    obra:['Próximo passo da obra','Etapa da engenharia com prazo chegando ou vencido'],ordem:['Ordem de serviço','Serviço marcado para o técnico'],usina:['Usina com problema','Parada, sem sinal ou gerando pouco'],cuidado:['Limpeza e revisão','Manutenção que venceu ou vence na semana'],receber:['Parcela vencida','Conta a receber que passou do dia'],doc:['Documento pendente','Aviso da documentação do administrativo'],resumo:['Resumo do mês','No começo do mês, a geração de cada usina pronta para mandar ao cliente']};
  const ONLY={usina:['owner','admin','manager'],cuidado:['owner','admin','manager'],receber:['owner','admin'],obra:['owner','admin','manager'],resumo:['owner','admin','manager']};
  /* quanto a usina gerou no mês (AAAA-MM), com quantos dias lidos */
  function monthOf(p,m){const rows=(p.days||[]).filter(r=>r[0].startsWith(m)),kwh=rows.reduce((a,r)=>a+r[1],0),goal=rows.reduce((a,r)=>a+expected(p,r[0]),0);return {m,days:rows.length,kwh,goal,pct:goal?kwh/goal:0}}
  /* clientes com o mês inteiro lido e resumo ainda não mandado */
  function recaps(plants,marks,today){const m=addMonths(today.slice(0,8)+'01',-1).slice(0,7);return plants.map(p=>({p,...monthOf(p,m),key:`resumo:${p.id}:${m}`})).filter(x=>x.days>=20).map(x=>({...x,sent:!!marks?.[x.key]?.done}))}
  function autoTasks(x,today){
    const cfg=settings(x.settings),co=x.company||'nossa equipe',out=[],add=t=>{if(!cfg.off[t.kind])out.push({auto:true,...t})},day=d=>(d||'').slice(0,10),hi=n=>`${hello(n)} Aqui é da ${co}. `;
    for(const l of x.leads||[]){const at=day(l.next_contact);
      if(at)add({key:`lead:${l.id}:${at}`,kind:'lead',title:'Falar com '+l.name,why:l.stage&&l.stage!=='Novo lead'?'Retorno combinado, cliente em '+l.stage.toLowerCase():'Você marcou este retorno',due:at,who:l.owner,phone:l.phone,lead:l.id,href:'#/pipeline',msg:hi(l.name)+'Fiquei de te chamar hoje sobre a energia solar. Podemos conversar agora?'});
      else if(!l.lastContactAt&&diff(day(l.created),today)>=cfg.lead)add({key:`novo:${l.id}`,kind:'novo',title:'Chamar '+l.name,why:`Chegou ${ago(day(l.created),today)}${l.source?' por '+l.source:''} e ainda não foi atendido`,due:addDays(day(l.created),cfg.lead),who:l.owner,phone:l.phone,lead:l.id,href:'#/leads',msg:hi(l.name)+'Vi que você pediu informação sobre energia solar. Me manda uma foto da sua conta de luz que eu já calculo quanto dá para economizar.'})}
    for(const q of x.quotes||[]){const at=day(q.at),n=diff(at,today);if(n>=cfg.quote)add({key:`proposta:${q.id}`,kind:'proposta',title:'Cobrar resposta de '+q.name,why:`Proposta de ${money(q.price)} enviada ${ago(at,today)}${q.views?', aberta '+plural(q.views,'vez','vezes'):q.views===0?', ainda não aberta':''}`,due:addDays(at,cfg.quote),who:q.owner,phone:q.phone,lead:q.leadId,href:'#/proposals',msg:hi(q.name)+(q.views===0?'Conseguiu ver a proposta de energia solar que te mandei? Se quiser, te explico em 5 minutos.':'O que achou da proposta de energia solar? Ficou alguma dúvida que eu possa resolver?')})}
    for(const a of x.meets||[]){if(day(a.date)<today)continue;add({key:`agenda:${a.id}:${a.date}`,kind:'agenda',title:a.name,why:'Está na agenda'+(a.location?', em '+a.location:''),due:day(a.date),time:a.time||'',who:a.assignedTo,phone:a.phone,lead:a.leadId,href:'#/calendar',place:a.location,msg:hi(a.client||a.name)+`Confirmando nosso compromisso ${day(a.date)===today?'de hoje':'do dia '+br(a.date)}${a.time?' às '+a.time:''}. Está de pé?`})}
    for(const o of x.obras||[]){const t=o.view?.next;if(!t||t.wait||!t.due||o.view.hold)continue;add({key:`obra:${o.id}:${t.act}:${t.due}`,kind:'obra',title:t.text,why:'Obra de '+o.name,due:t.due,who:t.who||'',href:`#/${o.route||'surveys'}?obra=${encodeURIComponent(o.id)}`})}
    for(const w of x.orders||[])if(day(w.scheduled)&&!ENDED.includes(w.status))add({key:`ordem:${w.id}:${w.scheduled}`,kind:'ordem',title:(w.type||'Serviço')+': '+w.name,why:w.address||'Ordem de serviço marcada',due:day(w.scheduled),time:w.scheduled.slice(11,16),who:w.technician,href:'#/'+(x.role==='technician'?'field':'workorders'),place:w.address});
    for(const c of x.cases||[]){if(c.order||c.rec?.due)continue;const p=c.plant||{},name=p.client||p.name||c.name||'cliente';
      if(c.origin==='monitor')add({key:`usina:${p.id}:${c.h.id}:${c.h.since}`,kind:'usina',title:`${c.title}: ${name}`,why:`Desde ${br(c.since)}${c.h.lost>1?', já deixou de gerar cerca de '+N(c.h.lost)+' kWh':''}`,due:today,pri:c.rank/100,who:cfg.careOwner,phone:p.phone,href:'#/maintenance?caso='+encodeURIComponent(c.id),msg:GUIDE[c.h.id].msg(name,p,c.h,co)});
      else add({key:`cuidado:${c.id}:${c.due||c.since}`,kind:'cuidado',title:c.origin==='plano'?`Marcar ${c.type.toLowerCase()} de ${name}`:`Atender ${name}`,why:c.origin==='plano'?(c.last?'Última foi em '+br(c.last)+'/'+c.last.slice(2,4):'Primeira desde a instalação'):c.title,due:c.due||c.since||today,who:cfg.careOwner,phone:p.phone||c.question?.phone,href:'#/maintenance?caso='+encodeURIComponent(c.id),msg:c.origin==='plano'?hi(name)+`Está na hora da ${c.type.toLowerCase()} da sua usina. Qual dia fica bom para você?`:hi(name)+'Recebi seu pedido e já estou vendo. Pode me contar um pouco mais?'})}
    /* um aviso por cliente, mesmo com várias parcelas vencidas */
    const debt={};for(const r of x.owed||[])if(diff(day(r.due),today)>0)(debt[norm(r.client||r.name)+'|'+(r.phone||'')]??=[]).push(r);
    for(const list of Object.values(debt)){list.sort((a,b)=>day(a.due).localeCompare(day(b.due)));const r=list[0],sum=list.reduce((n,q)=>n+Number(q.amount||0),0),cash=sum.toLocaleString('pt-BR',{style:'currency',currency:'BRL'}),old=day(r.due),who=r.client||r.name;
      add({key:`receber:${r.id}:${r.due}`,kind:'receber',title:'Cobrar '+who,why:list.length>1?`${plural(list.length,'parcela vencida','parcelas vencidas')}, somando ${cash}. A mais antiga é de ${br(old)}`:`${cash} vencido ${ago(old,today)}${r.client?', '+r.name:''}`,due:old,phone:r.phone,href:'#/transactions',msg:hi(who)+(list.length>1?`Passando para lembrar de ${list.length} parcelas em aberto, que somam ${cash}. A mais antiga venceu em ${br(old)}.`:`Passando para lembrar da parcela de ${cash}, que venceu em ${br(old)}.`)+' Se já pagou, me manda o comprovante, por favor.'})}
    if(Number(today.slice(8,10))<=10){const all=recaps(x.plants||[],x.marks,today),wait=all.filter(q=>!q.sent);if(wait.length)add({key:'resumo:todos:'+today.slice(0,7),kind:'resumo',title:`Mandar o resumo de ${MES[Number(wait[0].m.slice(5,7))-1]} para ${plural(wait.length,'cliente','clientes')}`,why:'Geração do mês pronta para enviar, uma mensagem por cliente',due:today.slice(0,8)+'05',who:cfg.careOwner,href:'#/plants?resumo=1'})}
    for(const n of x.docs||[])add({key:`doc:${n.id}:${n.message}`,kind:'doc',title:n.name,why:n.message,due:today,href:'#/'+(n.route||'adminops')});
    return out.filter(t=>!ONLY[t.kind]||ONLY[t.kind].includes(x.role))}
  const ago=(d,today)=>{const n=diff(d,today);return n<=0?'hoje':n===1?'ontem':'há '+n+' dias'};
  const isDone=t=>t.done===true||['true','1','sim'].includes(norm(t.done))||/^(concluid|finalizad)/.test(norm(t.status)),isOff=t=>/^cancelad/.test(norm(t.status));
  /* junta as tarefas escritas à mão com as automáticas e tira o que foi feito ou adiado */
  function agenda(x,today){
    const marks=x.marks||{},hand=(x.tasks||[]).filter(t=>!isOff(t)&&!isDone(t)).map(t=>({key:'t:'+t.id,id:t.id,kind:'mao',title:t.title,why:t.description||'',due:(t.due||'').slice(0,10),time:t.time||'',who:t.assignedTo||'',lead:t.leadId||'',phone:t.phone||'',client:t.client||'',top:['Alta','Urgente'].includes(t.priority)}));
    const auto=autoTasks(x,today).filter(t=>{const m=marks[t.key];return !m||(!m.done&&!(m.until>today))}).map(t=>{const m=marks[t.key];return m?{...t,due:m.until&&m.until>t.due?m.until:t.due,who:m.who??t.who}:t});
    const all=[...hand,...auto].map(t=>({...t,lane:!t.due?'livre':t.due<today?'tarde':t.due===today?'hoje':t.due===addDays(today,1)?'amanha':'depois'}));
    const w={usina:0,agenda:1,ordem:1,lead:2,proposta:3,receber:3,novo:2,obra:4,cuidado:5,doc:5,resumo:6,mao:2},score=t=>(t.top?-4:0)+(t.lane==='tarde'?0:t.lane==='hoje'?1:t.lane==='livre'?30:20)+(t.time?-.5:0)+w[t.kind]/10+(t.pri||0);
    return all.sort((a,b)=>score(a)-score(b)||(a.due||'9').localeCompare(b.due||'9')||(a.time||'99').localeCompare(b.time||'99'))}
  function doneToday(x,today){return [...(x.tasks||[]).filter(t=>isDone(t)&&String(t.doneAt||t.updated||'').slice(0,10)===today).map(t=>({title:t.title,who:t.assignedTo||''})),...Object.values(x.marks||{}).filter(m=>m.done===today).map(m=>({title:m.title||'Tarefa',who:m.by||''}))]}

  /* escreve do jeito que fala: "ligar para Ana amanhã 10h" */
  function quick(text,today,clients=[]){
    let s=' '+String(text).replace(/\s+/g,' ')+' ',due='',time='',top=false;const cut=(re,f)=>{const m=s.match(re);if(m&&f(m)!==false){s=s.replace(m[0],' ');return true}return false};
    cut(/[ ,](?:às |as |a partir das )?([01]?\d|2[0-3])(?:h([0-5]\d)?|:([0-5]\d))(?: ?h(?:oras)?)?(?=[ ,.])/i,m=>{time=m[1].padStart(2,'0')+':'+(m[2]||m[3]||'00')});
    const W=['domingo','segunda','terca','quarta','quinta','sexta','sabado'];
    cut(/ (?:para |pra )?depois de amanh[ãa](?=[ ,.])/i,()=>{due=addDays(today,2)})||cut(/ (?:para |pra )?amanh[ãa](?=[ ,.])/i,()=>{due=addDays(today,1)})||cut(/ (?:para |pra )?hoje(?=[ ,.])/i,()=>{due=today})||cut(/ (?:em|daqui a) (\d{1,2}) dias?(?=[ ,.])/i,m=>{due=addDays(today,Number(m[1]))})||cut(/ (?:para |pra |na )?(?:semana que vem|pr[óo]xima semana)(?=[ ,.])/i,()=>{due=addDays(today,(8-wday(today))%7||7)})||
    cut(/ (?:no |na |dia |para |pra |até |ate )*(\d{1,2})\/(\d{1,2})(?:\/(\d{2,4}))?(?=[ ,.])/i,m=>{const y=m[3]?(m[3].length===2?'20'+m[3]:m[3]):today.slice(0,4),d=`${y}-${m[2].padStart(2,'0')}-${m[1].padStart(2,'0')}`;if(!(Number(m[2])>=1&&Number(m[2])<=12&&Number(m[1])>=1&&Number(m[1])<=31)||iso(ts(d))!==d)return false;due=!m[3]&&d<today?String(Number(y)+1)+d.slice(4):d})||
    cut(/ (?:na |no |para |pra |até |ate )?(?:pr[óo]xim[ao] )?(domingo|segunda|ter[çc]a|quarta|quinta|sexta|s[áa]bado)(?:-feira| feira)?(?=[ ,.])/i,m=>{const n=(W.indexOf(norm(m[1]))-wday(today)+7)%7||7;due=addDays(today,n)});
    cut(/ ?(?:!+|\burgente\b)(?=[ ,.])/i,()=>{top=true});if(time&&!due)due=today;
    const title=s.replace(/\s+([,.])/g,'$1').replace(/[ ,]+$/,'').replace(/^[ ,]+/,'').replace(/\s+/g,' ').trim(),t=' '+norm(title)+' ';
    const hit=clients.map(c=>({c,n:norm(c.name).replace(/\(.*?\)/g,'').trim()})).filter(x=>x.n&&(t.includes(' '+x.n+' ')||(x.n.split(' ')[0].length>2&&t.includes(' '+x.n.split(' ')[0]+' ')))).sort((a,b)=>(t.includes(' '+b.n+' ')?1:0)-(t.includes(' '+a.n+' ')?1:0));
    const one=hit.length===1||(hit.length&&t.includes(' '+hit[0].n+' '))?hit[0].c:null;
    return {title:title?title[0].toUpperCase()+title.slice(1):'',due,time,top,client:one}}

  /* ---------- metas ---------- */
  const METRICS={
    vendas:{name:'Vendas em reais',unit:'R$',from:'sales',val:s=>s.v,ask:'Quanto vender?',src:'das vendas registradas no Funil'},contratos:{name:'Vendas fechadas',unit:'vendas',from:'sales',val:()=>1,ask:'Quantas vendas?',src:'das vendas registradas no Funil'},
    potencia:{name:'Potência vendida',unit:'kWp',from:'sales',val:s=>s.k,ask:'Quantos kWp?',src:'da potência das vendas registradas'},propostas:{name:'Propostas enviadas',unit:'propostas',from:'sent',val:()=>1,ask:'Quantas propostas?',src:'das propostas marcadas como enviadas'},
    leads:{name:'Leads novos',unit:'leads',from:'leads',val:()=>1,ask:'Quantos leads?',src:'dos leads que entram no Comercial'},usinas:{name:'Usinas ligadas',unit:'usinas',from:'plants',val:()=>1,ask:'Quantas usinas?',src:'das obras concluídas na Engenharia'}};
  function range(kind,day,back=0){const y=Number(day.slice(0,4)),m=Number(day.slice(5,7))-1,len=kind==='ano'?12:kind==='tri'?3:1,m0=Math.floor(m/len)*len-back*len,a=new Date(Date.UTC(y,m0,1)),b=new Date(Date.UTC(y,m0+len,0));return [a.toISOString().slice(0,10),b.toISOString().slice(0,10)]}
  const MES=['janeiro','fevereiro','março','abril','maio','junho','julho','agosto','setembro','outubro','novembro','dezembro'];
  const label=(kind,a)=>{const m=Number(a.slice(5,7))-1;return kind==='ano'?a.slice(0,4):kind==='tri'?`${m/3+1}º trimestre`:MES[m]},short=(kind,a)=>kind==='ano'?a.slice(0,4):kind==='tri'?`${(Number(a.slice(5,7))-1)/3+1}º tri`:MES[Number(a.slice(5,7))-1].slice(0,3);
  const workdays=(a,b)=>{let n=0;for(let d=a;d<=b;d=addDays(d,1))if(wday(d)%6)n++;return n};
  function goal(g,x,today){
    const m=METRICS[g.metric],kind=g.every||'mes',target=Number(g.target)||0;
    if(!m){const v=Number(g.achieved)||0;return {hand:true,target,value:v,pct:target?v/target:0,state:v>=target&&target?'batida':'mao'}}
    const rows=(x[m.from]||[]).filter(r=>!g.owner||r.who===g.owner),[a,b]=range(kind,today),sum=(p,q)=>rows.filter(r=>r.d>=p&&r.d<=q).reduce((s,r)=>s+(Number(m.val(r))||0),0);
    const total=diff(a,b)+1,gone=diff(a,today)+1,value=sum(a,today<b?today:b),pace=target*gone/total,line=[];let acc=0;for(let d=a;d<=today&&d<=b;d=addDays(d,1)){acc+=sum(d,d);line.push(acc)}
    const left=Math.max(0,target-value),days=workdays(today,b),proj=gone>=3||value>=target?value/gone*total:null;
    const hist=Array.from({length:6},(_,i)=>{const [p,q]=range(kind,today,6-i);return {at:p,name:short(kind,p),value:sum(p,q)}}),since=(x.since||'')>hist[0].at?x.since:'';
    const who={};for(const r of x[m.from]||[])if(r.d>=a&&r.d<=b&&r.who)who[r.who]=(who[r.who]||0)+(Number(m.val(r))||0);
    return {metric:m,kind,from:a,to:b,total,gone,target,value,pace,line,left,days,each:days?left/days:left,proj,pct:target?value/target:0,hist:(since?hist.filter(h=>h.at>=range(kind,since)[0]):hist).filter((h,i,a)=>h.value||a.slice(0,i).some(q=>q.value)),who:Object.entries(who).sort((p,q)=>q[1]-p[1]),state:value>=target&&target?'batida':value>=pace*1.05?'adiantada':value>=pace*.92?'ritmo':'atrasada'}}
  /* média do que já aconteceu, para ninguém chutar a meta */
  function suggest(metric,every,owner,x,today){const g=goal({metric,every,owner,target:1},x,today),full=g.hist.filter(h=>h.value>0).slice(-3);if(!full.length)return null;const avg=mean(full.map(h=>h.value)),raw=avg*1.1,step=raw>=20000?1000:raw>=2000?100:raw>=200?10:1;return {avg,n:full.length,value:Math.ceil(raw/step)*step}}

  const C={diff,addDays,addMonths,br,norm,wday,plural,first,hello,money,N,mean,ago,settings,SUN,YEAR,region,sunOf,expected,PR,HEALTH,health,neighbors,GUIDE,MES,monthOf,recaps,kindOf,plan,cases,ENDED,SOURCES,autoTasks,agenda,doneToday,isDone,quick,METRICS,range,label,short,goal,suggest,workdays};
  if(typeof module!=='undefined')module.exports=C;root.PosCore=C;
})(typeof self!=='undefined'?self:globalThis);
