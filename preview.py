"""Resolve playback addresses without starting a range export."""
import media_guard
import re
from urllib.parse import urlsplit

import engine
from pin_proxy import media_url
from media_relay import playback_headers
import media_metadata as media


def preview_source(url, retry=False, *, direct_video=False):
    url, platform = engine.source_url(url)
    if platform == 'YouTube':
        raise engine.ClipError("YouTube önizlemesi doğrudan oynatıcıda açılır.")
    try:
        opts = engine.options(url, skip_download=True, socket_timeout=12, retries=1, check_formats=False)
        with engine.open_ydl(url, opts) as ydl:
            info = ydl.extract_info(url, download=False)
        if not info or info.get('is_live') or info.get('_type') in ('playlist', 'multi_video'):
            raise engine.ClipError("Bu video için önizleme kullanılamıyor.", 422)
        if platform == 'TikTok' and not retry and not direct_video and re.fullmatch(r'\d+', str(info.get('id'))):
            return {'kind': 'tiktok', 'id': str(info['id'])}

        # Return browser-playable renditions. No cookies, request headers,
        # separate audio/video tracks, signed URL cache or download_ranges.
        candidates = []
        for fmt in media.streams(info):
            if fmt.get('has_drm') or fmt.get('vcodec') == 'none':
                continue
            is_manifest = fmt.get('protocol') in ('m3u8', 'm3u8_native')
            address = (fmt.get('manifest_url') if is_manifest else None) or fmt.get('url') or ''
            try:
                parts = media_guard.endpoint(address)
            except media_guard.UnsafeMedia:
                continue
            if parts.scheme != 'https' or not parts.hostname or parts.username is not None:
                continue
            hls = engine.is_hls(fmt)
            if not hls and (fmt.get('protocol') not in (None, 'https') or
                            (fmt.get('ext') or parts.path.rsplit('.', 1)[-1]) not in ('mp4', 'webm')):
                continue
            if platform != 'X' and fmt.get('acodec') == 'none' and not (hls and fmt.get('manifest_url')):
                continue
            height = media.positive(fmt.get('height')) or 0
            progressive = not hls and (fmt.get('ext') == 'mp4' or parts.path.lower().endswith('.mp4'))
            rank = (platform != 'X' or fmt.get('acodec') != 'none', progressive, height if progressive else 0,
                    (fmt.get('vcodec') or '').startswith(('avc', 'h264')), not hls,
                    height <= 720, -abs(480 - height))
            if retry:
                headers = playback_headers(opts.get('http_headers'),info.get('http_headers'),
                                           fmt.get('http_headers'))
                if platform == 'Pinterest':
                    headers['Referer'] = 'https://www.pinterest.com/'
                if platform == 'Twitch':
                    headers['Referer'] = 'https://www.twitch.tv/'
                mime = 'video/webm' if fmt.get('ext') == 'webm' else 'video/mp4'
                address = media_url(address,hls,platform,headers,mime) or address
            candidates.append((rank, {'kind': 'hls' if hls else 'video', 'url': address}))
        if candidates:
            ordered = {}
            for _, item in sorted(candidates, key=lambda pair: pair[0], reverse=True):
                ordered.setdefault(item['url'], item)
            first, *others = ordered.values()
            if others:
                # Keep the response small and include a different transport when possible.
                other_kind = next((item for item in others if item['kind'] != first['kind']), None)
                first['alternatives'] = others[:2]
                if other_kind and other_kind not in first['alternatives']:
                    first['alternatives'].append(other_kind)
            return first
    except engine.ClipError:
        raise
    except Exception as exc:
        engine.log_download_error(f'{platform} · Önizleme', exc)
        raise engine.ClipError("Önizleme bağlantısı alınamadı. Lütfen tekrar deneyin.", 502) from exc
    raise engine.ClipError("Bu kaynak tarayıcıda oynatılabilen bir önizleme sunmuyor.", 422)
