/* Central de atendimento V900, lado do SolarViewer: a caixa de entrada de quem responde.
   Usado em /administracao (admin.js) e, na demonstração, dentro do CRM. */
self.SupportDesk=(function(){
  const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const KIND={erro:'Algo deu errado',duvida:'Dúvida',ideia:'Sugestão',assinatura:'Assinatura'};
  const READY=['Recebemos e já estamos olhando. Volto aqui assim que tiver a resposta.','Pronto, já foi corrigido. Atualize a página e teste de novo, por favor.','Pode me mandar uma foto da tela e me dizer em que botão você tocou?'];
  const ago=v=>{const m=Math.max(0,Math.round((Date.now()-Date.parse(v))/6e4));return m<60?(m<2?'agora':'há '+m+' min'):m<1440?'há '+Math.round(m/60)+' h':'há '+Math.round(m/1440)+(Math.round(m/1440)===1?' dia':' dias')};
  const when=v=>new Date(v).toLocaleString('pt-BR',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'});
  const pages={};
  const NAMES={dashboard:'Visão geral',leads:'Leads de Tráfego',pipeline:'Funil de vendas',proposals:'Propostas',marketplace:'Catálogo de equipamentos',contacts:'Clientes',contracts:'Contratos',engineering:'Projetos',surveys:'Visitas técnicas',homologations:'Homologações',purchases:'Compras',deliveries:'Logística',installations:'Instalações',workorders:'Ordens de serviço',transactions:'Financeiro',commissions:'Comissões','solar-financing':'Financiamentos',tasks:'Tarefas',plants:'Usinas',monitoring:'Monitoramento',maintenance:'Manutenção',prospecting:'Prospecção',assistant:'SolarViewer AI',campaigns:'Marketing',support:'Central de atendimento',settings:'Configurações',team:'Equipe',branding:'Identidade da empresa'};
  function bubbles(t,src,mine){return `<ol class="sd-talk">${t.messages.map(m=>`<li class="${m.side===mine?'me':''}"><div>${m.image?`<a href="${esc(src(m))}" target="_blank" rel="noopener"><img src="${esc(src(m))}" alt="Imagem enviada"></a>`:''}<p>${esc(m.text)}</p></div><small>${esc(m.side===mine?'Você':m.author)}, ${when(m.at)}</small></li>`).join('')}</ol>`}
  /* o: {list, reply(id,texto,resolver), resolve(id,sim), image(m), toast, page(nome)} */
  function mount(root,o){
    const st=pages[o.key||'x']??={sel:'',tab:'espera',data:null};let draft='';
    const page=p=>{const n=o.page?.(p);return n&&n!==p?n:NAMES[p]||p};
    async function load(){st.data=await o.list();draw()}
    function draw(){
      if(!root.isConnected)return;const all=st.data?.threads||[],by=s=>all.filter(t=>t.status===s),wait=by('espera').sort((a,b)=>a.updated.localeCompare(b.updated)),tabs=[['espera','Esperando você',wait],['respondido','Respondidas',by('respondido')],['resolvido','Resolvidas',by('resolvido')]];
      const list=tabs.find(t=>t[0]===st.tab)[2],t=all.find(x=>x.id===st.sel);
      root.innerHTML=`<div class="sd ${t?'open':''}"><section class="sd-list"><nav role="tablist">${tabs.map(([k,l,x])=>`<button type="button" role="tab" data-sd="tab" data-id="${k}" aria-selected="${st.tab===k}">${l}<b>${x.length}</b></button>`).join('')}</nav>
        ${list.map(x=>`<button type="button" class="sd-row ${x.id===st.sel?'on':''}" data-sd="open" data-id="${esc(x.id)}"><span><b>${esc(x.company||'Empresa')}</b><time>${ago(x.updated)}</time></span><em>${esc(KIND[x.kind]||'Dúvida')}</em><p>${esc(x.messages.at(-1)?.text||'')}</p></button>`).join('')||`<p class="sd-none">${st.tab==='espera'?'Ninguém esperando resposta.':'Nada aqui.'}</p>`}</section>
        <section class="sd-pane">${t?`<header><button type="button" class="sd-back" data-sd="back">Voltar</button><div><h2>${esc(t.company||'Empresa')}</h2><p>${esc([t.author,t.email].filter(Boolean).join(', '))}</p></div>${t.status==='resolvido'?'<button type="button" class="btn outline secondary" data-sd="reopen">Reabrir</button>':'<button type="button" class="btn outline secondary" data-sd="solve">Marcar resolvida</button>'}</header>
          <p class="sd-ctx">${[KIND[t.kind],t.page&&'estava em '+page(t.page),t.device].filter(Boolean).map(esc).join(' · ')}</p>${bubbles(t,o.image,'solarviewer')}
          <form class="sd-form"><div class="sd-ready">${READY.map((r,i)=>`<button type="button" data-sd="ready" data-id="${i}">${esc(r.split(/[.?]/)[0])}</button>`).join('')}</div><textarea name="text" rows="3" maxlength="3000" required placeholder="Sua resposta" aria-label="Sua resposta">${esc(draft)}</textarea><footer><button type="submit" class="btn outline secondary" value="1">Responder e resolver</button><button type="submit" class="btn primary">Responder</button></footer></form>`
        :`<div class="sd-none big"><b>${wait.length?'Escolha uma conversa':'Tudo respondido'}</b><p>${st.data?.email?'Cada mensagem nova também chega no seu e-mail'+(st.data.notify?', '+esc(st.data.notify):'')+'.':'Conecte um e-mail em Integrações para ser avisado de cada mensagem nova.'}</p></div>`}</section></div>`;
      const talk=root.querySelector('.sd-talk');if(talk)talk.scrollTop=talk.scrollHeight;
    }
    root.onclick=async e=>{const b=e.target.closest('[data-sd]');if(!b)return;const a=b.dataset.sd;try{
      if(a==='tab'){st.tab=b.dataset.id;st.sel=''}else if(a==='open'){st.sel=b.dataset.id;draft=''}else if(a==='back')st.sel='';
      else if(a==='ready'){draft=READY[+b.dataset.id];draw();root.querySelector('textarea')?.focus();return}
      else if(a==='solve'||a==='reopen'){await o.resolve(st.sel,a==='solve');st.tab=a==='solve'?'resolvido':'espera';await load();return}
      draw()}catch(x){o.toast(x.message,true)}};
    root.onsubmit=async e=>{const f=e.target.closest('.sd-form');if(!f)return;e.preventDefault();e.stopPropagation();const s=e.submitter;f.querySelectorAll('[type=submit]').forEach(x=>x.disabled=true);
      try{await o.reply(st.sel,f.elements.text.value,s?.value==='1');draft='';st.tab=s?.value==='1'?'resolvido':'respondido';await load();o.toast('Resposta enviada')}catch(x){o.toast(x.message,true);f.querySelectorAll('[type=submit]').forEach(x=>x.disabled=false)}};
    root.oninput=e=>{if(e.target.name==='text')draft=e.target.value};
    root.innerHTML='<p class="sd-none">Carregando</p>';return load().catch(x=>{root.innerHTML=`<p class="sd-none">${esc(x.message)}</p>`});
  }
  return {mount,bubbles,KIND,ago};
})();
