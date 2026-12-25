"""ClipCut v1.5.5 HTTP interface. Media bytes only travel towards the browser."""
import media_guard
import gzip
from html import escape
import time
import secrets
import sqlite3
import diagnostics
import logging
import math
import os
import tempfile
import threading
from functools import lru_cache
from pathlib import Path

from flask import Flask, Response, jsonify, request, send_file, abort
from werkzeug.exceptions import HTTPException

from werkzeug.middleware.proxy_fix import ProxyFix

import engine
import accounts
from preview import preview_source
from pin_proxy import pin_media
from youtube_preview import youtube_preview
from clients import monitor_proxy

app = Flask(__name__, static_folder='static', static_url_path='/static')
app.config['PUBLIC_ORIGIN'] = os.getenv('CLIPCUT_URL') or 'https://clip-cut.xyz'
accounts.install(app)

# Forwarding headers are only authoritative on the configured single proxy hop.
_direct_app = app.wsgi_app
_proxy_app = ProxyFix(_direct_app, x_for=1, x_proto=1, x_host=1, x_port=0, x_prefix=0)

def dispatch_proxy(environ, start_response):
    peer = environ.get('REMOTE_ADDR')
    if accounts.trusted_proxy and peer == accounts.trusted_proxy:
        return _proxy_app(environ, start_response)
    return _direct_app(environ, start_response)

app.wsgi_app = dispatch_proxy
app.register_blueprint(youtube_preview)
app.add_url_rule('/api/pin-media/<token>', view_func=pin_media)
app.config['MAX_CONTENT_LENGTH'] = 8192
slots = threading.BoundedSemaphore(int(os.getenv('CLIPCUT_FETCHES', '4')))
runtime = Path(__file__).resolve().parent / '.runtime'


@app.errorhandler(media_guard.UnsafeMedia)
def rejected_media(_):
    return jsonify(error='Medya adresi doğrulanamadı.'),422


@app.errorhandler(engine.ClipError)
def user_error(exc):
    if exc.status>=500:
        diagnostics.failure('Medya HTTP '+str(exc.status),exc)
    return jsonify(error=str(exc)), exc.status


@app.errorhandler(HTTPException)
def http_error(exc):
    messages = {400: "İstek geçersiz. Lütfen bağlantıyı kontrol edin.",
                404: "İstenen sayfa bulunamadı.", 405: "Bu işlem desteklenmiyor.",
                413: "İstek çok büyük.", 415: "İstek biçimi desteklenmiyor."}
    messages.update({
        401:'Giriş yapmanız gerekiyor.',403:'Bu işlem için izniniz yok.',
        408:'İstek zaman aşımına uğradı.',416:'İstenen medya aralığı kaynakta bulunamadı.',
        429:'Çok fazla istek gönderildi. Lütfen biraz bekleyin.',
        500:'Sunucu isteği işlerken hata oluştu.',
        502:'Medya kaynağı geçerli bir akış döndürmedi. Bağlantıyı yeniden yükleyin.',
        503:'Sunucu şu anda yoğun. Birkaç saniye sonra yeniden deneyin.',
        504:'Kaynak sunucu zamanında yanıt vermedi.'})
    if exc.code>=500:
        diagnostics.failure('HTTP '+str(exc.code),exc)
    return jsonify(error=messages.get(exc.code, f'Sunucu isteği reddetti (HTTP {exc.code}).')), exc.code


@app.errorhandler(Exception)
def internal_error(exc):
    diagnostics.failure('Sunucu hatası',exc)
    if isinstance(exc,sqlite3.OperationalError):
        if getattr(exc,'sqlite_errorcode',0) & 255 in (sqlite3.SQLITE_BUSY,sqlite3.SQLITE_LOCKED):
            return jsonify(error='Veritabanı meşgul. Beş saniye sonra yeniden deneyin.'),503
        return jsonify(error='Veritabanına erişilemedi. Sunucu dosya izinlerini ve disk alanını kontrol edin.'),500
    if isinstance(exc,TimeoutError):
        return jsonify(error='Kaynak bağlantısı zaman aşımına uğradı.'),504
    names={'resolve':'Video bilgileri alınamadı','preview':'Önizleme oluşturulamadı',
           'get_range':'Medya aralığı indirilemedi','direct':'CDN bağlantısı alınamadı'}
    return jsonify(error=names.get(request.endpoint,'Sunucu isteği işleyemedi')+
                   '. Hata kodu: '+request.environ.get('cc.id','-')),500


# Reserve worker capacity for authentication, payments and the dashboard.
media_capacity = threading.BoundedSemaphore(40)

@app.before_request
def begin_request():
    env=request.environ
    env['cc.id']=secrets.token_hex(6)
    env['cc.start']=time.monotonic()
    if request.endpoint in ('resolve','preview','get_range','direct','pin_media') or request.blueprint=='youtube_preview':
        if not media_capacity.acquire(blocking=False):
            return jsonify(error='Medya sunucusu yoğun. Birkaç saniye sonra yeniden deneyin.'),503,{'Retry-After':'3'}
        env['cc.media']=True


@app.teardown_request
def release_on_error(exc):
    if request.environ.pop('cc.media',False):
        media_capacity.release()


@app.after_request
def trace_response(response):
    env=request.environ
    ident=env.get('cc.id','-')
    response.headers['X-Request-ID']=ident
    elapsed=time.monotonic()-env.get('cc.start',time.monotonic())
    if response.status_code>=400 or elapsed>=1 or request.endpoint=='payments.checkout':
        diagnostics.log.info('%s HTTP %d %.3fs',diagnostics.context(),response.status_code,elapsed)
    if env.pop('cc.media',False):
        if response.is_streamed:
            route=diagnostics.context()
            started=env['cc.start']
            def done():
                media_capacity.release()
                total=time.monotonic()-started
                if total>=1:
                    diagnostics.log.info('%s stream closed %.3fs',route,total)
            response.call_on_close(done)
        else:
            media_capacity.release()
    return response


# Only public, bounded static files enter this cache. Never retain API results here.
@lru_cache(maxsize=32)
def compressed_asset(data):
    return gzip.compress(data, compresslevel=6, mtime=0)


@app.after_request
def headers(response):
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    response.headers['X-Frame-Options'] = 'SAMEORIGIN'
    asset = request.endpoint == 'static' or request.endpoint == 'index'
    if request.path.startswith('/api'):
        response.headers['Cache-Control'] = 'no-store'
    elif asset and response.status_code in (200, 206, 304):
        response.headers['Cache-Control'] = ('public, max-age=604800'
                                            if request.endpoint == 'static' and not request.path.endswith('.html') else 'no-cache')
        if request.path.endswith('.webp'):
            response.mimetype = 'image/webp'

    # Leave binary downloads and byte ranges streaming directly to the client.
    if (response.mimetype.startswith('text/') or response.is_json
            or response.mimetype in ('application/javascript', 'image/svg+xml')):
        response.vary.add('Accept-Encoding')
        tag, _ = response.get_etag()
        if tag and response.status_code in (200, 304):
            response.set_etag(tag, weak=True)
        if (response.status_code not in (204, 206, 304) and not response.content_encoding
                and request.accept_encodings['gzip'] > 0):
            response.direct_passthrough = False
            body = response.get_data()
            response.set_data(compressed_asset(body) if asset and response.status_code == 200
                              else gzip.compress(body, compresslevel=6, mtime=0))
            response.headers['Content-Encoding'] = 'gzip'
    return response


@app.get('/google1bd8728b7a9840dd.html')
def google_verification():
    return Response('google-site-verification: google1bd8728b7a9840dd.html',
                    content_type='text/plain; charset=utf-8')


@app.get('/robots.txt')
def robots():
    return Response("User-agent: *\nAllow: /\nDisallow: /nyn\nDisallow: /api/\n"
                    "Sitemap: https://clip-cut.xyz/sitemap.xml\n", mimetype='text/plain')


@app.get('/sitemap.xml')
def sitemap():
    return Response("""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>https://clip-cut.xyz/</loc></url>
</urlset>""", mimetype='application/xml')


@app.get('/')
def index():
    page = (Path(app.static_folder) / 'index.html').read_bytes()
    code = accounts.one('SELECT google_site_verification FROM site_settings')[0]
    if code:
        tag = f'<meta name="google-site-verification" content="{escape(code, quote=True)}">'
        page = page.replace(b'</head>', tag.encode() + b'\n</head>', 1)
    if snow_available():
        page = page.replace(b'</body>', SNOW_TAG.encode() + b'</body>')
    response = Response(page, mimetype='text/html')
    response.add_etag()
    return response.make_conditional(request)


SNOW_FILE = Path(app.root_path) / 'snow' / 'snow.js'
SNOW_TAG = '<script src="/snow/snow.js?v=1.5.5" defer></script>'


def snow_available():
    try:
        return (os.path.exists(SNOW_FILE.parent) and os.path.isfile(SNOW_FILE)
                and SNOW_FILE.resolve() == SNOW_FILE)
    except (OSError, RuntimeError):
        return False


@app.get('/snow/snow.js')
def snow_script():
    if not snow_available():
        abort(404)
    try:
        return send_file(SNOW_FILE, mimetype='application/javascript', max_age=0)
    except FileNotFoundError:
        abort(404)


@app.context_processor
def optional_snow():
    return {'snow_tag': SNOW_TAG if snow_available() else ''}


def source():
    data = request.get_json()
    if not isinstance(data, dict):
        raise engine.ClipError("Lütfen bir video bağlantısı girin.")
    if any(key in data and (type(data[key]) is not int or not 0<=data[key]<=16384)
           for key in ('height','resolution')):
        raise engine.ClipError('Geçersiz çözünürlük.')
    if data.get('format','mp4') not in ('mp4','webm','mp3','m4a') or any(
            data[key] not in ('16:9','9:16','1:1','4:5') for key in ('ratio','aspect_ratio','aspectRatio') if key in data):
        raise engine.ClipError('Geçersiz biçim veya en boy oranı.')
    url, platform = engine.source_url(data.get('url'))
    if data.get('platform', platform) != platform:
        raise engine.ClipError(f"Bu bağlantı için {platform} sekmesini seçin.")
    return data, url


@app.post('/api/resolve')
def resolve():
    _, url = source()
    return jsonify(engine.metadata.resolve(url))


@app.post('/api/preview')
def preview():
    data, url = source()
    if data.get('directVideo') is True:
        return jsonify(preview_source(url, direct_video=True))
    return jsonify(preview_source(url, retry=data.get('retry') is True))


def valid_interval(start,end):
    return (all(type(x) in (int,float) and 0<=x<=1e9 and math.isfinite(x) for x in (start,end))
            and start<end)


@app.post('/api/direct')
def direct():
    data, url = source()
    accounts.authorize_media(url,True)
    fmt = data.get('format','mp4')
    if fmt not in ('mp4','webm','mp3','m4a'):
        raise engine.ClipError('Geçersiz dosya biçimi.')
    audio = fmt in ('mp3','m4a')
    height = 0 if audio else data.get('height')
    cached=engine.metadata.get(url)
    allowed=(cached or {}).get('heights') or (0,144,240,360,480,540,720,1080,1440,2160,4320)
    if (type(height) is not int or not 0 <= height <= 16384 or (not audio and height not in allowed)
            or (('start' in data or 'end' in data) and not valid_interval(data.get('start'),data.get('end')))):
        raise engine.ClipError('Geçersiz çözünürlük.')
    if not slots.acquire(blocking=False):
        raise engine.ClipError('Sunucu meşgul.',503)
    try:
        try:
            tracks = engine.direct_sources(url,height,audio)
        except Exception as exc:
            diagnostics.failure('CDN sorgusu başarısız, aralık indirme deneniyor',exc)
            tracks = []
        return jsonify(tracks=tracks)
    finally:
        slots.release()


@app.post('/api/range')
def get_range():
    data, url = source()
    accounts.authorize_media(url,False)
    start, end, height = (data.get(k) for k in ('start', 'end', 'height'))
    output_format = data.get('format','mp4')
    if output_format not in ('mp4','webm','mp3','m4a'):
        raise engine.ClipError('Geçersiz dosya biçimi.')
    audio_only = output_format in ('mp3','m4a')
    if audio_only:
        height = 0
    if not valid_interval(start,end) or type(height) is not int or not 0<=height<=16384:
        raise engine.ClipError("Geçerli bir başlangıç zamanı, bitiş zamanı ve çözünürlük seçin.")
    info = engine.metadata.resolve(url)
    if info.get('kind')=='image':
        raise engine.ClipError('Pinterest görselleri için Görseli İndir düğmesini kullanın.',422)
    duration = info['duration']
    if not duration:
        # Browser measurements are local to this request. Never put them in the shared cache.
        duration = data.get('previewDuration')
        if type(duration) not in (int, float) or not 0 < duration <= 1e9:
            raise engine.ClipError("Süreyi almak için önce videoyu oynatın.")
    if end > duration or (not audio_only and height not in info['heights']):
        raise engine.ClipError("Seçilen aralık veya çözünürlük kullanılamıyor. Videoyu yeniden yükleyin.")
    if not slots.acquire(blocking=False):
        raise engine.ClipError("Sunucu şu anda yoğun. Biraz sonra tekrar deneyin.", 503)
    try:
        runtime.mkdir(exist_ok=True)
        job = tempfile.TemporaryDirectory(prefix='clip-', dir=runtime)
    except Exception:
        slots.release()
        raise

    closed = False

    def cleanup():
        nonlocal closed
        if not closed:
            closed = True
            try:
                job.cleanup()
                app.logger.info("temp_cleanup · Geçici dosyalar temizlendi · %s", Path(job.name).name)
            finally:
                slots.release()

    try:
        path = engine.fetch_range(url, height, start, end, Path(job.name),
                                  **({'audio_only': True} if audio_only else {}))
        if (path.is_symlink() or not path.is_file() or path.stat().st_nlink!=1
                or not path.resolve(strict=True).is_relative_to(Path(job.name).resolve(strict=True))
                or path.suffix.lower() not in ('.mp4','.webm','.mkv','.mov','.m4v','.m4a')):
            raise engine.ClipError('Geçersiz çıktı dosyası.',502)
        size = path.stat().st_size

        def blocks():
            try:
                with path.open('rb') as handle:
                    while block := handle.read(256 * 1024):
                        yield block
            finally:
                cleanup()

        response = Response(blocks(), mimetype='audio/mp4' if audio_only else 'video/mp4')
        response.headers['Content-Disposition'] = f'attachment; filename="ClipCut.{output_format}"'
        response.headers['X-Accel-Buffering'] = 'no'
        response.content_length = size
        response.call_on_close(cleanup)  # Includes clients that disconnect before the first read.
        return response
    except Exception:
        cleanup()
        raise


def serve():
    import static_ffmpeg
    from waitress import create_server
    from waitress import wasyncore

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    static_ffmpeg.add_paths(weak=True)
    runtime.mkdir(exist_ok=True)
    diagnostics.start(runtime)
    stop = runtime / 'stop'
    pid = runtime / 'pid'
    connections = {}
    proxy_options = {}
    if accounts.trusted_proxy:
        if accounts.trusted_proxy == '*':
            raise ValueError('CLIPCUT_TRUSTED_PROXY için tek bir IP adresi girin.')
        proxy_options = dict(trusted_proxy=accounts.trusted_proxy,
                             trusted_proxy_headers={'x-forwarded-for', 'x-forwarded-proto', 'x-forwarded-host'})
    server = create_server(app, **proxy_options, host='0.0.0.0', port=9000, threads=64, connection_limit=500,
                           channel_timeout=360, cleanup_interval=10, backlog=2048, map=connections,
                           max_request_body_size=1048576, outbuf_high_watermark=2097152)
    stop.unlink(missing_ok=True)
    pid.write_text(str(os.getpid()))
    monitor_proxy()
    print(f"ClipCut v{engine.VERSION} | 0.0.0.0:9000 | http://localhost:9000", flush=True)
    logging.info("[yt-dlp] %s · Video bağlantıları için hazır.", engine.yt_dlp.version.__version__)
    try:
        while not stop.exists():
            wasyncore.loop(timeout=0.4, count=1, map=connections)
    except KeyboardInterrupt:
        pass
    finally:
        server.close()
        wasyncore.close_all(connections)
        server.task_dispatcher.shutdown(timeout=310)
        pid.unlink(missing_ok=True)
        stop.unlink(missing_ok=True)


if __name__ == '__main__':
    serve()
