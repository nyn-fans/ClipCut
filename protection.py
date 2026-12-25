"""Email challenges and independent rolling signup limits."""
import hmac
import ipaddress
import json
import re
import secrets
import accounts as a

OTP_KEY = secrets.token_bytes(32)
ADMIN = 'clipcutsupport@gmail.com'
NOTICE = 'Bu cihaz, ağ veya e-posta üzerinden ücretsiz deneme hakkı zaten kullanıldı. Sınırsız kullanım için Pro\'ya geçebilirsiniz.'
DISPOSABLE = frozenset("""
mailinator.com mailinator.net mailinator.org mailinator2.com mailinater.com mailinator.co.uk
10minutemail.com 10minutemail.net 10minutemail.org 10minutemail.de 10minutemail.pl 10minemail.com
guerrillamail.com guerrillamail.net guerrillamail.org guerrillamail.de guerrillamail.biz guerrillamail.info
guerrillamailblock.com grr.la sharklasers.com spam4.me pokemail.net getairmail.com
temp-mail.org temp-mail.io temp-mail.ru tempmail.com tempmail.net tempmail.org tempmail.io
temp-mail.com tempmail.plus tempmailo.com tempmailaddress.com tempinbox.com tempail.com
yopmail.com yopmail.fr yopmail.net cool.fr.nf jetable.fr.nf courriel.fr.nf moncourrier.fr.nf
monemail.fr.nf monmail.fr.nf hide.biz.st mymail.infos.st trashmail.com trashmail.net trashmail.org
trashmail.me trashmail.at trashmail.io trashmail.de trash-mail.com trash-mail.at trash-mail.cf
trash-mail.io disposable.com dispostable.com disposableemailaddresses.com discard.email discardmail.com
discardmail.de maildrop.cc mailnesia.com mailcatch.com mailforspam.com mailmetrash.com
mailnull.com mail-temp.com mail-temporaire.fr moakt.com moakt.cc moakt.ws mohmal.com
mintemail.com mytemp.email mytrashmail.com nada.email getnada.com inboxkitten.com
inboxbear.com inboxalias.com inboxclean.com inboxclean.org incognitomail.com incognitomail.net
incognitomail.org jetable.org jetable.com jetable.net jetable.fr spamgourmet.com spamgourmet.net
spamgourmet.org spamherelots.com spamex.com spamfree24.org spamfree24.de spamfree24.eu
spamfree24.info spamfree24.net spamfree24.com spambog.com spambog.de spambog.ru spambob.com
spambob.net spambob.org spamdecoy.net spamavert.com spam.la spamobox.com spamslicer.com
throwawaymail.com throwaway.email throwam.com emailondeck.com emailtemporario.com.br
emailtemporar.ro emailfake.com fakeinbox.com fakemail.net fakemailgenerator.com generator.email
dropmail.me burnermail.io mail.tm mail.gw minuteinbox.com gettempmail.com temp-mail.live
tempmail.dev tempmail.ninja temp-mail.pro temporary-mail.net tempr.email 20minutemail.com
1secmail.com 1secmail.org 1secmail.net wwjmp.com esiix.com xojxe.com yoggm.com
""".split())


def install(c):
    c.execute('CREATE TABLE IF NOT EXISTS protection_key(id INTEGER PRIMARY KEY,secret BLOB NOT NULL)')
    c.execute('INSERT OR IGNORE INTO protection_key VALUES(1,?)',(secrets.token_bytes(32),))
    c.execute("""CREATE TABLE IF NOT EXISTS challenges(
        token TEXT PRIMARY KEY, recipient TEXT, binding TEXT, proof TEXT,
        created INTEGER, expires INTEGER, attempts INTEGER)""")
    c.execute("""CREATE TABLE IF NOT EXISTS signups(
        signup_ip TEXT,hw_fingerprint TEXT,normalized_email TEXT,created INTEGER)""")
    for col in ('signup_ip','hw_fingerprint','normalized_email','created'):
        c.execute(f'CREATE INDEX IF NOT EXISTS signup_{col} ON signups({col},created)')
    c.execute('DELETE FROM signups WHERE created<=?',(a.now()-2592000,))
    c.execute('DELETE FROM challenges WHERE expires<=?',(a.now(),))
    if c.execute("INSERT OR IGNORE INTO schema_migrations VALUES('protection146')").rowcount:
        for email,created in c.execute("SELECT email,created_at FROM users WHERE created_at>? AND role='user'",(a.now()-2592000,)):
            c.execute('INSERT INTO signups(normalized_email,created) VALUES(?,?)',(signal('mail',normalize(email)),created))


def enabled(s):
    return bool(s['brevo_api_key'].strip())


def normalize(email):
    local,_,domain=email.lower().rpartition('@')
    if domain in ('gmail.com','googlemail.com'):
        return local.split('+',1)[0].replace('.','')+'@gmail.com'
    return email.lower()


def signal(kind,value):
    key=a.one('SELECT secret FROM protection_key WHERE id=1')[0]
    return hmac.digest(key,(kind+':'+value).encode(),'sha256').hex()


def signals(d,email):
    domain=email.split('@')[1]
    labels=domain.split('.')
    a.require(all(labels) and not normalize(email).startswith('@'),'Geçerli bir e-posta girin.')
    a.require(not any('.'.join(labels[i:]) in DISPOSABLE for i in range(len(labels))),
              'Geçici e-posta adresleri kabul edilmiyor.')
    fp=a.field(d,'hw_fingerprint',64)
    a.require(re.fullmatch('[a-f0-9]{64}',fp),'Cihaz doğrulanamadı. HTTPS üzerinden sayfayı yenileyin.')
    ip=ipaddress.ip_address(a.request.remote_addr)
    return (signal('ip',str(getattr(ip,'ipv4_mapped',None) or ip)),signal('fp',fp),signal('mail',normalize(email)))


def check(signals):
    stamp=a.now()
    for col,value in zip(('signup_ip','hw_fingerprint'),signals):
        n=a.one(f'SELECT count(*) FROM signups WHERE {col}=? AND created>?',value,stamp-86400)[0]
        a.require(n<3,'Bu cihaz veya ağ için son 24 saatte 3 hesap sınırına ulaşıldı.',429)
    return bool(a.one("""SELECT 1 FROM signups WHERE
        (signup_ip=? OR hw_fingerprint=? OR normalized_email=?) AND created>? LIMIT 1""",*signals,stamp-2592000))


def mac(*parts):
    return hmac.digest(OTP_KEY,json.dumps(parts).encode(),'sha256').hex()


def challenge(d,s,to,purpose,*context):
    # Only the absence of a configured key allows direct authentication.
    if not enabled(s):
        a.require(not d.get('challenge'),'Ayarlar değişti. Yeniden başlayın.')
        return None
    binding=mac(purpose,to,s['brevo_api_key'],context)
    token=a.field(d,'challenge',80)
    if token:
        a.throttle('verify_'+purpose,12)
        a.account_limit('otp_'+purpose,normalize(to),15)
        code=a.field(d,'otp',6)
        a.require(re.fullmatch('[0-9]{6}',code),'6 haneli kodu girin.')
        # Commit failed attempts independently. Success is consumed with the user/session write.
        with a.db() as c:
            c.execute('BEGIN IMMEDIATE')
            row=a.one('SELECT * FROM challenges WHERE token=? AND expires>? AND attempts>0',token,a.now())
            if row and not hmac.compare_digest(row['binding'],binding):
                row=None
            a.require(row,'Kod geçersiz veya süresi doldu. Yeni kod isteyin.',403)
            if hmac.compare_digest(row['proof'],mac(token,code)):
                return (token,binding)
            c.execute('UPDATE challenges SET attempts=attempts-1 WHERE token=?',(token,))
        raise a.Problem('Doğrulama kodu yanlış. Lütfen tekrar deneyin.',403)
    a.throttle('send_'+purpose,8)
    minutes=5 if purpose=='admin' else 10
    recipient=signal(purpose,normalize(to))
    code=f'{secrets.randbelow(1000000):06d}'
    token=secrets.token_urlsafe(32)
    with a.db() as c:
        c.execute('BEGIN IMMEDIATE')
        stamp=a.now()
        c.execute('DELETE FROM challenges WHERE expires<=?',(stamp,))
        a.require(not a.one('SELECT 1 FROM challenges WHERE recipient=? AND created>?',recipient,stamp-60),
                  'Yeni kod için 60 saniye bekleyin.',429)
        c.execute('INSERT INTO challenges VALUES(?,?,?,?,?,?,5)',(token,recipient,binding,mac(token,code),stamp,stamp+minutes*60))
    title='Yönetici Güvenlik Doğrulaması' if purpose=='admin' else 'Kayıt doğrulaması'
    try:
        a.post_brevo(s,to,'ClipCut · '+title,
                     f'<h2>{title}</h2><p>Doğrulama kodunuz</p><strong>{code}</strong><p>{minutes} dakika geçerlidir. Kimseyle paylaşmayın.</p>')
    except Exception:
        with a.db() as c:
            c.execute('DELETE FROM challenges WHERE token=?',(token,))
        raise
    with a.db() as c:
        c.execute('DELETE FROM challenges WHERE binding=? AND created<?',(binding,stamp))
    return dict(challenge=token,minutes=minutes)


def consume(c,proof,s):
    a.require(s['brevo_api_key']==a.settings()['brevo_api_key'],'Ayarlar değişti. Tekrar deneyin.',409)
    if proof:
        a.require(c.execute('DELETE FROM challenges WHERE token=? AND binding=? AND expires>? AND attempts>0',
                            (*proof,a.now())).rowcount,'Kod kullanıldı veya süresi doldu.',403)

