import assert from 'node:assert/strict';
import test from 'node:test';
import {readFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import {CollisionWorld,decodeMesh} from '../collision.mjs';
import {positionProfile,profiles} from '../studio-position.mjs';

const asset=f=>readFileSync(new URL('../assets/'+f,import.meta.url));
const match=JSON.parse(gunzipSync(asset('studio.json.gz')));
const mesh=asset('de_mirage.mesh');
const {vertices,indices}=decodeMesh(mesh.buffer.slice(mesh.byteOffset,mesh.byteOffset+mesh.byteLength));
const world=new CollisionWorld(vertices,indices);
const get=(id,k='auto',side='all')=>positionProfile(match,id,side,k,world);
const pair=x=>[x.yes,x.n];
const axis=(p,k)=>p.axes.find(a=>a.key===k);

test('Mirage: a sniper and a rifler have distinct six-axis denominators',()=>{
  const sn=get('p8'),rf=get('p1');
  assert.deepEqual([sn.role,sn.index,sn.coverage,sn.usedRounds,sn.list.length],['sniper',59,83,4,13]);
  assert.deepEqual(sn.axes.map(pair),[[4,8],[2,5],[1,2],[6,13],[5,5],[3,4]]);
  assert.deepEqual(pair(sn.stop.clear),[3,4]);
  assert.equal(axis(sn,'alive').refs.find(x=>x.t===45092).yes,null);
  assert.deepEqual([rf.role,rf.index,rf.coverage,rf.usedRounds,rf.list.length],['rifle',45,100,7,35]);
  assert.deepEqual(rf.axes.map(pair),[[15,22],[9,35],[31,198],[15,19],[10,15],[33,211]]);
  assert.deepEqual(pair(rf.stop.clear),[10,13]);
  assert.deepEqual(pair(rf.head),[8,33]);
  assert.equal(rf.aimMedian,1.24);
});

test('all 60 profiles count boolean outcomes once, renormalize only qualified axes and gate small samples',()=>{
  for(const id of Object.keys(match.names))for(const k of Object.keys(profiles)){
    const p=get(id,k),rounds=new Set();
    let weight=0,count=0,points=0;
    assert.equal(p.axes.length,6);
    assert.equal(p.axes.reduce((sum,x)=>sum+x.weight,0),100);
    for(const a of p.axes){
      const rows=a.refs.filter(e=>typeof e.yes==='boolean');
      const yes=rows.filter(e=>e.yes).length;
      assert.deepEqual(pair(a),[yes,rows.length]);
      assert.equal(a.value,rows.length?yes/rows.length:null);
      for(const ref of a.refs){
        const r=match.rounds.find(x=>x.n===ref.n);
        assert.ok(ref.t>=r.start&&ref.t<=r.end);
      }
      if(rows.length<3)continue;
      for(const ref of rows)rounds.add(ref.n);
      weight+=a.weight;points+=a.weight*yes/rows.length;count++;
    }
    assert.deepEqual([p.coverage,p.usedRounds],[weight,rounds.size]);
    assert.equal(p.index,weight<65||count<4||rounds.size<3?null:Math.round(100*points/weight));
  }
  assert.equal(get('p1','entry').index,null); // 4 axes, 9 rounds, 57% weight
  assert.equal(get('p2','rifle').index,null); // 5 axes, 87% weight, 2 rounds
  assert.equal(get('p6','anchor').coverage,65);
  assert.notEqual(get('p6','anchor').index,null);
  const noSide=get('p8','sniper','CT');
  assert.equal(noSide.rounds,0);
  assert.ok(noSide.axes.every(a=>a.n===0&&a.value===null));
  assert.equal(noSide.index,null);
});

test('scope duration includes the complete 338-tick hold and censors missing transitions only',()=>{
  const p=get('p8','sniper');
  assert.deepEqual([p.zoomOn,p.zoomKnown,p.offscope,p.zoomCount,p.zoom],[8,13,5,8,320.3125]);
  const r=match.rounds.find(r=>r.n===8);
  const raw=Buffer.from(r.camera.actors.p8,'base64');
  function interrupted(t){
    const bytes=Buffer.from(raw);
    for(let off=0;off<bytes.length;off+=26){
      if(bytes.readUInt16LE(off)+r.start===t)bytes[off+24]&=~2;
    }
    const camera={...r.camera,actors:{...r.camera.actors,p8:bytes.toString('base64')}};
    return positionProfile({...match,rounds:[{...r,camera}]},'p8','all','sniper',world);
  }
  const before=interrupted(48805);
  assert.deepEqual([before.zoomOn,before.zoomKnown,before.zoomCount,before.zoom],[1,1,0,null]);
  const unknown=interrupted(48806);
  assert.deepEqual([unknown.zoomOn,unknown.zoomKnown,unknown.offscope,unknown.zoomCount],[0,0,0,0]);
});

test('exclude four unarmed pairs on both sides, including before weapon family filtering',()=>{
  const players=Object.keys(match.names).map(id=>get(id,'all'));
  const refs=players.flatMap(p=>axis(p,'first').refs);
  assert.equal(refs.length,160);
  assert.equal(refs.filter(e=>e.yes).length,80);
  for(const t of [33969,42192,44266,49246])assert.ok(!refs.some(e=>e.t===t));
  assert.ok(!axis(get('p1','rifle'),'first').refs.some(e=>e.t===49246));
  const noCamera=positionProfile({...match,rounds:match.rounds.map(r=>({...r,camera:null}))},'p1','all','all',world);
  assert.equal(axis(noCamera,'first').value,null);
  assert.equal(noCamera.stop.n,0);
});

test('mesh switch recomputes sight axes; only geometric candidates contribute to aim',()=>{
  const p=positionProfile(match,'p1','all','rifle',null);
  assert.equal(p.contested,0);
  assert.equal(p.aimMedian,null);
  assert.equal(axis(p,'aim').value,null);
  assert.equal(p.coverage,86);
  const q=get('p1','rifle');
  assert.deepEqual(pair(axis(q,'aim')),[15,19]);
  assert.deepEqual(pair(p.stop),pair(q.stop));
  assert.equal(q,get('p1','rifle'));
});

function trade(t,reply,who='a',distance=950){
  return {tick:t,victim_id:'c',victim_side:'T',killer_id:'b',frame_available:true,
    in_range_teammates:[{player_id:'a',distance}],
    avenged_by:reply==null?null:{tick:reply,player_id:who,kill_id:reply}};
}
function trades(events,end=500){
  const r={n:1,start:0,end,frames:[[0,[['a','T',true]]]],kills:[]};
  const m={rounds:[r],rate:64,training:{rounds:{1:{trades:events}}}};
  return positionProfile(m,'a','all','second');
}
test('trade denominator handles short rounds, same tick, 950 units, 5 seconds and duplicate responses',()=>{
  const result=(e,end)=>pair(axis(trades([e],end),'traded'));
  assert.deepEqual(result(trade(100,null),419),[0,0]);
  assert.deepEqual(result(trade(100,null),420),[0,1]);
  assert.deepEqual(result(trade(100,100)),[0,0]);
  assert.deepEqual(result(trade(100,420)),[1,1]);
  assert.deepEqual(result(trade(100,421)),[0,1]);
  assert.deepEqual(result(trade(100,150,'a',951)),[0,0]);
  assert.deepEqual(result(trade(100,150),150),[1,1]);
  assert.deepEqual(result(trade(100,150,'d'),150),[0,1]);
  const p=trades([trade(100,240),trade(200,240)],600);
  assert.deepEqual(pair(axis(p,'traded')),[1,2]);
  assert.equal(p.tradeTime,40/64);
});
