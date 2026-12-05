"""GitHub release tracker; first run creates a baseline without historical spam."""
import os
import re
from core.telegram import Event, esc, safe_url
from core.http import FetchError


def check(http, old, now, repo, prereleases=False):
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repo):
        raise ValueError('Invalid GitHub repository name')
    headers = {'Accept':'application/vnd.github+json'}
    if os.getenv('GITHUB_TOKEN'):
        headers['Authorization'] = 'Bearer ' + os.environ['GITHUB_TOKEN']
    if old.get('etag'):
        headers['If-None-Match'] = old['etag']
    response = http.get(f'https://api.github.com/repos/{repo}/releases', params={'per_page':10}, headers=headers, allowed=(304,))
    if response.status_code == 304:
        return [], old
    releases = response.json()
    if not isinstance(releases, list):
        raise FetchError('Unexpected GitHub releases response')
    releases = [r for r in releases if not r.get('draft') and (prereleases or not r.get('prerelease')) and r.get('id')]
    seen = set(old.get('seen', []))
    events = []
    if old.get('initialized'):
        for r in reversed(releases):
            ident = str(r['id'])
            if ident in seen:
                continue
            tag = esc(r.get('tag_name','Unknown version'), 80)
            name = esc(r.get('name') or r.get('tag_name') or 'New release', 180)
            notes = esc((r.get('body') or '').strip() or 'See release page for details.', 650)
            events.append(Event(ident, f'📦 <b>GITHUB · NEW RELEASE</b>\n\n<b>{esc(repo)}</b>\n{name} · {tag}\n\n{notes}', safe_url(r.get('html_url')), 'View release and downloads'))
    # Bound stored IDs; preserve latest known releases in API order.
    ids = list(dict.fromkeys([str(r['id']) for r in releases] + old.get('seen', [])))[:100]
    return events, {'initialized':True, 'seen':ids, 'etag':response.headers.get('ETag'), 'interval':3600}
