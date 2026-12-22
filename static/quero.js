'use strict';
/* Página pública do link de captação (/quero#código) e da saída da lista (/sair#código). */
(function(){
  const code=location.hash.slice(1),leave=document.body.dataset.page==='sair',app=document.getElementById('app'),url=(leave?'/api/sair/':'/api/quero/')+encodeURIComponent(code);
  const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  async function call(body){const r=await fetch(url,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{cache:'no-store'}),j=await r.json().catch(()=>({}));if(!r.ok)throw Error(typeof j.detail==='string'?j.detail:'Não foi possível abrir agora. Tente de novo em instantes.');return j}
  const brand=x=>`<div class="co">${/^[A-Za-z0-9+/=]+$/.test(x.logo||'')&&x.logo?`<img src="data:image/${x.logo[0]==='/'?'jpeg':'png'};base64,${x.logo}" alt="${esc(x.company)}">`:esc(x.company)}</div>`;
  const done=(t,p)=>{app.innerHTML=`${brand(info)}<section class="done" role="status"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.200" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m5 12.500 4.500 4.500L19 7.500"/></svg><h1>${t}</h1><p>${p}</p></section>`;scrollTo(0,0)};
  let info={company:''};
  function want(){
    app.innerHTML=`${brand(info)}<section class="intro"><h1>Quanto a sua conta de luz pode baixar?</h1><p>Deixe seu contato. A ${esc(info.company)} faz a simulação com o valor que você paga hoje e te chama no WhatsApp.</p></section>
    <form><label>Seu nome<input name="name" required minlength="2" maxlength="120" autocomplete="name"></label><label>WhatsApp com DDD<input name="phone" type="tel" inputmode="tel" required minlength="8" maxlength="40" autocomplete="tel-national" placeholder="(81) 90000-0000"></label>
    <div class="two"><label>Cidade<input name="city" maxlength="100" autocomplete="address-level2"></label><label>Conta de luz por mês<input name="bill" inputmode="numeric" maxlength="12" placeholder="R$"></label></div>
    <label class="hp" aria-hidden="true">Site<input name="site" tabindex="-1" autocomplete="off"></label>
    <label class="tick"><input type="checkbox" name="news"><span>Quero receber novidades e ofertas da ${esc(info.company)} por WhatsApp ou e-mail. Posso sair quando quiser.</span></label>
    <p class="err" role="alert"></p><button type="submit">Quero a simulação</button><p class="fine">Seus dados vão só para a ${esc(info.company)}, para este atendimento.</p></form>`;
    app.querySelector('form').onsubmit=async e=>{e.preventDefault();const f=e.target,b=f.querySelector('button'),err=f.querySelector('.err'),v=Object.fromEntries(new FormData(f));b.disabled=true;err.textContent='';
      try{await call({name:v.name,phone:v.phone,city:v.city,bill:Number(String(v.bill).replace(/,\d{1,2}$/,'').replace(/\D/g,''))||0,news:!!v.news,site:v.site});done('Recebemos, '+esc(v.name.trim().split(/\s+/)[0])+'!',`A ${esc(info.company)} vai te chamar no WhatsApp ${esc(v.phone)}. Se puder, deixe a última conta de luz por perto.`)}catch(x){err.textContent=x.message;b.disabled=false}};
  }
  function out(){app.innerHTML=`${brand(info)}<section class="intro"><h1>Sair da lista</h1><p>Você deixa de receber novidades da ${esc(info.company)}. Mensagens sobre um orçamento ou uma obra sua continuam normais.</p></section><form><p class="err" role="alert"></p><button type="submit">Não quero mais receber</button></form>`;app.querySelector('form').onsubmit=async e=>{e.preventDefault();const b=e.target.querySelector('button');b.disabled=true;try{await call({});done('Pronto, você saiu da lista','Se mudar de ideia, é só falar com a '+esc(info.company)+'.')}catch(x){e.target.querySelector('.err').textContent=x.message;b.disabled=false}}}
  (async()=>{try{if(!code)throw Error('Este link está incompleto.');info=await call();const ink=h=>{const n=parseInt(h.slice(1),16);return ((n>>16)*299+(n>>8&255)*587+(n&255)*114)/1000>150?'#17122a':'#fff'};if(/^#[0-9a-f]{6}$/i.test(info.color||'')){document.documentElement.style.setProperty('--brand',info.color);document.documentElement.style.setProperty('--on',ink(info.color))}leave?out():want()}catch(x){app.innerHTML=`<section class="done"><h1>Link indisponível</h1><p>${esc(x.message)}</p></section>`}})();
})();
