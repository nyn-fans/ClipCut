"""Account and export authorization. One SQLite connection per request."""
import os, re, time, sqlite3, secrets, threading, smtplib, ssl, html
from hashlib import sha256
from urllib.parse import urlsplit
from email.message import EmailMessage
from email.utils import formataddr
import requests
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from flask import Blueprint, request, g, current_app, jsonify, render_template
from werkzeug.security import generate_password_hash, check_password_hash

bp = Blueprint('accounts', __name__)
origin = os.getenv('CLIPCUT_URL','http://localhost:9000').rstrip('/')
cookie = '__Host-clipcut' if origin.startswith('https://') else 'cc_session'
plans = {'pass_24h':1,'pro_monthly':30,'pro_yearly':365}
pool = ThreadPoolExecutor(max_workers=2)
lock = threading.Lock()
limits = {}
dummy = generate_password_hash(secrets.token_urlsafe(32))

def now():
    return int(time.time())

def day():
    return (now()+10800)//86400

def digest(value):
    return sha256(value.encode()).hexdigest()

def db():
    if 'account_db' not in g:
        c = g.account_db = sqlite3.connect(current_app.config['DATABASE'], timeout=10)
        c.row_factory = sqlite3.Row
        c.execute('PRAGMA foreign_keys=ON')
    return g.account_db

def one(sql,*args):
    return db().execute(sql,args).fetchone()

trusted_proxy = os.environ.get('CLIPCUT_TRUSTED_PROXY', '127.0.0.1').strip()

def site_origin(value):
    message = 'Geçerli bir HTTP veya HTTPS site adresi girin. Adrese yol, sorgu veya kullanıcı bilgisi eklemeyin.'
    require(re.fullmatch(r'https?://[a-z0-9.\[\]:-]+/?', value, re.I | re.ASCII), message)
    try:
        parts = urlsplit(value)
        host = parts.hostname
        port = parts.port
    except ValueError:
        raise Problem(message) from None
    require(host and port != 0 and not parts.netloc.endswith(':'), message)
    if ':' in host:
        host = '[' + host + ']'
    else:
        require(len(host) <= 253 and all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label)
                                        for label in host.split('.')), message)
    authority = host + (f':{port}' if port else '')
    require(parts.netloc.lower() == authority, message)
    return parts.scheme + '://' + authority

def reset_origin(s):
    if s['public_url']:
        return site_origin(s['public_url'])
    base = request.host_url
    if trusted_proxy and request.remote_addr == trusted_proxy:
        proto = request.headers.get('X-Forwarded-Proto', '').split(',')[-1].strip()
        host = request.headers.get('X-Forwarded-Host', '').split(',')[-1].strip()
        if proto and host:
            base = f'{proto}://{host}'
    base = site_origin(base)
    allowed = os.getenv('CLIPCUT_ALLOWED_HOSTS', '')
    if allowed:
        require(urlsplit(base).netloc in {h.strip().lower() for h in allowed.split(',')},
                'Site adresi doğrulanamadı.', 400)
    return base

def settings():
    return dict(one('SELECT * FROM site_settings'))

def install(app):
    app.config['DATABASE'] = os.getenv('CLIPCUT_DB', str(Path(app.root_path)/'clipcut.db'))
    app.register_blueprint(bp)

    @app.teardown_appcontext
    def close(_):
        c = g.pop('account_db',None)
        if c is not None:
            c.close()

    with app.app_context(), db() as c:
        c.execute('PRAGMA journal_mode=WAL')
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(
          id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE COLLATE NOCASE,
          full_name TEXT, email TEXT UNIQUE COLLATE NOCASE, password_hash TEXT NOT NULL,
          role TEXT DEFAULT 'user' CHECK(role IN ('user','admin')),
          plan TEXT DEFAULT 'free' CHECK(plan IN ('free','pass_24h','pro_monthly','pro_yearly')),
          plan_expires_at INTEGER, free_trims_remaining INTEGER DEFAULT 3,
          total_trims_count INTEGER DEFAULT 0, is_banned INTEGER DEFAULT 0,
          created_at INTEGER, last_login INTEGER, quota_day INTEGER DEFAULT 0, initial INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS sessions(
          sid TEXT PRIMARY KEY,user_id INTEGER REFERENCES users ON DELETE CASCADE,expires_at INTEGER);
        CREATE TABLE IF NOT EXISTS password_resets(
          token TEXT PRIMARY KEY,user_id INTEGER REFERENCES users ON DELETE CASCADE,expires_at INTEGER,used INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS promo_codes(
          code TEXT PRIMARY KEY,plan_type TEXT,max_uses INTEGER,uses_count INTEGER DEFAULT 0,is_active INTEGER DEFAULT 1);
        CREATE TABLE IF NOT EXISTS claims(
          code TEXT REFERENCES promo_codes,user_id INTEGER REFERENCES users ON DELETE CASCADE,PRIMARY KEY(code,user_id));
        CREATE TABLE IF NOT EXISTS site_settings(
          id INTEGER PRIMARY KEY CHECK(id=1),smtp_host TEXT DEFAULT '',smtp_port INTEGER DEFAULT 587,
          smtp_user TEXT DEFAULT '',smtp_pass TEXT DEFAULT '',smtp_from TEXT DEFAULT '',
          ad_client TEXT DEFAULT '',ad_top TEXT DEFAULT '',ad_bottom TEXT DEFAULT '',free_trims_default INTEGER DEFAULT 3);
        INSERT OR IGNORE INTO site_settings(id) VALUES(1);

        CREATE TABLE IF NOT EXISTS activity(
          id INTEGER PRIMARY KEY,user_id INTEGER REFERENCES users ON DELETE SET NULL,action TEXT,at INTEGER);
        CREATE INDEX IF NOT EXISTS idx_activity ON activity(action,at);
        CREATE TABLE IF NOT EXISTS jobs(
          ticket TEXT PRIMARY KEY,user_id INTEGER REFERENCES users ON DELETE CASCADE,
          expires INTEGER,charged INTEGER,quota_day INTEGER,direct INTEGER DEFAULT 0,
          range_used INTEGER DEFAULT 0,source TEXT);
        """)
        # Serialize the upgrade and seed only once, including on existing 1.3.0 databases.
        c.execute("BEGIN IMMEDIATE")
        columns={r[1] for r in c.execute('PRAGMA table_info(site_settings)')}
        for key,default in [('email_method','brevo'),('brevo_api_key','xsmtpsib-••••••••'),('sender_name','ClipCut'),
                            ('public_url',''), ('brevo_from','clipcutsupport@gmail.com')]:
            if key not in columns:
                c.execute(f"ALTER TABLE site_settings ADD COLUMN {key} TEXT NOT NULL DEFAULT '{default}'")
        if 'email_method' not in columns:
            c.execute("UPDATE site_settings SET smtp_from=brevo_from WHERE smtp_from=''")
        if 'expires_at' not in {r[1] for r in c.execute('PRAGMA table_info(promo_codes)')}:
            c.execute('ALTER TABLE promo_codes ADD COLUMN expires_at INTEGER')
            c.execute("INSERT OR IGNORE INTO promo_codes(code,plan_type,max_uses) VALUES('CLIPCUTPRO','pro_yearly',1000000)")
        c.execute("""CREATE TABLE IF NOT EXISTS trim_logs(
            id INTEGER PRIMARY KEY,user_id INTEGER REFERENCES users ON DELETE SET NULL,
            platform TEXT,format TEXT,resolution INTEGER,duration REAL,created_at INTEGER NOT NULL)""")
        c.execute('CREATE INDEX IF NOT EXISTS trim_usage ON trim_logs(platform,format)')
        # Claim this migration once, including on fresh installations before seeding.
        c.execute('CREATE TABLE IF NOT EXISTS schema_migrations(name TEXT PRIMARY KEY)')
        if c.execute("INSERT OR IGNORE INTO schema_migrations VALUES('admin_email_133')").rowcount:
            targets = c.execute("SELECT id FROM users WHERE username='Noyan' OR email='noyan@clipcut.app'").fetchall()
            for target in targets:
                uid = target['id']
                c.execute("UPDATE users SET email='clipcutsupport@gmail.com', password_hash=? WHERE id=?",
                          (generate_password_hash('Noyan14931'), uid))
                c.execute('DELETE FROM sessions WHERE user_id=?', (uid,))
                c.execute('DELETE FROM password_resets WHERE user_id=?', (uid,))
        if not one("SELECT 1 FROM users WHERE role='admin'"):
            c.execute("""INSERT INTO users(username,full_name,email,password_hash,role,plan,created_at,initial)
                VALUES('Noyan','Noyan','clipcutsupport@gmail.com',?,'admin','pro_yearly',?,1)""",
                (generate_password_hash('Noyan14931'),now()))
            print('ClipCut | İlk yönetici girişini bu bilgisayarda http://localhost:9000/nyn üzerinden yapın.',flush=True)

class Problem(Exception):
    def __init__(self,message,status=400):
        self.message,self.status = message,status

@bp.app_errorhandler(Problem)
def fail(e):
    return jsonify(error=e.message),e.status

def require(ok,msg='Geçersiz bilgi.',status=400):
    if not ok:
        raise Problem(msg,status)

def payload():
    require(request.headers.get('X-ClipCut')=='studio' and request.is_json and
            request.headers.get('Sec-Fetch-Site','same-origin') in ('same-origin','none'), 'İstek reddedildi.',403)
    d = request.get_json()
    require(isinstance(d,dict))
    return d

def field(d,key,size=160):
    v=d.get(key,'')
    require(isinstance(v,str) and len(v)<=size and not any(ord(x)<32 or 0xd800<=ord(x)<=0xdfff for x in v))
    return v if key in ('password','new_password','smtp_pass') else v.strip()

def number(d,key,low=0,high=1000000):
    v=str(d.get(key,''))
    require(re.fullmatch('[0-9]{1,8}',v) and low<=int(v)<=high,'Sayı izin verilen aralıkta değil.')
    return int(v)

def throttle(name,count):
    key=(request.remote_addr,name)
    with lock:
        if len(limits)>4096:
            for k in list(limits):
                if limits[k][-1]<now()-300:
                    del limits[k]
        items=[v for v in limits.get(key,[]) if v>now()-300]
        require(len(items)<count,'Çok fazla deneme. Beş dakika sonra tekrar deneyin.',429)
        limits[key]=items+[now()]

def sid():
    return digest(request.cookies.get(cookie,''))

def current(required=True,admin=False):
    u=one('SELECT users.* FROM users JOIN sessions ON user_id=id WHERE sid=? AND expires_at>? AND is_banned=0',sid(),now())
    if required:
        require(u,'Lütfen giriş yapın.',401)
    if admin:
        require(u['role']=='admin','Yönetici yetkisi gerekiyor.',403)
    return u

def pro(u):
    return u['role']=='admin' or (u['plan']!='free' and (u['plan_expires_at'] or 0)>now())

def public(u):
    if not u:
        return None
    data={k:u[k] for k in 'id username full_name email role plan plan_expires_at free_trims_remaining total_trims_count is_banned created_at last_login'.split()}
    data['pro']=pro(u)
    if u['quota_day']!=day():
        data['free_trims_remaining']=settings()['free_trims_default']
    if not data['pro']:
        data.update(plan='free',plan_expires_at=None)
    return data

def state(u):
    s=settings()
    return dict(user=public(u),limit=s['free_trims_default'],ads={k:s[k] for k in ('ad_client','ad_top','ad_bottom')})

def event(uid,action):
    db().execute('INSERT INTO activity(user_id,action,at) VALUES(?,?,?)',(uid,action,now()))

def session_for(uid):
    token=secrets.token_urlsafe(32)
    c=db()
    c.execute('DELETE FROM sessions WHERE expires_at<=? OR sid=?',(now(),sid()))
    c.execute('INSERT INTO sessions VALUES(?,?,?)',(digest(token),uid,now()+86400))
    c.execute('UPDATE users SET last_login=? WHERE id=?',(now(),uid))
    event(uid,'Giriş')
    r=jsonify(state(one('SELECT * FROM users WHERE id=?',uid)))
    r.set_cookie(cookie,token,max_age=86400,httponly=True,secure=request.is_secure or origin.startswith('https://'),samesite='Lax',path='/')
    return r

def password(d,key='password'):
    p=field(d,key,256)
    require(len(p)>=10 and p.strip() and p!='Noyan14931','En az 10 karakterli yeni bir şifre seçin.')
    return generate_password_hash(p)

def email_valid(s):
    return re.fullmatch(r"[A-Za-z0-9._+%-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",s)

@bp.get('/api/account/me')
def me():
    return state(current(False))

@bp.post('/api/account/register')
def register():
    d=payload()
    throttle('register',10)
    name=field(d,'username',32)
    full=field(d,'full_name',90)
    email=field(d,'email',254).lower()
    require(re.fullmatch('[A-Za-z0-9_]{3,32}',name),'Kullanıcı adı 3–32 karakter olmalı. İngilizce harf, rakam ve alt çizgi kullanın.')
    require(full and email_valid(email),'Ad soyad ve geçerli bir e-posta girin.')
    hashed=password(d)
    with db() as c:
        try:
            uid=c.execute("""INSERT INTO users(username,full_name,email,password_hash,created_at,quota_day,free_trims_remaining)
                SELECT ?,?,?,?,?,?,free_trims_default FROM site_settings""",(name,full,email,hashed,now(),day())).lastrowid
        except sqlite3.IntegrityError:
            raise Problem('Bu kullanıcı adı veya e-posta kullanılıyor.',409)
        event(uid,'Kayıt')
        return session_for(uid)

@bp.post('/api/account/login')
def login():
    d=payload()
    throttle('login',20)
    key=field(d,'login',254)
    u=one('SELECT * FROM users WHERE username=? OR email=?',key,key)
    ok=check_password_hash(u['password_hash'] if u else dummy,field(d,'password',256))
    require(ok and u and not u['is_banned'] and (not d.get('admin') or u['role']=='admin'),
            'Giriş bilgileri geçersiz veya hesap erişime kapalı.',401)
    replacement=None
    if u['initial']:
        require(request.remote_addr in ('127.0.0.1','::1') and request.host.split(':')[0] in ('localhost','127.0.0.1')
                and not request.headers.get('X-Forwarded-For'),'İlk girişi sunucuda localhost:9000/nyn üzerinden yapın.',403)
        require(d.get('new_password'),'İlk giriş için yeni yönetici şifrenizi belirleyin.',428)
        replacement=password(d,'new_password')
    with db() as c:
        require(c.execute('UPDATE users SET password_hash=?,initial=0 WHERE id=? AND password_hash=? AND is_banned=0',
            (replacement or u['password_hash'],u['id'],u['password_hash'])).rowcount,'Tekrar giriş yapın.')
        return session_for(u['id'])

@bp.post('/api/account/logout')
def logout():
    payload()
    with db() as c:
        c.execute('DELETE FROM sessions WHERE sid=?',(sid(),))
    r=jsonify(ok=True)
    r.delete_cookie(cookie,secure=origin.startswith('https://'),httponly=True,samesite='Lax')
    return r

def replace_password(uid,hashed):
    c=db()
    c.execute('UPDATE users SET password_hash=?,initial=0 WHERE id=?',(hashed,uid))
    c.execute('DELETE FROM sessions WHERE user_id=?',(uid,))
    c.execute('UPDATE password_resets SET used=1 WHERE user_id=?',(uid,))
    event(uid,'Şifre değişikliği')

@bp.post('/api/account/password')
def change_password():
    d=payload()
    throttle('password',10)
    u=current()
    require(check_password_hash(u['password_hash'],field(d,'password',256)),'Mevcut şifre yanlış.')
    hashed=password(d,'new_password')
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        require(current()['password_hash']==u['password_hash'])
        replace_password(u['id'],hashed)
        return session_for(u['id'])

def key_kind(key):
    if not key:
        return 'empty'
    if key.startswith('xsmtpsib-'):
        return 'smtp'
    return 'api' if re.fullmatch(r'xkeysib-[!-~]+',key) else 'invalid'

def mail_issue(s):
    if s['email_method']=='brevo':
        if key_kind(s['brevo_api_key'])!='api':
            return 'Brevo API Keys sekmesinden xkeysib- ile başlayan API anahtarını kaydedin. SMTP anahtarı 443 üzerinden çalışmaz.'
        if not email_valid(s['brevo_from']):
            return 'Brevo gönderen adresini kontrol edin.'
    elif not (s['smtp_host'] and s['smtp_from'] and (not s['smtp_user'] or s['smtp_pass'])):
        return 'Önce SMTP ayarlarını tamamlayın.'

def post_brevo(s,to,subject,body):
    try:
        response=requests.post('https://api.brevo.com/v3/smtp/email',
            headers={'api-key':s['brevo_api_key'],'accept':'application/json','Content-Type':'application/json'},
            json={'sender':{'name':s['sender_name'],'email':s['brevo_from']},
                  'to':[{'email':to}],'subject':subject,'htmlContent':body},
            timeout=(5,12),allow_redirects=False)
    except requests.RequestException:
        raise Problem('Brevo bağlantısı kurulamadı. HTTPS ve 443 çıkışını kontrol edin.',502) from None
    if response.status_code!=201:
        reason={400:'Gönderen ve alıcı adreslerini kontrol edin.',401:'API anahtarı reddedildi.',
                403:'Hesap izinleri ve IP kısıtlamalarını kontrol edin.',
                429:'İstek sınırı aşıldı. Daha sonra deneyin.'}.get(response.status_code,'Gönderim kabul edilmedi.')
        raise Problem(f'Brevo HTTP {response.status_code} · {reason}',502)

def send(s,to,url=None):
    issue=mail_issue(s)
    if issue:
        raise Problem(issue)
    brevo=s['email_method']=='brevo'
    sender=s['brevo_from'] if brevo else s['smtp_from']
    msg=EmailMessage()
    msg['From']=formataddr((s['sender_name'],sender))
    msg['To']=to
    msg['Subject']='ClipCut · Şifrenizi yenileyin' if url else ('ClipCut · Brevo API testi' if brevo else 'ClipCut · SMTP testi')
    text='Bu bağlantı 30 dakika geçerlidir. Talep size ait değilse bu e-postayı yok sayın.' if url else 'E-posta yapılandırmanız çalışıyor.'
    msg.set_content(text+'\n'+(url or ''))
    button=f'<a style="background:#00e5ff;color:#081116;padding:14px 20px;border-radius:9px;text-decoration:none" href="{html.escape(url)}">Yeni şifre belirle</a>' if url else ''
    body=f'<div style="background:#0c1018;color:white;padding:42px;font:16px Arial"><b style="color:#00e5ff">ClipCut</b><h2>{msg["Subject"]}</h2><p style="margin-bottom:36px">{text}</p>{button}</div>'
    if brevo:
        return post_brevo(s,to,str(msg['Subject']),body)
    msg.add_alternative(body,subtype='html')
    ctx=ssl.create_default_context()
    implicit=s['smtp_port']==465
    cls=smtplib.SMTP_SSL if implicit else smtplib.SMTP
    with cls(s['smtp_host'],s['smtp_port'],timeout=12,**({'context':ctx} if implicit else {})) as client:
        if not implicit:
            client.starttls(context=ctx)
        if s['smtp_user']:
            client.login(s['smtp_user'],s['smtp_pass'])
        client.send_message(msg)

def deliver(s,to,url):
    try:
        send(s,to,url)
    except Exception as exc:
        print('[ClipCut] E-posta hatası',s['email_method'],exc.message if isinstance(exc,Problem) else type(exc).__name__,flush=True)

@bp.post('/api/account/forgot')
def forgot():
    d=payload()
    throttle('forgot',5)
    email=field(d,'email',254)
    require(email_valid(email),'Geçerli bir e-posta girin.')
    s=settings()
    base = reset_origin(s)
    configured=not mail_issue(s)
    u=one('SELECT * FROM users WHERE email=? AND is_banned=0 AND initial=0',email)
    if u:
        token=secrets.token_urlsafe(32)
        with db() as c:
            c.execute('DELETE FROM password_resets WHERE expires_at<=? OR used=1',(now(),))
            c.execute('INSERT INTO password_resets(token,user_id,expires_at) VALUES(?,?,?)',(digest(token),u['id'],now()+1800))
        url=base+'/yeni-sifre#'+token
        if configured:
            pool.submit(deliver,s,u['email'],url)
        else:
            print('[ClipCut] Şifre sıfırlama bağlantısı (30 dakika) |',url,flush=True)
    return dict(message='Hesap kayıtlıysa e-posta gönderimi başlatıldı.' if configured else
                'E-posta teslimi yapılandırılmamış. Hesap kayıtlıysa bağlantı sunucunun CMD penceresine yazıldı.')

@bp.post('/api/account/reset')
def reset():
    d=payload()
    throttle('reset',10)
    token=digest(field(d,'token'))
    hashed=password(d)
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        row=one('SELECT user_id FROM password_resets WHERE token=? AND used=0 AND expires_at>?',token,now())
        require(row,'Bağlantı geçersiz veya süresi dolmuş.')
        replace_password(row[0],hashed)
    return dict(ok=True)

@bp.post('/api/account/promo')
def redeem():
    d=payload()
    throttle('promo',15)
    code=field(d,'code',64).upper()
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        u=current()
        require(not pro(u),'Pro erişiminiz zaten etkin.')
        p=one('SELECT * FROM promo_codes WHERE code=? AND is_active=1 AND uses_count<max_uses AND (expires_at IS NULL OR expires_at>?)',code,now())
        require(p and not one('SELECT 1 FROM claims WHERE user_id=? AND code=?',u['id'],code),'Kod geçersiz veya daha önce kullanıldı.')
        c.execute('INSERT INTO claims VALUES(?,?)',(code,u['id']))
        c.execute('UPDATE promo_codes SET uses_count=uses_count+1 WHERE code=?',(code,))
        plan=p['plan_type']
        c.execute('UPDATE users SET plan=?,plan_expires_at=? WHERE id=?',(plan,now()+plans[plan]*86400,u['id']))
        event(u['id'],'Promosyon')
        return state(current())

@bp.post('/api/account/begin')
def begin():
    payload()
    throttle('begin',60)
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        u=current()
        uid=u['id']
        today=day()
        c.execute('DELETE FROM jobs WHERE expires<=?',(now(),))
        if u['quota_day']!=today:
            c.execute('UPDATE users SET quota_day=?,free_trims_remaining=? WHERE id=?',(today,settings()['free_trims_default'],uid))
        charged=int(not pro(u))
        if charged:
            pending=one('SELECT COUNT(*) FROM jobs WHERE user_id=? AND quota_day=? AND charged=1',uid,today)[0]
            require(current()['free_trims_remaining']>pending,'Ücretsiz hak kalmadı veya devam eden işlem var.',402)
        token=secrets.token_urlsafe(24)
        c.execute('INSERT INTO jobs(ticket,user_id,expires,charged,quota_day) VALUES(?,?,?,?,?)',(token,uid,now()+7200,charged,today))
        return dict(ticket=token)

def authorize_media(url,direct):
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        u=current()
        key='direct' if direct else 'range_used'
        require(c.execute(f"""UPDATE jobs SET {key}=1,source=? WHERE ticket=? AND user_id=? AND expires>?
            AND {key}=0 AND (source IS NULL OR source=?)""",
            (digest(url),request.headers.get('X-Export',''),u['id'],now(),digest(url))).rowcount,
            'Dışa aktarma izni geçersiz. Tekrar deneyin.',403)

@bp.post('/api/account/finish')
def finish():
    d=payload()
    token=field(d,'ticket')
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        u=current()
        job=one('SELECT * FROM jobs WHERE ticket=? AND user_id=? AND expires>?',token,u['id'],now())
        require(job,'İşlem süresi doldu.')
        c.execute('DELETE FROM jobs WHERE ticket=?',(token,))
        if d.get('success') is True:
            charge=int(job['charged'] and job['quota_day']==u['quota_day'] and not pro(u))
            c.execute("""UPDATE users SET total_trims_count=total_trims_count+1,
                free_trims_remaining=max(0,free_trims_remaining-?) WHERE id=?""",(charge,u['id']))
            event(u['id'],'Kesim')
            log_trim(c,u['id'],d.get('clip'))
        return state(current())

@bp.get('/nyn')
@bp.get('/yeni-sifre')
def screen():
    u=current(False)
    mode='reset' if request.path=='/yeni-sifre' else ('admin' if u and u['role']=='admin' else 'login')
    return render_template('panel.html',mode=mode),200,{'Cache-Control':'no-store'}

PLATFORMS=('YouTube','Kick','Instagram','TikTok','Twitch','Facebook','Pinterest')
FORMATS=('MP4','MP3','M4A','WEBM')

def log_trim(c,uid,clip):
    # Old clients may still be open. Missing metrics must never block a download.
    data=clip if isinstance(clip,dict) else {}
    platform=data.get('platform')
    fmt=data.get('format')
    height=data.get('resolution')
    duration=data.get('duration')
    c.execute("""INSERT INTO trim_logs(user_id,platform,format,resolution,duration,created_at)
                 VALUES(?,?,?,?,?,?)""",(uid,
        platform if platform in (*PLATFORMS,'Yerel','Örnek') else None,
        fmt if fmt in FORMATS else None,
        height if fmt in ('MP4','WEBM') and type(height) is int and 0<height<=100000 else None,
        duration if type(duration) in (int,float) and 0<duration<=1e9 else None,now()))

def overview():
    start=day()*86400-10800
    stamp=now()
    members=one("""SELECT count(*),count(CASE WHEN is_banned=0 AND
        (role='admin' OR (plan!='free' AND plan_expires_at>?)) THEN 1 END),
        count(CASE WHEN role='user' AND (plan='free' OR coalesce(plan_expires_at,0)<=?) THEN 1 END),
        count(CASE WHEN created_at>=? THEN 1 END) FROM users""",stamp,stamp,start)
    cuts=one("SELECT count(*),count(CASE WHEN at>=? THEN 1 END) FROM activity WHERE action='Kesim'",start)
    active=one("""SELECT count(*) FROM promo_codes WHERE is_active=1 AND uses_count<max_uses
                  AND (expires_at IS NULL OR expires_at>?)""",stamp)[0]
    dist_platform=dict.fromkeys(PLATFORMS,0)
    dist_format=dict.fromkeys(FORMATS,0)
    for platform,fmt,n in db().execute('SELECT platform,format,count(*) FROM trim_logs GROUP BY platform,format'):
        if platform in dist_platform:
            dist_platform[platform]+=n
        if fmt in dist_format:
            dist_format[fmt]+=n
    recent=db().execute("""SELECT username,platform,format,resolution,duration,t.created_at
        FROM trim_logs t LEFT JOIN users u ON t.user_id=u.id ORDER BY t.id DESC LIMIT 15""")
    joined=db().execute("SELECT username,full_name,created_at FROM users ORDER BY id DESC LIMIT 8")
    events=db().execute("""SELECT username,action,at FROM activity LEFT JOIN users ON users.id=activity.user_id
                          ORDER BY activity.id DESC LIMIT 15""")
    return dict(stats=[members[0],members[1],cuts[0],cuts[1]],
        kpis=[*members,*cuts,active],platforms=dist_platform,formats=dist_format,as_of=stamp,
        clips=[dict(r) for r in recent],joined=[dict(r) for r in joined],activity=[dict(r) for r in events])

@bp.get('/api/admin')
def dashboard():
    db().execute('BEGIN')
    admin=current(admin=True)
    summary=overview()
    if request.args.get('live')=='1':
        return summary
    s=settings()
    s['has_password']=bool(s.pop('smtp_pass'))
    s['brevo_key_kind']=key_kind(s.pop('brevo_api_key'))
    q='%'+request.args.get('q','')[:254]+'%'
    page=request.args.get('page',0,type=int)
    offset=max(0,min(page,1000000))*50
    users=db().execute("""SELECT * FROM users WHERE username LIKE ? OR email LIKE ? OR full_name LIKE ?
                          ORDER BY id DESC LIMIT 51 OFFSET ?""",(q,q,q,offset)).fetchall()
    return dict(**summary,admin_id=admin['id'],settings=s,users=[public(r) for r in users[:50]],
                more=len(users)>50,codes=[dict(r) for r in db().execute('SELECT * FROM promo_codes ORDER BY rowid DESC')])

def expiry(d,key):
    value=d.get(key)
    if value in ('',None):
        return None
    require(type(value) is int and 0<value<=253402289999,'Geçerli bir tarih seçin.')
    return value

def edit_user(c,u,d,admin):
    uid=u['id']
    name=field(d,'username',32)
    full=field(d,'full_name',90)
    email=field(d,'email',254).lower()
    role=field(d,'role')
    plan=field(d,'plan')
    banned=number(d,'is_banned',0,1)
    quota=number(d,'free_trims_remaining')
    require(re.fullmatch('[A-Za-z0-9_]{3,32}',name),'Kullanıcı adı için 3–32 İngilizce harf, rakam veya alt çizgi kullanın.')
    require(full and email_valid(email),'Geçerli ad ve e-posta girin.')
    require(role in ('user','admin') and plan in ('free',*plans))
    require(uid!=admin['id'] or (role=='admin' and not banned),'Kendi yönetim yetkinizi veya erişiminizi kaldıramazsınız.')
    if u['role']=='admin' and (role!='admin' or banned):
        require(one("SELECT 1 FROM users WHERE role='admin' AND is_banned=0 AND id!=?",uid),'En az bir aktif yönetici gerekir.')
    until=None
    if plan!='free':
        until=expiry(d,'plan_expires_at')
        if until is None and role!='admin':
            until=now()+plans[plan]*86400
        require(until is None or until>now(),'Planın bitişi gelecekte olmalı.')
    if 'original_quota' in d and quota==d['original_quota']:
        quota=public(u)['free_trims_remaining']
    try:
        c.execute("""UPDATE users SET username=?,full_name=?,email=?,role=?,is_banned=?,plan=?,
                     plan_expires_at=?,free_trims_remaining=?,quota_day=? WHERE id=?""",
                  (name,full,email,role,banned,plan,until,quota,day(),uid))
    except sqlite3.IntegrityError:
        raise Problem('Bu kullanıcı adı veya e-posta kullanılıyor.',409)
    changed=bool(field(d,'new_password',256))
    if changed:
        replace_password(uid,password(d,'new_password'))
    revoke=changed or role!=u['role'] or banned!=u['is_banned'] or email!=u['email']
    if revoke:
        for table in ('sessions','jobs','password_resets'):
            c.execute(f'DELETE FROM {table} WHERE user_id=?',(uid,))
    event(uid,'Hesap düzenlendi')
    return dict(ok=True,relogin=revoke and uid==admin['id'])

def manage_code(c,d):
    code=field(d,'code',64).upper()
    require(re.fullmatch('[A-Z0-9_-]{3,64}',code),'Kod 3–64 harf, rakam, tire veya alt çizgiden oluşmalı.')
    op=d.get('op','toggle' if d.get('toggle') else 'create')
    p=one('SELECT * FROM promo_codes WHERE code=?',code)
    if op!='create':
        require(p,'Kod bulunamadı.',404)
    if op=='delete':
        c.execute('DELETE FROM claims WHERE code=?',(code,))
        c.execute('DELETE FROM promo_codes WHERE code=?',(code,))
    elif op=='toggle':
        c.execute('UPDATE promo_codes SET is_active=1-is_active WHERE code=?',(code,))
    else:
        plan=field(d,'plan_type')
        require(plan in plans and op in ('create','edit'))
        limit=number(d,'max_uses',1)
        until=expiry(d,'expires_at')
        if op=='edit':
            require(limit>=p['uses_count'],'Limit mevcut kullanım sayısından düşük olamaz.')
            c.execute('UPDATE promo_codes SET plan_type=?,max_uses=?,expires_at=? WHERE code=?',
                      (plan,limit,until,code))
        else:
            require(not p,'Bu kod zaten var.')
            c.execute('INSERT INTO promo_codes(code,plan_type,max_uses,expires_at) VALUES(?,?,?,?)',
                      (code,plan,limit,until))

@bp.post('/api/admin/<action>')
def manage(action):
    d=payload()
    admin=current(admin=True)
    if action=='test':
        s=settings()
        recipient=field(d,'to',254) or admin['email']
        require(email_valid(recipient),'Geçerli bir alıcı adresi girin.')
        try:
            send(s,recipient)
        except Problem:
            raise
        except Exception:
            raise Problem('Gönderilemedi. TLS, sunucu ve hesap bilgilerini kontrol edin.')
        return dict(ok=True)
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        current(admin=True)
        if action=='user':
            uid=number(d,'id',1,99999999)
            u=one("SELECT * FROM users WHERE id=?",uid)
            require(u,'Hesap bulunamadı.')
            op=d.get('op')
            if op=='edit':
                return edit_user(c,u,d,admin)
            require(uid!=admin['id'] and (u['role']=='user' or op in ('delete','ban')),'Bu işlem yapılamaz.')
            if op=='delete':
                c.execute('DELETE FROM users WHERE id=?',(uid,))
                event(admin['id'],'Hesap silindi')
                return dict(ok=True)
            if op=='quota':
                c.execute('UPDATE users SET free_trims_remaining=?,quota_day=? WHERE id=?',(number(d,'value'),day(),uid))
            elif op=='ban':
                c.execute('UPDATE users SET is_banned=1-is_banned WHERE id=?',(uid,))
                c.execute('DELETE FROM sessions WHERE user_id=?',(uid,))
                c.execute('DELETE FROM password_resets WHERE user_id=?',(uid,))
                c.execute('DELETE FROM jobs WHERE user_id=?',(uid,))
            elif op=='plan':
                plan='free' if pro(u) else 'pro_monthly'
                c.execute('UPDATE users SET plan=?,plan_expires_at=? WHERE id=?',(plan,None if plan=='free' else now()+2592000,uid))
            else:
                raise Problem('Geçersiz işlem.')
            event(uid,{'plan':'Plan değişti','ban':'Erişim değişti','quota':'Hak düzenlendi'}[op])
        elif action=='promo':
            manage_code(c,d)
        elif action=='settings':
            old=settings()
            if 'public_url' in d:
                address = field(d, 'public_url', 300)
                c.execute('UPDATE site_settings SET public_url=?', (site_origin(address) if address else '',))
            method=d.get('email_method',old['email_method'])
            require(method in ('brevo','smtp'))
            api_key=field(d,'brevo_api_key',512)
            if not api_key and not d.get('clear_brevo'):
                api_key=old['brevo_api_key']
            sender_name=field(d,'sender_name',90) if 'sender_name' in d else old['sender_name']
            brevo_from=field(d,'brevo_from',254) if 'brevo_from' in d else old['brevo_from']
            require(sender_name and email_valid(brevo_from),'Gönderen adı ve geçerli Brevo adresi girin.')
            c.execute('UPDATE site_settings SET email_method=?,brevo_api_key=?,sender_name=?,brevo_from=?',
                      (method,api_key,sender_name,brevo_from))
            d={**{k:v for k,v in old.items() if k!='smtp_pass'},**d}
            host,user,sender=[field(d,k,254) for k in ('smtp_host','smtp_user','smtp_from')]
            secret=field(d,'smtp_pass',512)
            if not secret and host==old['smtp_host'] and user==old['smtp_user'] and not d.get('clear_pass'):
                secret=old['smtp_pass']
            require(not host or (re.fullmatch(r'[\w.-]+',host) and email_valid(sender)),'SMTP sunucusu ve gönderen adresini kontrol edin.')
            client,top,bottom=[field(d,k,40) for k in ('ad_client','ad_top','ad_bottom')]
            require((not client or re.fullmatch('ca-pub-[0-9]{16}',client)) and
                    all(not v or (client and re.fullmatch('[0-9]{1,20}',v)) for v in (top,bottom)),
                    'AdSense yayıncı kimliğini ve sayısal birim kodlarını kontrol edin.')
            c.execute("""UPDATE site_settings SET smtp_host=?,smtp_user=?,smtp_from=?,smtp_port=?,smtp_pass=?,
                         ad_client=?,ad_top=?,ad_bottom=?,free_trims_default=?""",
                      (host,user,sender,number(d,'smtp_port',1,65535),secret,client,top,bottom,number(d,'free_trims_default')))
        else:
            raise Problem('Geçersiz işlem.')
    return dict(ok=True)

