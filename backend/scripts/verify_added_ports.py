"""Verify the four audited ports; print only public measurements, never secrets."""

import argparse
import asyncio
import json
from datetime import datetime

import httpx

from services.departure_marine import tide_day
from services.port_forecasts import KST, PORTS, provider_forecast


async def verify(base_url=None):
    failed = False
    async with httpx.AsyncClient(timeout=45) as client:
        for spot in [s for s in PORTS if s.get('on_demand_weather')]:
            try:
                if base_url:
                    prefix = f"{base_url.rstrip('/')}/api/v1/marine"
                    search = await client.get(f'{prefix}/forecast-spots', params={'q': spot['name']})
                    search.raise_for_status()
                    assert any(s['spot_id'] == spot['spot_id'] for s in search.json()['results'])
                    response = await client.get(f"{prefix}/spots/{spot['spot_id']}/departure-info")
                    response.raise_for_status()
                    detail = response.json()
                    assert detail['spot']['spot_id'] == spot['spot_id']
                    assert detail['spot']['lat'] == spot['lat'] and detail['spot']['lon'] == spot['lon']
                    weather = detail['providers']['kma']
                    hours = [r['kma'] for r in detail['hours'] if r.get('kma')]
                    tide = detail['marine']['tides']['days'][0]
                    home_response = await client.get(f"{prefix}/spots/{spot['spot_id']}/weather")
                    home_response.raise_for_status()
                    home = home_response.json()
                    assert home['spot_id'] == spot['spot_id']
                    assert home['forecast_status'] == 'available' and home['hourly_forecast']
                    assert home['tide_status'] == 'available' and home['tides']
                else:
                    now = datetime.now(KST)
                    weather, tide = await asyncio.gather(
                        provider_forecast('kma', spot, client, None, now),
                        tide_day(spot, client, None, now, now.date()),
                    )
                    hours = weather['hourly']
                ok = weather['status'] == 'available' and bool(hours) and tide['status'] == 'available' and bool(tide['events'])
                failed |= not ok
                print(json.dumps({
                    'spot_id': spot['spot_id'], 'name': spot['name'], 'ok': ok,
                    'kma_status': weather['status'], 'hour_count': len(hours),
                    'issued_at': weather.get('issued_at'), 'grid': weather.get('grid'),
                    'sample': hours[0] if hours else None,
                    'tide_status': tide['status'], 'tide_reason': tide.get('reason'),
                    'station': tide['station'], 'tide_events': tide['events'],
                    'home_verified': bool(base_url),
                }, ensure_ascii=False), flush=True)
            except Exception as error:
                failed = True
                print(json.dumps({'spot_id': spot['spot_id'], 'ok': False,
                                  'error_type': type(error).__name__}), flush=True)
    return 1 if failed else 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--base-url')
    raise SystemExit(asyncio.run(verify(parser.parse_args().base_url)))
