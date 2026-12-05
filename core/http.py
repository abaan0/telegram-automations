"""Bounded reads, transient retries, and sanitized exceptions."""
import logging
import time
import httpx

log = logging.getLogger(__name__)


class FetchError(RuntimeError):
    pass


class HTTP:
    def __init__(self, client=None, sleep=time.sleep):
        self.client = client or httpx.Client(timeout=httpx.Timeout(12, connect=5), follow_redirects=True,
            headers={'User-Agent': 'TelegramAutomations/2.0 (+https://github.com/abaan0/telegram-automations)'},
            limits=httpx.Limits(max_connections=8, max_keepalive_connections=4))
        self.sleep = sleep

    def get(self, url, *, params=None, headers=None, limit=4_000_000, attempts=3, allowed=()):
        last_reason = "No response"
        for attempt in range(attempts):
            delay = 2 ** attempt
            try:
                with self.client.stream('GET', url, params=params, headers=headers) as response:
                    status = response.status_code
                    if status in allowed or 200 <= status < 300:
                        data = bytearray()
                        for chunk in response.iter_bytes():
                            data.extend(chunk)
                            if len(data) > limit:
                                raise FetchError('Response too large')
                        # iter_bytes() yields decoded bytes. Do not retain transport
                        # encoding headers or httpx will decode those bytes again.
                        decoded_headers = httpx.Headers(response.headers)
                        for name in ('content-encoding', 'content-length', 'transfer-encoding'):
                            decoded_headers.pop(name, None)
                        return httpx.Response(status, headers=decoded_headers, content=bytes(data), request=response.request)
                    last_reason = f'HTTP {status}'
                    if status not in (408, 429, 500, 502, 503, 504):
                        raise FetchError(f'Upstream HTTP {status}')
                    try:
                        delay = max(delay, float(response.headers.get('Retry-After', '0')))
                    except ValueError:
                        pass
            except httpx.RequestError as exc:
                # Exception text may contain credentials or a private URL.
                last_reason = type(exc).__name__
            if attempt + 1 < attempts:
                self.sleep(min(30, delay))
        raise FetchError(f'Upstream unavailable after bounded retries ({last_reason})') from None

    def close(self):
        self.client.close()
