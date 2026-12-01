/* Brazilian date entry. Keep native ISO controls for form/API compatibility. */
(()=>{
'use strict';
const desc=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value');
const fmt=v=>/^\d{4}-\d{2}-\d{2}$/.test(v)?v.split('-').reverse().join('/'):'';
function parse(v){const m=/^(\d{2})\/(\d{2})\/(\d{4})$/.exec(v);if(!m)return '';const iso=m[3]+'-'+m[2]+'-'+m[1],d=new Date(iso+'T12:00:00Z');return !isNaN(d)&&d.toISOString().slice(0,10)===iso?iso:''}
function enhance(n){
 if(n.dataset.brReady||n.closest('[data-br-date-wrap]'))return;n.dataset.brReady='1';
 const w=document.createElement('span');w.className='br-date-wrap';w.dataset.brDateWrap='1';
 const t=document.createElement('input');t.type='text';t.className='br-date-text';t.placeholder='DD/MM/AAAA';t.inputMode='numeric';t.maxLength=10;t.autocomplete='off';t.setAttribute('aria-label',(n.closest('label')?.textContent.trim()||n.getAttribute('aria-label')||'Data')+' (DD/MM/AAAA)');
 const b=document.createElement('button');b.type='button';b.className='br-date-picker';b.setAttribute('aria-label','Abrir calendário');b.title='Abrir calendário';b.innerHTML='<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18"/></svg>';
 n.before(w);w.append(t,b,n);n.classList.add('br-date-native');n.tabIndex=-1;n.setAttribute('aria-hidden','true');
 let typing=false;
 function sync(){if(typing)return;t.value=fmt(desc.get.call(n));t.required=n.required;t.disabled=n.disabled;t.readOnly=n.readOnly;b.disabled=n.disabled||n.readOnly;t.setCustomValidity('')}
 Object.defineProperty(n,'value',{configurable:true,get(){return desc.get.call(n)},set(v){desc.set.call(n,v);sync()}});
 t.addEventListener('input',e=>{e.stopPropagation();const raw=t.value.replace(/\D/g,'').slice(0,8);t.value=raw.slice(0,2)+(raw.length>2?'/'+raw.slice(2,4):'')+(raw.length>4?'/'+raw.slice(4):'');const iso=parse(t.value);typing=true;desc.set.call(n,iso);t.setCustomValidity(t.value&&(!iso||n.min&&iso<n.min||n.max&&iso>n.max)?'Informe uma data válida no formato DD/MM/AAAA.':'');n.dispatchEvent(new Event('input',{bubbles:true}));typing=false});
 t.addEventListener('change',e=>{e.stopPropagation();typing=true;n.dispatchEvent(new Event('change',{bubbles:true}));typing=false});
 n.addEventListener('input',sync);n.addEventListener('change',sync);
 n.addEventListener('invalid',e=>{if(w.getClientRects().length){e.preventDefault();t.focus();t.reportValidity()}});
 b.addEventListener('click',()=>{try{if(n.showPicker)n.showPicker();else n.focus()}catch{t.focus()}});
 n.form?.addEventListener('reset',()=>queueMicrotask(sync));new MutationObserver(sync).observe(n,{attributes:true,attributeFilter:['required','disabled','readonly','min','max','value']});sync();
}
function scan(root){if(root.nodeType!==1&&root.nodeType!==9)return;if(root.matches?.('input[type=date]'))enhance(root);root.querySelectorAll?.('input[type=date]:not([data-br-ready])').forEach(enhance)}
scan(document);new MutationObserver(records=>{for(const r of records)for(const n of r.addedNodes)scan(n)}).observe(document.documentElement,{childList:true,subtree:true});
})();
