"""Home weather for audited ports, sharing the detail screen's provider caches."""

import asyncio
from datetime import datetime

from fastapi import HTTPException

from services.departure_marine import tide_day
from services.port_forecasts import KST, provider_forecast


async def port_weather(spot, client, cache=None, now=None):
    now = (now or datetime.now(KST)).astimezone(KST)
    forecast, tide = await asyncio.gather(
        provider_forecast('kma', spot, client, cache, now),
        tide_day(spot, client, cache, now, now.date()),
    )
    rows = [{**{k: v for k, v in row.items() if k != 'time'},
             'datetime': row['time']} for row in forecast['hourly'][:24]]
    hour = now.replace(minute=0, second=0, microsecond=0).isoformat()
    tides = [{
        'datetime': event['time'],
        'time': datetime.fromisoformat(event['time']).strftime('%H:%M'),
        'height': event['height_m'],
        'type': '만조' if event['kind'] == 'high' else '간조',
    } for event in tide['events']]
    station = tide['station']
    grid = forecast.get('grid') or {}
    sources = []
    if rows:
        sources.append('KMA')
    if tides:
        sources.append('KHOA')
    if not sources:
        raise HTTPException(503, '날씨와 물때 자료를 수신하지 못했습니다. 잠시 후 다시 조회해 주세요.')
    return {
        'spot_id': spot['spot_id'], 'spot_name': spot['name'],
        'region': spot['region'], 'sea_type': spot['sea_type'],
        'main_fish': spot.get('main_fish', []),
        'source': '+'.join(sources) or 'NONE',
        'last_updated': forecast.get('fetched_at') or tide.get('fetched_at'),
        'current_weather': next((r for r in rows if r['datetime'] == hour), {}),
        'hourly_forecast': rows, 'forecast_status': forecast['status'],
        'forecast_reference': {
            'provider': 'KMA', 'kind': 'forecast', 'relation': 'port_grid',
            'grid_x': grid.get('x'), 'grid_y': grid.get('y'),
            'issued_at': forecast.get('issued_at'),
            'collected_at': forecast.get('fetched_at'),
        },
        'tides': tides, 'tide_status': tide['status'],
        'tide_station': {**station, 'relation': 'regional_reference'} if station else None,
        'tide_fetched_at': tide.get('fetched_at'),
        'golden_time': '정보 없음', 'ai_recommendation': None,
        'warning': {'status': 'unverified', 'has_warning': None,
                    'departure_blocked': None,
                    'message': '기상특보와 출항 통제는 공식 안내를 확인하세요.'},
    }
