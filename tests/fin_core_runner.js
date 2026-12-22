/* Roda casos (stdin) nas regras do navegador, para comparar com fin_core.py. */
global.self=global;require('../static/fin-core.js');const C=FinCore,q=JSON.parse(require('fs').readFileSync(0,'utf8'));
process.stdout.write(JSON.stringify({match:q.match.map(c=>C.reconcile(c.lines,c.txs,c.rules)),dues:q.dues.map(c=>C.dues(c.sub,c.today)),part:q.part.map(c=>C.splitPart(...c)),keys:q.keys.map(C.ruleKey),pix:q.pix.map(C.pix),codes:q.codes.map(c=>C.readCode(c,'2026-12-22')),files:q.files.map(C.parseStatement),forecast:q.forecast.map(c=>C.forecast(...c))}));
