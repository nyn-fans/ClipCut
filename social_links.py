"""Normalize public Facebook videos and Pinterest pins before invoking yt-dlp."""
import media_guard
import re
import time
from urllib.parse import parse_qs, urljoin, urlsplit


PINTEREST_DOMAINS = tuple('pinterest.' + suffix for suffix in (
    'com fr de ch jp cl ca it co.uk nz ru com.au at pt co.kr es com.mx dk ph th com.uy '
    'co nl info kr ie vn com.vn ec mx in pe co.at hu co.in co.nz id com.ec com.py tw be uk com.bo com.pe'
).split())
PROVIDERS = {
    'Facebook': ('facebook.com', 'fb.watch'),
    'Pinterest': (*PINTEREST_DOMAINS, 'pin.it'),
}
SHORT = {'Facebook': 'fb.watch', 'Pinterest': 'pin.it'}


class LinkError(Exception):
    pass


def _video_url(parts, platform):
    host = parts.hostname or ''
    path = parts.path.rstrip('/')
    if platform == 'Facebook':
        if not (host == 'facebook.com' or host.endswith('.facebook.com')):
            return None
        if path in ('/watch', '/video.php', '/video/video.php'):
            query = parse_qs(parts.query)
            video_id = (query.get('v') or query.get('video_id') or [''])[0]
        elif match := re.fullmatch(r'/reel/([0-9]+)', path):
            return 'https://www.facebook.com/reel/' + match[1]
        elif match := re.fullmatch(r'/[^/]+/videos/(?:[^/]+/)?([0-9]+|pfbid[A-Za-z0-9]+)', path):
            video_id = match[1]
        else:
            return None
        if re.fullmatch(r'[0-9]+|pfbid[A-Za-z0-9]+', video_id):
            return 'https://www.facebook.com/watch/?v=' + video_id
    elif any(host == d or host.endswith('.' + d) for d in PINTEREST_DOMAINS):
        match = re.fullmatch(r'/pin/(?:[^/]+--)?([0-9]+)(?:/sent)?', path)
        if match:
            return f'https://www.pinterest.com/pin/{match[1]}/'
    return None


def _redirect_endpoint(parts, platform):
    # Only ever contact known shorteners. Final video URLs are rebuilt from an ID.
    short = SHORT[platform]
    if parts.hostname in (short, 'www.' + short) and re.fullmatch(r'/[A-Za-z0-9_-]+/?', parts.path):
        return 'https://' + short + parts.path
    if platform == 'Pinterest' and parts.hostname == 'api.pinterest.com' and re.fullmatch(
            r'/url_shortener/[A-Za-z0-9_-]+/redirect/?', parts.path):
        return parts._replace(netloc='api.pinterest.com', fragment='').geturl()
    if platform == 'Facebook' and parts.hostname in ('www.facebook.com', 'm.facebook.com', 'facebook.com') and re.fullmatch(
            r'/share/(?:v|r)/[A-Za-z0-9_-]+/?', parts.path):
        return 'https://www.facebook.com' + parts.path
    return None


def normalize(parts, platform):
    video = _video_url(parts, platform)
    if video:
        return video
    endpoint = _redirect_endpoint(parts, platform)
    if not endpoint:
        raise ValueError
    try:
        from curl_cffi import requests
    except ImportError as exc:
        raise LinkError('Kısa bağlantı desteği için curl_cffi gerekli. Tam video bağlantısını deneyin.') from exc

    seen = set()
    deadline = time.monotonic() + 8
    try:
        with requests.Session(impersonate='chrome', trust_env=False) as session:
            for _ in range(4):
                remaining = deadline - time.monotonic()
                if not endpoint or endpoint in seen or remaining <= 0:
                    break
                media_guard.check(endpoint)
                seen.add(endpoint)
                with session.stream('GET', endpoint, allow_redirects=False, timeout=(5,15)) as response:
                    location = response.headers.get('Location')
                    if response.status_code not in (301, 302, 303, 307, 308) or not location:
                        break
                if len(location) > 4096 or re.search(r'[\s\\\x00-\x1f]', location):
                    break
                target = urlsplit(urljoin(endpoint, location))
                if target.scheme != 'https' or target.username is not None or target.port not in (None, 443):
                    break
                video = _video_url(target, platform)
                if video:
                    return video
                endpoint = _redirect_endpoint(target, platform)
    except (requests.exceptions.RequestException, ValueError) as exc:
        raise LinkError(f'{platform} kısa bağlantısına ulaşılamadı. Tam video bağlantısını deneyin.') from exc
    raise LinkError(f'{platform} kısa bağlantısı çözülemedi. Herkese açık video bağlantısını deneyin.')
