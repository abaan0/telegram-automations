import json
import unittest
from datetime import datetime, timezone
from unittest.mock import patch
import httpx
from core.http import FetchError, HTTP
from monitors import epic, bitcoin, steam, releases, optional, giveaways

NOW=1780000000

def iso(ts):return datetime.fromtimestamp(ts,timezone.utc).isoformat()

def epic_data(start=NOW-100,end=NOW+7200,discount=0,original=10000,ident='offer1'):
    return {'data':{'Catalog':{'searchStore':{'elements':[{'id':ident,'title':'Game & <Tag>','productSlug':'sample','price':{'totalPrice':{'discountPrice':discount,'originalPrice':original,'fmtPrice':{'originalPrice':'₹100'}}},'promotions':{'promotionalOffers':[{'promotionalOffers':[{'startDate':iso(start),'endDate':iso(end) if end else None,'discountSetting':{'discountPercentage':0}}]}]},'keyImages':[{'type':'OfferImageWide','url':'https://example.test/cover.jpg'}]}]}}}}

class Stub:
    def __init__(self,body=None,text=None,status=200,headers=None):
        self.response=httpx.Response(status,json=body,headers=headers) if text is None else httpx.Response(status,text=text,headers=headers)
    def get(self,*a,**kw):return self.response


class EpicTests(unittest.TestCase):
    def test_active_offer(self):self.assertTrue(epic.parse(epic_data(),NOW)[0]['active'])
    def test_paid_offer_ignored(self):self.assertEqual(epic.parse(epic_data(discount=10000),NOW),[])
    def test_permanently_free_ignored(self):self.assertEqual(epic.parse(epic_data(original=0),NOW),[])
    def test_expired_offer_ignored(self):self.assertEqual(epic.parse(epic_data(end=NOW-1),NOW),[])
    def test_upcoming_not_active(self):self.assertFalse(epic.parse(epic_data(start=NOW+100),NOW)[0]['active'])
    def test_unknown_expiry_not_invented(self):self.assertIsNone(epic.parse(epic_data(end=None),NOW)[0]['end'])
    def test_invalid_schema_raises(self):
        with self.assertRaises(FetchError):epic.parse({},NOW)
    def test_alert_uses_cover_and_safe_title(self):
        events,state=epic.check(Stub(epic_data()),{},NOW,reminders=False)
        self.assertEqual(len(events),1);self.assertIn('Game &amp; &lt;Tag&gt;',events[0].text);self.assertTrue(events[0].photo);self.assertIn('IST',events[0].text)
        self.assertEqual(epic.check(Stub(epic_data()),state,NOW,reminders=False)[0],[])
    def test_legacy_titles_prevent_repeat(self):self.assertEqual(epic.check(Stub(epic_data()),{'legacy_titles':['Game & <Tag>']},NOW,reminders=False)[0],[])
    def test_stable_offer_ids_distinguish_promotions(self):
        _,state=epic.check(Stub(epic_data()),{},NOW,reminders=False)
        self.assertEqual(len(epic.check(Stub(epic_data(ident='offer2')),state,NOW,reminders=False)[0]),1)
    def test_expiry_reminder(self):self.assertTrue(any(e.key.startswith('expiry:') for e in epic.check(Stub(epic_data()),{},NOW)[0]))


class BitcoinTests(unittest.TestCase):
    def calc(self,old,change,now=NOW,price=100000,targets=()):return bitcoin.calculate(old,now,price,price*85,change,3,86400,targets)
    def test_below_threshold_no_alert(self):self.assertEqual(self.calc({},2.9)[0],[])
    def test_threshold_crossing(self):
        _,old=self.calc({},2);events,old=self.calc(old,3.1,NOW+3600);self.assertEqual(len(events),1);self.assertIn('₹',events[0].text)
        self.assertEqual(self.calc(old,3.5,NOW+7200)[0],[])
    def test_directional_cooldown(self):
        _,old=self.calc({},4);events,_=self.calc(old,-4,NOW+3600);self.assertEqual(len(events),1)
    def test_sustained_change_no_repeat_after_cooldown(self):
        _,old=self.calc({},4);self.assertEqual(self.calc(old,4,NOW+90000)[0],[])
    def test_rearm_after_neutral(self):
        _,old=self.calc({},4);_,old=self.calc(old,1,NOW+3600);self.assertEqual(len(self.calc(old,4,NOW+90000)[0]),1)
    def test_price_target(self):
        _,old=self.calc({},0,price=90000);events,_=self.calc(old,0,NOW+3600,100000,[95000]);self.assertIn('PRICE TARGET',events[0].text)
    def test_rejected_stale_data(self):
        with self.assertRaises(FetchError):bitcoin.check(Stub({'bitcoin':{'usd':100,'inr':8000,'usd_24h_change':1,'last_updated_at':NOW-8000}}),{},NOW)


class SteamTests(unittest.TestCase):
    EMPTY='<div id="search_resultsRows"></div>'
    ROW='<div id="search_resultsRows"><a class="search_result_row" href="https://store.steampowered.com/app/123/Game/?x=1" data-ds-appid="123"><span class="title">Game &amp; Test</span><div data-price-final="0" data-discount="100"><div class="discount_original_price">₹100</div></div></a></div>'
    def test_first_empty_then_new_game(self):
        _,old=steam.check(Stub(text=self.EMPTY),{},NOW);events,new=steam.check(Stub(text=self.ROW),old,NOW+3600);self.assertEqual(len(events),1);self.assertEqual(new['active'],['123'])
    def test_unknown_page_not_valid_empty(self):
        with self.assertRaises(FetchError):steam.parse('<html>Access denied</html>')
    def test_not_permanent_claim(self):
        events,_=steam.check(Stub(text=self.ROW),{'initialized':True,'active':[]},NOW);self.assertIn('temporary trial',events[0].text)


class AdditionalTests(unittest.TestCase):
    def test_release_baseline_and_new_release(self):
        r={'id':1,'tag_name':'v1','name':'One','html_url':'https://github.com/example/repo/releases/tag/v1'}
        _,old=releases.check(Stub([r]),{},NOW,'example/repo');self.assertEqual(old['seen'],['1'])
        events,_=releases.check(Stub([{**r,'id':2,'tag_name':'v2'},r]),old,NOW,'example/repo');self.assertEqual(len(events),1);self.assertIn('v2',events[0].text)
    def test_release_304(self):self.assertEqual(releases.check(Stub(status=304),{'seen':['1']},NOW,'example/repo')[0],[])
    def test_uptime_two_failures_and_recovery(self):
        class Failed:
            def get(self,*a,**k):raise FetchError('timeout')
        cfg={'name':'My app','url':'https://example.test'}
        ev,old=optional.uptime(Failed(),{},NOW,cfg,'secret');self.assertEqual(ev,[])
        ev,old=optional.uptime(Failed(),old,NOW+3600,cfg,'secret');self.assertIn('UNREACHABLE',ev[0].text)
        ev,old=optional.uptime(Stub({}),old,NOW+7200,cfg,'secret');self.assertIn('RECOVERED',ev[0].text)
    def test_rss_baseline(self):
        a='<rss><channel><item><guid>1</guid><title>ABAP article</title></item></channel></rss>'
        b=a.replace('</channel>','<item><guid>2</guid><title>RAP article</title></item></channel>')
        cfg={'url':'https://example.test/rss','keywords':['RAP'],'name':'SAP'}
        _,old=optional.feed(Stub(text=a),{},NOW,cfg,'secret');ev,_=optional.feed(Stub(text=b),old,NOW,cfg,'secret');self.assertEqual(len(ev),1)
    def test_rss_rejects_entities(self):
        with self.assertRaises(FetchError):optional.feed(Stub(text='<!DOCTYPE foo><rss/>'),{},NOW,{'url':'https://example.test'},'secret')
    def test_price_target_and_currency(self):
        html='<script type="application/ld+json">'+json.dumps({'@type':'Offer','price':'900','priceCurrency':'INR'})+'</script>'
        cfg={'name':'Product','url':'https://example.test/product','target':1000}
        ev,old=optional.price(Stub(text=html),{},NOW,cfg,'secret');self.assertEqual(len(ev),1);self.assertEqual(optional.price(Stub(text=html),old,NOW,cfg,'secret')[0],[])
    def test_event_feed(self):
        cfg={'name':'Football','url':'https://example.test/fixtures','lead_minutes':90}
        ev,_=optional.event_feed(Stub([{'id':'match','title':'Match','starts_at':iso(NOW+4000)}]),{},NOW,cfg,'secret');self.assertEqual(len(ev),1);self.assertIn('IST',ev[0].text)
    def test_hosting_usage(self):
        cfg={'name':'Workspace','url':'https://example.test/usage'}
        ev,old=optional.usage(Stub({'used':680,'limit':750}),{},NOW,cfg,'secret');self.assertEqual(len(ev),1);self.assertEqual(optional.usage(Stub({'used':690,'limit':750}),old,NOW,cfg,'secret')[0],[])
    def test_gog_offer(self):
        item={'id':1,'status':'Active','type':'Game','title':'Example','gamerpower_url':'https://www.gamerpower.com/example'}
        ev,_=giveaways.check(Stub([item]),{'initialized':True,'seen':[]},NOW);self.assertEqual(len(ev),1);self.assertIn('GamerPower',ev[0].text)
