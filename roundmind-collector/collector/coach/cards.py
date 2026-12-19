"""A bounded death-card preview, independent of replay geometry and full-match reports."""
from __future__ import annotations

from collections import defaultdict
from heapq import nsmallest

from ..replay import TICK_RATE
from .common import COACH_DEFINITION_VERSION, find_trade, observed_incendiary_price, player_names, team_context
from .utility_coach import grenade_source, grenades_at_death


def _preview_trades(match: dict, deaths: list[dict], window: float) -> dict:
    """Only index rounds containing a selected card, retaining all potential traders."""
    wanted = {death['round'] for death in deaths}
    by_round = defaultdict(list)
    for kill in match.get('kills', ()):
        if kill['round'] in wanted and kill.get('enemy'):
            by_round[kill['round']].append(kill)
    for group in by_round.values():
        group.sort(key=lambda k: (k['tick'], k['id']))

    names = player_names(match)
    ticks = max(1, round(window * TICK_RATE))
    trades = {}
    for death in deaths:
        trade = find_trade(death, by_round[death['round']], ticks)
        if trade:
            key = death['round'], death['tick'], death.get('victim_id')
            trades[key] = {
                'trader_name': names.get(trade['actor_id'], trade['actor_id']),
                'delay_seconds': round((trade['tick'] - death['tick']) / TICK_RATE, 2),
            }
    return trades


def coach_cards(match: dict, digest: str, *, player: str | None, team: str | None,
                side: str | None, trade_window: float, duels: dict | None = None,
                utility: dict | None = None) -> dict:
    """Return the same cards for the preview endpoint and a precomputed full report."""
    identities = team_context(match)[2] if team else {}
    opening_ids = {r['number']: r.get('opening_kill') for r in match.get('rounds', ())}
    rows = [
        kill for kill in match.get('kills', ())
        if kill.get('enemy') and kill['round'] in opening_ids
        and (player is None or player == kill.get('victim_id'))
        and (side is None or kill.get('victim_side') == side)
        and (team is None or identities.get(kill['round'], {}).get(kill.get('victim_side')) == team)
    ]
    cards = []
    response = {
        'mode': 'local_rules',
        'definition_version': COACH_DEFINITION_VERSION,
        'match_id': digest,
        'map': match.get('map'),
        'sample_n': len(rows),
        'filters': {'side': side, 'team': team, 'player': player, 'trade_window': trade_window},
        'cards': cards,
    }
    if not rows:
        return response

    selected = nsmallest(5, rows, key=lambda k: (opening_ids[k['round']] != k['id'], k['tick'], k['id']))
    if duels is None:
        trades = _preview_trades(match, selected, trade_window)
    else:
        trades = {(tr['round'], tr['death_tick'], tr['victim_id']): tr
                  for tr in duels['trades']['trades_ledger']}
    if utility is None:
        source = grenade_source(match)
        inventory = grenades_at_death(match, selected, source, observed_incendiary_price(match))
    else:
        ledger = utility['unused_utility_deaths']
        source = ledger['source']
        inventory = {ev['kill_id']: ev['grenade_items'] for ev in ledger['events']}

    for kill in selected:
        tr = trades.get((kill['round'], kill['tick'], kill.get('victim_id')))
        grenades = inventory.get(kill['id'], ())
        sampled = source if source != 'demo_record' or kill.get('victim_inventory') is not None else 'missing'
        if tr:
            note = f'阵亡后 {tr["delay_seconds"]:.2f}s，{tr["trader_name"]} 完成补枪'
        else:
            note = f'{trade_window}s 窗口内未记录到队友补枪，复看交火前与最近队友的站位间距'
        if len(grenades) >= 2:
            basis = '根据购买与投掷记录估算' if sampled != 'demo_record' else '背包记录显示'
            value = sum(g['price'] for g in grenades)
            drill = f'{basis}，阵亡时可能有 {len(grenades)} 颗道具（约 ${value}），核对接战前是否有投掷窗口'
        else:
            drill = '复看交火前的移动、掩体和预瞄线，记录一个下场可尝试的调整'
        cards.append({
            'evidence': {**kill, 'kind': 'kills'},
            'opening': kill['id'] == opening_ids[kill['round']],
            'traded': tr is not None,
            'unused_grenades': [g['name_zh'] for g in grenades],
            'unused_grenades_source': sampled,
            'suggestion': f'{note}。{drill}。',
            'unknowns': '录像无法确认队内语音和选手意图，也无法确定换一种做法会有什么结果。',
        })
    return response
