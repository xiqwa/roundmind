"""Tests for the per-round economy reading used by the tactic report."""
import pytest

from collector import economy


def make_match(economy_table, purchases=None, sides=None):
    sides = sides or {'t1': 'T', 't2': 'T', 'c1': 'CT', 'c2': 'CT'}
    return {
        'rounds': [{'number': 1, 'players': sides}, {'number': 2, 'players': sides},
                   {'number': 13, 'players': sides}],
        'economy': economy_table,
        'purchases': purchases or [],
    }


def equipment(rounds, value_prelude, sides=('t1', 't2', 'c1', 'c2')):
    """Build {round: {pid: {balance, equipment}}} from a value per side."""
    table = {}
    for number in rounds:
        row = {}
        for pid in sides:
            side = 'T' if pid.startswith('t') else 'CT'
            row[pid] = {'balance': 800, 'equipment': value_prelude[side]}
        table[str(number)] = row
    return table


def test_full_buy_and_eco_are_separated():
    match = make_match(equipment([1, 2], {'T': 5200, 'CT': 900}))
    rnd = match['rounds'][1]          # round 2: not a pistol round
    result = economy.round_economy(match, rnd)

    assert result['T']['kind'] == 'full'
    assert result['T']['label'] == '满装'
    assert result['CT']['kind'] == 'eco'
    assert result['T']['equipment_average'] == 5200


def test_force_buy_sits_between_the_two():
    match = make_match(equipment([1, 2], {'T': 2800, 'CT': 3100}))
    result = economy.round_economy(match, match['rounds'][1])
    assert result['T']['kind'] == 'force'
    assert result['CT']['kind'] == 'force'


def test_first_round_of_each_half_is_a_pistol_round():
    match = make_match(equipment([1, 2, 13], {'T': 1200, 'CT': 1200}))
    assert economy.round_economy(match, match['rounds'][0])['T']['kind'] == 'pistol'
    assert economy.round_economy(match, match['rounds'][2])['T']['kind'] == 'pistol'
    assert economy.round_economy(match, match['rounds'][1])['T']['kind'] == 'eco'


def test_note_reports_the_gap_without_judging():
    match = make_match(equipment([1, 2], {'T': 5200, 'CT': 900}))
    note = economy.round_economy(match, match['rounds'][1])['note']
    assert 'T 满装' in note and 'CT 经济局' in note
    assert '装备领先' in note
    for banned in ('应该', '失误', '故意', '意图'):
        assert banned not in note


def test_saving_with_money_in_the_bank_is_stated_as_fact():
    table = equipment([1, 2], {'T': 700, 'CT': 4800})
    for row in table['2'].values():
        row['balance'] = 4200
    match = make_match(table, purchases=[{'round': 2, 'side': 'T', 'cost': 200, 'was_sold': False}])
    note = economy.round_economy(match, match['rounds'][1])['note']
    assert '几乎没有购买' in note
    # The money is reported; whether it was a decision is not claimed.
    assert '银行' not in note


def test_spend_counts_purchases_and_subtracts_sales():
    purchases = [
        {'round': 2, 'side': 'T', 'cost': 2700, 'was_sold': False},
        {'round': 2, 'side': 'T', 'cost': 1000, 'was_sold': False},
        {'round': 2, 'side': 'T', 'cost': 300, 'was_sold': True},
        {'round': 2, 'side': 'CT', 'cost': 500, 'was_sold': False},
        {'round': 3, 'side': 'T', 'cost': 9999, 'was_sold': False},
    ]
    match = make_match(equipment([1, 2], {'T': 3000, 'CT': 3000}), purchases=purchases)
    result = economy.round_economy(match, match['rounds'][1])
    assert result['T']['spend'] == 3400
    assert result['CT']['spend'] == 500


def test_missing_economy_is_unknown_not_zero():
    match = make_match({})
    result = economy.round_economy(match, match['rounds'][1])
    assert result['T']['kind'] == 'unknown'
    assert result['T']['equipment_average'] is None
    assert result['note'] is None


def test_sides_without_players_are_omitted():
    match = make_match(equipment([1], {'T': 5000, 'CT': 5000}),
                       sides={'t1': 'T', 't2': 'T'})
    result = economy.round_economy(match, match['rounds'][0])
    assert 'T' in result
    assert 'CT' not in result
    assert result['note'] is None
