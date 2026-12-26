/* Estudo solar • geometria e simulação preliminar por cliente. */
(function () {
  'use strict';
  const geo=window.SolarGeometry;
  let resources, dispose=()=>{};
  function leaflet(){
    if(window.L)return Promise.resolve();
    if(!resources)resources=new Promise((resolve,reject)=>{
      const css=document.createElement('link'), script=document.createElement('script');
      css.rel='stylesheet';css.href='/static/vendor/leaflet/leaflet.css?v=194';
      script.src='/static/vendor/leaflet/leaflet.js?v=194';
      script.onload=resolve;
      script.onerror=()=>{resources=null;reject(Error('Não foi possível abrir a prancheta. Atualize a página.'))};
      document.head.append(css,script);
    });
    return resources;
  }
  const coords=(a,b)=>[a,b].every(x=>x!=null&&String(x).trim()&&Number.isFinite(+x))&&Math.abs(+a)<=80&&Math.abs(+b)<=180?[+a,+b]:null;
  function mount(root,app){
    dispose();
    const {api,request,esc,uiIcon,num,toast,quote,roofs}=app, $=s=>root.querySelector(s);
    const leadId=new URLSearchParams(location.hash.split('?')[1]).get('lead');
    const btn=(id,label,primary=false)=>'<button type="button" class="btn '+(primary?'primary':'outline')+'" data-do="'+id+'">'+label+'</button>';
    const link=id=>'#/solarstudy?lead='+encodeURIComponent(id);
    let leave=()=>{},dead=false,map,resize,timer,searchTimer,seq=0;
    const live=()=>!dead&&root.isConnected;
    const clean=()=>{if(dead)return;dead=true;leave();clearTimeout(timer);clearTimeout(searchTimer);resize?.disconnect();map?.remove();observer.disconnect()};
    const observer=new MutationObserver(()=>{if(!root.isConnected)clean()});
    observer.observe(document.getElementById('app'),{childList:true,subtree:true});
    dispose=clean;
    root.innerHTML='<div class="page-head"><div><h1>Estudo solar</h1><p class="sub" id="ss-address">Escolha um cliente para criar ou retomar o estudo.</p></div><div id="ss-actions"></div></div><div id="ss-content" class="panel pad">Carregando…</div>';
    const content=$('#ss-content');
    if(!leadId){
      content.innerHTML='<label>Buscar cliente<input type="search" placeholder="Nome, cidade ou telefone" autocomplete="off"></label><div id="ss-clients" aria-live="polite"></div>';
      const input=$('input'),out=$('#ss-clients');
      async function search(){
        const n=++seq;
        try{
          const rows=await api('/api/r/leads?limit=50&q='+encodeURIComponent(input.value.trim()));
          if(!live()||n!==seq)return;
          out.innerHTML=rows.map(l=>'<a href="'+link(l.id)+'"><span><b>'+esc(l.name)+'</b><small>'+esc([l.address,l.city,l.state].filter(Boolean).join(' · '))+'</small></span><span>Abrir →</span></a>').join('')||'<p>Nenhum cliente encontrado. <a href="#/leads">Abrir leads</a></p>';
        }catch(e){if(live()&&n===seq)out.textContent=e.message}
      }
      input.oninput=()=>{seq++;clearTimeout(searchTimer);searchTimer=setTimeout(search,250)};
      search();return;
    }
    const endpoint='/api/solar-studies/'+encodeURIComponent(leadId);
    Promise.all([api('/api/r/leads/'+encodeURIComponent(leadId)),api(endpoint),leaflet()])
      .then(([lead,record])=>{if(live())editor(lead,record)})
      .catch(e=>{if(live())content.innerHTML='<p>'+esc(e.message)+'</p><a href="#/solarstudy">Escolher outro cliente</a>'});
    function editor(lead,record){
      const L=window.L, model=record.layout||{
        origin:coords(lead.latitude,lead.longitude),shapes:[],watts:620,width:1.134,height:2.382,
        margin:.5,gap:.02,consumption:Math.max(0,Number(lead.consumption)||0),losses:20,hsp:4.3,
        monthly:null,surface:'',module:'',inverter:''
      };
      let revision=record.revision, active=0, result, draft=[], tool='', history=[], layer, drawing;
      let dirty=0,saved=0,saving=null,conflict=false,valid=true,source=0;
      const status=msg=>{$('#ss-status').textContent=msg};
      const hint=msg=>{$('#ss-hint').textContent=msg};
      const field=(k,label,min,max,step='any',v=model[k])=>'<label>'+label+'<input data-field="'+k+'" type="number" required min="'+min+'" max="'+max+'" step="'+step+'" value="'+esc(v)+'"></label>';
      const entry=(k,title)=>'<label>'+title+'<input data-field="'+k+'" list="ss-'+k+'" maxlength="240" placeholder="Modelo ou referência" value="'+esc(model[k])+'"></label><datalist id="ss-'+k+'"></datalist>';
      $('#ss-address').textContent=[lead.name,lead.address,lead.city,lead.state].filter(Boolean).join(' · ');
      $('#ss-actions').innerHTML='<a class="btn outline" href="#/solarstudy">Trocar cliente</a>'+btn('save','Salvar')+btn('print','Imprimir / PDF')+btn('quote','Criar proposta',true);
      content.className='ss-grid';
      content.innerHTML=`
        <div class="ss-left">
          <section class="panel ss-board">
            <div class="ss-tools">${btn('roof','Desenhar telhado')}${btn('obstacle','Obstáculo')}${btn('finish','Concluir desenho',true)}${btn('undo','Desfazer')}${btn('cancel','Cancelar')}${btn('fit','Enquadrar')}</div>
            <div id="ss-print"></div><div id="ss-map" aria-label="Prancheta do telhado"></div>
            <div id="ss-hint" role="status"></div>
            <div class="ss-row ss-measures">
              ${field('wide','Largura (m)',.3,150,'any',10)}${field('long','Comprimento (m)',.3,150,'any',6)}
              ${btn('rectangle','Inserir retângulo')}
            </div>
            <div id="ss-faces"></div>
          </section>
          <details class="panel ss-block" open><summary>Local da instalação</summary>
            <div class="ss-row">
              <label>Latitude<input id="ss-lat" type="number" step="any" placeholder="-8,05" value="${model.origin?.[0]??''}"></label>
              <label>Longitude<input id="ss-lon" type="number" step="any" placeholder="-34,90" value="${model.origin?.[1]??''}"></label>
              ${btn('locate','Localizar')}${btn('city','Ver município')}${btn('pin','Usar centro do mapa')}
            </div>
            <div class="ss-row"><label>Fundo<select id="ss-background"><option value="plan">Planta</option><option value="map">Mapa</option><option value="sat" ${record.satelliteKey?'':'disabled'}>Satélite${record.satelliteKey?'':' · requer configuração'}</option></select></label><small>Confirme o imóvel e as medidas na visita. A primeira linha desenhada define o alinhamento dos módulos.</small></div>
          </details>
          <section class="panel ss-block"><h3>Equipamentos</h3><div class="ss-pair">${entry('module','Módulo')}${entry('inverter','Inversor')}</div>
            <div class="ss-row">${field('watts','Potência (Wp)',50,1000,1)}${field('width','Largura (m)',.3,4)}${field('height','Altura (m)',.3,4)}</div>
            <div class="ss-row">${field('margin','Recuo (m)',0,10)}${field('gap','Entre módulos (m)',0,2)}
              <label>Estrutura<select data-field="surface"><option value="">Definir na proposta</option>${roofs.map(([k,l])=>'<option value="'+esc(k)+'">'+esc(l)+'</option>').join('')}</select></label>
            </div><small id="ss-catalog">Confira as medidas na ficha do módulo. Os valores iniciais são exemplos.</small>
          </section>
        </div>
        <aside class="ss-right">
          <section class="panel ss-block ss-summary"><div class="ss-title"><h3>Resumo da usina</h3><small role="status" id="ss-status"></small></div><div id="ss-output"></div></section>
          <section class="panel ss-block"><h3>Geração estimada</h3>
            ${field('consumption','Consumo mensal (kWh)',0,1e9)}
            <div class="ss-pair">${field('hsp','HSP (h/dia)',.01,12)}${field('losses','Perdas (%)',0,95)}</div>
            ${btn('nasa','Consultar NASA POWER')}<small id="ss-source"></small>
            <small>Estimativa preliminar no plano horizontal. Inclinação e azimute são registros da visita. Inclua as perdas de orientação e sombra na avaliação técnica.</small>
          </section>
        </aside>`;
      const input=k=>$('[data-field="'+k+'"]');
      input('surface').value=model.surface;
      status(revision?'Salvo · v'+revision:'Novo estudo');
      const background=$('#ss-background');
      const origin=()=>model.origin||[0,0], scale=()=>111319.490793*Math.cos(origin()[0]*Math.PI/180);
      const ll=([x,y])=>[origin()[0]+y/111319.490793,origin()[1]+x/scale()];
      const xy=p=>[(p.lng-origin()[1])*scale(),(p.lat-origin()[0])*111319.490793];
      map=L.map($('#ss-map'),{maxZoom:23,minZoom:3,doubleClickZoom:false,preferCanvas:true,zoomSnap:.5}).setView(origin(),21);
      L.control.scale({imperial:false}).addTo(map);
      drawing=L.layerGroup().addTo(map);
      resize=new ResizeObserver(()=>{if(live())map.invalidateSize({pan:false})});resize.observe($('#ss-map'));
      function backdrop(){
        if(layer)map.removeLayer(layer);
        const sat=background.value==='sat';
        if(background.value==='plan')return;
        if(!model.origin){background.value='plan';hint('Informe coordenadas ou localize o município primeiro.');return}
        const url=sat?'https://api.maptiler.com/tiles/satellite-v2/{z}/{x}/{y}.jpg?key='+encodeURIComponent(record.satelliteKey):'https://tile.openstreetmap.org/{z}/{x}/{y}.png';
        layer=L.tileLayer(url,{maxNativeZoom:sat?22:19,maxZoom:23,referrerPolicy:'origin',attribution:sat?
          '<a href="https://www.maptiler.com/copyright/" target="_blank" rel="noopener">© MapTiler</a>':
          '<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap</a>'});
        layer.on('tileerror',()=>hint('Imagem indisponível nesta área. Use a planta ou ajuste o zoom.'));
        layer.addTo(map);
      }
      background.onchange=backdrop;
      function fit(){
        const p=model.shapes.flatMap(s=>s.points.map(ll));
        if(p.length)map.fitBounds(p,{padding:[32,32],maxZoom:22});
        else map.setView(origin(),21);
      }
      function snapshot(){
        history.push(JSON.stringify(model.shapes));if(history.length>30)history.shift();
      }
      function changed(){
        dirty++;clearTimeout(timer);
        if(!conflict)status(valid?'Alterações pendentes':'Revise os campos');
        if(valid&&!conflict)timer=setTimeout(()=>save().catch(e=>{if(live())toast(e.message,true)}),750);
      }
      async function save(){
        clearTimeout(timer);
        while(saving)await saving;
        if(conflict)throw Error('Conflito de edição. Reabra o estudo antes de salvar.');
        if(!valid)throw Error('Confira as medidas e os campos destacados.');
        if(saved===dirty&&revision)return;
        const n=dirty;
        if(live())status('Salvando…');
        saving=request(endpoint,{revision,layout:structuredClone(model)},'PUT').then(r=>{
          revision=r.revision;saved=n;if(live())status(saved===dirty?'Salvo · v'+revision:'Alterações pendentes');
        }).catch(e=>{conflict=e.status===409;if(live())status(conflict?'Conflito de edição':'Falha ao salvar');throw e}).finally(()=>{saving=null});
        await saving;
      }
      const beforeUnload=e=>{
        if(dirty!==saved||draft.length){e.preventDefault();e.returnValue=''}
      };
      window.addEventListener('beforeunload',beforeUnload);
      leave=()=>{
        window.removeEventListener('beforeunload',beforeUnload);
        if(dirty!==saved&&valid&&!conflict&&location.hash.startsWith('#/')&&location.hash!=='#/entrar')
          save().catch(e=>toast('O estudo não foi salvo. '+e.message,true));
      };
      function addShape(kind,points){
        if(model.shapes.length>=20)throw Error('Limite de 20 contornos.');
        if(points.some(p=>p.some(v=>Math.abs(v)>1000)))throw Error('Centralize o imóvel e use “Usar centro do mapa” antes de desenhar.');
        if(!geo.valid(points))throw Error('Contorno inválido. Evite cruzamentos e pontos repetidos.');
        const shape={kind,points,landscape:false,removed:[],tilt:0,azimuth:0};
        geo.layout({...model,shapes:[...model.shapes,shape]});
        snapshot();active=model.shapes.push(shape)-1;tool='';draft=[];render();changed();fit();
      }
      function path(points,style={}){
        return L.polygon(points.map(ll),{interactive:false,weight:2,color:'#7945dc',fillOpacity:.12,...style}).addTo(drawing);
      }
      function paint(){
        drawing.clearLayers();
        model.shapes.forEach((s,i)=>path(s.points,s.kind==='obstacle'?{color:'#dc6235',fillOpacity:.45}:{color:i===active?'#8952ff':'#598da0',dashArray:'6 4'}));
        for(const c of result?.cells||[]){
          const panel=path(c.rect,{color:c.active?'#94c9fd':'#9378c8',weight:1,fillColor:'#103c72',fillOpacity:c.active?.92:.04,interactive:!tool,bubblingMouseEvents:false});
          panel.on('click',()=>{snapshot();active=c.index;
            const face=model.shapes[active];
            face.removed=c.active?[...face.removed,c.key]:face.removed.filter(k=>k!==c.key);
            render();changed();
          });
        }
        if(draft.length){
          L.polyline(draft.map(ll),{color:'#7954df',interactive:false}).addTo(drawing);
          draft.forEach(p=>L.circleMarker(ll(p),{radius:4,color:'#6946b8',fillOpacity:1,interactive:false}).addTo(drawing));
        }
        $('#ss-map').classList.toggle('drawing',!!tool);
        for(const id of ['finish','cancel'])$('[data-do="'+id+'"]').hidden=!tool;
        $('[data-do="finish"]').disabled=draft.length<3;
        $('[data-do="undo"]').disabled=tool?!draft.length:!history.length;
        hint(tool?'Marque os cantos em ordem e conclua o desenho. '+draft.length+' pontos.':model.shapes.length?'Toque nos módulos para retirar ou recolocar. A distribuição é uma estimativa em planta.':'Desenhe uma face ou insira um retângulo com as medidas do telhado.');
      }
      map.on('click',e=>{if(tool&&draft.length<40){draft.push(xy(e.latlng));paint()}});
      function summary(){
        valid=[...root.querySelectorAll('[data-field]')].every(i=>['long','wide'].includes(i.dataset.field)||i.checkValidity());
        const out=$('#ss-output');
        try{
          if(!valid)throw Error('Revise os campos do estudo.');
          result=geo.layout(model);
          const {total,kwp,annual,average,months,meters,cells}=result;
          const stat=(title,value)=>'<div><small>'+title+'</small><strong>'+value+'</strong></div>';
          const coverage=model.consumption?num(100*average/model.consumption,1)+'%':'—';
          out.innerHTML='<div class="ss-main">'+num(kwp,3)+' <span>kWp</span></div><div class="ss-stats">'+
            stat('Módulos',total+' de '+cells.length)+stat('Área bruta',num(meters,1)+' m²')+
            stat('Média mensal',num(average)+' kWh')+stat('Cobertura',coverage)+
            stat('Geração anual',num(annual)+' kWh')+stat('Área dos painéis',num(total*model.width*model.height,1)+' m²')+
            '</div><h4>Geração mensal · kWh</h4><div class="ss-chart">'+months.map((v,i)=>
              '<div title="'+num(v,1)+' kWh"><i style="height:'+Math.round(78*v/Math.max(1,...months))+'px"></i><small>'+'JFMAMJJASOND'[i]+'</small></div>').join('')+'</div>'+
            (total?'':'<small>Sem módulos posicionados. Confira área, orientação e recuos.</small>');
        }catch(e){valid=false;result=null;out.textContent=e.message}
        $('#ss-source').textContent=model.monthly?'NASA POWER · médias mensais horizontais.':'HSP manual de referência, igual em todos os meses.';
        $('[data-do="quote"]').disabled=!result?.total||result.kwp>1000;
        $('[data-do="print"]').disabled=!result?.total;
        paint();
      }
      function render(){
        active=Math.max(0,Math.min(active,model.shapes.length-1));
        const face=model.shapes[active];
        $('#ss-faces').innerHTML=face?`<div class="ss-row"><label>Contorno<select id="ss-face">${model.shapes.map((s,i)=>'<option value="'+i+'" '+(i===active?'selected':'')+'>'+(s.kind==='roof'?'Face ':'Obstáculo ')+(i+1)+' · '+num(geo.area(s.points),1)+' m²</option>').join('')}</select></label>
          ${face.kind==='roof'?field('tilt','Inclinação (°)',0,75,'any',face.tilt)+field('azimuth','Azimute (°)',0,359.99,'any',face.azimuth)+btn('rotate',face.landscape?'Usar retrato':'Usar paisagem'):''}
          ${btn('delete','Excluir contorno')}</div>`:'';
        if(face)$('#ss-face').onchange=e=>{active=+e.target.value;render()};
        summary();
      }
      let equipment=[];
      api('/api/v17/catalog').then(rows=>{
        if(!live())return;
        equipment=rows.filter(p=>!app.demo(p));
        for(const k of ['module','inverter']){
          const list=$('#ss-'+k);
          for(const p of equipment.filter(p=>app.category(p)===k||k==='inverter'&&app.category(p)==='micro')){
            list.append(new Option(p.name,p.name));
          }
        }
      }).catch(()=>{if(live())$('#ss-catalog').textContent='Catálogo indisponível. Informe o equipamento e as medidas manualmente.'});
      root.oninput=e=>{
        const el=e.target,k=el.dataset.field;
        if(!k||['long','wide'].includes(k))return;
        if(el.checkValidity()){
          const v=el.type==='number'?Number(el.value):el.value;
          if(['tilt','azimuth'].includes(k))model.shapes[active][k]=v;
          else model[k]=v;
          if(k==='hsp'){model.monthly=null;source++}
          if(k==='module'){
            const p=equipment.find(p=>app.category(p)==='module'&&p.name===v);
            if(p&&Number.isInteger(+p.power)&&p.power>=50&&p.power<=1000){
              model.watts=+p.power;input('watts').value=model.watts;
            }
          }
          if(['width','height','margin','gap'].includes(k)){
            model.shapes.forEach(s=>s.removed=[]);history=[];
          }
        }
        summary();changed();
      };
      function relocate(point,zoom){
        if(!point)throw Error('Informe latitude e longitude válidas.');
        if(model.monthly){model.hsp=4.3;input('hsp').value=model.hsp}
        model.origin=point;model.monthly=null;source++;
        $('#ss-lat').value=point[0];$('#ss-lon').value=point[1];
        map.setView(point,zoom);
        if(background.value==='plan')background.value=record.satelliteKey?'sat':'map';
        backdrop();render();changed();
      }
      function printPlan(){
        // A fixed vector plan keeps the whole roof in the print area, even after zooming.
        const points=model.shapes.flatMap(s=>s.points);
        const xs=points.map(p=>p[0]),ys=points.map(p=>-p[1]);
        const x=Math.min(...xs),y=Math.min(...ys),w=Math.max(...xs)-x,h=Math.max(...ys)-y;
        const pad=Math.max(w,h)*.03;
        const polygon=(pts,fill)=>'<polygon points="'+pts.map(([a,b])=>a+','+(-b)).join(' ')+'" fill="'+fill+'" stroke="#47566a" stroke-width="0.6" vector-effect="non-scaling-stroke"/>';
        const plan='<svg viewBox="'+[x-pad,y-pad,w+2*pad,h+2*pad].join(' ')+'">'+
          model.shapes.map(s=>polygon(s.points,s.kind==='roof'?'#e5eaf2':'#df805e')).join('')+
          result.cells.filter(c=>c.active).map(c=>polygon(c.rect,'#234b79')).join('')+'</svg>';
        const details=model.shapes.map((s,i)=>s.kind==='roof'?'Face '+(i+1)+' · '+num(geo.area(s.points),1)+' m² · inclinação '+num(s.tilt,1)+'° · azimute '+num(s.azimuth,1)+'°':'').filter(Boolean);
        $('#ss-print').innerHTML=plan+'<p>'+details.join('<br>')+'</p><p>'+result.total+' × '+model.watts+' Wp · '+esc(model.module)+'<br>Inversor · '+esc(model.inverter||'a definir')+'</p><p>Recuo de '+num(model.margin,2)+' m · intervalo de '+num(model.gap,2)+' m</p>';
        window.print();
      }
      async function run(id){
        if(id==='save'){if(tool)throw Error('Conclua o desenho antes de salvar.');return save()}
        if(id==='quote'||id==='print'){
          if(tool||!result?.total)throw Error('Conclua o layout primeiro.');
          await save();if(!live()||saved!==dirty||!result?.total)return;
          if(id==='print'){printPlan();return}
          return quote(leadId,null,{kwp:+result.kwp.toFixed(3),surface:model.surface,
            summary:'Estudo solar v'+revision+' · '+result.total+' × '+model.watts+' Wp · '+num(result.kwp,3)+' kWp.'});
        }
        if(id==='nasa'){
          if(!model.origin)throw Error('Localize o imóvel antes de consultar a irradiação.');
          const n=++source,[latitude,longitude]=model.origin;
          const data=await request('/api/v21/irradiance',{latitude,longitude});
          if(!live()||n!==source)return;
          if(!data.monthly||data.monthly.length!==12||!(data.hsp>0))throw Error('Consulta incompleta. Revise a HSP manualmente.');
          model.hsp=data.hsp;input('hsp').value=data.hsp;model.monthly=data.monthly.map(m=>m.hsp);
          summary();changed();return;
        }
        if(id==='undo'){
          if(tool){draft.pop();paint();return}
          if(history.length){model.shapes=JSON.parse(history.pop());render();changed()}return;
        }
        if(id==='fit'){fit();return}
        if(id==='cancel'){tool='';draft=[];paint();return}
        if(id==='finish'){addShape(tool,draft);return}
        if(tool)throw Error('Conclua ou cancele o desenho atual.');
        if(['pin','locate','city'].includes(id)){
          if(model.shapes.length&&!await app.confirm('Mover todos os contornos para o novo local e limpar a série de irradiação?'))return;
          if(id==='locate')relocate(coords($('#ss-lat').value,$('#ss-lon').value),21);
          if(id==='pin'){
            if(!model.origin)throw Error('Informe as coordenadas ou escolha o município.');
            const p=map.getCenter();relocate(coords(p.lat.toFixed(7),p.lng.toFixed(7)),21);
          }
          if(id==='city'){
            if(!lead.city||!lead.state)throw Error('Cliente sem município e UF. Informe as coordenadas.');
            const r=await api('/api/v21/municipality?'+new URLSearchParams({city:lead.city,uf:lead.state}));
            if(live()){relocate(coords(r.latitude,r.longitude),14);hint('Centro aproximado do município. Localize o imóvel e use “Usar centro do mapa”.')}
          }
          return;
        }
        if(id==='rectangle'){
          if(!input('wide').reportValidity()||!input('long').reportValidity())return;
          const [x,y]=xy(map.getCenter()),a=+input('wide').value/2,b=+input('long').value/2;
          addShape('roof',[[x-a,y-b],[x+a,y-b],[x+a,y+b],[x-a,y+b]]);return;
        }
        if(id==='roof'||id==='obstacle'){
          if(id==='obstacle'&&!model.shapes.some(s=>s.kind==='roof'))throw Error('Desenhe o telhado primeiro.');
          tool=id;paint();return;
        }
        if(id==='rotate'||id==='delete'){
          snapshot();
          if(id==='delete')model.shapes.splice(active,1);
          else{const s=model.shapes[active];s.landscape=!s.landscape;s.removed=[]}
          render();changed();
        }
      }
      root.onclick=async e=>{
        const b=e.target.closest('[data-do]');if(!b)return;
        const id=b.dataset.do;
        if(b.dataset.busy)return;
        b.dataset.busy='1';
        try{await run(id)}catch(e){if(live())toast(e.message,true)}finally{delete b.dataset.busy}
      };
      if(model.origin){background.value=record.satelliteKey?'sat':'map';backdrop()}
      render();fit();
    }
  }
  window.SolarStudy={mount};
})();
