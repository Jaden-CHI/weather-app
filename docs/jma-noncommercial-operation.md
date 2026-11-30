# Fishing Windy noncommercial JMA operation

Confirmed by the owner on 2026-11-30: free app, no advertising, in-app
purchases or subscriptions; monetization remains deferred.

- API service: `OPEN_METEO_NONCOMMERCIAL_ENABLED=true`.
- Leave `OPEN_METEO_API_KEY` empty and public evaluation disabled.
- Public builds use the backend, not device-level evaluation flags.
- JMA weather/wind: Open-Meteo `/v1/jma`; waves: KMA only; tides: KHOA.
- Shared Redis cache: 30 minutes; previous forecasts up to 6 hours with
  their original receipt time and an explicit stale status.
- Atomic shared rolling budgets: 120/minute, 1,500/hour, 8,000/day and
  240,000/31 days. A 30-second per-port reservation also coalesces concurrent
  refreshes. Redis failure or exhausted budget prevents new upstream calls.
- With 15 ports refreshed every 30 minutes, normal maximum demand is
  720 JMA requests/day, independent of the number of app users.
- Other applications sharing the egress IP may consume provider quotas;
  HTTP 429 remains a handled failure and does not substitute fake values.
- Attribution in the app: JMA / Open-Meteo, source link, CC BY 4.0 link,
  and notice of unit/time normalization and computed wind differences.

Reassess the provider terms before adding ads, paid features, commercial
promotion, or materially increasing traffic. Free access has no uptime SLA.

Sources checked 2026-11-30:
https://open-meteo.com/en/terms
https://open-meteo.com/en/pricing
