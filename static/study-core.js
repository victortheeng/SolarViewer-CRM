/* Local coordinates in metres, east / north. The layout is a plan view. */
(function (root) {
  'use strict';
  const EPS = 1e-7;
  const cross = (a,b,c) => (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
  const edges = poly => poly.map((p,i)=>[p,poly[(i+1)%poly.length]]);
  const signedArea = poly => edges(poly).reduce((s,[a,b])=>s+a[0]*b[1]-b[0]*a[1],0)/2;
  const area = poly => Math.abs(signedArea(poly));
  const distance = (p,a,b) => {
    const x=b[0]-a[0], y=b[1]-a[1];
    const t=Math.max(0,Math.min(1,((p[0]-a[0])*x+(p[1]-a[1])*y)/(x*x+y*y||1)));
    return Math.hypot(p[0]-a[0]-t*x,p[1]-a[1]-t*y);
  };
  const cuts = (a,b,c,d) => cross(a,b,c)*cross(a,b,d)<-EPS && cross(c,d,a)*cross(c,d,b)<-EPS;
  const separation = (a,b,c,d) => cuts(a,b,c,d)?0:
    Math.min(distance(a,c,d),distance(b,c,d),distance(c,a,b),distance(d,a,b));
  function inside([x,y],poly) {
    let on=false;
    for(let i=0,j=poly.length-1;i<poly.length;j=i++){
      const [a,b]=poly[i], [c,d]=poly[j];
      if((b>y)!==(d>y) && x<(c-a)*(y-b)/(d-b)+a) on=!on;
    }
    return on;
  }
  function valid(poly) {
    const sides=edges(poly);
    return poly.length>=3 && poly.length<=40 && area(poly)>.01 &&
      sides.every(([a,b],i)=>Math.hypot(a[0]-b[0],a[1]-b[1])>.01 &&
        sides.every(([c,d],j)=>i===j||a===d||b===c||separation(a,b,c,d)>EPS));
  }
  const center = points => points.reduce(([a,b],[x,y])=>[a+x/points.length,b+y/points.length],[0,0]);
  function fits(rect, roof, obstacles, margin) {
    const lines=edges(rect), mid=center(rect);
    if(!inside(mid,roof.points)) return false;
    for(const zone of [roof,...obstacles]){
      if(zone!==roof && (inside(mid,zone.points)||(!margin&&overlaps(rect,zone.points)))) return false;
      for(const [a,b] of zone.sides){
        if(inside(a,rect) && lines.every(([c,d])=>distance(a,c,d)>EPS)) return false;
        for(const [c,d] of lines){
          if(margin>0 ? separation(a,b,c,d)+EPS<margin : cuts(a,b,c,d))return false;
        }
      }
    }
    // A concave notch through a corner cannot be accepted at zero clearance.
    return margin>0 || rect.every(p=>inside(p,roof.points)||roof.sides.some(([a,b])=>distance(p,a,b)<EPS));
  }
  // Representative solar days, local solar time, east/north/up coordinates.
  const rad=Math.PI/180;
  function sun(lat,month,hour){
    const day=[17,47,75,105,135,162,198,228,258,288,318,344][month];
    const d=23.45*rad*Math.sin(2*Math.PI*(284+day)/365),a=15*rad*(hour-12),p=lat*rad;
    return [-Math.cos(d)*Math.sin(a),Math.cos(p)*Math.sin(d)-Math.sin(p)*Math.cos(d)*Math.cos(a),
      Math.sin(p)*Math.sin(d)+Math.cos(p)*Math.cos(d)*Math.cos(a)];
  }
  function shadows(shapes,vector){
    const [x,y,z]=vector;
    if(z<=0)return [];
    return shapes.filter(s=>s.kind==='obstacle'&&s.rise>0).flatMap(s=>{
      const shift=([u,v])=>[u-x*s.rise/z,v-y*s.rise/z];
      return edges(s.points).map(([a,b])=>[a,b,shift(b),shift(a)]);
    });
  }
  function production(input,cells,kwp){
    const lat=input.origin?.[0],days=[31,28,31,30,31,30,31,31,30,31,30,31];
    const base=days.map((d,i)=>kwp*(input.monthly?.[i]??input.hsp)*d*(1-input.losses/100));
    const raised=input.shapes.some(s=>s.kind==='obstacle'&&s.rise>0);
    const tilted=input.shapes.some(s=>s.kind==='roof'&&s.tilt>0);
    if(!kwp||lat==null||(!raised&&!tilted))return {months:base,shadeLoss:0};
    const faces=input.shapes.map(s=>{
      const t=(s.tilt||0)*rad,a=(s.azimuth||0)*rad;
      return [Math.sin(t)*Math.sin(a),Math.sin(t)*Math.cos(a),Math.cos(t)];
    });
    const panels=cells.filter(c=>c.active).map(c=>({normal:faces[c.index],point:center(c.rect)}));
    let shadeLoss=0;
    const months=base.map((energy,m)=>{
      let horizontal=0,energySum=0,blocked=0;
      for(let h=.5;h<24;h++){
        const v=sun(lat,m,h),z=v[2];if(z<=0)continue;
        const shadow=raised?shadows(input.shapes,v).map(poly=>{
          const xs=poly.map(p=>p[0]),ys=poly.map(p=>p[1]);
          return {poly,x0:Math.min(...xs),x1:Math.max(...xs),y0:Math.min(...ys),y1:Math.max(...ys)};
        }):[];
        horizontal+=z;
        for(const {normal:[e,n,u],point:p} of panels){
          const beam=.65*Math.max(0,e*v[0]+n*v[1]+u*z);
          const diffuse=z*(.35*(1+u)+.2*(1-u))/2;
          energySum+=diffuse;
          if(shadow.some(b=>p[0]>=b.x0&&p[0]<=b.x1&&p[1]>=b.y0&&p[1]<=b.y1&&inside(p,b.poly)))blocked+=beam;
          else energySum+=beam;
        }
      }
      if(!horizontal)return 0;
      const factor=energy/(horizontal*panels.length);
      shadeLoss+=factor*blocked;
      return factor*energySum;
    });
    return {months,shadeLoss};
  }
  function move(input,cell,delta){
    const shape=input.shapes[cell.index],moves={...shape.moves};
    const current=moves[cell.key]||[0,0];
    moves[cell.key]=current.map((v,i)=>v+delta[i]);
    const shapes=input.shapes.slice();
    shapes[cell.index]={...shape,moves};
    layout({...input,shapes});
    return shapes;
  }
  function layout(input) {
    const zones=input.shapes.map(s=>({...s,sides:edges(s.points)}));
    const obstacles=zones.filter(s=>s.kind==='obstacle'), cells=[];
    let attempts=0, total=0, meters=0;
    for(const [index,roof] of zones.entries()){
      if(!valid(roof.points)) throw Error('Revise o contorno. Evite cruzar linhas ou repetir pontos.');
      if(roof.kind!=='roof')continue;
      if(zones.slice(0,index).some(s=>s.kind==='roof'&&overlaps(roof.points,s.points)))
        throw Error('As áreas de telhado não podem se sobrepor.');
      const [a,b]=roof.points, angle=Math.atan2(b[1]-a[1],b[0]-a[0]);
      const co=Math.cos(angle),si=Math.sin(angle);
      const xs=roof.points.map(([x,y])=>x*co+y*si), ys=roof.points.map(([x,y])=>y*co-x*si);
      const w=roof.landscape?input.height:input.width,h=roof.landscape?input.width:input.height;
      const nx=Math.floor((Math.max(...xs)-Math.min(...xs)-2*input.margin+input.gap+EPS)/(w+input.gap));
      const ny=Math.floor((Math.max(...ys)-Math.min(...ys)-2*input.margin+input.gap+EPS)/(h+input.gap));
      const x0=(Math.min(...xs)+Math.max(...xs)-nx*(w+input.gap)+input.gap)/2;
      const y0=(Math.min(...ys)+Math.max(...ys)-ny*(h+input.gap)+input.gap)/2;
      meters+=area(roof.points);
      if(nx<=0||ny<=0)continue;
      attempts+=nx*ny;
      if(attempts>8000)throw Error('Área muito grande. Divida o estudo em áreas menores.');
      const hidden=new Set(roof.removed);
      for(let r=0;r<ny;r++)for(let c=0;c<nx;c++){
        const x=x0+c*(w+input.gap),y=y0+r*(h+input.gap);
        let rect=[[x,y],[x+w,y],[x+w,y+h],[x,y+h]].map(([u,v])=>[u*co-v*si,u*si+v*co]);
        if(!fits(rect,roof,obstacles,input.margin))continue;
        const key=r+'-'+c, active=!hidden.has(key);
        const shift=roof.moves?.[key];
        if(shift){
          rect=rect.map(([u,v])=>[u+shift[0],v+shift[1]]);
          if(!fits(rect,roof,obstacles,input.margin))throw Error('Posição fora da face ou próxima de obstáculo. Ajuste o recuo ou restaure as posições.');
        }
        if(active)total++;
        cells.push({rect,index,key,active,moved:!!shift});
        if(cells.length>2000)throw Error('Máximo de 2.000 posições por estudo.');
      }
    }
    for(const c of cells){
      if(!c.moved||!c.active)continue;
      for(const other of cells){
        if(c===other||!other.active)continue;
        if(Math.hypot(c.rect[0][0]-other.rect[0][0],c.rect[0][1]-other.rect[0][1])>2*Math.hypot(input.height,input.width)+input.gap)continue;
        if(overlaps(c.rect,other.rect)||input.gap>0&&edges(c.rect).some(([a,b])=>edges(other.rect).some(([u,v])=>separation(a,b,u,v)+EPS<input.gap)))
          throw Error('Movimento bloqueado. Respeite o espaço entre módulos.');
      }
    }
    const kwp=total*input.watts/1000;
    const {months,shadeLoss}=production(input,cells,kwp);
    const annual=months.reduce((a,b)=>a+b,0);
    return {shadeLoss,cells,total,meters,kwp,months,annual,average:annual/12};
  }
  function overlaps(a,b){
    const A=edges(a),B=edges(b);
    const within=(p,q,e)=>inside(p,q)&&e.every(([c,d])=>distance(p,c,d)>EPS);
    // On a shared edge, the winding tells whether both interiors lie on the same side.
    const winding=Math.sign(signedArea(a)*signedArea(b));
    function sameSide(s,t,u,v){
      if(Math.abs(cross(s,t,u))>EPS||Math.abs(cross(s,t,v))>EPS)return false;
      const i=Math.abs(s[0]-t[0])>Math.abs(s[1]-t[1])?0:1;
      return (s[i]-t[i])*(u[i]-v[i])*winding>0 &&
        Math.max(Math.min(s[i],t[i]),Math.min(u[i],v[i]))+EPS<Math.min(Math.max(s[i],t[i]),Math.max(u[i],v[i]));
    }
    return A.some(([s,t])=>B.some(([u,v])=>cuts(s,t,u,v)||sameSide(s,t,u,v))) ||
      A.some(([s,t])=>within(s,b,B)||within(center([s,t]),b,B)) ||
      B.some(([s,t])=>within(s,a,A)||within(center([s,t]),a,A)) ||
      (inside(center(a),a)&&within(center(a),b,B)) || (inside(center(b),b)&&within(center(b),a,A));
  }
  const api={inside,move,sun,shadows,layout,valid,overlaps,area};
  if(typeof module!=='undefined')module.exports=api;
  else root.SolarGeometry=api;
})(globalThis);
