"""Optional additional PC game offers through the documented GamerPower API."""
from core.telegram import Event, esc, safe_url
from core.http import FetchError


def check(http, old, now):
    # Epic has a dedicated authoritative feed; don't duplicate it here.
    response = http.get('https://www.gamerpower.com/api/giveaways', params={'platform':'gog','type':'game'}, allowed=(201,))
    data = response.json()
    if response.status_code == 201 and isinstance(data,dict) and data.get('status') == 201:
        data = []
    if not isinstance(data,list):
        raise FetchError('Unexpected GamerPower response')
    active = []
    events = []
    seen = set(old.get('seen',[]))
    for item in data[:50]:
        if not isinstance(item,dict) or item.get('status','').lower()!='active' or item.get('type','').lower()!='game' or not item.get('id'):
            continue
        key = str(item['id']); active.append(key)
        url = safe_url(item.get('open_giveaway_url')) or safe_url(item.get('gamerpower_url'))
        source = safe_url(item.get('gamerpower_url')) or 'https://www.gamerpower.com/'
        if key not in seen and old.get('initialized'):
            worth = esc(item.get('worth','Not listed'),40)
            events.append(Event(key,f'🎮 <b>GOG · GIVEAWAY DISCOVERED</b>\n\n<b>{esc(item.get("title","Game"),180)}</b>\nListed value: {worth}\nVerify offer terms and availability on the store.\n\nSource: <a href="{esc(source,2000)}">GamerPower</a>',url,'View giveaway',safe_url(item.get('image'))))
    return events, {'initialized':True,'seen':list(dict.fromkeys(active+old.get('seen',[])))[:200],'interval':6*3600}
