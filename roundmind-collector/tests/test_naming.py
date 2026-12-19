"""Tests for display naming: weapons and the competitive map pool."""
import pytest
from fastapi.testclient import TestClient

from collector import analysis_web, maps_pool
from collector.weapon_names import label, labels_for


@pytest.mark.parametrize('raw,expected', [
    ('mp9', 'MP9'),
    ('mp9_vip', 'MP9'),           # recording-only suffix
    ('weapon_mp9', 'MP9'),
    ('weapon_mp9_vip', 'MP9'),
    ('usp_silencer', 'USP-S'),    # the suffix here is part of the gun
    ('m4a1_silencer', 'M4A1-S'),
    ('m4a1', 'M4A4'),
    ('deagle', 'Desert Eagle'),
    ('knife_m9_bayonet', 'Knife'),
    ('knife_t', 'Knife'),
    ('smokegrenade', 'Smoke Grenade'),
    ('inferno', 'Molotov'),
    ('', '未知武器'),
    (None, '未知武器'),
])
def test_weapon_labels(raw, expected):
    assert label(raw) == expected


def test_unknown_weapon_is_cleaned_not_invented():
    assert label('some_new_gun') == 'some new gun'
    assert label('weapon_some_new_gun_vip') == 'some new gun'


def test_labels_for_covers_every_input():
    labels = labels_for(['mp9', 'ak47', 'mp9_vip'])
    assert labels['mp9'] == 'MP9'
    assert labels['ak47'] == 'AK-47'
    assert labels['mp9_vip'] == 'MP9'


def test_pool_classification():
    assert maps_pool.pool_of('de_inferno') == 'active'
    assert maps_pool.pool_of('de_overpass') == 'reserve'
    assert maps_pool.pool_of('ar_baggage') is None
    assert maps_pool.in_pool('de_ancient')
    assert not maps_pool.in_pool('rush_001')


def test_pool_order_puts_active_duty_first():
    names = ['cs_office', 'de_nuke', 'de_dust2', 'ar_baggage', 'de_overpass']
    ordered = sorted(names, key=maps_pool.order)
    assert ordered[:2] == ['de_dust2', 'de_nuke']
    assert ordered[2] == 'de_overpass'
    assert ordered[-1] in {'cs_office', 'ar_baggage'}


def test_maps_endpoint_hides_non_competitive_maps():
    client = TestClient(analysis_web.app, base_url='http://localhost')

    payload = client.get('/api/maps').json()

    names = [row['map'] for row in payload['maps']]
    assert names, 'expected at least one competitive map in the asset bundle'
    assert all(maps_pool.in_pool(name) for name in names)
    assert 'ar_baggage' not in names
    assert 'rush_001' not in names
    assert all(row['pool'] in ('active', 'reserve') for row in payload['maps'])
    assert payload['pool_updated'] == maps_pool.POOL_UPDATED
    assert payload['summary']['hidden'] == len(payload['hidden_maps'])


def test_maps_endpoint_can_list_everything_on_request():
    client = TestClient(analysis_web.app, base_url='http://localhost')

    payload = client.get('/api/maps?all=1').json()

    names = [row['map'] for row in payload['maps']]
    # Everything is still described, but non-pool maps are labelled as such.
    assert len(names) >= len(client.get('/api/maps').json()['maps'])
    assert all(maps_pool.pool_of(name) is None for name in payload['hidden_maps']
               if name in names)
