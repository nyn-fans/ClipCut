import unittest
from unittest.mock import patch
import accounts as a
import test_accounts as base
from test_accounts import post, USER

class Brevo(unittest.TestCase):
    def setUp(self):
        base.Accounts.setUp(self)
        base.Accounts.setup_admin(self)
        self.http=self.enterContext(patch.object(a.requests,'post'))
        self.http.return_value.status_code=201
        self.smtp=self.enterContext(patch.object(a.smtplib,'SMTP'))
        self.key='xkeysib-example-only'

    def save(self,**kw):
        r=post(self.admin,'admin/settings',**kw)
        self.assertEqual(r.status_code,200,r.json)

    def config(self):
        r=self.admin.get('/api/admin')
        self.assertNotIn(self.key,r.text)
        return r.json['settings']

    def test_delivery(self):
        s=self.config()
        self.assertEqual((s['email_method'],s['sender_name'],s['brevo_from']),('brevo','ClipCut','clipcutsupport@gmail.com'))
        self.save(brevo_api_key=self.key)
        self.save(free_trims_default=4)
        self.assertEqual(self.config()['brevo_key_kind'],'api')
        self.assertEqual(post(self.admin,'admin/test',to=USER['email']).status_code,200)
        args=self.http.call_args
        self.assertEqual(args.args[0],'https://api.brevo.com/v3/smtp/email')
        self.assertFalse(args.kwargs['allow_redirects'])
        self.assertEqual(args.kwargs['headers']['api-key'],self.key)
        data=args.kwargs['json']
        self.assertEqual(data['sender'],dict(name='ClipCut',email=s['brevo_from']))
        self.assertEqual(data['to'],[{'email':USER['email']}])
        self.assertIn('Brevo',data['subject'])
        with patch.object(a.pool,'submit',side_effect=lambda fn,*args:fn(*args)):
            post(self.user,'account/forgot',email=USER['email'])
        self.assertEqual(self.http.call_count,2)
        body=self.http.call_args.kwargs['json']['htmlContent']
        self.assertIn('/yeni-sifre#',body)
        self.assertIn('30 dakika',body)
        self.smtp.assert_not_called()

    def test_wrong_key(self):
        self.save(brevo_api_key='xsmtpsib-dummy')
        self.assertEqual(self.config()['brevo_key_kind'],'smtp')
        self.assertIn('xkeysib-',post(self.admin,'admin/test').json['error'])
        self.assertNotIn('xsmtpsib-dummy',self.admin.get('/api/admin').text)
        self.save(clear_brevo=True)
        self.assertEqual(self.config()['brevo_key_kind'],'empty')
        self.http.assert_not_called()

    def test_failures(self):
        self.save(brevo_api_key=self.key)
        for status in (301,400,401,403,429,500):
            self.http.return_value.status_code=status
            r=post(self.admin,'admin/test')
            self.assertEqual(r.status_code,502)
            self.assertIn(str(status),r.json['error'])
        self.http.side_effect=a.requests.Timeout()
        self.assertEqual(post(self.admin,'admin/test').status_code,502)
        self.smtp.assert_not_called()

    def test_switch(self):
        self.save(email_method='smtp',smtp_host='mail.example.org',smtp_pass='dummy',
                  smtp_from='sender@example.org',smtp_user='test')
        self.save(email_method='brevo',brevo_api_key=self.key)
        self.save(email_method='smtp')
        self.assertEqual(post(self.admin,'admin/test').status_code,200)
        self.smtp.return_value.__enter__.return_value.login.assert_called_once_with('test','dummy')
        self.http.assert_not_called()
        self.assertEqual(self.config()['brevo_key_kind'],'api')
        self.assertEqual(post(self.user,'admin/settings',email_method='brevo').status_code,403)


    def test_reset_public_url(self):
        self.save(brevo_api_key=self.key, public_url='https://Studio.Example.org/')
        self.save(free_trims_default=7)
        self.assertEqual(self.config()['public_url'], 'https://studio.example.org')
        for bad in ('javascript:abc','https://user@domain.com','https://example.org/path',
                    'https://foo.bar#token','http://server:70000','http://[bad'):
            self.assertEqual(post(self.admin,'admin/settings',public_url=bad).status_code,400)
        self.assertIn('name="public_url"', self.admin.get('/nyn').text)
        with patch.object(a.pool,'submit') as queue:
            post(self.user,'account/forgot',email=USER['email'])
            self.assertTrue(queue.call_args.args[-1].startswith('https://studio.example.org/yeni-sifre#'))
        self.save(public_url='')
        self.assertEqual(self.config()['public_url'], '')

    def test_reset_request_origin(self):
        self.save(brevo_api_key=self.key)
        proxy={'X-Forwarded-Proto':'https','X-Forwarded-Host':'studio.example.org:8443'}
        direct='http://203.0.113.10:9000'
        with patch.object(a.pool,'submit') as queue, patch.object(a,'trusted_proxy','127.0.0.1'):
            for base,addr,headers,expected in [
                (direct,'192.0.2.1',{},direct),
                ('https://video.example.org','192.0.2.1',{},'https://video.example.org'),
                ('http://localhost:9000','127.0.0.1',proxy,'https://studio.example.org:8443'),
                (direct,'192.0.2.1',proxy,direct),
                ('http://localhost:9000','127.0.0.1',{},'http://localhost:9000')]:
                queue.reset_mock()
                result=self.user.post('/api/account/forgot',json={'email':USER['email']},
                    headers={**{'X-ClipCut':'studio'},**headers},base_url=base,environ_base={'REMOTE_ADDR':addr})
                self.assertEqual(result.status_code,200)
                self.assertTrue(queue.call_args.args[-1].startswith(expected+'/yeni-sifre#'))
