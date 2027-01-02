import test from 'node:test';
import assert from 'node:assert/strict';
import {coverAt,duelContext,sightSequence} from '../studio-mechanics.mjs';
import {describe} from '../studio-evidence.mjs';
import {reportHtml} from '../studio-report.mjs';
const players=(t=99)=>[['p1','CT',t<100,0,0,30,0,0,t<100?70:0,'awp',0],['p2','T',true,400,0,0,180,0,95,'ak47',0]];
const ctx={replay:{frames:[[96,players()],[100,players(100)]]},mapId:'de_mirage',rd:{places:{100:{p1:'Catwalk'}},flashCoverage:true,flashes:[['p2',99,100]],smokes:[[97,101,[200,0,0]]],utilityEffects:[]},getWorld:()=>({raycast:()=>Infinity})};
const duel={t:100,pair:['p1','p2']};
test('pre-impact health and relative height come from earlier live states',()=>{
 const d=duelContext(ctx,duel);
 assert.equal(d.at,96);
 assert.equal(d.persons[0].hp,70);
 assert.equal(d.persons[0].location,'B 小道');
 assert.equal(d.persons[1].flash,false);
 assert.equal(d.persons[1].cover,0);
 assert.equal(d.smoke,true);
 assert.equal(d.height,30);
 assert.equal(duelContext(ctx,{...duel,pair:['p2','p1']}).height,-30);
});
test('missing prior, stale and dead samples do not supply pre-impact evidence',()=>{
 for(const t of [96,109,119]) {
  const d=duelContext(ctx,{...duel,t});
  assert.equal(d.persons[0].hp,null);
  assert.equal(d.persons[0].cover,null);
  assert.equal(d.smoke,null);
 }
});
test('a cover count distinguishes full blockage, a clear path and incomplete geometry',()=>{
 const a={x:40,y:0,z:50},b={x:0,y:0,z:50};
 assert.equal(coverAt({raycast:()=>2},a,b),9);
 assert.equal(coverAt({raycast:()=>Infinity},a,b),0);
 assert.equal(coverAt({raycast:()=>NaN},a,b),null);
 assert.equal(coverAt(null,a,b),null);
});
test('a turn through the yaw boundary is small and head motion after death is ignored',()=>{
 const r={frames:[179,-179,-83,25].map((yaw,i)=>[i*16,[['p1','CT',i<3,0,0,0,yaw,0,80,'awp',0]]])};
 assert.deepEqual(sightSequence(r,'p1',0,50).map(x=>x.tick),[0,32]);
});
test('an incomplete flash channel cannot establish the tactical value of a flash',()=>{
 const result=describe('flash',{record:{requested_tick:144,source_tick:144,player:{alive:true}},estimates:{}},'这颗闪有没有帮队友进入香蕉道？');
 assert.match(result.lines.join(''),/未知/);
 assert.match(result.lines.join(''),/不能确认/);
 assert.deepEqual(result.refs.map(x=>x.tick),[144]);
});
test('an exported stand-alone report always inserts player names as literal text',()=>{
 const data={map:'de_mirage',names:{p1:'one'},rate:64,source:'local',match_id:'test'};
 const report=reportHtml(data,{totals:{rounds:0},events:[],rounds:[],players:[{id:'p1',name:'<b>Test & 42</b>'}]});
 assert.match(report,/&lt;b&gt;Test &amp; 42&lt;\/b&gt;/);
 assert.doesNotMatch(report,/<b>Test & 42/);
});
