/* Engenharia V800: documentos prontos para imprimir ou salvar em PDF, montados com os dados que a obra já tem.
   O texto abre editável: o que faltar aparece marcado e dá para completar antes de imprimir. */
(function(){
  const F=self.ENG_FLOW,C=self.EngCore;
  const e=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const n=(v,d=2)=>new Intl.NumberFormat('pt-BR',{maximumFractionDigits:d}).format(Number(v)||0);
  const fill=(v,hint='a preencher')=>v===0||v?e(v):`<mark>${hint}</mark>`;
  const table=rows=>`<table>${rows.map(([l,v])=>`<tr><th>${e(l)}</th><td>${v}</td></tr>`).join('')}</table>`;
  const grid=(head,rows)=>`<table class="grid"><tr>${head.map(h=>`<th>${e(h)}</th>`).join('')}</tr>${rows.map(r=>`<tr>${r.map(c=>`<td>${c}</td>`).join('')}</tr>`).join('')}</table>`;
  const src=(x,f)=>f.url||location.origin+'/api/eng/'+encodeURIComponent(x.id)+'/files/'+encodeURIComponent(f.id);
  const pics=(x,list)=>`<div class="pics">${list.flatMap(p=>x.files.filter(f=>f.cat===p.id&&f.mime!=='application/pdf').map(f=>`<figure><img src="${e(src(x,f))}"><figcaption>${e(p.name)}</figcaption></figure>`)).join('')}</div>`;
  const base=x=>{const i=x.info,g=x.state.grid,f=x.state.visit.fields;return {x,i,g,f,st:x.state,utility:g.utility||i.utility,uc:g.uc||i.uc,holder:i.holder||i.name}};
  const system=b=>table([['Potência de pico',b.i.kwp?n(b.i.kwp)+' kWp':fill('')],['Módulos',fill([b.i.panels,b.i.module].filter(Boolean).join(' x '))],['Inversor',fill(b.i.inverter)],['Strings',fill(b.st.project.strings||strings(b.x))],['Proteções',fill(b.st.project.protections)]]);
  const entry=b=>table([['Padrão de entrada',fill(b.f.entry||b.i.phases)],['Disjuntor geral',b.f.breaker?n(b.f.breaker)+' A':fill('')],['Ramal de entrada',b.f.cable?n(b.f.cable)+' mm²':fill('')],['Aterramento existente',fill(b.f.ground)]]);
  const place=b=>table([['Titular',fill(b.holder)],['Endereço',fill(b.i.address)],['Concessionária',fill(b.utility)],['Unidade consumidora',fill(b.uc)]]);
  const sign=names=>`<div class="signs">${names.map(s=>`<div><span></span>${s}</div>`).join('')}</div>`;
  const cache=new WeakMap();
  function study(x){
    const m=x.study;
    if(!m)return {};
    if(cache.has(m))return cache.get(m);
    try{
      const r=self.SolarGeometry.layout(m),c=self.SolarDesign.design(m,r);
      cache.set(m,{r,c});
      return {r,c};
    }catch{return {error:'Revise o desenho no Estudo solar.'}}
  }
  function warning(x){
    const {r}=study(x),i=x.info,f=x.state.visit.fields,m=x.study;
    if(f.match==='Sem estudo'&&m||f.match==='Revisar'||(f.match==='Confere'&&f.checkedRevision&&f.checkedRevision!==x.surveyStudy?.revision))return 'Confira as divergências da visita antes de usar este estudo.';
    if(!r)return '';
    const different=(a,b)=>a&&b&&String(a).trim().toLowerCase()!==String(b).trim().toLowerCase();
    return (Number(i.panels)&&Number(i.panels)!==r.total)||(Number(i.kwp)&&Math.abs(Number(i.kwp)-r.kwp)>.01)||different(i.inverter,m.inverter)||different(i.module,m.module)
      ?'Equipamentos, quantidade ou potência divergem da obra. Confira o estudo antes de usar as strings.':'';
  }
  function strings(x){
    const {c}=study(x);
    return !c?.units||warning(x)?'':c.rows.map(v=>'INV '+v.unit+' / MPPT '+v.track+' · '+v.p+' × '+v.n+' FV').join(' | ');
  }
  function survey(x){
    const a=x.surveyStudy;
    if(!a)return '';
    return '<p class="sub">Estudo solar v'+e(a.revision)+' · medidas estimadas em planta</p>'+
      a.faces.map((f,j)=>'<p>Face '+(j+1)+' · '+n(self.SolarGeometry.area(f.points))+' m² · inclinação '+n(f.tilt)+'° · azimute '+n(f.azimuth)+'°</p>').join('');
  }
  function project(x,print=false){
    const {r,c,error}=study(x),f=x.state.visit.fields,m=x.study,w=warning(x);
    const measured=[f.roofWidth&&'largura '+n(f.roofWidth)+' m',f.roofLength&&'comprimento '+n(f.roofLength)+' m',f.match].filter(Boolean).join(' · ');
    if(!m&&!measured&&!print)return '';
    const detail=survey(x)+(measured?'<p><b>Visita</b> · '+e(measured)+'</p>':'')+
      (w?'<p class="eng-alert">'+e(w)+'</p>':'')+(error?e(error):'')+
      (r?'<p>'+r.total+' × '+e(m.module||m.watts+' Wp')+' · '+n(r.kwp,3)+' kWp · '+n(r.average,0)+' kWh/mês · '+e(m.inverter)+'</p>':'')+
      (c?.units?'<p>'+c.units+' inversor(es) · '+c.strings+' strings · CC/CA '+n(r.kwp/c.ac)+'</p><div style="overflow:auto">'+self.SolarDesign.diagram(c)+
      grid(['INV / MPPT','Face','Paralelo × série','Voc fria (V)','Vmp (V)','Imp / Isc (A)'],c.rows.map(v=>[v.unit+' / '+v.track,v.face,v.p+' × '+v.n,n(v.voc),n(v.low)+' a '+n(v.high),n(v.imp)+' / '+n(v.isc)]))+'</div>':
      '<p>'+e(c?.reason||'Sem dimensionamento elétrico disponível.')+'</p>');
    return print?detail:'<details class="panel pad"><summary>Estudo e visita · '+(w?'revisão pendente':c?.units?'unifilar preliminar e cálculos':'dados de campo')+'</summary>'+detail+'</details>';
  }
  function form(x){
    const b=base(x),p=b.st.project;
    const fields={cliente:b.i.name,titular:b.holder,cpf:x.cpf,endereco:b.i.address,uc:b.uc,concessionaria:b.utility,potencia:b.i.kwp?n(b.i.kwp,3)+' kWp':'',modulos:[b.i.panels,b.i.module].filter(Boolean).join(' × '),inversor:b.i.inverter,strings:p.strings||strings(x),art:p.art.number};
    const template=x.utilityRules?.template;
    const body=template?'<div style="white-space:pre-wrap">'+e(template).replace(/\{([a-z]+)\}/g,(t,k)=>Object.hasOwn(fields,k)?fill(fields[k]):'<mark>'+t+'</mark>')+'</div>':place(b)+table([['CPF ou CNPJ',fill(x.cpf)],['ART ou TRT',fill(p.art.number)]])+system(b)+entry(b);
    return ['Minuta de solicitação de conexão',e(b.utility||'Concessionária a confirmar'),body+'<p>Confira os dados e transcreva para o formulário oficial antes do protocolo.</p>'];
  }
  self.EngStudy={survey,project,strings,canDraw:x=>!!study(x).c?.units&&!warning(x)};

  const DOCS={
    formulario:form,
    unifilar:x=>{const b=base(x);return ['Unifilar preliminar','Para revisão do responsável técnico · não substitui o projeto assinado',place(b)+project(x,true)+system(b)+entry(b)]},
    memorial:x=>{const b=base(x);return ['Memorial descritivo','Microgeração fotovoltaica conectada à rede',
      `<h2>1. Identificação</h2>${place(b)}${table([['CPF ou CNPJ',fill(x.cpf)]])}<h2>2. Objetivo</h2><p>Este memorial descreve o sistema de microgeração solar fotovoltaica instalado na unidade consumidora acima, para solicitação de acesso à rede de distribuição da ${fill(b.utility,'concessionária')}.</p>
      <h2>3. Sistema</h2>${system(b)}<h2>4. Entrada de energia</h2>${entry(b)}<h2>5. Local</h2>${table([['Telhado',fill(b.f.roof)],['Estrutura',fill(b.f.structure)],['Inclinação',b.f.tilt||b.f.tilt===0?n(b.f.tilt)+' graus':fill('')],['Distância dos módulos ao inversor',b.f.distRoof?n(b.f.distRoof)+' m':fill('')],['Distância do inversor ao quadro',b.f.distPanel?n(b.f.distPanel)+' m':fill('')]])}
      <h2>6. Proteção e segurança</h2><p>O inversor desliga sozinho quando falta energia na rede (anti-ilhamento) e só volta a operar depois do tempo de reconexão exigido. As massas metálicas, a estrutura e o inversor são ligados ao sistema de aterramento. Uma placa de advertência é instalada junto ao padrão de entrada, avisando sobre o risco de choque por geração própria.</p>
      <h2>7. Normas de referência</h2><p>ABNT NBR 5410, ABNT NBR 16690, ABNT NBR 16274, Resolução Normativa ANEEL 1.000/2021, PRODIST Módulo 3 e norma da distribuidora para conexão de microgeração. <mark>conferir as edições em vigor</mark></p>
      <h2>8. Responsável técnico</h2>${table([['ART ou TRT',fill(b.st.project.art.number)],['Projetista',fill(b.st.project.owner)],['Registro profissional',fill('')]])}${sign(['Responsável técnico'])}`]},
    art:x=>{const b=base(x);return ['Dados para a ART','Copie para o portal do CREA ou do CFT. A senha do portal é só sua.',
      `<h2>Contratante</h2>${table([['Nome',fill(b.i.name)],['CPF ou CNPJ',fill(x.cpf)],['Telefone',fill(b.i.phone?'+'+b.i.phone:'')],['E-mail',fill(b.i.email)]])}<h2>Obra</h2>${place(b)}<h2>Sistema</h2>${system(b)}
      <h2>Descrição da atividade</h2><p>Projeto e execução de instalação de microgeração solar fotovoltaica conectada à rede, com potência de ${b.i.kwp?n(b.i.kwp)+' kWp':fill('')}, composta por ${fill([b.i.panels,'módulos',b.i.module].filter(Boolean).join(' '))} e inversor ${fill(b.i.inverter)}, na unidade consumidora ${fill(b.uc)}.</p><h2>Período</h2>${table([['Início previsto',fill(C.br(b.st.project.startedAt))],['Término previsto',fill(b.st.work.date?C.br(C.addDays(b.st.work.date,b.st.work.days-1)):'')]])}`]},
    compensacao:x=>{const b=base(x),u=b.i.units||[],total=u.reduce((t,q)=>t+Number(q.share||0),0);return ['Lista de unidades para compensação','Rateio dos créditos de energia',`<h2>Unidade geradora</h2>${place(b)}<h2>Unidades que recebem créditos</h2>${grid(['Código','Titular','Percentual'],u.map(q=>[fill(q.code),fill(q.holder),n(q.share)+'%']))}<p><b>Total: ${n(total)}%</b>${u.length&&Math.abs(total-100)>.01?' <mark>o rateio precisa somar 100% dos créditos que sobram. Confira no administrativo</mark>':''}</p>${sign(['Titular da unidade geradora'])}`]},
    visita:x=>{const b=base(x),v=b.st.visit,f=b.f;return ['Relatório da visita técnica',v.doneAt?'Feita em '+C.br(v.date)+(v.tech?' por '+e(v.tech):''):'',`${place(b)}<h2>Medidas e condições</h2>${table(Object.entries(F.surveyFields).filter(([k])=>f[k]!==undefined&&f[k]!=='').map(([k,l])=>[l,e(typeof f[k]==='number'?n(f[k]):f[k])]))}<h2>Adequações</h2>${v.fixes.length?`<ul>${v.fixes.map(a=>`<li>${e(a.text)} (${a.who==='cliente'?'cliente':'nossa equipe'}${a.done?', feito':''})</li>`).join('')}</ul>`:'<p>Nenhuma.</p>'}<h2>Fotos</h2>${pics(x,F.surveyPhotos)}`]},
    ficha:x=>{const b=base(x),w=b.st.work;return ['Ficha para a equipe de instalação',w.date?C.br(w.date)+', '+w.days+(w.days===1?' dia':' dias')+(w.team?', '+e(w.team):''):'Sem data marcada',`${table([['Cliente',fill(b.i.name)],['Telefone',fill(b.i.phone?'+'+b.i.phone:'')],['Endereço',fill(b.i.address)]])}<h2>Sistema</h2>${system(b)}<h2>Telhado e entrada</h2>${table([['Telhado',fill([b.f.roof,b.f.structure].filter(Boolean).join(', '))],['Entrada',fill([b.f.entry,b.f.breaker?b.f.breaker+' A':''].filter(Boolean).join(', '))],['Até o inversor',b.f.distRoof?n(b.f.distRoof)+' m':fill('')],['Até o quadro',b.f.distPanel?n(b.f.distPanel)+' m':fill('')]])}${b.st.project.notes?`<h2>Recado do projeto</h2><p>${e(b.st.project.notes)}</p>`:''}${b.st.visit.fixes.length?`<h2>Adequações</h2><ul>${b.st.visit.fixes.map(a=>`<li>${e(a.text)} (${a.done?'feito':'pendente'})</li>`).join('')}</ul>`:''}<h2>Material</h2>${grid(['Item','Quantidade','Conferido'],b.st.goods.items.map(i=>[e(i.name),n(i.qty)+' '+e(i.unit),'☐']))}<h2>Antes de sair da obra</h2><ul class="check">${F.installChecks.map(c=>`<li>☐ ${e(c.name)}</li>`).join('')}${F.installPhotos.map(c=>`<li>☐ Foto: ${e(c.name)}</li>`).join('')}</ul>`]},
    termo:x=>{const b=base(x),w=b.st.work;return ['Termo de entrega da instalação','Concluída em '+fill(C.br(w.finishedAt)),`${place(b)}<h2>Sistema instalado</h2>${system(b)}${table([['Número de série do inversor',fill(w.serial)],['Aterramento medido',w.groundOhm!==''?n(w.groundOhm)+' ohm':'não informado'],['Potência no teste',w.testKw!==''?n(w.testKw)+' kW':'não informada']])}<h2>Conferido na entrega</h2><ul class="check">${F.installChecks.filter(c=>w.checks.includes(c.id)).map(c=>`<li>☑ ${e(c.name)}</li>`).join('')}</ul><p>O sistema fica desligado até a vistoria e a troca do medidor pela ${fill(b.utility,'concessionária')}.</p><h2>Fotos</h2>${pics(x,F.installPhotos)}${w.signature?`<div class="signed"><img src="${e(w.signature)}"><b>${e(w.signedBy)}</b><small>Recebi a instalação em ${C.br(w.finishedAt)}</small></div>`:sign(['Cliente','Responsável pela instalação'])}`]},
    obra:x=>{const b=base(x),g=b.g,d=[['Entrada na engenharia',b.st.created],['Visita técnica',b.st.visit.doneAt],['Projeto pronto',b.st.project.approvedAt],['Enviado à concessionária',g.rounds[0]?.sentAt],['Parecer aprovado',g.approvedAt],['Material conferido',b.st.goods.receivedAt],['Instalação concluída',b.st.work.finishedAt],['Vistoria aprovada',g.inspectedAt],['Usina ligada',g.meterAt]];return ['Relatório da obra',e(b.i.name),`${place(b)}<h2>Sistema</h2>${system(b)}<h2>Etapas</h2>${table(d.map(([l,v])=>[l,v?C.br(v):'pendente']))}${g.rounds.length?`<h2>Envios à concessionária</h2>${grid(['Envio','Data','Protocolo','Resposta'],g.rounds.map(r=>[r.n,C.br(r.sentAt),e(r.protocol),r.rejectedAt?'Ajuste em '+C.br(r.rejectedAt)+': '+e(r.reason):g.approvedAt&&r===g.rounds.at(-1)?'Aprovado em '+C.br(g.approvedAt):'Em análise']))}`:''}${b.st.diary.length?`<h2>Diário de obra</h2>${b.st.diary.map(q=>`<p><b>${C.br(q.day)}</b> ${e(q.text)}</p>`).join('')}`:''}<h2>Fotos</h2>${pics(x,[...F.surveyPhotos,...F.installPhotos,{id:'diario',name:'Diário de obra'}])}`]}
  };
  const CSS=`svg{max-width:100%;height:auto;break-inside:avoid}*{box-sizing:border-box}body{font:13.5px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif;color:#1c1a24;margin:0;background:#efedf4}.bar{position:sticky;top:0;display:flex;gap:10px;align-items:center;justify-content:center;flex-wrap:wrap;padding:12px;background:#fff;border-bottom:1px solid #ddd8e8}.bar button{font:600 14px system-ui;padding:11px 20px;border-radius:999px;border:0;background:#6946b8;color:#fff;cursor:pointer}.bar span{color:#655a7d}main{max-width:820px;margin:22px auto;background:#fff;padding:46px 52px;border-radius:12px;outline:none}h1{font-size:23px;margin:0 0 3px;letter-spacing:-.01em}h2{font-size:14.5px;margin:24px 0 8px}.sub{color:#5f5870;margin:0 0 20px}.co{font-weight:700;color:#5f5870;margin:0 0 16px}table{width:100%;border-collapse:collapse;margin:0 0 6px}th,td{border:1px solid #dcd8e4;padding:7px 10px;text-align:left;vertical-align:top}th{width:34%;font-weight:600;background:#f8f7fb}.grid th{width:auto}mark{background:#ffe9a8;padding:0 5px;border-radius:4px}ul{margin:0;padding-left:18px}.check{list-style:none;padding:0;columns:2}.pics{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}.pics figure{margin:0;break-inside:avoid}.pics img{width:100%;height:150px;object-fit:cover;border-radius:6px}figcaption{font-size:11.5px;color:#5f5870}.signs{display:flex;gap:50px;margin-top:70px}.signs div{flex:1;text-align:center}.signs span{display:block;border-top:1px solid #1c1a24;margin-bottom:5px}.signed{margin-top:26px;text-align:center;break-inside:avoid}.signed img{display:block;margin:auto;max-width:320px}.signed small{display:block;color:#5f5870}h2{break-after:avoid}tr{break-inside:avoid}@media(max-width:640px){main{padding:24px 18px;margin:0;border-radius:0}.pics{grid-template-columns:1fr 1fr}.check{columns:1}}@media print{body{background:#fff}.bar{display:none}main{margin:0;padding:0;max-width:none;border-radius:0}mark{background:none;border-bottom:1px solid #999}@page{margin:16mm}}`;
  function html(kind,x,company){const [title,sub,body]=DOCS[kind](x);return `<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${e(title)} - ${e(x.info.name)}</title><style>${CSS}</style></head><body><div class="bar"><button type="button" id="p">Imprimir ou salvar em PDF</button><span>Toque no texto para editar. O que está marcado em amarelo falta preencher.</span></div><main contenteditable="true" spellcheck="false"><p class="co">${e(company)}</p><h1>${e(title)}</h1><p class="sub">${sub}</p>${body}</main></body></html>`}
  function open(kind,x,company){const w=window.open('','_blank');if(!w)throw Error('O navegador bloqueou a janela. Libere os pop-ups para imprimir.');w.document.open();w.document.write(html(kind,x,company));w.document.close();w.document.getElementById('p').onclick=()=>w.print()}
  self.EngDocs={open,html,kinds:Object.keys(DOCS)};
})();
