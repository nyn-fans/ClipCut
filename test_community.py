import json
import re
import unittest
import xml.etree.ElementTree as ET

import accounts
import test_accounts as base
from test_accounts import post, USER
from app import app as site


class CommunityTests(unittest.TestCase):
    def setUp(self):
        base.Accounts.setUp(self)

    def test_submission_and_moderation(self):
        data=dict(rating=5,comment='<img src=x onerror=alert(1)>',username='Noyan',is_pro=True)
        self.assertEqual(post(self.app.test_client(),'reviews',**data).status_code,401)
        self.assertEqual(post(self.user,'reviews',**data).status_code,201)
        self.assertEqual(post(self.user,'reviews',**data).status_code,409)
        block=self.user.get('/api/reviews').json
        r=block['items'][0]
        self.assertEqual(r['username'],USER['username'])
        self.assertFalse(r['is_pro'])
        self.assertTrue(block['submitted'])
        self.assertNotIn('user_id',r)
        self.assertEqual(block['average'],5)
        self.assertEqual(post(self.user,'admin/reviews/delete',id=r['id']).status_code,403)
        base.Accounts.setup_admin(self)
        self.assertEqual(post(self.admin,'reviews',rating=2,comment='İyi').status_code,201)
        result=self.user.get('/api/reviews').json
        self.assertEqual(result['average'],3.5)
        self.assertTrue(result['items'][0]['is_pro'])
        self.assertEqual(post(self.admin,'admin/reviews/delete',id=r['id']).status_code,200)
        self.assertEqual(self.user.get('/api/reviews').json['total'],1)

    def test_limits(self):
        for rating,comment in [(0,'a'),(6,'a'),(True,'a'),(2,' '),(5,'x'*301)]:
            self.assertEqual(post(self.user,'reviews',rating=rating,comment=comment).status_code,400)
        self.assertEqual(post(self.user,'reviews',rating=3,comment='abc').status_code,429)

    def test_account_delete(self):
        self.assertEqual(post(self.user,'reviews',rating=1,comment='a'*300).status_code,201)
        with self.app.app_context(),accounts.db() as c:
            c.execute("DELETE FROM users WHERE username=?",(USER['username'],))
        self.assertEqual(self.user.get('/api/reviews').json['total'],0)

    def test_search_files(self):
        c=site.test_client()
        rules=c.get('/robots.txt').text
        for line in ('User-agent: *','Disallow: /api/','Disallow: /nyn','Sitemap: https://clip-cut.xyz/sitemap.xml'):
            self.assertIn(line,rules)
        xml=ET.fromstring(c.get('/sitemap.xml').data)
        self.assertEqual(xml.findtext('.//{*}loc'),'https://clip-cut.xyz/')
        page=c.get('/').text
        graph=json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>',page)[1])['@graph']
        self.assertEqual([s['@type'] for s in graph],['SoftwareApplication','FAQPage'])
        for item in graph[1]['mainEntity']:
            self.assertIn('<summary>'+item['name']+'</summary>',page)
            self.assertIn('<p>'+item['acceptedAnswer']['text']+'</p>',page)
