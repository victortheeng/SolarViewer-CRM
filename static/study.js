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
      const entry=(k,title)=>'<label>'+title+'<input data-field="'+k+'" maxlength="240" placeholder="Modelo ou referência" value="'+esc(model[k])+'"></label>';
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
            <small>Pré-estudo com coordenadas · azimute de 0° ao norte, 90° a leste. Um dia típico por mês, 35% de radiação difusa e albedo de 20%. Sombra direta no centro dos módulos, em planta. Evite repetir essas perdas no campo acima.</small>
          </section>
        </aside>`;
      const input=k=>$('[data-field="'+k+'"]');
      input('surface').value=model.surface;
      status(revision?'Salvo · v'+revision:'Novo estudo');
      const address=[lead.address,lead.city,lead.state].filter(Boolean).join(', ');
      const board=$('.ss-board'),local=$('details.ss-block'),equipmentBlock=$('section.ss-block'),energy=$('.ss-right section:last-child');
      local.open=false;
      local.querySelector('summary').textContent='Coordenadas e configuração do satélite';
      const bg=$('#ss-background');
      board.prepend(local);
      const locator=document.createElement('div');
      locator.className='ss-row ss-search';
      locator.innerHTML='<label>Endereço da instalação<input id="ss-place" maxlength="240" placeholder="Rua, número, cidade e UF"></label>'+btn('search','Buscar imóvel')+'<a id="ss-external" target="_blank" rel="noopener noreferrer" class="btn outline">Ver no Google Maps ↗</a>';
      locator.append(bg.closest('label'));
      board.prepend(locator);
      $('#ss-place').value=address;
      const message=document.createElement('small');
      message.id='ss-location';message.setAttribute('role','status');locator.after(message);
      const linkMap=()=>{
        const p=model.origin;
        $('#ss-external').href=p?'https://www.google.com/maps/@?api=1&map_action=map&center='+p.join('%2C')+'&zoom=19&basemap=satellite':'https://www.google.com/maps/search/?api=1&query='+encodeURIComponent($('#ss-place').value||'Brasil');
      };
      linkMap();
      $('#ss-place').oninput=()=>{$('#ss-external').href='https://www.google.com/maps/search/?api=1&query='+encodeURIComponent($('#ss-place').value)};
      $('#ss-place').onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();$('[data-do="search"]').click()}};
      if(record.manageMap)local.insertAdjacentHTML('beforeend','<div class="ss-row"><label>Chave pública MapTiler da empresa<input id="ss-key" autocomplete="off" maxlength="128" placeholder="Restrita ao domínio do CRM"></label>'+btn('key','Ativar satélite')+btn('unkey','Remover chave')+'</div><small>Use uma chave pública autorizada para uso comercial. Ela ficará visível para a equipe. Nunca informe uma chave privada.</small>');
      message.textContent=model.origin?'Confira o telhado antes de desenhar.':'Use o endereço ou informe as coordenadas. A planta funciona sem localização.';
      const technical=window.SolarDesign.mount({root,m:model,$,esc,num,lead,leadId,api,request,save,changed,
        confirm:app.confirm,toast,render,snapshot,getResult:()=>result,live,ready:()=>!tool&&valid,canProject:record.canProject});
      const steps=document.createElement('nav');
      steps.className='ss-steps';steps.setAttribute('aria-label','Etapas do estudo');
      const stages=[locator,board.querySelector('.ss-tools'),equipmentBlock,technical.panel,energy,$('.ss-summary')];
      ['Local','Telhado','Equipamentos','Elétrica','Simulação','Resumo'].forEach((name,i)=>{
        const b=document.createElement('button');b.type='button';b.textContent=name;
        b.onclick=()=>{if(stages[i]===technical.panel)$('#sd-advanced').open=true;steps.querySelectorAll('button').forEach(el=>el.removeAttribute('aria-current'));b.setAttribute('aria-current','step');stages[i].scrollIntoView({block:'start',behavior:'smooth'})};
        steps.append(b);
      });
      content.before(steps);
      $('.ss-tools').insertAdjacentHTML('beforeend',btn('move','Mover módulo')+btn('restore','Restaurar posições'));
      board.querySelector('#ss-hint').insertAdjacentHTML('afterend','<div class="ss-row" id="ss-light"><label>Mês da sombra<select id="ss-month">'+ 'Jan Fev Mar Abr Mai Jun Jul Ago Set Out Nov Dez'.split(' ').map((m,i)=>'<option value="'+i+'">'+m+'</option>').join('')+'</select></label><label>Hora solar <output id="ss-time">15h</output><input type="range" min="6" max="18" step="1" value="15" id="ss-hour"></label><small id="ss-sun"></small></div>');
      $('#ss-hour').oninput=$('#ss-month').onchange=()=>paint();
      let moving=false,picked=null,locSeq=0;
      async function findPlace(auto=false){
        const q=$('#ss-place').value.trim();
        if(!q)throw Error('Preencha o endereço para buscar.');
        const token=++locSeq;
        message.textContent='Localizando endereço…';
        try{
          const url='https://photon.komoot.io/api/?limit=5&countrycode=BR&q='+encodeURIComponent(q);
          const response=await fetch(url,{signal:AbortSignal.timeout(8500),referrerPolicy:'origin'});
          if(!response.ok)throw Error();
          const {features}=await response.json();
          if(!live()||token!==locSeq||q!==$('#ss-place').value.trim())return;
          const hit=features?.find(f=>f.properties.countrycode==='BR');
          if(!hit)throw Error();
          const [lon,lat]=hit.geometry.coordinates,p=coords(lat,lon);
          if(!p)throw Error();
          const info=hit.properties;
          if(model.shapes.length||tool||dirty||model.origin||model.monthly){
            if(auto){message.textContent='Localização mantida. Use Buscar imóvel para mudar.';return}
            if(!await app.confirm('Mover o estudo para o endereço encontrado e limpar a série solar?')){message.textContent='Localização mantida.';return}
          }
          if(!live()||token!==locSeq||tool)return;
          relocate(p,info.housenumber?20:17,false);
          message.textContent='Local aproximado · '+[info.street||info.name,info.housenumber,info.city,info.state].filter(Boolean).join(', ')+' · Photon / OpenStreetMap. Ajuste o mapa e confirme o centro.';
        }catch{
          if(live()&&token===locSeq)message.textContent='Endereço não localizado. Confira a cidade e o número ou informe as coordenadas.';
        }
      }
      locator.insertAdjacentHTML('afterend','<div class="ss-row ss-pin">'+btn('pin','Confirmar centro do mapa')+'<small>Norte para cima · A primeira aresta orienta as fileiras.</small></div>');
      local.querySelector('[data-do="pin"]').remove();
      

      const background=$('#ss-background');
      const aerial=new Option('Foto aérea','photo');
      background.add(aerial);
      const photoBox=document.createElement('details');
      photoBox.className='ss-photo';
      photoBox.innerHTML='<summary>Foto aérea própria</summary><small>Use uma imagem vertical com norte para cima. Informe a largura total em metros. A imagem reduzida será salva no estudo e centralizada na origem.</small><div class="ss-row"><label>Imagem<input id="ss-file" type="file" accept="image/jpeg,image/png,image/webp"></label><label>Largura real (m)<input id="ss-span" type="number" step="any" min="1" max="1000" value="'+(model.photo?.width||30)+'"></label>'+btn('photo','Aplicar foto')+btn('clearphoto','Remover foto')+'</div>';
      local.after(photoBox);
      async function setPhoto(){
        const file=$('#ss-file').files[0],width=+$('#ss-span').value;
        if(!$('#ss-span').reportValidity()||width<1)throw Error('Confira a largura da imagem.');
        if(!file&&!model.photo)throw Error('Selecione uma imagem.');
        let photo=model.photo;
        if(file){
          if(file.size>15*1024*1024||!['image/png','image/webp','image/jpeg'].includes(file.type))throw Error('Use JPG, PNG ou WebP de até 15 MB.');
          const img=await createImageBitmap(file);
          const canvas=document.createElement('canvas'),scale=Math.min(1,1600/Math.max(img.width,img.height));
          canvas.width=Math.max(1,Math.round(img.width*scale));canvas.height=Math.max(1,Math.round(img.height*scale));
          canvas.getContext('2d').drawImage(img,0,0,canvas.width,canvas.height);img.close();
          let data;
          for(const quality of [.82,.65,.45,.3]){
            data=canvas.toDataURL('image/jpeg',quality);if(data.length<=520000)break;
          }
          if(data.length>520000)throw Error('Reduza o tamanho da imagem.');
          photo={data,ratio:canvas.height/canvas.width};
        }
        if(!live())return;
        if(photo.ratio*width>2000||photo.ratio>10||photo.ratio<.1)throw Error('Confira a proporção e a largura da foto.');
        locSeq++;model.photo={...photo,width};background.value='photo';backdrop();fit();changed();photoBox.open=false;
      }
      const origin=()=>model.origin||[0,0], scale=()=>111319.490793*Math.cos(origin()[0]*Math.PI/180);
      const ll=([x,y])=>[origin()[0]+y/111319.490793,origin()[1]+x/scale()];
      const xy=p=>[(p.lng-origin()[1])*scale(),(p.lat-origin()[0])*111319.490793];
      map=L.map($('#ss-map'),{maxZoom:25,minZoom:3,zoomAnimation:false,doubleClickZoom:false,preferCanvas:true,zoomSnap:.5}).setView(origin(),21);
      L.control.scale({imperial:false}).addTo(map);
      drawing=L.layerGroup().addTo(map);
      resize=new ResizeObserver(()=>{if(live()){map.invalidateSize({pan:true,animate:false});if(model.shapes.length&&!tool)fit()}});resize.observe($('#ss-map'));
      function backdrop(){
        $('#ss-map').classList.toggle('ss-located',!!model.origin&&['sat','map'].includes(background.value));
        if(layer){map.removeLayer(layer);layer=null}
        if(background.value==='photo'){
          if(!model.photo){background.value='plan';photoBox.open=true;return}
          const a=model.photo.width/2,b=a*model.photo.ratio;
          layer=L.imageOverlay(model.photo.data,[ll([-a,-b]),ll([a,b])]).addTo(map);
          return;
        }
        const sat=background.value==='sat';
        if(background.value==='plan')return;
        if(!model.origin){background.value='plan';local.open=true;hint('Informe coordenadas ou localize o município primeiro.');return}
        const url=sat?'https://api.maptiler.com/tiles/satellite-v2/{z}/{x}/{y}.jpg?key='+encodeURIComponent(record.satelliteKey):'https://tile.openstreetmap.org/{z}/{x}/{y}.png';
        layer=L.tileLayer(url,{maxNativeZoom:sat?20:19,maxZoom:25,referrerPolicy:'origin',attribution:sat?
          '<a href="https://www.maptiler.com/copyright/" target="_blank" rel="noopener">© MapTiler</a> · <a href="https://www.openstreetmap.org/copyright">© OpenStreetMap</a>':
          '<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap</a>'});
        layer.on('tileerror',()=>hint('Imagem indisponível nesta área. Use a planta ou ajuste o zoom.'));
        layer.addTo(map);
      }
      background.onchange=()=>{backdrop();if(background.value==='photo')fit()};
      function fit(){
        const p=model.shapes.flatMap(s=>s.points.map(ll));
        if(p.length)map.fitBounds(p,{padding:[32,32],maxZoom:25,animate:false});
        else if(background.value==='photo'&&layer)map.fitBounds(layer.getBounds(),{animate:false,padding:[8,8]});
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
        if(!valid||root.querySelector('[data-spec]:invalid'))throw Error('Confira as medidas e os campos destacados.');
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
        const sunPanel=$('#ss-light');
        sunPanel.hidden=!model.shapes.some(s=>s.kind==='obstacle');
        const time=+$('#ss-hour').value;
        $('#ss-time').textContent=time+'h';
        const v=model.origin?geo.sun(model.origin[0],+$('#ss-month').value,time):null;
        $('#ss-sun').textContent=!v?'Localize o imóvel para calcular sombras.':v[2]<=0?'Sol abaixo do horizonte.':'Elevação solar de '+num(Math.asin(v[2])*180/Math.PI,1)+'°';
        $('[data-do="move"]').setAttribute('aria-pressed',String(moving));
        $('[data-do="restore"]').hidden=!model.shapes.some(s=>Object.keys(s.moves||{}).length);
        drawing.clearLayers();
        model.shapes.forEach((s,i)=>path(s.points,s.kind==='obstacle'?{color:'#dc6235',fillOpacity:.45}:{color:i===active?'#8952ff':'#598da0',dashArray:'6 4'}));
        for(const c of result?.cells||[]){
          const panel=path(c.rect,{color:c.active?'#94c9fd':'#9378c8',weight:1,fillColor:'#103c72',fillOpacity:c.active?.92:.04,interactive:!tool,bubblingMouseEvents:false});
          panel.on('click',()=>{
            if(moving){
              if(!c.active&&picked){place(geoCenter(c));return}
              picked=c.active?c:null;paint();return;
            }
            const next=structuredClone(model.shapes),faceNext=next[c.index];
            faceNext.removed=c.active?[...faceNext.removed,c.key]:faceNext.removed.filter(k=>k!==c.key);
            try{geo.layout({...model,shapes:next})}catch(e){toast(e.message,true);return}
            snapshot();active=c.index;
            const face=model.shapes[active];
            face.removed=c.active?[...face.removed,c.key]:face.removed.filter(k=>k!==c.key);
            render();changed();
          });
        }
        if(v&&v[2]>0&&!sunPanel.hidden)for(const poly of geo.shadows(model.shapes,v))path(poly,{weight:0,fillColor:'#2b192e',fillOpacity:.37});
        if(picked)path(picked.rect,{color:'#ffbb31',weight:3,fillOpacity:.2});
        if(draft.length){
          L.polyline(draft.map(ll),{color:'#7954df',interactive:false}).addTo(drawing);
          draft.forEach(p=>L.circleMarker(ll(p),{radius:4,color:'#6946b8',fillOpacity:1,interactive:false}).addTo(drawing));
        }
        $('#ss-map').classList.toggle('drawing',!!tool);
        for(const id of ['finish','cancel'])$('[data-do="'+id+'"]').hidden=!tool;
        $('[data-do="finish"]').disabled=draft.length<3;
        $('[data-do="undo"]').disabled=tool?!draft.length:!history.length;
        hint(moving?(picked?'Clique no novo centro ou use as setas para mover 5 cm.':'Selecione o módulo que deseja mover.'):tool?'Marque os cantos em ordem e conclua o desenho. '+draft.length+' pontos.':model.shapes.length?'Toque nos módulos para retirar ou recolocar. A distribuição é uma estimativa em planta.':'Desenhe uma face ou insira um retângulo com as medidas do telhado.');
      }
      const geoCenter=c=>c.rect[0].map((v,i)=>(v+c.rect[2][i])/2);
      function place(dest){
        if(!picked)return;
        const start=geoCenter(picked);
        try{
          const shapes=geo.move(model,picked,dest.map((v,i)=>v-start[i]));
          snapshot();model.shapes=shapes;active=picked.index;
          const {index,key}=picked;picked=null;render();changed();
          picked=result?.cells.find(c=>c.index===index&&c.key===key);paint();
        }catch(e){toast(e.message,true)}
      }
      $('#ss-map').addEventListener('keydown',e=>{
        const step={ArrowUp:[0,.05],ArrowDown:[0,-.05],ArrowRight:[.05,0],ArrowLeft:[-.05,0]}[e.key];
        if(step&&picked){e.stopPropagation();e.preventDefault();place(geoCenter(picked).map((v,i)=>v+step[i]))}
      },true);
      map.on('click',e=>{if(moving){place(xy(e.latlng));return}if(tool&&draft.length<40){draft.push(xy(e.latlng));paint()}});
      function summary(){
        valid=[...root.querySelectorAll('[data-field]')].every(i=>['long','wide'].includes(i.dataset.field)||i.checkValidity());
        const out=$('#ss-output');
        try{
          if(!valid)throw Error('Revise os campos do estudo.');
          result=geo.layout(model);
          if(picked)picked=result.cells.find(c=>c.index===picked.index&&c.key===picked.key&&c.active);
          const {total,kwp,annual,average,months,meters,cells}=result;
          const stat=(title,value)=>'<div><small>'+title+'</small><strong>'+value+'</strong></div>';
          const coverage=model.consumption?num(100*average/model.consumption,1)+'%':'—';
          out.innerHTML='<div class="ss-main">'+num(kwp,3)+' <span>kWp</span></div><div class="ss-stats">'+
            stat('Módulos',total+' de '+cells.length)+stat('Área bruta',num(meters,1)+' m²')+
            stat('Média mensal',num(average)+' kWh')+stat('Cobertura',coverage)+
            stat('Geração anual',num(annual)+' kWh')+stat('Área dos painéis',num(total*model.width*model.height,1)+' m²')+
            stat('Sombra estimada',num(result.shadeLoss,1)+' kWh/ano')+stat('Balanço mensal',model.consumption?num(average-model.consumption,1)+' kWh':'—')+
            '</div><h4>Geração mensal · kWh</h4><div class="ss-chart">'+months.map((v,i)=>
              '<div title="'+num(v,1)+' kWh"><i style="height:'+Math.round(78*v/Math.max(1,...months))+'px"></i><small>'+'JFMAMJJASOND'[i]+'</small></div>').join('')+'</div>'+
            (!model.origin?'<small>Sem coordenadas, o cálculo usa apenas a irradiação horizontal.</small>':'')+
            (total?'':'<small>Sem módulos posicionados. Confira área, orientação e recuos.</small>');
        }catch(e){valid=false;result=null;out.textContent=e.message}
        $('#ss-source').textContent=model.monthly?'NASA POWER · médias mensais horizontais.':'HSP manual de referência, igual em todos os meses.';
        $('[data-do="quote"]').disabled=!result?.total||result.kwp>1000;
        $('[data-do="print"]').disabled=!result?.total;
        specsSummary.textContent='Editar modelos e medidas · '+model.watts+' Wp · '+num(model.width,3)+' × '+num(model.height,3)+' m';
        clearKits();technical.update();paint();
      }
      function render(){
        $('.ss-pin').hidden=!model.origin;
        $('#ss-map').classList.toggle('ss-located',!!model.origin&&['sat','map'].includes(background.value));
        active=Math.max(0,Math.min(active,model.shapes.length-1));
        const face=model.shapes[active];
        $('#ss-faces').innerHTML=face?`<div class="ss-row"><label>Contorno<select id="ss-face">${model.shapes.map((s,i)=>'<option value="'+i+'" '+(i===active?'selected':'')+'>'+(s.kind==='roof'?'Face ':'Obstáculo ')+(i+1)+' · '+num(geo.area(s.points),1)+' m²</option>').join('')}</select></label>
          ${face.kind==='roof'?field('tilt','Inclinação (°)',0,75,'any',face.tilt)+field('azimuth','Azimute (°)',0,359.99,'any',face.azimuth)+btn('rotate',face.landscape?'Usar retrato':'Usar paisagem'):field('rise','Altura acima dos módulos (m)',0,100,'any',face.rise??0)}
          ${btn('delete','Excluir contorno')}</div>`:'';
        if(face)$('#ss-face').onchange=e=>{active=+e.target.value;render()};
        summary();
      }
      const picker=document.createElement('div');
      picker.className='ss-picker';
      equipmentBlock.querySelector('h3').after(picker);
      picker.innerHTML='<div class="ss-row"><label>Buscar no catálogo<input type="search" placeholder="Marca, potência ou código"></label><button type="button" class="btn outline" id="ss-retry">Atualizar Fortlev</button></div>'+
        '<small role="status" id="ss-provider">Consultando catálogo…</small><div class="ss-pair"><label>Módulos<select id="ss-modules"></select></label><label>Inversores<select id="ss-inverters"></select></label></div>'+
        '<details id="ss-kits"><summary>Buscar kit Fortlev on-grid</summary><div class="ss-row"><label>Fases<select id="ss-phase"><option value="">Selecione</option><option value="1">Monofásico</option><option value="2">Bifásico</option><option value="3">Trifásico</option></select></label><label>Tensão (V)<select id="ss-voltage"><option value="">Selecione</option><option>127</option><option>220</option><option>380</option></select></label><button type="button" class="btn outline" id="ss-lookup">Consultar kits</button></div><div id="ss-options" role="status"></div></details>';
      const manual=document.createElement('details');
      manual.innerHTML='<summary>Editar modelos, potência e medidas</summary>';
      const names=equipmentBlock.querySelector(':scope > .ss-pair'),dims=names.nextElementSibling;
      names.before(manual);manual.append(names,dims);
      const specsSummary=manual.querySelector('summary');
      const profileBox=document.createElement('div');
      profileBox.className='ss-row';
      $('#sd-advanced').append(profileBox);
      let stock=[],profiles=[],catalogSeq=0,kitSeq=0;
      const kinds=['module','inverter'],category=p=>app.category(p)==='micro'?'inverter':app.category(p);
      const search=picker.querySelector('input'),provider=$('#ss-provider'),options=$('#ss-options');
      const ref=p=>p.source==='fortlev'?'ft:'+p.externalId:'local:'+p.id;
      const menu=k=>$('#ss-'+k+'s');
      const profile=(kind,id)=>profiles.find(x=>x.ref===id&&x.kind===kind);
      const title=p=>[p.source==='fortlev'?'Fortlev':'Interno',p.name,p.power?p.power+' W':'',p.sku].filter(Boolean).join(' · ');
      function menus(){
        const q=search.value.toLowerCase().trim().split(/\s+/);
        for(const k of kinds){
          const sel=menu(k),id=model[k+'Ref'];
          sel.replaceChildren(new Option(model[k]||'Selecione…',''));
          for(const p of stock.filter(p=>category(p)===k&&q.every(v=>title(p).toLowerCase().includes(v)))){
            sel.add(new Option(title(p)+(profile(k,ref(p))?' · ficha salva':''),ref(p)));
          }
          if(id&&[...sel.options].some(o=>o.value===id))sel.value=id;
        }
      }
      search.oninput=menus;
      async function loadCatalog(refresh=false){
        const seq=++catalogSeq;
        provider.textContent='Consultando catálogo…';
        const local=api('/api/v17/catalog').then(a=>a.filter(p=>!app.demo(p))).catch(()=>[]);
        const saved=api('/api/solar-studies/equipment/profiles').catch(()=>null);
        let remote=[],msg='';
        try{
          const state=await api('/api/fortlev/status');
          if(state.configured){
            remote=await api('/api/fortlev/catalog'+(refresh?'?refresh=true':''));
            msg='Fortlev conectada';
          }else msg='Fortlev sem conexão. Configure pelo Catálogo.';
        }catch{msg='Fortlev indisponível. Use o catálogo interno ou informe o modelo.'}
        const localRows=await local,library=await saved;
        if(!live()||seq!==catalogSeq)return;
        profiles=library||[];
        stock=[...remote,...localRows].filter(p=>p.id&&p.name&&p.name.length<=240&&p.active!==false&&kinds.includes(category(p))&&ref(p).length<=160&&(p.source!=='fortlev'||p.externalId));
        provider.textContent=msg+' · '+stock.length+' equipamentos'+(library?'':' · Fichas da empresa indisponíveis');
        menus();
      }
      $('#ss-retry').onclick=()=>loadCatalog(true);
      loadCatalog();
      function applyProduct(k,p){
        const id=ref(p),savedProfile=profile(k,id),data={...p.studySpecs};
        if(k==='inverter'){
          data.micro=app.category(p)==='micro'||/micro/i.test(p.technology||'');
          if(p.power>0)data.ac=p.power/1000;
          if(p.maxPvPower>0)data.dc=p.maxPvPower/1000;
        }
        const match=savedProfile&&!(p.power>0&&Math.abs(p.power-(k==='module'?savedProfile.watts:savedProfile.data.ac*1000))>.01);
        const other=k==='module'?'inverter':'module';
        const otherSource=profile(other,model[other+'Ref'])?.data.source;
        technical.reset(k);
        model[k]=input(k).value=p.name;model[k+'Ref']=id;
        if(match)Object.assign(data,savedProfile.data);
        if(k==='module'){
          const watts=match?savedProfile.watts:p.power;
          if(Number.isInteger(watts)&&watts>=50&&watts<=1000)model.watts=watts;
          const size=match?savedProfile:data;
          if(size.width&&size.height&&size.width>=.3&&size.height>=.3&&size.width<=4&&size.height<=4){
            if(size.width!==model.width||size.height!==model.height){
              model.shapes.forEach(s=>{s.removed=[];s.moves={}});picked=null;history=[];
            }
            model.width=size.width;model.height=size.height;
          }
          for(const key of ['width','height','watts'])input(key).value=model[key];
          if(!size.width||!size.height||watts!==model.watts)manual.open=true;
        }
        const keys=technical.groups[k==='module'?0:1][1].map(v=>v[0]);
        if(k==='inverter')keys.push('micro');
        for(const key of keys){
          if(data[key]==null)continue;
          const el=$('[data-spec="'+key+'"]');
          el.value=key==='micro'?Number(data[key]):data[key];
          if(el.checkValidity())model.design[key]=data[key];else el.value='';
        }
        model.design.source=[otherSource,data.source].filter(Boolean).filter((v,i,a)=>a.indexOf(v)===i).join(' / ').slice(0,240);
        $('[data-spec=source]').value=model.design.source;
        return (k==='module'?'Módulo':'Inversor')+' · '+(match?'ficha da empresa':savedProfile?'potência divergente, ficha ignorada':'confira os dados na ficha');
      }
      async function choose(items,kit){
        if(tool)return toast('Conclua o desenho primeiro.',true);
        if((model.design.plan||items.some(([k])=>model[k])||model.shapes.some(s=>s.removed?.length||Object.keys(s.moves||{}).length))&&
          !await app.confirm('Substituir os equipamentos selecionados e recalcular as strings? Novas dimensões restauram as posições dos módulos.')){menus();return}
        if(!live())return;
        const messages=items.map(([k,p])=>applyProduct(k,p));
        menus();render();changed();
        if(kit)messages.push('Kit consultado com '+kit.mods+' módulos e '+kit.invs+' inversores. Confira a quantidade no desenho e na proposta.');
        $('#ss-catalog').textContent=messages.join(' • ')+'. Confirme potência e medidas antes de gerar a proposta.';
      }
      for(const k of kinds){
        menu(k).onchange=()=>{
          const p=stock.find(x=>category(x)===k&&ref(x)===menu(k).value);
          if(p)choose([[k,p]]);else menus();
        };
        if(!record.manageMap)continue;
        const b=document.createElement('button');b.type='button';b.className='btn outline';
        b.textContent='Salvar ficha do '+(k==='module'?'módulo':'inversor');
        profileBox.append(b);
        b.onclick=async()=>{
          const id=model[k+'Ref'];
          if(!id)return toast('Escolha o equipamento pelo catálogo primeiro.',true);
          if(!valid||root.querySelector('[data-spec]:invalid'))return toast('Revise os campos destacados.',true);
          const body={ref:id,kind:k,data:structuredClone(model.design)};
          if(k==='module')Object.assign(body,{width:model.width,height:model.height,watts:model.watts});
          if(!await app.confirm('Confirma os dados de '+model[k]+' conforme a ficha do fabricante? A ficha ficará disponível para a empresa e substituirá a anterior.'))return;
          try{
            b.disabled=true;
            const row=await request('/api/solar-studies/equipment/profiles',body,'PUT');
            if(!live())return;
            profiles=profiles.filter(x=>x.ref!==id||x.kind!==k).concat(row);menus();toast('Ficha salva para a empresa.');
          }catch(e){toast(e.message,true)}finally{b.disabled=false}
        };
      }
      function clearKits(){kitSeq++;options.replaceChildren()}
      $('#ss-phase').onchange=$('#ss-voltage').onchange=clearKits;
      $('#ss-lookup').onclick=async()=>{
        const phase=+$('#ss-phase').value,voltage=$('#ss-voltage').value;
        if(!phase||!voltage||!result?.total||result.kwp>1000)return options.textContent='Defina fases, tensão e um layout de até 1.000 kWp.';
        const seq=++kitSeq,power=+result.kwp.toFixed(3),surface=model.surface;
        options.textContent='Consultando a Fortlev…';
        try{
          const rows=await request('/api/fortlev/kits',{phase,voltage,power,surface,city:[lead.city,lead.state].filter(Boolean).join(' - '),system:'On-grid'});
          if(!live()||seq!==kitSeq)return;
          options.textContent='Selecione para importar os modelos. Preço, quantidade e disponibilidade devem ser confirmados na proposta.';
          let count=0;
          for(const row of rows){
            const items=[],qty=[];
            for(const k of kinds){
              const parts=(row.components||[]).filter(p=>category(p)===k);
              if(!parts.length||!parts[0].id||parts.some(p=>p.id!==parts[0].id))break;
              const c=parts[0],p=stock.find(x=>ref(x)==='ft:'+c.id&&category(x)===k)||{...c,source:'fortlev',externalId:c.id};
              if(!p.name||p.name.length>240||ref(p).length>160)break;
              items.push([k,p]);qty.push(parts.reduce((n,x)=>n+Number(x.quantity),0));
            }
            if(items.length!==2)continue;
            const b=document.createElement('button');b.type='button';b.className='btn outline';
            b.textContent=items.map(([,p],i)=>qty[i]+' × '+p.name).join(' + ');
            b.onclick=()=>choose(items,{mods:qty[0],invs:qty[1]});options.append(b);
            if(++count>=6)break;
          }
          if(!count)options.textContent='Nenhum kit com um único modelo de módulo e inversor. Escolha os equipamentos pelo catálogo.';
        }catch(e){if(live()&&seq===kitSeq)options.textContent=e.message}
      };
      root.oninput=e=>{
        const el=e.target,k=el.dataset.field;
        if(!k||['long','wide'].includes(k))return;
        if(el.checkValidity()){
          const v=el.type==='number'?Number(el.value):el.value;
          if(['module','inverter','watts'].includes(k)&&model[k]!==v){
            const kind=k==='watts'?'module':k;
            technical.reset(kind);
            if(k!=='watts'){model[k+'Ref']='';menu(k).selectedIndex=0}
          }
          if(['tilt','azimuth','rise'].includes(k))model.shapes[active][k]=v;
          else model[k]=v;
          if(k==='hsp'){model.monthly=null;source++}
          if(['width','height','margin','gap'].includes(k)){
            model.shapes.forEach(s=>{s.removed=[];s.moves={}});picked=null;history=[];
          }
        }
        summary();changed();
      };
      function relocate(point,zoom,commit=true){
        if(!point)throw Error('Informe latitude e longitude válidas.');
        locSeq++;
        if(model.monthly){model.hsp=4.3;input('hsp').value=model.hsp}
        model.origin=point;model.monthly=null;source++;
        $('#ss-lat').value=point[0];$('#ss-lon').value=point[1];
        map.setView(point,zoom);
        if(['plan','photo'].includes(background.value))background.value=record.satelliteKey?'sat':'map';
        backdrop();render();linkMap();
        if(commit){message.textContent='Local definido. Confira a posição do telhado.';changed()}
        else if(model.shapes.length||revision){if(model.shapes.length)fit();changed()}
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
        technical.report();
      }
      async function run(id){
        if(id==='photo')return setPhoto();
        if(id==='clearphoto'){
          if(model.photo&&await app.confirm('Remover a foto deste estudo? Os contornos serão mantidos.')){
            model.photo=null;$('#ss-file').value='';background.value='plan';backdrop();changed();
          }
          return;
        }
        if(id==='search'){if(tool)throw Error('Conclua o desenho primeiro.');return findPlace()}
        if(id==='key'||id==='unkey'){
          const key=id==='key'?$('#ss-key').value.trim():'';
          if(id==='key'&&!/^[A-Za-z0-9_-]{8,128}$/.test(key))throw Error('Confira a chave pública do MapTiler.');
          if(!await app.confirm('Atualizar a configuração de satélite para toda a empresa?'))return;
          const settings=await request(endpoint+'/map',{public_key:key},'PUT');
          if(!live())return;
          record.satelliteKey=settings.satelliteKey;
          const opt=background.querySelector('[value=sat]');
          opt.disabled=!record.satelliteKey;opt.textContent=opt.disabled?'Satélite · requer configuração':'Satélite';
          $('#ss-key').value='';
          if(model.origin){background.value=opt.disabled?'map':'sat';backdrop()}
          toast('Configuração atualizada.');return;
        }
        if(id==='move'){if(tool)throw Error('Conclua o desenho primeiro.');moving=!moving;picked=null;paint();return}
        if(id==='restore'){snapshot();picked=null;model.shapes.forEach(s=>s.moves={});render();changed();return}
        if(id==='save'){if(tool)throw Error('Conclua o desenho antes de salvar.');return save()}
        if(id==='quote'||id==='print'){
          if(tool||!result?.total)throw Error('Conclua o layout primeiro.');
          await save();if(!live()||saved!==dirty||!result?.total)return;
          if(id==='print'){printPlan();return}
          return quote(leadId,null,{kwp:+result.kwp.toFixed(3),surface:model.surface,
            summary:'Estudo solar v'+revision+' · '+result.total+' × '+model.watts+' Wp · '+num(result.kwp,3)+' kWp.'+technical.note()});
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
        if(['undo','roof','obstacle','rotate','delete','rectangle'].includes(id)){picked=null;moving=false}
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
          else{const s=model.shapes[active];s.landscape=!s.landscape;s.removed=[];s.moves={}}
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
      if(model.photo){background.value='photo';backdrop()}else if(model.origin){background.value=record.satelliteKey?'sat':'map';backdrop()}
      render();fit();
      const autoKey='sv-study-address-opt-in';
      const consent=document.createElement('label');consent.className='ss-auto';
      consent.innerHTML='<input type="checkbox"> Buscar automaticamente novos endereços via Photon neste navegador';
      local.append(consent);
      const check=consent.querySelector('input');
      check.checked=localStorage.getItem(autoKey)==='1';
      const auto=()=>{if(check.checked&&!model.origin&&!record.layout&&lead.address&&lead.city)findPlace(true)};
      check.onchange=()=>{localStorage.setItem(autoKey,check.checked?'1':'0');auto()};
      auto();
    }
  }
  window.SolarStudy={mount};
})();
