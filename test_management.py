import unittest,os
from unittest.mock import patch
from flask import Flask
import accounts as a
from test_accounts import post,USER
import test_accounts

class Management(unittest.TestCase):
    setUp=test_accounts.Accounts.setUp
    setup_admin=test_accounts.Accounts.setup_admin

    def login(self):
        return post(self.user,'account/login',login=USER['email'],password=USER['password'])

    def update(self,**values):
        d=dict(id=2,op='edit',username='test_1',full_name='Edited',email=USER['email'],
               role='user',plan='free',is_banned=0,free_trims_remaining=8)
        d.update(values)
        return post(self.admin,'admin/user',**d)

    def summary(self):
        return self.admin.get('/api/admin').json

    def test_password_boundary(self):
        self.setup_admin()
        self.assertEqual(self.update(new_password='1234567').status_code,400)
        self.assertEqual(self.update(new_password='12345678').status_code,200)

    def test_edit(self):
        self.setup_admin()
        self.assertEqual(self.update(username='Noyan').status_code,409)
        self.assertEqual(self.update(email='clipcutsupport@gmail.com').status_code,409)
        self.assertEqual(self.update(new_password='short').status_code,400)
        until=a.now()+20000
        self.assertEqual(self.update(plan='pass_24h',plan_expires_at=until,new_password='').status_code,200)
        u=self.login().json['user']
        self.assertEqual((u['plan_expires_at'],u['free_trims_remaining'],u['full_name']),(until,8,'Edited'))
        self.assertEqual(self.update(role='admin',new_password='replacement pass',username='tester',email='edited@example.org').status_code,200)
        self.assertIsNone(self.user.get('/api/account/me').json['user'])
        self.assertEqual(self.login().status_code,401)
        self.assertEqual(post(self.user,'account/login',login='tester',password='replacement pass').status_code,200)
        self.assertEqual(self.user.get('/api/admin').status_code,200)
        self.assertEqual(self.update(role='user',is_banned=1).status_code,200)
        self.assertEqual(self.user.get('/api/admin').status_code,401)
        self.assertEqual(self.update(id=1,role='user').status_code,400)
        self.assertEqual(self.update(id=1,role='admin',is_banned=1).status_code,400)
        self.assertEqual(post(self.user,'admin/user',op='edit',id=1).status_code,401)

    def test_delete_and_restart(self):
        self.setup_admin()
        self.assertEqual(post(self.user,'account/promo',code='CLIPCUTPRO').status_code,200)
        self.assertEqual(post(self.admin,'admin/promo',code='CLIPCUTPRO',op='delete').status_code,200)
        self.assertTrue(self.user.get('/api/account/me').json['user']['pro'])
        with patch.dict(os.environ,CLIPCUT_DB=self.app.config['DATABASE']):
            a.install(Flask('restart'))
        self.assertEqual(self.summary()['codes'],[])
        with self.app.app_context():
            self.assertEqual(a.one('SELECT COUNT(*) FROM claims')[0],0)
            self.assertIsNone(a.one('PRAGMA foreign_key_check'))

    def test_expiry_and_limit(self):
        self.setup_admin()
        def promo(**kw):
            return post(self.admin,'admin/promo',code='DEMO',**kw)
        self.assertEqual(promo(plan_type='pro_yearly',max_uses=5,expires_at=a.now()-1).status_code,200)
        self.assertEqual(self.summary()['kpis'][-1],1)
        self.assertEqual(post(self.user,'account/promo',code='DEMO').status_code,400)
        self.assertEqual(promo(op='edit',plan_type='pass_24h',max_uses=1,expires_at=a.now()+1000).status_code,200)
        self.assertEqual(self.summary()['kpis'][-1],2)
        promo(toggle=True)
        self.assertEqual(post(self.user,'account/promo',code='DEMO').status_code,400)
        promo(toggle=True)
        self.assertEqual(post(self.user,'account/promo',code='DEMO').json['user']['plan'],'pass_24h')
        self.assertEqual(self.summary()['kpis'][-1],1)
        self.assertEqual(promo(op='edit',plan_type='pro_yearly',max_uses=3).status_code,200)
        self.assertEqual(self.summary()['codes'][0]['uses_count'],1)
        self.assertEqual(self.user.get('/api/account/me').json['user']['plan'],'pass_24h')

    def test_metrics(self):
        self.setup_admin()
        self.update(free_trims_remaining=10)
        for i,platform in enumerate(a.PLATFORMS+('Yerel','Örnek')):
            t=post(self.user,'account/begin').json['ticket']
            clip=dict(platform=platform,format=a.FORMATS[i%4],resolution=2160,duration=2.75)
            self.assertEqual(post(self.user,'account/finish',ticket=t,clip=clip,success=i<8).status_code,200)
        d=self.admin.get('/api/admin?live=1').json
        self.assertNotIn('settings',d)
        self.assertEqual(d['kpis'],[2,1,1,2,8,8,1])
        self.assertEqual(d['formats'],dict.fromkeys(a.FORMATS,2))
        self.assertEqual(d['platforms'],dict.fromkeys(a.PLATFORMS,1))
        self.assertEqual(len(d['clips']),8)
        for r in d['clips']:
            self.assertEqual(r['resolution'],None if r['format'] in ('MP3','M4A') else 2160)
            self.assertEqual(r['duration'],2.75)
        post(self.admin,'admin/user',id=2,op='delete')
        self.assertIsNone(self.summary()['clips'][0]['username'])
        self.assertEqual(self.summary()['kpis'][4],8)

    def test_permanent_delete(self):
        self.setup_admin()
        self.assertEqual(post(self.admin,'admin/user',id=1,op='delete').status_code,400)
        self.assertEqual(post(self.user,'account/promo',code='CLIPCUTPRO').status_code,200)
        self.assertEqual(post(self.user,'account/begin').status_code,200)
        with self.app.app_context(),a.db() as c:
            c.execute("INSERT INTO password_resets(token,user_id,expires_at) VALUES('sample',2,?)",(a.now()+1000,))
            c.execute("INSERT INTO invoices(order_id,plan,amount,created_at,user_id) VALUES('sample','day',299,1,2)")
            c.execute("INSERT INTO payments(mode,order_id,user_id) VALUES('sandbox','order-test',2)")
        r=post(self.admin,'admin/user',id=2,op='delete')
        self.assertEqual(r.status_code,200,r.json)
        with self.app.app_context(),a.db() as c:
            self.assertIsNone(a.one('SELECT id FROM users WHERE id=2'))
            for table in ('sessions','password_resets','jobs','claims','invoices','payments','activity','trim_logs'):
                self.assertIsNone(a.one(f'SELECT 1 FROM {table} WHERE user_id=2'),table)
            self.assertTrue(a.one("SELECT 1 FROM payments WHERE order_id='order-test'"))
            self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(),[])
