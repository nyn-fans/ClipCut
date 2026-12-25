import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
import app, db, engine, diagnostics


class RuntimeTests(unittest.TestCase):
    def test_wal_reader_during_write(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/'test.db'
            writer = db.connect(path)
            try:
                writer.execute('create table t(x)')
                writer.execute('insert into t values (1)')
                reader = db.connect(path)
                try:
                    for conn in (writer,reader):
                        for key,value in [('journal_mode','wal'),('synchronous',1),('busy_timeout',5000),('foreign_keys',1)]:
                            self.assertEqual(conn.execute('pragma '+key).fetchone()[0],value)
                    self.assertEqual(reader.execute('select count(*) from t').fetchone()[0],0)
                finally:
                    reader.close()
            finally:
                writer.close()

    def test_worker_reserve(self):
        gate=threading.BoundedSemaphore(1)
        entered=threading.Event()
        release=threading.Event()
        def slow(url):
            entered.set()
            release.wait(4)
            return dict(url=url,heights=[1080],duration=30)
        def lookup():
            return app.app.test_client().post('/api/resolve',json={'url':'https://www.youtube.com/watch?v=abcdefghijk'})
        with patch.object(app,'media_capacity',gate), patch.object(engine.metadata,'resolve',side_effect=slow), ThreadPoolExecutor(1) as pool:
            task=pool.submit(lookup)
            try:
                self.assertTrue(entered.wait(2))
                self.assertEqual(lookup().status_code,503)
                self.assertEqual(app.app.test_client().get('/api/account/me').status_code,200)
            finally:
                release.set()
            self.assertEqual(task.result(3).status_code,200)
            self.assertEqual(lookup().status_code,200)

    def test_errors_are_traceable(self):
        with patch.object(engine.metadata,'resolve',side_effect=RuntimeError('private-example')), self.assertLogs(diagnostics.log,level='ERROR') as captured:
            response=app.app.test_client().post('/api/resolve',json={'url':'https://www.youtube.com/watch?v=abcdefghijk'})
        self.assertEqual(response.status_code,500)
        self.assertIn('Video bilgileri',response.json['error'])
        self.assertIn(response.headers['X-Request-ID'],captured.output[0])
        self.assertIn('Traceback',captured.output[0])
        self.assertNotIn('private-example',response.text)

class OptionalSnow(unittest.TestCase):
    def test_optional_script_and_cache(self):
        with tempfile.TemporaryDirectory() as root:
            script=Path(root).resolve()/'snow'/'snow.js'
            client=app.app.test_client()
            with patch.object(app,'SNOW_FILE',script):
                absent=client.get('/')
                self.assertNotIn('/snow/',absent.text)
                script.parent.mkdir()
                self.assertNotIn('/snow/',client.get('/nyn').text)
                script.write_text('void 0')
                live=client.get('/',headers={'If-None-Match':absent.headers['ETag']})
                self.assertEqual(live.text.count(app.SNOW_TAG),1)
                self.assertIn(app.SNOW_TAG,client.get('/nyn').text)
                with client.get('/snow/snow.js?v=1.5.5') as asset:
                    self.assertEqual(asset.data,b'void 0')
                self.assertEqual(client.get('/snow/app.py').status_code,404)
                script.parent.rename(Path(root)/'disabled')
                off=client.get('/',headers={'If-None-Match':live.headers['ETag']})
                self.assertEqual(off.status_code,200)
                self.assertNotIn('/snow/',off.text)
                self.assertNotIn('/snow/',client.get('/nyn').text)


class SearchConsole(unittest.TestCase):
    def test_verification_file(self):
        with app.app.test_client().get('/google1bd8728b7a9840dd.html') as response:
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.content_type,'text/plain; charset=utf-8')
            self.assertEqual(response.data,b'google-site-verification: google1bd8728b7a9840dd.html')

    def test_optional_verification(self):
        import test_accounts as base
        base.Accounts.setUp(self)
        base.Accounts.setup_admin(self)
        tag='<meta name="google-site-verification"'
        with patch.dict(app.app.config,DATABASE=self.app.config['DATABASE']):
            client=app.app.test_client()
            original=client.get('/')
            self.assertNotIn(tag,original.text)
            def save(code,actor=self.admin):
                return base.post(actor,'admin/settings',google_site_verification=code)
            self.assertEqual(save('no',self.user).status_code,403)
            self.assertEqual(save('"><script>').status_code,400)
            self.assertEqual(save('test_GSC-123').status_code,200)
            page=client.get('/',headers={'If-None-Match':original.headers['ETag']})
            self.assertEqual(page.status_code,200)
            self.assertIn(tag+' content="test_GSC-123">',page.text.split('</head>')[0])
            self.assertEqual(page.text.count(tag),1)
            self.assertEqual(save('').status_code,200)
            self.assertEqual(client.get('/').data,original.data)
