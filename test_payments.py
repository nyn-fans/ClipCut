import json,hashlib,hmac,unittest
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
import test_accounts as base
from test_accounts import post
import accounts as a
import payments


class Payments(unittest.TestCase):
    def setUp(self):
        base.Accounts.setUp(self)
        base.Accounts.setup_admin(self)
        self.http=self.enterContext(patch('payments.requests.post'))
        self.key='sample-key-not-live'
        self.secret='sample-secret-not-live'
        self.link='https://nowpayments.io/payment/?iid=123'
        self.http.return_value.status_code=201
        self.http.return_value.json.return_value={'id':123,'invoice_url':self.link}
        self.save(nowpayments_api_key=self.key,nowpayments_ipn_secret=self.secret)

    def save(self,**args):
        r=post(self.admin,'admin/settings',**args)
        self.assertEqual(r.status_code,200,r.json)

    def history(self):
        r=self.admin.get('/api/admin')
        self.assertNotIn(self.secret,r.text)
        self.assertNotIn(self.key,r.text)
        return r.json['payments']

    def start(self,plan='pro_monthly',price=19.99):
        r=post(self.user,'payment/checkout',plan=plan)
        self.assertEqual(r.json['url'],self.link)
        args=self.http.call_args
        self.assertEqual(args.args[0],'https://api.nowpayments.io/v1/invoice')
        self.assertEqual(args.kwargs['timeout'],(5,15))
        self.assertEqual(args.kwargs['headers']['x-api-key'],self.key)
        d=args.kwargs['json']
        self.assertEqual(d['price_amount'],price)
        self.assertEqual(d['price_currency'],'usd')
        self.assertNotIn('pay_currency',d)
        self.assertEqual(d['order_id'],r.json['order_id'])
        self.assertIs(d['is_fixed_rate'],False)
        self.assertIs(d['is_fee_paid_by_user'],False)
        self.assertRegex(d['order_id'],r'^clipcut_2_'+plan+'_[0-9]+$')
        for k,v in [('ipn_callback_url','/api/payment/webhook'),('success_url','/?payment=success'),('cancel_url','/?payment=cancel')]:
            self.assertEqual(d[k],'https://clip-cut.xyz'+v)
        self.data=dict(order_id=d['order_id'],price_amount=price,price_currency='usd',
            invoice_id=123,payment_id=123456,payment_status='confirmed',fees=[{'z':1,'a':{'b':3,'a':1}}])

    def notify(self,bad=False,**kw):
        d={**self.data,**kw}
        msg=json.dumps(d,sort_keys=True,separators=(',',':')).encode()
        sig=hmac.new(self.secret.encode(),msg,hashlib.sha512).hexdigest()
        return self.app.test_client().post('/api/payment/webhook',data=json.dumps(d),
            headers={'x-nowpayments-sig':'0'*128 if bad else sig},content_type='application/json')

    def test_checkout_and_ipn(self):
        self.start()
        self.assertEqual(self.notify(bad=True).status_code,403)
        for values in ({'price_currency':'eur'},{'price_amount':0.01},{'invoice_id':99},
                       {'order_id':self.data['order_id'].replace('_2_','_1_')}):
            self.assertGreaterEqual(self.notify(**values).status_code,400)
        for status in ['waiting','failed','partially_paid','expired']:
            self.assertEqual(self.notify(payment_status=status).status_code,200)
        self.assertFalse(self.history())
        self.save(price_monthly='7.05')
        with ThreadPoolExecutor(4) as pool:
            results=list(pool.map(lambda status:self.notify(payment_status=status).status_code,['confirmed','finished']*3))
        self.assertEqual(results,[200]*6)
        p,=self.history()
        self.assertEqual(p['status'],'finished')
        self.assertEqual(p['amount'],1999)
        self.assertEqual(p['expires_at']-p['created_at'],30*86400)
        self.assertEqual(self.user.get('/api/account/me').json['user']['plan'],'pro_monthly')

    def test_day(self):
        self.start('pass_14d',11.99)
        self.assertEqual(self.notify(payment_status='finished').status_code,200)
        p,=self.history()
        self.assertEqual(p['expires_at']-p['created_at'],14*86400)
        self.assertEqual(self.user.get('/api/account/me').json['user']['plan'],'pass_14d')

    def test_prices_and_year(self):
        self.assertEqual(post(self.user,'admin/settings',price_yearly='0.01').status_code,403)
        for price in ['0','NaN','3.333','-2']:
            self.assertEqual(post(self.admin,'admin/settings',price_yearly=price).status_code,400)
        self.save(price_yearly='55.25')
        self.assertEqual(self.user.get('/api/account/me').json['prices']['pro_yearly'],'55.25')
        self.assertEqual(post(self.user,'payment/checkout',plan='pro_yearly',display_price='59.99').status_code,409)
        self.start('pro_yearly',55.25)
        self.assertEqual(self.notify().status_code,200)
        p,=self.history()
        self.assertEqual(p['expires_at']-p['created_at'],365*86400)

    def test_standard_year(self):
        self.start('pro_yearly',59.99)
        order=self.data['order_id']
        check=lambda client:post(client,'payment/status',order_id=order)
        self.assertFalse(check(self.user).json['active'])
        self.assertEqual(check(self.admin).status_code,404)
        self.assertEqual(self.notify(payment_status='finished').status_code,200)
        self.assertTrue(check(self.user).json['active'])
        self.assertEqual(self.notify().status_code,200)
        p,=self.history()
        self.assertEqual(p['expires_at']-p['created_at'],365*86400)
        self.assertEqual(p['plan'],'pro_yearly')

    def test_currency_and_limits(self):
        reply=self.http.return_value
        for code,body in [(400,{'code':'AMOUNT_MINIMAL_ERROR'}),(422,{'message':'Amount is too small'})]:
            reply.status_code=code
            reply.json.return_value=body
            r=post(self.user,'payment/checkout',plan='pass_14d')
            self.assertEqual(r.status_code,422)
            self.assertIn('11.99 USD',r.json['error'])
            self.assertIn('NOWPayments',r.json['error'])
        self.assertEqual(self.http.call_count,2)
        with self.app.app_context():
            self.assertEqual(a.one('SELECT COUNT(*) FROM invoices')[0],0)

    def test_legacy_pricing_migration(self):
        import sqlite3
        c=sqlite3.connect(':memory:')
        self.addCleanup(c.close)
        c.row_factory=sqlite3.Row
        c.executescript('''
            CREATE TABLE site_settings(id INTEGER PRIMARY KEY);
            INSERT INTO site_settings VALUES(1);
            CREATE TABLE schema_migrations(name TEXT PRIMARY KEY);
            CREATE TABLE invoice_settings(id,nowpayments_api_key,nowpayments_ipn_secret,price_day,price_monthly,price_yearly);
            INSERT INTO invoice_settings VALUES(1,'s1','s2',299,699,4999);
        ''')
        payments.install(c)
        row=c.execute('SELECT * FROM site_settings').fetchone()
        self.assertEqual(tuple(row[k] for k in payments.KEYS),('s1','s2'))
        self.assertEqual(payments.prices(row),dict(pass_14d='11.99',pro_monthly='19.99',pro_yearly='59.99'))
        c.execute('UPDATE site_settings SET price_day=1325')
        payments.install(c)
        self.assertEqual(c.execute('SELECT price_day FROM site_settings').fetchone()[0],1325)

    def test_old_invoice(self):
        with self.app.app_context(),a.db() as c:
            c.execute("INSERT INTO invoices(order_id,user_id,plan,amount,created_at) VALUES('clipcut_2_day_1',2,'day',299,1)")
        self.data=dict(order_id='clipcut_2_day_1',price_amount=2.99,price_currency='usd',
                       payment_id=789,payment_status='confirmed')
        self.assertEqual(self.notify().status_code,200)
        p,=self.history()
        self.assertEqual(p['expires_at']-p['created_at'],86400)
        self.assertEqual(post(self.user,'payment/checkout',plan='day').status_code,400)

    def test_errors(self):
        self.assertEqual(post(self.app.test_client(),'payment/checkout',plan='pass_14d').status_code,401)
        self.assertEqual(post(self.user,'payment/checkout',plan='unknown').status_code,400)
        self.http.return_value.status_code=401
        r=post(self.user,'payment/checkout',plan='pass_14d')
        self.assertIn('API anahtarı',r.json['error'])
        self.http.return_value.status_code=201
        self.http.return_value.json.return_value={'invoice_url':'https://nowpayments.io.evil.example/payment'}
        self.assertEqual(post(self.user,'payment/checkout',plan='pass_14d').status_code,502)
        self.save(nowpayments_clear=True)
        self.assertEqual(post(self.user,'payment/checkout',plan='pass_14d').status_code,503)
        self.assertTrue(not self.history())
