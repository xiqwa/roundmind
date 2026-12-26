"""离线、无脚本的中文单文件报告。"""
from __future__ import annotations

import base64
import hashlib
import json
import math
import re
from html import escape
from pathlib import Path

from .pro import FOCUS, SOURCE, learning_references
from .coach import diagnose


def esc(value):
    return escape(str(value), quote=True)


def number(value, percent=False, scale=1):
    if value is None:
        return "暂无数据"
    try:
        v = float(value) * scale
        return (f"{v:.1f}".rstrip("0").rstrip(".") + ("%" if percent else "")) if math.isfinite(v) else "暂无数据"
    except (TypeError, ValueError):
        return "暂无数据"


def _slug(name):
    part = re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("_")
    digest = hashlib.md5(name.encode("utf-8", "replace")).hexdigest()[:8]
    return (part[:40] + "_" if part else "") + digest


def write_report(data, output, heatmaps=None, *, team=None, player=None, references=()):
    """写入 HTML；筛选只影响展示，比赛总比分和原始数据保持完整。"""
    if isinstance(data, (str, Path)):
        data = json.loads(Path(data).read_text(encoding="utf-8"))
    heatmaps = heatmaps or {}
    meta, teams = data["meta"], data["teams"]
    selected = [p for p in data["players"] if (not team or p["team"] == team) and
                (not player or p["name"] == player)]
    if (team or player) and not selected:
        raise ValueError("筛选条件没有匹配的选手")

    def image(key, label):
        path = Path(heatmaps[key]) if key in heatmaps else None
        if path is None or not path.is_file():
            return '<p class="muted">暂无足够位置样本，未生成热力图。</p>'
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        return f'<figure><img alt="{esc(label)}" src="data:image/png;base64,{encoded}"><figcaption>{esc(label)}</figcaption></figure>'

    def metrics(items):
        return '<dl>' + ''.join(f'<div><dt>{esc(k)}</dt><dd>{esc(v)}</dd></div>' for k, v in items) + '</dl>'

    parts = ['<!doctype html><html lang="zh-CN"><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width,initial-scale=1"><title>CS Lens · 比赛复盘</title>',
             '''<style>
*{box-sizing:border-box}body{margin:0;background:#0c1420;color:#e4edf6;font:16px/1.7 system-ui,"Microsoft YaHei",sans-serif}main{max-width:1240px;margin:auto;padding:32px}h1{font-size:38px;line-height:1.3}h2{margin-top:42px;border-bottom:1px solid #304254;padding-bottom:10px}h3{margin:0 0 12px}a{color:#77d9ce}p{overflow-wrap:anywhere}.muted,dt,figcaption{color:#a3b6c9}.tag{color:#77d9ce;letter-spacing:2px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:18px}.card,article{background:#152232;border:1px solid #304254;border-radius:14px;padding:22px;margin-bottom:18px}dl{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:14px;margin:14px 0}dd{font-size:22px;margin:0;font-weight:650}dt{font-size:13px}table{border-collapse:collapse;width:100%;white-space:nowrap}td,th{padding:12px;text-align:left;border-bottom:1px solid #304254}.scroll{overflow-x:auto}img{width:100%;height:auto;border-radius:10px}figure{margin:12px 0}ul{padding-left:22px}.severity{border-left:4px solid #f5b96f}footer{margin-top:40px;font-size:14px;color:#a3b6c9}@media(max-width:600px){main{padding:16px}h1{font-size:28px}.grid{grid-template-columns:1fr}}@media print{body{background:white;color:black}.card,article{background:white;break-inside:avoid}a{color:#17554d}dt,figcaption,.muted,footer{color:#444}}
</style><main>''', '<header><p class="tag">CS LENS / 证据化复盘</p>',
             f'<h1>{esc(meta.get("map_cn", meta.get("map")))} · {esc(teams["A"]["score"])} : {esc(teams["B"]["score"])}</h1>',
             f'<p>{esc(teams["A"]["name"])} vs {esc(teams["B"]["name"])} · {esc(meta["rounds"])} 回合 · {esc(meta.get("file", ""))}</p></header>',
             '<p class="muted">规则分析。问题与训练建议需要结合录像确认；经验阈值尚未经职业样本校准。</p>']
    if team or player:
        parts.append(f'<p>当前筛选：队伍 {esc(team or "全部")} / 选手 {esc(player or "全部")}。比分与时间线保留全场上下文。</p>')
    parts.append('<h2>比赛概览</h2><div class="grid">')
    for key, t in teams.items():
        if team and team != key:
            continue
        totals = t["totals"]
        parts.append(f'<article><h3>{esc(t["name"])}</h3>' + metrics([
            ("首杀胜率", number(totals.get("opening_win_rate"), True, 100)),
            ("首杀转化率", number(totals.get("first_kill_conversion"), True, 100)),
            ("补枪率", number(totals.get("trade_rate"), True, 100)),
            ("每回合道具", number(t["utility"].get("util_per_round"))),
            ("最近队友间距 / 单位", number(t["positioning"].get("avg_nearest_teammate"))),
        ]) + '</article>')
    parts.append('</div><h2>队伍对比</h2><div class="scroll"><table><tr><th>指标</th>' + ''.join(f'<th>{esc(t["name"])}</th>' for t in teams.values()) + '</tr>')
    for label, group, key, pct in [("ADR", "totals", "adr", False), ("闪光效率 / 人每颗", "utility", "flash_eff", False), ("5v4 被翻盘", "man_advantage", "throws", False), ("4v5 翻盘", "man_advantage", "comebacks", False), ("平均装备 / $", "economy", "equip_avg", False)]:
        parts.append(f'<tr><td>{label}</td>' + ''.join(f'<td>{number(t[group].get(key), pct)}</td>' for t in teams.values()) + '</tr>')
    for side in ("T", "CT"):
        parts.append(f'<tr><td>{side} 胜率（回合数）</td>' + ''.join(f'<td>{number(t["sides"][side]["win_rate"], True, 100) if t["sides"][side]["rounds"] else "暂无数据"} ({t["sides"][side]["rounds"]})</td>' for t in teams.values()) + '</tr>')
    parts.append('</table></div><h2>购买与经济</h2><div class="grid">')
    for t in teams.values():
        parts.append(f'<article><h3>{esc(t["name"])}</h3>' + ''.join(f'<p>{esc(b)}：{esc(v["rounds"])} 回合，胜率 {number(v["win_rate"], True, 100)}</p>' for b, v in t["buy"].items()) + '</article>')
    parts.append('</div><h2>选手表现</h2><div class="grid">')
    for p in selected:
        s, a, u, pos = (p[k] for k in ("stats", "aim", "utility", "positioning"))
        parts.append(f'<article><h3>{esc(p["name"])}</h3><p class="muted">{esc(p["team_name"])} · {esc(p["role"])}（规则推测） · SteamID {esc(p["steamid"])}</p>' + metrics([
            ("K / D / A", f'{s["kills"]} / {s["deaths"]} / {s["assists"]}'),
            ("ADR", number(s["adr"])), ("KAST", number(s["kast"], True)),
            ("HS", number(s["hs_pct"], True)), ("首杀 / 首死", f'{s["opening_kills"]} / {s["opening_deaths"]}'),
            ("补枪率", number(s.get("trade_rate"), True, 100)),
            ("伤害事件命中率", number(a["accuracy"], True, 100)),
            ("脱节时间占比", number(pos.get("isolated_pct"), True, 100)),
            ("闪光效率", number(u["flash_eff"])), ("道具伤害 / 回合", number(u["util_dmg_per_round"])),
        ]) + image('player_' + _slug(p["name"]), p["name"] + ' 存活位置') + '</article>')
    parts.append('</div><h2>个人综合诊断 · 职业参考对比</h2><p class="muted">站位看队形与脱节，选位看阵亡是否可被补枪；距离指标无法证明掩体、视线或角度是否安全。职业录像学习与真实样本数值对比分开呈现。</p>')
    for profile in diagnose(data, references)['players']:
        if (team and profile['team'] != team) or (player and profile['name'] != player):
            continue
        parts.append(f'<article><h3>{esc(profile["name"])} · {esc(profile["role"])}</h3><p>{esc(profile["sample_note"])}</p>')
        if not profile['reference_sources']:
            parts.append('<p>尚无匹配的真实职业样本。导入职业比赛 analysis.json 后可显示差值；当前不计算职业评分。</p>')
        else:
            parts.append('<p>参考来源：' + esc('；'.join(profile['reference_sources'])) + '</p>')
        parts.append('<div class="scroll"><table><tr><th>维度 / 指标</th><th>本场</th><th>加权参考中位数</th><th>差值</th><th>选手场次样本</th><th>结论</th></tr>')
        for row in profile['metrics']:
            parts.append('<tr>' + ''.join(f'<td>{esc(v)}</td>' for v in [row['category'] + ' / ' + row['label'], number(row['value']) + ' ' + row['unit'], number(row['reference']), number(row['delta']), row['samples'], row['status']]) + '</tr>')
            if row['contributors']:
                parts.append('<tr><td colspan="6"><details><summary>参考选手与每场权重</summary>' + esc('；'.join(f'{c["name"]} (年度名次 {c["annual_rank"] or "未入榜"}，权重 {c["weight"]})' for c in row['contributors'])) + '</details></td></tr>')
        parts.append('</table></div><h4>改进与练习</h4>')
        targets = profile['priorities'] or [next(r for r in profile['metrics'] if r['category'] == c) for c in ('站位', '选位', '对枪', '道具')]
        if not profile['priorities']:
            parts.append('<p class="muted">以下为通用复查练习，尚未通过职业差值确认是本人的短板。</p>')
        for row in targets:
            parts.append(f'<p><b>{esc(row["label"])}</b>：{esc(row["drill"])}</p>')
        parts.append('<h4>可定位的首个接触</h4>')
        for ev in profile['evidence']:
            parts.append(f'<p><a href="#round-{int(ev["round"])}">第 {int(ev["round"])} 回合</a> · {number(ev["seconds"])} 秒 · {esc(ev["text"])}</p>')
        if not profile['evidence']:
            parts.append('<p>未记录该玩家参与的首个接触。</p>')
        parts.append('<p>区域停留占比：' + esc('；'.join(f'{k} {v:.0%}' for k, v in profile['zones'].items()) or '暂无数据') + '</p></article>')
    parts.append('<h2>队伍热力图</h2><p class="muted">每秒采样存活位置；颜色表示停留密度，不表示击杀数量。无攻防侧样本时不生成图片。</p><div class="grid">')
    for key, t in teams.items():
        if team and team != key:
            continue
        for side in ("T", "CT"):
            label = t["name"] + ' / ' + side
            parts.append(f'<article><h3>{esc(label)}</h3>' + image(f'team_{key}_{side}', label) + '</article>')
    parts.append('</div><h2>回合时间线</h2>')
    for r in data["rounds"]:
        o, plant = r.get("opening"), r.get("plant")
        parts.append(f'<article id="round-{int(r["round"])}"><h3>第 {int(r["round"])} 回合 · {esc(r["winner_name"])} 获胜 · {esc(r["score"]["A"])}:{esc(r["score"]["B"])}</h3>')
        parts.append('<p>购买：' + '；'.join(f'{esc(teams[k]["name"])} {esc(v)}' for k, v in r.get("buy", {}).items()) + '</p>')
        if o:
            parts.append(f'<p>首杀 {number(o.get("seconds"))} 秒：{esc(o["attacker"])} → {esc(o["victim"])} · {esc(o.get("weapon", ""))} · {esc(o.get("zone", ""))}</p>')
        if plant:
            parts.append(f'<p>下包 {number(plant.get("seconds"))} 秒：{esc(plant.get("planter", ""))} / {esc(plant.get("site", ""))} 点</p>')
        parts.append('<p>' + esc('；'.join(r.get('notes', []))) + '</p></article>')
    parts.append('<h2>问题、证据与训练</h2><p class="muted">回合链接用于定位复查。仅列出回合号的证据并不证明该回合存在具体失误。</p>')
    findings = list(data.get("findings", []))
    # 包含未进入全场前 18 条的个人问题，避免筛选后漏项。
    for p in selected:
        for f in p.get("findings", []):
            if f not in findings:
                findings.append(f)
    for f in sorted(findings, key=lambda f: f.get("severity", 0), reverse=True):
        if team and f.get("team") != team:
            continue
        if player and f.get("player") != player and f.get("scope") != 'player:' + player:
            continue
        parts.append(f'<article class="severity"><h3>{esc(f["title"])}</h3><p class="muted">{esc(f["scope"])} · {esc(f["category"])} · 优先级 {esc(f["severity"])} / 5</p><p>{esc(f["detail"])}</p><ul>')
        for ev in f.get("evidence", []):
            rn = int(ev["round"])
            parts.append(f'<li><a href="#round-{rn}">第 {rn} 回合</a>：{esc(ev.get("text", ""))}</li>')
        parts.append(f'</ul><p><b>建议：</b>{esc(f.get("advice", ""))}</p><p><b>训练：</b>{esc(f.get("drill", ""))}</p><p><b>职业录像观察：</b>{esc(FOCUS.get(f.get("pro_ref"), "结合对应角色观察站位、信息与队友行动。"))}</p></article>')
    parts.append('<h2>职业学习</h2><p>以下为角色学习示例，非实时排名，也不代表本场存在相同战术。选手信息参考 <a href="' + SOURCE + '">Vitality 官方介绍</a>；观看外部录像需要联网。</p><div class="grid">')
    for ref in learning_references(meta.get("map", "")):
        parts.append(f'<article><h3>{esc(ref["role"])}</h3><p>{esc(ref["focus"])}</p>' + ''.join(f'<p>{esc(p["name"])} · <a href="{esc(p["profile"])}">选手资料</a> · <a href="{esc(p["pov"])}">搜索 POV</a></p>' for p in ref["players"]) + '</article>')
    parts.append('</div><footer><h2>方法与限制</h2><p>数据来源：CS2 demo，经 awpy 解析，由 CS Lens 聚合。时间从冻结结束计算。命中率为伤害事件数 / 开枪数，可能受散弹、穿透等影响，不是真实弹道命中率。预瞄与甩枪数据是近似指标。缺失数据不等于 0；未参赛的攻防侧不应作比较。角色、经验阈值和规则建议均需人工复查。部分证据只有回合定位，不能据此认定具体行为。Nuke / Vertigo 等多层地图雷达存在高度歧义。报告无外部资源依赖，图片已内嵌。</p></footer></main></html>')
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text('\n'.join(parts), encoding="utf-8")
    return output
