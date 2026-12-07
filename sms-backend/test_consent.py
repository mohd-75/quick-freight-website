import concurrent.futures
import io
import re
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode

from consent import ConsentStore
from webhook import create_app, signature

PHONE = '+19375550123'
ACCOUNT = 'AC' + 'a'*32
URL = 'https://sms.quickfreight.site/twilio/inbound'


class BaseCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.now = [100000]
        self.store = ConsentStore(Path(self.tmp.name)/'consent.sqlite',clock=lambda:self.now[0])
        self.seq = 0

    def tearDown(self):
        self.tmp.cleanup()


class FlowTests(BaseCase):
    def send(self, body, provider='', enabled=True, sid=None):
        self.seq += 1
        return self.store.handle(sid or f'SM{self.seq:032x}', PHONE, body, provider, enabled)

    def subscribe(self):
        prompt = self.send('subscribe')
        return re.search(r'YES (\d{6})', prompt).group(1)

    def test_requires_correct_fresh_confirmation(self):
        self.assertIsNone(self.send('YES 123456'))
        code = self.subscribe()
        self.assertEqual(self.store.status(PHONE)['status'],'pending')
        self.assertIsNone(self.send('YES'))
        wrong = '999999' if code != '999999' else '000000'
        self.assertIsNone(self.send('YES '+wrong))
        self.assertIn('subscribed',self.send('YES '+code))
        self.assertEqual(self.store.status(PHONE)['status'],'confirmed')

    def test_duplicate_sid_never_replays_reply_or_changes_state(self):
        sid = 'SM'+'e'*32
        self.assertIsNotNone(self.send('SUBSCRIBE',sid=sid))
        old = self.store.status(PHONE)
        self.assertIsNone(self.send('SUBSCRIBE',sid=sid))
        self.assertEqual(old,self.store.status(PHONE))

    def test_expired_and_replaced_challenges_fail(self):
        old = self.subscribe()
        new = self.subscribe()
        if old != new:
            self.assertIsNone(self.send('YES '+old))
        self.now[0] += 86400
        self.assertIsNone(self.send('YES '+new))
        self.assertNotEqual(self.store.status(PHONE)['status'],'confirmed')

    def test_stop_blocks_pending_yes_and_subscribe_until_start(self):
        code = self.subscribe()
        self.assertIsNone(self.send('STOP','STOP'))
        self.assertIsNone(self.send('YES '+code))
        self.assertIsNone(self.send('SUBSCRIBE'))
        self.assertEqual(self.store.status(PHONE)['status'],'stopped')
        self.assertIsNone(self.send('START','START'))
        self.assertEqual(self.store.status(PHONE)['status'],'unconfirmed')
        self.assertIsNone(self.send('YES '+code))
        fresh = self.subscribe()
        self.send('YES '+fresh)
        self.assertEqual(self.store.status(PHONE)['status'],'confirmed')

    def test_provider_help_has_no_duplicate_response(self):
        self.assertIsNone(self.send('HELP','HELP'))
        self.assertIn('team@quickfreight.site',self.send('HELP'))
        self.assertIsNone(self.store.status(PHONE).get('confirmed_at'))

    def test_disabled_service_stays_silent_but_records_opt_out(self):
        self.assertIsNone(self.send('SUBSCRIBE',enabled=False))
        self.assertIsNone(self.store.status(PHONE))
        self.assertIsNone(self.send('STOP','STOP',enabled=False))
        self.assertEqual(self.store.status(PHONE)['status'],'stopped')

    def test_policy_change_requires_new_challenge(self):
        code = self.subscribe()
        self.store.version = 'new-policy'
        self.assertIsNone(self.send('YES '+code))
        fresh = self.subscribe()
        self.assertIsNotNone(self.send('YES '+fresh))

    def test_state_persists_after_reopen_and_history_is_recorded(self):
        code = self.subscribe()
        self.send('YES '+code)
        reopened = ConsentStore(self.store.filename)
        self.assertEqual(reopened.status(PHONE)['status'],'confirmed')
        with reopened.connect() as db:
            rows = db.execute('SELECT * FROM events ORDER BY received_at,sid').fetchall()
            self.assertEqual(len(rows),2)
            self.assertIn('Consent is not a condition of purchase', rows[0]['disclosure'])
            self.assertEqual(rows[0]['sid'],rows[1]['challenge_sid'])

    def test_concurrent_duplicate_deliveries_commit_once(self):
        sid='SM'+'f'*32
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            replies=list(pool.map(lambda _:self.store.handle(sid,PHONE,'SUBSCRIBE',enabled=True),range(8)))
        self.assertEqual(sum(x is not None for x in replies),1)
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM events').fetchone()[0],1)


class WebhookTests(BaseCase):
    def setUp(self):
        super().setUp()
        self.app=create_app(self.store,'test-secret',ACCOUNT,URL,enabled=True)

    def call(self, params=None, supplied=None, **overrides):
        p=params or dict(AccountSid=ACCOUNT,From=PHONE,To='+18446112002',MessageSid='SM'+'b'*32,Body='SUBSCRIBE')
        raw=urlencode(p).encode()
        env=dict(PATH_INFO='/twilio/inbound',REQUEST_METHOD='POST',QUERY_STRING='',
            CONTENT_TYPE='application/x-www-form-urlencoded',CONTENT_LENGTH=str(len(raw)),
            HTTP_X_TWILIO_SIGNATURE=supplied if supplied is not None else signature('test-secret',URL,p))
        env['wsgi.input']=io.BytesIO(raw)
        env.update(overrides)
        result=[]
        body=b''.join(self.app(env,lambda status,headers:result.append((status,headers))))
        return result[0][0],body

    def test_valid_request_returns_escaped_twiml(self):
        status,body=self.call()
        self.assertEqual(status,'200 OK')
        self.assertIn(b'YES ',body)
        self.assertIn(b'&amp;',body)

    def test_invalid_signature_cannot_change_consent(self):
        for invalid in ['', 'invalid', 'x'*27+'=', '\u00e9'*28]:
            status,_=self.call(supplied=invalid)
            self.assertEqual(status,'403 Forbidden')
        self.assertIsNone(self.store.status(PHONE))

    def test_other_account_or_destination_is_rejected(self):
        for key,value in [('AccountSid','AC'+'c'*32),('To','+18445550123')]:
            p=dict(AccountSid=ACCOUNT,From=PHONE,To='+18446112002',MessageSid='SM'+'b'*32,Body='SUBSCRIBE')
            p[key]=value
            self.assertEqual(self.call(p)[0],'403 Forbidden')

    def test_public_read_or_alternate_url_is_not_available(self):
        self.assertEqual(self.call(REQUEST_METHOD='GET')[0],'405 Method Not Allowed')
        self.assertEqual(self.call(PATH_INFO='/subscribers')[0],'404 Not Found')
        self.assertEqual(self.call(QUERY_STRING='anything=1')[0],'405 Method Not Allowed')
        self.assertEqual(self.call(CONTENT_LENGTH='20000')[0],'413 Payload Too Large')

    def test_signature_matches_twilio_documented_example(self):
        # Public sample values from Twilio's request-validation documentation.
        p=dict(CallSid='CA1234567890ABCDE',Caller='+14158675310',Digits='1234',From='+14158675310',To='+18005551212')
        self.assertEqual(signature('12345','https://example.com/myapp.php?foo=1&bar=2',p),'L/OH5YylLD5NRKLltdqwSvS0BnU=')


if __name__ == '__main__':
    unittest.main()
