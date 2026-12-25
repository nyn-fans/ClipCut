"""Pinterest-only adapter, registered on the current YoutubeDL instance."""
import logging
import re
from urllib.parse import urlsplit

from yt_dlp.extractor.pinterest import PinterestIE as BasePinterestIE
from yt_dlp.utils import ExtractorError, int_or_none

from engine import ClipError, PinPhoto
from pin_proxy import media_url


def image_options(images):
    urls = {}
    for address in images:
        if not isinstance(address, str):
            continue
        match = re.fullmatch(r'https://i\.pinimg\.com/(originals|[0-9]+x[0-9a-z_]*)/([a-zA-Z0-9_/-]+\.(jpe?g|png|webp))(?:\?[^\s#]*)?', address, re.I)
        if not match:
            continue
        size, path, ext = match.groups()
        mime = 'image/' + ('jpeg' if ext.lower() in ('jpg','jpeg') else ext.lower())
        link = address.replace('/'+size+'/', '/originals/', 1)
        urls[link] = dict(url=link, fallback=media_url(link, mime=mime))
    return sorted(urls.values(), key=lambda v: 0 if '/originals/' in v['url'] else 1)[:8]


log = logging.getLogger('clipcut')


def _pin_media(address):
    """Accept only direct Pinterest-hosted media from public page metadata."""
    if not isinstance(address, str) or re.search(r'[\s\\\x00-\x1f]', address):
        return False
    try:
        parts = urlsplit(address)
        return (parts.scheme == 'https' and parts.username is None and parts.port in (None, 443)
                and (parts.hostname or '').endswith('.pinimg.com')
                and parts.path.lower().endswith(('.mp4', '.m3u8')))
    except ValueError:
        return False


class PinterestIE(BasePinterestIE):
    # Keep the upstream extractor key so PinterestCollection and Generic cannot win.
    def _extract_video(self, data, extract_formats=True):
        if not isinstance(data, dict) or not data.get('id'):
            return None
        if str(data['id']) == self.pin_id and not any(data.get(k) for k in ('videos','embed','story_pin_data')):
            images = data.get('images') or {}
            if isinstance(images, dict):
                rows = [v for v in images.values() if isinstance(v, dict)]
                rows.sort(key=lambda v: int_or_none(v.get('width')) or 0, reverse=True)
                options = image_options([v.get('url') for v in rows])
                if options:
                    raise PinPhoto(options)
        # The upstream extractor calls .lower() on domain even when JSON contains null.
        if not isinstance(data.get('domain'), str):
            data = dict(data, domain='')
        if data.get('embed') and (data.get('videos') or data.get('story_pin_data')):
            native = super()._extract_video(dict(data, embed=None), extract_formats)
            if native.get('formats'):
                return native
        return super()._extract_video(data, extract_formats)

    def _call_api(self, *args, **kwargs):
        try:
            response = super()._call_api(*args, **kwargs)
        except KeyError as exc:
            if exc.args != ('resource_response',):
                raise
            response = None
        return response if isinstance(response, dict) and 'data' in response else {'data': None}

    def _real_extract(self, url):
        pin_id = self.pin_id = self._match_id(url)
        try:
            result = super()._real_extract(url)
        except ExtractorError as exc:
            if getattr(exc.cause, 'status', None) in (401, 403, 404, 429):
                raise
            log.warning('[Pinterest] %s · PinResource: %s', pin_id, exc)
            result = None
        if result and (result.get('formats') or result.get('_type') == 'url_transparent'):
            return result

        # Never guess a filename from a thumbnail or use a related pin's video.
        log.info('[Pinterest] %s · %s, herkese açık pin sayfası kontrol ediliyor.',
                 pin_id, 'Video biçimi yok' if result else 'Pin verisi yok')
        page = self._download_webpage(url, pin_id, 'Pin sayfasındaki video kontrol ediliyor')
        canonical = self._html_search_meta('og:url', page, default=None)
        if canonical and (not self.suitable(canonical) or self._match_id(canonical) != pin_id):
            raise ClipError('Pinterest bu pin yerine başka bir sayfa döndürdü.', 422)
        metadata = self._search_json_ld(page, pin_id, expected_type='VideoObject', default={})
        formats = []
        seen = set()
        for address in (self._html_search_meta('og:video:secure_url', page, default=None),
                        self._html_search_meta('og:video:url', page, default=None),
                        self._html_search_meta('og:video', page, default=None), metadata.get('url')):
            if not _pin_media(address) or address in seen:
                continue
            seen.add(address)
            if urlsplit(address).path.lower().endswith('.m3u8'):
                formats.extend(self._extract_m3u8_formats(address, pin_id, 'mp4', fatal=False))
            else:
                formats.append({'url': address, 'ext': 'mp4',
                                'height': int_or_none(self._html_search_meta('og:video:height', page, default=None))})
        if not formats:
            if not metadata.get('url') and not self._html_search_meta(['og:video','og:video:url','og:video:secure_url'], page, default=None):
                images = image_options([self._html_search_meta(key, page, default=None)
                                        for key in ('og:image:secure_url','og:image','twitter:image')])
                if images:
                    raise PinPhoto(images)
            if not result:
                raise ClipError('Pinterest bu pinin bilgilerini paylaşmadı. Herkese açık bir video pini deneyin.', 422)
            raise ClipError('Bu Pinterest pininde oynatılabilir video bulunamadı. Bir video pini seçin.', 422)
        return {'id': pin_id, 'formats': formats,
                'title': metadata.get('title') or self._html_search_meta('og:title', page, default='Pinterest'),
                'duration': metadata.get('duration') or (result or {}).get('duration'),
                'thumbnail': self._html_search_meta('og:image', page, default=None)}
