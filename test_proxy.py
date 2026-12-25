import unittest
from flask import request
from unittest.mock import patch
import app, accounts

class Production(unittest.TestCase):
    def test_single_proxy(self):
        with patch.object(accounts,'trusted_proxy','127.0.0.1'), app.app.test_client() as client:
            for peer,expected in [('127.0.0.1','https://clip-cut.xyz/'),('192.0.2.1','http://localhost:9000/')]:
                r=client.get('/',base_url='http://localhost:9000',environ_base={'REMOTE_ADDR':peer},
                    headers={'X-Forwarded-Host':'clip-cut.xyz','X-Forwarded-Proto':'https','X-Forwarded-For':'192.0.2.2'})
                self.assertEqual(r.status_code,200)
                self.assertEqual(request.host_url,expected)
                self.assertEqual(request.remote_addr,'192.0.2.2' if peer=='127.0.0.1' else peer)
                r.close()
