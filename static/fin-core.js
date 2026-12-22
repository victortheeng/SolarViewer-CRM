/* Financeiro V900: contas, extrato do banco, mensalidades e Pix. Só regra, sem tela.
   fin_core.py repete reconcile, dues e splitPart no servidor (tests/test_fin_core.py compara os dois). */
(function(){
  const norm=s=>String(s??'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().trim();
  const cents=v=>Math.round((Number(v)||0)*100);
  const day=d=>Date.parse(d+'T12:00:00Z')/86400000,diff=(a,b)=>Math.round(day(b)-day(a));
  const addDays=(d,n)=>new Date(Date.parse(d+'T12:00:00Z')+n*86400000).toISOString().slice(0,10);
  const isDay=d=>/^\d{4}-\d{2}-\d{2}$/.test(d||'')&&!isNaN(day(d))&&addDays(d,0)===d;
  function addMonths(d,n,anchor){const [y,m,dd]=d.split('-').map(Number),t=y*12+m-1+n,yy=Math.floor(t/12),mm=t%12+1,last=new Date(Date.UTC(yy,mm,0)).getUTCDate();return `${yy}-${String(mm).padStart(2,'0')}-${String(Math.min(anchor||dd,last)).padStart(2,'0')}`}
  const dir=x=>['entrada','receita'].includes(norm(x.type))?'in':'out';
  function state(x){const s=norm(x.status);if(['cancelado','cancelada','estornado','estornada'].includes(s))return 'cancelled';
    if(x.paid!=null&&x.paid!=='')return x.paid===true||['true','1','sim'].includes(norm(x.paid))?'paid':'pending';
    return ['pago','paga','recebido','recebida','quitado','quitada','liquidado','liquidada'].includes(s)?'paid':'pending'}

  /* ---------- conferência: qual conta corresponde a cada movimento do banco ---------- */
  const STOP=new Set('pix ted doc tef transf transferencia recebido recebida recebimento enviado enviada pagamento pagto pgto boleto cobranca credito debito conta para pelo pela com por das dos ltda eireli mei sa epp banco parcela entrada venda solar energia compra cliente mensalidade exemplo'.split(' '));
  const words=s=>[...new Set(norm(s).replace(/[^a-z0-9]+/g,' ').split(' ').filter(w=>w.length>2&&!/^\d+$/.test(w)&&!STOP.has(w)))];
  const flat=s=>norm(s).replace(/[^a-z0-9]/g,'');
  const code=x=>'sv'+flat(x.id).slice(0,23);
  const hits=(text,x)=>{const have=words(text);return words((x.clientName||'')+' '+(x.payee||'')+' '+(x.name||'')).filter(w=>have.includes(w)).length};
  const ruleKey=text=>norm(text).replace(/[^a-z ]+/g,' ').split(' ').filter(w=>w.length>1).slice(0,4).join(' ');
  function candidates(l,txs,used){
    const out=[];
    for(const x of txs){const st=state(x);if(used.has(x.id)||x.bankLineId||st==='cancelled'||dir(x)!==(l.amount>0?'in':'out')||cents(x.amount)!==Math.abs(l.amount))continue;
      const ref=String((st==='paid'?x.settledOn:x.due)||'').slice(0,10),d=ref?Math.abs(diff(ref,l.day)):null;
      if(st==='paid'&&(d===null||d>5))continue;
      const sure=flat((l.text||'')+(l.doc||'')).includes(code(x)),n=hits(l.text,x);
      out.push({id:x.id,sure,hits:n,days:d,paid:st==='paid',score:(sure?1000:0)+Math.min(n,3)*40+(d===null?0:Math.max(0,30-d))+(st==='paid'?5:0)});
    }
    return out.sort((a,b)=>b.score-a.score||(a.id<b.id?-1:1));
  }
  function decide(l,c){
    const [a,b]=c;if(!a)return null;
    if(a.sure)return a;
    if(a.hits&&(!b||b.hits<a.hits))return a;
    /* parcelas iguais: vale a do vencimento mais perto, quando a outra está longe */
    const near=a.days!==null&&a.days<=(a.hits?10:5),alone=!b||near&&b.hits===a.hits&&(b.days===null||b.days-a.days>=15);
    if(!alone)return null;
    if(a.paid&&!b||a.hits)return a;
    return l.amount<0&&near?a:null;
  }
  /* devolve o que fazer com cada movimento: match (com a conta), rule (regra que a pessoa ensinou) ou ask (com sugestões) */
  function reconcile(lines,txs,rules){
    const used=new Set(),out=[];
    for(const l of [...lines].sort((a,b)=>a.day<b.day?-1:a.day>b.day?1:a.id<b.id?-1:1)){
      const c=candidates(l,txs,used),hit=decide(l,c);
      if(hit){used.add(hit.id);out.push({id:l.id,do:'match',tx:hit.id,paid:hit.paid});continue}
      const r=!c.length&&(rules||[]).find(r=>r.key&&r.key===ruleKey(l.text)&&r.dir===(l.amount>0?'in':'out'));
      out.push(r?{id:l.id,do:'rule',rule:r.key}:{id:l.id,do:'ask',options:c.slice(0,4).map(x=>x.id)});
    }
    return out;
  }

  /* ---------- mensalidades: quais contas nascem agora ---------- */
  const active=s=>!['cancelada','cancelado','pausada','pausado','inativo','inativa','encerrada','encerrado'].includes(norm(s.status));
  function dues(s,today,ahead=35){
    let next=String(s.nextDue||s.start||'').slice(0,10);const list=[];
    if(!active(s)||!isDay(next)||!(cents(s.monthly)>0))return {list,next};
    const from=String(s.start||'').slice(0,10),anchor=Number((isDay(from)?from:next).slice(8,10));
    while(next<addDays(today,-31))next=addMonths(next,1,anchor);
    while(next<=addDays(today,ahead)){list.push(next);next=addMonths(next,1,anchor)}
    return {list,next};
  }

  /* ---------- a linha do caixa ---------- */
  function forecast(cash,txs,today,days){
    const end=addDays(today,days),byDay={},skip={late:0,undated:0};let inn=0,out=0;
    for(const x of txs){if(state(x)!=='pending')continue;const d=dir(x),a=cents(x.amount),due=String(x.due||'').slice(0,10);
      if(!due){skip.undated+=d==='in'?a:0;if(d==='in')continue}
      if(d==='in'&&due<today){skip.late+=a;continue}
      const on=!due||due<today?today:due;if(on>end)continue;
      (byDay[on]??=[]).push(x);if(d==='in')inn+=a;else out+=a;
    }
    let run=cash,low={day:today,value:cash};const points=[];
    for(let i=0;i<=days;i++){const d=addDays(today,i),items=byDay[d]||[],a=items.reduce((n,x)=>n+(dir(x)==='in'?1:-1)*cents(x.amount),0);run+=a;if(run<low.value)low={day:d,value:run};points.push({day:d,value:run,items})}
    return {points,low,end:run,in:inn,out,skip};
  }
  /* parte de uma conta: fica paga a parte recebida e nasce outra conta com o resto */
  function splitPart(total,part){const t=cents(total),p=cents(part);if(!(p>0)||p>=t)return null;return [p/100,(t-p)/100]}

  /* ---------- arquivos do banco ---------- */
  /* digitado por pessoa: 10.000 são dez mil, não dez */
  const typed=v=>{const s=String(v??'').replace(/[R$\s]/g,'');return /^-?\d{1,3}(\.\d{3})+$/.test(s)?Number(s.replace(/\./g,'')):money(v)};
  function money(v){let s=String(v??'').replace(/[R$\s"']/g,'');if(!s)return NaN;const neg=/^\(.*\)$/.test(s)||/^-|-$|D$/i.test(s);s=s.replace(/[()CD+-]/gi,'');
    if(s.includes(',')&&s.lastIndexOf(',')>s.lastIndexOf('.'))s=s.replace(/\./g,'').replace(',','.');else s=s.replace(/,/g,'');
    return s!==''&&isFinite(s)?(neg?-1:1)*Number(s):NaN}
  function anyDay(v){v=String(v||'').trim().replace(/"/g,'');let m=v.match(/^(\d{4})-?(\d{2})-?(\d{2})/);if(m&&isDay(m.slice(1,4).join('-')))return m.slice(1,4).join('-');
    m=v.match(/^(\d{1,2})[\/.-](\d{1,2})[\/.-](\d{4}|\d{2})/);if(!m)return '';const d=`${m[3].length===2?'20'+m[3]:m[3]}-${m[2].padStart(2,'0')}-${m[1].padStart(2,'0')}`;return isDay(d)?d:''}
  const hash=s=>{let h=5381;for(const c of s)h=(h*33^c.codePointAt(0))>>>0;return h.toString(36)};
  /* linhas iguais no mesmo dia são movimentos diferentes: o contador evita que uma suma, e importar de novo não repete */
  function ids(rows){const seen={};return rows.map(r=>{if(r.fitid)return r;const k=[r.day,r.amount,norm(r.text)].join('|');seen[k]=(seen[k]||0)+1;return {...r,fitid:'l'+hash(k)+'-'+seen[k]}})}
  const unent=s=>s.replace(/&lt;/g,'<').replace(/&gt;/g,'>').replace(/&quot;/g,'"').replace(/&apos;|&#39;/g,"'").replace(/&amp;/g,'&');
  function parseOFX(text){
    const tag=(b,t)=>{const m=b.match(new RegExp('<'+t+'>([^<\\r\\n]*)','i'));return m?unent(m[1].trim()):''};
    const rows=[],seen={};
    for(const b of text.split(/<STMTTRN>/i).slice(1)){const part=b.split(/<\/STMTTRN>/i)[0],d=anyDay(tag(part,'DTPOSTED')),v=money(tag(part,'TRNAMT'));if(!d||!v)continue;
      const memo=tag(part,'MEMO'),name=tag(part,'NAME'),txt=[...new Set([name,memo].filter(Boolean))].join(' ').slice(0,300)||tag(part,'TRNTYPE')||'Movimento';let id=tag(part,'FITID');
      if(id){const k=id+'|'+d+'|'+v;seen[k]=(seen[k]||0)+1;id=(k+(seen[k]>1?'|'+seen[k]:'')).slice(0,120)}
      rows.push({fitid:id,day:d,amount:Math.round(v*100),text:txt,doc:tag(part,'CHECKNUM').slice(0,80)})}
    const bal=text.split(/<LEDGERBAL>/i)[1]||'',v=money(tag(bal,'BALAMT')),org=tag(text,'ORG'),acct=tag(text,'ACCTID');
    return {rows:ids(rows),balance:isNaN(v)?null:Math.round(v*100),balanceDay:anyDay(tag(bal,'DTASOF')),bank:org,account:acct};
  }
  function parseCSV(text){
    const lines=text.replace(/^\ufeff/,'').split(/\r?\n/).filter(l=>l.trim()),cut=(l,sep)=>{const out=[];let cur='',q=false;for(const c of l){if(c==='"')q=!q;else if(c===sep&&!q){out.push(cur.trim());cur=''}else cur+=c}out.push(cur.trim());return out};
    const find=(h,...ks)=>h.findIndex(c=>ks.some(k=>norm(c).startsWith(k)));
    for(let i=0;i<Math.min(lines.length,25);i++)for(const sep of [';',',','\t']){
      const h=cut(lines[i],sep),D=find(h,'data','dt'),V=find(h,'valor','amount','quantia'),C=find(h,'credito','entrada'),B=find(h,'debito','saida');
      if(h.length<3||D<0||V<0&&(C<0||B<0))continue;
      const T=h.map((c,n)=>[norm(c),n]).filter(([c])=>/^(descri|histor|lancamento|titulo|detalhe|estabelec|memo|favorecido|nome)/.test(c)).map(([,n])=>n),I=find(h,'identificador','id','documento','docto'),S=find(h,'saldo'),rows=[];let balance=null,balanceDay='';
      for(const l of lines.slice(i+1)){const c=cut(l,sep),d=anyDay(c[D]),v=V>=0?money(c[V]):(Math.abs(money(c[C]))||0)-(Math.abs(money(c[B]))||0);
        const t=T.map(n=>c[n]).filter(Boolean).join(' ').slice(0,300);if(!d)continue;
        if(S>=0&&!isNaN(money(c[S]))&&d>=balanceDay){balance=Math.round(money(c[S])*100);balanceDay=d}
        if(!v||/^saldo/.test(norm(t)))continue;rows.push({fitid:I>=0&&c[I]&&norm(h[I]).startsWith('id')?(c[I]+'|'+d+'|'+v).slice(0,120):'',day:d,amount:Math.round(v*100),text:t||'Movimento',doc:I>=0?(c[I]||'').slice(0,80):''})}
      if(rows.length)return {rows:ids(rows),balance,balanceDay,bank:'',account:''};
    }
    return {rows:[],balance:null,balanceDay:'',bank:'',account:''};
  }
  const parseStatement=text=>/<OFX>|<STMTTRN>|OFXHEADER/i.test(text)?parseOFX(text):parseCSV(text);

  /* ---------- Pix copia e cola (BR Code estático, Manual de Padrões para Iniciação do Pix, BCB) ---------- */
  function crc(s){let c=0xFFFF;for(const ch of s){c^=ch.charCodeAt(0)<<8;for(let i=0;i<8;i++)c=c&0x8000?(c<<1^0x1021)&0xFFFF:c<<1&0xFFFF}return c.toString(16).toUpperCase().padStart(4,'0')}
  const tlv=(id,v)=>id+String(v.length).padStart(2,'0')+v,plain=(s,n)=>String(s||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/[^A-Za-z0-9 .-]/g,'').trim().slice(0,n);
  function pix({key,name,city,amount,txid}){if(!key)return '';
    const p=tlv('00','01')+tlv('26',tlv('00','br.gov.bcb.pix')+tlv('01',key))+tlv('52','0000')+tlv('53','986')+(amount?tlv('54',(cents(amount)/100).toFixed(2)):'')+tlv('58','BR')+tlv('59',plain(name,25)||'Recebedor')+tlv('60',plain(city,15)||'BRASIL')+tlv('62',tlv('05',(txid||'').replace(/[^A-Za-z0-9]/g,'').slice(0,25)||'***'))+'6304';
    return p+crc(p)}
  /* chave no formato que o Pix aceita, ou vazio quando não é uma chave válida */
  const mod11=(s,w)=>{const r=[...s].reduce((n,c,i)=>n+c*w[i],0)%11;return r<2?0:11-r};
  const cpf=s=>/^\d{11}$/.test(s)&&!/^(\d)\1+$/.test(s)&&mod11(s.slice(0,9),[10,9,8,7,6,5,4,3,2])==s[9]&&mod11(s.slice(0,10),[11,10,9,8,7,6,5,4,3,2])==s[10];
  const cnpj=s=>/^\d{14}$/.test(s)&&!/^(\d)\1+$/.test(s)&&mod11(s.slice(0,12),[5,4,3,2,9,8,7,6,5,4,3,2])==s[12]&&mod11(s.slice(0,13),[6,5,4,3,2,9,8,7,6,5,4,3,2])==s[13];
  function pixKey(kind,v){v=String(v||'').trim();const n=v.replace(/\D/g,'');
    if(kind==='cpf')return cpf(n)?n:'';if(kind==='cnpj')return cnpj(n)?n:'';
    if(kind==='phone'){const p=n.length>11&&n.startsWith('55')?n.slice(2):n;return /^[1-9]{2}9\d{8}$/.test(p)?'+55'+p:''}
    if(kind==='email')return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v)&&v.length<=77?v.toLowerCase():'';
    return /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(v)?v.toLowerCase():''}
  function readPix(s){s=s.trim();if(!/^000201/.test(s)||crc(s.slice(0,-4))!==s.slice(-4).toUpperCase())return null;const f={};for(let i=0;i<s.length-4;){const id=s.slice(i,i+2),n=Number(s.slice(i+2,i+4));if(!(n>=0))return null;f[id]=s.slice(i+4,i+4+n);i+=4+n}return {kind:'pix',code:s,amount:Number(f['54'])||0,name:f['59']||'',due:''}}
  /* boleto: linha digitável de 47 (banco) ou 48 números (água, luz, imposto) */
  const mod10=s=>{let n=0,w=2;for(const c of [...s].reverse()){const v=c*w;n+=v>9?v-9:v;w=w===2?1:2}return (10-n%10)%10};
  function readBoleto(s,today){const n=s.replace(/[\s.\-]/g,'');if(!/^\d+$/.test(n))return null;
    if(n.length===47){if([[0,9,9],[10,20,20],[21,31,31]].some(([a,b,c])=>mod10(n.slice(a,b))!=n[c]))return null;
      const f=Number(n.slice(33,37));let due='';if(f>=1000){const old=addDays('1997-10-07',f),neu=addDays('2025-02-22',f-1000);due=Math.abs(diff(today,neu))<=Math.abs(diff(today,old))?neu:old}
      return {kind:'boleto',code:n,amount:Number(n.slice(37))/100,due,name:''}}
    if(n.length===48&&n[0]==='8'){const by10='67'.includes(n[2]);if(by10&&[0,12,24,36].some(i=>mod10(n.slice(i,i+11))!=n[i+11]))return null;const bar=[0,12,24,36].map(i=>n.slice(i,i+11)).join('');return {kind:'boleto',code:n,amount:Number(bar.slice(4,15))/100,due:'',name:''}}
    return null}
  const readCode=(s,today)=>readPix(s||'')||readBoleto(s||'',today);

  self.FinCore={norm,cents,diff,addDays,addMonths,isDay,dir,state,hits,ruleKey,candidates,reconcile,active,dues,forecast,splitPart,parseStatement,parseOFX,parseCSV,money,typed,pix,pixKey,readCode,txid:code};
})();
