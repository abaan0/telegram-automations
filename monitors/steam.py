"""Steam search-page parser. A 100% discount is not proof of permanent ownership."""
from html.parser import HTMLParser
from core.http import FetchError
from core.telegram import Event, esc, safe_url

URL = 'https://store.steampowered.com/search/'


class SearchParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.row = None
        self.rows = []
        self.field = None
        self.field_tag = None
        self.valid = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = (a.get('class') or '').split()
        if a.get('id') in ('search_resultsRows','search_result_container','search_results'):
            self.valid = True
        if tag == 'a' and 'search_result_row' in classes:
            self.valid = True
            self.row = {'id':(a.get('data-ds-appid') or '').split(',')[0], 'url':(a.get('href') or '').split('?')[0], 'title':'', 'original':''}
            self.field = None
        elif self.row is not None:
            if a.get('data-discount') == '100' and a.get('data-price-final') == '0':
                self.row['free'] = True
            if 'title' in classes:
                self.field, self.field_tag = 'title', tag
            elif 'discount_original_price' in classes:
                self.field, self.field_tag = 'original', tag

    def handle_endtag(self, tag):
        if self.row is not None and tag == 'a':
            self.rows.append(self.row)
            self.row, self.field = None, None
        elif self.field and tag == self.field_tag:
            self.field = None

    def handle_data(self, data):
        if self.row is not None and self.field:
            self.row[self.field] += data


def parse(html):
    parser = SearchParser()
    parser.feed(html)
    if not parser.valid:
        raise FetchError('Steam search page not recognized')
    return {g['id']:g for g in parser.rows if g.get('free') and g['id'].isdigit() and g['title'].strip() and safe_url(g['url'])}


def check(http, old, now):
    data = http.get(URL, params={'maxprice':'free','specials':'1','category1':'998','ndl':'1','cc':'in','l':'english'}, headers={'Accept-Language':'en-IN,en;q=0.9','User-Agent':'Mozilla/5.0 (compatible; TelegramAutomations/2.0)'})
    games = parse(data.text)
    previous = set(old.get('active', []))
    events = []
    if old.get('initialized'):
        for ident in sorted(set(games)-previous):
            game = games[ident]
            # Repeated offers can be alerted again using the previous snapshot timestamp.
            key = f'{ident}:{old.get("snapshot", 0)}'
            events.append(Event(key, f'🎮 <b>STEAM · 100% DISCOUNT</b>\n\n<b>{esc(game["title"].strip())}</b>\nOriginal price: {esc(game["original"].strip() or "Not provided")}\n\nVerify whether this is free to keep or a temporary trial.', game['url'], 'View Steam offer'))
    return events, {'initialized':True,'active':sorted(games),'snapshot':int(now),'interval':6*3600}
