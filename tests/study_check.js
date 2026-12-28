const assert=require('node:assert/strict');
const G=require('../static/study-core.js');
const box=(a,b,c,d)=>[[a,b],[c,b],[c,d],[a,d]];
const roof={kind:'roof',points:box(0,0,10,6),removed:[]};
const s={shapes:[roof],margin:.5,width:1,height:2,gap:0,hsp:5,watts:620,losses:20};
const layout=G.layout(s);
assert.equal(layout.total,18);
assert.equal(layout.meters,60);
assert.equal(layout.kwp,11.16);
assert.ok(Math.abs(layout.annual-11.16*5*365*.8)<.01);
assert.equal(G.layout({...s,monthly:Array(12).fill(4)}).months[1],11.16*4*28*.8);
assert.equal(G.layout({...s,shapes:[{...roof,landscape:true}]}).total,20);
assert.equal(G.layout({...s,shapes:[{...roof,removed:['0-2']}]}).total,17);
assert.equal(G.layout({...s,margin:0,shapes:[roof,{kind:'obstacle',points:box(.1,.1,.3,.3)}]}).total,29);
assert.equal(G.layout({...s,margin:0,shapes:[{...roof,points:[[0,0],[4,0],[4,4],[2,4],[2,2],[0,2]]}]}).total,6);
assert.equal(G.valid([[0,0],[2,2],[0,3],[3,0]]),false);
assert.equal(G.overlaps(roof.points,box(10,0,12,6)),false);
assert.equal(G.overlaps(roof.points,box(9,1,12,6)),true);
assert.equal(G.overlaps(roof.points,roof.points),true);
assert.throws(()=>G.layout({...s,shapes:[{...roof,points:box(0,0,1000,1000)}]}));
assert.equal(G.overlaps(roof.points,box(9.99,0,12,6).reverse()),true);
assert.equal(G.overlaps(roof.points,box(10,0,12,6).reverse()),false);
assert.throws(()=>G.layout({...s,shapes:[roof,roof]}),/sobrepor/);
assert.equal(G.layout({...s,margin:0,shapes:[roof,{kind:'obstacle',points:box(.95,0,1.05,2)}]}).total,28);
console.log('Estudo solar: geometria e produção OK');

const site={...s,origin:[-8,-35]};
assert.equal(G.layout(site).annual,layout.annual);
const tilt=azimuth=>G.layout({...site,shapes:[{...roof,tilt:35,azimuth}]});
assert.ok(tilt(0).months[5]>tilt(180).months[5]);
const block={kind:'obstacle',points:box(10.6,0,11,6),rise:6};
const shaded=G.layout({...site,shapes:[roof,block]});
assert.ok(shaded.shadeLoss>0&&shaded.annual<layout.annual);
assert.ok(Math.abs(shaded.annual+shaded.shadeLoss-layout.annual)<.001);
assert.ok(G.sun(-8,5,8)[0]>0&&G.sun(-8,5,16)[0]<0);
assert.throws(()=>G.move(s,layout.cells[0],[1,0]),/bloqueado/);
assert.throws(()=>G.move(s,layout.cells[0],[-1,0]),/fora/);
const shifted=G.move(s,layout.cells[0],[0,-.1]);
assert.equal(shifted[0].moves['0-0'][1],-.1);
assert.equal(G.layout({...s,shapes:shifted}).total,18);

{
 const {design}=require('../static/study-design.js');
 const d={voc:50,vmp:40,isc:16,imp:15,system:1500,bv:-.25,bm:-.3,ai:.05,ac:10,dc:12,max:1000,start:180,lo:150,hi:850,amps:32,short:40,tracks:2,ports:2,cold:10,hot:70,gain:1};
 const r={total:14,kwp:8.4,cells:Array.from({length:14},()=>({active:true,index:0}))};
 const calc=(extra={})=>design({watts:600,module:'X',inverter:'Y',design:{...d,...extra}},r);
 assert.equal(calc().units,1);
 assert.equal(calc().rows[0].n,14);
 assert.ok(calc().rows[0].voc>700);
 assert.ok(calc({bv:null}).reason);
 assert.ok(calc({amps:12}).reason);
 assert.ok(calc({plan:'1 1 1 1 7\n1 1 1 1 7'}).reason);
 assert.ok(calc({plan:'1 1 1 1 14',max:710,hi:700}).reason);
 assert.equal(calc({plan:'1 1 1 2 7'}).strings,2);
 assert.equal(calc({micro:true,lo:20,start:25,hi:55,max:60,ac:2.4,dc:3,ports:1,tracks:4}).units,4);
 r.cells.slice(7).forEach(c=>c.index=1);
 assert.deepEqual(calc().rows.map(v=>v.face),[1,2]);
 assert.equal(calc({tracks:1}).units,2);
 assert.ok(calc({plan:'1 1 1 1 14'}).reason);
}

{
 global.self=global;
 global.SolarGeometry=G;
 global.SolarDesign=require('../static/study-design.js');
 require('../static/eng-flow.js');
 require('../static/eng-docs.js');
 const design={voc:50,vmp:40,isc:16,imp:15,system:1500,bv:-.25,bm:-.3,ai:.05,ac:12,dc:12,max:1000,start:180,lo:150,hi:850,amps:32,short:40,tracks:2,ports:2,cold:10,hot:70,gain:1};
 const x={study:{...s,watts:600,module:'X',inverter:'Y',design},surveyStudy:{revision:2,faces:[roof]},info:{name:'A&B',panels:18},state:{project:{art:{}},grid:{uc:'123'},visit:{fields:{}}},utilityRules:{template:'{cliente} {uc} <b>'}};
 assert.ok(EngStudy.canDraw(x));
 assert.match(EngDocs.html('unifilar',x,'Empresa'),/Unifilar do inversor 1/);
 assert.match(EngDocs.html('formulario',x,'Empresa'),/A&amp;B 123 &lt;b&gt;/);
 x.info.panels=17;
 assert.equal(EngStudy.strings(x),'');
 assert.equal(EngStudy.canDraw(x),false);
}

