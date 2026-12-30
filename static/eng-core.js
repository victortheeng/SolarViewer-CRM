/* Engenharia V800: regras da esteira da obra (sem tela e sem rede).
   eng_core.py é o espelho deste arquivo no servidor. tests/test_eng_core.py roda o mesmo roteiro nos dois
   e exige o mesmo resultado: mudou uma regra aqui, mude lá também. */
(function(root){
  const F=()=>root.ENG_FLOW;
  class EngError extends Error{}
  const fail=m=>{throw new EngError(m)};
  const S=(v,n=300)=>v==null?'':String(v).trim().slice(0,n);
  const isDay=v=>/^\d{4}-\d{2}-\d{2}$/.test(v||'')&&!isNaN(Date.parse(v+'T12:00:00Z'));
  const day=(v,label)=>{v=S(v,10);if(!isDay(v))fail('Informe a data'+(label?' '+label:'')+'.');return v};
  const past=(v,env,label)=>{v=v?day(v,label):env.today;if(v>env.today)fail('A data '+(label||'')+' não pode ser no futuro.');return v};
  const addDays=(d,n)=>{const x=new Date(d+'T12:00:00Z');x.setUTCDate(x.getUTCDate()+n);return x.toISOString().slice(0,10)};
  const addWork=(d,n)=>{while(n>0){d=addDays(d,1);const w=new Date(d+'T12:00:00Z').getUTCDay();if(w!==0&&w!==6)n--}return d};
  const diff=(a,b)=>Math.round((Date.parse(b+'T12:00:00Z')-Date.parse(a+'T12:00:00Z'))/864e5);
  const br=d=>d?d.slice(8,10)+'/'+d.slice(5,7)+'/'+d.slice(0,4):'';
  const N=(v,label,max=100000)=>{if(v===''||v==null)return '';const n=Number(String(v).replace(',','.'));if(!isFinite(n)||n<0||n>max)fail('Valor inválido: '+label+'.');return Math.round(n*100)/100};
  const pick=(v,list,label)=>{v=S(v,80);if(v&&!list.includes(v))fail('Opção inválida: '+label+'.');return v};
  // como chamar o cliente na mensagem: primeiro nome, tratamento junto do nome, e empresa pelo nome inteiro
  const TITLES='dona dom seu sr sra srta dr dra eng'.split(' '),PLACES='sítio sitio fazenda granja chácara chacara haras padaria panificadora mercado mercadinho mercearia supermercado farmácia farmacia igreja paróquia condomínio condominio edifício residencial posto escola colégio creche clínica clinica hospital laboratório loja restaurante lanchonete pizzaria bar pousada hotel motel empresa associação associacao cooperativa sindicato prefeitura academia oficina indústria industria fábrica fabrica construtora distribuidora auto grupo instituto centro casa'.split(' '),FIRMS='ltda me mei epp eireli s/a sa'.split(' ');
  const first=name=>{
    const w=S(name,80).replace(/\([^)]*\)/g,' ').split(/\s+/).filter(Boolean),k=w.map(x=>x.toLowerCase().replace(/[.,]/g,''));
    if(!w.length)return 'Cliente';
    if(w.length>1&&(PLACES.includes(k[0])||k.some(x=>FIRMS.includes(x))))return w.join(' ');
    return TITLES.includes(k[0])&&w.length>1?w[0]+' '+w[1]:w[0];
  };

  function settings(raw){
    const f=F(),r=raw||{},out={days:{},owners:{designer:'',tech:'',team:''},phone:S(r.phone,20),template:S(r.template,100),quietDays:f.quietDays,msgs:{},auto:{}};
    for(const k of Object.keys(f.days)){const v=Number((r.days||{})[k]);out.days[k]=Number.isInteger(v)&&v>=1&&v<=180?v:f.days[k]}
    for(const k of Object.keys(out.owners))out.owners[k]=S((r.owners||{})[k],100);
    const q=Number(r.quietDays);if(r.quietDays!=null&&r.quietDays!==''&&Number.isInteger(q)&&q>=0&&q<=60)out.quietDays=q;
    for(const m of f.messages){const c=(r.msgs||{})[m.id]||{};out.msgs[m.id]={on:typeof c.on==='boolean'?c.on:m.on,text:S(c.text,700)||m.text}}
    for(const a of f.auto){const c=(r.auto||{})[a.id];out.auto[a.id]=typeof c==='boolean'?c:a.on}
    out.contacts=[];const seen={};
    for(const q of (Array.isArray(r.contacts)?r.contacts:[]).slice(0,80)){const c=q&&typeof q==='object'?q:{},name=S(c.name,80),k=name.toLowerCase();if(!name||seen[k])continue;seen[k]=1;const t=S(c.phone,30).replace(/\D/g,'').replace(/^0+/,''),n=t.length===10||t.length===11?'55'+t:t,mail=S(c.email,120);
      out.contacts.push({name,kind:['equipe','fornecedor','outro'].includes(c.kind)?c.kind:'outro',phone:n.length>=12&&n.length<=15?n:'',email:/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(mail)?mail:''})}
    if(Array.isArray(r.surveyRequired))out.surveyRequired=Object.keys(f.surveyFields).filter(k=>r.surveyRequired.includes(k));
    if(Array.isArray(r.utilities)){
      out.utilities=[];
      for(const a of r.utilities.slice(0,12)){
        const name=S(a?.name,80);
        if(name&&!out.utilities.some(u=>u.name.toLowerCase()===name.toLowerCase()))
          {const portal=S(a.portal,300);out.utilities.push({name,template:String(a.template||'').trim().slice(0,3000),required:f.projectDocs.filter(q=>Array.isArray(a.required)&&a.required.includes(q.id)).map(q=>q.id),...(/^https?:\/\/[^\s"'<>]+$/.test(portal)?{portal}:{})})}
      }
    }
    out.links={};for(const k of Object.keys(f.links)){const u=S((r.links||{})[k],300);out.links[k]=/^https?:\/\/[^\s"'<>]+$/.test(u)?u:f.links[k]}
    return out;
  }

  function create(env){
    const st={v:1,seq:0,created:env.today,phase:'visita',since:env.today,hold:'',doneAt:'',mute:false,
      visit:{status:'pendente',date:'',time:'',tech:'',confirmed:false,ask:'',route:'',fields:{},fixes:[],doneAt:'',result:'',note:''},
      project:{owner:'',due:'',startedAt:'',approvedAt:'',na:[],art:{status:'A emitir',number:'',due:''},notes:'',strings:'',protections:''},
      grid:{utility:'',uc:'',protocol:'',sentAt:'',due:'',approvedAt:'',rejected:'',rounds:[],askedAt:'',askDue:'',inspectedAt:'',inspectionFails:[],meterAt:''},
      goods:{items:[],orderedAt:'',eta:'',supplier:'',amount:'',shippedAt:'',carrier:'',tracking:'',receivedAt:'',receivedBy:'',issue:''},
      work:{date:'',days:1,team:'',confirmed:false,ask:'',route:'',startedAt:'',checks:[],serial:'',groundOhm:'',testKw:'',signedBy:'',signature:'',finishedAt:'',note:''},
      asks:[],questions:[],diary:[],events:[],messages:[],sent:{},rating:null,lastNews:env.today};
    st.goods.items=(env.info.materials||[]).slice(0,60).map(x=>({id:id(st),name:S(x.name,160),qty:Number(x.qty)||0,unit:S(x.unit,6)||'un',have:!!x.have}));
    st.visit.tech=env.settings.owners.tech;st.work.team=env.settings.owners.team;st.project.owner=env.settings.owners.designer;
    log(st,env,'Obra entrou na engenharia',true);
    notify(st,env,'inicio',{});
    return st;
  }
  function id(st){st.seq++;return 'n'+st.seq}
  function log(st,env,text,client){st.events.push({id:id(st),at:env.now,by:env.by||'',text:S(text,400),client:!!client});if(st.events.length>250)st.events.splice(0,st.events.length-250);if(client)st.lastNews=env.today}

  /* ---------- mensagens ---------- */
  // o aviso novo aposenta os que ainda não saíram, para o cliente receber só a situação de agora
  const KEEP=['pendencia','pendencia_lembrete','resposta'];
  function retire(st,why,test){for(const m of st.messages)if(m.status==='fila'&&test(m)){m.status='desligada';m.why=why}}
  const settled=(st,text)=>retire(st,'O cliente já resolveu',m=>m.key.startsWith('pendencia')&&m.text.includes(text));
  function notify(st,env,key,v){
    const m=env.settings.msgs[key];if(!m)return;
    // mensagem desligada não vira registro: a novidade já está no link. Ela só tira da fila o aviso que ficou velho
    if(!m.on){if(!KEEP.includes(key))retire(st,'O link já mostra a situação nova',q=>!KEEP.includes(q.key)&&q.key!=='inicio');return}
    const vars={nome:first(env.info.name),empresa:env.info.company||'nossa equipe',concessionaria:st.grid.utility||env.info.utility||'concessionária',data:br(v.date),hora:v.time?' às '+v.time:'',tecnico:v.tech||'nosso técnico',prazo:br(v.due)||'a data combinada',dias:v.days?(v.days===1?'1 dia':v.days+' dias'):'',texto:S(v.text,300),etapa:v.stage||'',link:'{link}'};
    const text=m.text.replace(/\{(\w+)\}/g,(all,k)=>Object.hasOwn(vars,k)?vars[k]:all).replace(/\s+\n/g,'\n').replace(/ {2,}/g,' ').trim();
    const on=!st.mute&&!!env.info.phone;
    if(on&&!KEEP.includes(key))retire(st,'Já tem aviso mais novo',q=>!KEEP.includes(q.key));
    st.messages.push({id:id(st),at:env.now,key,text,status:on?'fila':'desligada',why:on?'':(!env.info.phone?'Cliente sem WhatsApp':'Avisos pausados nesta obra'),sentAt:''});
    if(st.messages.length>120)st.messages.splice(0,st.messages.length-120);
  }

  /* ---------- leitura ---------- */
  const some=a=>a.length>3?a.slice(0,2).join(', ')+' e mais '+(a.length-2):a.join(', ');
  const count=(env,cat)=>(env.files||[]).filter(x=>x.cat===cat).length;
  function surveyMissing(st,env){
    const f=F(),out=[];
    for(const k of env.settings.surveyRequired||f.surveyRequired)if(st.visit.fields[k]==null||st.visit.fields[k]==='')out.push(f.surveyFields[k]);
    for(const p of f.surveyPhotos)if(!count(env,p.id)&&!(p.admin&&(env.admin||{})[p.admin]))out.push('Foto: '+p.name);
    return out;
  }
  function requiredDocs(st,env,name){
    const key=(name||st.grid.utility||env.info.utility||'').trim().toLowerCase();
    return env.settings.utilities?.find(a=>a.name.toLowerCase()===key)?.required||[];
  }
  function docs(st,env){
    const required=requiredDocs(st,env);
    return F().projectDocs.filter(d=>!d.when||Number(env.info[d.when])>0).map(d=>({id:d.id,name:d.name,files:count(env,'doc_'+d.id),...(required.includes(d.id)?{required:true}:{}),na:!required.includes(d.id)&&st.project.na.includes(d.id),ok:count(env,'doc_'+d.id)>0||(!required.includes(d.id)&&st.project.na.includes(d.id))}));
  }
  function workMissing(st,env){
    const f=F(),out=[];
    for(const c of f.installChecks)if(!st.work.checks.includes(c.id))out.push(c.name);
    for(const p of f.installPhotos)if(!count(env,p.id))out.push('Foto: '+p.name);
    if(!st.work.serial)out.push('Número de série do inversor');
    return out;
  }
  function done(st){return {visita:['aprovada','dispensada'].includes(st.visit.status),projeto:!!st.project.approvedAt,parecer:!!st.grid.approvedAt,materiais:!!st.goods.receivedAt&&!st.goods.issue,instalacao:!!st.work.finishedAt,vistoria:!!st.grid.meterAt}}
  function phaseOf(st){const d=done(st);return ['visita','projeto','parecer','materiais','instalacao','vistoria'].find(k=>!d[k])||'ligada'}

  function todos(st,env){
    const t=[],d=done(st),today=env.today,days=env.settings.days,add=(phase,text,act,o={})=>{const due=o.due||'';t.push({phase,text,act,due,late:!!due&&due<today,days:due&&due<today?diff(due,today):0,wait:o.wait||'',who:o.who||''})};
    if(st.phase==='ligada'){for(const q of st.questions)if(!q.answer)add('ligada','Responder dúvida: '+q.text.slice(0,80),'answer',{due:q.day});return t}
    if(st.hold){add(st.phase,'Obra parada: '+st.hold,'resume');return t}
    for(const q of st.questions)if(!q.answer)add(st.phase,'Responder dúvida: '+q.text.slice(0,80),'answer',{due:q.day});
    const v=st.visit;
    if(!d.visita){
      if(v.ask)add('visita','Cliente pediu outro horário: '+v.ask,'visit.schedule',{due:today,who:v.tech});
      else if(!v.date)add('visita','Marcar a visita técnica','visit.schedule',{due:addDays(st.since,days.visita)});
      else add('visita',v.status==='campo'?'Terminar a visita técnica':'Fazer a visita técnica','visit.open',{due:v.date,who:v.tech});
    }
    for(const x of v.fixes)if(!x.done&&x.who==='empresa'&&d.visita)add(st.phase,'Adequação: '+x.text,'visit.fixes',{});
    if(d.visita&&!d.projeto){
      const miss=docs(st,env).filter(x=>!x.ok);
      if(st.project.art.status==='Aguardando pagamento')add('projeto','Pagar a ART','project.art',{due:st.project.art.due});
      if(miss.length)add('projeto','Falta no projeto: '+some(miss.map(x=>x.name)),'project.docs',{due:st.project.due,who:st.project.owner});
      else add('projeto','Aprovar o projeto','project.approve',{due:st.project.due,who:st.project.owner});
    }
    if(d.projeto&&!d.parecer){
      if(st.grid.rejected)add('parecer','Corrigir e reenviar: '+st.grid.rejected,'grid.send',{due:addDays(st.grid.rounds[st.grid.rounds.length-1].rejectedAt,3),who:st.grid.owner||st.project.owner});
      else if(!st.grid.sentAt)add('parecer','Enviar o projeto para a concessionária','grid.send',{due:addDays(st.project.approvedAt,2),who:st.grid.owner||st.project.owner});
      else if(st.grid.due&&st.grid.due<today)add('parecer','Cobrar o parecer da concessionária','grid.opinion',{due:st.grid.due,who:st.grid.owner||st.project.owner});
      else add('parecer','Aguardando o parecer da concessionária','grid.opinion',{due:st.grid.due,wait:'concessionária',who:st.grid.owner||st.project.owner});
    }
    if(d.projeto&&!d.materiais){
      const g=st.goods;
      if(g.issue)add('materiais','Resolver problema na entrega: '+g.issue,'goods.receive',{due:today});
      else if(!g.orderedAt)add('materiais','Comprar o que falta de material','goods.order',{due:addDays(st.project.approvedAt,days.materiais>5?5:days.materiais)});
      else if(g.eta&&g.eta<today)add('materiais','Cobrar a entrega do material','goods.receive',{due:g.eta});
      else add('materiais',g.shippedAt?'Material a caminho':'Aguardando a entrega do material','goods.receive',{due:g.eta,wait:'fornecedor'});
    }
    if(d.projeto&&d.materiais&&!d.instalacao||(!d.instalacao&&st.work.date)){
      const w=st.work;
      if(w.ask)add('instalacao','Cliente pediu outra data: '+w.ask,'work.schedule',{due:today,who:w.team});
      else if(!w.date)add('instalacao','Marcar a instalação','work.schedule',{due:addDays(st.goods.receivedAt||today,days.instalacao>3?3:days.instalacao)});
      else if(w.startedAt)add('instalacao','Terminar a instalação','work.open',{due:addDays(w.startedAt,w.days-1),who:w.team});
      else if(!d.parecer)add('instalacao','Instalação aguardando o parecer da concessionária','work.open',{due:w.date,wait:'concessionária',who:w.team});
      else add('instalacao','Fazer a instalação','work.open',{due:w.date,who:w.team});
    }
    if(d.instalacao&&d.parecer&&!d.vistoria){
      if(!st.grid.askedAt)add('vistoria',st.grid.inspectionFails.length?'Corrigir e pedir nova vistoria: '+st.grid.inspectionFails[st.grid.inspectionFails.length-1].reason:'Pedir a vistoria','grid.ask',{due:addDays(st.since,1),who:st.grid.owner||st.project.owner});
      else if(!st.grid.inspectedAt){if(st.grid.askDue<today)add('vistoria','Cobrar a vistoria da concessionária','grid.inspect',{due:st.grid.askDue,who:st.grid.owner||st.project.owner});else add('vistoria','Aguardando a vistoria','grid.inspect',{due:st.grid.askDue,wait:'concessionária',who:st.grid.owner||st.project.owner})}
      else add('vistoria','Registrar a troca do medidor e ligar a usina','grid.meter',{due:addDays(st.grid.inspectedAt,2),who:st.grid.owner||st.project.owner});
    }
    for(const a of st.asks)if(!a.doneAt)add(st.phase,'Cliente precisa: '+a.text,'asks',{wait:'cliente',due:addDays(a.day,3)});
    return t.sort((a,b)=>(a.wait?1:0)-(b.wait?1:0)||(b.late-a.late)||((a.due||'9999').localeCompare(b.due||'9999')));
  }

  /* previsão de cada etapa que falta. Uma etapa atrasada empurra as seguintes, então a data do cliente nunca fica no passado */
  function forecast(st,env){
    const T=env.today,D=env.settings.days,d=done(st),out={};
    if(st.hold||st.phase==='ligada')return out;
    const v=st.visit,p=st.project,g=st.grid,m=st.goods,w=st.work,top=(...a)=>a.sort().at(-1),soon=(x,n)=>x>=T?x:addWork(T,n);
    const visita=d.visita?v.doneAt||T:v.date?soon(v.date,1):soon(addDays(st.phase==='visita'?st.since:T,D.visita),2);
    const projeto=d.projeto?p.approvedAt:p.due&&p.due>=top(visita,T)?p.due:soon(addDays(visita,D.projeto),2);
    const parecer=d.parecer?g.approvedAt:g.sentAt&&!g.rejected?soon(g.due,3):addDays(g.rejected?addWork(T,2):addDays(top(projeto,T),2),D.parecer);
    const materiais=d.materiais?m.receivedAt:m.issue?addWork(T,3):m.orderedAt?soon(m.eta,2):top(addDays(projeto,D.materiais),addWork(T,5));
    const booked=!!w.date&&!w.startedAt&&w.date>=T;
    const instalacao=d.instalacao?w.finishedAt:w.startedAt?soon(addDays(w.startedAt,w.days-1),1):booked?addDays(w.date,w.days-1):addDays(top(parecer,materiais,T),D.instalacao);
    const vistoria=d.vistoria?g.meterAt:g.inspectedAt?soon(addWork(g.inspectedAt,2),2):g.askedAt?soon(g.askDue,2):addWork(top(instalacao,parecer,T),D.vistoria+1);
    const all={visita,projeto,parecer,materiais,instalacao:booked?w.date:instalacao,vistoria};
    for(const k of Object.keys(all))if(!d[k])out[k]=all[k];
    out.ligada=vistoria;return out;
  }
  /* dentro de cada etapa: o que já foi feito e o que falta, com a data quando existe */
  function parts(st,env){
    const v=st.visit,p=st.project,g=st.grid,m=st.goods,w=st.work,util=g.utility||env.info.utility||'concessionária',d=done(st),x=(text,ok,date)=>({text,done:!!ok,date:ok&&date||''}),doc=k=>p.na.includes(k)||count(env,'doc_'+k)>0;
    return {
      visita:[x('Data marcada',v.date||d.visita),x('Medidas e fotos no local',d.visita,v.doneAt)],
      projeto:[x('Desenho e memorial do sistema',d.projeto||doc('unifilar')&&doc('memorial')),x('Responsabilidade técnica (ART)',d.projeto||p.art.status==='Paga'||doc('art')),x('Projeto revisado',d.projeto,p.approvedAt)],
      parecer:[x('Projeto enviado para a '+util,d.parecer||g.sentAt&&!g.rejected,g.sentAt),x('Resposta da '+util,d.parecer,g.approvedAt)],
      materiais:[x('Compra dos equipamentos',m.orderedAt,m.orderedAt),x('Saída para entrega',m.shippedAt||d.materiais,m.shippedAt),x('Recebimento conferido',d.materiais,m.receivedAt)],
      instalacao:[x('Data marcada',w.date||d.instalacao),x('Início da montagem',w.startedAt||d.instalacao,w.startedAt),x('Montagem e testes concluídos',d.instalacao,w.finishedAt)],
      vistoria:[x('Vistoria pedida',g.askedAt||d.vistoria,g.askedAt),x('Vistoria aprovada',g.inspectedAt,g.inspectedAt),x('Medidor trocado',g.meterAt,g.meterAt)],
      ligada:[]};
  }

  function view(st,env){
    const d=done(st),t=todos(st,env),keys=Object.keys(d),n=keys.filter(k=>d[k]).length,late=t.filter(x=>x.late&&x.wait!=='cliente');
    const r=st.grid.rounds,open=st.phase!=='ligada';
    return {phase:st.phase,since:st.since,stuck:open?diff(st.since,env.today):0,done:d,percent:Math.round(n/keys.length*100),todos:t,next:t[0]||null,forecast:forecast(st,env),linkAt:st.messages.reduce((a,m)=>m.status==='enviada'&&m.sentAt>a?m.sentAt:a,'').slice(0,10),late:late.length>0,lateDays:late.reduce((m,x)=>Math.max(m,x.days),0),hold:st.hold,
      surveyMissing:surveyMissing(st,env),docs:docs(st,env),workMissing:workMissing(st,env),
      warn:!d.parecer&&(st.work.date||st.work.startedAt)&&!d.instalacao?(st.work.startedAt?'Instalação iniciada antes do parecer da concessionária. Confira a situação da obra.':'A instalação está marcada antes do parecer da concessionária. O início fica bloqueado até a aprovação.'):'',
      stats:{firstPass:st.grid.approvedAt&&r.length?!r.some(x=>x.rejectedAt):null,rounds:r.length,toSend:r.length&&st.project.startedAt?diff(st.project.startedAt,r[0].sentAt):null,opinion:st.grid.approvedAt&&r.length?diff(r[0].sentAt,st.grid.approvedAt):null,build:st.work.finishedAt?diff(st.work.startedAt||st.work.finishedAt,st.work.finishedAt)+1:null,inspection:st.grid.meterAt&&st.work.finishedAt?diff(st.work.finishedAt,st.grid.meterAt):null,total:st.doneAt?diff(st.created,st.doneAt):null,doneAt:st.doneAt,stars:st.rating?st.rating.stars:null}};
  }

  /* ---------- o que o cliente vê ---------- */
  function client(st,env){
    const f=F(),d=done(st),util=st.grid.utility||env.info.utility||'concessionária',p=st.phase;
    let title='',text='',when='';
    if(st.hold&&p!=='ligada'){title='Sua obra está em pausa';text='Nossa equipe está resolvendo um ponto para continuar. Qualquer dúvida, fale com a gente.'}
    else if(p==='visita'){
      if(st.visit.route&&st.visit.route===env.today){title='O técnico está a caminho';text='Ele vai conferir o telhado, a entrada de energia e o lugar do inversor.'}
      else if(st.visit.date){title='Visita técnica marcada';text='Alguém precisa estar em casa para liberar o acesso ao telhado e ao quadro de energia.';when=st.visit.date}
      else{title='Vamos marcar sua visita técnica';text='Nossa equipe vai escolher uma data e você confirma por aqui.'}
    }else if(p==='projeto'){title='Projeto em elaboração';text='Nossa engenharia está desenhando o seu sistema e preparando os documentos da '+util+'.';when=st.project.due>=env.today?st.project.due:''}
    else if(p==='parecer'){
      if(st.grid.rejected){title='Ajustando o projeto';text='A '+util+' pediu um ajuste e nossa engenharia já está corrigindo.'}
      else if(st.grid.sentAt){title='Projeto em análise na '+util;text='O prazo desta etapa é da '+util+'. Nós acompanhamos e avisamos assim que ela responder.';when=st.grid.due>=env.today?st.grid.due:''}
      else{title='Projeto pronto';text='Agora ele segue para a aprovação da '+util+'.'}
    }else if(p==='materiais'){
      if(st.goods.shippedAt){title='Seus equipamentos estão a caminho';text=[st.goods.carrier,st.goods.tracking?'código '+st.goods.tracking:''].filter(Boolean).join(', ')||'Avisamos assim que chegarem.'}
      else if(st.goods.orderedAt){title='Equipamentos comprados';text='Assim que chegarem, marcamos a sua instalação.'}
      else{title='Separando seus equipamentos';text='Estamos separando os módulos, o inversor e o restante do material.'}
      when=st.goods.eta>=env.today?st.goods.eta:'';
    }else if(p==='instalacao'){
      const w=st.work;
      if(w.startedAt){title='Instalação em andamento';text='Nossa equipe está montando o seu sistema.'}
      else if(w.route&&w.route===env.today){title='A equipe está a caminho';text='Deixe livre o acesso ao telhado e ao quadro de energia.'}
      else if(w.date){title='Instalação marcada';text='Deixe livre o acesso ao telhado e ao quadro de energia.';when=w.date}
      else{title='Vamos marcar sua instalação';text='Os equipamentos já estão prontos. Nossa equipe vai escolher uma data e você confirma por aqui.'}
    }else if(p==='vistoria'){
      if(st.grid.inspectedAt){title='Vistoria aprovada';text='Falta só a '+util+' trocar o medidor para ligar a sua usina.'}
      else if(st.grid.askedAt){title='Aguardando a vistoria da '+util;text='Um técnico da '+util+' vai até a sua casa conferir a instalação e o medidor.';when=st.grid.askDue>=env.today?st.grid.askDue:''}
      else{title='Instalação pronta';text='Agora pedimos a vistoria da '+util+'. Por enquanto, deixe o sistema desligado.'}
    }else{title='Sua usina está ligada';text='Seu sistema está gerando energia. Obrigado pela confiança!'}
    const at0={visita:st.visit.doneAt,projeto:st.project.approvedAt,parecer:st.grid.approvedAt,materiais:st.goods.receivedAt,instalacao:st.work.finishedAt,vistoria:st.grid.meterAt,ligada:st.doneAt};
    // etapa feita antes de a obra entrar aqui não tem data certa, então não inventamos uma
    const plan=forecast(st,env),old=st.before||[],at=Object.fromEntries(Object.entries(at0).map(([k,v])=>[k,old.includes(k)?'':v])),inside=parts(st,env);
    const set={visita:!!st.visit.date&&plan.visita===st.visit.date,instalacao:!!st.work.date&&!st.work.startedAt&&plan.instalacao===st.work.date};
    const way=(p==='visita'&&st.visit.route===env.today)||(p==='instalacao'&&!st.work.startedAt&&st.work.route===env.today);
    if(!when&&!way&&p!=='ligada')when=plan[p]||'';
    const steps=f.phases.map(x=>({id:x.id,name:x.client,about:x.about,state:x.id==='ligada'?(p==='ligada'?'feito':'depois'):d[x.id]?'feito':x.id===p?'agora':'depois',date:x.id==='ligada'||d[x.id]?at[x.id]:'',plan:!d[x.id]&&plan[x.id]||'',set:!!set[x.id],parts:d[x.id]&&old.includes(x.id)?[]:inside[x.id]}));
    const visitOpen=!d.visita&&st.visit.date&&st.visit.date>=env.today,workOpen=!d.instalacao&&st.work.date&&st.work.date>=env.today&&!st.work.startedAt;
    const n=Object.keys(d).filter(k=>d[k]).length;
    const shown=new Set(st.diary.filter(x=>x.client).flatMap(x=>x.files));
    return {name:first(env.info.name),company:env.info.company||'',phone:env.settings.phone,city:env.info.city||'',kwp:env.info.kwp||0,panels:env.info.panels||'',inverter:env.info.inverter||'',title,text,when,set:!!set[p],finish:plan.ligada||'',paused:!!st.hold&&p!=='ligada',percent:Math.round(n/6*100),finished:p==='ligada',steps,
      visit:visitOpen?{date:st.visit.date,time:st.visit.time,who:st.visit.tech,confirmed:st.visit.confirmed,asked:!!st.visit.ask}:null,
      work:workOpen?{date:st.work.date,days:st.work.days,who:st.work.team,confirmed:st.work.confirmed,asked:!!st.work.ask}:null,
      asks:st.asks.map(a=>({id:a.id,text:a.text,kind:a.kind,done:!!a.doneAt})),
      questions:st.questions.map(q=>({id:q.id,text:q.text,answer:q.answer,day:q.day})),
      diary:st.diary.filter(x=>x.client).map(x=>({id:x.id,day:x.day,text:x.text,files:x.files})).reverse(),
      news:st.events.filter(x=>x.client).slice(-12).reverse().map(x=>({at:x.at,text:x.text})),
      files:(env.files||[]).filter(x=>x.client&&!shown.has(x.id)).map(x=>({id:x.id,name:x.name,mime:x.mime})),
      rating:st.rating};
  }

  /* ---------- ações ---------- */
  function openAsk(st,env,text,kind){
    if(st.asks.filter(a=>!a.doneAt).length>=12)fail('Já existem muitos itens abertos para o cliente.');
    st.asks.push({id:id(st),text,kind,day:env.today,doneAt:'',note:'',reminded:0});log(st,env,'Precisamos de você: '+text,true);notify(st,env,'pendencia',{text});
  }
  const field=(x,need=true)=>(need&&!x)?fail('Preencha o texto.'):x;
  const A={
    /* visita */
    'visit.schedule'(st,x,env){const v=st.visit;if(done(st).visita)fail('A visita já foi concluída.');const again=!!v.date,date=day(x.date,'da visita');if(date<env.today)fail('Escolha uma data a partir de hoje.');v.date=date;v.time=/^([01]\d|2[0-3]):[0-5]\d$/.test(x.time||'')?x.time:'';v.tech=S(x.tech,100);v.confirmed=false;v.ask='';v.route='';v.status='marcada';delete st.sent.visita_lembrete;
      log(st,env,(again?'Visita técnica remarcada para ':'Visita técnica marcada para ')+br(date)+(v.time?' às '+v.time:''),true);notify(st,env,'visita_agendada',{date,time:v.time,tech:v.tech})},
    'visit.route'(st,x,env){if(!st.visit.date||done(st).visita)fail('Marque a visita antes.');if(st.visit.route===env.today)fail('O cliente já foi avisado.');st.visit.route=env.today;st.visit.status='campo';log(st,env,'Técnico a caminho',true);notify(st,env,'a_caminho',{})},
    'visit.save'(st,x,env){const f=F(),v=st.visit;if(done(st).visita)fail('Reabra a visita para mudar os dados.');const o=v.fields,b=x.fields||{};
      const size=q=>{const n=N(q,'medida do telhado',10000);if(n===0)fail('Informe uma medida positiva.');return n};
      const rule={roofWidth:size,roofLength:size,match:q=>pick(q,['Confere','Revisar','Sem estudo'],'conferência'),roof:q=>pick(q,f.roofs,'telhado'),structure:q=>pick(q,f.structures,'estrutura'),shadow:q=>pick(q,f.shadows,'sombra'),entry:q=>pick(q,f.entries,'entrada'),sea:q=>pick(q,f.yesno,'mar'),ground:q=>pick(q,f.yesno,'aterramento'),wifi:q=>pick(q,f.yesno,'Wi-Fi'),tilt:q=>N(q,'inclinação',90),breaker:q=>N(q,'disjuntor',2000),cable:q=>N(q,'cabo de entrada',500),distRoof:q=>N(q,'distância até o inversor',1000),distPanel:q=>N(q,'distância até o quadro',1000),notes:q=>S(q,1000)};
      for(const k of Object.keys(b)){if(!rule[k])fail('Campo desconhecido.');o[k]=rule[k](b[k])}
      if(v.status!=='campo'&&v.date&&v.date<=env.today)v.status='campo'},
    'visit.fix'(st,x,env){if(st.visit.fixes.length>=15)fail('Limite de 15 adequações.');const who=x.who==='cliente'?'cliente':'empresa',text=field(S(x.text,200));st.visit.fixes.push({id:id(st),text,who,done:false});if(done(st).visita&&who==='cliente'&&env.settings.auto.clientFixes)openAsk(st,env,text,'ok')},
    'visit.fixDone'(st,x){const a=st.visit.fixes.find(q=>q.id===x.id);if(!a)fail('Item não encontrado.');a.done=!a.done},
    'visit.fixRemove'(st,x){const n=st.visit.fixes.length;st.visit.fixes=st.visit.fixes.filter(q=>q.id!==x.id);if(st.visit.fixes.length===n)fail('Item não encontrado.')},
    'visit.finish'(st,x,env){const v=st.visit;if(done(st).visita)fail('A visita já foi concluída.');const miss=surveyMissing(st,env);if(miss.length&&!x.force)fail('Falta: '+miss.join(', ')+'.');
      v.status='aprovada';v.doneAt=env.today;v.result=v.fixes.length?'Aprovada com adequações':'Aprovada';if(!v.date)v.date=env.today;
      log(st,env,'Visita técnica concluída',true);if(miss.length)log(st,env,'Visita fechada com itens faltando: '+miss.join(', '),false);notify(st,env,'visita_concluida',{});
      if(env.settings.auto.clientFixes)for(const a of v.fixes)if(a.who==='cliente'&&!a.done)openAsk(st,env,a.text,'ok');
      if(env.settings.auto.cables)cables(st);startProject(st,env)},
    'visit.skip'(st,x,env){if(done(st).visita)fail('A visita já foi concluída.');st.visit.status='dispensada';st.visit.doneAt=env.today;st.visit.result='Dispensada';log(st,env,'Visita técnica dispensada',false);startProject(st,env)},
    'visit.reopen'(st,x,env){if(!done(st).visita)fail('A visita já está aberta.');if(st.project.approvedAt)fail('O projeto já foi aprovado. Reabra o projeto antes.');st.visit.status=st.visit.date?'campo':'pendente';st.visit.doneAt='';st.visit.result='';log(st,env,'Visita técnica reaberta',false)},
    /* projeto */
    'project.save'(st,x,env){const p=st.project;if('owner' in x)p.owner=S(x.owner,100);if('due' in x)p.due=x.due?day(x.due,'do prazo'):'';if('notes' in x)p.notes=S(x.notes,1500);if('strings' in x)p.strings=S(x.strings,300);if('protections' in x)p.protections=S(x.protections,300);if('utility' in x)st.grid.utility=S(x.utility,80);if('uc' in x)st.grid.uc=S(x.uc,40);if('gridOwner' in x)st.grid.owner=S(x.gridOwner,100);if('inspectionDate' in x){const g=st.grid,at=x.inspectionDate?day(x.inspectionDate,'da vistoria agendada'):'';if(!g.askedAt||g.inspectedAt||at&&at<g.askedAt)fail('Confira o pedido e a data agendada da vistoria.');g.inspectionDate=at}},
    'project.na'(st,x,env){if(requiredDocs(st,env).includes(x.id))fail('Anexo obrigatório para esta concessionária.');const f=F();if(!f.projectDocs.some(q=>q.id===x.id))fail('Documento desconhecido.');const p=st.project;p.na=p.na.includes(x.id)?p.na.filter(q=>q!==x.id):[...p.na,x.id]},
    'project.art'(st,x,env){const a=st.project.art,f=F();if('status' in x){a.status=pick(x.status,f.artStatus,'ART')||'A emitir';}if('number' in x)a.number=S(x.number,40);if('due' in x)a.due=x.due?day(x.due,'do boleto'):'';if('status' in x)log(st,env,'ART: '+a.status,false)},
    'project.approve'(st,x,env){const p=st.project;if(!done(st).visita)fail('Conclua ou dispense a visita técnica antes.');if(p.approvedAt)fail('O projeto já foi aprovado.');const miss=docs(st,env).filter(q=>!q.ok);if(miss.length)fail('Falta: '+miss.map(q=>q.name).join(', ')+'.');p.approvedAt=env.today;if(!p.startedAt)p.startedAt=env.today;log(st,env,'Projeto pronto',true)},
    'project.reopen'(st,x,env){if(!st.project.approvedAt)fail('O projeto já está aberto.');if(st.work.startedAt)fail('A instalação já começou.');if(st.grid.sentAt&&!st.grid.rejected)fail('O projeto está na concessionária. Registre a resposta antes de reabrir.');st.project.approvedAt='';log(st,env,'Projeto reaberto',false)},
    /* concessionária */
    'grid.send'(st,x,env){const g=st.grid;if(!st.project.approvedAt)fail('Aprove o projeto antes de enviar.');if(g.approvedAt)fail('A concessionária já aprovou.');if(g.sentAt&&!g.rejected)fail('O projeto já está em análise.');const at=past(x.date,env,'do envio'),prot=field(S(x.protocol,60));
      const required=requiredDocs(st,env,S(x.utility,80));
      for(const item of docs(st,env))if(required.includes(item.id)&&!item.files)fail('Anexo obrigatório: '+item.name);
      const due=x.due?day(x.due,'da resposta'):addDays(at,env.settings.days.parecer);if(due<at)fail('O prazo não pode ser anterior ao protocolo.');g.protocol=prot;g.sentAt=at;g.rejected='';g.due=due;if(x.utility)g.utility=S(x.utility,80);g.rounds.push({n:g.rounds.length+1,protocol:prot,sentAt:at,reason:'',note:'',rejectedAt:''});
      log(st,env,(g.rounds.length>1?'Projeto corrigido e reenviado':'Projeto enviado')+' para a '+(g.utility||env.info.utility||'concessionária'),true);notify(st,env,'projeto_enviado',{due:g.due})},
    'grid.approve'(st,x,env){const g=st.grid;if(!g.sentAt||g.rejected)fail('Registre o envio antes.');if(g.approvedAt)fail('O parecer já foi registrado.');const at=past(x.date,env,'do parecer');if(at<g.sentAt)fail('O parecer não pode ser antes do envio.');g.approvedAt=at;log(st,env,'Projeto aprovado pela '+(g.utility||env.info.utility||'concessionária'),true);notify(st,env,'parecer_aprovado',{})},
    'grid.reject'(st,x,env){const g=st.grid;if(!g.sentAt||g.rejected||g.approvedAt)fail('Não há projeto em análise.');const reason=field(pick(x.reason,F().rejectReasons,'motivo')),at=past(x.date,env,'da resposta');if(at<g.sentAt)fail('A resposta não pode ser antes do envio.');const r=g.rounds[g.rounds.length-1];r.reason=reason;r.note=S(x.note,400);r.rejectedAt=at;g.rejected=reason;g.due='';log(st,env,'A concessionária pediu um ajuste no projeto',true);log(st,env,'Motivo: '+reason+(r.note?'. '+r.note:''),false);notify(st,env,'parecer_ajuste',{})},
    'grid.ask'(st,x,env){const g=st.grid;if(!st.work.finishedAt)fail('Conclua a instalação antes de pedir a vistoria.');if(!g.approvedAt)fail('Falta o parecer da concessionária.');if(g.askedAt)fail('A vistoria já foi pedida.');const at=past(x.date,env,'do pedido');const due=x.due?day(x.due,'da vistoria'):addWork(at,env.settings.days.vistoria);if(due<at||at<st.work.finishedAt||at<g.approvedAt)fail('Confira a data do pedido e o prazo da vistoria.');g.askedAt=at;g.askDue=due;if(x.protocol)g.inspectionProtocol=S(x.protocol,60);log(st,env,'Vistoria pedida para a concessionária',true);notify(st,env,'vistoria_solicitada',{due:g.askDue})},
    'grid.inspect'(st,x,env){const g=st.grid;if(!g.askedAt)fail('Peça a vistoria antes.');if(g.inspectedAt)fail('A vistoria já foi aprovada.');const at=past(x.date,env,'da vistoria');if(at<g.askedAt)fail('A vistoria não pode ser antes do pedido.');
      if(x.ok){g.inspectedAt=at;log(st,env,'Vistoria aprovada',true)}else{const reason=field(pick(x.reason,F().inspectionReasons,'motivo'));g.inspectionFails.push({at,reason,note:S(x.note,400),...(g.inspectionProtocol?{protocol:g.inspectionProtocol}:{})});delete g.inspectionProtocol;g.askedAt='';g.askDue='';delete g.inspectionDate;log(st,env,'A concessionária pediu um ajuste na vistoria',true);log(st,env,'Motivo: '+reason,false);notify(st,env,'vistoria_ajuste',{})}},
    'grid.meter'(st,x,env){const g=st.grid;if(!g.inspectedAt)fail('Registre a vistoria aprovada antes.');const at=past(x.date,env,'da troca');if(at<g.inspectedAt)fail('A troca não pode ser antes da vistoria.');if(g.meterAt)fail('A conexão já foi registrada.');if(x.meter)g.meterNumber=S(x.meter,80);g.meterAt=at;st.doneAt=at;log(st,env,'Medidor trocado e usina ligada',true);notify(st,env,'usina_ligada',{})},
    /* materiais */
    'goods.add'(st,x){if(st.goods.items.length>=80)fail('Limite de 80 itens.');const q=N(x.qty,'quantidade');if(!q)fail('Informe a quantidade.');st.goods.items.push({id:id(st),name:field(S(x.name,160)),qty:q,unit:x.unit==='m'?'m':'un',have:false})},
    'goods.have'(st,x){const i=st.goods.items.find(q=>q.id===x.id);if(!i)fail('Item não encontrado.');i.have=!i.have},
    'goods.remove'(st,x){const n=st.goods.items.length;st.goods.items=st.goods.items.filter(q=>q.id!==x.id);if(st.goods.items.length===n)fail('Item não encontrado.')},
    'goods.order'(st,x,env){const g=st.goods;if(!st.project.approvedAt)fail('Aprove o projeto antes de comprar.');if(g.orderedAt)fail('A compra já foi registrada.');if(!g.items.length)fail('Adicione os materiais antes.');const miss=g.items.filter(i=>!i.have);
      g.orderedAt=env.today;if(!miss.length){g.receivedAt=env.today;g.receivedBy=env.by||'';log(st,env,'Equipamentos separados do nosso estoque',true);notify(st,env,'materiais_entregues',{});return}
      const eta=day(x.eta,'prevista de chegada');if(eta<env.today)fail('A previsão não pode ser no passado.');g.eta=eta;g.supplier=S(x.supplier,120);g.amount=N(x.amount,'valor',1e9);log(st,env,'Equipamentos comprados, chegada prevista para '+br(eta),true);notify(st,env,'materiais_comprados',{due:eta})},
    'goods.ship'(st,x,env){const g=st.goods;if(!g.orderedAt||g.receivedAt)fail('Não há compra a caminho.');g.shippedAt=env.today;g.carrier=S(x.carrier,80);g.tracking=S(x.tracking,80);if(x.eta)g.eta=day(x.eta,'prevista');log(st,env,'Equipamentos a caminho',true);notify(st,env,'entrega_a_caminho',{due:g.eta})},
    'goods.receive'(st,x,env){const g=st.goods;if(!g.orderedAt)fail('Registre a compra antes.');if(g.receivedAt&&!g.issue)fail('O material já foi recebido.');const issue=S(x.issue,300);g.issue=issue;if(!g.receivedAt||!issue){g.receivedAt=env.today;g.receivedBy=S(x.by,100)||env.by||''}
      if(issue)log(st,env,'Problema na entrega: '+issue,false);else{log(st,env,'Equipamentos recebidos e conferidos',true);notify(st,env,'materiais_entregues',{})}},
    /* instalação */
    'work.schedule'(st,x,env){const w=st.work;if(w.finishedAt)fail('A instalação já foi concluída.');if(!st.project.approvedAt)fail('Aprove o projeto antes de marcar a instalação.');const again=!!w.date,date=day(x.date,'da instalação');if(date<env.today)fail('Escolha uma data a partir de hoje.');const n=N(x.days||1,'dias',60);if(!Number.isInteger(n)||n<1)fail('Informe quantos dias.');w.date=date;w.days=n;w.team=S(x.team,100);w.confirmed=false;w.ask='';w.route='';w.startedAt='';delete st.sent.instalacao_lembrete;
      log(st,env,(again?'Instalação remarcada para ':'Instalação marcada para ')+br(date),true);notify(st,env,'instalacao_agendada',{date,days:n})},
    'work.route'(st,x,env){const w=st.work;if(!w.date||w.finishedAt)fail('Marque a instalação antes.');if(!done(st).materiais)fail('Confira o recebimento do material antes.');if(!st.grid.approvedAt)fail('Aguarde o parecer aprovado da concessionária antes de iniciar a instalação.');if(w.route===env.today)fail('O cliente já foi avisado.');w.route=env.today;log(st,env,'Equipe a caminho',true);notify(st,env,'a_caminho',{})},
    'work.start'(st,x,env){const w=st.work;if(!w.date)fail('Marque a instalação antes.');if(w.startedAt||w.finishedAt)fail('A instalação já começou.');if(!st.project.approvedAt)fail('Aprove o projeto antes.');if(!done(st).materiais)fail('Confira o recebimento do material antes.');if(!st.grid.approvedAt)fail('Aguarde o parecer aprovado da concessionária antes de iniciar a instalação.');w.startedAt=env.today;log(st,env,'Instalação começou',true)},
    'work.check'(st,x,env){const w=st.work;if(w.finishedAt)fail('A instalação já foi concluída.');if(!w.startedAt)fail('Toque em Começar antes de marcar os itens.');if(!F().installChecks.some(q=>q.id===x.id))fail('Item desconhecido.');w.checks=w.checks.includes(x.id)?w.checks.filter(q=>q!==x.id):[...w.checks,x.id]},
    'work.save'(st,x){const w=st.work;if(w.finishedAt)fail('A instalação já foi concluída.');if('serial' in x)w.serial=S(x.serial,300);if('groundOhm' in x)w.groundOhm=N(x.groundOhm,'aterramento');if('testKw' in x)w.testKw=N(x.testKw,'potência no teste')},
    'work.finish'(st,x,env){const w=st.work;if(w.finishedAt)fail('A instalação já foi concluída.');if(!w.startedAt)fail('Comece a instalação antes.');const miss=workMissing(st,env);if(miss.length)fail('Falta: '+miss.join(', ')+'.');const sig=x.signature||'';if(sig&&(!/^data:image\/png;base64,[A-Za-z0-9+/=]+$/.test(sig)||sig.length>120000))fail('Assinatura inválida.');if(sig&&!S(x.signedBy,100))fail('Informe o nome de quem assinou.');w.signature=sig;w.signedBy=S(x.signedBy,100);w.finishedAt=env.today;log(st,env,'Instalação concluída',true);notify(st,env,'instalacao_concluida',{})},
    'work.reopen'(st,x,env){const w=st.work;if(!w.finishedAt)fail('A instalação ainda está aberta.');if(st.grid.inspectedAt)fail('A vistoria já foi aprovada.');w.finishedAt='';st.grid.askedAt='';st.grid.askDue='';delete st.grid.inspectionDate;delete st.grid.inspectionProtocol;log(st,env,'Instalação reaberta',false)},
    /* cliente e registro */
    'diary.add'(st,x,env){const text=S(x.text,600),files=(Array.isArray(x.files)?x.files:[]).map(q=>S(q,60)).filter(q=>(env.files||[]).some(z=>z.id===q)).slice(0,10);if(!text&&!files.length)fail('Escreva algo ou envie uma foto.');if(st.diary.length>=200)fail('Limite do diário atingido.');st.diary.push({id:id(st),day:env.today,by:env.by||'',text,files,client:!!x.client});if(x.client){log(st,env,text||'Fotos novas da obra',true);notify(st,env,'diario',{text})}},
    'diary.remove'(st,x){const n=st.diary.length;st.diary=st.diary.filter(q=>q.id!==x.id);if(st.diary.length===n)fail('Registro não encontrado.')},
    'ask.add'(st,x,env){openAsk(st,env,field(S(x.text,200)),x.kind==='arquivo'?'arquivo':'ok')},
    'ask.done'(st,x,env){const a=st.asks.find(q=>q.id===x.id);if(!a)fail('Item não encontrado.');if(a.doneAt)fail('Este item já foi resolvido.');a.doneAt=env.today;a.note=S(x.note,400);settled(st,a.text);const fx=st.visit.fixes.find(q=>q.text===a.text&&q.who==='cliente');if(fx)fx.done=true;log(st,env,(env.who==='client'?'Cliente resolveu: ':'Resolvido: ')+a.text,true)},
    'ask.remove'(st,x){const n=st.asks.length,a=st.asks.find(q=>q.id===x.id);if(a)settled(st,a.text);st.asks=st.asks.filter(q=>q.id!==x.id);if(st.asks.length===n)fail('Item não encontrado.')},
    'answer'(st,x,env){const q=st.questions.find(z=>z.id===x.id);if(!q)fail('Dúvida não encontrada.');q.answer=field(S(x.text,600));notify(st,env,'resposta',{text:q.answer});st.lastNews=env.today},
    'hold'(st,x,env){if(st.phase==='ligada')fail('A obra já foi concluída.');st.hold=field(S(x.reason,200));log(st,env,'Obra parada: '+st.hold,false)},
    'resume'(st,x,env){if(!st.hold)fail('A obra não está parada.');st.hold='';log(st,env,'Obra retomada',false)},
    'mute'(st){st.mute=!st.mute},
    /* manda o link da obra: na fila do WhatsApp oficial, ou já enviado quando sai pelo WhatsApp de quem clicou */
    'link.send'(st,x,env){if(!env.info.phone)fail('Cadastre o WhatsApp do cliente antes.');retire(st,'O link foi enviado de novo',q=>q.key==='inicio');const mute=st.mute,m=env.settings.msgs.inicio;st.mute=false;notify(st,{...env,settings:{...env.settings,msgs:{inicio:{...m,on:true}}}},'inicio',{});st.mute=mute;if(x.manual){const last=st.messages[st.messages.length-1];last.status='enviada';last.sentAt=env.now}log(st,env,'Link da obra enviado ao cliente',false)},
    'message.sent'(st,x,env){const m=st.messages.find(q=>q.id===x.id);if(!m)fail('Mensagem não encontrada.');m.status='enviada';m.sentAt=env.now;m.why=''},
    'message.drop'(st,x){const m=st.messages.find(q=>q.id===x.id);if(!m)fail('Mensagem não encontrada.');if(m.status!=='enviada'){m.status='desligada';m.why='Descartada'}}
  };
  /* o cliente só pode fazer isto, pelo link dele */
  const C={
    'visit.confirm'(st,x,env){if(done(st).visita||!st.visit.date)fail('Não há visita marcada.');st.visit.confirmed=true;st.visit.ask='';log(st,env,'Você confirmou a visita técnica',true)},
    'visit.other'(st,x,env){if(done(st).visita||!st.visit.date)fail('Não há visita marcada.');st.visit.ask=field(S(x.text,200));st.visit.confirmed=false;log(st,env,'Cliente pediu outro horário para a visita: '+st.visit.ask,false)},
    'work.confirm'(st,x,env){if(st.work.startedAt||!st.work.date)fail('Não há instalação marcada.');st.work.confirmed=true;st.work.ask='';log(st,env,'Você confirmou a instalação',true)},
    'work.other'(st,x,env){if(st.work.startedAt||!st.work.date)fail('Não há instalação marcada.');st.work.ask=field(S(x.text,200));st.work.confirmed=false;log(st,env,'Cliente pediu outra data para a instalação: '+st.work.ask,false)},
    'ask.done':A['ask.done'],
    'question'(st,x,env){if(st.questions.filter(q=>!q.answer).length>=5)fail('Já recebemos suas dúvidas e vamos responder em breve.');if(st.questions.length>=60)fail('Fale com a gente pelo WhatsApp.');st.questions.push({id:id(st),day:env.today,text:field(S(x.text,600)),answer:''});log(st,env,'Cliente enviou uma dúvida',false)},
    'rate'(st,x,env){if(st.phase!=='ligada')fail('A avaliação abre quando a usina for ligada.');const n=Number(x.stars);if(!Number.isInteger(n)||n<1||n>5)fail('Escolha de 1 a 5 estrelas.');st.rating={stars:n,text:S(x.text,600),day:env.today};log(st,env,'Cliente avaliou a obra: '+n+' de 5',false)}
  };
  function startProject(st,env){st.project.startedAt=st.project.startedAt||env.today;if(!env.settings.auto.startProject)return;if(!st.project.due)st.project.due=addDays(env.today,env.settings.days.projeto);if(!st.project.owner)st.project.owner=env.settings.owners.designer}
  function cables(st){const f=st.visit.fields,g=st.goods,put=(name,m)=>{if(m>0&&!g.orderedAt&&!g.items.some(i=>i.name===name))g.items.push({id:id(st),name,qty:m,unit:'m',have:false})};
    /* ida e volta do cabo solar e percurso do cabo CA, com 10% de folga */
    put('Cabo solar CC, vermelho e preto (estimado pela visita)',Math.ceil(Math.round(Number(f.distRoof||0)*220)/100));put('Cabo CA, percurso até o quadro (estimado pela visita)',Math.ceil(Math.round(Number(f.distPanel||0)*110)/100))}
  const FIELD=['visit.route','visit.save','visit.fix','visit.fixDone','visit.fixRemove','visit.finish','work.route','work.start','work.check','work.save','work.finish','diary.add','goods.receive'];

  function act(st,action,x,env){
    const table=env.who==='client'?C:A;
    if(!Object.hasOwn(table,action))fail('Ação não disponível.');
    if(env.role==='technician'&&!FIELD.includes(action))fail('Ação exclusiva da gestão.');
    if(env.role==='technician'&&action==='visit.finish'&&x&&x.force)fail('Só a gestão fecha a visita com itens faltando.');
    if(st.hold&&env.who!=='client'&&/^(visit|project|grid|goods|work)\./.test(action))fail('A obra está parada. Retome a obra para continuar.');
    table[action](st,x||{},env);
    return move(st,env);
  }
  function move(st,env){const p=phaseOf(st);if(p!==st.phase){st.phase=p;st.since=env.today}if(p!=='ligada')st.doneAt='';return st}

  /* obra criada na mão, sem venda no comercial: visita antes de fechar, cliente antigo, obra que já estava em andamento */
  function manual(x){
    x=x||{};const t=S(x.phone,30).replace(/\D/g,'').replace(/^0+/,'');if(t&&(t.length<10||t.length>15))fail('Confira o WhatsApp: falta o DDD ou algum número.');
    const name=S(x.name,120);if(!name)fail('Informe o nome do cliente.');
    const count=x.inverterCount;
    if(count!=null&&(!Number.isInteger(count)||count<1||count>2000))fail('Confira a quantidade de inversores.');
    return {...(count?{inverterCount:count}:{}),name,phone:t.length===10||t.length===11?'55'+t:t,email:S(x.email,120),address:S(x.address,200)||S(x.city,80),city:S(x.city,80),kwp:N(x.kwp,'potência')||0,panels:N(x.panels,'módulos')||'',module:S(x.module,120),inverter:S(x.inverter,120),phases:'',utility:S(x.utility,80),uc:S(x.uc,40),installation:'',holder:'',beneficiaries:0,units:[],leadId:S(x.leadId,60)};
  }
  const kit=i=>[...(i.panels?[{name:'Módulo '+(i.module||'solar'),qty:i.panels}]:[]),...(i.inverter?[{name:/inversor/i.test(i.inverter)?i.inverter:'Inversor '+i.inverter,qty:i.inverterCount||1}]:[])];
  function begin(env,start){
    if(!['visita','projeto','parecer','instalacao'].includes(start))fail('Escolha por onde a obra começa.');
    const st=create({...env,info:{...env.info,materials:kit(env.info)}}),T=env.today;st.before=[];
    if(start!=='visita'){st.visit.status='dispensada';st.visit.doneAt=T;st.visit.result='Feita antes de entrar aqui';st.before.push('visita');startProject(st,env)}
    if(start==='parecer'||start==='instalacao'){st.project.approvedAt=T;st.before.push('projeto')}
    if(start==='instalacao'){st.grid.sentAt=T;st.grid.approvedAt=T;st.goods.orderedAt=T;st.goods.receivedAt=T;st.before.push('parecer','materiais')}
    return move(st,env);
  }

  /* roda de tempos em tempos: lembretes e notícia de obra sem mudança */
  function tick(st,env){
    let n=0;const next=addDays(env.today,1),d=done(st);
    if(st.hold)return n;
    if(!d.visita&&st.visit.date===next&&!st.sent.visita_lembrete){st.sent.visita_lembrete=env.today;notify(st,env,'visita_lembrete',{date:next,time:st.visit.time});n++}
    if(!d.instalacao&&st.work.date===next&&!st.work.startedAt&&!st.sent.instalacao_lembrete){st.sent.instalacao_lembrete=env.today;notify(st,env,'instalacao_lembrete',{date:next});n++}
    for(const a of st.asks)if(!a.doneAt&&a.reminded<3&&diff(a.day,env.today)>=(a.reminded+1)*3){a.reminded++;notify(st,env,'pendencia_lembrete',{text:a.text});n++}
    const q=env.settings.quietDays;
    if(st.phase!=='ligada'&&q>0&&diff(st.lastNews,env.today)>=q){st.lastNews=env.today;const c=client(st,env);notify(st,env,'sem_novidade',{stage:F().phases.find(p=>p.id===st.phase).client,text:c.when?'Previsão: '+br(c.when)+'.':c.text});n++}
    return n;
  }

  /* obra que já existia antes desta versão: aproveita o que estava nos cadastros antigos */
  function adopt(st,env,old){
    const ok=(k,list)=>old[k]&&list.includes(old[k].status),e=old.engineering||{},h=old.homologations||{},i=old.installations||{};
    if(e.technicalOwner)st.project.owner=S(e.technicalOwner,100);if(isDay(e.deadline))st.project.due=e.deadline;if(e.art)st.project.art.number=S(e.art,40);if(e.strings)st.project.strings=S(e.strings,300);if(e.protections)st.project.protections=S(e.protections,300);if(e.notes)st.project.notes=S(e.notes,1500);
    if(h.utility||e.utility)st.grid.utility=S(h.utility||e.utility,80);
    const working=ok('engineering',['Em elaboração','Em análise','Aprovado','Concluído']),ready=ok('engineering',['Aprovado','Concluído']);
    if(working){st.visit.status='dispensada';st.visit.doneAt=env.today;st.visit.result='Feita antes desta versão';st.project.startedAt=env.today}
    if(ready)st.project.approvedAt=env.today;
    if(ready&&h.protocol&&isDay(h.submitted)){st.grid.protocol=S(h.protocol,60);st.grid.sentAt=h.submitted;st.grid.due=addDays(h.submitted,env.settings.days.parecer);st.grid.rounds=[{n:1,protocol:st.grid.protocol,sentAt:h.submitted,reason:'',note:'',rejectedAt:''}];if(isDay(h.approved))st.grid.approvedAt=h.approved}
    if(ready&&old.received){st.goods.orderedAt=env.today;st.goods.receivedAt=env.today}
    if(ready&&isDay(i.start)&&!ok('installations',['Cancelada'])){st.work.date=i.start;st.work.team=S(i.owner,100)}
    if(ok('installations',['Concluída','Concluído'])&&ready){st.goods.orderedAt=st.goods.orderedAt||env.today;st.goods.receivedAt=st.goods.receivedAt||env.today;st.work.startedAt=isDay(i.start)?i.start:env.today;st.work.finishedAt=env.today;
      if(st.grid.approvedAt&&isDay(h.inspection)){st.grid.askedAt=h.inspection;st.grid.askDue=h.inspection;st.grid.inspectedAt=h.inspection;if(isDay(h.meterChange)){st.grid.meterAt=h.meterChange;st.doneAt=h.meterChange}}}
    st.phase=phaseOf(st);st.since=env.today;st.messages=st.messages.slice(0,1);if(working)st.messages=[];return st;
  }

  function gridStatus(o){
    const g=o.grid,d=o.view.done;
    if(g.meterAt)return 'concluida';
    if(g.approvedAt){
      if(g.inspectedAt)return 'medidor';
      if(!d.instalacao)return 'instalacao';
      if(g.askedAt)return 'vistoria';
      return g.inspectionPending?'ajusteVistoria':'pedirVistoria';
    }
    if(g.rejected)return 'ajuste';
    if(g.sentAt)return 'analise';
    if(d.projeto)return 'enviar';
    if(d.visita)return 'documentos';
    return '';
  }
  const api={gridStatus,EngError,settings,create,begin,manual,adopt,act,tick,view,client,forecast,phaseOf,done,first,addDays,addWork,diff,br,FIELD};
  if(typeof module==='object'&&module.exports)module.exports=api;else root.EngCore=api;
})(typeof self!=='undefined'?self:globalThis);
