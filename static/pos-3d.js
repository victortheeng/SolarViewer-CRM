/* Monitoramento V820: a usina do cliente em 3D. Só desenha; quem decide o estado é pos-core.js.
   A cor dos módulos é o rendimento do dia inteiro da usina. Leitura por módulo não existe nos portais, então nenhum módulo é pintado sozinho. */
(function(root){
  'use strict';
  const files=['m3d/three.min.js','m3d/OrbitControls.js','m3d/tex.js'];let ready;
  function lib(){return ready??=files.reduce((p,f)=>p.then(()=>new Promise((ok,no)=>{const s=document.createElement('script');s.src=(document.querySelector('script[src*="pos-3d.js"]')?.src||'/static/pos-3d.js').replace(/pos-3d\.js.*/,'')+f;s.onload=ok;s.onerror=()=>no(Error('Não carregou '+f));document.head.append(s)})),Promise.resolve()).catch(e=>{ready=null;throw e})}
  const clamp=(v,a,b)=>Math.min(b,Math.max(a,v)),mix=(a,b,t)=>a+(b-a)*t,ease=t=>t<.5?4*t*t*t:1-Math.pow(-2*t+2,3)/2;
  const PW=1.13,PL=2.28,GAP=.03;

  /* as texturas são desenhadas aqui mesmo: uma de cada vez, para a página não travar enquanto isso */
  const breathe=()=>new Promise(r=>setTimeout(r,0));
  async function warm(){const X=TEX3D;for(const f of [()=>X.grama(),()=>X.reboco('#f0f0f0',false,512),()=>X.reboco('#f0f0f0',true,256),()=>X.concreto(),()=>X.paver(),()=>X.celulas(6,24)]){f();await breathe()}}
  function engine(host,opt){
    const T=THREE,TX=TEX3D,D=Math.PI/180,still=matchMedia('(prefers-reduced-motion: reduce)').matches,small=Math.min(innerWidth,screen.width||9999)<760||matchMedia('(pointer: coarse)').matches;
    const cv=document.createElement('canvas');cv.className='p3-cv';cv.setAttribute('aria-hidden','true');
    const gl=new T.WebGLRenderer({canvas:cv,antialias:true,alpha:true,powerPreference:'high-performance'});host.append(cv);
    let dpr=Math.min(devicePixelRatio||1,small?1.5:2);gl.setPixelRatio(dpr);gl.outputEncoding=T.sRGBEncoding;gl.toneMapping=T.ACESFilmicToneMapping;gl.shadowMap.enabled=true;gl.shadowMap.type=T.PCFSoftShadowMap;gl.shadowMap.autoUpdate=false;
    TX.setAniso(Math.min(small?4:8,gl.capabilities.getMaxAnisotropy()||1));
    const scene=new T.Scene(),cam=new T.PerspectiveCamera(30,1,.5,400),ctl=new T.OrbitControls(cam,cv);
    ctl.enablePan=false;ctl.enableDamping=true;ctl.dampingFactor=.08;ctl.minPolarAngle=.35;ctl.maxPolarAngle=1.42;ctl.rotateSpeed=.7;
    /* no celular um dedo rola a página; girar usa o arrasto para os lados */
    cv.style.touchAction='pan-y';
    const C=h=>new T.Color(h).convertSRGBToLinear(),mats=new Map(),mat=(k,o)=>{if(!mats.has(k)){const p={roughness:.88,metalness:0,...o};if(o.color!==undefined)p.color=C(o.color);if(o.emissive!==undefined)p.emissive=C(o.emissive);mats.set(k,new T.MeshStandardMaterial(p))}return mats.get(k)};
    const tex=(k,t,o={})=>mat(k,{map:t.map,...(t.normalMap?{normalMap:t.normalMap}:{}),...(t.roughnessMap?{roughnessMap:t.roughnessMap,roughness:1}:{}),...o});
    const uv=(g,tu=1,tv=tu)=>{const p=g.attributes.position,n=g.attributes.normal,a=g.attributes.uv;for(let i=0;i<p.count;i++){const nx=n.getX(i),ny=n.getY(i),nz=n.getZ(i),x=p.getX(i),y=p.getY(i),z=p.getZ(i),ax=Math.abs(nx),ay=Math.abs(ny),az=Math.abs(nz);let u,v;if(ay>=ax&&ay>=az){u=x;v=z}else if(ax>=az){u=-z*Math.sign(nx||1);v=y}else{u=x*Math.sign(nz||1);v=y}a.setXY(i,u/tu,v/tv)}return g};

    /* ---- luz ---- */
    const hemi=new T.HemisphereLight(0xffffff,0xffffff,1),sun=new T.DirectionalLight(0xffffff,3),fill=new T.DirectionalLight(0x9fc0ff,.25);sun.castShadow=true;sun.shadow.mapSize.setScalar(small?1024:2048);sun.shadow.bias=-.0004;sun.shadow.normalBias=.04;fill.position.set(-14,10,18);scene.add(hemi,sun,sun.target,fill);
    const pm=new T.PMREMGenerator(gl),sky=new T.Scene(),dome=new T.Mesh(new T.SphereGeometry(50,24,16),new T.ShaderMaterial({side:T.BackSide,vertexShader:'varying vec3 p;void main(){p=normalize(position);gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',fragmentShader:'varying vec3 p;void main(){float h=p.y;vec3 c=h>0.?mix(vec3(.82,.9,1.),vec3(.16,.36,.78),pow(h,.55)):vec3(.2,.2,.17);float s=max(0.,dot(p,normalize(vec3(-.35,.7,.6))));c+=vec3(5.,4.4,3.4)*pow(s,90.);gl_FragColor=vec4(c,1.);}'}));sky.add(dome);
    const env=pm.fromScene(sky,.02).texture;scene.environment=env;pm.dispose();
    const halo=()=>{const c=document.createElement('canvas');c.width=c.height=128;const x=c.getContext('2d'),g=x.createRadialGradient(64,64,0,64,64,64);g.addColorStop(0,'rgba(255,255,255,1)');g.addColorStop(.13,'rgba(255,255,255,1)');g.addColorStop(.17,'rgba(255,255,255,.34)');g.addColorStop(.5,'rgba(255,255,255,.08)');g.addColorStop(1,'rgba(255,255,255,0)');x.fillStyle=g;x.fillRect(0,0,128,128);const t=new T.CanvasTexture(c);t.encoding=T.sRGBEncoding;return t},disc=new T.Sprite(new T.SpriteMaterial({map:halo(),depthWrite:false,transparent:true,toneMapped:false}));disc.scale.setScalar(7);scene.add(disc);

    let world=null,A=null,st={},anim=[],hour=12,play=null,visible=true,raf=0,last=0,clock=0,perf=1,perfTo=1,dirty=true,intro=1,camGoal=null,slow=0,frames=0,dead=false;
    const spots=[];

    const box=(g,w,h,d,m,x,y,z,sh=true)=>{const b=new T.Mesh(m.map?uv(new T.BoxGeometry(w,h,d),m.userData.tu||2,m.userData.tv||m.userData.tu||2):new T.BoxGeometry(w,h,d),m);b.position.set(x,y,z);b.castShadow=sh;b.receiveShadow=true;g.add(b);return b};
    const tile=(m,tu,tv)=>{m.userData.tu=tu;m.userData.tv=tv||tu;return m};
    const glass=()=>mat('vidro',{color:'#1d2a36',roughness:.08,metalness:.4,emissive:'#ffc36b',emissiveIntensity:0,envMapIntensity:1.3}),white=()=>mat('branco',{color:'#eceae4',roughness:.6}),dark=()=>mat('escuro',{color:'#2b2f34',roughness:.5,metalness:.3}),steel=()=>mat('aco',{color:'#b4bbc2',roughness:.35,metalness:.8});
    function windowAt(g,x,y,z,w,h,side){const o=new T.Group();box(o,w+.16,h+.16,.1,white(),0,0,0);box(o,w,h,.12,glass(),0,0,.012,false);box(o,.05,h,.14,white(),0,0,.012,false);box(o,w+.34,.07,.24,white(),0,-h/2-.1,.06);o.position.set(x,y,z);if(side)o.rotation.y=Math.PI/2;g.add(o)}
    function doorAt(g,x,z,w,h,m){box(g,w+.2,h+.1,.1,white(),x,h/2+.05,z);box(g,w,h,.13,m||mat('porta',{color:'#6b4427',roughness:.6}),x,h/2,z+.01);box(g,.05,.28,.06,steel(),x+w/2-.14,h/2,z+.1,false)}
    function gable(L,W,H,p,m){const s=new T.Shape(),r=H+Math.tan(p)*W/2;s.moveTo(-W/2,0);s.lineTo(W/2,0);s.lineTo(W/2,H);s.lineTo(0,r);s.lineTo(-W/2,H);const g=new T.ExtrudeGeometry(s,{depth:L,bevelEnabled:false});g.translate(0,0,-L/2);g.rotateY(Math.PI/2);g.computeVertexNormals();const b=new T.Mesh(uv(g,2.4),m);b.castShadow=b.receiveShadow=true;return b}
    function plate(X,Z){const r=2.2,s=new T.Shape();s.moveTo(-X+r,-Z);s.lineTo(X-r,-Z);s.quadraticCurveTo(X,-Z,X,-Z+r);s.lineTo(X,Z-r);s.quadraticCurveTo(X,Z,X-r,Z);s.lineTo(-X+r,Z);s.quadraticCurveTo(-X,Z,-X,Z-r);s.lineTo(-X,-Z+r);s.quadraticCurveTo(-X,-Z,-X+r,-Z);
      const g=new T.Group(),top=new T.ExtrudeGeometry(s,{depth:.28,bevelEnabled:false,curveSegments:10}),low=new T.ExtrudeGeometry(s,{depth:.75,bevelEnabled:false,curveSegments:10});for(const q of [top,low])q.rotateX(Math.PI/2);low.translate(0,-.28,0);
      const a=new T.Mesh(uv(top,3.2),tex('grama',TX.grama(),{color:'#e8ecd8'})),b=new T.Mesh(low,mat('terra',{color:'#5b4433',roughness:1}));a.receiveShadow=true;g.add(a,b);return g}
    function tree(x,z,s,seed){const g=new T.Group(),r=TX.rng(seed);const tr=new T.Mesh(new T.CylinderGeometry(.09,.16,1.7,7),mat('tronco',{color:'#6d5038'}));tr.position.y=.85;tr.castShadow=true;g.add(tr);
      const cores=['#4f7a35','#5d8a3c','#456d30'];for(let i=0;i<6;i++){const q=new T.IcosahedronGeometry(.62+r()*.34,2),p=q.attributes.position;for(let k=0;k<p.count;k++){const x=p.getX(k),y=p.getY(k),z=p.getZ(k),n=1+.16*Math.sin(x*9+i)*Math.sin(y*8+i*2)*Math.sin(z*9);p.setXYZ(k,x*n,y*n*.85,z*n);q.attributes.normal.setXYZ(k,...new T.Vector3(x,y,z).normalize().toArray())}const m=new T.Mesh(q,mat('folha'+i%3,{color:cores[i%3],roughness:1})),a=i*1.25;m.position.set(Math.cos(a)*.55*(i?1:0),1.95+r()*.85,Math.sin(a)*.55*(i?1:0));m.castShadow=m.receiveShadow=true;g.add(m)}
      g.scale.setScalar(s);g.position.set(x,0,z);g.rotation.y=seed;return g}
    function palm(x,z,h,seed){const g=new T.Group(),c=new T.CatmullRomCurve3([new T.Vector3(0,0,0),new T.Vector3(.12,h*.4,.05),new T.Vector3(.5,h*.8,.12),new T.Vector3(.72,h,.15)]),t=new T.Mesh(new T.TubeGeometry(c,16,.13,7),mat('coqueiro',{color:'#8a7355'}));t.castShadow=true;g.add(t);const m=mat('palma',{color:'#5b8a34',side:T.DoubleSide,roughness:.8});
      for(let i=0;i<11;i++){const n=9,v=[],ix=[];for(let k=0;k<=n;k++){const f=k/n,w=.34*Math.sin(Math.PI*Math.min(1,f*.92+.06)),px=f*2.5,py=.75*Math.sin(f*1.9)-f*f*1.55,j=k%2?.8:1.1;v.push(px,py-w*.35,-w*j,px,py,0,px,py-w*.35,w*j);if(k){const b=k*3;ix.push(b-3,b-2,b,b-2,b+1,b,b-2,b-1,b+1,b-1,b+2,b+1)}}const q=new T.BufferGeometry();q.setAttribute('position',new T.Float32BufferAttribute(v,3));q.setIndex(ix);q.computeVertexNormals();const l=new T.Mesh(q,m);l.castShadow=true;l.position.copy(c.getPoint(1));l.rotation.y=i/11*Math.PI*2+seed;l.rotation.z=i%2?.24:-.1;g.add(l)}
      g.position.set(x,0,z);return g}

    /* ---- a casa e os módulos ---- */
    const KIND=r=>{r=String(r||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();return /solo|usina/.test(r)?'solo':/laje/.test(r)?'laje':/metal|zinco|sandu/.test(r)?'metal':/fibro|amianto|brasilit/.test(r)?'fibro':'ceramica'};
    const SPEC={ceramica:{p:22,W:[7.6,10.6],over:.55,H:2.9,Lmin:9.6,Lmax:15,wall:'#e9d3a8'},fibro:{p:10,W:[7.2,10.4],over:.45,H:2.8,Lmin:8.8,Lmax:14,wall:'#a9cbd0'},metal:{p:8,W:[11,16,21],over:.35,H:4.6,Lmin:14,Lmax:32,wall:'#e4e6e4'},laje:{p:10,W:[8.4,11,14],over:0,H:3.1,Lmin:10,Lmax:18,wall:'#f0ede6'},solo:{p:16,W:[6.4],over:.5,H:2.8,Lmin:6.6,Lmax:6.6,wall:'#e9d3a8'}};
    function layout(kind,n){const s=SPEC[kind],p=s.p*D;
      if(kind==='laje'){for(const W of s.W){const rows=Math.floor((W-1.6)/(PL*Math.cos(p)+.55)),cols=Math.max(1,Math.ceil(n/rows)),L=Math.max(s.Lmin,cols*(PW+GAP)+2);if(L<=s.Lmax||W===s.W.at(-1))return {W,L:Math.min(L,s.Lmax),rows,cols:Math.min(cols,Math.floor((s.Lmax-2)/(PW+GAP))),sides:1}}}
      if(kind==='solo'){const tables=clamp(Math.ceil(n/24),1,5),cols=clamp(Math.ceil(n/(tables*2)),3,20);return {W:s.W[0],L:s.Lmin,rows:2,cols,tables,sides:1}}
      for(const sides of [1,2])for(const W of s.W){const S=(W/2+s.over)/Math.cos(p),rows=Math.max(1,Math.floor((S-.45)/(PL+GAP))),use=Math.min(rows,Math.max(1,Math.ceil(n/sides/Math.floor((s.Lmin-1)/(PW+GAP))))),cols=Math.ceil(n/sides/use),L=Math.max(s.Lmin,cols*(PW+GAP)+1.3);if(L<=s.Lmax)return {W,L,rows:use,cols,sides}}
      const W=s.W.at(-1),S=(W/2+s.over)/Math.cos(p);return {W,L:s.Lmax,rows:Math.floor((S-.45)/(PL+GAP)),cols:Math.floor((s.Lmax-1.3)/(PW+GAP)),sides:2}}
    function build(){
      if(world){scene.remove(world);world.traverse(o=>{o.geometry?.dispose()})}
      const g=world=new T.Group(),kind=KIND(st.roof),s=SPEC[kind],n=clamp(Math.round(st.panels)||10,1,400),b=layout(kind,n),p=s.p*D,{L,W}=b,H=s.H,house=new T.Group(),slots=[];g.add(house);
      const wall=tile(tex('par'+s.wall,TX.reboco('#f0f0f0',false,512),{color:s.wall}),3),solo=kind==='solo',roofKind=solo?'ceramica':kind,dx=solo?-(b.cols*(PW+GAP)/2+1.2):0,dz=solo?-1:0;
      house.position.set(dx,0,dz);
      let eaveY=H,eaveZ=W/2+s.over;const top=new T.Matrix4(),q=new T.Quaternion(),one=new T.Vector3(1,1,1),X=new T.Vector3(1,0,0);
      const rowsOn=(ang,zAt,yAt,cx,cols,rows,left,step=PL+GAP)=>{for(let r=0;r<rows&&left>0;r++){const m=Math.min(cols,left);left-=m;for(let c=0;c<m;c++){const off=(r-(rows-1)/2)*step;slots.push(top.clone().compose(new T.Vector3(cx+(c-(m-1)/2)*(PW+GAP),yAt(off),zAt(off)),q.clone().setFromAxisAngle(X,ang),one))}}return left};
      if(kind==='laje'){
        box(house,L,H,W,wall,0,H/2,0);const cap=tile(tex('concreto',TX.concreto()),2),pg=.45;box(house,L+.24,.16,W+.24,white(),0,H+.02,0);for(const [w,d,x,z] of [[L+.1,.16,0,W/2],[L+.1,.16,0,-W/2],[.16,W,L/2,0],[.16,W,-L/2,0]]){box(house,w,pg,d,wall,x,H+pg/2+.1,z);box(house,w+.08,.05,d+.08,white(),x,H+pg+.12,z)}box(house,L-.2,.05,W-.2,cap,0,H+.1,0);
        box(house,3.6,.16,1.8,white(),-L/2+3,2.55,W/2+.8);box(house,.12,2.5,.12,dark(),-L/2+1.4,1.25,W/2+1.5);
        const pitch=PL*Math.cos(p)+.55,y0=H+.55;let left=n;for(let r=0;r<b.rows&&left>0;r++){const z=((b.rows-1)/2-r)*pitch,m=Math.min(b.cols,left);rowsOn(p,()=>z,()=>y0,0,m,1,m);left-=m;for(const x of [-(m*PW)/2+.3,m*PW/2-.3])for(const e of [-1,1])box(house,.06,y0-H-.1+(e<0?.2:-.2),.06,steel(),x,H+.1+(y0-H-.1+(e<0?.2:-.2))/2,z+e*.95)}
        eaveY=H+pg+.14;eaveZ=W/2+.12;
      }else{
        house.add(gable(L,W,H,p,wall));const S=(W/2+s.over)/Math.cos(p),R=H+Math.tan(p)*W/2,rm=roofKind==='metal'?tile(tex('metal',TX.metal(),{metalness:.35}),1,.6):roofKind==='fibro'?tile(tex('fibro',TX.fibro()),1.06):tile(tex('ceramica',TX.ceramica()),1.2,.96),th=roofKind==='ceramica'?.16:.07;
        for(const e of [1,-1]){const r=box(house,L+s.over*2,th,S,rm,0,0,0);r.rotation.x=e*p;r.position.set(0,R-Math.sin(p)*S/2+th/2/Math.cos(p),e*Math.cos(p)*S/2)}
        const cum=new T.Mesh(new T.CylinderGeometry(.13,.13,L+s.over*2+.04,10,1,false,0,Math.PI),roofKind==='ceramica'?mat('cum',{color:'#9d4c2a'}):mat('cumC',{color:'#b5bab9',roughness:.6}));cum.rotation.set(0,0,Math.PI/2);cum.rotation.order='XYZ';cum.position.set(0,R+th*.8,0);cum.castShadow=true;house.add(cum);
        eaveY=R-Math.sin(p)*S;eaveZ=Math.cos(p)*S;
        if(!solo){const up=th/Math.cos(p)+.13,mid=S/2+.05,at=e=>[o=>e*Math.cos(p)*(mid+o),o=>R-Math.sin(p)*(mid+o)+up];let left=n;const half=b.sides===2?Math.ceil(n/2):n;for(const e of b.sides===2?[1,-1]:[1]){const m=Math.min(left,e>0?half:left);rowsOn(e*p,at(e)[0],at(e)[1],0,b.cols,b.rows,m);left-=m}}
      }
      if(solo){const pitch=5.4,tz=b.tables;let left=n;for(let i=0;i<tz&&left>0;i++){const z=(tz>1?2.2:1)-i*pitch,y0=1.25,m=Math.min(left,b.cols*2),cx=2.6;rowsOn(p,o=>z+Math.cos(p)*o,o=>y0-Math.sin(p)*o,cx-dx,b.cols,2,m);left-=m;for(let k=0;k<=3;k++){const x=cx-dx+(k/3-.5)*(b.cols*(PW+GAP)-.8);for(const e of [-1,1]){const h=y0-Math.sin(p)*e*1.5;box(house,.09,h,.09,steel(),x,h/2-.05,z-dz+Math.cos(p)*e*1.5)}}}
        for(const m of slots){m.elements[14]-=dz}}
      /* portas e janelas: cada tipo de casa com o seu */
      const fz=W/2+.02;
      if(kind==='metal'){const lam=tile(tex('laminas',TX.laminas('#6a7178'),{metalness:.4}),1);box(house,4.4,3.7,.14,lam,-L/2+3.6,1.85,fz);doorAt(house,-L/2+7.4,fz,1,2.1,mat('portaA',{color:'#30506b',roughness:.5}));const k=Math.max(1,Math.floor((L-12)/3));for(let i=0;i<k;i++)windowAt(house,L/2-3.4-i*2.8,3.2,fz,1.9,.7);windowAt(house,L/2+.02,3.2,-W/4,1.9,.7,1);windowAt(house,L/2+.02,3.2,W/4,1.9,.7,1)}
      else{doorAt(house,-L/2+(kind==='laje'?3:2.3),fz,1,2.15,kind==='laje'?mat('portaL',{color:'#7b5233',roughness:.5}):null);windowAt(house,-L/2+(kind==='laje'?5.6:4.6),1.55,fz,1.5,1.15);if(L>9)windowAt(house,L/2-3.6,1.55,fz,1.5,1.15);windowAt(house,L/2+.02,1.55,-W/4,1.3,1.1,1);windowAt(house,L/2+.02,1.55,W/5,1.3,1.1,1)}
      /* módulos: todos iguais, porque a leitura é da usina inteira */
      const cel=TX.celulas(6,24).map,pmt=A?.pm||new T.MeshPhysicalMaterial({map:cel,roughness:.16,metalness:.2,clearcoat:1,clearcoatRoughness:.05,emissive:new T.Color(0),emissiveMap:cel}),rim=mat('moldura',{color:'#20252b',roughness:.4,metalness:.7}),im=new T.InstancedMesh(new T.BoxGeometry(PW,.045,PL),[rim,rim,pmt,rim,rim,rim],slots.length);slots.forEach((m,i)=>im.setMatrixAt(i,m));im.castShadow=im.receiveShadow=true;house.add(im);
      const ctr=slots.reduce((v,m)=>v.add(new T.Vector3().setFromMatrixPosition(m)),new T.Vector3()).divideScalar(slots.length);
      /* chão, árvores, muro e poste */
      const Xp=(solo?b.cols*(PW+GAP)/2+6.4:L/2+4.4),Zp=(solo?Math.max(6.4,b.tables*2.7+4):W/2+4.6);g.add(plate(Xp,Zp));
      const pv=tile(tex('paver',TX.paver()),1.6),hx=dx-L/2+(kind==='laje'?3:kind==='metal'?3.6:2.3);box(g,kind==='metal'?4.8:1.5,.06,Zp-(dz+W/2)-.1,pv,hx,.03,(Zp+dz+W/2)/2-.1);box(g,Xp*2-4.6,.09,1.1,tile(tex('concreto',TX.concreto()),2),0,.045,Zp-.75);
      const mu=tile(tex('muro',TX.reboco('#f0f0f0',true,256),{color:'#ddd3c2'}),2);box(g,Xp*2-4.4,1.5,.16,mu,0,.75,-Zp+.5);box(g,Xp*2-4.3,.07,.26,white(),0,1.53,-Zp+.5);
      g.add(tree(-Xp+1.7,-Zp+2.2,1.35,3),tree(Xp-1.7,-Zp+2.1,1.15,8),palm(-Xp+1.5,Zp-3.1,kind==='metal'?5.4:4.3,1.3));
      for(let i=0;i<5;i++){const m=new T.Mesh(new T.SphereGeometry(.34+.08*(i%3),14,10),mat('folha'+i%3,{color:'#4f7a35',roughness:1}));m.scale.y=.8;m.position.set(dx+L/2-.6-i*.62,.24,dz+W/2+.45);if(m.position.x<hx+1.4||i>2)continue;m.castShadow=true;g.add(m)}
      /* inversor, padrão de entrada e rede */
      const ix=dx+(solo?L/2-1.1:L/2-1.15),iz=dz+W/2+.02,iy=1.62,inv=new T.Group();box(inv,.78,1,.26,mat('inv',{color:'#f4f5f6',roughness:.35}),0,0,.14);box(inv,.46,.2,.02,A?.screen||mat('tela',{color:'#0c1a14',emissive:'#35e08a',emissiveIntensity:1.4,roughness:.3}),0,.2,.28,false);for(let i=0;i<5;i++)box(inv,.5,.025,.02,dark(),0,-.12-i*.07,.275,false);box(inv,.3,.42,.2,mat('qd',{color:'#cfd3d6',roughness:.5}),.68,-.1,.1);inv.position.set(ix,iy,iz);g.add(inv);
      const mx=Xp-1.9,mz=Zp-1.75;box(g,.7,1.75,.42,mu,mx,.87,mz);box(g,.8,.08,.52,white(),mx,1.78,mz);box(g,.46,.56,.1,mat('med',{color:'#d5dadd',roughness:.4}),mx,1.25,mz+.22);const vis=new T.Mesh(new T.CylinderGeometry(.13,.13,.05,18),glass());vis.rotation.x=Math.PI/2;vis.position.set(mx,1.32,mz+.29);g.add(vis);
      const px=Xp-.8,pz=-Zp*.12,pole=new T.Mesh(new T.CylinderGeometry(.11,.17,7,9),tile(tex('concreto',TX.concreto()),2));pole.position.set(px,3.5,pz);pole.castShadow=true;g.add(pole);box(g,.12,.12,1.7,dark(),px,6.4,pz);for(const x of [-.7,0,.7]){const i=new T.Mesh(new T.CylinderGeometry(.05,.07,.2,8),white());i.position.set(px,6.56,pz+x);g.add(i)}
      const arm=box(g,1.3,.07,.07,dark(),px-.6,5.6,pz);arm.rotation.z=-.12;const lamp=box(g,.42,.09,.22,A?.lamp||mat('poste',{color:'#dfe4ea',emissive:'#ffd9a0',emissiveIntensity:0}),px-1.3,5.68,pz,false);
      /* caminho da energia */
      const V=(x,y,z)=>new T.Vector3(x,y,z),cz=dz+ctr.z,fr=slots.filter(m=>m.elements[14]>=ctr.z-.01),low=Math.max(...slots.map(m=>m.elements[14]))+dz+PL/2*Math.cos(p)+.12;let c1;
      if(solo){const y=1.25-Math.sin(p)*(PL+.1);c1=[V(dx+ctr.x-b.cols*(PW+GAP)/2+.4,y,low),V(dx+ctr.x-b.cols*(PW+GAP)/2+.4,.12,low),V(ix,.12,low),V(ix,.12,iz+.12),V(ix,iy-.5,iz+.12)]}
      else{const slope=z=>kind==='laje'?H+.24:eaveY+(eaveZ-(z-dz))*Math.tan(p)+.24,zl=Math.min(low,dz+eaveZ-.12);c1=[V(clamp(dx+ctr.x,-L/2,ix-1),slope(zl)+.06,zl),V(ix,slope(zl)+.06,zl),V(ix,eaveY+.1,dz+eaveZ+.08),V(ix,eaveY-.3,dz+(kind==='laje'?W/2+.16:eaveZ+.04)),V(ix,Math.min(eaveY-.45,iy+1),iz+.14),V(ix,iy+.5,iz+.14)]}
      const c2=[V(ix+.68,iy-.3,iz+.14),V(ix+.68,.14,iz+.14),V(ix+.68,.14,(iz+mz)/2),V(mx,.14,(iz+mz)/2),V(mx,.14,mz+.3),V(mx,1,mz+.3)],c3=[V(mx+.12,1.8,mz),V(mx+.25,2.5,mz-.2),V(px,5.9,pz+.25),V(px,6.4,pz)];
      const run=pts=>{const path=new T.CurvePath();for(let i=1;i<pts.length;i++)path.add(new T.LineCurve3(pts[i-1],pts[i]));return path},wire=(pts,m)=>{const gr=new T.Group();for(let i=1;i<pts.length;i++){const a=pts[i-1],e=pts[i],len=a.distanceTo(e);if(len<.01)continue;const t=new T.Mesh(new T.CylinderGeometry(.045,.045,len,7),m);t.position.copy(a).lerp(e,.5);t.quaternion.setFromUnitVectors(V(0,1,0),e.clone().sub(a).normalize());gr.add(t);const j=new T.Mesh(new T.SphereGeometry(.05,8,6),m);j.position.copy(e);gr.add(j)}return gr};
      const w1=A?.w1||new T.MeshStandardMaterial({color:C('#59636c'),roughness:.5}),w2=A?.w2||w1.clone();g.add(wire(c1,w1),wire(c2,w2),wire(c3,w2));
      const mk=(path,k)=>{const len=path.getLength(),m=Math.max(3,Math.round(len/1.15)),pm=new T.InstancedMesh(new T.SphereGeometry(.085,10,8),A?.pulse||new T.MeshBasicMaterial({color:0xffffff,toneMapped:false}),m);pm.instanceMatrix.setUsage(T.DynamicDrawUsage);pm.frustumCulled=false;g.add(pm);return {path,len,m,pm,k}};
      /* aviso sobre o inversor: vermelho parado, Wi-Fi sem sinal */
      const flag=new T.Sprite(A?.flagM||new T.SpriteMaterial({transparent:true,depthTest:false,toneMapped:false}));flag.position.set(ix,iy+1.35,iz+.5);flag.scale.setScalar(1.1);flag.visible=false;flag.renderOrder=5;g.add(flag);
      const ring=new T.Mesh(new T.RingGeometry(.62,.72,40),A?.ringM||new T.MeshBasicMaterial({color:0xff4d4d,transparent:true,side:T.DoubleSide,toneMapped:false,depthWrite:false}));ring.position.set(ix,iy,iz+.36);ring.visible=false;g.add(ring);
      A={pm:pmt,screen:mats.get('tela'),lamp:mats.get('poste'),w1,w2,runs:[mk(run(c1),1),mk(run(c2),2),mk(run(c3),2)],pulse:null,flagM:flag.material,flag,ring,ringM:ring.material};A.pulse=A.runs[0].pm.material;A.runs.forEach(r=>r.pm.material=A.pulse);
      spots.length=0;spots.push(['mod',V(dx+ctr.x-(solo?0:Math.min(2.2,L/5)),ctr.y+.35,cz)],['inv',V(ix-.1,iy+.1,iz+.45)],['med',V(mx,1.75,mz+.2)]);
      const big=Math.max(Xp*2,Zp*2*1.05),sh=sun.shadow.camera;A.R=big/2+1;sh.left=sh.bottom=-A.R*1.15;sh.right=sh.top=A.R*1.15;sh.near=1;sh.far=90;sh.updateProjectionMatrix();
      A.size=[Xp,Zp,Math.max(eaveY+2.4,6)];g.position.y=-.4;scene.add(g);frame(true);paint();shade();intro=still?1:0;dirty=true}
    /* a placa inteira tem que caber, no computador e no celular em pé */
    function frame(jump){if(!A)return;const w=host.clientWidth||1,h=host.clientHeight||1,pad=opt.pad?.()||{},uw=Math.max(120,w-(pad.left||0)-(pad.right||0)),uh=Math.max(120,h-(pad.top||0)-(pad.bottom||0));cam.aspect=w/h;const [X,Z,Y]=A.size,half=Math.tan(cam.fov*D/2),spanW=(X+Z)*.67,spanH=(X+Z)*.33+Y*.42,d=Math.max(spanW/(half*(w/h)*(uw/w)),spanH/(half*(uh/h)))*1.0+Z*.12;
      A.d=d;ctl.minDistance=d*.42;ctl.maxDistance=d*1.5;const t=new T.Vector3(0,Y*.16,0);ctl.target.copy(t);if(jump){const a=opt.angle??.4,e=.42;cam.position.set(Math.sin(a)*Math.cos(e)*d,Math.sin(e)*d+t.y,Math.cos(a)*Math.cos(e)*d)}
      cam.setViewOffset(w,h,((pad.right||0)-(pad.left||0))/2,((pad.bottom||0)-(pad.top||0))/2,w,h);cam.updateProjectionMatrix();ctl.update();dirty=true}
    /* cor dos módulos: azul quando gera bem, âmbar quando gera pouco, cinza quando não há leitura */
    function paint(){if(!A)return;const h=st.health,known=st.ratio!==null&&st.ratio!==undefined,r=clamp(perf,0,1.1),good=C('#1f6dff'),warn=C('#ff9d1f'),off=C('#ff3b3b'),day=A.day??1;
      const c=!known?C('#39424d'):r>=.7?good:r<.05?off.clone().multiplyScalar(.22):r>.62?warn.clone().multiplyScalar((.7-r)/.08).add(good.clone().multiplyScalar((r-.62)/.08)):warn;
      A.pm.emissive.copy(c);A.pm.emissiveIntensity=(known?(r<.05?.5:.35+.75*r):.12)*(.35+.65*day);const dirt=h==='dirty'?.34:0;A.pm.color.set(1,1,1).lerp(new T.Color(4.4,3.1,1.7),dirt);if(known&&r>=.05&&r<.7&&!dirt)A.pm.color.set(3.6,2.1,.8);A.pm.roughness=.16+.5*dirt;A.pm.clearcoat=1-dirt*.9;if(dirt){A.pm.emissive.lerp(C('#8a6a3a'),.6)}
      const flow=known&&r>=.05;A.flow=flow&&day>.02?clamp(r,.2,1.1)*day:0;const col=!known?C('#8b98a5'):flow?(r<.7?C('#ffb347'):C('#4ee39a')):C('#ff5a5a');A.pulse.color.copy(col);A.w1.color.copy(flow?C('#2f6f55'):C('#5a626a'));A.w2.color.copy(flow?C('#2f6f55'):C('#5a626a'));A.w1.emissive.copy(flow?col:C('#000000'));A.w1.emissiveIntensity=.22;A.w2.emissive.copy(A.w1.emissive);A.w2.emissiveIntensity=.22;
      A.screen.emissive.copy(h==='stop'?C('#ff4040'):h==='mute'?C('#8794a0'):h==='low'||h==='dirty'?C('#ffb02e'):h==='none'?C('#55606a'):C('#35e08a'));
      const f=h==='stop'?'x':h==='mute'?'w':'';A.flag.visible=!!f;A.ring.visible=h==='stop';if(f&&A.flagK!==f){A.flagK=f;A.flagM.map?.dispose();A.flagM.map=badge(f);A.flagM.needsUpdate=true}dirty=true}
    function badge(k){const c=document.createElement('canvas');c.width=c.height=192;const x=c.getContext('2d');x.fillStyle=k==='x'?'#d92d2d':'#5d6b78';x.beginPath();x.arc(96,96,84,0,7);x.fill();x.lineWidth=8;x.strokeStyle='#fff';x.stroke();x.lineCap='round';x.lineWidth=14;if(k==='x'){x.beginPath();x.moveTo(96,50);x.lineTo(96,108);x.stroke();x.beginPath();x.arc(96,140,9,0,7);x.fillStyle='#fff';x.fill()}else{for(const r of [22,46,70]){x.beginPath();x.arc(96,136,r,-Math.PI*.75,-Math.PI*.25);x.stroke()}x.beginPath();x.arc(96,136,6,0,7);x.fillStyle='#fff';x.fill();x.strokeStyle='#5d6b78';x.lineWidth=26;x.beginPath();x.moveTo(50,48);x.lineTo(144,146);x.stroke();x.strokeStyle='#fff';x.lineWidth=12;x.beginPath();x.moveTo(50,48);x.lineTo(144,146);x.stroke()}const t=new T.CanvasTexture(c);t.encoding=T.sRGBEncoding;return t}
    /* o sol nasce de um lado, passa pelo norte (frente dos módulos) e se põe do outro */
    function shade(){if(!A)return;const t=clamp((hour-5.4)/13,-.1,1.1),up=Math.sin(Math.PI*t),dl=clamp(up*2.6,0,1),R=A.R*2.1;A.day=dl;
      const dir=new T.Vector3(-Math.cos(Math.PI*t),Math.max(.05,up)*1.05,.55).normalize();if(dl<=0)dir.set(.5,.75,.6).normalize();sun.position.copy(dir).multiplyScalar(R);
      const warm=clamp(1-up*1.7,0,1);sun.color.copy(dl>0?new T.Color(1,mix(.95,.52,warm),mix(.86,.22,warm)):new T.Color(.5,.64,1));sun.intensity=dl>0?mix(1.2,3.1,dl):.42;hemi.color.copy(new T.Color().lerpColors(new T.Color(.12,.18,.36),new T.Color(.72,.84,1),dl));hemi.groundColor.copy(new T.Color().lerpColors(new T.Color(.03,.03,.05),new T.Color(.34,.28,.2),dl));hemi.intensity=mix(.55,.5,dl);fill.intensity=mix(.05,.3,dl);
      gl.toneMappingExposure=mix(1.05,.74,dl);for(const m of mats.values())m.envMapIntensity=mix(.06,.42,dl)*(m===mats.get('vidro')?2:1);A.pm.envMapIntensity=mix(.12,1.05,dl);
      const night=clamp(1-dl*1.4,0,1);const v=mats.get('vidro');if(v)v.emissiveIntensity=night*1.5;A.lamp.emissiveIntensity=night*3;
      disc.visible=dl>0;disc.position.copy(dir).multiplyScalar(R*.8);disc.material.color.copy(sun.color).multiplyScalar(.9);disc.material.opacity=.85*dl;disc.scale.setScalar(A.R*.42);paint();gl.shadowMap.needsUpdate=true;dirty=true}

    const m4=new THREE.Matrix4(),v3=new THREE.Vector3();
    function pulses(){if(!A)return;const f=A.flow;for(const r of A.runs){const known=st.ratio!==null&&st.ratio!==undefined,show=f>0||(!known&&st.health==='mute');for(let i=0;i<r.m;i++){const u=show?((i/r.m+(f>0?clock*(.9+2.1*f)/r.len:0))%1):0;r.path.getPoint(clamp(u,0,1),v3);const s=show?(f>0?Math.min(1,Math.min(u,1-u)*12+.35):.55):0;m4.makeScale(s||.0001,s||.0001,s||.0001);m4.setPosition(v3);r.pm.setMatrixAt(i,m4)}r.pm.instanceMatrix.needsUpdate=true}
      if(A.ring.visible){const k=(clock*.7)%1;A.ring.scale.setScalar(1+k*1.1);A.ringM.opacity=still?.8:1-k}}
    const place=()=>{if(!opt.spots)return;const w=host.clientWidth,h=host.clientHeight,out={};for(const [k,p] of spots){v3.copy(p);v3.y-=.4;v3.project(cam);out[k]=[(v3.x*.5+.5)*w,(-v3.y*.5+.5)*h,v3.z<1]}opt.spots(out)};
    function tick(now){raf=0;if(dead||!visible)return;const min=small?31:15;if(now-last<min){ask();return}const dt=Math.min(.06,(now-last)/1000||.016);last=now;
      const moved=ctl.update();if(!still)clock+=dt;
      if(intro<1){intro=Math.min(1,intro+dt*1.5);const e=ease(intro);world.scale.setScalar(.86+.14*e);world.position.y=-.4-(1-e)*1.4;world.rotation.y=(1-e)*-.5;gl.shadowMap.needsUpdate=true;dirty=true}
      if(Math.abs(perf-perfTo)>.004){perf=still?perfTo:mix(perf,perfTo,.18);paint()}else if(perf!==perfTo){perf=perfTo;paint()}
      if(play){play.t+=dt/play.len;hour=mix(play.a,play.b,Math.min(1,play.t));shade();opt.hour?.(hour,true);if(play.t>=1){hour=play.back;shade();const f=play.end;play=null;opt.hour?.(hour,false);f?.()}}
      const live=!still&&A&&(A.flow>0||A.ring.visible);if(moved||dirty||live){pulses();gl.render(scene,cam);place();dirty=false;
        /* se o aparelho não acompanha, baixa a resolução em vez de travar */
        frames++;if(dt>.052)slow++;if(frames===45){if(slow>22&&dpr>1){dpr=Math.max(1,dpr-.35);gl.setPixelRatio(dpr);gl.setSize(host.clientWidth,host.clientHeight,false);gl.shadowMap.needsUpdate=true;dirty=true}frames=slow=0}}
      if(live||moved||dirty||play||intro<1||perf!==perfTo)ask();else idle()}
    const ask=()=>{if(!raf&&!dead)raf=requestAnimationFrame(tick)},idle=()=>{};
    ctl.addEventListener('change',ask);ctl.addEventListener('start',ask);cv.addEventListener('pointerdown',ask);
    const size=()=>{const w=host.clientWidth,h=host.clientHeight;if(!w||!h)return;gl.setSize(w,h,false);frame(false);gl.shadowMap.needsUpdate=true;dirty=true;ask()};
    const ro=new ResizeObserver(size);ro.observe(host);const io=new IntersectionObserver(e=>{visible=e[0].isIntersecting&&!document.hidden;if(visible){dirty=true;ask()}});io.observe(host);const vis=()=>{visible=!document.hidden;if(visible){dirty=true;ask()}};document.addEventListener('visibilitychange',vis);
    cv.addEventListener('webglcontextlost',e=>{e.preventDefault();opt.lost?.()});
    return {
      set(s){const re=!A||s.key!==st.key||KIND(s.roof)!==KIND(st.roof)||s.panels!==st.panels;st={...s};const r=s.ratio??0;if(re){perf=perfTo=r;if(!play)hour=s.hour??12;build();size()}else{perfTo=r;if(!play&&s.hour!==undefined&&Math.abs(s.hour-hour)>.01){hour=s.hour;shade()}paint()}ask()},
      hour(h){if(play)return;hour=h;shade();ask()},
      passDay(done){if(play)return;play={a:5.2,b:19.4,t:0,len:7,back:hour,end:done};ask()},
      stopDay(){if(play){hour=play.back;play=null;shade();opt.hour?.(hour,false);ask()}},
      view(){frame(true);ask()},refit(){frame(false);ask()},
      stats:()=>({calls:gl.info.render.calls,tris:gl.info.render.triangles,dpr}),
      destroy(){dead=true;cancelAnimationFrame(raf);ro.disconnect();io.disconnect();document.removeEventListener('visibilitychange',vis);ctl.dispose();world?.traverse(o=>o.geometry?.dispose());mats.forEach(m=>m.dispose());env.dispose();gl.dispose();gl.forceContextLoss?.();cv.remove()}
    }
  }
  root.Pos3D={load:lib,mount:async(host,opt={})=>{await lib();await warm();if(!host.isConnected)return null;return engine(host,opt)}};
})(self);
