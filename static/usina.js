'use strict';
/* Página que o cliente abre pelo link: a usina dele em 3D e quanto ela gera, ou deve gerar. Só leitura.
   O código do link vai no cabeçalho do pedido, nunca no endereço enviado ao servidor. */
(function(){
  const C=self.PosCore,app=document.querySelector('#app'),token=location.hash.slice(1),N=C.N,money=C.money;
  const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const end=t=>{app.innerHTML=`<p class="end">${esc(t)}</p>`};
  const days=(y,m)=>new Date(Date.UTC(y,m+1,0)).getUTCDate();
  async function start(){
    let x;try{const r=await fetch('/api/usina',{cache:'no-store',headers:{'x-usina-token':token}}),j=await r.json().catch(()=>({}));if(!r.ok)return end(typeof j.detail==='string'?j.detail:'Não foi possível abrir agora. Tente de novo em instantes.');x=j}catch{return end('Sem internet agora. Tente de novo em instantes.')}
    const p=x.plant,Y=Number(x.today.slice(0,4)),now=Number(x.today.slice(5,7))-1;
    if(/^#[0-9a-f]{6}$/i.test(x.color)){const n=parseInt(x.color.slice(1),16),l=(.299*(n>>16)+.587*(n>>8&255)+.114*(n&255))/255;document.documentElement.style.setProperty('--brand',l>.55?`color-mix(in srgb,${x.color} 62%,#000)`:x.color)}
    const year=Array.from({length:12},(_,m)=>C.expected(p,`${Y}-${String(m+1).padStart(2,'0')}-15`)*days(Y,m)),mean=C.mean(year);
    const read=p.days.filter(d=>d[0]<x.today).slice(-30),live=read.length>0,kwh=read.reduce((a,d)=>a+d[1],0),guess=p.sim||p.stage==='proposta',top=Math.max(...year,1),dtop=Math.max(...read.map(d=>d[1]),1);
    document.title=(guess?'Sua usina solar, simulação':'Sua usina solar')+' | '+x.company;
    const logo=/^data:image\/(png|jpeg);base64,/.test(x.logo)?x.logo:/^[A-Za-z0-9+/=]{40,}$/.test(x.logo)?'data:image/png;base64,'+x.logo:'';
    app.innerHTML=`<header class="co">${logo?`<img src="${esc(logo)}" alt="${esc(x.company)}">`:esc(x.company)}</header>
      <section class="say"><h1>${esc(p.client)}, ${live?'sua usina está gerando':guess?'esta pode ser a sua usina':'sua usina está a caminho'}</h1><p>${live?`Foram ${N(kwh)} kWh nos últimos ${C.plural(read.length,'dia lido','dias lidos')}.`:`${p.kwp?N(p.kwp,2)+' kWp':'Energia solar'}${p.panels?', com '+C.plural(p.panels,'módulo','módulos'):''}${p.city?', em '+esc(p.city):''}. Gire a casa com o dedo.`}</p></section>
      ${guess?'<p class="note"><b>Simulação.</b> A casa é um modelo e os números são estimativas pelo sol da sua região. O projeto final pode mudar.</p>':''}
      <section class="view"><div id="house"><p>Montando a casa em 3D</p></div><button type="button" id="sun" hidden>Ver o dia passar</button></section>
      <div class="main"><section class="card big"><dl><dt>${live?'Economia estimada no período':'Geração média por mês'}</dt><dd>${live?money(kwh*x.tariff):N(mean)+' kWh'}</dd></dl>${live?'':`<dl><dt>Economia estimada por mês</dt><dd>${money(mean*x.tariff)}</dd></dl>`}<small>Conta feita com a energia a R$ ${Number(x.tariff).toLocaleString('pt-BR',{minimumFractionDigits:2,maximumFractionDigits:2})} por kWh. A conta de luz ainda tem a taxa mínima da distribuidora.</small></section>
      <section class="card"><h2>${live?'Dia a dia':'Quanto deve gerar em cada mês'}</h2>${live?`<div class="bars days">${read.map(d=>`<div title="${C.br(d[0])}: ${N(d[1],1)} kWh"><i style="height:${Math.max(2,d[1]/dtop*150).toFixed(0)}px"></i></div>`).join('')}</div><p style="color:var(--soft)">De ${C.br(read[0][0])} a ${C.br(read.at(-1)[0])}</p>`:`<div class="bars">${year.map((v,m)=>`<div class="${m===now?'now':''}"><b>${N(v)}</b><i style="height:${(v/top*130).toFixed(0)}px"></i>${C.MES[m].slice(0,3)}</div>`).join('')}</div>`}</section></div>
      <section class="card"><dl class="facts">${[['Potência',p.kwp?N(p.kwp,2)+' kWp':''],['Módulos',p.panels||''],['Inversor',p.inverter],['Telhado',p.roof],['Cidade',[p.city,p.uf].filter(Boolean).join(', ')],['Ligada em',p.installedAt?p.installedAt.split('-').reverse().join('/'):'']].filter(f=>f[1]).map(([a,b])=>`<div><dt>${a}</dt><dd>${esc(b)}</dd></div>`).join('')}</dl></section>`;
    const host=document.querySelector('#house'),b=document.querySelector('#sun');
    try{const e=await self.Pos3D.mount(host,{pad:()=>({top:10,bottom:50}),spots:()=>{},hour:(h,on)=>{b.textContent=on?`${String(Math.floor(h)).padStart(2,'0')}h${String(Math.floor(h%1*6)*10).padStart(2,'0')}`:'Ver o dia passar'},lost:()=>{}});
      host.querySelector('p')?.remove();const d=read.at(-1),want=d?C.expected(p,d[0]):0;e.set({key:'u',roof:p.roof,panels:p.panels||Math.max(4,Math.round((p.kwp||5)/.6)),ratio:d&&want?d[1]/want:1,health:'ok',hour:10.2});b.hidden=false;b.onclick=()=>e.passDay()}
    catch{host.innerHTML='<p>Este aparelho não abre a casa em 3D. Os números abaixo continuam valendo.</p>'}
  }
  start();
})();
