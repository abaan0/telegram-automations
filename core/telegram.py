"""Shared outbound Telegram delivery, HTML-safe templates and URL buttons."""
from dataclasses import dataclass
from html import escape
import logging
import time
from urllib.parse import urlsplit
import httpx
from core.storage import private_key

log = logging.getLogger(__name__)
for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).setLevel(logging.CRITICAL)


def safe_url(value):
    if not isinstance(value, str) or len(value) > 2000:
        return None
    try:
        u = urlsplit(value)
        if u.scheme == 'https' and u.hostname and not u.username and not u.password:
            return value
    except ValueError:
        pass
    return None


def esc(value, limit=300):
    return escape(str(value)[:limit], quote=True)


@dataclass(frozen=True)
class Event:
    key: str
    text: str
    url: str | None = None
    button: str = 'Open source'
    photo: str | None = None


class TelegramError(RuntimeError):
    pass


class Telegram:
    def __init__(self, token, client, sleep=time.sleep, state_secret=None):
        self.token, self.client, self.sleep = token, client, sleep
        self.state_secret = state_secret or token

    def _post(self, method, payload):
        if not self.token:
            raise TelegramError('BOT_TOKEN is missing')
        for i in range(3):
            try:
                response = self.client.post(f'https://api.telegram.org/bot{self.token}/{method}', json=payload)
            except httpx.RequestError:
                # Telegram may have accepted the request; avoid immediate duplicate retries.
                raise TelegramError('Telegram delivery uncertain (network failure)') from None
            try:
                body = response.json()
            except ValueError:
                raise TelegramError('Telegram response could not be validated') from None
            if response.status_code == 429 and i < 2:
                delay = body.get('parameters', {}).get('retry_after', 2)
                if not isinstance(delay, (int, float)) or not 0 <= delay <= 30:
                    raise TelegramError('Telegram rate limit; retry next run')
                self.sleep(delay)
                continue
            if response.status_code == 200 and body.get('ok') is True:
                return True
            if response.status_code == 400 and method == 'sendPhoto':
                return False  # Explicit rejection; safe to fall back to text.
            raise TelegramError(f'Telegram rejected request (HTTP {response.status_code})')
        raise TelegramError('Telegram rate limited')

    def send(self, chat_id, event):
        payload = {'chat_id': chat_id, 'parse_mode': 'HTML'}
        if safe_url(event.url):
            payload['reply_markup'] = {'inline_keyboard': [[{'text': event.button, 'url': event.url}]]}
        # Conservative limits on raw HTML keep entity-aware Telegram limits safe.
        if safe_url(event.photo) and len(event.text.encode('utf-16-le')) // 2 <= 1024:
            if self._post('sendPhoto', {**payload, 'photo': event.photo, 'caption': event.text}):
                return
        if len(event.text.encode('utf-16-le')) // 2 > 4096:
            raise TelegramError('Message exceeds Telegram limit')
        self._post('sendMessage', {**payload, 'text': event.text, 'link_preview_options': {'is_disabled': True}})

    def deliver(self, state, feature, event, recipients, now, dry_run=False):
        if not recipients and not dry_run:
            raise TelegramError(f'No chat configured for {feature}')
        if dry_run:
            log.info('Dry-run: %s would produce an alert', feature.split(':')[0])
            return 0
        failed = False
        count = 0
        for chat in recipients:
            key = private_key(self.state_secret, f'{feature}|{event.key}|{chat}')
            if key in state.data['delivered']:
                continue
            try:
                self.send(chat, event)
                state.data['delivered'][key] = now
                metrics = state.data['health'].setdefault(feature, {})
                metrics['alerts'] = metrics.get('alerts', 0) + 1
                state.save()  # Checkpoint before attempting next recipient.
                count += 1
            except TelegramError:
                failed = True
                log.warning('%s: a recipient delivery failed', feature.split(':')[0])
        if failed:
            raise TelegramError('One or more recipients failed; successful deliveries retained')
        return count
