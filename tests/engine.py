"""ClipCut's only media operations on the server are seek, stream copy and mux."""
import logging
import math
import os
import re
import subprocess
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, wait
from urllib.parse import parse_qs, urlsplit

import yt_dlp
from yt_dlp.postprocessor.common import PostProcessor
import clients
import media_metadata as media
import social_links
from clients import HEADER_ROTATOR, WARP_HTTP, WARP_SOCKS, network_options

log = logging.getLogger("clipcut")
VERSION = "1.3.4"
# yt-dlp calls the TVHTML5 player "tv". Each attempt gets a fresh YoutubeDL.
YOUTUBE_CLIENTS = ('android_vr', 'web_safari', 'mweb', 'tv', 'web_embedded')
PROVIDERS = {
    "YouTube": ("youtube.com", "youtu.be", "youtube-nocookie.com"),
    "Kick": ("kick.com",),
    "Instagram": ("instagram.com",),
    "TikTok": ("tiktok.com",),
    "Twitch": ("twitch.tv",),
    **social_links.PROVIDERS,
}


class ClipError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def youtube_url(u):
    # A watch link with a list parameter otherwise dispatches to YoutubeTab.
    path = u.path.strip('/')
    if u.hostname == 'youtu.be' or u.hostname.endswith('.youtu.be'):
        video_id = path
    elif path == 'watch':
        video_id = parse_qs(u.query).get('v', [''])[0]
    elif path.startswith(('shorts/', 'embed/', 'live/', 'v/')):
        video_id = path.split('/', 1)[1]
    else:
        video_id = ''
    if not re.fullmatch(r'[A-Za-z0-9_-]{11}', video_id):
        raise ClipError("Geçerli bir YouTube video bağlantısı girin. Oynatma listesi bağlantıları desteklenmiyor.")
    return 'https://www.youtube.com/watch?v=' + video_id


def source_url(value):
    try:
        if isinstance(value, str):
            value = value.strip()
            # Upgrade pasted YouTube share links before the normal HTTPS checks.
            value = re.sub(r'^(?:http://)?(?=(?:(?:www|m|music)\.)?(?:youtu\.be|youtube(?:-nocookie)?\.com)/)',
                           'https://', value, count=1, flags=re.I)
        if not isinstance(value, str) or len(value) > 2048 or re.search(r'[\s\\\x00-\x1f]', value):
            raise ValueError
        u = urlsplit(value)
        if u.scheme != 'https' or u.username is not None or u.port not in (None, 443):
            raise ValueError
        for platform, domains in PROVIDERS.items():
            if any(u.hostname == d or (u.hostname or '').endswith('.' + d) for d in domains):
                if platform == 'YouTube':
                    return youtube_url(u), platform
                if platform == 'Twitch':
                    path = u.path.rstrip('/')
                    if u.hostname == 'clips.twitch.tv' and re.fullmatch(r'/[A-Za-z0-9_-]+', path):
                        return 'https://clips.twitch.tv'+path, platform
                    if u.hostname in ('www.twitch.tv','twitch.tv','m.twitch.tv') and re.fullmatch(
                            r'/(?:videos/[0-9]+|[A-Za-z0-9_]+/clip/[A-Za-z0-9_-]+)', path):
                        return 'https://www.twitch.tv'+path, platform
                    raise ClipError('Twitch klip veya kayıtlı video bağlantısı girin.')
                if platform in social_links.PROVIDERS:
                    return social_links.normalize(u, platform), platform
                if platform == 'TikTok' and u.hostname == 'tiktok.com':
                    u = u._replace(netloc='www.tiktok.com')
                return u._replace(fragment='').geturl(), platform
    except social_links.LinkError as exc:
        raise ClipError(str(exc), 422) from exc
    except ValueError:
        pass
    raise ClipError("Desteklenen platformlardan herkese açık bir videonun HTTPS bağlantısını girin.")


class MetadataCache:
    def __init__(self, ttl=3600, capacity=500):
        self.entries = OrderedDict()
        self.ttl, self.capacity = ttl, capacity
        self.lock = threading.Lock()
        self.gates = [threading.Lock() for _ in range(64)]

    def get(self, key):
        with self.lock:
            item = self.entries.get(key)
            if item and item[0] > time.monotonic():
                self.entries.move_to_end(key)
                log.info("[yt-dlp] cache_hit · Video bilgileri önbellekten alındı.")
                return item[1]
            self.entries.pop(key, None)

    def resolve(self, url):
        url, platform = source_url(url)
        # Collapse simultaneous lookups of the same source. Never cache signed media URLs.
        with self.gates[hash(url) % len(self.gates)]:
            entry = self.get(url)
            if entry:
                return entry
            result = resolve_retry(url)
            if platform == 'YouTube' and max(result['heights']) <= 360:
                return result
            with self.lock:
                ttl = self.ttl if result['duration'] else min(60, self.ttl)
                if result.get('isLive'):
                    ttl = min(ttl, 15)
                elif platform == 'YouTube' and not {1440, 2160}.issubset(result['heights']):
                    ttl = min(ttl, 90)
                self.entries[url] = (time.monotonic() + ttl, result)
                if len(self.entries) > self.capacity:
                    self.entries.popitem(last=False)
            return result


metadata = MetadataCache()


class ExtractorLog:
    """yt-dlp writes to this adapter instead of stderr when a logger is installed."""
    @staticmethod
    def debug(message):
        log.debug("[yt-dlp] %s", message)

    @staticmethod
    def warning(message):
        log.warning("[yt-dlp] %s", message)

    @staticmethod
    def error(message):
        log.error("[yt-dlp] %s", message)


def log_download_error(stage, exc):
    # DownloadError may wrap an extractor exception with its own traceback.
    detail = getattr(exc, 'exc_info', None)
    log.error("[yt-dlp] %s · %s: %s", stage, type(exc).__name__, exc,
              exc_info=detail if detail and detail[0] else True)


def youtube_player(client):
    return {'youtube': {'player_client': [client]}}


def youtube_options(client, **overrides):
    # Keep yt-dlp's native request headers. Only the existing proxy route is shared.
    for key in ('http_headers', 'impersonate', 'cookiefile', 'cookiesfrombrowser', 'extractor_args'):
        overrides.pop(key, None)
    return {
        'logger': ExtractorLog(),
        'quiet': True, 'no_warnings': False, 'noprogress': True, 'noplaylist': True, 'cachedir': False,
        'playlistend': 1, 'socket_timeout': 20, 'retries': 3,
        'js_runtimes': {'node': {}, 'deno': {}},
        'proxy': clients.proxy,
        'extractor_args': youtube_player(client),
        **overrides,
    }


def options(url='', headers=None, *, youtube_client=YOUTUBE_CLIENTS[0], **overrides):
    if url and source_url(url)[1] == 'YouTube':
        return youtube_options(youtube_client, **overrides)
    return {
        'logger': ExtractorLog(),
        'quiet': True, 'no_warnings': True, 'noprogress': True, 'noplaylist': True, 'cachedir': False,
        'playlistend': 1, 'socket_timeout': 20, 'retries': 3,
        'js_runtimes': {'node': {}, 'deno': {}},
        **network_options(url, headers),
        **overrides,
    }


class RangeHeightsPP(PostProcessor):
    """Make label-only formats selectable by yt-dlp on the fresh export lookup."""
    def __init__(self, ydl, url):
        super().__init__(ydl)
        self.url = url

    def run(self, info):
        tracks = info.get('formats') or [info]
        if len(tracks) > 1 and source_url(self.url)[1] != 'YouTube':
            probe_missing(info, tracks, self.url, self._downloader.params.get('http_headers'))
        for track in tracks:
            height = media.video_height(track)
            if height:
                track['height'] = height
        return [], info


def open_ydl(url, opts):
    ydl = yt_dlp.YoutubeDL(opts)
    if opts.get('download_ranges'):
        ydl.add_post_processor(RangeHeightsPP(ydl, url), when='pre_process')
    if url.startswith('https://www.pinterest.com/pin/'):
        from pinterest_video import PinterestIE
        ydl.add_info_extractor(PinterestIE())
    return ydl


def failure(exc):
    msg = str(exc).lower()
    if 'http error 429' in msg or 'too many requests' in msg:
        return ClipError("Platform istek sınırına ulaştı. Lütfen daha sonra tekrar deneyin.", 429)
    if 'private video' in msg or 'confirm your age' in msg or 'video unavailable' in msg:
        return ClipError("Video gizli, erişimi kısıtlanmış veya yayından kaldırılmış.", 403)


def youtube_terminal_error(exc):
    # A verification prompt can start with "Video unavailable" on just one client.
    msg = str(exc).lower()
    if ('not a bot' in msg or 'sign in' in msg) and not any(
            reason in msg for reason in ('private video', 'confirm your age', 'http error 429', 'too many requests')):
        return None
    return failure(exc)


def extraction_error(exc):
    msg = str(exc).lower()
    if 'no suitable extractor' in msg or 'unsupported url' in msg:
        return ClipError("Bu bağlantı için uygun bir video çıkarıcı bulunamadı. Doğrudan video bağlantısını deneyin.", 422)
    if 'winerror 10013' in msg:
        return ClipError("Windows ağ bağlantısını engelledi (WinError 10013). Sunucunun ağ izinlerini kontrol edin.", 503)
    if 'timed out' in msg or 'timeout' in msg:
        return ClipError("Platform zamanında yanıt vermedi. Lütfen yeniden deneyin.", 504)
    if 'not a bot' in msg or 'sign in' in msg:
        return ClipError("Platform doğrulama istiyor. Başka bir herkese açık video deneyin veya dosyayı cihazınızdan açın.", 403)
    return ClipError("Video bilgileri alınamadı. Bağlantıyı kontrol edin veya cihazınızdan bir dosya seçin.", 502)


# Limit concurrent container reads across all requests. Never transcode on the server.
probe_pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix='metadata')


def probe_missing(info, records, url, headers, need_duration=False):
    """Probe each distinct unlabelled stream at most once, even in mixed quality lists."""
    by_address = {}
    for track in records:
        if not media.video_track(track):
            continue
        address = media.media_address(track)
        if address and address != url:
            by_address.setdefault(address, []).append(track)
    if not by_address:
        return None, False

    missing = []
    for address, tracks in by_address.items():
        known = next((h for t in tracks if (h := media.video_height(t))), None)
        if known:
            for track in tracks:
                if not media.video_height(track):
                    track['height'] = known
        else:
            missing.append(address)
    if need_duration and not missing:
        # Prefer a playable file over a segmented stream or separate video.
        missing.append(min(by_address, key=lambda address: (
            by_address[address][0].get('protocol') in ('m3u8', 'm3u8_native', 'http_dash_segments'),
            by_address[address][0].get('acodec') == 'none')))
    if not missing:
        return None, True

    def measure(address):
        track = by_address[address][0]
        agent, fields = ffmpeg_headers(headers or network_options(url)['http_headers'],
                                       info.get('http_headers'), track.get('http_headers'))
        return media.probe(track, address, agent, fields)

    tasks = {address: probe_pool.submit(measure, address) for address in missing}
    done, pending = wait(tasks.values(), timeout=5.5)
    for task in pending:
        task.cancel()
    duration = None
    for address, task in tasks.items():
        if task in done:
            measured, height = task.result()
            duration = duration or measured
            if height and height >= 1:
                for track in by_address[address]:
                    if not media.video_height(track):
                        track['height'] = int(height)
    return duration, True


def social_metadata(info, url, headers):
    records = list(media.streams(info))
    records.sort(key=lambda f: f.get('vcodec') == 'none')
    duration = media.duration_from_metadata(records)
    measured, playable = probe_missing(info, records, url, headers, need_duration=not duration)
    heights = {h for f in records if (h := media.video_height(f))}
    if not heights and playable:
        heights.add(0)  # Single URL with no reported dimensions, e.g. some Kick clips.
    return duration or measured, sorted(heights)


class IncompleteYouTube(ClipError):
    """A client returned metadata without a usable duration or video track."""


class VideoMetadata(dict):
    # Private routing hint, never serialized into the JSON response.
    native_only = frozenset()


def describe(info, url, headers=None):
    live = bool(info and (info.get('is_live') or info.get('live_status') == 'is_live'))
    if not info or (live and source_url(url)[1] != 'YouTube') or info.get('_type') in ('playlist', 'multi_video'):
        raise ClipError("Canlı yayın veya oynatma listesi yerine tek bir kayıtlı video seçin.")
    if source_url(url)[1] == 'YouTube':
        duration = media.duration_from_metadata(list(media.streams(info)))
        if live:
            epoch = media.positive(info.get('release_timestamp'))
            duration = max(0, time.time() - epoch) if epoch and epoch < time.time() else duration
        # Include separate video tracks irrespective of acodec. Ignore audio and storyboards.
        heights = sorted({h for f in media.streams(info) if (h := media.video_height(f))})
        if not heights:
            raise IncompleteYouTube("Bu video için kullanılabilir bir çözünürlük bulunamadı.")
    else:
        duration, heights = social_metadata(info, url, headers)
    if not heights:
        raise ClipError("Bu video için kullanılabilir bir çözünürlük bulunamadı.")
    thumbs = [t for t in info.get('thumbnails') or [] if t.get('url')]
    poster = max(thumbs, key=lambda t: (t.get('width') or 0)*(t.get('height') or 0),
                 default={}).get('url') or info.get('thumbnail') or ''
    return VideoMetadata(**media.dimensions(info), **({'isLive': True} if live else {}), version=VERSION, url=url, title=info.get('title') or 'Adsız klip',
                duration=duration, heights=heights, thumbnail=poster if poster.startswith('https://') else '')


def supplement_youtube_heights(url, result, opts, remaining):
    # "default" expands to the installed yt-dlp's supported player set.
    # Keep the old explicitly selected players as an independent fallback.
    heights = set(result['heights'])
    if {1440, 2160} <= heights:
        return
    for group in (('default',), remaining):
        if not group:
            continue
        more = dict(opts, socket_timeout=8, retries=0, extractor_retries=0,
                    extractor_args={'youtube': {'player_client': list(group)}})
        try:
            with open_ydl(url, more) as alt:
                info = alt.extract_info(url, download=False)
            if not info or info.get('id') != parse_qs(urlsplit(url).query)['v'][0]:
                log.warning('[YouTube] %s: video ID mismatch', group)
                continue
            extra = describe(info, url)
            if bool(extra.get('isLive')) != bool(result.get('isLive')):
                continue
            log.info('[YouTube] %s: %s', group, extra['heights'])
            if group == ('default',) and isinstance(result, VideoMetadata):
                result.native_only = set(extra['heights']) - heights
            if extra.get('height', 0) > result.get('height', 0):
                result.update(width=extra['width'], height=extra['height'])
            heights.update(extra['heights'])
            result['duration'] = result['duration'] or extra['duration']
            if {1440, 2160} <= heights:
                break
        except Exception as exc:
            log.warning('[YouTube] %s: %s', group, type(exc).__name__)
            if youtube_terminal_error(exc):
                break
    result['heights'] = sorted(heights)
    log.info('[YouTube] Combined heights: %s', result['heights'])


def resolve_retry(url):
    url, platform = source_url(url)
    partial = None
    timeout = 12
    limit = len(YOUTUBE_CLIENTS) if platform == 'YouTube' else 3
    for attempt in range(1, limit + 1):
        client = YOUTUBE_CLIENTS[attempt-1] if platform == 'YouTube' else None
        label = f'YouTube · {client} · {url}' if client else platform
        log.info("[yt-dlp] Attempt %d/%d · Video bilgileri alınıyor · %s · Zaman aşımı %d sn", attempt, limit, label, timeout)
        try:
            opts = options(url, youtube_client=client, socket_timeout=timeout, retries=2,
                           skip_download=True, extract_flat=False,
                           no_write_comments=True, write_subtitles=False, write_auto_sub=False,
                           youtube_include_dash_manifest=True, youtube_include_hls_manifest=True)
            with open_ydl(url, opts) as ydl:
                info = ydl.extract_info(url, download=False)
                result = describe(info, url, opts.get('http_headers'))
            if client:
                log.info("[YouTube] %s · Çözünürlükler: %s", client, result['heights'])
                if partial:
                    if partial.get('height', 0) > result.get('height', 0):
                        result.update(width=partial['width'], height=partial['height'])
                    result['heights'] = sorted(set(result['heights']).union(partial['heights']))
                    result['duration'] = result['duration'] or partial['duration']
                if (not result['duration'] and not result.get('isLive')) or max(result['heights']) <= 360:
                    partial = result
                    if attempt < limit:
                        continue
                supplement_youtube_heights(url, result, opts, YOUTUBE_CLIENTS[attempt:])
            log.info("[yt-dlp] resolve_success · %d. denemede video bilgileri alındı.", attempt)
            return result
        except IncompleteYouTube:
            if attempt == limit:
                if partial:
                    supplement_youtube_heights(url, partial, opts, ())
                    return partial
                raise
            continue
        except ClipError as exc:
            log.warning("[yt-dlp] %s", exc)
            raise
        except Exception as exc:
            if client:
                log_download_error(f"YouTube · {client} · Video bilgileri", exc)
            elif isinstance(exc, yt_dlp.utils.DownloadError):
                log_download_error("Video bilgileri", exc)
            error = youtube_terminal_error(exc) if client else failure(exc)
            log.warning("[yt-dlp] %d. deneme başarısız · %s · %s", attempt, type(exc).__name__, error or extraction_error(exc))
            if error:
                raise error from exc
            if attempt == limit:
                if partial:
                    supplement_youtube_heights(url, partial, opts, ())
                    return partial
                raise extraction_error(exc) from exc
            delay = 1.5 ** (attempt-1)
            timeout = min(24, int(timeout * 1.3))
            log.warning("[yt-dlp] resolve_retry · %.1f sn sonra yeniden denenecek.", delay)
            time.sleep(delay)


class LiveRangeError(Exception):
    """A sliding playlist cannot be used as a fixed recording."""


class RangeFailure(Exception):
    """A direct stream cannot be copied with this set of input URLs."""


def range_options(url, spec, start, end, headers=None):
    if not (math.isfinite(start) and math.isfinite(end) and 0 <= start < end):
        raise ClipError("Geçerli bir zaman aralığı seçin.")
    # Pin the route and selected interval for both direct copy and download_ranges.
    return options(url, headers, format=spec, skip_download=True, no_warnings=False,
                   download_ranges=yt_dlp.utils.download_range_func(None, [(start, end)]))


def ffmpeg_headers(*sources):
    """Merge profile, extraction and stream headers, letting FFmpeg choose byte ranges."""
    fields = {}
    blocked = {'range', 'if-range', 'host', 'content-length', 'accept-encoding', 'connection',
               'proxy-authorization', 'transfer-encoding', 'cookie'}
    for source in sources:
        for key, value in (source or {}).items():
            if value and key.lower() not in blocked and not re.search(r'[\r\n]', f'{key}{value}'):
                fields[key.lower()] = (key, value)
    agent = fields.pop('user-agent', (None, HEADER_ROTATOR.PROFILES[0]['User-Agent']))[1]
    return agent, ''.join(f'{k}: {v}\r\n' for k, v in fields.values())


class SeekFailure(ClipError):
    """FFmpeg could not position an input at the requested time."""


def is_hls(stream):
    return (stream.get('protocol') in ('m3u8', 'm3u8_native') or
            urlsplit(stream.get('url') or '').path.lower().endswith('.m3u8'))


def run_copy(cmd, timeout=300):
    # FFmpeg can otherwise keep reading from byte zero after a failed input seek.
    env = {k: v for k, v in os.environ.items()
           if k.lower() not in {'http_proxy', 'https_proxy', 'all_proxy', 'socks_proxy', 'no_proxy'}}
    with subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env=env,
                          text=True, encoding='utf-8', errors='replace') as proc:
        expired = threading.Event()
        def stop():
            expired.set()
            proc.kill()

        deadline = threading.Timer(timeout, stop)
        deadline.daemon = True
        deadline.start()
        bad_seek = False
        try:
            for line in proc.stderr:
                log.warning("[FFmpeg] %s", line.rstrip())
                if re.search(r'could not seek to position|failed to seek to', line, re.I):
                    bad_seek = True
                    proc.kill()
            status = proc.wait()
        finally:
            deadline.cancel()
        if expired.is_set():
            raise ClipError("Kesim zaman aşımına uğradı. Daha kısa bir bölüm deneyin.", 504)
        if bad_seek:
            raise SeekFailure("Seçilen başlangıç zamanına atlanamadı. Farklı bir çözünürlük deneyin.", 502)
        if status:
            raise RangeFailure(f"FFmpeg çıkış kodu {status}")


def direct(url, spec, start, end, output, headers=None, *, settings=None):
    url, platform = source_url(url)
    opts = dict(settings or range_options(url, spec, start, end, headers))
    audio_only = opts.pop('_audio_only', False)
    ranges = opts['download_ranges']
    with open_ydl(url, opts) as ydl:
        info = ydl.extract_info(url, download=False)
        sections = list(ranges(info or {}, ydl))
        if platform == 'YouTube' and info and (info.get('is_live') or info.get('live_status') == 'is_live'):
            from youtube_dvr import copy_window, WindowUnavailable
            try:
                return copy_window(ydl, info, start, end, output, run_copy, audio_only=audio_only)
            except (WindowUnavailable, RangeFailure, SeekFailure) as exc:
                raise LiveRangeError(str(exc)) from exc
    if not info or info.get('is_live') or info.get('entries') is not None:
        raise ClipError("Yalnızca kayıtlı tek bir videodan klip oluşturabilirsiniz.")
    if len(sections) != 1 or not {'start_time','end_time'} <= sections[0].keys():
        raise ClipError("Kesim için tek bir zaman aralığı seçin.")
    section = sections[0]
    offset = section['start_time']
    duration = section['end_time'] - offset
    source_duration = media.positive(info.get('duration'))
    if not math.isfinite(duration) or duration <= 0 or (source_duration and offset >= source_duration):
        raise ClipError("Seçilen zaman aralığı video süresinin dışında.")

    formats = info.get('requested_formats') or [info]
    cmd = ['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'warning', '-y',
           '-abort_on', 'empty_output+empty_output_stream']
    inputs = []
    for stream in formats:
        protocol = stream.get('protocol')
        address = stream.get('url') or ''
        if protocol not in ('http', 'https', 'm3u8', 'm3u8_native', '', None) or not address.startswith(('http://','https://')):
            raise RangeFailure(f"Doğrudan kesim için uygun akış bulunamadı (protokol: {protocol}).")
        cmd_input = []
        if opts.get('proxy') == WARP_SOCKS:
            cmd_input += ['-http_proxy', WARP_HTTP]
        user_agent, fields = ffmpeg_headers(opts.get('http_headers'), info.get('http_headers'),
                                            stream.get('http_headers'),
                                            {'Referer': 'https://www.pinterest.com/'} if platform == 'Pinterest' else None)
        cmd_input += ['-user_agent', user_agent]
        if fields:
            cmd_input += ['-headers', fields]
        cmd_input += ['-reconnect', '1', '-reconnect_streamed', '1', '-reconnect_delay_max', '5',
                '-rw_timeout', '20000000']
        inputs.append((cmd_input, address))

    # A separately selected audio track must not silently disappear from the result.
    def copy_to(path, seek):
        args = cmd.copy()
        length = f"{duration if seek or audio_only else section['end_time']:.3f}"
        read_length = length if seek else f"{section['end_time']:.3f}"
        for flags, address in inputs:
            args.extend(flags)
            if seek:
                args += ['-ss', f'{offset:.3f}']
            args += ['-t', read_length, '-i', address]
        if audio_only:
            if not seek:
                args += ['-ss', f'{offset:.3f}']
            args += ['-map','0:a:0','-vn','-sn','-dn']
        else:
            args += ['-map', '0:v:0', '-map', '1:a:0' if len(formats) > 1 else '0:a:0?']
        args += ['-t', length, '-c', 'copy', '-use_editlist', '1', '-avoid_negative_ts', 'disabled']
        if not seek:
            args += ['-movflags', '+faststart']
        run_copy(args + [str(path)])

    try:
        copy_to(output, True)
    except SeekFailure:
        if platform != 'Pinterest' and not any(map(is_hls, formats)):
            raise
        log.info('[%s] Zaman atlama başarısız. İlk %.3f saniye tarayıcı için kopyalanıyor.',
                 platform, section['end_time'])
        output.unlink(missing_ok=True)
        if not audio_only:
            output = output.with_name('prefix.mp4')
        copy_to(output, False)
    if not output.is_file() or not output.stat().st_size:
        raise RangeFailure("FFmpeg boş bir dosya oluşturdu.")
    return output


def fallback_options(settings, directory, duration):
    # yt-dlp's FFmpegFD passes its proxy directly into HTTP_PROXY. Only an HTTP
    # endpoint works there. WARP exposes both protocols on the same listener.
    opts = dict(settings)
    transport = ['-rw_timeout', '20000000']
    if opts.get('proxy') == WARP_SOCKS:
        opts['proxy'] = WARP_HTTP
        transport += ['-http_proxy', WARP_HTTP]
    # FFmpegFD sets -loglevel quiet if quiet=True, hiding the actual cause of an exit.
    opts.update(skip_download=False, quiet=False, no_warnings=False,
                outtmpl=str(directory / 'range.%(ext)s'),
                force_keyframes_at_cuts=False, external_downloader={'default': 'ffmpeg'},
                external_downloader_args={
                    'ffmpeg_i': transport,
                    'ffmpeg_o': ['-loglevel', 'error', '-abort_on', 'empty_output+empty_output_stream',
                                 '-t', f'{duration:.3f}', '-c', 'copy', '-f', 'mp4',
                                 '-use_editlist', '1', '-avoid_negative_ts', 'disabled']},
                merge_output_format='mp4', fixup='never', retries=5, fragment_retries=5,
                concurrent_fragment_downloads=4, buffersize=2097152, http_chunk_size=15728640,
                file_access_retries=3)
    if opts.pop('_audio_only',False):
        opts['external_downloader_args']['ffmpeg_o'] += ['-vn','-sn','-dn']
        opts['outtmpl'] = str(directory / 'range.mp4')
    return opts


def range_spec(url, platform, height, audio_only, *, allow_lower=True):
    # Exhaust exact matches before any lower-resolution compatibility fallback.
    def choices(condition):
        streams = f'bestvideo{condition}+bestaudio/best{condition}/bestvideo{condition}'
        if platform == 'Pinterest':
            streams = f'best[protocol=https][ext=mp4][url!*=.m3u8]{condition}/' + streams
        return streams

    spec = choices(f'[height={height}]') if height else choices('')
    if allow_lower and height and platform != 'YouTube':
        spec += '/' + choices(f'[height<={height}]') + '/' + choices(f'[height<=?{height}]')
    if platform == 'YouTube' and (metadata.get(url) or {}).get('isLive'):
        condition = f'[height={height}][protocol^=m3u8]'
        spec = (f'best{condition}/bestvideo{condition}+bestaudio[protocol^=m3u8]/'
                f'bestvideo{condition}/' + spec)
    if audio_only:
        # Prefer separate AAC. Multiplexed sources need the lowest video rendition with audio.
        spec = 'bestaudio[ext=m4a]/bestaudio[acodec^=mp4a]/bestaudio/worst'
        if platform == 'YouTube' and (metadata.get(url) or {}).get('isLive'):
            spec = 'bestaudio[protocol^=m3u8]/worst[protocol^=m3u8]'
    return spec


def direct_sources(url, height, audio_only):
    # Do not put signed URLs in the metadata cache or send cookies/headers to JS.
    url, platform = source_url(url)
    cached = metadata.get(url) or {}
    if cached.get('isLive'):
        return []
    spec = range_spec(url, platform, height, audio_only, allow_lower=False)
    client = 'default' if height>1080 or height in getattr(cached,'native_only',()) else YOUTUBE_CLIENTS[0]
    opts = options(url, youtube_client=client, format=spec, skip_download=True,
                   socket_timeout=8, retries=0, extractor_retries=0, check_formats=False)
    with open_ydl(url, opts) as ydl:
        ydl.add_post_processor(RangeHeightsPP(ydl,url),when='pre_process')
        info = ydl.extract_info(url, download=False)
    if not info or info.get('is_live') or info.get('entries') is not None:
        return []
    tracks = info.get('requested_formats') or [info]
    if not 1 <= len(tracks) <= 2:
        return []
    if not audio_only and height and media.video_height(tracks[0]) != height:
        return []
    result = []
    for track in tracks:
        address = track.get('url') or ''
        parts = urlsplit(address)
        if (parts.scheme != 'https' or not parts.hostname or parts.username is not None
                or parts.port not in (None,443) or track.get('has_drm')
                or track.get('protocol') not in (None,'https','m3u8','m3u8_native')
                or any(key.lower() in ('cookie','authorization') for key in (track.get('http_headers') or {}))):
            return []
        if platform=='YouTube' and ('ip' in parse_qs(parts.query) or '/ip/' in parts.path):
            return []
        result.append(dict(url=address,hls=is_hls(track)))
    return result


def fetch_range(url, height, start, end, directory, *, audio_only=False):
    url, platform = source_url(url)
    log.info("[yt-dlp] %sp · %s–%s sn · Akış kopyalanıyor.", height, start, end)
    spec = range_spec(url, platform, height, audio_only)
    settings = range_options(url, spec, start, end)
    if audio_only:
        settings['_audio_only'] = True
    if platform == 'YouTube':
        return youtube_range(url, spec, start, end, directory, settings, height=height)
    output = directory / 'direct.mp4'
    try:
        return direct(url, spec, start, end, output, settings=settings)
    except ClipError:
        raise
    except Exception as exc:
        if isinstance(exc, yt_dlp.utils.DownloadError):
            log_download_error("Doğrudan kesim", exc)
        log.warning("[yt-dlp] Doğrudan kesim başarısız (%s: %s). download_ranges deneniyor.",
                    type(exc).__name__, exc)
        output.unlink(missing_ok=True)

    return download_fallback(url, settings, directory, end-start)


def youtube_range(url, spec, start, end, directory, settings, *, height=0):
    output = directory / 'direct.mp4'
    players = YOUTUBE_CLIENTS
    cached = metadata.get(url) or {}
    if height > 1080 or cached.get('isLive') or height in getattr(cached, 'native_only', ()):
        players = ('default',) + players
    live = bool(cached.get('isLive'))
    for attempt, client in enumerate(players, 1):
        log.info("[yt-dlp] Attempt %d/%d · YouTube · %s · Doğrudan kesim · %s", attempt, len(players), client, url)
        opts = dict(settings, extractor_args=youtube_player(client))
        try:
            return direct(url, spec, start, end, output, settings=opts.copy())
        except LiveRangeError as exc:
            live = True
            log.warning('[YouTube DVR] %s: %s', client, exc)
            output.unlink(missing_ok=True)
            continue
        except ClipError:
            raise  # Invalid selection, failed seek or timeout. Never repeat the transfer.
        except Exception as exc:
            log_download_error(f"YouTube · {client} · Doğrudan kesim", exc)
            output.unlink(missing_ok=True)
            if error := youtube_terminal_error(exc):
                raise error from exc
            # If extraction failed, rotate before trying the same client again.
            # When only direct copy failed, the selected client already has formats.
            if live:
                continue
            if not isinstance(exc, RangeFailure) and attempt < len(players):
                continue

        log.info("[yt-dlp] YouTube · %s · download_ranges deneniyor.", client)
        # A partial fragment from a previous client may refer to a different stream.
        target = directory / client
        target.mkdir(exist_ok=True)
        try:
            return download_fallback(url, opts, target, end-start)
        except ClipError as exc:
            cause = exc.__cause__
            if cause is None or attempt == len(players) or youtube_terminal_error(cause):
                raise


    raise ClipError('Bu aralık canlı yayının erişilebilir DVR penceresinde bulunamadı. Daha güncel bir aralık seçin.', 422)


def download_fallback(url, settings, directory, duration):
    opts = fallback_options(settings, directory, duration)
    try:
        with open_ydl(url, opts) as ydl:
            status = ydl.download([url])
        files = [p for p in directory.glob('range.*') if p.suffix in ('.mp4', '.webm', '.mkv', '.mov', '.m4v')
                 and p.stem == 'range' and p.stat().st_size]
        if not status and len(files) == 1:
            return files[0]
        log.error("[yt-dlp] download_ranges çıkış kodu %s, tamamlanan dosya sayısı %d.", status, len(files))
    except Exception as exc:
        log_download_error("download_ranges", exc)
        detail = failure(exc) or extraction_error(exc)
        if detail.status != 502:
            raise detail from exc
        raise ClipError("Seçilen bölüm indirilemedi. Farklı bir çözünürlük deneyin veya cihazınızdan bir dosya seçin.", 502) from exc
    raise ClipError("Seçilen bölüm için geçerli bir video dosyası oluşturulamadı.", 502)
