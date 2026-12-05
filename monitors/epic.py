"""Regional free-to-claim promotions. Unknown/invalid expiry is not invented."""
from datetime import datetime, timezone, timedelta
from core.telegram import Event, esc, safe_url
from core.http import FetchError

URL = 'https://store-site-backend-static-ipv4.ak.epicgames.com/freeGamesPromotions'
STORE = 'https://store.epicgames.com/en-US/free-games'
IST = timezone(timedelta(hours=5, minutes=30))


def timestamp(value):
    try:
        dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp()
    except (AttributeError, ValueError, TypeError):
        return None


def expiry(value):
    if value is None:
        return 'Not provided by store'
    return datetime.fromtimestamp(value, IST).strftime('%a, %d %b %Y · %I:%M %p IST')


def parse(data, now):
    try:
        elements = data['data']['Catalog']['searchStore']['elements']
    except (KeyError, TypeError):
        raise FetchError('Epic response schema changed') from None
    if not isinstance(elements, list):
        raise FetchError('Epic catalogue invalid')
    result = {}
    for game in elements:
        if not isinstance(game, dict):
            raise FetchError('Epic catalogue entry invalid')
        title, ident = game.get('title'), game.get('id')
        if not title or not ident:
            continue
        promos = game.get('promotions') or {}
        price = (game.get('price') or {}).get('totalPrice') or {}
        original = price.get('originalPrice')
        formatted = (price.get('fmtPrice') or {}).get('originalPrice')
        # Exclude already-free base games; upcoming price may not yet be zero.
        if not isinstance(original, (int, float)) or original <= 0:
            continue
        mappings = game.get('offerMappings') or []
        slug = game.get('productSlug') or (mappings[0].get('pageSlug') if mappings else None)
        link = safe_url(f'https://store.epicgames.com/en-US/p/{slug}') if slug else STORE
        images = game.get('keyImages') or []
        photo = next((safe_url(i.get('url')) for i in images if i.get('type') in ('OfferImageWide', 'DieselStoreFrontWide') and safe_url(i.get('url'))), None)
        for group in (promos.get('promotionalOffers') or []) + (promos.get('upcomingPromotionalOffers') or []):
            for offer in group.get('promotionalOffers') or []:
                start, end = timestamp(offer.get('startDate')), timestamp(offer.get('endDate'))
                discount = (offer.get('discountSetting') or {}).get('discountPercentage')
                if start is None or end is not None and (end <= now or end <= start):
                    continue
                active = start <= now and price.get('discountPrice') == 0
                upcoming = now < start <= now + 7*86400 and discount == 0
                if not active and not upcoming:
                    continue
                key = f'{ident}:{int(start)}'
                result[key] = dict(key=key, title=title, start=start, end=end, active=active,
                                   price=formatted, url=link or STORE, photo=photo)
    return list(result.values())


def check(http, old, now, *, reminders=True, upcoming=False):
    games = parse(http.get(URL, params={'country':'IN','locale':'en-IN','allowCountries':'IN'}).json(), now)
    active = [g for g in games if g['active']]
    old_active = set(old.get('active', []))
    legacy = set(old.get('legacy_titles', []))
    events = []
    for g in games:
        title = esc(g['title'], 180)
        value = f"\nOriginal price: <s>{esc(g['price'], 80)}</s>" if g['price'] else ''
        if g['active'] and g['key'] not in old_active and g['title'] not in legacy:
            events.append(Event('new:'+g['key'], f'🎮 <b>EPIC GAMES · FREE TO CLAIM</b>\n\n<b>{title}</b>{value}\nPrice: <b>FREE</b>\nClaim by: {expiry(g["end"])}\n\nOpen the store to verify and claim.', g['url'], 'Claim on Epic Games', g['photo']))
        if reminders and g['active'] and g['end'] and 0 < g['end']-now <= 24*3600:
            events.append(Event('expiry:'+g['key'], f'⏳ <b>EPIC GAMES · LAST CHANCE</b>\n\n<b>{title}</b>\nEnds: {expiry(g["end"])}\nIgnore if already claimed.', g['url'], 'Claim before expiry', g['photo']))
        if upcoming and not g['active']:
            events.append(Event('upcoming:'+g['key'], f'📅 <b>EPIC GAMES · UPCOMING</b>\n\n<b>{title}</b>\nExpected start: {expiry(g["start"])}\nAvailability subject to store changes.', g['url'], 'Open Epic Games', g['photo']))
    # Faster checks near expiry and throughout December's frequent giveaway period.
    month = datetime.fromtimestamp(now, IST).month
    interval = 3600 if month == 12 or any(g['end'] and g['end']-now <= 8*3600 for g in active) else 6*3600
    return events, {'active': sorted(g['key'] for g in active), 'interval': interval}
