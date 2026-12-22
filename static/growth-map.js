/* Prospecção V900: o mapa para achar o lugar, a rota do dia e o que aconteceu em cada visita.
   Carrega logo depois do app.js (guarda as peças que ele entrega). Quem chama é growth-ui.js. */
self.svGrowthApp=self.svApp;
self.GrowthMap=function(K){
  const {C,app,btn,esc,uiIcon,modal,close,toast,api,request,$,$$,today,rel,br,paint,go,select}=K;
  const M={places:null,mode:'achar',kind:'mercado',found:null,sel:'',day:'',q:'',near:null,busy:'',msg:'',city:null,me:null,extra:false,view:null};
  const G={};/* mapa e camadas, guardados entre uma pintura e outra */
  const KEY='sv-growth-view';
  const kind=()=>C.KINDS.find(k=>k.id===M.kind)||C.KINDS[0];
  const live=()=>(M.places||[]).filter(p=>!p.leadId);
  const stops=(d=M.day)=>live().filter(p=>p.visit?.date===d).sort((a,b)=>(a.visit.order||999)-(b.visit.order||999)||String(a.name).localeCompare(b.name));
  const doneOn=d=>(M.places||[]).map(p=>({p,h:(p.contactHistory||[]).filter(h=>h.channel==='Visita'&&C.localDay(h.at)===d).pop()})).filter(x=>x.h);
  const get=id=>(M.places||[]).find(p=>p.id===id)||(M.found||[]).find(p=>p.osm===id||p.id===id);
  const saved=f=>f.osm&&(M.places||[]).find(p=>p.osm===f.osm);
  const m2=v=>Math.round(v).toLocaleString('pt-BR')+' m²';
  const where=p=>[p.address,p.city].filter(Boolean).join(', ');
  const upsert=x=>{M.places=[x,...M.places.filter(y=>y.id!==x.id)];return x};

  async function load(){
    M.day=M.day||today();
    const [places,usage]=await Promise.all([api('/api/prospect'),M.extra===false?api('/api/prospect/usage').catch(()=>[]):null]);
    M.places=(places||[]).map(p=>({...p,lat:p.lat==null?undefined:+p.lat,lon:p.lon==null?undefined:+p.lon}));
    if(usage)M.extra=usage.some?.(x=>['tavily','registry'].includes(x.name)&&x.configured)?'sim':'nao';
    if(new URLSearchParams(location.hash.split('?')[1]||'').has('rota')){M.mode='rota';M.day=today()}
  }

  /* ---------- fora do CRM: OpenStreetMap, sem chave ---------- */
  let gate=Promise.resolve();
  const slow=run=>{const p=gate.then(run);gate=p.catch(()=>{}).then(()=>new Promise(r=>setTimeout(r,1100)));return p};
  const memo=new Map();
  const get2=async(url,ms)=>{const r=await fetch(url,{referrerPolicy:'origin',signal:AbortSignal.timeout(ms)});if(!r.ok)throw Error(String(r.status));return r.json()};
  const town=a=>({city:a?.city||a?.town||a?.village||a?.municipality||'',uf:String(a?.['ISO3166-2-lvl4']||'').slice(3)});
  const street=a=>[[a?.road,a?.house_number].filter(Boolean).join(', '),a?.suburb||a?.neighbourhood||a?.quarter].filter(Boolean).join(' - ');
  /* endereço: Nominatim e, quando ele não responde, Photon. Os dois usam os mesmos dados do OpenStreetMap */
  const nomi={
    find:async q=>{const r=(await get2('https://nominatim.openstreetmap.org/search?limit=1&countrycodes=br&format=jsonv2&accept-language=pt-BR&addressdetails=1&q='+encodeURIComponent(q),7000))[0];return r?{lat:+r.lat,lon:+r.lon,box:r.boundingbox?.map(Number),...town(r.address)}:null},
    at:async p=>{const r=await get2(`https://nominatim.openstreetmap.org/reverse?zoom=18&format=jsonv2&accept-language=pt-BR&addressdetails=1&lat=${p.lat}&lon=${p.lon}`,7000);return {address:street(r.address),...town(r.address)}}
  };
  const phAddr=a=>({city:a.type==='city'?a.name:a.city||'',uf:C.UFS[C.norm(a.state)]||''});
  const photon={
    find:async q=>{const r=(await get2('https://photon.komoot.io/api/?limit=5&countrycode=BR&q='+encodeURIComponent(q),12000)).features?.find(f=>f.properties.countrycode==='BR');if(!r)return null;const [lon,lat]=r.geometry.coordinates,e=r.properties.extent;return {lat,lon,box:e?[Math.min(e[1],e[3]),Math.max(e[1],e[3]),Math.min(e[0],e[2]),Math.max(e[0],e[2])]:null,...phAddr(r.properties)}},
    at:async p=>{const a=(await get2(`https://photon.komoot.io/reverse?limit=1&lat=${p.lat}&lon=${p.lon}`,12000)).features?.[0]?.properties;if(!a)return {address:'',city:'',uf:''};return {address:[[a.street||(a.type==='street'?a.name:''),a.housenumber].filter(Boolean).join(', '),a.district||a.locality].filter(Boolean).join(' - '),...phAddr(a)}}
  };
  let geo=[nomi,photon];
  const ask=(what,arg)=>{const k=what+JSON.stringify(arg);if(memo.has(k))return memo.get(k);const p=slow(async()=>{let got=null,ok=false;for(const g of geo.slice()){try{got=await g[what](arg);ok=true;if(got)break}catch{geo=[...geo.filter(x=>x!==g),g]}}if(!ok)throw Error('O serviço de endereços não respondeu. Tente de novo em instantes.');return got});memo.set(k,p);p.catch(()=>memo.delete(k));return p};
  const find=text=>ask('find',text),lookup=p=>ask('at',{lat:p.lat,lon:p.lon});
  /* servidores que aceitam uso em qualquer projeto. O overpass-api.de não entra: a regra dele não permite uso comercial */
  const HOSTS=['https://ovp.dresel.systems/api-sa/interpreter','https://overpass.private.coffee/api/interpreter'];
  async function overpass(q){
    let last;for(const h of HOSTS){try{const r=await fetch(h,{method:'POST',body:new URLSearchParams({data:q}),referrerPolicy:'origin',signal:AbortSignal.timeout(26000)});if(!r.ok)throw Error(String(r.status));const j=await r.json();if(j.remark&&/error|timed out/i.test(j.remark)&&!j.elements?.length)throw Error('tempo');return j}catch(e){last=e}}
    throw Object.assign(Error('O mapa público está ocupado agora. Espere um minuto e procure de novo.'),{cause:last});
  }

  /* ---------- mapa ---------- */
  let ready=null;
  const lib=()=>ready??=new Promise((ok,no)=>{if(self.L)return ok();const c=document.createElement('link');c.rel='stylesheet';c.href='/static/vendor/leaflet/leaflet.css?v=194';const s=document.createElement('script');s.src='/static/vendor/leaflet/leaflet.js?v=194';s.onload=ok;s.onerror=()=>{ready=null;no(Error('O mapa não carregou. Atualize a página.'))};c.onload=c.onerror=()=>document.head.append(s);document.head.append(c)});
  async function mount(){
    const slot=$('#gx-map');if(!slot)return;
    await lib();if(!slot.isConnected)return;
    if(!G.map){
      G.el=document.createElement('div');G.el.className='gm-canvas';slot.append(G.el);
      G.map=self.L.map(G.el,{zoomControl:false,attributionControl:true,minZoom:4,maxZoom:19});
      G.map.attributionControl.setPrefix(false);self.L.control.zoom({position:'bottomright',zoomInTitle:'Aproximar',zoomOutTitle:'Afastar'}).addTo(G.map);
      self.L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,referrerPolicy:'origin',attribution:'<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap</a>'}).addTo(G.map);
      G.line=self.L.layerGroup().addTo(G.map);G.pins=self.L.layerGroup().addTo(G.map);
      start();
      G.map.on('moveend',()=>{const c=G.map.getCenter();try{localStorage.setItem(KEY,JSON.stringify([c.lat,c.lng,G.map.getZoom()]))}catch{}});
      G.map.on('contextmenu',e=>placeForm({lat:+e.latlng.lat.toFixed(6),lon:+e.latlng.lng.toFixed(6)}));
    }else slot.append(G.el);
    G.map.invalidateSize();draw();
    if(!G.watch){G.watch=new ResizeObserver(()=>G.map.invalidateSize());G.watch.observe(G.el)}
  }
  function start(){
    let v=null;try{v=JSON.parse(localStorage.getItem(KEY)||'null')}catch{}
    const pts=live().filter(C.hasPoint),day=stops().filter(C.hasPoint);
    if(M.mode==='rota'&&day.length)fit(day);else if(Array.isArray(v)&&v.length===3)G.map.setView([v[0],v[1]],v[2]);else if(pts.length)fit(pts);else{G.map.setView([-12.5,-48],4);M.first=true}
  }
  const fit=list=>{const p=list.filter(C.hasPoint);if(!G.map||!p.length)return;if(p.length===1)G.map.setView([p[0].lat,p[0].lon],Math.max(16,G.map.getZoom()));else G.map.fitBounds(p.map(x=>[x.lat,x.lon]),{padding:[46,46],maxZoom:16})};
  function pin(p,cls,label,id){
    const mk=self.L.marker([p.lat,p.lon],{icon:self.L.divIcon({className:'',html:`<i class="gm-pin ${cls} ${M.sel===id?'on':''}">${label}</i>`,iconSize:[30,30],iconAnchor:[15,15]}),title:p.name,alt:p.name,keyboard:true,zIndexOffset:M.sel===id?900:cls==='stop'?400:0}).addTo(G.pins);
    mk.on('click',()=>{M.sel=id;if(M.mode==='achar'&&!M.found?.some(f=>f.osm===id))M.mode=p.visit?.date===M.day?'rota':'lugares';paint();reveal()});
  }
  function draw(){
    if(!G.map)return;G.pins.clearLayers();G.line.clearLayers();
    const day=stops(),on=new Set(day.map(p=>p.id));
    if(M.mode==='achar')for(const f of M.found||[])if(C.hasPoint(f)&&!saved(f))pin(f,'new','',f.osm);
    for(const p of live())if(!on.has(p.id)&&C.hasPoint(p)&&(M.mode!=='rota'))pin(p,p.status==='Arquivado'?'off':'keep','',p.id);
    if(M.mode==='lugares')for(const p of M.places.filter(p=>p.leadId&&C.hasPoint(p)))pin(p,'won',uiIcon('gx-check',14),p.id);
    day.forEach((p,i)=>C.hasPoint(p)&&pin(p,'stop',i+1,p.id));
    if(M.me){self.L.circleMarker([M.me.lat,M.me.lon],{radius:7,color:'#fff',weight:2,fillColor:'#3b82f6',fillOpacity:1}).addTo(G.pins)}
    const path=[M.me,...day].filter(C.hasPoint).map(p=>[p.lat,p.lon]);
    if(M.mode==='rota'&&path.length>1)self.L.polyline(path,{color:getComputedStyle(document.documentElement).getPropertyValue('--accent')||'#8b5cf6',className:'gm-line',weight:4}).addTo(G.line);
  }
  const reveal=()=>{const r=$('#gx .gm-side .on')||$('#gx .gm-detail');r?.scrollIntoView({block:'nearest',behavior:'smooth'})};
  const focus=p=>{if(G.map&&C.hasPoint(p))G.map.setView([p.lat,p.lon],Math.max(G.map.getZoom(),16))};

  /* ---------- procurar ---------- */
  async function searchHere(){
    if(!G.map)return;const k=kind(),need=k.roofs?15:13;M.sel='';
    if(G.map.getZoom()<(M.first?5:4)||(M.first&&G.map.getZoom()<9)){M.msg='Primeiro diga onde: digite uma cidade ou bairro no mapa.';paint();$('#gx [name=onde]')?.focus();return}
    if(G.map.getZoom()<need)G.map.setZoom(need,{animate:false});
    const b=G.map.getBounds(),box=[b.getSouth(),b.getWest(),b.getNorth(),b.getEast()];
    M.busy='achar';M.msg='';M.found=null;const seq=M.seq=(M.seq||0)+1;paint();
    try{const raw=await overpass(C.query(k,box));if(seq!==M.seq)return;M.found=C.parse(raw,k,box);M.msg=M.found.length?'':`O mapa público não tem ${k.label.toLowerCase()} marcados nesta área. Mova o mapa, tente outro tipo ou adicione o lugar.`}
    catch(e){if(seq!==M.seq)return;M.found=[];M.msg=e.message}
    finally{if(seq===M.seq){M.busy='';paint()}}
  }
  async function goTo(text){
    if(!text.trim())return;M.busy='onde';paint();
    try{const r=await find(text);if(!r){toast('Não achei esse lugar. Tente com a cidade e o estado.',true);return}
      M.first=false;M.near=text;M.city={city:r.city,uf:r.uf};M.mode='achar';
      const wide=r.box&&Math.max(r.box[1]-r.box[0],r.box[3]-r.box[2])>.12;
      if(r.box&&!wide)G.map.fitBounds([[r.box[0],r.box[2]],[r.box[1],r.box[3]]],{maxZoom:16});else G.map.setView([r.lat,r.lon],14);
      if(G.map.getZoom()<14)G.map.setZoom(14,{animate:false});
      M.busy='';await searchHere();
    }catch(e){toast(e.message,true)}finally{if(M.busy==='onde')M.busy='';paint()}
  }
  const position=()=>new Promise((ok,no)=>navigator.geolocation?navigator.geolocation.getCurrentPosition(p=>ok({lat:p.coords.latitude,lon:p.coords.longitude}),()=>no(Error('O navegador não liberou a localização. Digite a cidade ou o bairro.')),{enableHighAccuracy:true,timeout:12000}):no(Error('Este aparelho não informa a localização.')));
  async function fromServer(){
    M.busy='extra';paint();
    try{const c=G.map.getCenter(),t=M.city?.city?M.city:await lookup({lat:+c.lat.toFixed(5),lon:+c.lng.toFixed(5)});if(!t.city||!t.uf)throw Error('Escolha primeiro a cidade no mapa.');
      const x=await request('/api/prospect/radar',{segment:kind().segment==='Outros'?'Indústrias':kind().segment,uf:t.uf,city:t.city,web:true,structured:true}),have=new Set((M.found||[]).map(f=>C.norm(f.name)));
      const more=(x.companies||[]).filter(p=>!have.has(C.norm(p.name))&&!M.places.some(q=>q.id===p.id)).map(p=>({...p,osm:'',id:p.id,roof:0,segment:p.segment||kind().segment}));
      M.found=[...(M.found||[]),...more];toast(more.length?C.plural(more.length,'empresa nova','empresas novas')+' em cadastros públicos':'Nenhuma empresa nova nos cadastros públicos');
    }catch(e){toast(e.message,true)}finally{M.busy='';paint()}
  }

  /* ---------- telas ---------- */
  const roof=v=>v?`<span class="gm-roof" title="Telhado visto no mapa: ${m2(v)}" aria-hidden="true"><i style="--s:${Math.min(1,Math.sqrt(v/4000)).toFixed(2)}"></i></span>`:'<span class="gm-roof none" aria-hidden="true"></span>';
  const facts=p=>[p.roof?`${m2(p.roof)} de telhado`:'',where(p)||(p.segment==='Outros'?'':p.segment)].filter(Boolean).join(' · ');
  const DAYS=()=>{const t=today();return [[t,'Hoje'],[C.addDays(t,1),'Amanhã']]};
  function achar(){
    const p=M.sel&&(M.found||[]).find(f=>(f.osm||f.id)===M.sel);if(p)return detail(p);
    const k=kind(),list=M.found;
    return `<div class="gm-kinds" role="group" aria-label="O que procurar">${C.KINDS.map(x=>`<button type="button" data-gx="kind" data-id="${x.id}" aria-pressed="${x.id===M.kind}">${esc(x.label)}</button>`).join('')}</div>
      <p class="gm-why">${esc(k.why)}</p>
      ${M.busy==='achar'?`<div class="gx-wait" role="status"><i></i>Procurando ${esc(k.label.toLowerCase())} nesta parte do mapa</div>`:list===null?`<div class="gx-blank"><i>${uiIcon('prospecting',26)}</i><b>${M.first?'Onde você quer prospectar?':'Procure na área que está no mapa'}</b><p>${M.first?'Digite a cidade ou o bairro no mapa e escolha o tipo de lugar.':'Escolha o tipo de lugar acima ou mova o mapa.'}</p>${M.first?'':btn('Procurar '+k.label.toLowerCase(),'search','','primary','gx-search')}</div>`
      :`${M.msg?`<div class="gx-blank small"><p>${esc(M.msg)}</p></div>`:`<div class="gm-count"><b>${C.plural(list.length,'lugar','lugares')}</b><span>${list.some(f=>f.roof)?'maior telhado primeiro':''}</span></div>`}
      <div class="gm-list">${list.map(f=>{const s=saved(f),id=f.osm||f.id;return `<div class="gm-row"><button type="button" class="gm-open" data-gx="pick" data-id="${esc(id)}">${roof(f.roof)}<span><b>${esc(f.name)}</b><small>${esc(facts(f))}</small></span></button>${s?`<span class="gm-in">${s.leadId?'No funil':s.visit?.date?'Na rota '+esc(rel(s.visit.date)):'Salvo'}</span>`:`<button type="button" class="gm-add" data-gx="add" data-id="${esc(id)}" aria-label="Pôr ${esc(f.name)} na rota de ${esc(rel(M.day))}">${uiIcon('gx-plus',18)}</button>`}</div>`}).join('')}</div>`}
      ${M.extra==='sim'&&list?`<div class="gm-more">${btn(M.busy==='extra'?'Procurando':'Procurar também em cadastros públicos','extra',M.busy?'disabled':'')}</div>`:''}`;
  }
  function detail(p){
    const s=saved(p)||(p.contactHistory||p.created?p:null),x=s||p,pt=C.hasPoint(x),tel=C.phone55(x.phone),hist=(x.contactHistory||[]).slice().reverse();
    return `<div class="gm-detail"><button type="button" class="gm-back" data-gx="unpick">${uiIcon('gx-back',16)}<span>Voltar</span></button>
      <h2>${esc(x.name)}</h2><p>${esc([x.segment==='Outros'?'':x.segment,where(x)].filter(Boolean).join(' · ')||'Endereço ainda não encontrado')}</p>
      ${x.roof?`<div class="gm-fact">${roof(x.roof)}<div><b>${m2(x.roof)} de telhado</b><small>Usando metade, cabem perto de ${Number(C.roofKwp(x.roof)).toLocaleString('pt-BR')} kWp. Conta feita pelo desenho do prédio no mapa, só para comparar.</small></div></div>`:''}
      ${pt?`<div class="gm-look"><a class="btn outline" href="${esc(C.satellite(x))}" target="_blank" rel="noopener">${uiIcon('gx-sat',16)}<span>Ver o telhado</span></a><a class="btn outline" href="${esc(C.street(x))}" target="_blank" rel="noopener">${uiIcon('gx-eye',16)}<span>Ver a fachada</span></a></div>`:''}
      ${x.leadId?`<div class="gx-note">${uiIcon('gx-check',18)}<span>Já está no Funil de vendas.</span>${btn('Abrir','lead',`data-id="${esc(x.leadId)}"`)}</div>`:`<div class="gm-plan"><p>${x.visit?.date?`Na rota de <b>${esc(rel(x.visit.date))}</b>. Mudar para`:'Pôr na rota de visita de'}</p><div>${DAYS().map(([d,l])=>btn(l,'plan',`data-id="${esc(s?.id||p.osm||p.id)}" data-day="${d}"`,x.visit?.date===d?'outline':d===today()?'primary':'outline',d===today()?'gx-route':'')).join('')}<label class="gm-date"><span>Outro dia</span><input type="date" data-gx-plan="${esc(s?.id||p.osm||p.id)}" min="${today()}"></label></div></div>`}
      ${tel||x.website?`<div class="gm-look">${tel?`<a class="btn outline" href="tel:+${tel}">${uiIcon('gx-phone',16)}<span>${esc(x.phone)}</span></a>`:''}${x.website?`<a class="btn outline" href="${esc(x.website)}" target="_blank" rel="noopener">${uiIcon('gx-link',16)}<span>Site</span></a>`:''}</div>`:''}
      ${s&&!s.leadId?`<div class="gm-tools">${btn('Registrar visita','result',`data-id="${esc(s.id)}"`,'outline','gx-check')}${btn('Editar','edit',`data-id="${esc(s.id)}"`)}${btn('Apagar','drop',`data-id="${esc(s.id)}"`)}</div>`:''}
      ${hist.length?`<h3>O que já aconteceu</h3><ol class="gm-hist">${hist.map(h=>`<li><time>${br(C.localDay(h.at))}</time><div><b>${esc(h.outcome)}</b>${h.person?` com ${esc(h.person)}`:''}${h.note?`<p>${esc(h.note)}</p>`:''}<small>${esc(h.by||'')}</small></div></li>`).join('')}</ol>`:''}</div>`;
  }
  function rota(){
    const p=M.sel&&M.places.find(x=>x.id===M.sel);
    const list=stops(),done=doneOn(M.day),t=today(),links=C.routeLinks(list,matchMedia('(pointer:coarse)').matches),dist=C.total(list,M.me);
    const label=M.day===t?'Hoje':M.day===C.addDays(t,1)?'Amanhã':M.day===C.addDays(t,-1)?'Ontem':new Date(M.day+'T12:00:00').toLocaleDateString('pt-BR',{weekday:'long'});
    let prev=M.me;
    return `<div class="gm-day"><button type="button" data-gx="day" data-n="-1" aria-label="Dia anterior">${uiIcon('gx-back',18)}</button><label><b>${esc(label[0].toUpperCase()+label.slice(1))}</b><span>${br(M.day)}</span><input type="date" data-gx-day value="${M.day}" aria-label="Escolher o dia"></label><button type="button" class="next" data-gx="day" data-n="1" aria-label="Próximo dia">${uiIcon('gx-back',18)}</button></div>
      ${list.length?`<ol class="gm-track">${list.map((x,i)=>{const d=prev&&C.hasPoint(x)&&C.hasPoint(prev)?C.km(prev,x):null;if(C.hasPoint(x))prev=x;return `${d!==null?`<li class="gap"><span>${d<1?Math.round(d*1000)+' m':d.toFixed(1).replace('.',',')+' km'}</span></li>`:''}<li class="stop ${M.sel===x.id?'on':''}" draggable="true" data-gx-stop="${esc(x.id)}"><i>${i+1}</i><div><button type="button" class="gm-name" data-gx="look" data-id="${esc(x.id)}"><b>${esc(x.name)}</b><small>${esc(where(x)||x.segment)}</small></button>${x.contactHistory?.length?`<small class="gm-last">${esc(x.contactHistory.at(-1).outcome)}${x.contactHistory.at(-1).person?', '+esc(x.contactHistory.at(-1).person):''} em ${br(C.localDay(x.contactHistory.at(-1).at)).slice(0,5)}</small>`:''}<div class="gm-act">${M.day<=t?btn('Registrar visita','result',`data-id="${esc(x.id)}"`,i===0&&M.day===t?'primary':'outline'):''}<a class="gm-ic" href="${esc(C.routeLinks([x])[0]?.url||'#')}" target="_blank" rel="noopener" aria-label="Ir até ${esc(x.name)}">${uiIcon('gx-go',17)}</a>${i?`<button type="button" class="gm-ic" data-gx="up" data-id="${esc(x.id)}" aria-label="Subir ${esc(x.name)}">${uiIcon('gx-up',17)}</button>`:''}<button type="button" class="gm-ic" data-gx="unplan" data-id="${esc(x.id)}" aria-label="Tirar ${esc(x.name)} da rota">${uiIcon('gx-x',17)}</button></div></div></li>`}).join('')}</ol>
      <footer class="gm-foot"><p>${C.plural(list.length,'parada','paradas')}${dist?`, ${dist.toFixed(1).replace('.',',')} km em linha reta`:''}</p><div>${links.map(l=>`<a class="btn primary" href="${esc(l.url)}" target="_blank" rel="noopener">${uiIcon('gx-go',16)}<span>${links.length>1?`Rota ${l.from} a ${l.to}`:'Abrir no Google Maps'}</span></a>`).join('')}${list.length>2||M.me&&list.length>1?btn('Melhor ordem','best','','outline','gx-spark'):''}${btn(M.me?'Atualizar onde estou':'Sair de onde estou','me','','outline','gx-pin')}</div></footer>`
      :done.length?'':`<div class="gx-blank"><i>${uiIcon('gx-route',26)}</i><b>Nenhuma parada ${esc(rel(M.day)||'neste dia')}</b><p>Ache um lugar no mapa e toque no +. Ele entra nesta rota.</p>${btn('Achar lugares','mode','data-id="achar"','primary','gx-search')}</div>`}
      ${done.length?`<div class="gm-done"><h3>${C.plural(done.length,'visita feita','visitas feitas')}</h3>${done.map(({p:x,h})=>`<button type="button" data-gx="look" data-id="${esc(x.id)}"><b>${esc(x.name)}</b><span class="tag ${x.leadId?'green':h.outcome===C.OUTCOMES.sem_interesse?'gray':'orange'}">${x.leadId?'Foi para o funil':esc(h.outcome)}</span></button>`).join('')}</div>`:''}`;
  }
  function lugares(){
    const p=M.sel&&M.places.find(x=>x.id===M.sel);if(p)return detail(p);
    const t=today(),q=C.norm(M.q),all=M.places.filter(x=>!q||C.norm([x.name,x.address,x.city,x.segment,x.person].join(' ')).includes(q));
    const late=x=>x.visit?.date&&x.visit.date<t;
    const groups=[['Visita que passou do dia',all.filter(x=>!x.leadId&&late(x))],['Já têm dia marcado',all.filter(x=>!x.leadId&&x.visit?.date>=t).sort((a,b)=>a.visit.date.localeCompare(b.visit.date))],['Esperando um dia',all.filter(x=>!x.leadId&&!x.visit?.date&&x.status!=='Arquivado')],['Viraram negócio',all.filter(x=>x.leadId)],['Sem interesse',all.filter(x=>!x.leadId&&x.status==='Arquivado'&&!x.visit?.date)]].filter(g=>g[1].length);
    const month=M.places.flatMap(x=>(x.contactHistory||[]).filter(h=>h.channel==='Visita'&&C.localDay(h.at).slice(0,7)===t.slice(0,7)).map(h=>h.outcome)),won=month.filter(o=>o===C.OUTCOMES.interessado).length;
    if(!M.places.length)return `<div class="gx-blank"><i>${uiIcon('gx-pin',26)}</i><b>Nenhum lugar salvo</b><p>Os lugares que você põe na rota ficam aqui, com tudo o que aconteceu em cada visita.</p>${btn('Achar lugares','mode','data-id="achar"','primary','gx-search')}</div>`;
    return `${month.length?`<p class="gm-month"><b>${C.plural(month.length,'visita','visitas')}</b> neste mês, <b>${won}</b> ${won===1?'foi':'foram'} para o funil</p>`:''}
      <label class="gm-q"><span class="sr">Buscar lugar salvo</span>${uiIcon('gx-search',16)}<input type="search" data-gx-q value="${esc(M.q)}" placeholder="Buscar lugar salvo"></label>
      ${groups.map(([name,list],i)=>`<details class="gm-group" ${name==='Sem interesse'&&!q?'':'open'} data-k="g${i}"><summary>${esc(name)}<span>${list.length}</span></summary><div class="gm-list">${list.slice(0,80).map(x=>`<div class="gm-row"><button type="button" class="gm-open" data-gx="look" data-id="${esc(x.id)}">${roof(x.roof)}<span><b>${esc(x.name)}</b><small>${esc(x.visit?.date?rel(x.visit.date)+(where(x)?' · '+where(x):''):facts(x))}</small></span></button>${x.leadId?'':`<button type="button" class="gm-add" data-gx="add" data-id="${esc(x.id)}" aria-label="Pôr ${esc(x.name)} na rota de hoje">${uiIcon('gx-plus',18)}</button>`}</div>`).join('')}</div></details>`).join('')||'<div class="gx-blank small"><p>Nada com esse nome.</p></div>'}
      <div class="gm-more">${btn('Baixar planilha','csv','','outline','gx-down')}<button type="button" class="btn outline" data-prospect-action="import"><span>Trazer de uma planilha</span></button></div>`;
  }
  const TABS=()=>[['achar','Achar'],['rota','Rota',stops(M.day).length],['lugares','Meus lugares']];
  const subtitle=()=>{const n=stops(today()).length;return n?C.plural(n,'visita','visitas')+' na rota de hoje':'Ache empresas no mapa, monte a rota e volte com o lead'};
  function page(){
    return K.top('Prospecção',subtitle(),btn('Como funciona','help','','outline','gx-help')+btn('Adicionar lugar','new','','primary','gx-plus'))+K.guide()+
      `<div class="gm ${M.mode}"><section class="gm-map" aria-label="Mapa"><div id="gx-map"></div><form id="gx-where" class="gm-where"><label><span class="sr">Onde procurar</span>${uiIcon('gx-search',17)}<input name="onde" placeholder="Cidade, bairro ou rua" autocomplete="off" maxlength="150"></label><button type="button" data-gx="here" aria-label="Usar onde estou">${uiIcon('gx-pin',18)}</button><button type="submit" class="btn primary">Ir</button></form>
      <div class="gm-here">${btn('Procurar nesta área','search','','outline','gx-search')}</div></section>
      <aside class="gm-side panel"><nav class="gm-tabs" role="tablist">${TABS().map(([k,l,c])=>`<button type="button" role="tab" data-gx="mode" data-id="${k}" aria-selected="${M.mode===k}">${l}${c?`<b>${c}</b>`:''}</button>`).join('')}</nav><div class="gm-body" id="gx-side">${side()}</div></aside></div>`;
  }
  const side=()=>({achar,rota:()=>{const p=M.sel&&M.places.find(x=>x.id===M.sel&&M.look);return p?detail(p):rota()},lugares})[M.mode]();
  /* só a lateral muda; o mapa fica onde está */
  function refresh(){
    const s=$('#gx-side');if(!s)return false;const open=[...s.querySelectorAll('details')].filter(d=>!d.open).map(d=>d.dataset.k),top=s.scrollTop,same=G.mode===M.mode+M.sel;
    s.innerHTML=side();for(const k of open){const d=s.querySelector(`details[data-k="${k}"]`);if(d&&!M.q)d.open=false}if(same)s.scrollTop=top;else s.scrollTop=0;G.mode=M.mode+M.sel;
    $$('#gx .gm-tabs button').forEach((b,i)=>{const [k,l,c]=TABS()[i];b.setAttribute('aria-selected',M.mode===k);b.innerHTML=l+(c?`<b>${c}</b>`:'')});
    const sub=$('#gx .gx-head p');if(sub)sub.textContent=subtitle();
    const g=$('#gx .gm');g.className='gm '+M.mode;const w=$('#gx-where [type=submit]');if(w){w.disabled=M.busy==='onde'}
    draw();return true;
  }

  /* ---------- ações ---------- */
  async function keep(p,date){
    if(p.created&&p.id){if(date){const r=await request('/api/prospect/route',{date,ids:[...stops(date).map(x=>x.id).filter(x=>x!==p.id),p.id]},'PUT');r.forEach(upsert);return get(p.id)}return p}
    let extra={};if(C.hasPoint(p)&&(!p.address||!p.city))try{const r=await lookup(p);extra={address:p.address||r.address,city:p.city||r.city,uf:p.uf||r.uf}}catch{}
    else if(!C.hasPoint(p)&&where(p))try{const r=await find([p.address,p.city,p.uf].filter(Boolean).join(', '));if(r)extra={lat:r.lat,lon:r.lon}}catch{}
    const {name,segment,phone,website,osm,roof,lat,lon,cnpj}=p;
    const r=await request('/api/prospect/places',{name,segment:segment||'Outros',phone:phone||'',website:website||'',osm:osm||'',roof:roof||0,cnpj:cnpj||'',address:p.address||'',city:p.city||M.city?.city||'',uf:p.uf||M.city?.uf||'',...(C.hasPoint(p)?{lat,lon}:{}),...extra,date:date||''});
    return upsert(r);
  }
  async function plan(id,date,quiet){
    const p=get(id);if(!p)return;const x=await keep(p,date);if(M.sel===id&&M.mode==='achar'&&x.osm)M.sel=x.osm;
    if(date){const order=C.best(stops(date),date===today()?M.me:null).map(s=>s.id);if(order.length>1)(await request('/api/prospect/route',{date,ids:order},'PUT')).forEach(upsert)}
    if(!quiet)toast(date?`${x.name} entrou na rota de ${rel(date)}`:`${x.name} ficou em Meus lugares`);paint();
  }
  const F=(label,name,attrs='',wide='')=>`<label class="${wide}">${label}<input name="${name}" ${attrs}></label>`;
  function placeForm(p={}){
    const edit=!!p.id;
    modal(`<form id="gx-place" class="gx-form" data-id="${esc(p.id||'')}" data-lat="${p.lat??''}" data-lon="${p.lon??''}">${F('Nome do lugar','name',`required maxlength="180" value="${esc(p.name||'')}" placeholder="Ex.: Mercado do Zé"`,'wide')}
      ${select('Tipo','segment',[...new Set([...C.KINDS.filter(k=>!k.roofs).map(k=>k.segment),'Outros',p.segment].filter(Boolean))],p.segment||'Outros')}${F('Telefone','phone',`type="tel" maxlength="40" value="${esc(p.phone||'')}" placeholder="Opcional"`)}
      ${F('Endereço','address',`maxlength="250" value="${esc(p.address||'')}" placeholder="${C.hasPoint(p)&&!edit?'O ponto já está marcado no mapa':'Rua, número e bairro'}" ${C.hasPoint(p)?'':'required'}`,'wide')}
      ${F('Cidade','city',`maxlength="100" value="${esc(p.city||M.city?.city||'')}" ${C.hasPoint(p)?'':'required'}`)}${F('UF','uf',`maxlength="2" pattern="[A-Za-z]{2}" value="${esc(p.uf||M.city?.uf||'')}" ${C.hasPoint(p)?'':'required'}`)}
      ${edit?F('CNPJ','cnpj',`maxlength="24" value="${esc(p.cnpj||'')}" placeholder="Opcional"`):select('Pôr na rota','date',['Hoje','Amanhã','Depois eu decido'],'Hoje')}
      <footer>${btn('Cancelar','close')}<button type="submit" class="btn primary"><span>${edit?'Salvar':'Adicionar'}</span></button></footer></form>`,edit?'Editar lugar':'Adicionar lugar');
  }
  function resultForm(p,o=''){
    const t=today(),opts=[['interessado','Tem interesse','Vai para o Funil de vendas','gx-check'],['voltar','Pediu para voltar','Volta para a rota no dia escolhido','gx-clock'],['ausente','O responsável não estava','Tenta de novo em outro dia','gx-door'],['sem_interesse','Sem interesse','Sai da rota e fica guardado','gx-x']];
    modal(`<form id="gx-result" class="gx-form gm-result" data-id="${esc(p.id)}" data-o="${o}"><div class="gm-outs wide" role="radiogroup" aria-label="O que aconteceu">${opts.map(([v,l,s,i])=>`<label><input type="radio" name="outcome" value="${v}" required ${o===v?'checked':''}><span>${uiIcon(i,20)}<b>${l}</b><small>${s}</small></span></label>`).join('')}</div>
      <div class="gm-then wide"><div data-for="interessado voltar">${F('Falou com quem','person',`maxlength="120" value="${esc(p.person||'')}" placeholder="Nome e função"`)}${F('WhatsApp ou telefone','phone',`type="tel" maxlength="40" value="${esc(p.phone||'')}"`)}</div>
      <div data-for="interessado">${F('Conta de luz por mês','bill',`inputmode="numeric" maxlength="12" value="${p.bill||''}" placeholder="R$"`)}</div>
      <div data-for="interessado voltar ausente"><label><span data-gx-when>Quando voltar</span><input type="date" name="nextDate" min="${t}" value="${C.nextWork(t)}"></label></div>
      <label class="wide" data-for="interessado voltar ausente sem_interesse">Anotação<textarea name="note" rows="2" maxlength="1000" placeholder="Opcional"></textarea></label></div>
      <footer>${btn('Cancelar','close')}<button type="submit" class="btn primary"><span>Salvar</span></button></footer></form>`,p.name);
  }
  function csv(){
    const cell=v=>'"'+String(v??'').replace(/^[=+\-@\t\r]/,"'$&").replace(/"/g,'""')+'"',cols=[['name','Nome'],['segment','Tipo'],['address','Endereço'],['city','Cidade'],['uf','UF'],['phone','Telefone'],['person','Contato'],['status','Situação']];
    const rows=[[...cols.map(c=>c[1]),'Telhado m²','Próxima visita','Última visita'].join(';'),...M.places.map(p=>[...cols.map(([k])=>cell(p[k])),cell(p.roof||''),cell(p.visit?.date||''),cell((p.contactHistory||[]).at(-1)?.outcome||'')].join(';'))];
    const u=URL.createObjectURL(new Blob(['\ufeff',rows.join('\r\n')],{type:'text/csv;charset=utf-8'})),a=document.createElement('a');a.href=u;a.download='prospeccao.csv';a.click();setTimeout(()=>URL.revokeObjectURL(u),1000);
  }
  const RUN={
    kind:async b=>{M.kind=b.dataset.id;M.mode='achar';await searchHere()},search:async()=>{M.mode='achar';await searchHere()},extra:fromServer,
    here:async()=>{const p=await position();M.me=p;M.first=false;M.city=null;G.map.setView([p.lat,p.lon],15);M.mode='achar';await searchHere()},
    me:async()=>{M.me=await position();const o=C.best(stops(),M.me).map(p=>p.id);if(o.length)(await request('/api/prospect/route',{date:M.day,ids:o},'PUT')).forEach(upsert);paint();fit([M.me,...stops()]);toast('Rota refeita a partir de onde você está')},
    mode:b=>{M.mode=b.dataset.id;M.sel='';M.look=false;paint();if(M.mode==='rota')fit(stops())},
    pick:b=>{M.sel=b.dataset.id;const p=get(M.sel);paint();focus(p)},unpick:()=>{M.sel='';M.look=false;paint()},
    look:b=>{M.sel=b.dataset.id;M.look=true;paint();focus(get(M.sel))},
    add:b=>plan(b.dataset.id,M.mode==='lugares'||M.day<today()?today():M.day),plan:b=>plan(b.dataset.id,b.dataset.day),
    unplan:async b=>{upsert(await request('/api/prospect/'+encodeURIComponent(b.dataset.id)+'/unplan',{}));paint();toast('Saiu da rota. Continua em Meus lugares')},
    up:async b=>{const l=stops().map(p=>p.id),i=l.indexOf(b.dataset.id);if(i<1)return;[l[i-1],l[i]]=[l[i],l[i-1]];(await request('/api/prospect/route',{date:M.day,ids:l},'PUT')).forEach(upsert);paint()},
    best:async()=>{const was=C.total(stops(),M.me),o=C.best(stops(),M.me).map(p=>p.id);(await request('/api/prospect/route',{date:M.day,ids:o},'PUT')).forEach(upsert);paint();const now=C.total(stops(),M.me);toast(was-now>.05?`Ordem melhor: ${(was-now).toFixed(1).replace('.',',')} km a menos`:'Esta já é a melhor ordem')},
    day:b=>{M.day=C.addDays(M.day,+b.dataset.n);M.sel='';paint();fit(stops())},
    new:()=>placeForm(),edit:b=>placeForm(get(b.dataset.id)),result:b=>resultForm(get(b.dataset.id)),csv,
    drop:b=>{const p=get(b.dataset.id);modal(`<div class="gx-form"><p class="wide">O lugar e o histórico das visitas somem. Não dá para desfazer.</p><footer class="wide">${btn('Cancelar','close')}${btn('Apagar '+p.name,'drop-yes',`data-id="${esc(p.id)}"`,'primary')}</footer></div>`,'Apagar este lugar?')},
    'drop-yes':async b=>{await request('/api/prospect/'+encodeURIComponent(b.dataset.id),undefined,'DELETE');M.places=M.places.filter(p=>p.id!==b.dataset.id);M.sel='';close();paint();toast('Lugar apagado')},
    'next-stop':()=>{close();M.mode='rota';M.sel='';paint()}
  };
  const SUBMIT={
    'gx-where':f=>goTo(f.elements.onde.value),
    'gx-place':async f=>{const v=Object.fromEntries(new FormData(f)),id=f.dataset.id;v.uf=v.uf.toUpperCase();
      let pt=f.dataset.lat?{lat:+f.dataset.lat,lon:+f.dataset.lon}:null;const old=id&&get(id),moved=old&&(old.address!==v.address||old.city!==v.city);
      if((!pt||moved)&&v.address)try{const r=await find([v.address,v.city,v.uf].join(', '));if(r)pt={lat:r.lat,lon:r.lon}}catch{}
      if(id){upsert(await request('/api/prospect/'+encodeURIComponent(id)+'/place',{...v,...(pt||{})}));close();paint();toast('Lugar salvo');return}
      const date={'Hoje':today(),'Amanhã':C.addDays(today(),1)}[v.date]||'';delete v.date;
      const x=await keep({...v,...(pt||{})},date);close();M.mode=date?'rota':'lugares';if(date)M.day=date;M.sel='';M.first=false;paint();focus(x);
      toast(C.hasPoint(x)?'Lugar adicionado':'Lugar adicionado, mas o endereço não foi achado no mapa. Para marcar o ponto, clique com o botão direito no mapa ou segure o dedo.',!C.hasPoint(x));},
    'gx-result':async f=>{const v=Object.fromEntries(new FormData(f)),id=f.dataset.id;v.bill=C.digits(String(v.bill||'').replace(/,\d{1,2}$/,''))*1||0;if(v.outcome==='sem_interesse'){v.nextDate='';v.person='';v.bill=0}
      const r=await request('/api/prospect/'+encodeURIComponent(id)+'/visit',v);upsert(r.place);M.sel='';M.look=false;paint();const left=stops(today()).length;
      if(r.leadId)modal(`<div class="gx-gone"><i>${uiIcon('gx-check',28)}</i><h3>${esc(r.place.name)} foi para o Funil de vendas</h3><p>Está em Negociação inicial${r.place.person?', com '+esc(r.place.person)+' como contato':''}${v.nextDate?' e retorno em '+br(v.nextDate):''}. O endereço, o telhado e a anotação foram junto.</p><div>${btn('Abrir no funil','lead',`data-id="${esc(r.leadId)}"`,left?'outline':'primary')}${left?btn('Próxima parada','next-stop','','primary','gx-route'):btn('Fechar','close')}</div></div>`,'Visita registrada');
      else{close();toast(v.outcome==='sem_interesse'?'Registrado. O lugar saiu da rota':'Registrado. Volta para a rota '+(rel(v.nextDate).match(/^\d/)?'de ':'')+rel(v.nextDate))}}
  };
  function change(t){
    if(t.matches('[data-gx-day]')&&t.value){M.day=t.value;M.sel='';paint();fit(stops());return true}
    if(t.matches('[data-gx-plan]')&&t.value){plan(t.dataset.gxPlan,t.value).catch(e=>toast(e.message,true));return true}
    if(t.name==='outcome'&&t.form?.id==='gx-result'){t.form.dataset.o=t.value;const w=t.form.querySelector('[data-gx-when]');w.textContent=t.value==='interessado'?'Próximo contato':'Quando voltar';return true}
  }
  function input(t){if(t.matches('[data-gx-q]')){M.q=t.value;const s=t.selectionStart;refresh();const n=$('#gx [data-gx-q]');n?.focus();n?.setSelectionRange(s,s);return true}}
  /* arrastar a parada para mudar a ordem */
  document.addEventListener('dragstart',e=>{const s=e.target.closest?.('[data-gx-stop]');if(s){G.drag=s.dataset.gxStop;e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/gx',G.drag)}});
  document.addEventListener('dragover',e=>{const s=G.drag&&e.target.closest?.('[data-gx-stop]');if(s){e.preventDefault();$$('.gx-over').forEach(x=>x.classList.remove('gx-over'));if(s.dataset.gxStop!==G.drag)s.classList.add('gx-over')}});
  document.addEventListener('dragend',()=>{G.drag=null;$$('.gx-over').forEach(x=>x.classList.remove('gx-over'))});
  document.addEventListener('drop',async e=>{const s=G.drag&&e.target.closest?.('[data-gx-stop]');if(!s)return;e.preventDefault();const l=stops().map(p=>p.id),a=l.indexOf(G.drag),b=l.indexOf(s.dataset.gxStop);l.splice(b,0,l.splice(a,1)[0]);try{(await request('/api/prospect/route',{date:M.day,ids:l},'PUT')).forEach(upsert);paint()}catch(x){toast(x.message,true)}});

  return {load,page,after:()=>{mount().catch(e=>toast(e.message,true));},refresh,RUN,SUBMIT,change,input,state:M,
    help:{what:'O lugar onde o comercial decide aonde ir. O mapa mostra empresas de verdade, com o tamanho do telhado quando o prédio está desenhado.',steps:[['Ache','Digite a cidade ou o bairro e escolha o tipo: mercado, indústria, telhados grandes. Toque em um lugar para ver o telhado por cima e a fachada.'],['Monte a rota','Toque no + para pôr o lugar na rota do dia. O CRM arruma a melhor ordem e abre o caminho no Google Maps.'],['Registre a visita','Na porta do cliente, toque em Registrar visita e diga o que aconteceu. Se pediu para voltar, ele reaparece na rota do dia certo.'],['Vira lead','Quem tem interesse vai sozinho para o Funil de vendas, com endereço, contato, conta de luz e telhado.']],foot:'Os dados do mapa vêm do OpenStreetMap, feito por voluntários: algumas empresas faltam e alguns nomes estão velhos. Faltou uma? Adicionar lugar, ou clique com o botão direito no mapa (no celular, segure o dedo).'}};
};
