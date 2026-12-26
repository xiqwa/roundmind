"""Per-round economy state, read from recorded equipment value and purchases.

Why this exists: the same tactic means different things in an eco round and a full
buy. "默认展开, 82 秒才进点" reads as patient map control on a full buy and as the
only option on an eco. Without the economy attached, a reader has to guess which
one they are looking at, and the tactic labels get over-interpreted.

Everything here comes from the recording: `economy[round][steamid].equipment`
(``current_equip_value`` at freeze end), ``balance``, and the ``item_purchase``
event costs. Nothing is inferred about intent; a team that saves with money in the
bank shows up as having money and low equipment, and the note says exactly that.
"""
from __future__ import annotations

# Average equipment value per player at freeze end. These are RoundMind's own
# cut-offs, chosen so that a normal rifle+armour buy lands in 满装 and a pistol or
# armour-only round lands in 经济局. They are not Valve definitions.
FULL_BUY = 4000
FORCE_BUY = 2000

KIND_LABELS = {
    'pistol': '手枪局',
    'eco': '经济局',
    'force': '强起',
    'full': '满装',
    'unknown': '经济未知',
}

SIDES = ('T', 'CT')


def _mean(values):
    values = [value for value in values if value is not None]
    return sum(values) / len(values) if values else None


def _side_players(rnd):
    """steamid -> side for this round, grouped by side."""
    grouped = {side: [] for side in SIDES}
    for pid, side in (rnd.get('players') or {}).items():
        if side in grouped:
            grouped[side].append(pid)
    return grouped


def _spend(purchases, number, side):
    """Money actually spent this round by one side (sold items excluded)."""
    total = 0
    seen = False
    for event in purchases or ():
        if event.get('round') != number or event.get('side') != side:
            continue
        cost = event.get('cost')
        if not isinstance(cost, (int, float)):
            continue
        seen = True
        if event.get('was_sold') is True:
            total -= cost
        else:
            total += cost
    return total if seen else None


def _is_pistol(number):
    """First round of each half. CS2 competitive halves are 12 rounds (MR12)."""
    return isinstance(number, int) and number >= 1 and (number - 1) % 12 == 0


def _kind(average, number):
    if _is_pistol(number):
        return 'pistol'
    if average is None:
        return 'unknown'
    if average >= FULL_BUY:
        return 'full'
    if average >= FORCE_BUY:
        return 'force'
    return 'eco'


def classify_tier(round_number, equipment_average):
    """Canonical M1/M2/M3 tier name, derived from the same cut-offs as this module.

    `round_economy` keeps its existing `kind` values for the UI; this helper maps
    them to the analysis taxonomy (`full` → `full_buy`).  One threshold set only.
    """
    kind = _kind(equipment_average, round_number)
    return {'full': 'full_buy'}.get(kind, kind)


def round_economy(match, rnd):
    """Economy state for one round, both sides, plus one plain-language note."""
    number = rnd.get('number')
    table = (match.get('economy') or {}).get(str(number)) or {}
    purchases = match.get('purchases') or []
    grouped = _side_players(rnd)
    out = {}
    for side in SIDES:
        members = grouped.get(side) or []
        if not members:
            continue
        equipment = [((table.get(pid) or {}).get('equipment')) for pid in members]
        balance = [((table.get(pid) or {}).get('balance')) for pid in members]
        known = [value for value in equipment if value is not None]
        average = _mean(equipment)
        kind = _kind(average, number)
        out[side] = {
            'kind': kind,
            'label': KIND_LABELS[kind],
            # Keep the raw numbers: a reader can check the cut-off themselves.
            'equipment_average': round(average) if average is not None else None,
            'equipment_total': round(sum(known)) if known else None,
            'balance_average': round(_mean(balance)) if _mean(balance) is not None else None,
            'spend': round(_spend(purchases, number, side)) if _spend(purchases, number, side) is not None else None,
            'players': len(members),
            'sampled': len(known),
        }
    out['note'] = _note(out, number)
    return out


def _note(economy, number):
    """One sentence a reader can act on, or None when the data is missing."""
    t_side, ct_side = economy.get('T'), economy.get('CT')
    if not t_side or not ct_side:
        return None
    t_avg, ct_avg = t_side['equipment_average'], ct_side['equipment_average']
    if t_avg is None or ct_avg is None:
        return None
    parts = [f"T {t_side['label']}（每人装备约 ${t_avg}）",
             f"CT {ct_side['label']}（每人装备约 ${ct_avg}）"]
    gap = t_avg - ct_avg
    if abs(gap) >= 1500:
        better = 'T' if gap > 0 else 'CT'
        parts.append(f"{better} 方装备领先约 ${abs(gap)}")
    # Money in the bank with little equipment is a save, not a mistake.
    for side, data in (('T', t_side), ('CT', ct_side)):
        balance = data.get('balance_average')
        if (data['kind'] == 'eco' and balance is not None and balance >= 2500
                and (data.get('spend') or 0) < 1000):
            parts.append(f"{side} 方人均余额约 ${balance}、本回合几乎没有购买")
    return " · ".join(parts)
