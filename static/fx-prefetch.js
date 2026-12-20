/* V766: adianta a busca de kits. Quando a cidade é preenchida na Nova proposta, pede ao servidor
   (só leitura) a lista de cidades e telhados da Fortlev; o servidor guarda por 1 hora e a busca
   de kits aproveita. Não altera o formulário nem o resultado. */
(()=>{
  const done=new Map();let configured=null;
  async function connected(){
    if(configured!==null)return configured;
    try{const r=await fetch('/api/fortlev/status',{credentials:'same-origin'});configured=r.ok&&!!(await r.json()).configured}catch{configured=false}
    return configured;
  }
  async function warm(city){
    city=String(city||'').trim();if(city.length<3)return;
    const key=city.toLowerCase(),t=done.get(key);if(t&&Date.now()-t<30*60e3)return;
    done.set(key,Date.now());
    if(!(await connected()))return;
    try{await fetch('/api/fortlev/surfaces?'+new URLSearchParams({city}),{credentials:'same-origin'})}catch{}
  }
  const isProposal=f=>f&&(f.id==='v17-quote'||f.querySelector('[name=manualMode],[data-sv419-panels]'));
  document.addEventListener('change',e=>{const i=e.target;if(i&&(i.name==='deliveryCity'||i.name==='city')&&i.closest('#modal')&&isProposal(i.form||i.closest('form')))warm(i.value)},true);
  document.addEventListener('focusout',e=>{const i=e.target;if(i&&(i.name==='deliveryCity'||i.name==='city')&&i.closest('#modal')&&isProposal(i.form||i.closest('form')))warm(i.value)},true);
})();
