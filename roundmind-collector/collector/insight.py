"""Explain one moment the way a coach would: facts first, reads second, gaps last.

Design rule: a pro's read is not a score, it is a short chain of
"what I can check" -> "what that probably means" -> "what else it could mean".
This module produces exactly that chain, and refuses to fill the parts the demo
cannot answer (what the player actually saw, heard, or intended).

Everything returned is either a recorded fact (with a tick you can seek to) or a
explicitly-labelled inference with an alternative explanation. That is what makes
the output reviewable instead of authoritative.
"""
from __future__ import annotations

from .economy import round_economy

HZ = 64
NEAR_TEAMMATE = 400.0        # can trade / can hear footsteps
SUPPORT_RANGE = 800.0        # can realistically help within a few seconds
ISOLATED = 1200.0            # too far for any help in this fight
THREAT_RANGE = 900.0         # an enemy this close is the reason isolation matters
SMOKE_RADIUS = 144.0         # same reference radius effects.py uses


def _dist(a, b):
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2) ** 0.5


def _rows(frame):
    """steamid -> dict for one sampled frame."""
    out = {}
    for row in frame[1] if frame else ():
        steamid, side, alive, x, y, z, yaw, pitch, hp, weapon, *rest = row
        out[steamid] = {'side': side, 'alive': bool(alive), 'pos': (x, y, z),
                        'yaw': yaw, 'pitch': pitch, 'hp': hp, 'weapon': weapon,
                        'crouch': rest[0] if rest else None}
    return out


def _frame_at(frames, tick):
    best = None
    for frame in frames or ():
        if frame[0] <= tick:
            best = frame
        else:
            break
    return best


def _active(effects, kind, tick):
    hits = []
    for event in effects or ():
        if event.get('type') != kind or event.get('action') not in ('detonate', 'blind', 'start'):
            continue
        start = event.get('tick')
        end = event.get('end_tick') or start
        if start is None or not (start <= tick < end):
            continue
        hits.append(event)
    return hits


def _blind_left(effects, pid, tick):
    """Seconds of blindness still running for this player, from recorded events."""
    for event in effects or ():
        if event.get('type') != 'flashbang' or event.get('action') != 'blind':
            continue
        if event.get('victim_id') != pid:
            continue
        start, end = event.get('tick'), event.get('end_tick')
        if start is None or end is None or not (start <= tick < end):
            continue
        return round((end - tick) / HZ, 2)
    return None


def _recent(kills, number, tick, window=10 * HZ):
    """Kills inside the last `window` ticks of this round."""
    return [k for k in kills or ()
            if k.get('round') == number and tick - window <= k.get('tick', -1) <= tick]


def _alive(rows, side):
    return [pid for pid, st in rows.items() if st['side'] == side and st['alive']]


def _nearest(rows, pid, side_filter=None):
    me = rows.get(pid)
    if not me or not me['alive']:
        return None, None
    best = (None, None)
    for other, st in rows.items():
        if other == pid or not st['alive']:
            continue
        if side_filter and st['side'] != side_filter:
            continue
        pos = st['pos']
        if None in pos:
            continue
        d = _dist(me['pos'], pos)
        if best[0] is None or d < best[0]:
            best = (d, other)
    return best


def explain(frames, effects, kills, c4, round_info, tick, pid, names,
            economy=None, tactics_round=None, map_id=None, visibility=None):
    """Build a coach-style read for one player at one tick.

    ``frames`` is the replay round's frame list, ``effects`` the round effects,
    ``round_info`` the match round record. Everything else is optional.
    """
    frame = _frame_at(frames, tick)
    rows = _rows(frame)
    me = rows.get(pid)
    number = round_info.get('number')
    live = round_info.get('live_tick') or tick
    name = (names or {}).get(pid, pid)

    knowns, reads, unknowns = [], [], []
    if not me:
        return {'moment': {'round': number, 'tick': tick, 'player': pid, 'name': name},
                'situation': '这一刻没有该玩家的采样，无法给出判断。',
                'knowns': [], 'reads': [],
                'unknowns': ['没有该 tick 的位置快照'],
                'checklist': {'sampled': False}}

    alive = me['alive']
    seconds = round((tick - live) / HZ, 1)

    # --- recorded facts -----------------------------------------------------
    own = f"{name} 在 tick {tick}（回放 {seconds} 秒）{'存活' if alive else '已阵亡'}"
    if alive:
        own += f"，HP {me['hp']}，武器 {me['weapon'] or '未记录'}"
    knowns.append({'fact': own, 'tick': tick, 'source': 'demo'})

    mates = [p for p in _alive(rows, me['side']) if p != pid]
    enemies = _alive(rows, 'CT' if me['side'] == 'T' else 'T')
    knowns.append({'fact': f"己方存活 {len(mates) + (1 if alive else 0)} 人，对方存活 {len(enemies)} 人",
                   'tick': tick, 'source': 'demo'})

    near_d, near_pid = _nearest(rows, pid, me['side'])
    if near_d is None and alive:
        knowns.append({'fact': '当前帧内没有其他存活队友', 'tick': tick, 'source': 'demo'})
    if near_d is not None:
        knowns.append({'fact': f"最近的存活队友 {names.get(near_pid, near_pid) if names else near_pid} "
                               f"距离 {round(near_d)} 单位",
                       'tick': tick, 'source': 'demo'})

    enemy_d, enemy_pid = _nearest(rows, pid, 'CT' if me['side'] == 'T' else 'T')
    if enemy_d is not None:
        knowns.append({'fact': f"最近的存活敌人距离 {round(enemy_d)} 单位（位置，不含遮挡判断）",
                       'tick': tick, 'source': 'demo'})

    smokes = _active(effects, 'smokegrenade', tick)
    smokes_near = []
    if me['alive'] and me['pos'][0] is not None:
        smokes_near = [s for s in smokes
                       if s.get('position') and None not in s['position']
                       and _dist(me['pos'], tuple(s['position'])) < SMOKE_RADIUS * 3]
    smokes_mid = []
    if me['alive'] and me['pos'][0] is not None:
        smokes_mid = [s for s in smokes
                      if s.get('position') and None not in s['position']
                      and s not in smokes_near
                      and _dist(me['pos'], tuple(s['position'])) < 1200]
    if smokes_near:
        knowns.append({'fact': f"身边 {len(smokes_near)} 处烟体正在生效（按落点半径估算）",
                       'tick': tick, 'source': 'geometry'})
    elif smokes_mid:
        knowns.append({'fact': f"1200 单位内有 {len(smokes_mid)} 处烟体，不在本人身上",
                       'tick': tick, 'source': 'geometry'})

    blind_left = _blind_left(effects, pid, tick)
    if blind_left is not None:
        knowns.append({'fact': f"本人仍在受闪，剩余约 {blind_left} 秒", 'tick': tick, 'source': 'demo'})

    recent = _recent(kills, number, tick)
    mate_down = any(k.get('victim_side') == me['side'] for k in recent
                    if k.get('victim_id') != pid)
    we_killed = any(k.get('enemy') and k.get('side') == me['side'] for k in recent)
    if not recent:
        knowns.append({'fact': '最近 10 秒内没有击杀记录', 'tick': tick, 'source': 'demo'})
    if recent:
        latest = max(recent, key=lambda k: k['tick'])
        who = names.get(latest.get('actor_id'), latest.get('actor_id')) if names else latest.get('actor_id')
        victim = names.get(latest.get('victim_id'), latest.get('victim_id')) if names else latest.get('victim_id')
        knowns.append({'fact': f"最近 10 秒内有击杀：{who} 击杀 {victim}，tick {latest['tick']}",
                       'tick': latest['tick'], 'source': 'demo'})

    plant = next((e for e in c4 or ()
                  if e.get('action') == 'bomb_planted' and e.get('round') == number
                  and e.get('tick') is not None and e['tick'] <= tick), None)
    if not plant:
        knowns.append({'fact': '此时尚未下包', 'tick': tick, 'source': 'demo'})
    if plant:
        knowns.append({'fact': f"C4 已在第 {(plant['tick'] - live) / HZ:.0f} 秒安放",
                       'tick': plant['tick'], 'source': 'demo'})

    eco = economy or {}
    side_eco = (eco.get(me['side']) or {})
    if side_eco.get('label'):
        knowns.append({'fact': f"本回合 {me['side']} 方经济为{side_eco['label']}"
                               + (f"（人均装备约 ${side_eco['equipment_average']}）"
                                  if side_eco.get('equipment_average') is not None else ''),
                       'tick': tick, 'source': 'demo'})

    if tactics_round and tactics_round.get('primary'):
        knowns.append({'fact': f"本回合战术判定：{tactics_round['primary']}", 'tick': tick, 'source': 'demo'})

    # --- what he could actually see (geometry + smoke) ---------------------
    vision_state = 'unknown'
    if visibility:
        seen = [e for e in visibility['enemies'] if e['visible']]
        maybe = [e for e in visibility['enemies'] if e['likely_visible']]
        vision_state = 'ok'
        if vision_state == 'ok':
            if seen or maybe:
                names_seen = '、'.join(names.get(e['id'], e['id']) for e in (seen or maybe)[:3])
                knowns.append({'fact': f"几何判定视野内可能有 {len(seen or maybe)} 名敌人：{names_seen}",
                               'tick': tick, 'source': 'geometry'})
            else:
                knowns.append({'fact': '按几何与烟体判断，视野方向内没有可见敌人',
                               'tick': tick, 'source': 'geometry'})
            nearest = visibility['enemies'][0] if visibility['enemies'] else None
            if nearest and not nearest['visible']:
                why = []
                if nearest['geometry'] == 'blocked':
                    why.append('被墙挡住')
                elif nearest['smoke_on_line']:
                    why.append('视线穿烟')
                if nearest.get('in_fov') is False and nearest.get('angle') is not None:
                    why.append(f"不在视野方向（偏 {nearest['angle']}°）")
                if why:
                    knowns.append({'fact': f"最近的敌人 {round(nearest['distance'])} 单位，{'、'.join(why)}",
                                   'tick': tick, 'source': 'geometry'})
    else:
        unknowns.append('这一刻的可见性无法核实（本机没有该地图的碰撞网格）')

    aim = aim_context(frames, tick, pid, me, visibility)
    if aim and aim.get('facing'):
        distance = aim.get('nearest_distance')
        angle = aim.get('nearest_angle')
        if aim['facing'] == 'toward' and distance is not None:
            knowns.append({'fact': f"准星对着最近威胁的方向（偏 {angle}°，{distance} 单位）",
                           'tick': tick, 'source': 'demo'})
        elif aim['facing'] == 'away' and distance is not None:
            knowns.append({'fact': f"准星背对最近威胁（偏 {angle}°，{distance} 单位）",
                           'tick': tick, 'source': 'demo'})
        elif angle is not None and distance is not None:
            knowns.append({'fact': f"准星与最近威胁相差 {angle}°（{distance} 单位）",
                           'tick': tick, 'source': 'demo'})

    # --- reads (each with an alternative, never a verdict) ------------------
    if near_d is not None and alive:
        if near_d <= NEAR_TEAMMATE:
            reads.append({'claim': '身边有人，这一下可以打配合或互换',
                          'why': f'最近队友只有 {round(near_d)} 单位',
                          'alternative': '近不等于看得见：隔着墙或不看同一方向，也可能帮不上',
                          'confidence': 'high'})
        elif near_d <= SUPPORT_RANGE:
            reads.append({'claim': '有支援但不算贴身，交火后能不能补上取决于队友当时的位置',
                          'why': f'最近队友 {round(near_d)} 单位，在可支援范围内',
                          'alternative': '如果队友正在处理另一条线，这个距离也来不及',
                          'confidence': 'medium'})
        elif near_d >= ISOLATED:
            threat_close = enemy_d is not None and enemy_d <= THREAT_RANGE
            if threat_close:
                reads.append({'claim': '他离队友很远，而最近的敌人已经贴到近处，这一刻是孤立的',
                              'why': f'最近队友 {round(near_d)} 单位，最近敌人只有 {round(enemy_d)} 单位',
                              'alternative': '也可能是队伍有意让他单走牵制，孤立本身不等于失误',
                              'confidence': 'high'})
            else:
                reads.append({'claim': '他离队友很远，不过附近也没有敌人，暂时不算危险',
                              'why': f'最近队友 {round(near_d)} 单位，最近的敌人还在 {round(enemy_d) if enemy_d else "更远"} 单位外',
                              'alternative': '位置孤立只是当下的状态，敌人随时可以靠近',
                              'confidence': 'low'})

    if near_d is None and alive:
        reads.append({'claim': '没有可用的存活队友采样，等于独自面对',
                      'why': '当前帧里己方只剩本人或其位置未记录',
                      'alternative': '采样缺失也可能造成同样的结果',
                      'confidence': 'low'})

    if alive and len(mates) + 1 < len(enemies):
        reads.append({'claim': '人数处于劣势，硬接的代价比平时更高',
                      'why': f'己方 {len(mates) + 1} 对 {len(enemies)}',
                      'alternative': '如果占着有利地形或刚打完一套道具，劣势接战也可能是设计好的',
                      'confidence': 'medium'})

    if blind_left is not None:
        reads.append({'claim': '本人正在受闪，这一刻不该指望他提供有效信息',
                      'why': f'本人受闪还剩 {blind_left} 秒',
                      'alternative': '受闪前已经看到的东西仍然可用',
                      'confidence': 'high'})

    if alive and isinstance(me.get('hp'), int) and me['hp'] < 40:
        reads.append({'claim': '血量已经很低，这一下更像是最后的选择而不是常规交火',
                      'why': f'本人 HP 只有 {me["hp"]}',
                      'alternative': '低血量也可能是刚完成一次换人，位置主动权还在他手上',
                      'confidence': 'medium'})

    weapon = (me.get('weapon') or '').lower()
    if alive and side_eco.get('kind') in ('eco', 'force') and weapon.startswith(('ak', 'm4', 'awp')):
        reads.append({'claim': '经济局手里却有长枪，可能是保下来的枪，掉枪代价比平时更大',
                      'why': f'{side_eco["label"]} 但当前武器是 {me.get("weapon")}',
                      'alternative': '也可能刚从对手手里捡到，来源无法从录像确认',
                      'confidence': 'low'})

    # 先在准星推断之前判定"他看的方向是否被截断"，两处推断共用同一事实
    _vis = (visibility or {}).get('enemies') or []
    blocked_look = bool(_vis) and _vis[0].get('in_fov') \
        and _vis[0].get('distance', 9999) <= 900 \
        and (_vis[0].get('geometry') == 'blocked' or _vis[0].get('smoke_on_line'))

    if aim and aim.get('facing'):
        distance = aim.get('nearest_distance') or 0
        if aim['facing'] == 'away' and distance <= 900:
            reads.append({'claim': '他正看着的方向没有威胁，最近的敌人却在身后不远处',
                          'why': f"准星偏离 {aim['nearest_angle']}°，距离 {distance} 单位",
                          'alternative': '背身也可能是队形安排——有人替他看那一边',
                          'confidence': 'high'})
        elif aim['facing'] == 'toward' and aim.get('line_clear') is False and not blocked_look:
            reads.append({'claim': '准星架的方向是对的，但这条线此时此刻并不通',
                          'why': f"对着 {aim['nearest_angle']}° 方向，视线却被挡",
                          'alternative': '他可能在等烟散或等队友先动，架住本身就是目的',
                          'confidence': 'medium'})
        elif aim['facing'] == 'toward' and aim.get('line_clear') is not False:
            reads.append({'claim': '准星正架着威胁来的方向，这一步的站位是有准备的',
                          'why': f"偏差只有 {aim['nearest_angle']}°，距离 {distance} 单位",
                          'alternative': '架对方向不等于能打到，身位和掩体仍需核对',
                          'confidence': 'medium'})
        elif aim['facing'] == 'angled':
            reads.append({'claim': '准星在侧向，既不正面架也不完全背对，属于过渡姿态',
                          'why': f"与最近威胁相差 {aim['nearest_angle']}°",
                          'alternative': '过渡姿态可能正是他想要的，不用急着下结论',
                          'confidence': 'low'})
        if aim.get('turn_deg_s') and aim['turn_deg_s'] >= 60:
            reads.append({'claim': '他正在快速转身，说明这一刻状态在变化',
                          'why': f"半秒内转了约 {aim['turn_deg_s']:.0f}°",
                          'alternative': '也可能只是常规搜点，不一定是反应',
                          'confidence': 'low'})

    if visibility:
        seen = [e for e in visibility['enemies'] if e['visible']]
        blocked = [e for e in visibility['enemies']
                   if e['geometry'] == 'blocked' or e['smoke_on_line']]
        if seen:
            reads.append({'claim': '视野里有敌人，这一下是有信息支撑的交火',
                          'why': f"几何判定可见 {len(seen)} 人，最近 {seen[0]['distance']} 单位",
                          'alternative': '几何可见不等于画面里真的出现，转身与身位仍可能错过',
                          'confidence': 'medium'})
        elif blocked:
            nearest_blocked = blocked[0]
            # 只有"近且在看的那个方向被挡"才影响判断；地图上随便一堵墙不算。
            if nearest_blocked['distance'] <= 900 and nearest_blocked.get('in_fov'):
                reads.append({'claim': '他正在看的方向被截断了，这一刻拿不到那边的情报',
                              'why': f"最近敌人 {nearest_blocked['distance']} 单位，"
                                     f"视线被{'墙' if nearest_blocked['geometry'] == 'blocked' else '烟'}截断",
                              'alternative': '挡住不等于安全，对手也可能从别的角度出来',
                              'confidence': 'medium'})
        elif visibility['enemies']:
            reads.append({'claim': '附近有敌人但都不在视野方向，信息要靠队友或声音补',
                          'why': f"最近 {visibility['enemies'][0]['distance']} 单位，朝向未覆盖",
                          'alternative': '也可能他刚转过去，采样间隔里错过',
                          'confidence': 'low'})

    if smokes_near:
        reads.append({'claim': '身边有烟，进点与架枪的时间窗要按烟算',
                      'why': f'身边生效烟体 {len(smokes_near)} 处',
                      'alternative': '烟的位置不一定挡住他本人这条视线',
                      'confidence': 'medium'})

    # --- what this cannot answer -------------------------------------------
    unknowns.append('他当时实际看到了什么（只有几何可见性，没有画面）')
    unknowns.append('队内语音与指挥内容')
    unknowns.append('他原本想做什么（只记录到了动作的结果）')

    situation = _situation(name, alive, seconds, len(mates) + (1 if alive else 0),
                           len(enemies), near_d, near_pid, names, blind_left, smokes, plant)

    # None = 这一刻没有可回答的内容（本来就没事发生），False = 应该有但拿不到。
    utility_relevant = bool(smokes_near) or blind_left is not None
    if not utility_relevant and me['alive'] and me['pos'][0] is not None:
        # 地图另一头的烟与他这一刻无关，只有附近 1200 单位内才算"该有答案"。
        utility_relevant = any(
            s.get('position') and None not in s['position']
            and _dist(me['pos'], tuple(s['position'])) < 1200
            for s in _active(effects, 'smokegrenade', tick))
    any_contact = bool(_recent(kills, number, tick, window=15 * HZ))
    checklist = {
        'sampled': True,
        'position': me['pos'][0] is not None,
        'hp_weapon': alive,
        'teammates': True if not alive else (near_d is not None or not mates),
        'enemy_presence': enemy_d is not None,
        'utility': True if utility_relevant else None,
        'recent_contact': True,          # 有没有交火都写进了事实，缺席同样算回答
        'objective': True,               # "此时尚未下包"同样是可核对的事实
        'vision': True if visibility else None,
        'aim': bool(aim and aim.get('facing')),
        'economy': bool(side_eco.get('label')),
        'tactics': bool(tactics_round and tactics_round.get('primary')),
    }
    # --- 复合判断：两个事实连起来才说明问题 -------------------------------
    if alive and mate_down and near_d is not None and near_d >= ISOLATED:
        reads.append({'claim': '队友刚倒下，而他离其他人很远，这条线短时间内只剩他在看',
                      'why': f'最近 10 秒内有队友阵亡，最近队友仍在 {round(near_d)} 单位外',
                      'alternative': '也可能队伍已经决定放弃这一侧，只是他没来得及退',
                      'confidence': 'high'})
    if alive and mate_down and enemy_d is not None and enemy_d <= THREAT_RANGE:
        reads.append({'claim': '刚少一个人，最近的敌人已经压到近处，人数差可能马上被利用',
                      'why': f'队友阵亡与敌人 {round(enemy_d)} 单位的距离同时成立',
                      'alternative': '对面也可能只是路过，不一定会马上打进来',
                      'confidence': 'high'})
    if alive and we_killed and len(mates) + 1 > len(enemies):
        reads.append({'claim': '刚拿到人头，人数占优，这一下的选择比平时多',
                      'why': f'最近 10 秒内有己方击杀，当前 {len(mates) + 1} 对 {len(enemies)}',
                      'alternative': '优势也可能让人放松，站位是否收好要看后续几秒',
                      'confidence': 'medium'})
    if alive and blind_left is not None and enemy_d is not None and enemy_d <= 600:
        reads.append({'claim': '画面还白着，近处已经有人，他要同时处理恢复视线和防近点',
                      'why': f'受闪还剩 {blind_left} 秒，最近敌人 {round(enemy_d)} 单位',
                      'alternative': '闪光也可能同样影响了对面，双方都在盲区里',
                      'confidence': 'medium'})
    if alive and plant and me['side'] == 'CT':
        reads.append({'claim': '包已经下了，防守方现在要按回防时间窗决定抢还是等',
                      'why': f'C4 已在第 {(plant["tick"] - live) / HZ:.0f} 秒安放',
                      'alternative': '也可能队伍已经放弃这一分，改为保存装备',
                      'confidence': 'medium'})

    context = {'recent_contact': bool(recent), 'low_hp': alive and isinstance(me.get('hp'), int)
               and me['hp'] < 40}
    for read in reads:
        read['impact'] = impact_of(read, context)
    reads.sort(key=lambda item: (-item['impact'], item['claim']))
    focus, other = reads[:3], reads[3:]
    return {'moment': {'round': number, 'tick': tick, 'player': pid, 'name': name},
            'situation': situation, 'knowns': knowns,
            'focus': focus, 'other': other, 'reads': reads,
            'story': compose(situation, focus),
            'question': focus_question(focus, tick),
            'unknowns': unknowns, 'checklist': checklist}


# --- impact and human framing -----------------------------------------------

# Weight by "how much would this change the decision", not by how easy it is.
IMPACT = {
    '受闪': 40,
    '孤立': 35,
    '人数处于劣势': 30,
    '视野里有敌人': 35,
    '拿不到': 32,
    '被墙挡住': 30,
    '血量': 28,
    '没有可用的存活队友': 20,
    '配合': 15,
    '有支援': 12,
    '身边有烟': 10,
    '正看着的方向没有威胁': 38,
    '这一刻是孤立的': 36,
    # 权重来自无偏采样的预测力实测（9702 个时刻，基线 3.99% 五秒内阵亡）：
    #   刚少一人+敌人近 7.26x -> 55；队友刚倒下+孤立 2.25x -> 48
    #   刚拿到人头+人数占优 1.79x -> 32；包已下+CT 1.27x -> 20（偏弱）
    #   受闪类未能在本机录像上验证（该 demo 不记录 player_blind），沿用 42
    '队友刚倒下': 48,
    '刚少一个人': 55,
    '刚拿到人头': 32,
    '画面还白着': 42,
    '包已经下了': 20,
    '准星架的方向是对的': 26,
    '正在快速转身': 14,
}

QUESTIONS = (
    ('受闪', ('这一刻他还能给队友什么信息，还是只剩自保？',
              '画面白着的时候，他这一步该不该动？')),
    ('孤立', ('孤立是他自己的选择，还是队伍把他留在了那里？',
              '一个人守这条线，他能撑到队友回防吗？')),
    ('人数处于劣势', ('劣势下这一枪该不该接，换什么条件才值得接？',
                      '少一个人时，是抢回人数还是先换空间？')),
    ('视野里有敌人', ('他看到之后的第一反应，是打还是先要位置？',
                      '这个距离开火，收益和暴露哪个更大？')),
    ('正在看的方向', ('看不见那条线的时候，他要等多久才换位置？',
                      '这条线断了，谁能替他把信息补上？')),
    ('血量', ('这个血量下，他还有什么理由主动开火？',
              '残血时换个位置，比留在这里更划算吗？')),
    ('身边有烟', ('烟是帮他的，还是把他也一起挡住了？',
                  '烟起之后，他应该往前还是要位置？')),
    ('正看着的方向没有威胁', ('只看错方向，是信息没传到，还是他自己判断偏了？',
                              '这一点本该由谁提醒他？')),
    ('准星架的方向是对的', ('架对了方向之后，剩下的问题是什么？',
                            '这条线被挡住这件事，他知道吗？')),
    ('正在转身', ('他转身要处理的，是已经确认的信息还是猜测？',)),
    ('过渡姿态', ('这个中间姿态，是他在等消息，还是还没决定去哪？',)),
    ('队友刚倒下', ('队友倒下之后这几秒，谁该替他看那条线？',
                    '这个空档是队伍安排出来的，还是没人反应过来？')),
    ('刚少一个人', ('人数刚变，是该立刻抢回来，还是先稳住位置？',)),
    ('画面还白着', ('白屏这几秒，他该退还是该喊队友接手？',)),
    ('包已经下了', ('回防时间窗还剩多少，够不够打完这一轮？',)),
)


def impact_of(read, context):
    """0-100: how much this observation would change what the player should do."""
    claim = read.get('claim') or ''
    score = 0
    for key, weight in IMPACT.items():
        if key in claim:
            score = max(score, weight)
    if context.get('recent_contact'):
        score += 8
    if context.get('low_hp'):
        score += 10
    score += {'high': 10, 'medium': 5, 'low': 0}.get(read.get('confidence') or '', 0)
    return min(100, score)


def _frames_before(frames, tick, back=32):
    """The sampled frame closest to `back` ticks before `tick`."""
    target = tick - back
    best = None
    for frame in frames or ():
        if frame[0] <= target:
            best = frame
        else:
            break
    return best


def _yaw_delta(a, b):
    if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
        return None
    return abs((a - b + 180) % 360 - 180)


def aim_context(frames, tick, pid, me, visibility):
    """Where the crosshair points, and how that lines up with the nearest threat."""
    if not me or not me['alive']:
        return None
    yaw = me.get('yaw')
    if not isinstance(yaw, (int, float)):
        return None
    previous = _rows(_frames_before(frames, tick))
    prev_me = previous.get(pid)
    turn = None
    if prev_me and isinstance(prev_me.get('yaw'), (int, float)):
        delta = _yaw_delta(yaw, prev_me['yaw'])
        if delta is not None:
            turn = round(delta / 0.5, 1)        # 0.5 秒窗口里的平均转速

    out = {'yaw': round(yaw, 1), 'pitch': round(me.get('pitch') or 0.0, 1),
           'turn_deg_s': turn, 'nearest_angle': None, 'nearest_distance': None,
           'facing': None, 'line_clear': None}
    if not visibility or not visibility.get('enemies'):
        return out
    nearest = visibility['enemies'][0]
    out['nearest_angle'] = nearest.get('angle')
    out['nearest_distance'] = nearest.get('distance')
    out['line_clear'] = nearest.get('geometry') == 'clear' and not nearest.get('smoke_on_line')
    angle = nearest.get('angle')
    if angle is None:
        out['facing'] = 'unknown'
    elif angle <= 25:
        out['facing'] = 'toward'
    elif angle <= 90:
        out['facing'] = 'angled'
    else:
        out['facing'] = 'away'
    return out


def focus_question(focus, tick=0):
    if not focus:
        return '这一刻他还有别的选择吗？'
    claim = focus[0].get('claim') or ''
    for key, variants in QUESTIONS:
        if key in claim:
            # 同一个问题不要每秒都重复；按 tick 稳定轮换，结果仍然确定。
            return variants[int(tick or 0) % len(variants)]
    return '如果只能改一件事，他会改哪里？'


# 不同处境用不同的起句，读起来才不像同一段模板。
OPENERS = (
    ('受闪', '他现在什么都看不清——'),
    ('孤立', '先看队友在哪：'),
    ('人数处于劣势', '先把人数摆出来：'),
    ('视野里有敌人', '画面里有人了：'),
    ('正在看的方向', '视线的问题在于：'),
    ('队友刚倒下', '先说队友：'),
    ('刚少一个人', '局势刚变：'),
    ('刚拿到人头', '节奏在你们这边：'),
    ('画面还白着', '他现在是半盲的：'),
    ('包已经下了', '进入残局阶段了：'),
    ('正看着的方向没有威胁', '先说朝向：'),
    ('准星架的方向是对的', '朝向这一步是对的：'),
    ('正在快速转身', '他正在转身：'),
    ('血量', '血量决定了他还能做什么：'),
    ('身边有烟', '烟把这一下变成了另一种局面：'),
)


def _opener(top):
    claim = top.get('claim') or ''
    for key, opener in OPENERS:
        if key in claim:
            return opener
    return '先看他手上的信息：'


def compose(situation, focus):
    """Two or three sentences, the way a person would explain the moment."""
    if not focus:
        return situation
    top = focus[0]
    parts = [situation.rstrip('。') + '。']
    lead = _opener(top) + top['claim'].rstrip('。')
    parts.append(lead + f"，依据是{top['why']}。")
    if top.get('alternative'):
        parts.append(f"换个角度看，{top['alternative']}。")
    if len(focus) > 1:
        second = focus[1]
        parts.append(f"同时，{second['claim']}。")
    return ''.join(parts)


def _situation(name, alive, seconds, mates, enemies, near_d, near_pid, names, blind, smokes, plant):
    """One sentence a human would actually say."""
    parts = [f"第 {seconds:g} 秒，{name}{'还活着' if alive else '已经阵亡'}"]
    if mates or enemies:
        parts.append(f"{mates} 对 {enemies}")
    if near_d is not None:
        who = (names or {}).get(near_pid, near_pid)
        if near_d <= NEAR_TEAMMATE:
            parts.append(f"{who} 就在 {round(near_d)} 单位外")
        elif near_d >= ISOLATED:
            parts.append(f"最近的队友 {who} 有一千多单位远")
        else:
            parts.append(f"最近队友 {who} 约 {round(near_d)} 单位")
    if blind:
        parts.append(f"本人受闪还剩 {blind} 秒")
    if smokes:
        parts.append(f"场上有 {len(smokes)} 处烟")
    if plant:
        parts.append("包已经下了")
    return "，".join(parts) + "。"


def explain_from_match(match, replay_round, tick, pid, names=None, tactics_round=None):
    """Convenience wrapper: pull effects/economy/round from a parsed match."""
    from .effects import round_effects

    number = replay_round.get('round')
    round_info = next((r for r in match.get('rounds', ()) if r.get('number') == number), {})
    names = names or {p['id']: p['name'] for p in match.get('players', ())}
    try:
        economy = round_economy(match, round_info)
    except Exception:
        economy = {}
    frames = replay_round.get('frames') or []
    visibility = None
    try:
        from .vision import enemies as vision_enemies
        rows = _rows(_frame_at(frames, tick))
        visibility = vision_enemies(match, number, tick, pid, rows)
    except Exception:                     # 缺网格或缺采样时退化为"无法核实"
        visibility = None
    return explain(frames, round_effects(match, number),
                   match.get('kills') or [], match.get('c4') or [], round_info,
                   tick, pid, names, economy=economy, tactics_round=tactics_round,
                   map_id=match.get('map'), visibility=visibility)
