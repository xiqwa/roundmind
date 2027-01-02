import test from 'node:test';
import assert from 'node:assert/strict';
import {classifyQuestion} from '../studio-intent.mjs';

const fixtures={
  view:['当时视野受哪些因素影响？','这颗烟挡住多少视线','中心透射率多少','画面模糊','我为什么看不清前方','煙霧有擋視線嗎','Can I see through smoke?'],
  sound:['这个脚步声从哪边传来的','我当时能听见什么','落地声来自哪里','刚才响了一下','扔闪光弹的声音能听到吗','聽見槍聲了嗎','Who made that noise?'],
  throw:['我们刚才丢了几颗闪？','队友的道具密度怎么样','还有多久后摇结束','己方什么时候出手','谁扔的烟','手雷','投擲後搖多久'],
  cover:['最近的掩体在哪里','前方与脚下的高差','这堵墙离我多远？','近处有没有遮蔽物','现在眼高是多少','附近有箱子吗','附近的墙有多远'],
  flash:['这颗闪有没有帮队友进入香蕉道？','被白了多久','我吃了个闪吗','全白几秒','眼前白茫茫','闪白持续时间','刚刚有没有受闪','Am I flashed?'],
  unknown:['','   ',null,42,{},'谁赢了上一局','给我对面实时坐标','写代码','这个位置有几个人','下一步怎么走','他在假打吗','闪退怎么办','今天视野里的天气怎么样','烟花很美','脚步声和烟雾','a'.repeat(241)]
};
for(const [kind,questions] of Object.entries(fixtures)){
  test('local intent routing · '+kind,async()=>{
    for(const q of questions){
      const result=await classifyQuestion(q);
      assert.equal(result.kind,kind,String(q));
      assert.match(result.method,/本地/);
      assert.deepEqual(Object.keys(result).sort(),['kind','method']);
    }
  });
}

test('semantic-only phrases use the offline BGE table and no remote endpoint',async()=>{
  const original=globalThis.fetch;
  try{
    globalThis.fetch=()=>{throw Error('No network required');};
    for(const [q,k] of [['画面模糊','view'],['白茫茫','flash']]){
      const r=await classifyQuestion(q);
      assert.match(r.method,/BGE/);
      assert.equal(r.kind,k);
      assert.deepEqual(r,await classifyQuestion(q));
    }
  }finally{globalThis.fetch=original;}
});
