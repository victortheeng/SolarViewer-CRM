/* Planejamento preliminar. Temperaturas de célula, coeficientes em %/°C. */
(function(root){
  'use strict';
  const groups=[
    ['Módulo · ficha técnica',[
      ['voc','Voc (V)'],['vmp','Vmp (V)'],['isc','Isc (A)'],['imp','Imp (A)'],['system','Máx. sistema (V)'],
      ['bv','Coef. Voc (%/°C)',-2,0],['bm','Coef. Vmp (%/°C)',-2,0],['ai','Coef. Isc (%/°C)',0,2]]],
    ['Inversor · entradas idênticas',[
      ['ac','Potência CA (kW)'],['dc','Limite FV (kWp)'],['max','Máx. CC (V)'],['start','Partida (V)'],
      ['lo','MPPT mín. (V)'],['hi','MPPT máx. (V)'],['amps','Imp por MPPT (A)'],['short','Isc por MPPT (A)'],
      ['tracks','MPPTs por unidade',1,64],['ports','Entradas por MPPT',1,16]]],
    ['Condições de projeto',[
      ['cold','Célula mín. (°C)',-60,70],['hot','Célula máx. (°C)',0,110],['gain','Fator de corrente ≥ 1',1,3]]]
  ];
  const fields=groups.flatMap(g=>g[1]);
  const integer=['tracks','ports','wires'];
  function design(m,r){
    const d=m.design||{},fail=reason=>({reason,rows:[],units:0});
    if(!r?.total)return fail('Posicione os módulos no telhado.');
    if(!m.module.trim()||!m.inverter.trim())return fail('Identifique o módulo e o inversor em Equipamentos.');
    const missing=fields.filter(([k,,min=.001,max=10000])=>!Number.isFinite(d[k])||d[k]<min||d[k]>max||integer.includes(k)&&!Number.isInteger(d[k]));
    if(missing.length)return fail('Preencha ou revise '+missing.length+' campos técnicos. Primeiro campo pendente · '+missing[0][1]);
    if(d.hot<=d.cold||d.lo>=d.hi||d.hi>d.max||d.start>d.max||d.imp>d.isc||d.vmp>=d.voc||d.short<d.amps)
      return fail('Confira temperaturas, tensões e correntes das fichas.');
    if(Math.abs(d.vmp*d.imp-m.watts)>.05*m.watts)return fail('Vmp × Imp diverge mais de 5% da potência do módulo.');
    const temp=(v,b,t)=>v*(1+b*(t-25)/100);
    const voc=temp(d.voc,d.bv,d.cold),hotVoc=temp(d.voc,d.bv,d.hot);
    const low=temp(d.vmp,d.bm,d.hot),high=temp(d.vmp,d.bm,d.cold);
    if(Math.min(low,high,voc,hotVoc)<=0)return fail('Revise os coeficientes térmicos.');
    const isc=Math.max(d.isc,temp(d.isc,d.ai,d.hot))*d.gain,imp=d.imp*d.gain;
    const min=Math.max(1,Math.ceil(d.lo/low),Math.ceil(d.start/hotVoc));
    const max=Math.min(Math.floor(d.hi/high),Math.ceil(Math.min(d.max,d.system)/voc)-1);
    const cap=Math.floor(Math.min(d.dc,d.ac)*1000/m.watts+1e-8);
    const parallel=Math.min(d.ports,Math.floor(d.amps/imp),Math.floor(d.short/isc));
    if(!parallel)return fail('Uma string excede o limite de corrente do MPPT.');
    if(min>max||cap<min)return fail('Não há faixa comum de partida, MPPT, tensão máxima e potência.');
    const counts=new Map();
    for(const c of r.cells)if(c.active)counts.set(c.index+1,(counts.get(c.index+1)||0)+1);
    const rows=[],loads=[],manual=d.plan?.trim();
    function add(unit,track,face,p,n){
      const tag='Inversor '+unit+' · MPPT '+track;
      if(![unit,track,face,p,n].every(x=>Number.isInteger(x)&&x>=1)||unit>2000||track>d.tracks||!counts.has(face))return tag+' · índice ou face inválida.';
      if(rows.some(x=>x.unit===unit&&x.track===track))return tag+' repetido.';
      if(p>parallel)return tag+' · excesso de entradas ou corrente.';
      if(n<min||n>max||d.micro&&n!==1)return tag+' · revise a quantidade em série ('+min+' a '+max+').';
      if((loads[unit-1]||0)+n*p>cap)return tag+' · potência CC acima da capacidade adotada.';
      loads[unit-1]=(loads[unit-1]||0)+n*p;
      counts.set(face,counts.get(face)-n*p);
      rows.push({unit,track,face,p,n,voc:n*voc,low:n*low,high:n*high,isc:isc*p,imp:imp*p});
    }
    if(manual){
      for(const line of manual.split(/\n/).filter(l=>l.trim())){
        const v=line.trim().split(/[ ,;]+/).map(Number);
        if(v.length!==5)return fail('Informe cinco números por linha.');
        const err=add(...v);if(err)return fail(err);
      }
      if(Array.from(counts.values()).some(Boolean)||!Array.from(loads).every(Boolean))return fail('Distribua todos os módulos de cada face e numere os inversores sem lacunas.');
    }else{
      const packs=[];
      for(const [face,count] of counts){
        const limit=d.micro?1:Math.min(max,cap);
        const strings=Math.ceil(count/limit);
        if(Math.floor(count/strings)<min)return fail('Face '+face+' · '+count+' módulos não fecham strings de '+min+' a '+limit+'.');
        for(let i=0;i<strings;i++)packs.push({face,n:Math.floor(count/strings)+(i<count%strings?1:0)});
      }
      packs.sort((a,b)=>b.n-a.n);
      const slots=[];
      for(const {face,n} of packs){
        let unit=slots.findIndex(u=>u.sum+n<=cap&&(u.list.length<d.tracks||u.list.some(s=>s.face===face&&s.n===n&&s.p<parallel)));
        if(unit<0){unit=slots.length;slots.push({sum:0,list:[]})}
        const u=slots[unit],same=u.list.find(s=>s.face===face&&s.n===n&&s.p<parallel);
        if(same)same.p++;else u.list.push({face,n,p:1});
        u.sum+=n;
      }
      for(const [i,u] of slots.entries())for(const [j,s] of u.list.entries()){
        const err=add(i+1,j+1,s.face,s.p,s.n);if(err)return fail(err);
      }
    }
    return {rows,units:loads.length,strings:rows.reduce((s,v)=>s+v.p,0),min,max,parallel,ac:loads.length*d.ac,loads};
  }
  // Orthographic projection, x east, y north, z up. Each face rests on a common eave.
  function view(canvas,m,r,rotation,elevation){
    const ctx=canvas.getContext('2d'),w=canvas.width,h=canvas.height;
    ctx.clearRect(0,0,w,h);
    const rad=Math.PI/180,a=rotation*rad,b=elevation*rad,polys=[];
    function face(points,color,stroke='#9cacbd'){
      const v=points.map(([x,y,z])=>{
        const u=x*Math.cos(a)-y*Math.sin(a),f=x*Math.sin(a)+y*Math.cos(a);
        return [u,-f*Math.sin(b)-z*Math.cos(b),z*Math.sin(b)-f*Math.cos(b)];
      });
      polys.push({v,color,stroke,depth:v.reduce((s,p)=>s+p[2],0)/v.length});
    }
    const lift=m.shapes.map(s=>{
      const az=(s.azimuth||0)*rad;
      const z=([x,y])=>-(x*Math.sin(az)+y*Math.cos(az))*Math.tan((s.tilt||0)*rad);
      const base=Math.min(...s.points.map(z));
      return p=>z(p)-base+3;
    });
    m.shapes.forEach((s,i)=>{
      const roof=s.kind==='roof',pts=s.points;
      const parent=roof?i:m.shapes.findIndex(t=>t.kind==='roof'&&root.SolarGeometry.inside(pts[0],t.points));
      const bottom=p=>roof?0:parent<0?0:lift[parent](p);
      const top=p=>roof?lift[i](p):bottom(p)+(s.rise||0);
      pts.forEach((p,j)=>{
        const q=pts[(j+1)%pts.length];
        face([[...p,bottom(p)],[...q,bottom(q)],[...q,top(q)],[...p,top(p)]],roof?'#9cabb9':'#b15a39');
      });
      face(pts.map(p=>[...p,top(p)]),roof?'#d4dce4':'#ffb376');
    });
    for(const c of r.cells)if(c.active)face(c.rect.map(p=>[...p,lift[c.index](p)+.09]),'#12457d','#89c6f7');
    if(!polys.length)return;
    const all=polys.flatMap(p=>p.v),xs=all.map(p=>p[0]),ys=all.map(p=>p[1]);
    const x=Math.min(...xs),y=Math.min(...ys),dx=Math.max(...xs)-x,dy=Math.max(...ys)-y,scale=.86*Math.min(w/dx,h/dy);
    polys.sort((a,b)=>a.depth-b.depth);
    // Draw roof surfaces before the modules that sit on them.
    for(const p of polys.sort((a,b)=>Number(a.color==='#12457d')-Number(b.color==='#12457d'))){
      ctx.beginPath();p.v.forEach(([u,v])=>ctx.lineTo(w/2+(u-x-dx/2)*scale,h/2+(v-y-dy/2)*scale));
      ctx.closePath();ctx.fillStyle=p.color;ctx.fill();ctx.strokeStyle=p.stroke;ctx.lineWidth=1.6;ctx.stroke();
    }
  }
  if(typeof module!=='undefined'){module.exports={design,diagram};return}

    function diagram(c){
      const blocks=[];
      for(let i=1;i<=c.units;i++){
        const rows=c.rows.filter(row=>row.unit===i),height=rows.length*48+26,mid=height/2;
        const text=(x,y,v)=>'<text x="'+x+'" y="'+y+'" text-anchor="middle" fill="currentColor" font-size="13">'+v+'</text>';
        const box=(x,y,w,t)=>'<rect x="'+x+'" y="'+(y-16)+'" width="'+w+'" height="32" rx="4" fill="none" stroke="currentColor"/>'+text(x+w/2,y+5,t);
        const line=(a,b,x,y)=>'<path d="M'+a+' '+b+' H'+x+' V'+y+'" stroke="currentColor" fill="none"/>';
        blocks.push('<svg role="img" aria-label="Unifilar do inversor '+i+'" width="640" height="'+height+'" viewBox="0 0 640 '+height+'">'+rows.map((v,j)=>{
          const y=37+j*48;
          return box(3,y,129,'F'+v.face+' · '+v.p+' × '+v.n+' FV')+line(132,y,150,y)+box(150,y,89,'MPPT '+v.track)+line(239,y,263,mid);
        }).join('')+line(263,mid,282,mid)+box(282,mid,108,'INV '+i)+line(390,mid,411,mid)+box(411,mid,95,'Quadro CA')+line(506,mid,527,mid)+box(527,mid,108,'Rede')+'</svg>');
      }
      return '<div class="sd-scroll sd-circuit">'+blocks.join('')+'</div>';
    }
  function mount({root:section,m,$,esc,num,lead,leadId,api,request,save,changed,confirm,toast,render,snapshot,getResult,live,ready,canProject}){
    const d=m.design||={};
    const spec=(k,l,min=.001,max=10000)=>'<label>'+l+'<input type="number" data-spec="'+k+'" min="'+min+'" max="'+max+'" step="'+(integer.includes(k)?1:'any')+'" value="'+esc(d[k]??'')+'"></label>';
    const btn=(id,label)=>'<button type="button" class="btn outline" data-solar="'+id+'">'+label+'</button>';
    const panel=document.createElement('section');panel.className='panel ss-block sd';
    $('.ss-left').append(panel);
    panel.innerHTML='<h3>Elétrica</h3><details id="sd-advanced"><summary>Fichas técnicas e ajustes avançados</summary><small>Use as fichas do módulo e do inversor selecionados. A troca de modelo limpa os parâmetros correspondentes.</small>'+
      '<label>Referência das fichas<input data-spec="source" maxlength="240" value="'+esc(d.source||'')+'"></label>'+
      '<label>Tipo<select data-spec="micro"><option value="0">Inversor de string</option><option value="1">Microinversor · 1 módulo em série</option></select></label>'+
      groups.map(([title,items])=>'<details open><summary>'+title+'</summary><div class="sd-fields">'+items.map(v=>spec(...v)).join('')+'</div></details>').join('')+
      '<small>O fator multiplica Imp e Isc. Informe o valor de projeto considerando irradiância e ganho bifacial. Cada inversor deve atender à regra comercial CA ≥ CC e ao limite FV da ficha.</small>'+
      '<details><summary>Editar strings por MPPT</summary><small>Uma linha por MPPT na ordem inversor, MPPT, face, strings em paralelo e módulos em série. Exemplo · 1 1 1 2 7. Deixe vazio para calcular automaticamente.</small><textarea rows="4" data-spec="plan" maxlength="32000">'+esc(d.plan||'')+'</textarea><div class="ss-row">'+btn('copy','Editar sugestão')+btn('auto','Voltar ao automático')+'</div></details>'+
      '</details><div id="sd-audit" aria-live="polite"></div><details><summary>Materiais e percursos</summary><div class="sd-fields">'+spec('run','CC por string, ida (m)',0)+spec('line','CA por inversor, ida (m)',0)+spec('wires','Condutores CA por trecho',1,10)+spec('earth','Terra total separado (m)',0)+spec('pipe','Eletroduto total (m)',0)+'</div><small>Informe percursos médios medidos. Não inclua o terra nos condutores CA se ele já foi contabilizado à parte.</small>'+
      '<div id="sd-bom"></div></details><div class="ss-row">'+btn('csv','Baixar materiais CSV')+btn('report','Relatório técnico / PDF')+'</div><div id="sd-link"></div>';
    $('[data-spec=micro]').value=d.micro?'1':'0';
    const action=document.createElement('div');action.className='ss-row sd-sizing';
    action.innerHTML='<small id="sd-goal"></small>'+btn('size','Ajustar ao consumo')+btn('all','Usar todas as posições');
    $('#ss-faces').after(action);
    const preview=document.createElement('details');preview.className='panel ss-block sd sd-view';
    preview.innerHTML='<summary>Vista 3D do telhado</summary><canvas aria-label="Vista tridimensional da instalação" width="1200" height="650"></canvas><div class="ss-row"><label>Rotação<input type="range" min="-180" max="180" value="30"></label><label>Elevação<input type="range" min="5" max="90" value="35"></label></div><small>Visualização esquemática com beiral de 3 m e faces independentes. A distribuição usa a projeção horizontal.</small>';
    $('.ss-board').after(preview);
    const canvas=preview.querySelector('canvas'),angles=preview.querySelectorAll('input');
    const draw=()=>{if(getResult())view(canvas,m,getResult(),+angles[0].value,+angles[1].value)};
    preview.ontoggle=draw;preview.oninput=draw;
    const table=(headers,rows)=>'<div class="sd-scroll"><table><thead><tr>'+headers.map(s=>'<th>'+esc(s)+'</th>').join('')+'</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map(s=>'<td>'+esc(s)+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';
    let check,materials=[],estimate=0;
    const quantity=(n,unit)=>n==null?'Medir':num(n,2)+' '+unit;
    function update(){
      const r=getResult();
      check=design(m,r);
      const ok=!check.reason;
      estimate=r?.average&&m.consumption?Math.ceil(m.consumption*r.total/r.average):0;
      $('#sd-goal').textContent=estimate?'Meta estimada de '+estimate+' módulos para '+num(m.consumption)+' kWh/mês. '+(estimate>r.cells.length?'Capacidade insuficiente.':'Confira a cobertura após ajustar.'):'Informe consumo e posicione os módulos.';
      $('[data-solar=size]').disabled=!estimate;
      $('[data-solar=all]').disabled=!r?.cells.length;
      $('[data-solar=copy]').disabled=!ok;
      $('[data-solar=report]').disabled=!r?.total;
      $('[data-solar=csv]').disabled=!r?.total;
      const label=ok?check.units+' × '+num(d.ac,2)+' kW · '+check.strings+' strings · CC/CA '+num(r.kwp/check.ac,2):check.reason;
      $('#sd-audit').innerHTML='<div class="sd-status"><strong>'+(ok?'Pré-verificação dos limites informados':'Verificação pendente')+'</strong><p>'+esc(label)+'</p></div>'+
        (ok?'<p>'+check.min+' a '+(d.micro?1:check.max)+' módulos em série · até '+check.parallel+' strings por MPPT.</p>'+
         table(['Inv.','MPPT','Face','Paralelo × série','Voc frio (V)','Vmp quente–frio (V)','Imp / Isc (A)'],check.rows.map(v=>[v.unit,v.track,v.face,v.p+' × '+v.n,num(v.voc,1),num(v.low,1)+' – '+num(v.high,1),num(v.imp,2)+' / '+num(v.isc,2)]))+
         '<h4>Unifilar preliminar</h4>'+diagram(check):'')+
        '<small>Revisão técnica necessária. Conferir tensão da rede, limites de cada conector, cabos, proteções, aterramento e exigências da distribuidora.</small>';
      materials=[['Módulo '+(m.module||'a definir')+' · '+m.watts+' Wp',String(r?.total||0)+' un.'],
        ['Inversor '+(m.inverter||'a definir'),ok?check.units+' un.':'Dimensionar'],
        ['Fixação · '+($('[data-field=surface]').selectedOptions[0]?.textContent||'a definir'),(r?.total||0)+' posições'],
        ['Cabo CC positivo',quantity(ok&&d.run!=null?d.run*check.strings:null,'m')],
        ['Cabo CC negativo',quantity(ok&&d.run!=null?d.run*check.strings:null,'m')],
        ['Cabos CA',quantity(ok&&d.line!=null&&d.wires?d.line*d.wires*check.units:null,'m')],
        ['Cabo de aterramento',quantity(d.earth,'m')],['Eletroduto de 3 m',d.pipe!=null?Math.ceil(d.pipe/3)+' barras':'Medir'],
        ['Proteções CC e CA, conectores e condutores','Especificar no projeto']];
      $('#sd-bom').innerHTML=table(['Material','Quantidade preliminar'],materials);
      if(preview.open)draw();
    }
    panel.oninput=e=>{
      const el=e.target,k=el.dataset.spec;if(!k)return;
      if(el.type==='number'&&!el.checkValidity())delete d[k];
      else if(el.type==='number'&&el.value==='')delete d[k];
      else d[k]=k==='micro'?el.value==='1':el.type==='number'?Number(el.value):el.value;
      update();changed();
    };
    function reset(k){
      for(const [key] of groups[k==='module'?0:1][1].concat([['source'],['plan']])){
        delete d[key];$('[data-spec="'+key+'"]').value='';
      }
    }


    const links=$('#sd-link');
    function showWorks(works){
      links.innerHTML=works.length?'<h4>Obras vinculadas ao cliente</h4>'+works.map(o=>{
        const id=encodeURIComponent(o.id);
        return '<div class="ss-row"><strong>'+esc(o.name)+' · '+esc(o.kwp)+' kWp</strong><a class="btn outline" href="#/engineering?obra='+id+'&amp;tab=projeto">Projeto</a><a class="btn outline" href="#/homologations?obra='+id+'&amp;tab=homologacao">Homologação</a></div>';
      }).join(''):btn('project','Criar obra em Projeto');
    }
    const works=async()=> (await api('/api/eng')).obras.filter(o=>o.leadId===leadId);
    if(canProject)works().then(list=>{if(live())showWorks(list)}).catch(()=>{links.textContent='Obras indisponíveis para consulta.'});
    function distribute(all){
      const shapes=structuredClone(m.shapes);
      const select=(cells,n)=>{
        shapes.forEach(s=>s.removed=[]);
        for(const cell of cells.slice(n))shapes[cell.index].removed.push(cell.key);
        return root.SolarGeometry.layout({...m,shapes});
      };
      const full=select([],0);
      let lo=1,hi=full.total;
      if(!all)while(lo<hi){
        const mid=Math.floor((lo+hi)/2);
        if(select(full.cells,mid).average>=m.consumption)hi=mid;
        else lo=mid+1;
      }
      select(full.cells,hi);
      snapshot();m.shapes=shapes;render();changed();
    }
    function csv(){
      const quote=s=>'"'+String(s).replace(/"/g,'""')+'"';
      const data=[['Material','Quantidade preliminar'],...materials].map(r=>r.map(quote).join(';')).join('\r\n');
      const a=document.createElement('a');
      a.href=URL.createObjectURL(new Blob(['\ufeff',data],{type:'text/csv;charset=utf-8'}));
      a.download='materiais-estudo.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000);
    }
    section.addEventListener('click',async e=>{
      const b=e.target.closest('[data-solar]');if(!b||b.dataset.busy||!live())return;
      const id=b.dataset.solar;
      b.dataset.busy='1';
      try{
        if(id==='copy'||id==='auto'){
          d.plan=id==='auto'?'':check.rows.map(v=>[v.unit,v.track,v.face,v.p,v.n].join(' ')).join('\n');
          $('[data-spec=plan]').value=d.plan;update();changed();
        }
        if(id==='size'||id==='all'){
          if(!ready())throw Error('Conclua o desenho e revise os campos.');
          distribute(id==='all');
        }
        if(id==='csv')csv();
        if(id==='report')$('[data-do=print]').click();
        if(id==='project'&&canProject){
          if(!ready()||!getResult()?.total)throw Error('Conclua o desenho e posicione os módulos.');
          if(!await confirm((check.reason?'Elétrica pendente. A obra ficará sem inversor definido. ':'')+'Criar uma obra com os dados atuais? A obra seguirá as notificações configuradas no CRM. Alterações futuras no estudo não atualizarão a obra.'))return;
          const list=await works();
          if(!live())return;
          if(list.length){showWorks(list);return}
          await save();
          const r=getResult();
          if(!live()||!ready()||!r?.total)return;
          const out=await request('/api/eng',{start:'projeto',leadId,name:lead.name,phone:lead.phone||'',city:lead.city,address:lead.address,kwp:r.kwp,panels:r.total,module:m.module,inverter:check.units?m.inverter:'',inverterCount:check.units||null},'POST');
          if(live())showWorks([out]);
        }
      }catch(err){if(live())toast(err.message,true)}finally{delete b.dataset.busy}
    });
    function report(){
      const r=getResult(),article=document.createElement('article');
      article.id='sd-report';draw();
      article.innerHTML='<h1>Estudo solar preliminar</h1><p>'+esc([lead.name,lead.address,lead.city,lead.state].filter(Boolean).join(' · '))+' · '+esc($('#ss-status').textContent)+'</p>'+
        '<h2>'+num(r.kwp,3)+' kWp · '+num(r.average,1)+' kWh/mês · '+num(r.annual,1)+' kWh/ano</h2>'+
        $('#ss-print').innerHTML+'<img alt="Vista 3D" src="'+canvas.toDataURL()+'"><p>Vista esquemática com beiral de 3 m. Medidas em projeção horizontal a confirmar em campo.</p>'+
        '<h2 class="sd-page">Memorial de cálculo</h2><p>Potência instalada = '+r.total+' × '+m.watts+' Wp. Módulos de '+num(m.width,3)+' × '+num(m.height,3)+' m. Consumo de '+num(m.consumption)+' kWh/mês. Cobertura média '+(m.consumption?num(100*r.average/m.consumption,1)+'%':'indefinida')+'.</p>'+
        '<p>'+esc($('#ss-source').textContent)+' Energia base = kWp × HSP × dias × (1 − '+num(m.losses,2)+'%). '+
        (m.origin?'Coordenadas '+esc(m.origin.join(', '))+'. Ajuste por face com dia típico mensal, fração difusa de 35% e albedo de 20%. Perda estimada por sombra direta no centro dos módulos de '+num(r.shadeLoss,1)+' kWh/ano.':'Sem coordenadas, estimativa horizontal sem correção por sombra.')+'</p>'+
        table(['Mês','HSP (h/dia)','Geração estimada (kWh)','Saldo (kWh)'],r.months.map((v,i)=>[i+1,num(m.monthly?.[i]??m.hsp,2),num(v,1),num(v-m.consumption,1)]))+
        '<h2>Premissas elétricas</h2><p>'+esc(d.source||'Referência das fichas não informada')+' · '+(d.micro?'Microinversor':'Inversor de string')+'</p>'+
        '<p>Tensão corrigida = tensão a 25 °C × [1 + coeficiente × (T − 25) / 100] × módulos em série. Verificação de partida por Voc quente e da janela MPPT por Vmp nos extremos. Imp e Isc são multiplicadas pelo fator de corrente e pelas strings paralelas. Isc usa o maior valor entre STC e célula quente. Critério comercial por inversor de potência CA ≥ potência CC instalada.</p>'+
        groups.map(([name,items])=>'<p><b>'+name+'</b> · '+items.map(([k,l])=>l+' '+esc(d[k]??'—')).join(' · ')+'</p>').join('')+
        '<h2 class="sd-page">Arranjo elétrico</h2>'+$('#sd-audit').innerHTML+'<h2>Materiais</h2>'+$('#sd-bom').innerHTML+
        '<p>CC por string e polaridade · '+quantity(d.run,'m')+'. CA por inversor · '+quantity(d.line,'m')+' × '+esc(d.wires??'—')+' condutores. Eletroduto · '+quantity(d.pipe,'m')+'. Validar metragens, folgas e bitolas antes da compra.</p>';
      section.append(article);
      try{window.print()}finally{article.remove()}
    }
    return {update,reset,panel,report,groups,note:()=>check.reason?' Elétrica pendente de revisão.':' Pré-estudo · '+check.units+' × '+m.inverter+' · '+check.strings+' strings.'};
  }
  root.SolarDesign={mount,design,diagram};
})(globalThis);
