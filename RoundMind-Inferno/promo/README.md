# RoundMind 宣传片

成片：[`output/RoundMind-promo.mp4`](output/RoundMind-promo.mp4)，42 秒，1920×1080，24 fps，H.264 + AAC。

画面取自 FURIA vs Falcons 的 Inferno 职业录像，在 Blender 中用官方地图、人物和武器重建炼狱小镇 B 点：

| 时间 | 段落 | 内容 |
| --- | --- | --- |
| 0–4 秒 | 开场 | 「ROUNDMIND · 职业比赛 · 炼狱小镇 B 点」 |
| 4–20 秒 | 进攻 | 第 19 回合，Falcons 长枪打 B，安放 C4 |
| 20–36 秒 | 防守 | 第 10 回合，Falcons 守 B |
| 36–42 秒 | 结尾 | 「看懂每一个回合」 |

镜头剪辑、字幕、击杀播报、解说词和节拍点都写在 `timeline.json` 里。

## 文件

| 文件 | 用途 |
| --- | --- |
| `render.py` | 用 Blender（bpy 5.x，EEVEE）搭建场景并渲染指定帧段，输出 `frames/NNNN.png` |
| `worker.sh` | 在云端机器上渲染一个帧段，编码成 `segments/seg-NNNN.mp4` 并推送到 `claude/promo-seg-NNNN` 分支 |
| `mix.py` | 混音：解说配音、音乐（解说时自动压低音乐）、合成的枪声和转场音效，输出 `audio.wav` |
| `assemble.sh` | 合成画面帧、字幕叠层和音轨，调色并输出成片 |

## 重新渲染

```bash
python render.py --start 0 --end 1008 --out frames
```

每个帧段都可以单独渲染。脚本会从该镜头的切点开始预跑相机和走路动画，所以不同机器分段渲染的画面能对上。整片 1008 帧，按 112 帧一段分开渲染。

`mix.py` 和 `assemble.sh` 还需要以下素材，它们在制作时生成，没有放进仓库：

- `voice/voice.json` 和对应的配音文件
- `music/music.wav`
- `overlay/overlay.mov`（带透明通道的字幕和击杀播报叠层）

只改画面时，可以从成片里取出原有音轨直接复用。
