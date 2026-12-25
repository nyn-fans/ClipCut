"""ClipCut v1.3.4 HTTP interface. Media bytes only travel towards the browser."""
import gzip
import logging
import math
import os
import tempfile
import threading
from functools import lru_cache
from pathlib import Path

from flask import Flask, Response, jsonify, request
from werkzeug.exceptions import HTTPException

import engine
import accounts
from preview import preview_source
from pin_proxy import pin_media
from youtube_preview import youtube_preview
from clients import monitor_proxy

app = Flask(__name__, static_folder='static', static_url_path='/static')
accounts.install(app)
app.register_blueprint(youtube_preview)
app.add_url_rule('/api/pin-media/<token>', view_func=pin_media)
app.config['MAX_CONTENT_LENGTH'] = 8192
slots = threading.BoundedSemaphore(int(os.getenv('CLIPCUT_FETCHES', '4')))
runtime = Path(__file__).resolve().parent / '.runtime'


@app.errorhandler(engine.ClipError)
def user_error(exc):
    return jsonify(error=str(exc)), exc.status


@app.errorhandler(HTTPException)
def http_error(exc):
    messages = {400: "İstek geçersiz. Lütfen bağlantıyı kontrol edin.",
                404: "İstenen sayfa bulunamadı.", 405: "Bu işlem desteklenmiyor.",
                413: "İstek çok büyük.", 415: "İstek biçimi desteklenmiyor."}
    return jsonify(error=messages.get(exc.code, "İşlem tamamlanamadı. Lütfen tekrar deneyin.")), exc.code


# Only public, bounded static files enter this cache. Never retain API results here.
@lru_cache(maxsize=32)
def compressed_asset(data):
    return gzip.compress(data, compresslevel=6, mtime=0)


@app.after_request
def headers(response):
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['X-Frame-Options'] = 'DENY'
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


@app.get('/')
def index():
    return app.send_static_file('index.html')


def source():
    data = request.get_json()
    if not isinstance(data, dict):
        raise engine.ClipError("Lütfen bir video bağlantısı girin.")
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


@app.post('/api/direct')
def direct():
    data, url = source()
    accounts.authorize_media(url,True)
    fmt = data.get('format','mp4')
    if fmt not in ('mp4','webm','mp3','m4a'):
        raise engine.ClipError('Geçersiz dosya biçimi.')
    audio = fmt in ('mp3','m4a')
    height = 0 if audio else data.get('height')
    if type(height) is not int or not 0 <= height <= 100000:
        raise engine.ClipError('Geçersiz çözünürlük.')
    if not slots.acquire(blocking=False):
        raise engine.ClipError('Sunucu meşgul.',503)
    try:
        try:
            tracks = engine.direct_sources(url,height,audio)
        except Exception as exc:
            app.logger.info('CDN lookup unavailable: %s',type(exc).__name__)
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
    if (not all(type(x) in (int, float) and 0 <= x <= 1e9 and math.isfinite(x) for x in (start, end))
            or end <= start or type(height) is not int):
        raise engine.ClipError("Geçerli bir başlangıç zamanı, bitiş zamanı ve çözünürlük seçin.")
    info = engine.metadata.resolve(url)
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
        size = path.stat().st_size

        def blocks():
            try:
                with path.open('rb') as handle:
                    while block := handle.read(256 * 1024):
                        yield block
            finally:
                cleanup()

        response = Response(blocks(), mimetype='audio/mp4' if audio_only else 'video/mp4')
        if path.name == 'prefix.mp4':
            response.headers['X-ClipCut-Start'] = '0'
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
    stop = runtime / 'stop'
    pid = runtime / 'pid'
    connections = {}
    proxy_options = {}
    if accounts.trusted_proxy:
        if accounts.trusted_proxy == '*':
            raise ValueError('CLIPCUT_TRUSTED_PROXY için tek bir IP adresi girin.')
        proxy_options = dict(trusted_proxy=accounts.trusted_proxy,
                             trusted_proxy_headers={'x-forwarded-proto', 'x-forwarded-host'})
    server = create_server(app, **proxy_options, host='0.0.0.0', port=9000, threads=8, map=connections,
                           max_request_body_size=8192, outbuf_high_watermark=2097152)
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
