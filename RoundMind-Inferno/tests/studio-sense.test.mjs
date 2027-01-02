import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import {queryObservation} from '../studio-observation.mjs';
import {senseUI} from '../studio-sense.mjs';

const read=name=>JSON.parse(gunzipSync(readFileSync(new URL('../assets/'+name+'.json.gz',import.meta.url))));
const d=read('studio');
function fixture(tick,id='p8',data=d,n=1){
  const replay=data.rounds.find(x=>x.n===n),rd=data.training?.rounds?.[n];
  const opts={rd,replay,tick,focusId:id,hz:data.rate,mapId:data.map};
  const snapshot=queryObservation({...opts,round:n,datasetId:data.match_id,data:data.training});
  return {...opts,snapshot,names:data.names};
}
function forbidden(){throw new Error('private or future evidence read');}
function guard(list,k){Object.defineProperty(list,k,{get:forbidden});return list;}
test('observer cut never depends on opponent coordinates, future rows, names, or event arrays',()=>{
  const ctx=fixture(3953);
  assert.ok(Object.isFrozen(ctx.snapshot));
  const before=senseUI(ctx);
  assert.match(before,/B 小 \/ 下水道/);
  assert.match(before,/约 1 人/);
  assert.doesNotMatch(before,/data-sense-aim|赛后核对|首次开火|本人首次受枪伤/);
  const frames=ctx.replay.frames.map(([t,rows])=>t>ctx.tick?guard([t],1):[t,rows.map(row=>{
    if(row[0]===ctx.focusId)return row;
    return new Proxy(row,{get(a,k){if(!['0','1'].includes(k))forbidden();return a[k];}});
  })]);
  const replay=guard(guard({frames,n:1},'end'),'winner');
  const rd=new Proxy({},{get:forbidden});
  assert.equal(senseUI({...ctx,rd,replay,names:rd}),before);
  for(const [,t] of before.matchAll(/data-sense-time="(\d+)"/g))assert.ok(Number(t)<=ctx.tick);
});
test('future cues in a malformed snapshot and grenade locations cannot become a player estimate',()=>{
  const c=fixture(3953),snapshot=structuredClone(c.snapshot);
  const s=snapshot.estimates.sounds;
  s.signals=[{t:3950,kind:'blast',sector:'S(0,0)',weight:.9,model:'detonate'}];
  const before=senseUI({...c,snapshot});
  assert.match(before,/无法估计人数/);
  const future=guard({t:3954},'kind');
  s.signals.push(future);
  assert.equal(senseUI({...c,snapshot}),before);
});
test('a mismatched identity, round, current tick, or future source has no analysis',()=>{
  const c=fixture(3953),snapshot=structuredClone(c.snapshot);
  snapshot.record.source_tick=3954;
  for(const patch of [{snapshot},{focusId:'p2'},{tick:3952},{replay:{n:2}},{mapId:'de_dust2'}]){
    const view=senseUI({...c,...patch,reveal:true});
    assert.doesNotMatch(view,/data-sense|赛后核对/);
  }
});
test('only explicit reveal opens the 3 second result layer, earlier evidence remains intact',()=>{
  const c=fixture(3085);
  const before=senseUI(c),after=senseUI({...c,reveal:true});
  assert.equal(senseUI({...c,reveal:'true'}),before);
  assert.equal(after.split('<section class="sn-after">')[0],before.split('<button type="button" data-sense-reveal>')[0]);
  assert.match(after,/data-sense-aim="3086"/);
  assert.match(after,/66.4 u\/s/);
  assert.doesNotMatch(after,/Nova|击杀|胜利|失败|胜负/);
  const frames=c.replay.frames.map(([t,rows])=>t>c.tick+c.hz*3?guard([t],1):[t,rows.map(row=>
      row[0]===c.focusId?row:new Proxy(row,{get(a,k){if(!['0','1'].includes(k))forbidden();return a[k];}}))]);
  const future=guard({tick:c.tick+c.hz*3+1},'victim_id');
  const replay=guard({...c.replay,frames},'winner');
  const rd=guard({...c.rd,impacts:[...c.rd.impacts,future]},'trades');
  assert.equal(senseUI({...c,replay,rd,reveal:true}),after);
});
test('death and round end cut off subsequent actions; stale samples do not silently move the boundary',()=>{
  const at=fixture(3085,'p6');
  const after=senseUI({...at,reveal:true});
  assert.match(after,/本人离场/);
  assert.match(after,/至 3086。/);
  assert.doesNotMatch(after,/data-sense-aim/);
  const dead=senseUI({...fixture(3086,'p6'),reveal:true});
  assert.match(dead,/本人已离场/);
  const end=senseUI({...fixture(8950,'p1'),reveal:true});
  assert.match(end,/回合结束/);
  const late=fixture(3085),snap=structuredClone(late.snapshot);
  snap.record.source_tick=3070;
  assert.doesNotMatch(senseUI({...late,snapshot:snap,reveal:true}),/data-sense-reveal|sn-after/);
});
test('an archive without firing or audio channels never claims there were zero shots',()=>{
 const pro=read('pro'),r=pro.rounds[0],id=r.frames[0][1].find(p=>p[2])[0];
 const html=senseUI({...fixture(r.frames[0][0],id,pro,r.n),reveal:true});
 assert.match(html,/缺少逐枪通道/);
 assert.match(html,/声音记录缺失/);
 assert.doesNotMatch(html,/开火 0 次|data-sense-aim|undefined|NaN/);
});
