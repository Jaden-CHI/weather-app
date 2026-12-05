import asyncio
from datetime import datetime
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from api.routers import port_forecasts as router
from services import port_weather as home
from services.departure_marine import TIDE_STATIONS, SourceFailure, parse_tides
from services.port_forecasts import KST, PORTS
from workers.weather_collector import wgs84_to_grid


NEW = {s['spot_id']: s for s in PORTS if s.get('on_demand_weather')}
NOW = datetime(2026, 12, 5, 11, 30, tzinfo=KST)


@pytest.mark.parametrize('query,expected', [
    ('척포항', 'FS_101'), ('마동항', 'FS_101'),
    ('신진항', 'FS_102'), ('안흥외항', 'FS_102'),
    ('달아항', 'FS_103'), ('보령 대천항', 'FS_104'), ('대천항', 'FS_104'),
])
def test_search_selects_the_audited_port(query, expected):
    result = asyncio.run(router.ports(query))
    assert [s['spot_id'] for s in result['results']] == [expected]


def test_coordinates_and_ids_are_consistent():
    assert set(NEW) == {'FS_101', 'FS_102', 'FS_103', 'FS_104'}
    assert len({s['spot_id'] for s in PORTS}) == len(PORTS)
    for spot in NEW.values():
        assert wgs84_to_grid(spot['lat'], spot['lon']) == (spot['grid_x'], spot['grid_y'])
        assert TIDE_STATIONS[spot['spot_id']] == (spot['khoa_obs_code'], spot['khoa_obs_name'])
        assert spot['coordinate_source_url'].startswith('https://')
    assert NEW['FS_102']['lat'] != next(s['lat'] for s in PORTS if s['spot_id'] == 'FS_006')


@pytest.mark.parametrize('spot_id', list(NEW))
def test_tide_station_identity_and_distance(spot_id):
    spot = NEW[spot_id]
    item = {'obsvtrNm': spot['khoa_obs_name'], 'lat': spot['lat'], 'lot': spot['lon'],
            'predcDt': '2026-12-05 12:26', 'predcTdlvVl': 87, 'extrSe': 2}
    payload = {'header': {'resultCode': '00'}, 'body': {'items': {'item': [item]}}}
    result = parse_tides(payload, TIDE_STATIONS[spot_id], spot, NOW.date())
    assert result['events'][0]['height_m'] == .87
    item['obsvtrNm'] = '다른 항구'
    with pytest.raises(SourceFailure):
        parse_tides(payload, TIDE_STATIONS[spot_id], spot, NOW.date())
    item['obsvtrNm'] = spot['khoa_obs_name']
    item['lat'] = 33.0
    with pytest.raises(SourceFailure):
        parse_tides(payload, TIDE_STATIONS[spot_id], spot, NOW.date())


def fixtures(monkeypatch, weather_status='available', tide_status='available'):
    weather = {'status': weather_status, 'issued_at': NOW.replace(hour=8).isoformat(),
               'fetched_at': NOW.isoformat(), 'grid': {'x': 86, 'y': 66},
               'hourly': [{'time': NOW.replace(minute=0).isoformat(),
                           'temperature': 14, 'wind_speed': 0, 'wave_height': None,
                           'rain_probability': 30}] if weather_status != 'unavailable' else []}
    tide = {'status': tide_status, 'fetched_at': NOW.isoformat(),
            'station': {'name': '통영', 'code': 'DT_0014', 'distance_km': 7.2},
            'events': [{'time': '2026-12-05T12:26:00+09:00', 'kind': 'low', 'height_m': .87}]
                      if tide_status != 'unavailable' else []}
    monkeypatch.setattr(home, 'provider_forecast', AsyncMock(return_value=weather))
    monkeypatch.setattr(home, 'tide_day', AsyncMock(return_value=tide))


def test_home_shares_provider_data_and_keeps_zero_distinct_from_missing(monkeypatch):
    fixtures(monkeypatch)
    data = asyncio.run(home.port_weather(NEW['FS_101'], object(), now=NOW))
    assert data['spot_id'] == 'FS_101'
    assert data['source'] == 'KMA+KHOA'
    assert data['current_weather']['wind_speed'] == 0
    assert data['current_weather']['wave_height'] is None
    assert data['tides'][0]['time'] == '12:26'
    assert data['tide_station']['relation'] == 'regional_reference'
    assert data['forecast_reference']['relation'] == 'port_grid'
    assert data['warning']['departure_blocked'] is None


@pytest.mark.parametrize('weather,tide,source', [
    ('unavailable', 'available', 'KHOA'), ('available', 'unavailable', 'KMA'),
    ('stale', 'available', 'KMA+KHOA'),
])
def test_partial_outages_remain_independent(monkeypatch, weather, tide, source):
    fixtures(monkeypatch, weather, tide)
    data = asyncio.run(home.port_weather(NEW['FS_101'], object(), now=NOW))
    assert data['source'] == source
    assert data['forecast_status'] == weather
    assert data['tide_status'] == tide


def test_total_outage_is_not_a_success_with_empty_data(monkeypatch):
    fixtures(monkeypatch, 'unavailable', 'unavailable')
    with pytest.raises(HTTPException) as caught:
        asyncio.run(home.port_weather(NEW['FS_101'], object(), now=NOW))
    assert caught.value.status_code == 503


@pytest.mark.parametrize('spot_id', list(NEW))
def test_home_route_does_not_wait_for_legacy_worker_cache(monkeypatch, spot_id):
    from api.routers import marine
    loader = AsyncMock(return_value={'spot_id': spot_id})
    monkeypatch.setattr(router, '_load', loader)
    result = asyncio.run(marine.get_spot_weather(spot_id, object()))
    assert result['spot_id'] == spot_id
    loader.assert_awaited_once_with(spot_id, home.port_weather)
