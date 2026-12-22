/* Inteligência e crescimento V900: contas e regras, sem tela e sem rede.
   Usado por growth-ui.js, growth-map.js e growth-demo.js. Os testes rodam em tests/growth_core_check.js. */
(function(root){
  const norm=s=>String(s??'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().trim();
  const digits=s=>String(s??'').replace(/\D/g,'');
  const n0=v=>Number.isFinite(Number(v))?Number(v):0;
  const day=v=>String(v||'').slice(0,10);
  const toUTC=d=>Date.UTC(+d.slice(0,4),+d.slice(5,7)-1,+d.slice(8,10));
  const diff=(a,b)=>Math.round((toUTC(b)-toUTC(a))/864e5);
  const addDays=(d,n)=>new Date(toUTC(d)+n*864e5).toISOString().slice(0,10);
  /* data e hora do servidor vêm em UTC: vira o dia de Brasília */
  const localDay=v=>{const s=String(v||'');if(s.length<=10)return s;const t=Date.parse(/Z|[+-]\d\d:\d\d$/.test(s)?s:s+'Z');return Number.isNaN(t)?s.slice(0,10):new Date(t-3*36e5).toISOString().slice(0,10)};
  const plural=(n,a,b)=>n+' '+(n===1?a:b);
  const phone55=v=>{const n=digits(v).replace(/^0+/,'');return n.length===10||n.length===11?'55'+n:n.length>=12&&n.length<=15?n:''};

  /* ---------- prospecção: o que procurar no mapa ---------- */
  const KINDS=[
    {id:'mercado',label:'Mercados',segment:'Supermercados',tags:[['shop','supermarket|convenience|wholesale']],why:'Refrigeração ligada o dia inteiro.'},
    {id:'padaria',label:'Padarias',segment:'Padarias',tags:[['shop','bakery']],why:'Forno e refrigeração desde cedo.'},
    {id:'industria',label:'Indústrias',segment:'Indústrias',tags:[['man_made','works'],['industrial','.'],['craft','blacksmith|brewery|cabinet_maker|carpenter|joiner|metal_construction|sawmill|stonemason|window_construction'],['building','industrial|warehouse']],why:'Máquinas em horário de sol e telhado grande.'},
    {id:'academia',label:'Academias',segment:'Academias',tags:[['leisure','fitness_centre|sports_centre']],why:'Ar condicionado por muitas horas.'},
    {id:'hotel',label:'Hotéis',segment:'Hotéis e pousadas',tags:[['tourism','hotel|guest_house|hostel|motel']],why:'Ar condicionado, chuveiro e lavanderia.'},
    {id:'restaurante',label:'Restaurantes',segment:'Restaurantes',tags:[['amenity','restaurant|fast_food']],why:'Cozinha e câmara fria no almoço.'},
    {id:'clinica',label:'Clínicas',segment:'Clínicas',tags:[['amenity','clinic|hospital|dentist|doctors'],['healthcare','clinic|hospital|dentist|laboratory']],why:'Climatização em horário comercial.'},
    {id:'escola',label:'Escolas',segment:'Escolas',tags:[['amenity','school|college|kindergarten|university']],why:'Telhado grande e uso durante o dia.'},
    {id:'posto',label:'Postos',segment:'Postos de combustível',tags:[['amenity','fuel']],why:'Aberto o dia todo, com loja refrigerada.'},
    {id:'farmacia',label:'Farmácias',segment:'Farmácias',tags:[['amenity','pharmacy']],why:'Ar condicionado o dia todo.'},
    {id:'telhado',label:'Telhados grandes',segment:'Outros',roofs:true,why:'Pelo menos 600 m² de telhado visto de cima.'}
  ];
  const HOUSES='house|detached|semidetached_house|terrace|bungalow|residential|hut|cabin|shed|garage|garages|roof|ruins|construction|cathedral|chapel|farm|stable';
  const NOT=new RegExp('^('+HOUSES+')$'),MIN_ROOF=600;
  const box=b=>b.map(x=>Number(x).toFixed(5)).join(',');
  function query(kind,b){
    if(kind.roofs)return `[out:json][timeout:20];way["building"](${box(b)})(if:length()>100);out geom 700;`;
    /* valor exato em cada linha: com expressão regular o servidor público varre a América do Sul inteira e estoura o tempo */
    const terms=kind.tags.flatMap(([k,v])=>v==='.'?[`["${k}"]`]:v.split('|').map(x=>`["${k}"="${x}"]`)).map(x=>`nwr${x}["name"](${box(b)});`).join('');
    return `[out:json][timeout:20];(${terms})->.p;.p out geom 120;node.p->.n;way(around.n:12)["building"];out geom 250;`;
  }
  /* área do contorno do prédio em m² */
  function area(ring){
    if(!ring||ring.length<4)return 0;
    const la=ring[0].lat*Math.PI/180,kx=111320*Math.cos(la),ky=110574;let s=0;
    for(let i=0;i<ring.length-1;i++)s+=(ring[i].lon*kx)*(ring[i+1].lat*ky)-(ring[i+1].lon*kx)*(ring[i].lat*ky);
    return Math.abs(s/2);
  }
  function inside(p,ring){let c=false;for(let i=0,j=ring.length-1;i<ring.length;j=i++){const a=ring[i],b=ring[j];if((a.lat>p.lat)!==(b.lat>p.lat)&&p.lon<(b.lon-a.lon)*(p.lat-a.lat)/(b.lat-a.lat)+a.lon)c=!c}return c}
  const ringOf=e=>e.type==='way'?e.geometry:(e.members||[]).filter(m=>m.role==='outer'&&m.geometry).sort((a,b)=>b.geometry.length-a.geometry.length)[0]?.geometry;
  const mid=g=>{const la=g.map(p=>p.lat),lo=g.map(p=>p.lon);return {lat:(Math.min(...la)+Math.max(...la))/2,lon:(Math.min(...lo)+Math.max(...lo))/2}};
  const BUILD={industrial:'Galpão industrial',warehouse:'Galpão',retail:'Loja',commercial:'Prédio comercial',apartments:'Condomínio',school:'Escola',university:'Universidade',hospital:'Hospital',supermarket:'Supermercado',hotel:'Hotel',office:'Escritório',public:'Prédio público',civic:'Prédio público',sports_centre:'Ginásio',sports_hall:'Ginásio',hangar:'Hangar'};
  function parse(raw,kind,b){
    const els=(raw&&raw.elements)||[],inBox=p=>p.lat>=b[0]&&p.lat<=b[2]&&p.lon>=b[1]&&p.lon<=b[3];
    const hit=t=>!kind.roofs&&t.name&&kind.tags.some(([k,v])=>t[k]&&(v==='.'||new RegExp('^('+v+')$').test(t[k])));
    const rings=els.filter(e=>e.type==='way'&&e.tags?.building&&e.geometry).map(e=>({ring:e.geometry,area:area(e.geometry),id:e.id,t:e.tags}));
    const words=s=>norm(s).split(/[^a-z0-9]+/).filter(w=>w.length>3&&!/^(super|mercado|mercadinho|supermercado|loja|shopping|center|centro)$/.test(w)),alike=(a,b)=>{const y=words(b);return words(a).some(w=>y.includes(w))};
    const out=[],byWay=new Map();
    /* primeiro os prédios, depois os pontos: o mesmo mercado costuma estar marcado dos dois jeitos */
    for(const e of [...els].sort((x,y)=>(x.type==='node')-(y.type==='node'))){
      const t=e.tags||{},ring=e.type==='node'?null:ringOf(e);
      if(kind.roofs?!(e.type==='way'&&ring):!hit(t))continue;
      if(kind.roofs&&NOT.test(t.building))continue;
      const p=e.type==='node'?{lat:e.lat,lon:e.lon}:ring?mid(ring):null;if(!p||!inBox(p))continue;
      let roof=0,within='',host=null;if(ring&&(t.building||kind.roofs))roof=area(ring);else{host=rings.filter(r=>inside(p,r.ring)).sort((x,y)=>x.area-y.area)[0];roof=host?.area||0;
        /* loja dentro de shopping ou galeria: o telhado é do prédio, não dela */
        if(host&&((host.t.name&&!alike(host.t.name,t.name||''))||host.t.shop==='mall'||/^(mall|apartments|residential)$/.test(host.t.building))){within=host.t.name||(host.t.building==='apartments'||host.t.building==='residential'?'um edifício':'um shopping');roof=0}}
      if(kind.roofs&&roof<MIN_ROOF)continue;
      const street=[[t['addr:street'],t['addr:housenumber']].filter(Boolean).join(', '),t['addr:suburb']].filter(Boolean).join(' - '),address=[street,within?'dentro de '+within:''].filter(Boolean).join(', ').replace(/^d/,'D');
      const name=String(t.name||(kind.roofs?(BUILD[t.building]||'Prédio sem nome'):'')).replace(/^\d{3,6}\s+(?=\D)/,'').trim();if(!name||/^\d+$/.test(name))continue;
      const twin=host&&byWay.get(host.id);if(twin&&alike(twin.name,name)){if(address&&(!twin.address||(/\d/.test(address)&&!/\d/.test(twin.address))))twin.address=address.slice(0,250);continue}
      if(t.name){const same=out.find(o=>!o.unnamed&&norm(o.name)===norm(name)&&km(o,p)<0.3);if(same){if(!same.roof&&!/entro de /.test(same.address)&&!within)same.roof=Math.round(roof);if(!same.address)same.address=address.slice(0,250);continue}}
      const row={osm:e.type+'/'+e.id,name:name.slice(0,180),unnamed:!t.name,segment:(kind.roofs&&KINDS.find(k=>!k.roofs&&k.tags.some(([a,v])=>t[a]&&(v==='.'||v.split('|').includes(t[a]))))||kind).segment,kind:kind.id,address:address.slice(0,250),phone:String(t['contact:phone']||t.phone||t['contact:whatsapp']||'').split(';')[0].slice(0,40),website:/^https?:\/\//.test(t.website||t['contact:website']||'')?(t.website||t['contact:website']).slice(0,500):'',lat:+p.lat.toFixed(6),lon:+p.lon.toFixed(6),roof:Math.round(roof)};out.push(row);if(e.type==='way')byWay.set(e.id,row);else if(host&&!within&&!twin)byWay.set(host.id,row);
    }
    return out.sort((x,y)=>y.roof-x.roof||x.name.localeCompare(y.name)).slice(0,60);
  }
  const UFS={acre:'AC',alagoas:'AL',amapa:'AP',amazonas:'AM',bahia:'BA',ceara:'CE','distrito federal':'DF','espirito santo':'ES',goias:'GO',maranhao:'MA','mato grosso':'MT','mato grosso do sul':'MS','minas gerais':'MG',para:'PA',paraiba:'PB',parana:'PR',pernambuco:'PE',piaui:'PI','rio de janeiro':'RJ','rio grande do norte':'RN','rio grande do sul':'RS',rondonia:'RO',roraima:'RR','santa catarina':'SC','sao paulo':'SP',sergipe:'SE',tocantins:'TO'};
  /* metade do telhado aproveitada, 4,5 m² por kWp. É só para comparar um lugar com o outro. */
  const roofKwp=m2=>Math.round(m2*0.5/4.5);

  /* ---------- rota ---------- */
  function km(a,b){const R=6371,r=Math.PI/180,x=Math.sin((b.lat-a.lat)*r/2)**2+Math.cos(a.lat*r)*Math.cos(b.lat*r)*Math.sin((b.lon-a.lon)*r/2)**2;return 2*R*Math.asin(Math.sqrt(x))}
  const hasPoint=p=>Number.isFinite(p?.lat)&&Number.isFinite(p?.lon)&&!(p.lat===0&&p.lon===0);
  const total=(list,start)=>{let s=0,prev=start;for(const p of list){if(!hasPoint(p))continue;if(prev)s+=km(prev,p);prev=p}return s};
  function best(stops,start){
    const pts=stops.filter(hasPoint),rest=stops.filter(p=>!hasPoint(p));if(pts.length<2)return [...pts,...rest];
    const run=first=>{const left=pts.slice(),out=[];let cur=start;if(!cur){out.push(left.splice(first,1)[0]);cur=out[0]}while(left.length){let k=0;for(let i=1;i<left.length;i++)if(km(cur,left[i])<km(cur,left[k]))k=i;cur=left.splice(k,1)[0];out.push(cur)}
      for(let again=true,g=0;again&&g<40;g++){again=false;for(let i=0;i<out.length-1;i++)for(let j=i+1;j<out.length;j++){const alt=[...out.slice(0,i),...out.slice(i,j+1).reverse(),...out.slice(j+1)];if(total(alt,start)+1e-9<total(out,start)){out.splice(0,out.length,...alt);again=true}}}return out};
    let win=run(0);if(!start)for(let i=1;i<Math.min(pts.length,12);i++){const r=run(i);if(total(r)<total(win)-1e-9)win=r}
    return [...win,...rest];
  }
  const at=p=>hasPoint(p)?p.lat+','+p.lon:[p.address,p.city,p.uf].filter(Boolean).join(', ');
  /* o Google aceita 3 paradas no meio do caminho no navegador do celular e 9 no computador */
  function routeLinks(stops,mobile){
    const max=mobile?4:10,list=stops.filter(p=>at(p)),out=[];
    for(let i=0;i<list.length;i+=max){const part=list.slice(i,i+max),prev=i?list[i-1]:null,end=part[part.length-1],way=part.slice(0,-1);
      out.push({from:i+1,to:i+part.length,url:'https://www.google.com/maps/dir/?api=1&travelmode=driving'+(prev?'&origin='+encodeURIComponent(at(prev)):'')+'&destination='+encodeURIComponent(at(end))+(way.length?'&waypoints='+encodeURIComponent(way.map(at).join('|')):'')})}
    return out;
  }
  const satellite=p=>`https://www.google.com/maps/@?api=1&map_action=map&center=${p.lat}%2C${p.lon}&zoom=19&basemap=satellite`;
  const street=p=>`https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=${p.lat}%2C${p.lon}`;
  const OUTCOMES={interessado:'Tem interesse',voltar:'Pediu para voltar',ausente:'Responsável não estava',sem_interesse:'Sem interesse'};
  const nextWork=d=>{let x=addDays(d,1);while([0,6].includes(new Date(toUTC(x)).getUTCDay()))x=addDays(x,1);return x};
  /* o mesmo que growth.py faz ao registrar a visita. Devolve o lugar atualizado e, se houve interesse, o lead. */
  function visit(p,b,env){
    const o=b.outcome;if(!OUTCOMES[o])throw Error('Escolha o que aconteceu na visita.');
    if(p.leadId)throw Error('Este lugar já está no funil.');
    if((o==='voltar'||o==='ausente')&&!(day(b.nextDate)>=env.today))throw Error('Escolha o dia da volta, de hoje em diante.');
    if(o==='interessado'&&!String(b.person||'').trim()&&!digits(b.phone||p.phone))throw Error('Informe com quem falou ou um telefone.');
    const q=structuredClone(p),next=o==='sem_interesse'?'':day(b.nextDate);
    q.contactHistory=[...(q.contactHistory||[]),{channel:'Visita',outcome:OUTCOMES[o],note:String(b.note||'').slice(0,1000),person:String(b.person||'').slice(0,120),bill:n0(b.bill),at:env.now,by:env.by}].slice(-100);
    q.lastContact=env.now;q.nextDate=next;if(b.phone)q.phone=String(b.phone).slice(0,40);if(b.person)q.person=String(b.person).slice(0,120);if(n0(b.bill))q.bill=n0(b.bill);
    q.visit=o==='voltar'||o==='ausente'?{date:next,by:env.by,order:999}:null;
    q.status=o==='interessado'?'Convertido':o==='sem_interesse'?'Arquivado':'Abordado';
    const lead=o!=='interessado'?null:{name:p.name,phone:q.phone||'',city:p.city||'',state:p.uf||'',address:p.address||'',cnpj:p.cnpj||'',source:'Prospecção',owner:env.by,stage:'Proposta',leadBoard:'converted',pipelinePhase:'initial',next_contact:next,notes:leadNotes(q,b),...(hasPoint(p)?{latitude:p.lat,longitude:p.lon}:{})};
    return {place:q,lead};
  }
  const leadNotes=(p,b)=>[p.person&&'Falar com '+p.person+'.',p.bill&&'Conta de luz informada na visita: R$ '+Math.round(p.bill).toLocaleString('pt-BR')+' por mês.',p.roof&&'Telhado visto no mapa: cerca de '+p.roof.toLocaleString('pt-BR')+' m².',b.note].filter(Boolean).join(' ');

  /* ---------- leitura do CRM para a IA ---------- */
  const WON=['fechado','ganho','venda fechada'],won=l=>WON.includes(norm(l.stage)),lost=l=>norm(l.stage)==='perdido',open=l=>!won(l)&&!lost(l);
  const taskOpen=t=>!(t.done===true||['true','sim','1'].includes(norm(t.done))||/conclu|cancel|feit/.test(norm(t.status)));
  const pending=t=>!/pago|paga|recebid|cancel|liquid/.test(norm(t.status))&&!t.settledOn;
  function touch(l){const c=/^\d+$/.test(String(l.lastContactAt||''))?new Date(+l.lastContactAt).toISOString():l.lastContactAt;return localDay([c,l.updated,l.created].filter(Boolean).sort((a,b)=>Date.parse(b)-Date.parse(a))[0])}
  const priceOf=(l,quotes)=>n0(l.value)||Math.max(0,...(quotes||[]).map(q=>n0(q.price)));
  function index(db){
    const quotes={};for(const p of db.proposals||[])if(p.leadId)(quotes[p.leadId]??=[]).push(p);
    return (db.leads||[]).map(l=>{const q=quotes[l.id]||[];return {l,q,value:priceOf(l,q),idle:Math.max(0,diff(touch(l)||db.today,db.today)),next:day(l.next_contact),quoted:q.length>0||l.pipelinePhase==='sent'}});
  }
  const lead=(x,why,extra={})=>({type:'lead',id:x.l.id,name:x.l.name,phone:x.l.phone||'',value:x.value,why,owner:x.l.owner||'',msg:x.quoted?'proposta':'primeiro',...extra});
  function situation(x,today){
    if(x.next&&x.next<today)return {s:120+Math.min(30,diff(x.next,today)),why:'O retorno era '+(diff(x.next,today)===1?'ontem':'há '+diff(x.next,today)+' dias')};
    if(x.next===today)return {s:115,why:'Retorno marcado para hoje'};
    if(x.next)return null;
    if(!x.quoted&&norm(x.l.stage)==='novo lead'&&!x.l.lastContactAt&&x.idle>=1)return {s:95+Math.min(10,x.idle),why:'Chegou há '+plural(x.idle,'dia','dias')+' e ninguém falou ainda'};
    if(x.quoted&&x.idle>=3)return {s:80+Math.min(15,x.idle),why:'Proposta sem resposta há '+x.idle+' dias'};
    return null;
  }
  const ASK={
    /* a lista do dia mora em Tarefas: aqui só aponta para lá */
    hoje:{q:'O que eu faço hoje?',hidden:true,words:'primeiro hoje prioridade prioridades agora comecar dia fazer faco ligar tarefa tarefas',run:()=>({text:'A sua lista do dia fica em Tarefas, já na ordem do que mais importa.',rows:[{type:'today',id:'today',name:'Tarefas',why:'Retornos, propostas sem resposta, visitas e o que você anotou'}]})},
    esfriando:{q:'Quais vendas estão esfriando?',words:'esfriando parada paradas parado parados frio perder resposta proposta propostas sem retorno follow',run(db){
      const rows=index(db).filter(x=>open(x.l)&&x.idle>=7&&!(x.next>=db.today)).sort((a,b)=>b.value-a.value||b.idle-a.idle),sum=rows.reduce((s,x)=>s+x.value,0);
      return {text:rows.length?`${plural(rows.length,'negociação parada','negociações paradas')} há uma semana ou mais${sum?', somando '+brl(sum):''}.`:'Nenhuma negociação está parada há mais de uma semana.',rows:rows.slice(0,8).map(x=>lead(x,(x.quoted?'Proposta enviada, ':'Sem proposta, ')+'sem contato há '+x.idle+' dias'))};
    }},
    mes:{q:'Como está o mês?',words:'mes vendas vendi vendeu faturamento numero numeros resultado meta conversao comparado',run(db){
      const T=db.today,start=T.slice(0,8)+'01',ps=addDays(start,-1).slice(0,8)+'01',pe=[addDays(ps,diff(start,T)),addDays(start,-1)].sort()[0],inn=(d,a,b)=>d>=a&&d<=b;
      const all=index(db),count=(a,b)=>{const leads=all.filter(x=>inn(localDay(x.l.created),a,b)).length,quotes=(db.proposals||[]).filter(p=>inn(localDay(p.created),a,b)).length,sold=all.filter(x=>won(x.l)&&inn(soldDay(x),a,b));return {leads,quotes,sold:sold.length,value:sold.reduce((s,x)=>s+x.value,0)}};
      const now=count(start,T),was=count(ps,pe),cmp=(a,b,m)=>({now:a,was:b,money:!!m});
      return {text:now.sold?`${plural(now.sold,'venda','vendas')} até agora, ${brl(now.value)}.`:'Ainda sem venda fechada neste mês.',compare:{label:'mesmos dias do mês passado',items:[['Leads que chegaram',cmp(now.leads,was.leads)],['Propostas feitas',cmp(now.quotes,was.quotes)],['Vendas',cmp(now.sold,was.sold)],['Valor vendido',cmp(now.value,was.value,true)]]},rows:[]};
    }},
    equipe:{q:'Quem da equipe precisa de ajuda?',words:'equipe vendedor vendedores time ajuda responsavel quem',manager:true,run(db){
      const by={};for(const x of index(db)){const k=x.l.owner||'Sem responsável',o=by[k]??={name:k,open:0,late:0,idle:0,sold:0};if(won(x.l)){if(soldDay(x).slice(0,7)===db.today.slice(0,7))o.sold++;continue}if(lost(x.l))continue;o.open++;if(x.next&&x.next<db.today)o.late++;else if(!x.next&&x.idle>=7)o.idle++}
      const rows=Object.values(by).filter(o=>o.open||o.sold).sort((a,b)=>(b.late*2+b.idle)-(a.late*2+a.idle));const worst=rows.find(o=>o.late+o.idle);
      return {text:!rows.length?'Ainda não há negociação com responsável.':worst?.name==='Sem responsável'?`${plural(worst.late+worst.idle,'cliente sem retorno não tem','clientes sem retorno não têm')} responsável.`:worst?`${worst.name} tem ${plural(worst.late+worst.idle,'cliente','clientes')} sem retorno.`:'Todos estão com os retornos em dia.',rows:rows.slice(0,8).map(o=>({type:'person',id:o.name,name:o.name,why:[plural(o.open,'negociação aberta','negociações abertas'),o.late&&plural(o.late,'retorno atrasado','retornos atrasados'),o.idle&&plural(o.idle,'parada','paradas'),o.sold&&plural(o.sold,'venda no mês','vendas no mês')].filter(Boolean).join(', ')}))};
    }},
    obras:{q:'O que está travado na engenharia?',words:'engenharia obra obras instalacao homologacao travado atrasada projeto visita',manager:true,run(db){
      const list=(db.obras||[]).filter(o=>o.view&&o.view.phase!=='ligada'),late=list.filter(o=>o.view.late||o.view.hold).sort((a,b)=>n0(b.view.lateDays)-n0(a.view.lateDays));
      return {text:!list.length?'Nenhuma obra em andamento.':late.length?`${plural(late.length,'obra pede','obras pedem')} atenção, de ${list.length} em andamento.`:`${plural(list.length,'obra em andamento','obras em andamento')}, todas no prazo.`,rows:late.slice(0,8).map(o=>({type:'obra',id:o.id,name:o.name,why:o.view.hold?'Obra parada':(o.view.next?.text||'Etapa atrasada')+(o.view.lateDays?', atrasado '+plural(o.view.lateDays,'dia','dias'):'')}))};
    }},
    contas:{q:'O que vence nos próximos 7 dias?',words:'vence vencem conta contas pagar receber boleto financeiro dinheiro caixa semana',manager:true,run(db){
      const T=db.today,E=addDays(T,7),list=(db.transactions||[]).filter(t=>pending(t)&&day(t.due)&&day(t.due)<=E).sort((a,b)=>day(a.due).localeCompare(day(b.due))),inc=t=>norm(t.type)==='entrada',sum=f=>list.filter(f).reduce((s,t)=>s+n0(t.amount),0);
      return {text:list.length?`${brl(sum(inc))} para receber e ${brl(sum(t=>!inc(t)))} para pagar até ${E.slice(8)}/${E.slice(5,7)}, contando o que já venceu.`:'Nada vence nos próximos 7 dias.',rows:list.slice(0,8).map(t=>({type:'money',id:t.id,name:t.name,value:n0(t.amount),why:(inc(t)?'Receber':'Pagar')+(day(t.due)<T?', venceu há '+plural(diff(day(t.due),T),'dia','dias'):day(t.due)===T?' hoje':' em '+day(t.due).slice(8)+'/'+day(t.due).slice(5,7))}))};
    }}
  };
  const soldDay=x=>localDay(x.q.map(q=>q.soldAt||q.approvedAt||'').filter(Boolean).sort().pop()||x.l.soldAt||x.l.updated||x.l.created);
  const brl=v=>'R$ '+Math.round(n0(v)).toLocaleString('pt-BR');
  /* pergunta digitada que já tem conta pronta: responde sem IA, só quando duas palavras batem */
  function match(text,allowed){
    const w=new Set(norm(text).split(/[^a-z0-9]+/).filter(x=>x.length>2));let win=null;
    for(const k of allowed){const hits=[...new Set(ASK[k].words.split(' '))].filter(x=>w.has(x)).length;if(hits>=2&&(!win||hits>win.hits))win={k,hits}}
    return win?.k||'';
  }
  /* o que vai para a IA: números e situações, com código no lugar de cada nome. Telefone, e-mail e endereço nunca entram. */
  function facts(db,limit=7000){
    const T=db.today,map={},put=(p,x)=>{const ref=p+(Object.keys(map).filter(k=>k[0]===p).length+1);map[ref]=x;return ref};
    const all=index(db),score=x=>(situation(x,T)?.s||0)+x.value/5000,openL=all.filter(x=>open(x.l)).sort((a,b)=>score(b)-score(a));
    const people={};const who=n=>n?people[n]??=put('V',{type:'person',id:n,name:n}):'';
    const M=ASK.mes.run(db).compare.items.map(([k,v])=>k+': '+v.now+' (mês passado '+v.was+')').join('; ');
    const out={hoje:T,mes:M,totais:{abertos:openL.length,valor_aberto:Math.round(openL.reduce((s,x)=>s+x.value,0)),vendidos:all.filter(x=>won(x.l)).length,perdidos:all.filter(x=>lost(x.l)).length},
      clientes:openL.slice(0,30).map(x=>({ref:put('C',lead(x,situation(x,T)?.why||'')),etapa:x.l.stage||'',valor:Math.round(x.value),dias_sem_contato:x.idle,proximo_contato:x.next,proposta:x.quoted,origem:x.l.source||'',kwp:n0(x.l.kwp)||undefined,vendedor:who(x.l.owner)})),
      tarefas:(db.tasks||[]).filter(taskOpen).sort((a,b)=>(day(a.due)||'9').localeCompare(day(b.due)||'9')).slice(0,12).map(t=>({ref:put('T',{type:'task',id:t.id,name:t.title||t.name||'Tarefa',why:''}),prazo:day(t.due),prioridade:t.priority||''})),
      obras:(db.obras||[]).filter(o=>o.view&&o.view.phase!=='ligada').slice(0,12).map(o=>({ref:put('O',{type:'obra',id:o.id,name:o.name,why:o.view.next?.text||''}),etapa:o.view.phase,atrasada:!!o.view.late,proximo_passo:o.view.next?.text||''})),
      ...(db.transactions?{financeiro_7_dias:ASK.contas.run(db).text}:{}),
      prospeccao:{para_visitar:(db.prospects||[]).filter(p=>p.visit?.date>=T&&!p.leadId).length,viraram_lead:(db.prospects||[]).filter(p=>p.leadId).length}};
    let text=JSON.stringify(out);while(text.length>limit&&(out.clientes.length>5||out.tarefas.length||out.obras.length)){if(out.obras.length>4)out.obras.pop();else if(out.tarefas.length>3)out.tarefas.pop();else out.clientes.pop();text=JSON.stringify(out)}
    return {text,map};
  }
  const rx=s=>s.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
  /* troca nomes do CRM por código antes de sair, e volta o nome quando a resposta chega */
  function mask(text,map){
    let out=String(text||'');const list=Object.entries(map).filter(([,x])=>x.name&&x.name.length>2&&['lead','person','obra'].includes(x.type)).sort((a,b)=>b[1].name.length-a[1].name.length);
    for(const [ref,x] of list)out=out.replace(new RegExp('(^|[^\\p{L}])'+rx(x.name)+'(?![\\p{L}])','giu'),(m,p)=>p+ref);
    for(const [ref,x] of list){const f=x.name.split(/\s+/)[0];if(f.length>3&&list.filter(([,y])=>y.name.split(/\s+/)[0]===f).length===1)out=out.replace(new RegExp('(^|[^\\p{L}])'+rx(f)+'(?![\\p{L}])','giu'),(m,p)=>p+ref)}
    return out.replace(/[\w.+-]+@[\w-]+\.[\w.]+/g,'[e-mail]').replace(/\(?\d{2}\)?[\s.-]?9?\d{4}[\s.-]?\d{4}\b/g,'[telefone]').replace(/\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b/g,'[CPF]');
  }
  const unmask=(text,map)=>String(text||'').replace(/\[?\b([CVTO]\d{1,3})\b\]?/g,(m,r)=>map[r]?map[r].name:m);

  /* ---------- mensagens prontas ---------- */
  const first=n=>{const w=String(n||'').trim().split(/\s+/);return (/^(seu|dona|sr\.?|sra\.?|dr\.?|dra\.?)$/i.test(w[0])&&w[1]?w[0]+' '+w[1]:w[0])||''};
  /* empresa não tem primeiro nome: "Oi, Padaria!" fica estranho */
  const FIRMA=/^(academia|atacado|atacad|auto|bar|cafe|casa|clinica|colegio|comercial|condominio|construtora|distribuidora|empresa|escola|farmacia|fazenda|galpao|grupo|hiper|hospital|hotel|igreja|industria|instituto|laboratorio|lanchonete|loja|mercadinho|mercado|mercearia|motel|oficina|padaria|panificadora|pizzaria|posto|pousada|predio|restaurante|shopping|sitio|super|supermercado)/;
  const hi=n=>FIRMA.test(norm(n))||/\b(ltda|s\/?a|me|eireli|epp)\.?$/i.test(String(n||''))?'Oi, tudo bem':'Oi, '+first(n);
  const TEXTS={
    primeiro:(x,me,co)=>`${hi(x.name)}! Aqui é ${me}, da ${co}. Recebi seu interesse em energia solar. Posso te mostrar quanto dá para economizar na sua conta? Se puder, me manda uma foto da última conta de luz.`,
    proposta:(x,me,co)=>`${hi(x.name)}! Aqui é ${me}, da ${co}. Conseguiu ver a proposta de energia solar? Se ficou alguma dúvida de valor, prazo ou pagamento, eu te explico agora.`
  };
  const message=(x,me,company)=>TEXTS[x.msg==='proposta'?'proposta':'primeiro'](x,first(me)||'a equipe',company||'nossa empresa');

  /* ---------- marketing ---------- */
  const WHERE=[['Instagram','Instagram'],['Facebook','Facebook'],['Google Ads','Google'],['WhatsApp','WhatsApp'],['Site','Site'],['Panfleto','Panfleto ou cartaz'],['Evento','Evento ou feira'],['Rádio','Rádio ou carro de som'],['Outro','Outro']];
  const DIGITAL=['Instagram','Facebook','Google Ads','WhatsApp','Site'];
  const leadSource=c=>DIGITAL.includes(c?.source)?c.source:'Landing page';
  function origins(db,since){
    const cap={};for(const c of db.captures||[])cap[c.leadId]=c.campaignId;
    const camp=Object.fromEntries((db.campaigns||[]).map(c=>[c.id,{id:c.id,name:c.name,where:c.source||'',spend:n0(c.budget),campaign:c,on:norm(c.status)!=='encerrada',people:0,quoted:0,sold:0,value:0}])),other={};
    for(const x of index(db)){
      if(since&&localDay(x.l.created)<since)continue;
      const c=camp[cap[x.l.id]],k=String(x.l.source||'').trim()||'Sem origem informada',o=c||(other[norm(k)]??={id:'',name:k,where:'',spend:0,people:0,quoted:0,sold:0,value:0});
      o.people++;if(x.quoted||won(x.l))o.quoted++;if(won(x.l)){o.sold++;o.value+=x.value}
    }
    return [...Object.values(camp),...Object.values(other)].sort((a,b)=>b.value-a.value||b.sold-a.sold||b.quoted-a.quoted||b.people-a.people);
  }
  const consentOf=(db,l)=>{const p=phone55(l.phone),e=norm(l.email);return (db.consents||[]).filter(c=>c.leadId===l.id||(p&&c.phone===p)||(e&&c.email===e)).sort((a,b)=>String(b.at).localeCompare(String(a.at)))[0]||null};
  const AUD={
    parados:{label:'Pediram orçamento e pararam',hint:'Proposta sem resposta há 30 dias ou mais.',pick:(x,T)=>open(x.l)&&x.quoted&&x.idle>=30,text:(x,me,co)=>`${hi(x.l.name)}! Aqui é ${me}, da ${co}. Faz um tempo que conversamos sobre energia solar. Quer que eu refaça sua simulação com os valores de hoje? Leva um minuto e não tem compromisso.`},
    perdidos:{label:'Disseram não',hint:'Arquivados há 90 dias ou mais. A situação pode ter mudado.',pick:(x,T)=>lost(x.l)&&x.idle>=90,text:(x,me,co)=>`${hi(x.l.name)}! Aqui é ${me}, da ${co}. Da última vez não era o momento para energia solar. Mudou alguma coisa? Posso te mandar uma simulação nova.`},
    clientes:{label:'Já são clientes',hint:'Compraram há 60 dias ou mais. Bom momento para pedir indicação.',pick:(x,T)=>won(x.l)&&diff(soldDay(x),T)>=60,text:(x,me,co)=>`${hi(x.l.name)}! Aqui é ${me}, da ${co}. Como está a economia na conta de luz? Se conhecer alguém que também quer energia solar, me passa o contato que eu cuido bem dele.`}
  };
  const OUT='Se não quiser mais receber, responda SAIR.';
  function audience(db,id){
    const a=AUD[id],T=db.today,rows=[];
    for(const x of index(db).filter(x=>a.pick(x,T))){
      const c=consentOf(db,x.l),last=(db.sends||[]).filter(s=>s.leadId===x.l.id).map(s=>s.at).sort().pop()||'';
      rows.push({id:x.l.id,name:x.l.name,phone:x.l.phone||'',email:x.l.email||'',value:x.value,consent:c?.status||'',consentHow:c?.how||'',consentAt:c?.at||'',last,ready:c?.status==='sim'&&!!(phone55(x.l.phone)||x.l.email)&&!(last&&diff(localDay(last),T)<30),x});
    }
    return {rows,ready:rows.filter(r=>r.ready),ask:rows.filter(r=>!r.consent),out:rows.filter(r=>r.consent==='nao'),recent:rows.filter(r=>r.consent==='sim'&&!r.ready)};
  }
  const promo=(id,row,me,co)=>AUD[id].text(row.x,first(me)||'a equipe',co||'nossa empresa')+'\n\n'+OUT;

  const api={UFS,norm,digits,diff,addDays,localDay,plural,phone55,KINDS,query,parse,area,inside,roofKwp,km,hasPoint,total,best,routeLinks,satellite,street,at,OUTCOMES,nextWork,visit,leadNotes,ASK,index,situation,match,facts,mask,unmask,message,brl,WHERE,leadSource,origins,consentOf,AUD,OUT,audience,promo,won,lost,open,first,hi,MIN_ROOF};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.GrowthCore=api;
})(typeof self!=='undefined'?self:globalThis);
