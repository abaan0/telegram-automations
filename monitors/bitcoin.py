"""Significant 24-hour moves, directional cooldowns and optional targets."""
import math
import os
from core.config import number, csv
from core.telegram import Event
from core.http import FetchError

URL = 'https://api.coingecko.com/api/v3/simple/price'
MARKET = 'https://www.coingecko.com/en/coins/bitcoin'


def spark(values):
    if len(values) < 2:
        return ''
    lo, hi = min(values), max(values)
    return ''.join('▁▂▃▄▅▆▇█'[round(7*(x-lo)/(hi-lo)) if hi != lo else 3] for x in values)


def calculate(old, now, usd, inr, change, threshold, cooldown, targets=()):
    previous = old.get('change')
    sent = dict(old.get('last_sent', {}))
    levels = dict(old.get('levels', {}))
    samples = [[t, v] for t, v in old.get('samples', []) if now-t < 86400]
    samples.append([now, usd])
    samples = samples[-24:]
    events = []
    direction = 'up' if change > 0 else 'down'
    level = int(abs(change) // threshold)
    crossed = previous is None or (previous < threshold <= change) or (previous > -threshold >= change)
    # Escalation when magnitude enters a new threshold band; rearm near neutral.
    if abs(change) < threshold*0.8:
        levels = {}
    if level and (crossed or level > levels.get(direction, 0)) and now - sent.get(direction, 0) >= cooldown:
        chart = spark([v for _, v in samples])
        text = (f'{"📈" if direction == "up" else "📉"} <b>BITCOIN · MARKET ALERT</b>\n\n'
                f'<b>${usd:,.2f}</b>\n₹{inr:,.0f}\n24h change: <b>{change:+.2f}%</b>')
        if chart:
            text += f'\nRecent sampled prices: {chart}'
        events.append(Event(f'move:{direction}:{int(sent.get(direction, 0))}:{level}', text, MARKET, 'View market'))
        sent[direction] = now
        levels[direction] = level
    old_usd = old.get('usd')
    if old_usd is not None:
        for target in targets:
            direction_target = 'above' if old_usd < target <= usd else 'below' if old_usd > target >= usd else None
            if direction_target:
                events.append(Event(f'target:{target}:{direction_target}:{int(old.get('samples', [[0]])[-1][0]) if old.get('samples') else 0}', f'🎯 <b>BITCOIN · PRICE TARGET</b>\n\nCrossed {direction_target} ${target:,.2f}\nCurrent price: ${usd:,.2f} (₹{inr:,.0f})', MARKET, 'View market'))
    return events, {'usd':usd, 'change':change, 'last_sent':sent, 'levels':levels, 'samples':samples, 'interval':3600}


def check(http, old, now):
    headers = {}
    if os.getenv('COINGECKO_API_KEY'):
        headers['x-cg-demo-api-key'] = os.environ['COINGECKO_API_KEY']
    response = http.get(URL, params={'ids':'bitcoin','vs_currencies':'usd,inr','include_24hr_change':'true','include_last_updated_at':'true'}, headers=headers).json()
    try:
        data = response['bitcoin']
        usd, inr, change = (float(data[k]) for k in ('usd','inr','usd_24h_change'))
        updated = float(data['last_updated_at'])
        if not all(math.isfinite(v) for v in (usd, inr, change, updated)) or min(usd, inr) <= 0 or not -300 <= now-updated <= 7200:
            raise ValueError
        targets = [float(x) for x in csv('BTC_USD_TARGETS')]
        if len(targets)>10 or any(not math.isfinite(x) or x<=0 for x in targets):
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise FetchError('Bitcoin price, targets or freshness invalid') from None
    return calculate(old, now, usd, inr, change, number('BTC_THRESHOLD', 3.0, 0.1, 100), number('BTC_COOLDOWN_HOURS',24,1,168)*3600, targets)
