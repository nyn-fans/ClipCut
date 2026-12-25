import re
import unittest
from unittest.mock import patch
import accounts as a
import protection as guard
import test_accounts as base
from test_accounts import post


class Protection(unittest.TestCase):
    def setUp(self):
        base.Accounts.setUp(self)
        base.Accounts.setup_admin(self)
        self.login=dict(login='Noyan',password='changed sample 1',hw_fingerprint='e'*64)
        self.out=self.enterContext(patch('accounts.requests.post'))
        self.out.return_value.status_code=201

    def enable(self):
        self.assertEqual(post(self.admin,'admin/settings',brevo_api_key='xkeysib-test').status_code,200)

    def start(self,path,data,to,minutes):
        client=self.app.test_client()
        r=post(client,path,**data)
        self.assertEqual(r.json['minutes'],minutes)
        self.assertIsNone(client.get('/api/account/me').json['user'])
        self.assertEqual(self.out.call_args.args[0],'https://api.brevo.com/v3/smtp/email')
        sent=self.out.call_args.kwargs['json']
        self.assertEqual(sent['to'],[{'email':to}])
        otp=re.search(r'<strong>([0-9]{6})</strong>',sent['htmlContent'])[1]
        self.assertNotIn('otp',r.json)
        return client,dict(data,challenge=r.json['challenge'],otp=otp)

    def test_admin_login(self):
        self.enable()
        client,data=self.start('account/login',self.login,guard.ADMIN,5)
        self.assertEqual(client.get('/api/admin').status_code,401)
        self.assertEqual(post(client,'account/login',**data).status_code,200)
        self.assertEqual(client.get('/api/admin').status_code,200)
        self.assertEqual(post(self.app.test_client(),'account/login',**data).status_code,403)
        with patch.object(a,'now',return_value=a.now()+61):
            client,data=self.start('account/login',dict(self.login,admin=True),guard.ADMIN,5)
        with patch.object(a,'now',return_value=a.now()+362):
            self.assertEqual(post(client,'account/login',**data).status_code,403)

    def test_fail_closed(self):
        self.enable()
        self.out.return_value.status_code=401
        client=self.app.test_client()
        self.assertEqual(post(client,'account/login',**self.login).status_code,502)
        self.assertIsNone(client.get('/api/account/me').json['user'])
        self.assertEqual(post(self.admin,'admin/settings',clear_brevo=True).status_code,200)
        self.assertEqual(post(client,'account/login',**self.login).json['user']['role'],'admin')

    def test_attempts(self):
        self.enable()
        client,data=self.start('account/login',self.login,guard.ADMIN,5)
        wrong=dict(data,otp='000000' if data['otp']!='000000' else '111111')
        for args in [wrong]*5+[data]:
            self.assertEqual(post(client,'account/login',**args).status_code,403)
        self.assertIsNone(client.get('/api/account/me').json['user'])

    def test_registration_code(self):
        self.enable()
        args=dict(base.USER,username='other',email='other@example.org',hw_fingerprint='4'*64)
        client,data=self.start('account/register',args,args['email'],10)
        self.assertEqual(post(client,'account/register',**dict(data,email='new@example.org')).status_code,403)
        with patch.object(a,'now',return_value=a.now()+601):
            self.assertEqual(post(client,'account/register',**data).status_code,403)
        r=post(client,'account/register',**data)
        self.assertEqual(r.json['user']['username'],'other')
        self.assertEqual(r.json['user']['free_trims_remaining'],0)
        self.assertEqual(r.json['notice'],guard.NOTICE)

    def signup(self,n,ip,fp,email=None):
        return self.app.test_client().post('/api/account/register',headers=base.H,
          environ_base={'REMOTE_ADDR':'192.0.2.'+str(ip)},json=dict(base.USER,username='abc'+str(n),
          email=email or f'user{n}@example.org',hw_fingerprint=fp*64))

    def test_signals(self):
        self.assertGreater(len(guard.DISPOSABLE),100)
        self.assertEqual(self.signup(1,1,'a','user@sub.yopmail.com').status_code,400)
        self.assertEqual(self.signup(1,1,'a','a.b+c@googlemail.com').json['user']['free_trims_remaining'],3)
        for r in [self.signup(2,2,'b','ab@gmail.com'),self.signup(3,1,'c'),self.signup(4,3,'a')]:
            self.assertEqual(r.json['user']['free_trims_remaining'],0)
        self.assertEqual(self.signup(5,1,'a').status_code,200)
        self.assertEqual(self.signup(6,1,'e').status_code,429)
        self.assertEqual(self.signup(7,5,'a').status_code,429)
        with patch.object(a,'now',return_value=a.now()+86401):
            self.assertEqual(self.signup(8,1,'a').json['user']['free_trims_remaining'],0)
        with patch.object(a,'now',return_value=a.now()+32*86400):
            self.assertEqual(self.signup(9,1,'a').json['user']['free_trims_remaining'],3)

    def test_duration_and_no_midnight_refill(self):
        with self.app.app_context(),a.db() as c:
            c.execute('UPDATE users SET quota_day=0,free_trims_remaining=0 WHERE id=2')
        self.assertEqual(post(self.user,'account/begin').status_code,402)
        for choice in ('14','30','365','custom','lifetime','free'):
            r=post(self.admin,'admin/user',id=2,op='plan',duration=choice,days=90)
            self.assertEqual(r.status_code,200)
            u=self.user.get('/api/account/me').json['user']
            if choice=='free':
                self.assertFalse(u['pro'])
            elif choice=='lifetime':
                self.assertTrue(u['lifetime'])
            else:
                self.assertAlmostEqual(u['plan_expires_at']-a.now(),86400*int('90' if choice=='custom' else choice),delta=2)
        self.assertEqual(post(self.admin,'admin/user',id=2,op='plan',duration='custom',days=0).status_code,400)

