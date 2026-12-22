/* Regras de static/growth-core.js. Rodado por tests/test_growth_core.py. */
const assert=require('node:assert');const C=require('../static/growth-core.js');
const sq=(la,lo,m)=>{const a=m/2/110574,b=m/2/(111320*Math.cos(la*Math.PI/180));return [[la-a,lo-b],[la-a,lo+b],[la+a,lo+b],[la+a,lo-b],[la-a,lo-b]].map(([lat,lon])=>({lat,lon}))};
const box=[-8.3,-36,-8.2,-35.9],T='2026-12-22',env={today:T,now:T+'T12:00:00Z',by:'Ana'};

/* mapa: cada tipo gera uma consulta com a área e o ponto pega o telhado do prédio em volta */
for(const k of C.KINDS){const q=C.query(k,box);assert(/-8\.3\d*,-36\.?\d*,-8\.2\d*,-35\.9/.test(q),k.id);assert(k.roofs||!q.includes('~'),k.id)}
assert(Math.abs(C.area(sq(-8.25,-35.95,40))-1600)<8);
const m=C.KINDS.find(k=>k.id==='mercado');
const found=C.parse({elements:[{type:'node',id:1,lat:-8.25,lon:-35.95,tags:{name:'Mercado A',shop:'supermarket'}},{type:'way',id:2,geometry:sq(-8.25,-35.95,40),tags:{building:'yes'}},{type:'node',id:3,lat:-8.26,lon:-35.96,tags:{name:'Mercado B',shop:'convenience'}},{type:'node',id:4,lat:-9,lon:-35.96,tags:{name:'Fora',shop:'supermarket'}},{type:'node',id:5,lat:-8.26,lon:-35.96,tags:{shop:'supermarket'}}]},m,box);
assert.deepEqual(found.map(f=>f.name),['Mercado A','Mercado B']);assert(Math.abs(found[0].roof-1600)<8&&found[1].roof===0);

/* rota */
assert.equal(C.UFS[C.norm('São Paulo')],'SP');assert.equal(Object.keys(C.UFS).length,27);
const p=(id,lon,lat=-8)=>({id,name:id,lat,lon}),mix=[p('a',-35),p('c',-35.2),p('b',-35.1),p('d',-35.3),{id:'x',name:'x',address:'Rua 1',city:'Recife',uf:'PE'}];
assert.equal(C.best(mix,p('eu',-34.9)).map(s=>s.id).join(''),'abcdx');
assert(C.total(C.best(mix))<=C.total(mix));
const links=C.routeLinks(Array.from({length:9},(_,i)=>p('p'+i,-35-i/100)),true);
assert.equal(links.length,3);assert(links.every(l=>(new URL(l.url).searchParams.get('waypoints')||'').split('|').length<=3));assert(new URL(links[1].url).searchParams.get('origin').startsWith('-8,-35.03'));

/* visita */
{const way=(id,lat,lon,h,tags)=>({type:'way',id,tags,geometry:sq(lat,lon,h)}),n=(id,lat,lon,tags)=>({type:'node',id,lat,lon,tags});
 const k=C.KINDS.find(x=>x.tags&&x.tags.some(([,v])=>v.includes('supermarket')));
 const l=C.parse({elements:[n(1,-8.25,-35.95,{shop:'supermarket',name:'Super Bompreço','addr:street':'Rua A','addr:housenumber':'10'}),way(2,-8.25,-35.95,60,{building:'retail',shop:'supermarket',name:'Bompreço Piedade'}),
  way(3,-8.26,-35.96,150,{building:'retail',shop:'mall',name:'Shopping Sul'}),n(4,-8.26,-35.96,{shop:'supermarket',name:'Casa dos Frios'}),n(5,-8.27,-35.97,{shop:'convenience',name:'4490'}),n(6,-8.27,-35.96,{shop:'convenience',name:'4497 BR Mania'})]},k,box);
 assert.deepEqual(l.map(x=>x.name).sort(),['BR Mania','Bompreço Piedade','Casa dos Frios']);assert.equal(l.find(x=>/Bom/.test(x.name)).address,'Rua A, 10');
 const c=l.find(x=>/Frios/.test(x.name));assert.equal(c.roof,0);assert.equal(c.address,'Dentro de Shopping Sul')}
const place={id:'1',name:'Mercado A',lat:-8.2,lon:-35.9,roof:1600,city:'Caruaru',uf:'PE'};
const won=C.visit(place,{outcome:'interessado',person:'Carla',phone:'81 98888-0000',bill:4500,nextDate:'2026-12-23'},env);
assert.equal(won.lead.pipelinePhase,'initial');assert.equal(won.lead.source,'Prospecção');assert(won.lead.notes.includes('Carla')&&won.lead.notes.includes('4.500'));assert.equal(won.place.visit,null);
assert.equal(C.visit(place,{outcome:'voltar',nextDate:'2026-12-28'},env).place.visit.date,'2026-12-28');
assert.throws(()=>C.visit(place,{outcome:'voltar',nextDate:'2026-12-01'},env));assert.throws(()=>C.visit(place,{outcome:'interessado'},env));assert.throws(()=>C.visit({...place,leadId:'9'},{outcome:'voltar',nextDate:T},env));
assert.equal(C.nextWork('2026-12-25'),'2026-12-28');

/* IA: contas prontas e nomes que não saem do CRM */
const L=(id,x)=>({id,name:'Pessoa '+id,phone:'8198888000'+id,stage:'Proposta',leadBoard:'converted',created:'2026-10-01T12:00:00Z',updated:'2026-10-01T12:00:00Z',value:1000,...x});
const db={today:T,leads:[L('1',{name:'Ricardo Lima',next_contact:'2026-12-20',pipelinePhase:'sent',owner:'Ana'}),L('2',{name:'Juliana Costa',pipelinePhase:'sent'}),L('3',{name:'Seu Antônio Alves',stage:'Fechado'}),L('4',{name:'Bia Reis',stage:'Perdido',updated:'2026-08-01T12:00:00Z'})],proposals:[],tasks:[],prospects:[],obras:[],campaigns:[{id:'c1',name:'Reels',source:'Instagram',budget:300,status:'Ativa'}],captures:[{leadId:'3',campaignId:'c1'}],consents:[{leadId:'2',status:'sim',how:'Formulário',at:'2026-10-01T12:00:00Z'},{leadId:'1',status:'sim',how:'x',at:'2026-10-01T12:00:00Z'},{leadId:'1',status:'nao',how:'SAIR',at:'2026-11-01T12:00:00Z'}],sends:[]};
for(const [k,a] of Object.entries(C.ASK)){const r=a.run(db);assert(r.text&&!/undefined|NaN/.test(JSON.stringify(r)),k)}
assert.equal(C.ASK.hoje.run(db).rows[0].type,'today');assert.equal(C.match('o que eu faço hoje',Object.keys(C.ASK)),'hoje');
const f=C.facts(db);assert(!/Ricardo|Juliana|8198888/.test(f.text));
const hidden=C.mask('O Ricardo Lima ou a Juliana? 81 98888-0001',f.map);assert(!/Ricardo|Juliana|98888/.test(hidden));assert(C.unmask(hidden,f.map).includes('Ricardo Lima'));
assert.equal(C.first('Seu Antônio Alves'),'Seu Antônio');assert.equal(C.hi('Padaria Pão Quente'),'Oi, tudo bem');assert.equal(C.hi('Marcos Super'),'Oi, Marcos');

/* marketing: só quem autorizou, quem saiu não volta, e 30 dias entre uma mensagem e outra */
let a=C.audience(db,'parados');assert.deepEqual(a.ready.map(r=>r.name),['Juliana Costa']);assert.equal(a.out[0].name,'Ricardo Lima');
db.sends=[{leadId:'2',at:'2026-12-10T12:00:00Z'}];a=C.audience(db,'parados');assert.equal(a.ready.length,0);assert.equal(a.recent.length,1);
const o=C.origins(db,'');assert.equal(o[0].name,'Reels');assert.equal(o[0].sold,1);assert(C.promo('parados',a.recent[0],'Victor Gomes','Rision').includes('SAIR'));
console.log('ok');
