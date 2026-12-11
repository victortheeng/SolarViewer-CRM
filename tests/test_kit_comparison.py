import shutil
import subprocess
from pathlib import Path
import pytest


def test_v406_diverse_comparison_prefers_distinct_watts_and_equipment():
    node=shutil.which("node")
    if not node:pytest.skip("Node unavailable")
    root=Path(__file__).resolve().parents[1]
    script=r"""
const assert=require('node:assert/strict');
const choose=require('./static/kit-comparison.js');
const rows=[];
function add(w,inv,price,id,status='ok'){
  rows.push({i:rows.length,k:{w,inv,id,salePrice:price,dcSizingStatus:status,dcAcRatio:inv===25?.52:1.2}});
}
for(let i=0;i<7;i++)add(620,10,100+i,'duplicate'+i);
add(650,10,115,'650');add(550,10,120,'550');add(620,12,125,'different-inverter');
add(620,25,90,'oversize');add(710,10,80,'bad','exceeds');
const result=choose(rows,k=>String(k.w),k=>k.w+'|'+k.inv,3);
assert.deepEqual(result.map(x=>x.k.w),[620,650,550]);
assert.equal(result[0].k.id,'duplicate0');
assert.equal(result[0].i,0);
const filtered=choose(rows.filter(x=>x.k.w===620),k=>String(k.w),k=>k.w+'|'+k.inv);
assert.equal(filtered.length,3);
assert.equal(new Set(filtered.map(x=>x.k.inv)).size,3);
assert.equal(choose([],()=>'',()=>'',6).length,0);
"""
    subprocess.run([node,"-e",script],cwd=root,check=True)
