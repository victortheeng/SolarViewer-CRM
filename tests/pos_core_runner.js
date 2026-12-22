/* Roda as regras do navegador com os mesmos dados do teste do servidor. */
const C=require('../static/pos-core.js'),x=JSON.parse(require('fs').readFileSync(0,'utf8'));
const near=C.neighbors(x.plants,x.today);
process.stdout.write(JSON.stringify(x.plants.map(p=>({health:C.health(p,x.today,x.settings,near(p)),near:near(p),expected:x.days.map(d=>C.expected(p,d))}))));
