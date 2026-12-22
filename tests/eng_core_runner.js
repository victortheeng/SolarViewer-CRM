/* Roda um roteiro (stdin) nas regras do navegador e devolve tudo que cada passo produziu. */
global.self=global;require('../static/eng-flow.js');const C=require('../static/eng-core.js');
const input=JSON.parse(require('fs').readFileSync(0,'utf8')),out=[];
for(const run of input){
  const base={...run.env,settings:C.settings(run.settings)};let st=null;const rows=[];
  for(const s of run.steps){
    const env={...base,today:s.today,now:s.today+'T12:00:00Z',by:s.by||'Ana',who:s.who||'team',role:s.role||'owner',files:s.files||[]};
    let error='';
    try{if(s.op==='create')st=C.create(env);else if(s.op==='adopt')st=C.adopt(C.create(env),env,s.old);else if(s.op==='begin'){env.info=base.info={...base.info,...C.manual(s.data)};st=C.begin(env,s.start)}else if(s.op==='tick')C.tick(st,env);else{const copy=structuredClone(st);C.act(copy,s.action,s.data,env);st=copy}}
    catch(e){if(!(e instanceof C.EngError))throw e;error=e.message}
    rows.push({error,state:structuredClone(st),view:C.view(st,env),client:C.client(st,env)});
  }
  out.push(rows);
}
process.stdout.write(JSON.stringify(out));
