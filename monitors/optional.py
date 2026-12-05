"""Opt-in monitors: uptime, RSS/Atom, structured product prices, events, usage.
Configuration is supplied by the owner. No fabricated third-party credentials or feeds.
"""
import json
import math
from datetime import datetime, timezone, timedelta
from html.parser import HTMLParser
from xml.etree import ElementTree as ET
from urllib.parse import urljoin
from core.http import FetchError
from core.telegram import Event, esc, safe_url
from core.storage import private_key

IST = timezone(timedelta(hours=5, minutes=30))


def url_of(config):
    url = safe_url(config.get('url'))
    if not url:
        raise ValueError('Monitor requires an HTTPS URL')
    return url


def title_of(config):
    return esc(config.get('name') or 'Configured monitor', 120)


def uptime(http, old, now, config, secret):
    url = url_of(config)
    try:
        http.get(url, limit=2_000_000, attempts=2)
        healthy = True
    except FetchError:
        healthy = False
    failures = 0 if healthy else old.get('failures',0)+1
    down = old.get('down',False)
    events = []
    if not down and failures >= 2:
        events.append(Event(f'down:{old.get("transition",0)}', f'🔴 <b>UPTIME · SERVICE UNREACHABLE</b>\n\n{title_of(config)}\nTwo consecutive scheduled checks failed.', url, 'Open service'))
        down = True
    elif down and healthy:
        events.append(Event(f'up:{old.get("transition",0)}', f'🟢 <b>UPTIME · SERVICE RECOVERED</b>\n\n{title_of(config)}\nThe latest HTTP check succeeded.', url, 'Open service'))
        down = False
    return events, {'down':down,'failures':failures,'transition':int(now) if events else old.get('transition',0),'interval':3600}


def _tag(node):
    return node.tag.split('}')[-1]


def _text(node, name):
    for child in node:
        if _tag(child) == name:
            return ''.join(child.itertext()).strip()
    return ''


def feed(http, old, now, config, secret):
    url = url_of(config)
    raw = http.get(url, limit=1_000_000).content
    # Reject DTD/entity declarations before parsing external XML.
    if b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper():
        raise FetchError('Feed contains unsupported XML declarations')
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        raise FetchError('Invalid RSS/Atom feed') from None
    if _tag(root).lower() not in ('rss','feed','rdf'):
        raise FetchError('Unknown feed format')
    items = []
    for node in root.iter():
        if _tag(node) not in ('item','entry'):
            continue
        title = _text(node,'title')
        link = _text(node,'link')
        if not link:
            link = next((n.get('href','') for n in node if _tag(n)=='link' and n.get('rel','alternate')=='alternate'), '')
        ident = _text(node,'guid') or _text(node,'id') or link or title
        if title and ident:
            items.append((private_key(secret,ident),title,safe_url(urljoin(url,link)) if link else url))
    items = items[:30]
    seen = set(old.get('seen',[]))
    keywords = [str(x).lower() for x in config.get('keywords',[])]
    events = []
    if old.get('initialized'):
        for ident,title,link in reversed(items):
            if ident not in seen and (not keywords or any(k in title.lower() for k in keywords)):
                events.append(Event(ident,f'📰 <b>{title_of(config)} · NEW UPDATE</b>\n\n{esc(title,300)}',link,'Read update'))
    keys = list(dict.fromkeys([x[0] for x in items]+old.get('seen',[])))[:150]
    return events, {'initialized':True,'seen':keys,'interval':6*3600}


class JsonLdParser(HTMLParser):
    def __init__(self):
        super().__init__(); self.active=False; self.parts=[]; self.documents=[]
    def handle_starttag(self,tag,attrs):
        if tag=='script' and dict(attrs).get('type','').lower()=='application/ld+json':
            self.active=True; self.parts=[]
    def handle_data(self,data):
        if self.active:
            self.parts.append(data)
    def handle_endtag(self,tag):
        if tag=='script' and self.active:
            self.active=False
            try:
                self.documents.append(json.loads(''.join(self.parts)))
            except ValueError:
                pass


def _walk(value,depth=0):
    if depth>25:
        return
    if isinstance(value,dict):
        yield value
        for v in value.values():
            yield from _walk(v,depth+1)
    elif isinstance(value,list):
        for v in value:
            yield from _walk(v,depth+1)


def price(http, old, now, config, secret):
    url = url_of(config)
    target = float(config['target'])
    currency = str(config.get('currency','INR')).upper()
    if not math.isfinite(target) or target<=0 or len(currency)!=3:
        raise ValueError('Invalid price target')
    parser = JsonLdParser(); parser.feed(http.get(url,limit=2_000_000).text)
    offers = []
    for doc in parser.documents:
        for obj in _walk(doc):
            typ = obj.get('@type',[])
            if 'Offer' not in ([typ] if isinstance(typ,str) else typ or []):
                continue
            if str(obj.get('priceCurrency','')).upper()!=currency or str(obj.get('availability','')).endswith('OutOfStock'):
                continue
            try:
                amount = float(obj['price'])
                if math.isfinite(amount) and amount>=0:
                    offers.append(amount)
            except (KeyError,ValueError,TypeError):
                pass
    if not offers:
        raise FetchError('No matching structured product price')
    if len(set(offers))>1:
        raise FetchError('Multiple product prices; use a single-variant page')
    amount = offers[0]
    below = amount<=target
    events = []
    if below and not old.get('below',False):
        events.append(Event(f'price:{old.get("transition",0)}',f'🏷️ <b>PRICE TRACKER · TARGET REACHED</b>\n\n{title_of(config)}\nCurrent: <b>{currency} {amount:,.2f}</b>\nTarget: {currency} {target:,.2f}\nVerify availability and final price at checkout.',url,'View product'))
    return events, {'below':below,'transition':int(now) if below!=old.get('below',False) else old.get('transition',0),'interval':6*3600}


def event_feed(http, old, now, config, secret):
    url=url_of(config)
    data=http.get(url,limit=500_000).json()
    if not isinstance(data,list) or len(data)>500:
        raise FetchError('Expected a JSON array of upcoming events')
    lead=float(config.get('lead_minutes',90))*60
    if not 3600<=lead<=7*86400:
        raise ValueError('Event lead time must be 60 minutes to seven days')
    events=[]
    for item in data:
        try:
            dt=datetime.fromisoformat(item['starts_at'].replace('Z','+00:00'))
            if dt.tzinfo is None:
                raise ValueError
            start=dt.timestamp(); ident=str(item['id']); name=item['title']
        except (KeyError,TypeError,ValueError,AttributeError):
            raise FetchError('Invalid event entry') from None
        if 0<start-now<=lead:
            key=private_key(secret,f'{ident}:{start}')
            events.append(Event(key,f'📅 <b>{title_of(config)} · UPCOMING</b>\n\n{esc(name,250)}\n{dt.astimezone(IST):%a, %d %b · %I:%M %p IST}',safe_url(item.get('url')) or url,'View event'))
    return events, {'interval':3600}


def usage(http,old,now,config,secret):
    url=url_of(config)
    # An owner-supplied endpoint must return current usage and total allowance.
    data=http.get(url,limit=100_000).json()
    used=float(data['used']); limit=float(data['limit']); threshold=float(config.get('threshold_percent',80))
    if not all(math.isfinite(x) for x in (used,limit,threshold)) or used<0 or limit<=0 or not 0<threshold<=100:
        raise FetchError('Invalid hosting usage data')
    percent=used/limit*100; above=percent>=threshold
    events=[]
    if above and not old.get('above',False):
        events.append(Event(f'usage:{old.get("transition",0)}',f'⚠️ <b>HOSTING · USAGE WARNING</b>\n\n{title_of(config)}\nUsed: {used:,.1f} / {limit:,.1f}\nUsage: <b>{percent:.1f}%</b>',safe_url(config.get('dashboard_url')),'Open dashboard'))
    return events, {'above':above,'transition':int(now) if above!=old.get('above',False) else old.get('transition',0),'interval':6*3600}
