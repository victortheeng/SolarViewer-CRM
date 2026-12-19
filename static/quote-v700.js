/* V700 items 23 and 69: summary with the system in 3D on the public proposal.
   Reads a copy of the response quote.js already requests (/api/v17/public/quote); quote.js is unchanged. */
(function(){
  const realFetch=window.fetch.bind(window);
  window.fetch=function(input,init){
    const p=realFetch(input,init);
    try{const u=new URL(typeof input==='string'?input:input.url,location.href);
      if(u.pathname==='/api/v17/public/quote')p.then(r=>{if(r.ok)r.clone().json().then(render).catch(()=>{})}).catch(()=>{})}catch{}
    return p;
  };
  const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const BRL=n=>new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(+n||0);
  function render(x){
    if(!x||document.querySelector('.qv-summary'))return;
    const items=Array.isArray(x.items)?x.items:[];
    const mods=items.filter(i=>/m[óo]dulo|placa|painel|panel/i.test([i.name,i.model].join(' '))).reduce((a,i)=>a+(+i.quantity||0),0);
    const tiles=Math.max(6,Math.min(24,mods||12)),cols=tiles>12?6:4;
    const kpis=[];
    if(+x.kwp)kpis.push(['Potência',Number(x.kwp).toLocaleString('pt-BR',{maximumFractionDigits:2})+' kWp']);
    if(mods)kpis.push(['Módulos',String(mods)]);
    if(+x.price)kpis.push(['Investimento',BRL(x.price)]);
    if(x.expires){const d=new Date(x.expires);if(!isNaN(d))kpis.push(['Válida até',d.toLocaleDateString('pt-BR')])}
    const box=document.createElement('section');box.className='qv-summary';box.setAttribute('aria-label','Resumo da proposta');
    box.innerHTML='<div class="qv-stage" aria-hidden="true"><span class="qv-sun"></span><div class="qv-array" style="grid-template-columns:repeat('+cols+',34px)">'+
      Array.from({length:tiles},(_,i)=>'<i style="animation-delay:'+(i*40)+'ms"></i>').join('')+'</div><small>ILUSTRAÇÃO · ARRASTE PARA GIRAR</small></div>'+
      '<div class="qv-facts">'+(kpis.length?'<div class="qv-kpis">'+kpis.map(([k,v])=>'<div><span>'+esc(k)+'</span><b>'+esc(v)+'</b></div>').join('')+'</div>':'')+
      (items.length?'<ul class="qv-items">'+items.slice(0,8).map(i=>'<li><span>'+esc(i.name||[i.brand,i.model].filter(Boolean).join(' '))+'</span><span>'+esc(i.quantity)+' un.</span></li>').join('')+'</ul>':'')+
      (x.paymentTerms?'<p class="qv-terms"><b>Pagamento:</b> '+esc(x.paymentTerms)+'</p>':'')+'</div>';
    const header=document.querySelector('main > header');if(!header)return;header.after(box);
    const stage=box.querySelector('.qv-stage'),arr=box.querySelector('.qv-array');let rot=-28,drag=null,auto=true;
    const reduce=matchMedia('(prefers-reduced-motion: reduce)').matches;
    stage.addEventListener('pointerdown',e=>{drag={x:e.clientX,r:rot};auto=false;stage.setPointerCapture(e.pointerId)});
    stage.addEventListener('pointermove',e=>{if(!drag)return;rot=drag.r+(e.clientX-drag.x)*.4;arr.style.setProperty('--qv-rot',rot+'deg')});
    stage.addEventListener('pointerup',()=>{drag=null});stage.addEventListener('pointercancel',()=>{drag=null});
    if(!reduce)(function spin(){if(!box.isConnected)return;if(auto){rot+=.08;arr.style.setProperty('--qv-rot',rot+'deg')}requestAnimationFrame(spin)})();
  }
})();
