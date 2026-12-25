"""NOWPayments hosted invoices and authenticated payment notifications."""
import hashlib
import hmac
import json
import re
import time
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

import requests
from flask import Blueprint, request
from werkzeug.exceptions import HTTPException

import accounts as a
import diagnostics

bp = Blueprint('payments', __name__, url_prefix='/api/payment')
PLANS = {'pass_14d':'price_day','pro_monthly':'price_monthly','pro_yearly':'price_yearly'}
LEGACY = {'day':'pass_24h','monthly':'pro_monthly','yearly':'pro_yearly'}
TITLES = {'pass_14d':'2 Haftalık Geçiş','pro_monthly':'Pro Aylık','pro_yearly':'Pro Yıllık','pass_24h':'24 Saatlik Geçiş'}
ORIGIN = 'https://clip-cut.xyz'
API = 'https://api.nowpayments.io/v1/invoice'
KEYS = ('nowpayments_api_key','nowpayments_ipn_secret')


def install(c):
    if c.execute("INSERT OR IGNORE INTO schema_migrations(name) VALUES('pricing_145')").rowcount:
        columns={r[1] for r in c.execute('PRAGMA table_info(site_settings)')}
        for key in KEYS:
            if key not in columns:
                c.execute(f"ALTER TABLE site_settings ADD COLUMN {key} TEXT NOT NULL DEFAULT ''")
        if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='invoice_settings'").fetchone():
            old=c.execute('SELECT nowpayments_api_key,nowpayments_ipn_secret FROM invoice_settings WHERE id=1').fetchone()
            if old:
                for key in KEYS:
                    c.execute(f"UPDATE site_settings SET {key}=? WHERE id=1 AND {key}=''",(old[key],))
            c.execute('DROP TABLE invoice_settings')
        for key,price in [('price_day',1199),('price_monthly',1999),('price_yearly',5999)]:
            if key not in columns:
                c.execute(f'ALTER TABLE site_settings ADD COLUMN {key} INTEGER NOT NULL DEFAULT {price}')
            c.execute(f'UPDATE site_settings SET {key}=? WHERE id=1',(price,))
    c.execute("""CREATE TABLE IF NOT EXISTS invoices(
        order_id TEXT PRIMARY KEY, user_id INTEGER REFERENCES users ON DELETE SET NULL,
        plan TEXT NOT NULL, amount INTEGER NOT NULL, created_at INTEGER NOT NULL,
        invoice_id TEXT UNIQUE, payment_id TEXT UNIQUE, status TEXT NOT NULL DEFAULT 'pending')""")
    # Preserve the existing ledger, including historical orders.
    c.execute("""CREATE TABLE IF NOT EXISTS payments(
        id INTEGER PRIMARY KEY, mode TEXT, delivery TEXT, grant_key TEXT, order_id TEXT,
        subscription_id TEXT, checkout TEXT, user_id INTEGER, plan TEXT, product TEXT,
        amount INTEGER, currency TEXT, created_at INTEGER, expires_at INTEGER,
        UNIQUE(mode,delivery), UNIQUE(mode,grant_key), UNIQUE(mode,order_id))""")
    if c.execute("INSERT OR IGNORE INTO schema_migrations(name) VALUES('invoices_143')").rowcount:
        c.execute('DROP TABLE IF EXISTS polar_checkouts')
        c.execute('DROP TABLE IF EXISTS polar_config')


def config():
    return dict(a.one('SELECT nowpayments_api_key,nowpayments_ipn_secret,price_day,price_monthly,price_yearly FROM site_settings WHERE id=1'))


def prices(s=None):
    s=s or config()
    return {k:format(Decimal(s[PLANS[k]])/100,'.2f') for k in PLANS}


def admin_settings():
    s=config()
    return {**{'has_'+k:bool(s[k]) for k in KEYS},**{PLANS[k]:v for k,v in prices(s).items()}}


def save(c,d):
    s=config()
    for key in KEYS:
        value=a.field(d,key,512)
        a.require(not value or re.fullmatch('[!-~]+',value),'NOWPayments anahtarında boşluk veya geçersiz karakter var.')
        if d.get('nowpayments_clear'):
            s[key]=''
        elif value:
            s[key]=value
    for key in PLANS.values():
        if key in d:
            price=str(d[key]).strip().replace(',','.')
            a.require(re.fullmatch(r'[0-9]{1,7}(?:\.[0-9]{1,2})?',price) and Decimal(price)>0,
                      'Fiyat pozitif olmalı ve en fazla iki ondalık basamak içermeli.')
            s[key]=int(Decimal(price)*100)
    c.execute("""UPDATE site_settings SET nowpayments_api_key=:nowpayments_api_key,
        nowpayments_ipn_secret=:nowpayments_ipn_secret,price_day=:price_day,
        price_monthly=:price_monthly,price_yearly=:price_yearly WHERE id=1""",s)


def history():
    return [dict(row) for row in a.db().execute("""SELECT p.id,p.order_id,p.user_id,p.plan,p.amount,
        p.currency,p.created_at,p.expires_at,u.username,i.payment_id,i.status
        FROM payments p LEFT JOIN users u ON u.id=p.user_id
        LEFT JOIN invoices i ON i.order_id=p.order_id AND p.mode='nowpayments'
        ORDER BY p.id DESC LIMIT 100""")]


@bp.post('/checkout',strict_slashes=False)
def checkout():
    try:
        return create_invoice()
    except a.Problem:
        raise
    except HTTPException as exc:
        raise a.Problem('Ödeme isteği geçersiz.',exc.code) from None
    except requests.Timeout as exc:
        diagnostics.failure('NOWPayments timeout',exc)
        raise a.Problem('NOWPayments bağlantısı zaman aşımına uğradı.',504) from None
    except requests.RequestException as exc:
        diagnostics.failure('NOWPayments bağlantısı',exc)
        raise a.Problem('NOWPayments servisine bağlanılamadı.',502) from None
    except Exception as exc:
        diagnostics.failure('NOWPayments invoice',exc)
        raise a.Problem('Fatura kaydedilemedi. Lütfen tekrar deneyin.',500) from None


def create_invoice():
    d=a.payload()
    user=a.current()
    a.throttle('invoice',15)
    plan=a.field(d,'plan')
    a.require(plan in PLANS,'Geçersiz ödeme planı.')
    s=config()
    a.require(s['nowpayments_api_key'],'NOWPayments API anahtarı eksik. Site ayarlarını kontrol edin.',503)
    a.require(s['nowpayments_ipn_secret'],'NOWPayments IPN Secret Key eksik. Site ayarlarını kontrol edin.',503)
    if 'display_price' in d:
        a.require(d['display_price']==prices(s)[plan],'Plan fiyatı değişti. Sayfayı yenileyip tekrar deneyin.',409)
    uid=user['id']
    amount=s[PLANS[plan]]
    order=f'clipcut_{uid}_{plan}_{time.time_ns()}'
    payload=dict(price_amount=amount/100,price_currency='usd',order_id=order,
                 is_fixed_rate=False,is_fee_paid_by_user=False,
                 order_description='ClipCut · '+TITLES[plan],
                 ipn_callback_url=ORIGIN+'/api/payment/webhook',
                 success_url=ORIGIN+'/?payment=success',cancel_url=ORIGIN+'/?payment=cancel')
    response=requests.post(API,headers={'x-api-key':s['nowpayments_api_key'],'Accept':'application/json'},
                           json=payload,timeout=(5,15),allow_redirects=False)
    code=response.status_code
    if code not in (200,201):
        diagnostics.log.warning('%s NOWPayments HTTP %d',diagnostics.context(),code)
        if code in (400, 422):
            try:
                error=response.json()
            except ValueError:
                error=None
            if isinstance(error,dict):
                marker=str(error.get('code','')).upper()
                message=str(error.get('message','')).lower()
                if marker in ('AMOUNT_MINIMAL_ERROR','AMOUNT_TOO_SMALL','MIN_AMOUNT_ERROR','MINIMAL_AMOUNT_ERROR') or any(
                    text in message for text in ('minimum amount','minimal amount','less than minimum','too small','below minimum')):
                    diagnostics.log.warning('%s minimum plan=%s cents=%d',diagnostics.context(),plan,amount)
                    raise a.Problem(f'{amount/100:.2f} USD tutarındaki plan şu anda NOWPayments alt sınırının altında. '
                                    'Daha sonra tekrar deneyin veya başka bir plan seçin.',422)
        reason={401:'API anahtarı geçersiz.',403:'API anahtarı veya hesap yetkisi geçersiz.',
                400:'API anahtarını, fatura tutarını ve hesap ayarlarını kontrol edin.',
                422:'Fatura tutarını ve para birimini kontrol edin.',
                429:'İstek sınırı aşıldı. Lütfen biraz bekleyin.'}
        raise a.Problem(f"NOWPayments (HTTP {code}) · "+reason.get(code,'Fatura oluşturulamadı.'),502)
    try:
        data=response.json()
        url=data['invoice_url']
        parts=urlsplit(url)
        valid=parts.scheme=='https' and parts.netloc in ('nowpayments.io','www.nowpayments.io') and not re.search(r'[\s\\]',url)
    except (KeyError,ValueError,AttributeError,TypeError):
        valid=False
    a.require(valid,'NOWPayments geçerli bir ödeme bağlantısı döndürmedi.',502)
    invoice_id=str(data['id']) if data.get('id') is not None else None
    with a.db() as c:
        c.execute('INSERT INTO invoices(order_id,user_id,plan,amount,created_at,invoice_id) VALUES(?,?,?,?,?,?)',
                  (order,uid,plan,amount,a.now(),invoice_id))
    return dict(url=url,order_id=order)


@bp.post('/status')
def payment_status():
    user=a.current()
    order=a.field(a.payload(),'order_id')
    row=a.one('SELECT payment_id,status FROM invoices WHERE order_id=? AND user_id=?',order,user['id'])
    a.require(row,'Sipariş bulunamadı.',404)
    return dict(active=bool(row['payment_id'] and row['status'] in ('confirmed','finished') and a.pro(user)))


def unique_object(pairs):
    obj=dict(pairs)
    if len(obj)!=len(pairs):
        raise ValueError('Duplicate key')
    return obj


def canonical(obj):
    # Match compact JSON with recursive key sorting, preserving array order.
    if isinstance(obj,dict):
        return '{'+','.join(canonical(k)+':'+canonical(obj[k]) for k in sorted(obj))+'}'
    if isinstance(obj,list):
        return '['+','.join(map(canonical,obj))+']'
    if isinstance(obj,float):
        if obj==0:
            return '0'
        if 1e-6<=abs(obj)<1e21:
            return format(Decimal(str(obj)).normalize(),'f')
        return json.dumps(obj,allow_nan=False).replace('e-0','e-')
    return json.dumps(obj,ensure_ascii=False,allow_nan=False)


def verified_event(secret):
    signature=request.headers.get('x-nowpayments-sig','').strip().lower()
    a.require(secret and re.fullmatch('[0-9a-f]{128}',signature),'Geçersiz IPN imzası.',403)
    try:
        data=json.loads(request.get_data().decode('utf8'),object_pairs_hook=unique_object)
        a.require(isinstance(data,dict))
        encodings={canonical(data),json.dumps(data,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)}
        valid=any(hmac.compare_digest(hmac.new(secret.encode(),body.encode(),hashlib.sha512).hexdigest(),signature)
                  for body in encodings)
    except (ValueError,RecursionError,OverflowError):
        raise a.Problem('Geçersiz IPN verisi.') from None
    a.require(valid,'Geçersiz IPN imzası.',403)
    return data


@bp.post('/webhook')
def webhook():
    request.max_content_length=1048576
    secret=config()['nowpayments_ipn_secret']
    data=verified_event(secret)
    status=data.get('payment_status')
    if status not in ('confirmed','finished'):
        return dict(ok=True,ignored=True)
    order=a.field(data,'order_id')
    match=re.fullmatch(r'clipcut_([1-9][0-9]{0,17})_(pass_14d|pro_monthly|pro_yearly|day|monthly|yearly)_([0-9]+)',order)
    a.require(match,'Geçersiz sipariş kimliği.')
    uid,plan=int(match[1]),match[2]
    pid=str(data.get('payment_id',''))
    a.require(re.fullmatch('[A-Za-z0-9_-]{1,100}',pid) and data.get('payment_id') is not None,'Ödeme kimliği eksik.')
    a.require(str(data.get('price_currency','')).lower()=='usd','Fatura para birimi uyuşmuyor.')
    try:
        amount=Decimal(str(data.get('price_amount')))
    except InvalidOperation:
        raise a.Problem('Fatura tutarı geçersiz.') from None
    with a.db() as c:
        c.execute('BEGIN IMMEDIATE')
        a.require(secret==config()['nowpayments_ipn_secret'],'IPN anahtarı değişti.',403)
        inv=a.one('SELECT * FROM invoices WHERE order_id=?',order)
        a.require(inv and inv['plan']==plan,'Sipariş bulunamadı.',404)
        a.require(amount.is_finite() and amount==Decimal(inv['amount'])/100,'Fatura tutarı uyuşmuyor.',409)
        if inv['invoice_id'] and data.get('invoice_id') is not None:
            a.require(str(data['invoice_id'])==inv['invoice_id'],'Fatura kimliği uyuşmuyor.',409)
        if inv['payment_id']:
            a.require(inv['payment_id']==pid,'Sipariş başka ödemeye bağlı.',409)
            if status=='finished':
                c.execute("UPDATE invoices SET status='finished' WHERE order_id=?",(order,))
            return dict(ok=True)
        a.require(inv['user_id']==uid,'Sipariş hesabı bulunamadı.',409)
        a.require(not a.one('SELECT 1 FROM invoices WHERE payment_id=?',pid),'Ödeme başka siparişe bağlı.',409)
        user=a.one('SELECT * FROM users WHERE id=?',uid)
        a.require(user,'Hesap bulunamadı.',409)
        stamp=a.now()
        name=LEGACY.get(plan,plan)
        expires=min(a.LIFETIME,max(stamp,user['plan_expires_at'] or 0)+86400*a.plans[name])
        c.execute('UPDATE invoices SET payment_id=?,status=? WHERE order_id=?',(pid,status,order))
        c.execute("""INSERT INTO payments(mode,delivery,grant_key,order_id,checkout,user_id,plan,
                   amount,currency,created_at,expires_at) VALUES('nowpayments',?,?,?,?,?,?,?,'usd',?,?)""",
                   (pid,order,order,inv['invoice_id'],uid,name,inv['amount'],stamp,expires))
        c.execute('UPDATE users SET plan=?,plan_expires_at=? WHERE id=?',(name,expires,uid))
        a.event(uid,'NOWPayments · '+TITLES[name])
    return dict(ok=True)
