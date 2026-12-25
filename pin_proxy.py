"""Signed, same-origin playback for Pinterest and failed social previews."""
import re
import secrets
from urllib.parse import urljoin, urlsplit

import requests
from flask import abort
from itsdangerous import BadData, URLSafeTimedSerializer

from clients import network_options
from media_relay import playback_headers, relay

_signer = URLSafeTimedSerializer(secrets.token_bytes(32), salt='pin-preview')
_DOMAINS = {
    'Pinterest': ('pinimg.com',),
    'Instagram': ('cdninstagram.com','fbcdn.net'),
    'Facebook': ('fbcdn.net','facebook.com'),
    'X': ('twimg.com',),
    'TikTok': ('tiktokcdn.com','tiktokcdn-us.com','tiktokv.com','tiktok.com','tiktokcdn-eu.com'),
    'Twitch': ('twitch.tv','twitchcdn.net','ttvnw.net','twitchcdn.com','twitchsvc.net','jtvnw.net','twitchstatic.net'),
    'Kick': ('kick.com','kickcdn.com','live-video.net','playback.live-video.net'),
}


def media_url(address, playlist=False, platform='Pinterest', headers=None, mime='video/mp4'):
    parts = urlsplit(address)
    if (parts.scheme != 'https' or not re.fullmatch(r'[a-zA-Z0-9.-]+', parts.netloc)
            or not any(parts.hostname.endswith('.'+domain) for domain in _DOMAINS.get(platform, ()))
            or re.search(r'[\s\\\x00-\x1f]', address)):
        return None
    return '/api/pin-media/' + _signer.dumps([address, playlist, platform, headers, mime])


def playlist_text(address, body, platform, headers):
    def rewrite(uri, child=False):
        target = urljoin(address, uri)
        path = urlsplit(target).path.lower()
        mime = 'video/mp2t' if path.endswith('.ts') else 'video/mp4' if path.endswith(('.mp4','.m4s')) else 'application/octet-stream'
        local = media_url(target, child or path.endswith('.m3u8'), platform, headers, mime)
        if not local:
            abort(502)
        return local

    if len(body)>2**20:
        abort(502)
    lines = body.decode('utf-8-sig').splitlines()
    if not lines or lines[0].strip() != '#EXTM3U':
        abort(502)
    child = False
    for i, line in enumerate(lines):
        line = line.strip()
        if line.startswith('#'):
            nested = line.startswith(('#EXT-X-MEDIA:', '#EXT-X-I-FRAME-STREAM-INF:'))
            lines[i] = re.sub(r'URI="([^"]+)"', lambda m: 'URI="' + rewrite(m[1],nested) + '"', line)
            if line.startswith('#EXT-X-STREAM-INF:'):
                child = True
        elif line:
            lines[i] = rewrite(line,child)
            child = False
    return '\n'.join(lines) + '\n'


def pin_media(token):
    try:
        address, playlist, platform, headers, mime = _signer.loads(token, max_age=3600)
    except BadData:
        abort(403)
    if not headers:
        headers = playback_headers(network_options('https://www.pinterest.com/')['http_headers'])
    def manifest(body):
        return playlist_text(address,body,platform,headers)
    return relay(address,headers,mime,fetch=requests.get,playlist=manifest if playlist else None)
