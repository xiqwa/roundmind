import test from 'node:test';
import assert from 'node:assert/strict';
import {handsView, cameraPose, variant} from '../studio-hands.mjs';
import {actorPose} from '../studio-actors.mjs';
const actor=Object.freeze({id:'p8',alive:true,weapon:'P250',side:'T',x:0,y:0,z:0,pitch:0,yaw:0});
const opt=(p,t,extra={})=>({tick:Math.floor(t),visualTick:t,focusId:p.id,tickRate:64,cinematicMotion:true,...extra});
function pose(p,t,extra){
 const f=opt(p,t,extra);
 return cameraPose(actorPose(p,f),p,t,64,f);
}
test('recording aliases and gunfire spellings share a first-person assembly',()=>{
 for(const [a,b,k] of [
   ['USP-S','usp_silencer','pistol'],['Desert Eagle','deagle','pistol'],['P250','p250','pistol'],
   ['M4A1-S','m4a1_silencer','rifle'],['AK-47','ak47','rifle'],['MAC-10','mac10','rifle'],
   ['Smoke Grenade','smokegrenade','utility'],['High Explosive Grenade','hegrenade','utility'],
   ['Incendiary Grenade','incgrenade','utility'],['Flashbang','flashbang','utility']
 ])assert.equal(variant(a,k),variant(b,k),a);
});
test('tick-based shot impulse, slide travel, settling and non-owned events',()=>{
 const at=t=>pose(actor,t,{gunfire:[[3086,'p8','p250'],[3087,'p1','glock']]});
 assert.equal(at(3085.9).flash,0);
 assert.ok(at(3086).flash>0);
 assert.ok(at(3087.5).slide>at(3086).slide);
 assert.ok(at(3087).pitch>at(3086).pitch);
 assert.equal(at(3093).flash,0);
 assert.equal(at(3107).slide,0);
 assert.equal(at(3107).pitch,pose(actor,3107).pitch);
 assert.deepEqual(at(3086),at(3086));
});
test('windup, release and follow-through are driven by the active throw only',()=>{
 const p={...actor,id:'p10',weapon:'Flashbang'};
 const at=t=>pose(p,t,{throws:[[4101,'T','flashbang','p10']]});
 assert.equal(at(4070).wind,0);
 assert.ok(at(4094).wind>.9);
 assert.equal(at(4100.94).hidden,false);
 assert.ok(at(4101).release&&at(4101).hidden);
 assert.equal(at(4101).flash,0);
 assert.ok(at(4104).y>at(4114).y);
 assert.equal(at(4120).hidden,true);
 const next=pose({...p,weapon:'Glock-18'},4127,{throws:[[4101,'T','flashbang','p10']]});
 assert.equal(next.id,'pistol');assert.equal(next.hidden,false);
 assert.equal(pose({...p,highRate:true,pin:0},4094,{throws:[[4101,'T','flashbang','p10']]}).wind,0);
 assert.equal(pose(p,4094,{throws:[[4101,'T','flashbang','p10']],cinematicMotion:false}).wind,0);
});
test('manual inspection holds the requested tick and returns to original pose',()=>{
 for(const weapon of ['knife','P250','AK-47','AWP','Smoke Grenade','C4 Explosive']){
   const p={...actor,weapon};
   const turn=progress=>pose(p,3086,{previewInspectIds:[p.id],inspectProgress:progress,gunfire:[[3086,p.id,'p250']]});
   assert.equal(turn(.3).flash,0);
   assert.equal(turn(.3).inspect,1);
   assert.notEqual(turn(.3).roll,turn(.55).roll);
   assert.deepEqual(turn(0),turn(1));
   assert.deepEqual(turn(1),pose(p,3086));
 }
});
test('no held models during personal observations, defuse or dual-camera review',()=>{
 const a={weapon:'pistol'};
 const evidence={get replay(){throw Error('must not use other evidence');}};
 for(const state of [{observing:true},{observation_mode:'player_observation'},{dual:true},{classic:true}]){
   assert.equal(cameraPose(a,actor,1,64,Object.assign(Object.create(evidence),state)),null);
 }
 assert.equal(cameraPose({...a,defuse:true},actor,1),null);
 assert.equal(cameraPose(a,{...actor,alive:false},1),null);
 assert.equal(pose({...actor,weapon:null},1),null);
});
test('reload withdraws and seats a magazine; slide follows reinsertion',()=>{
 const at=reloadPhase=>cameraPose({weapon:'pistol',reload:true,reloadPhase},actor,1);
 assert.equal(at(0).mag,0);assert.equal(at(.36).mag,1);assert.equal(at(.7).mag,0);
 assert.ok(at(.73).slide>0);assert.deepEqual(at(1),at(0));
});
test('all assemblies remain finite across repeated seeks, narrow screens and resource disposal',()=>{
 const view=handsView(),geos=new Set(),freed=new Set(),shaders=new Set();
 let snap=[],tris=0;
 const renderer={autoClear:true,clearDepth(){},render(s,camera){
   assert.equal(this.autoClear,false);s.updateMatrixWorld(true);snap=[];tris=0;
   s.traverseVisible(o=>{
     if(!o.isMesh)return;
     const g=o.geometry;
     snap.push(...o.matrixWorld.elements);tris+=g.index.count/3;
     if(!geos.has(g)){
        geos.add(g);g.addEventListener('dispose',()=>freed.add(g));
        for(const a of Object.values(g.attributes))assert.ok(a.array.every(Number.isFinite));
     }
     shaders.add(o.material);
   });
   assert.ok(snap.every(Number.isFinite));assert.ok(tris>0&&tris<60000);
   assert.ok(camera.projectionMatrix.elements.every(Number.isFinite));
 }};
 const seek=(weapon,t,more={})=>{
   const p={...actor,weapon},f=opt(p,t,more);
   view.draw(renderer,t>200?1.8:.69,actorPose(p,f),p,t,64,f);
   assert.equal(renderer.autoClear,true);return snap;
 };
 const f={gunfire:[[95,actor.id,'ak47']]};
 const first=seek('AK-47',97,f);
 for(const w of ['AK-47','M4A4','M4A1-S','MP9','P250','USP-S','Desert Eagle','SSG 08','AWP','Knife',
   'Smoke Grenade','Flashbang','Molotov','Incendiary Grenade','High Explosive Grenade','decoy','C4 Explosive']){
   for(const t of [105,900.25])seek(w,t,{previewInspectIds:[actor.id],inspectProgress:.43});
 }
 seek('Flashbang',401,{throws:[[400,'T','flashbang',actor.id]]});
 assert.deepEqual(first,seek('AK-47',97,f));
 const previous=geos.size;seek('AK-47',97,f);assert.equal(geos.size,previous);
 assert.throws(()=>view.draw({...renderer,render(){throw Error('interrupted draw');}},1.6,{weapon:'rifle'},actor,1,64,{}),/interrupted/);
 view.dispose();view.dispose();assert.deepEqual(geos,freed);
 assert.ok(shaders.size>=3);
});
