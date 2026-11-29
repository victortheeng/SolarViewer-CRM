'use strict';
const token=location.hash.slice(1),status=document.querySelector('#status');let ready=false,pdfUrl='';
const headers={'x-quote-token':token};
async function get(path){const r=await fetch(path,{headers,cache:'no-store'});if(!r.ok){let message='Proposta indisponível.';try{const x=await r.json();if(typeof x.detail==='string')message=x.detail}catch{}throw Error(message)}return r}
async function activity(first=false){if(!ready||document.visibilityState!=='visible'||!token)return;try{await fetch('/api/v23/public/quote/activity?first='+first,{method:'POST',headers,cache:'no-store'})}catch{}}
async function show(){const x=await(await get('/api/v17/public/quote')).json();const blob=await(await get('/api/v17/public/quote/pdf')).blob();pdfUrl=URL.createObjectURL(blob);document.querySelector('#company').textContent=x.company;document.querySelector('#pdf').src=pdfUrl;document.querySelector('#open').href=pdfUrl;document.querySelector('#download').href=pdfUrl;document.querySelector('#document').hidden=false;document.querySelector('#tools').hidden=false;status.textContent='Documento comercial · somente visualização';ready=true;await activity(true)}
show().catch(e=>{status.textContent=e.message});setInterval(()=>activity(false),20000);document.addEventListener('visibilitychange',()=>activity(false));
