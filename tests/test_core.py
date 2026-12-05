import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import httpx
from core.http import HTTP, FetchError
from core.storage import State, private_key
from core.telegram import Telegram, TelegramError, Event, esc, safe_url
from core.runner import execute, registered


class CoreTests(unittest.TestCase):
    def make_state(self, directory, readonly=False):
        return State(Path(directory)/'state.json', Path(directory)/'legacy', readonly=readonly)

    def test_state_migration(self):
        with tempfile.TemporaryDirectory() as d:
            legacy=Path(d)/'legacy'; legacy.mkdir()
            (legacy/'btc_alert_state.json').write_text('{"last_alert_at": 123}')
            (legacy/'epic_alert_state.json').write_text('{"titles":["Previously sent"]}')
            state=self.make_state(d); self.assertEqual(state.data['monitors']['btc']['last_sent']['down'],123)
            self.assertEqual(state.data['monitors']['epic']['legacy_titles'],['Previously sent'])
            state.save(); self.assertEqual(self.make_state(d).data,state.data)

    def test_corrupt_state_not_reset(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d)/'state.json').write_text('broken')
            with self.assertRaises(ValueError): self.make_state(d)

    def test_readonly_no_write(self):
        with tempfile.TemporaryDirectory() as d:
            state=self.make_state(d,True);state.save();self.assertFalse(state.path.exists())

    def test_prune_old_events(self):
        with tempfile.TemporaryDirectory() as d:
            s=self.make_state(d);s.data['delivered']={'old':0,'new':120*86400}
            s.prune(120*86400+1);self.assertEqual(list(s.data['delivered']),['new'])

    def test_get_retries_and_reuses_client(self):
        calls=[]
        def handler(r):
            calls.append(r);return httpx.Response(503 if len(calls)==1 else 200,json={'ok':True})
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            http=HTTP(client,sleep=lambda _:None);self.assertTrue(http.get('https://example.test').json()['ok']);self.assertEqual(len(calls),2)

    def test_compressed_response_not_decoded_twice(self):
        import gzip
        import zlib
        raw = b'{"ok":true}'
        for encoding, compressed in [('gzip', gzip.compress(raw)), ('deflate', zlib.compress(raw))]:
            with self.subTest(encoding=encoding):
                def handler(request):
                    return httpx.Response(200, headers={'Content-Encoding': encoding,
                        'Content-Length': str(len(compressed)), 'ETag': '"test"'}, content=compressed)
                with httpx.Client(transport=httpx.MockTransport(handler)) as client:
                    response = HTTP(client, sleep=lambda _: None).get('https://example.test')
                    self.assertEqual(response.json(), {'ok': True})
                    self.assertEqual(response.headers['etag'], '"test"')
                    self.assertNotIn('content-encoding', response.headers)
                    self.assertEqual(int(response.headers['content-length']), len(raw))

    def test_safe_network_failure_reason(self):
        def handler(request):
            raise httpx.ConnectError('private credential or URL', request=request)
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            with self.assertRaises(FetchError) as ctx:
                HTTP(client, sleep=lambda _: None).get('https://example.test', attempts=2)
            self.assertIn('ConnectError', str(ctx.exception))
            self.assertNotIn('private credential', str(ctx.exception))

    def test_safe_retry_status(self):
        with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(503))) as client:
            with self.assertRaisesRegex(FetchError, 'HTTP 503'):
                HTTP(client, sleep=lambda _: None).get('https://example.test', attempts=2)

    def test_404_no_retry(self):
        calls=[]
        def handler(r): calls.append(r);return httpx.Response(404)
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            with self.assertRaises(FetchError):HTTP(client,sleep=lambda _:None).get('https://example.test')
        self.assertEqual(len(calls),1)

    def test_response_bound(self):
        with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,content=b'x'*100))) as client:
            with self.assertRaises(FetchError):HTTP(client).get('https://example.test',limit=10)

    def test_photo_rejection_falls_back(self):
        methods=[]
        def handler(r):
            methods.append(r.url.path.split('/')[-1]);return httpx.Response(400 if methods[-1]=='sendPhoto' else 200,json={'ok':methods[-1]=='sendMessage'})
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            Telegram('token',client).send('1',Event('id','<b>Game</b>','https://example.test','Claim','https://example.test/image.jpg'))
        self.assertEqual(methods,['sendPhoto','sendMessage'])

    def test_telegram_timeout_does_not_retry_post(self):
        calls=[]
        def handler(r): calls.append(r);raise httpx.ReadTimeout('sensitive URL',request=r)
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            with self.assertRaisesRegex(TelegramError,'uncertain'):Telegram('private',client).send('1',Event('a','test'))
        self.assertEqual(len(calls),1)

    def test_per_recipient_retry_no_duplicate(self):
        import json
        calls=[];fail=True
        def handler(r):
            chat=json.loads(r.content)['chat_id'];calls.append(chat)
            return httpx.Response(403 if chat=='2' and fail else 200,json={'ok':not(chat=='2' and fail)})
        with tempfile.TemporaryDirectory() as d, httpx.Client(transport=httpx.MockTransport(handler)) as client:
            t=Telegram('token',client);s=self.make_state(d);event=Event('event','message')
            with self.assertRaises(TelegramError):t.deliver(s,'epic',event,['1','2'],1000)
            fail=False;s=self.make_state(d);t.deliver(s,'epic',event,['1','2'],1100)
            self.assertEqual(calls,['1','2','2'])
            self.assertNotIn('chat_id',s.path.read_text());self.assertIn(private_key('token','epic|event|1'),s.data['delivered'])

    def test_html_escape_and_safe_link(self):
        self.assertEqual(esc('<a> &'),'&lt;a&gt; &amp;');self.assertIsNone(safe_url('javascript:alert(1)'));self.assertIsNone(safe_url('https://user:secret@example.test'))

    def test_runner_isolates_failed_monitor(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,{'TELEGRAM_CHAT_ID':'123','ENABLE_HEALTH_REPORT':'false'},clear=True):
            s=self.make_state(d)
            class T:
                def deliver(self,*a,**k): pass
            def bad(*args):raise ValueError('secret')
            def good(*args):return [],{'ok':True}
            self.assertEqual(execute(s,None,T(),[('bad','btc',3600,bad),('good','epic',3600,good)],10000,'live'),1)
            self.assertTrue(s.data['monitors']['good']['ok']);self.assertEqual(s.data['health']['bad']['failures'],1)

    def test_default_registration_and_disabled_steam(self):
        with patch.dict(os.environ,{},clear=True):
            kinds=[s[1] for s in registered('secret')];self.assertEqual(kinds.count('release'),3);self.assertIn('btc',kinds);self.assertIn('epic',kinds);self.assertNotIn('steam',kinds)

    def test_telegram_429_bounded_retry(self):
        calls=[]
        def handler(r):
            calls.append(r);return httpx.Response(429,json={'ok':False,'parameters':{'retry_after':1}}) if len(calls)==1 else httpx.Response(200,json={'ok':True})
        with httpx.Client(transport=httpx.MockTransport(handler)) as c:
            Telegram('token',c,sleep=lambda _:None).send('1',Event('a','a'))
        self.assertEqual(len(calls),2)
