"""Offline security contract checks. DNS and mail delivery are not contacted."""
import unittest
from unittest.mock import patch
import tempfile
from pathlib import Path
import accounts
import app
import db
import media_guard
import test_accounts as base


class MediaPolicy(unittest.TestCase):
    def test_public_only(self):
        for address in ('127.0.0.1','10.0.0.1','172.16.0.1','192.168.0.1','169.254.0.1',
                        '::1','fe80::1','fc00::1','::ffff:127.0.0.1','0.0.0.0','224.0.0.1'):
            self.assertFalse(media_guard.public_ip(address))
        with patch.object(media_guard,'addresses',return_value={'8.8.8.8','::1'}):
            with self.assertRaises(media_guard.UnsafeMedia):
                media_guard.check('https://media.example.org/file.mp4')
        with patch.object(media_guard,'addresses',return_value={'8.8.8.8'}):
            self.assertEqual(media_guard.check('https://media.example.org/').scheme,'https')

    def test_input_types(self):
        for value in ('file:///x','ftp://example.org','gopher://example.org','https://localhost/',
                      'https://10.0.0.1','https://[::1]/','https://user@example.org'):
            with self.assertRaises(media_guard.UnsafeMedia):
                media_guard.endpoint(value)
        for start,end in [(True,3),(0,float('inf')),(-1,2),(0,'3'),(1,1)]:
            self.assertFalse(app.valid_interval(start,end))
        self.assertTrue(app.valid_interval(0,1.5))

    def test_headers(self):
        for path in ('/','/nyn','/robots.txt','/api/account/me','/missing'):
            with app.app.test_client().get(path) as r:
                self.assertEqual(r.headers['X-Content-Type-Options'],'nosniff')
                self.assertEqual(r.headers['X-Frame-Options'],'SAMEORIGIN')
                self.assertEqual(r.headers['Referrer-Policy'],'strict-origin-when-cross-origin')

    def test_sqlite(self):
        with tempfile.TemporaryDirectory() as tmp:
            c=db.connect(Path(tmp)/'state.db')
            try:
                self.assertEqual(c.execute('PRAGMA trusted_schema').fetchone()[0],0)
                self.assertEqual(c.execute('PRAGMA foreign_keys').fetchone()[0],1)
                self.assertEqual(c.execute('PRAGMA journal_mode').fetchone()[0],'wal')
            finally:
                c.close()


class AuthPolicy(unittest.TestCase):
    setUp=base.Accounts.setUp

    def test_secure_cookie(self):
        client=self.app.test_client()
        r=client.post('/api/account/login',base_url='https://clip-cut.xyz',headers=base.H,
                      json=dict(login=base.USER['username'],password=base.USER['password']))
        self.assertEqual(r.status_code,200)
        for attr in ('Secure','HttpOnly','SameSite=Lax'):
            self.assertIn(attr,r.headers['Set-Cookie'])
        for key in ('session_digest','password_hash','brevo_api_key','nowpayments_ipn_secret','smtp_pass'):
            self.assertNotIn(key,r.text)

    def test_shared_window(self):
        with self.app.test_request_context('/',environ_base={'REMOTE_ADDR':'192.0.2.1'}):
            accounts.account_limit('example','member',1)
        with self.app.test_request_context('/',environ_base={'REMOTE_ADDR':'192.0.2.2'}):
            with self.assertRaises(accounts.Problem) as caught:
                accounts.account_limit('example','member',1)
            self.assertEqual(caught.exception.status,429)
            with patch.object(accounts,'now',return_value=accounts.now()+301):
                accounts.account_limit('example','member',1)

    def test_admin_boundary(self):
        self.assertEqual(self.user.get('/api/admin').status_code,403)
        self.assertEqual(base.post(self.user,'admin/settings').status_code,403)
        self.assertEqual(base.post(self.user,'admin/reviews/delete',id=1).status_code,403)
        self.assertNotIn('id="options"',self.user.get('/nyn').text)

    def test_password_reset_origin(self):
        self.app.config['PUBLIC_ORIGIN']='https://clip-cut.xyz'
        with self.app.test_request_context('/',base_url='https://example.org'):
            self.assertEqual(accounts.reset_origin({'public_url':''}),'https://clip-cut.xyz')
