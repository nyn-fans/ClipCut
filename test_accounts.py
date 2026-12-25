import tempfile, unittest, os
from flask import Flask
from pathlib import Path
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
import accounts as a

H={'X-ClipCut':'studio'}
USER=dict(username='test_1',email='test@example.com',full_name='Test Üye',password='sample pass 1',confirm_password='sample pass 1')
ADMIN=dict(login='Noyan',password='fixture-only-admin',admin=True)
def post(c,path,**data):
    if path=='account/register':data.setdefault('hw_fingerprint','1'*64)
    return c.post('/api/'+path,headers=H,json=data)

class Accounts(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.app=Flask(__name__)
        self.app.testing=True
        with patch.dict(os.environ,CLIPCUT_DB=str(Path(tmp.name)/'test.db')):
            with patch.object(a,'initial_password',return_value=ADMIN['password']):
                a.install(self.app)
        self.enterContext(patch.object(a,'limits',{}))
        self.app.add_url_rule('/probe/<mode>',view_func=lambda mode: (
            a.authorize_media(a.request.args['url'],mode=='direct') or 'ok'),methods=['POST'])
        self.user=self.app.test_client()
        self.admin=self.app.test_client()
        self.assertEqual(post(self.user,'account/register',**USER).json['user']['free_trims_remaining'],3)

    def setup_admin(self):
        self.assertEqual(post(self.admin,'account/login',**ADMIN).status_code,428)
        self.assertEqual(post(self.admin,'account/login',**ADMIN,new_password='changed sample 1').json['user']['role'],'admin')

    def test_password_boundary(self):
        for password,status in [('1234567',400),('12345678',200)]:
            data=dict(USER,username='boundary',email='other@example.org',password=password,confirm_password=password)
            self.assertEqual(post(self.app.test_client(),'account/register',**data).status_code,status)

    def test_signup_without_name(self):
        client=self.app.test_client()
        data=dict(username='newacct',email='newacct@example.org',password='Example8')
        for args in ({},{'confirm_password':'Example9'},{'confirm_password':'1234567'}):
            response=post(client,'account/register',**data,**args)
            self.assertEqual(response.status_code,400)
            self.assertIn('eşleşmiyor' if args.get('confirm_password')=='Example9' else 'en az 8 karakter',response.json['error'])
        response=post(client,'account/register',**data,confirm_password=data['password'])
        self.assertEqual(response.json['user']['full_name'],'')

    def test_access(self):
        self.assertEqual(self.user.get('/api/admin').status_code,403)
        self.assertEqual(self.admin.get('/api/admin').status_code,401)
        self.assertEqual(self.user.post('/api/account/logout',json={}).status_code,403)
        self.assertIn('Yönetici girişi',self.user.get('/nyn').text)
        self.assertEqual(self.admin.post('/api/account/login',json=ADMIN,headers=H,environ_base={'REMOTE_ADDR':'192.0.2.1'}).status_code,403)
        self.setup_admin()
        self.assertIn('Stüdyo özeti',self.admin.get('/nyn').text)
        self.assertEqual(post(self.admin,'admin/user',id=1,op='delete').status_code,400)
        post(self.user,'account/logout')
        for key in ['TEST_1','TEST@example.com']:
            self.assertEqual(post(self.user,'account/login',login=key,password=USER['password']).status_code,200)
        self.assertEqual(post(self.user,'account/register',**USER).status_code,409)
        self.assertEqual(post(self.user,'account/password',password=USER['password'],new_password='new test sample').status_code,200)
        self.assertEqual(post(self.user,'account/login',login='test_1',password=USER['password']).status_code,401)

    def test_token(self):
        def request_token():
            with patch('builtins.print') as out:
                r=post(self.user,'account/forgot',email=USER['email'])
                self.assertIn('CMD',r.json['message'])
                return out.call_args.args[-1].split('#')[1]
        token=request_token()
        with self.app.app_context():
            self.assertNotEqual(token,a.one('select token from password_resets')[0])
        self.assertEqual(post(self.user,'account/reset',token=token,password='1234567').status_code,400)
        args=dict(token=token,password='abcdefgh')
        with patch.object(a,'now',return_value=a.now()+1801):
            self.assertEqual(post(self.user,'account/reset',**args).status_code,400)
        self.assertEqual(post(self.user,'account/reset',**args).status_code,200)
        self.assertIsNone(self.user.get('/api/account/me').json['user'])
        self.assertEqual(post(self.user,'account/reset',**args).status_code,400)
        self.assertEqual(post(self.user,'account/login',login=USER['email'],password=args['password']).status_code,200)

    def test_mgmt(self):
        self.setup_admin()
        self.assertEqual(len(self.admin.get('/api/admin?q=test').json['users']),1)
        def edit(op,**kw):
            return post(self.admin,'admin/user',id=2,op=op,**kw)
        edit('quota',value=7)
        edit('plan')
        u=self.user.get('/api/account/me').json['user']
        self.assertTrue(u['pro'])
        self.assertEqual(u['free_trims_remaining'],7)
        edit('plan')
        self.assertFalse(self.user.get('/api/account/me').json['user']['pro'])
        edit('ban')
        self.assertEqual(post(self.user,'account/begin').status_code,401)
        edit('ban')
        self.assertIsNone(self.user.get('/api/account/me').json['user'])
        edit('delete')
        self.assertFalse(self.admin.get('/api/admin?q=test').json['users'])

    def test_promo(self):
        self.setup_admin()
        self.assertEqual(post(self.admin,'admin/promo',code='TRY',max_uses=1,plan_type='pass_24h').status_code,200)
        self.assertTrue(post(self.user,'account/promo',code='try').json['user']['pro'])
        with patch.object(a,'now',return_value=a.now()+86401):
            post(self.user,'account/login',login=USER['username'],password=USER['password'])
            self.assertEqual(post(self.user,'account/promo',code='TRY').status_code,400)
            self.assertEqual(post(self.user,'account/promo',code='CLIPCUTPRO').json['user']['plan'],'pro_yearly')
        post(self.admin,'account/login',login='Noyan',password='changed sample 1')
        self.assertEqual(post(self.admin,'admin/promo',toggle=True,code='TRY').status_code,200)
        self.assertEqual(self.admin.get('/api/admin').json['codes'][0]['is_active'],0)

    def test_settings(self):
        self.setup_admin()
        data=dict(email_method='smtp',smtp_host='mail.example.com',smtp_user='user',smtp_pass='SecretForTest',smtp_port=587,
                  smtp_from='user@example.com',ad_client='ca-pub-0123456789012345',ad_top='123',ad_bottom='456',free_trims_default=8)
        self.assertEqual(post(self.admin,'admin/settings',**data).status_code,200)
        self.assertNotIn(data['smtp_pass'],self.admin.get('/api/admin').text)
        self.assertNotIn(data['smtp_pass'],self.user.get('/api/account/me').text)
        with patch.object(a.smtplib,'SMTP') as client:
            self.assertEqual(post(self.admin,'admin/test',to='test@example.com').status_code,200)
            smtp=client.return_value.__enter__.return_value
            smtp.starttls.assert_called_once()
            smtp.send_message.assert_called_once()
        with patch.object(a.pool,'submit') as submit:
            post(self.user,'account/forgot',email=USER['email'])
            self.assertIn('/yeni-sifre#',submit.call_args.args[-1])

    def test_concurrent(self):
        cookie=self.user.get_cookie(a.cookie).value
        def reserve(_):
            client=self.app.test_client()
            client.set_cookie(a.cookie,cookie)
            return post(client,'account/begin')
        with ThreadPoolExecutor(max_workers=6) as pool:
            responses=list(pool.map(reserve,range(6)))
        tickets=[r.json['ticket'] for r in responses if r.status_code==200]
        self.assertEqual(len(tickets),3)
        for i,t in enumerate(tickets):
            self.assertEqual(post(self.user,'account/finish',ticket=t,success=i!=0).status_code,200)
            self.assertEqual(post(self.user,'account/finish',ticket=t,success=True).status_code,400)
        self.assertEqual(self.user.get('/api/account/me').json['user']['free_trims_remaining'],1)
        self.setup_admin()
        self.assertEqual(self.admin.get('/api/admin').json['stats'],[2,1,2,2])



    def test_export_tickets(self):
        ticket=post(self.user,'account/begin').json['ticket']
        def probe(mode='direct',url='a'):
            return self.user.post('/probe/'+mode+'?url='+url,headers={'X-Export':ticket}).status_code
        self.assertEqual(probe(),200)
        self.assertEqual(probe(),403)
        self.assertEqual(probe('range','b'),403)
        self.assertEqual(probe('range'),200)
        self.assertEqual(probe('range'),403)
        post(self.user,'account/finish',ticket=ticket,success=False)
        self.assertEqual(probe('range'),403)
