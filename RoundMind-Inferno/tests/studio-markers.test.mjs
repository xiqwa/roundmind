import {test} from 'node:test';
import assert from 'node:assert/strict';
import {actorRadius,markerState} from '../studio-markers.mjs';

const track={kind:'flashbang',id:31,points:[[100,1,2,3],[104,5,6,7],[108,8,9,10],[112,12,13,14]]};
const flash={type:'flashbang',id:36,projectile_id:31,position:[11,12,13],actor:'X',launch:{tick:98,position:[1,1,1]},
  track,tick:109,flashes:[{tick:109,victim_id:'p2',end_tick:150}]};
const frame={tick:109,tracks:[track],effects:[flash],utilityPick:flash,
  players:[{id:'p2',name:'Y',alive:true,x:230,y:85,z:1}]};
test('observed flight and release marker are time-bounded',()=>{
 const before=markerState({...frame,tick:97});
 assert.equal(before.origin,null);
 assert.deepEqual(before.tracks,[]);
 assert.deepEqual(before.effects,[]);
 const during=markerState({...frame,tick:104});
 assert.deepEqual(during.tracks[0].route,[[1,2,3],[5,6,7]]);
 assert.deepEqual(during.origin.point,[1,1,1]);
 assert.deepEqual(during.effects,[]);
 assert.deepEqual(during.impact,[]);
});
test('an entity persisting after detonation cannot fly again',()=>{
 const now=markerState({...frame,tick:112});
 assert.equal(now.tracks[0].flying,false);
 assert.deepEqual(now.tracks[0].route.at(-1),[8,9,10]);
 assert.equal(now.effects.length,1);
 assert.deepEqual(now.effects[0].point,[11,12,13]);
 assert.equal(now.impact[0].name,'Y');
 assert.deepEqual(now.impact[0].point,[230,85,66]);
 assert.deepEqual(markerState({...frame,players:[]}).impact,[]);
 assert.deepEqual(markerState({...frame,tick:151}).impact,[]);
});
test('smoke and fire ends are exclusive, no selected effect required',()=>{
 for(const type of ['smokegrenade','fire']){
   const f={effects:[{tick:50,type,position:[0,0,0],end_tick:902}]};
   assert.equal(markerState({...f,tick:901}).effects.length,1);
   assert.equal(markerState({...f,tick:902}).effects.length,0);
 }
});
test('the observer overlay never paints a retrospective mark',()=>{
 const state=markerState({...frame,observing:true,gunfire:[[109,'p2']]});
 assert.deepEqual(state,{tracks:[],effects:[],impact:[],shots:[]});
});
test('near camera actors get smaller foot marks',()=>{
 assert.ok(actorRadius([0,0],[0,120],true)<actorRadius([0,0],[0,11],true));
});
