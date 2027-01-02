import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import {buildSummary} from '../studio-summary.mjs';
import {reportHtml} from '../studio-report.mjs';
import {tellRound,duelPair,momentAt,storyUI} from '../studio-story.mjs';
import {states} from '../studio-core.mjs';
import {collectUtility,utilityUI,utilityPair} from '../studio-utility.mjs';
const fixture=name=>JSON.parse(gunzipSync(readFileSync(new URL('../assets/'+name+'.json.gz',import.meta.url))));
const data=fixture('studio'),pro=fixture('pro');
const s=buildSummary(data);
test('30 round digests use available event times and real player identities, source remains unchanged',()=>{
 for(const d of [data,pro]){
   const summary=buildSummary(d);
   d.rounds.forEach((r,i)=>{
     const row=summary.rounds[i];
     const actual=new Set([...r.kills.map(k=>k[0]),r.plant,...(r.bomb||[]).map(e=>e.tick)]);
     const before=JSON.stringify(r.kills);
     const seq=tellRound(d,r,row);
     assert.equal(seq.win,r.winner);
     assert.ok(seq.highlights.length>0&&seq.highlights.length<=4);
     for(const e of seq.highlights){
       assert.ok(actual.has(e.tick));
       assert.ok(!e.id||Object.hasOwn(d.names,e.id));
       assert.ok(!e.after||e.after.CT>=0&&e.after.T>=0);
     }
     assert.equal(JSON.stringify(r.kills),before);
     assert.ok(!storyUI(seq,r,r.start,d.rate).includes('undefined'));
   });
 }
});
test('chronicle separates the first kill, lead changes, planting, defusing and explosion',()=>{
 const values=data.rounds.map((r,i)=>tellRound(data,r,s.rounds[i]));
 assert.equal(values[0].site,'B 区');
 assert.deepEqual(momentAt(values[0],3086).after,{T:5,CT:4});
 assert.deepEqual(momentAt(values[0],8971).after,{T:2,CT:0});
 assert.equal(values[1].ending,'拆除炸弹');
 assert.match(values[4].title,/丢掉首杀/);
 assert.equal(values[5].ending,'炸弹爆炸');
 const group=tellRound(pro,pro.rounds[12],buildSummary(pro).rounds[12]);
 assert.equal(group.moments.filter(x=>x.tick===126293).length,1);
 assert.match(group.moments.at(-1).body,/先后不明/);
});
test('shooter and target are alive on same recorded frame strictly before the death',()=>{
 const a=duelPair(data,data.rounds[0],s.rounds[0],3086,'p8');
 assert.deepEqual([a.left,a.right,a.at],['p8','p6',3081]);
 assert.ok(a.at<a.kill);
 const b=duelPair(data,data.rounds[0],s.rounds[0],3086,'p6');
 assert.deepEqual([b.left,b.right,b.at],['p6','p8',3081]);
});
test('utility inventory keeps a direct entity link separate from a flight inferred for a fire',()=>{
 const all=data.rounds.flatMap(r=>collectUtility(data,r));
 assert.equal(all.length,147);
 assert.equal(all.filter(e=>e.link==='实体匹配').length,122);
 assert.equal(all.filter(e=>e.type==='fire'&&e.link!=='实体匹配').length,25);
 assert.equal(all.flatMap(e=>e.flashes).length,72);
 assert.equal(all.flatMap(e=>e.damage).length,43);
 assert.ok(all.every(e=>!e.launch||e.launch.tick<=e.tick));
});
test('an effect can only open the recorded impacted counterpart, never an unrelated kill',()=>{
 const r=data.rounds[1],items=collectUtility(data,r),item=items.find(i=>i.tick===11620);
 assert.equal(item.launch.tick,11508);
 assert.equal(item.entity_id,242);
 assert.equal(item.flashes[0].blind_seconds.toFixed(2),'3.34');
 assert.deepEqual(item.impact,['p5']);
 const p=utilityPair(data,r,item,'p10',states);
 assert.deepEqual([p.left,p.right,p.at],['p10','p5',11620]);
 const c=states(r,p.at,data.names).find(x=>x.id===p.right);
 assert.ok(Math.hypot(c.x-item.position[0],c.y-item.position[1],c.z-item.position[2])>1000);
 for(const t of [11282,11648])assert.equal(utilityPair(data,r,items.find(i=>i.tick===t),'p10',states),null);
});
test('missing channels remain unknown and report includes readable turning points',()=>{
 const r=pro.rounds[14];
 assert.equal(collectUtility(pro,r).length,0);
 const text=utilityUI(pro,r,[],'',null);
 assert.match(text,/生效记录缺失/);
 assert.doesNotMatch(text,/0 次生效/);
 const html=reportHtml(data,s);
 assert.equal(html.split('<article>').length-1,9);
 assert.ok(html.includes('3.34 秒')&&html.includes('Sage')&&html.includes('下包'));
});
