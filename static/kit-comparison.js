/* Select diverse, real supplier kits without altering their official price or identity. */
(function(root){
  'use strict';
  function choose(matches, powerKey, equipmentKey, limit=6) {
    const price=x=>typeof x.k.salePrice==='number' && Number.isFinite(x.k.salePrice) && x.k.salePrice>0 ? x.k.salePrice : Infinity;
    const tier=x=>x.k.dcSizingStatus==='exceeds'?3:x.k.dcSizingStatus==='unknown'?2:
      Number.isFinite(x.k.dcAcRatio)&&x.k.dcAcRatio<0.8?1:0;
    const sorted=matches.filter(x=>tier(x)<3).slice().sort((a,b)=>tier(a)-tier(b)||price(a)-price(b)||a.i-b.i);
    const seen=new Set(), unique=[];
    for(const x of sorted){const key=equipmentKey(x.k);if(seen.has(key))continue;seen.add(key);unique.push(x);}
    const chosen=[], usedPowers=new Set();
    // First offer one per module wattage in each technical preference tier.
    // Then fill remaining slots with genuinely different equipment combinations.
    for(const group of [0,1,2]){
      const candidates=unique.filter(x=>tier(x)===group);
      for(const x of candidates){
        if(chosen.length>=limit)break;
        const key=powerKey(x.k);
        if(usedPowers.has(key))continue;
        usedPowers.add(key);chosen.push(x);
      }
      // Do not let more expensive same-watt variants displace other
      // well-dimensioned wattages; only then fill with alternatives.
      for(const x of candidates){
        if(chosen.length>=limit)break;
        if(!chosen.includes(x))chosen.push(x);
      }
    }
    return chosen.sort((a,b)=>price(a)-price(b)||tier(a)-tier(b)||a.i-b.i);
  }
  if(typeof module!=='undefined'&&module.exports)module.exports=choose;
  else root.sv406ChooseKits=choose;
})(typeof globalThis!=='undefined'?globalThis:this);
