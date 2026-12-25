"""Range validation and bounded-memory streaming for trusted media origins."""
import media_guard
import re
from contextlib import ExitStack
from urllib.parse import urlsplit

import requests
import yt_dlp
from flask import Response, abort, request
from yt_dlp.networking import Request
from yt_dlp.networking.exceptions import HTTPError, RequestError

CHUNK = 64 * 1024


def playback_headers(*sources):
    fields = requests.structures.CaseInsensitiveDict({'Accept-Encoding':'identity'})
    for source in sources:
        for key, value in (source or {}).items():
            if (key.lower() in ('user-agent','referer','origin','accept','accept-language','sec-fetch-site',
                                'sec-fetch-mode','sec-fetch-dest') and isinstance(value,str)
                    and not re.search(r'[\r\n]',value)):
                fields[key] = value
    return dict(fields)


def limits(spec, total):
    left, right = spec
    start = int(left) if left else max(0, total-int(right))
    end = min(total-1, int(right)) if left and right else total-1
    if start > end:
        abort(416)
    return start, end


def slice_blocks(blocks, skip, count):
    for block in blocks:
        if skip >= len(block):
            skip -= len(block)
            continue
        part = block[skip:][:count]
        skip = 0
        yield part
        if count is not None:
            count -= len(part)
            if count <= 0:
                break


def relay(url, headers, mime, *, proxy='', fetch=None, playlist=None):
    requested = None if playlist else request.headers.get('Range')
    fields = dict(headers)
    if requested:
        match = re.fullmatch(r'bytes=(\d{0,19})-(\d{0,19})', requested)
        if not match or not any(match.groups()):
            abort(416)
        fields['Range'] = requested
    elif mime == 'video/mp4' and not playlist:
        fields['Range'] = 'bytes=0-'

    stack = ExitStack()
    try:
        if not fetch:
            session = stack.enter_context(requests.Session())
            session.trust_env = False
            if proxy:
                session.proxies['https'] = proxy
            fetch = session.get
        media_guard.check(url)
        upstream = fetch(url, headers=fields, stream=True, allow_redirects=False, timeout=(5,15))
        stack.callback(upstream.close)
        status, meta = upstream.status_code, upstream.headers
        if status in (401,403,410):
            # Pipe only the requested bytes through yt-dlp's HTTP transport.
            ydl = stack.enter_context(media_guard.MediaDL(dict(quiet=True, cachedir=False,
                proxy=proxy, socket_timeout=15, retries=0), auto_init=False))
            source = stack.enter_context(ydl.urlopen(Request(url,headers=fields)))
            if urlsplit(source.url).hostname != urlsplit(url).hostname:
                abort(502)
            status, meta = source.status, source.headers
            read = source.read
            blocks = iter(lambda:read(CHUNK), b'')
        else:
            read = upstream.raw.read
            blocks = upstream.iter_content(CHUNK)
        if status not in (200,206):
            abort(416 if status == 416 else 502)
        if meta.get('Content-Encoding','identity').lower() != 'identity':
            abort(502)
        if playlist:
            return Response(playlist(read(2**20+1)), mimetype='application/vnd.apple.mpegurl')
        kind = meta.get('Content-Type','').split(';')[0].strip().lower()
        if mime.startswith('image/'):
            if kind not in ('image/jpeg','image/png','image/webp'):
                abort(502)
            mime = kind
        if kind in ('text/html','application/json','text/plain','application/xml'):
            abort(502)
        if mime == 'video/mp4' and kind not in ('','video/mp4','application/mp4','application/octet-stream',
                                                 'binary/octet-stream','video/x-m4v'):
            abort(502)
        length = int(meta['Content-Length']) if 'Content-Length' in meta else None
        skip = 0
        out = {}
        if status == 206:
            span = re.fullmatch(r'bytes (\d+)-(\d+)/(\d+)',meta.get('Content-Range',''))
            if not span:
                abort(502)
            start,end,total = map(int, span.groups())
            expected, last = limits(match.groups() if requested else ('0',''),total)
            if start != expected or not start <= end <= last or length not in (None,end-start+1):
                abort(502)
        elif requested and length is not None:
            total = length
            start,end = limits(match.groups(), total)
            skip = start
            status = 206
        elif requested and requested != 'bytes=0-':
            abort(502)
        if status == 206:
            length = end-start+1
            out['Content-Range'] = f'bytes {start}-{end}/{total}'
        if length is not None:
            out.update({'Content-Length':str(length),'Accept-Ranges':'bytes'})
        result = Response(slice_blocks(blocks,skip,length), status=status, headers=out, mimetype=mime)
        image_ext = {'image/jpeg':'jpg', 'image/png':'png', 'image/webp':'webp'}.get(mime)
        if image_ext:
            result.headers['Content-Disposition'] = f'inline; filename="ClipCut.{image_ext}"'
        result.call_on_close(stack.pop_all().close)
        return result
    except HTTPError as exc:
        exc.response.close()
        abort(416 if exc.status==416 else 502)
    except (RequestError,requests.RequestException,ValueError,OSError):
        abort(502)
    finally:
        stack.close()
