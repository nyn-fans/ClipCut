"""On-demand YouTube preview when the embedded player reports 101/150."""
import media_guard
import math
import os
import re
import secrets
import subprocess
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from urllib.parse import urlsplit

from flask import Blueprint, Response, abort, jsonify, request
from werkzeug.exceptions import BadGateway

import engine
from media_relay import playback_headers, relay

youtube_preview = Blueprint('youtube_preview', __name__)
_tickets = OrderedDict()
_lock = threading.Lock()
_slots = threading.BoundedSemaphore(3)


@dataclass(frozen=True)
class Preview:
    page: str
    client: str
    tracks: tuple
    proxy: str
    duration: float | None
    rank: tuple

    @property
    def fragmented(self):
        return len(self.tracks) == 2


def google_media(address):
    try:
        parts = urlsplit(address)
        return (parts.scheme == 'https' and
                re.fullmatch(r'[a-z0-9.-]+\.googlevideo\.com', parts.netloc) and
                parts.path == '/videoplayback' and not re.search(r'[\s\\]', address))
    except ValueError:
        return False


def video_rank(fmt):
    return (fmt['vcodec'].startswith(('avc','h264')), fmt.get('height') or 0,
            fmt.get('fps') or 0, fmt.get('tbr') or 0)


def candidates(url, client, opts, info):
    formats = [f for f in info.get('formats') or [info]
               if f.get('protocol') == 'https' and not f.get('has_drm')
               and not f.get('fragments') and google_media(f.get('url') or '')]
    videos = [f for f in formats if f.get('ext') == 'mp4' and f.get('vcodec') not in (None,'none')]
    progressive = [f for f in videos if f.get('acodec') not in (None,'none')]
    silent = [f for f in videos if f.get('acodec') == 'none']
    audio = [f for f in formats if f.get('vcodec') == 'none' and f.get('ext') in ('m4a','mp4')
             and f.get('acodec') not in (None,'none')]

    def build(*tracks):
        urls = tuple((f['url'], playback_headers(opts.get('http_headers'),info.get('http_headers'),
                                                f.get('http_headers'))) for f in tracks)
        proxy = engine.WARP_HTTP if opts.get('proxy') == engine.WARP_SOCKS else ''
        return Preview(url,client,urls,proxy,engine.media.positive(info.get('duration')),
                       video_rank(tracks[0]))

    direct = build(max(progressive,key=video_rank)) if progressive else None
    pair = None
    if silent and audio:
        sound = max(audio,key=lambda f: (f['acodec'].startswith(('mp4a','aac')),f.get('abr') or 0))
        pair = build(max(silent,key=video_rank),sound)
    return direct, pair


def resolve_stream(url, retry=False, previous=None, progressive_only=False):
    clients = engine.YOUTUBE_CLIENTS
    index = clients.index(previous.client)+1 if previous else int(retry)
    clients = clients[index:]+clients[:index]
    best = repeated = None
    for attempt,client in enumerate(clients,1):
        if best and attempt > 3:
            break
        opts = engine.youtube_options(client, skip_download=True, socket_timeout=4,
                                      retries=0, extractor_retries=0, check_formats=False)
        try:
            with engine.open_ydl(url, opts) as ydl:
                info = ydl.extract_info(url, download=False)
        except Exception as exc:
            error = engine.youtube_terminal_error(exc)
            if error and (error.status == 429 or any(reason in str(exc).lower()
                          for reason in ('private video','confirm your age'))):
                raise error from exc
            engine.log.info('[YouTube preview] %s: %s',client,type(exc).__name__)
            continue
        if not info or info.get('is_live') or info.get('entries') is not None:
            continue
        direct, pair = candidates(url,client,opts,info)
        if direct:
            if not previous or previous.tracks != direct.tracks:
                return direct
            repeated = direct
        if pair and not progressive_only:
            if not best or pair.rank > best.rank:
                best = pair
            if retry or attempt >= 3:
                return best
        engine.log.info('[YouTube preview] %s: %s',client,'adaptive' if pair else 'no new MP4')
    if best or repeated:
        return best or repeated
    raise engine.ClipError('Bu video için sesli MP4 önizlemesi bulunamadı.', 422)


def lookup(ticket):
    with _lock:
        item = _tickets.get(ticket)
        if item and item[0] > time.monotonic():
            return item[1]
        _tickets.pop(ticket,None)


@youtube_preview.post('/api/youtube-preview')
def create_preview():
    data = request.get_json()
    if not isinstance(data, dict) or data.get('code') not in (101, 150):
        abort(400)
    url, platform = engine.source_url(data.get('url'))
    if platform != 'YouTube':
        abort(400)
    previous = lookup(data['previous']) if isinstance(data.get('previous'),str) else None
    if previous and previous.page != url:
        abort(400)
    if not _slots.acquire(blocking=False):
        abort(503)
    try:
        stream = resolve_stream(url, data.get('retry') is True, previous)
    finally:
        _slots.release()
    ticket = secrets.token_urlsafe(24)
    with _lock:
        _tickets[ticket] = (time.monotonic()+3600, stream)
        if len(_tickets) > 256:
            _tickets.popitem(last=False)
    return jsonify(kind='video', url='/api/youtube-media/'+ticket,
                   fragmented=stream.fragmented, duration=stream.duration)


def mux_preview(stream, start):
    # A fragmented pipe has no byte index. A seek opens a new pipe at the selected time.
    cmd = ['ffmpeg','-nostdin','-hide_banner','-loglevel','error']
    for address, fields in stream.tracks:
        media_guard.check(address)
        agent, extra = engine.ffmpeg_headers(fields)
        cmd += ['-protocol_whitelist','https,tls,tcp,httpproxy,http','-rw_timeout','10000000',
                '-user_agent',agent]
        if extra:
            cmd += ['-headers',extra]
        if stream.proxy:
            cmd += ['-http_proxy',stream.proxy]
        if start:
            cmd += ['-ss',f'{start:.3f}']
        cmd += ['-i',address]
    cmd += ['-map','0:v:0','-map','1:a:0','-c','copy','-f','mp4',
            '-movflags','frag_keyframe+empty_moov+default_base_moof','-frag_duration','1000000','pipe:1']
    env = {k:v for k,v in os.environ.items() if not k.lower().endswith('_proxy')}
    try:
        process = subprocess.Popen(cmd,shell=False,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                                   stdin=subprocess.DEVNULL,env=env)
    except OSError:
        abort(502)

    def close():
        if process.poll() is None:
            process.kill()
        process.wait()
        process.stdout.close()

    def blocks():
        while chunk := process.stdout.read1(65536):
            yield chunk

    deadline = threading.Timer(22,process.kill)
    deadline.daemon = True
    deadline.start()
    try:
        first = process.stdout.read(12)
        if first[4:8] != b'ftyp':
            abort(502)
    except Exception:
        close()
        raise
    finally:
        deadline.cancel()

    def body():
        yield first
        yield from blocks()

    response = Response(body(),mimetype='video/mp4',headers={'Accept-Ranges':'none'})
    response.call_on_close(close)
    return response


@youtube_preview.get('/api/youtube-media/<ticket>')
def youtube_media(ticket):
    stream = lookup(ticket)
    if not stream:
        abort(404)
    if not _slots.acquire(blocking=False):
        abort(503)
    try:
        if stream.fragmented and request.method == 'HEAD':
            response = Response(mimetype='video/mp4',headers={'Accept-Ranges':'none'})
            response.automatically_set_content_length = False
        elif stream.fragmented:
            start = request.args.get('start',0.0,type=float)
            if not math.isfinite(start) or not 0 <= start < (stream.duration or 1e9):
                abort(400)
            response = mux_preview(stream,start)
        else:
            for attempt in range(3):
                address, fields = stream.tracks[0]
                try:
                    response = relay(address,fields,'video/mp4',proxy=stream.proxy)
                    break
                except BadGateway:
                    # Never splice different representations into an existing byte range.
                    if attempt == 2 or not request.headers.get('Range','bytes=0-').startswith('bytes=0-'):
                        raise
                    stream = resolve_stream(stream.page,True,stream,progressive_only=True)
                    with _lock:
                        if ticket in _tickets:
                            _tickets[ticket] = (_tickets[ticket][0],stream)
    except Exception:
        _slots.release()
        raise
    response.call_on_close(_slots.release)
    return response
