"""Exercise Flask in-process via the Playwright fixture, without network access."""
import os,sys,tempfile,json,base64,contextlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as root:
    os.environ.update(CLIPCUT_DB=str(Path(root)/'test.db'),CLIPCUT_URL='http://localhost:9000')
    from unittest.mock import patch
    with contextlib.redirect_stdout(sys.stderr), patch('accounts.initial_password',return_value='fixture-only-admin'):
        from app import app
    if os.getenv('TEST_MAIL')=='1':
        import accounts as a
        from werkzeug.security import generate_password_hash
        with app.app_context(),a.db() as database:
            database.execute("UPDATE site_settings SET brevo_api_key='xkeysib-test'")
            database.execute("UPDATE users SET initial=0,password_hash=?",(generate_password_hash('only a fixture'),))
        a.secrets.randbelow=lambda n:12345
        a.post_brevo=lambda *args:None
    c=app.test_client()
    for mode in ('range','direct'):
        assert c.post('/api/'+mode,json={'url':'https://www.youtube.com/watch?v=abcdefghijk'}).status_code==401
    for line in sys.stdin:
        d=json.loads(line)
        with contextlib.redirect_stdout(sys.stderr):
            with c.open(d['path'],method=d['method'],data=d['data'],headers=d['headers']) as r:
                result=dict(status=r.status_code,contentType=r.content_type,body=base64.b64encode(r.data).decode())
        print(json.dumps(result),flush=True)
