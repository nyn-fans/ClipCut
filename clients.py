"""The reference project's five rotating request profiles and optional local SOCKS proxy."""
import socket
import threading
import time
from functools import lru_cache
from urllib.parse import urlsplit

from yt_dlp.utils import std_headers


class AdaptiveHeaderRotator:
    """
    Rotates coherent modern browser fingerprint profiles (User-Agent,
    Sec-CH-UA, Sec-Fetch, Accept) to simulate organic traffic and prevent throttling.
    """
    PROFILES = [
        {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            "Sec-CH-UA": '"Chromium";v="124", "Google Chrome";v="124", "Not-A.Brand";v="99"',
            "Sec-CH-UA-Mobile": "?0",
            "Sec-CH-UA-Platform": '"Windows"',
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1",
            "Upgrade-Insecure-Requests": "1",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
        },
        {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 Edg/124.0.0.0",
            "Sec-CH-UA": '"Chromium";v="124", "Microsoft Edge";v="124", "Not-A.Brand";v="99"',
            "Sec-CH-UA-Mobile": "?0",
            "Sec-CH-UA-Platform": '"Windows"',
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1",
            "Upgrade-Insecure-Requests": "1",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
        },
        {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            "Sec-CH-UA": '"Chromium";v="124", "Google Chrome";v="124", "Not-A.Brand";v="99"',
            "Sec-CH-UA-Mobile": "?0",
            "Sec-CH-UA-Platform": '"macOS"',
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1",
            "Upgrade-Insecure-Requests": "1",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
        },
        {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:125.0) Gecko/20100101 Firefox/125.0",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
            "Upgrade-Insecure-Requests": "1",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1",
        },
        {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_4_1) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4.1 Safari/605.1.15",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
        }
    ]

    def __init__(self):
        self._index = 0
        self._lock = threading.Lock()

    def get_profile(self):
        with self._lock:
            profile = dict(self.PROFILES[self._index % len(self.PROFILES)])
            self._index += 1
            return profile

HEADER_ROTATOR = AdaptiveHeaderRotator()


WARP_SOCKS = "socks5h://127.0.0.1:40000"
WARP_HTTP = "http://127.0.0.1:40000"


def detect_proxy():
    """Probe once outside request handling. Never start or reconfigure WARP."""
    try:
        with socket.create_connection(("127.0.0.1", 40000), timeout=0.35) as sock:
            sock.sendall(bytes([5, 1, 0]))
            if sock.recv(1) == bytes([5]) and sock.recv(1) == bytes([0]):
                return WARP_SOCKS
    except OSError:
        pass
    return ""


def monitor_proxy():
    global proxy
    proxy = detect_proxy()

    def refresh():
        global proxy
        while True:
            time.sleep(60)
            proxy = detect_proxy()

    threading.Thread(target=refresh, name="clipcut-proxy", daemon=True).start()


proxy = ""


@lru_cache(maxsize=1)
def chrome_target():
    """Use a profile actually supported by this yt-dlp / curl_cffi installation."""
    try:
        from yt_dlp.networking._curlcffi import CurlCFFIRH
        return next((t for t in CurlCFFIRH.supported_targets
                     if t.client == 'chrome' and t.os == 'windows' and t.version), None)
    except (ImportError, AttributeError, OSError):
        return None


def network_options(url, headers=None):
    host = urlsplit(url).hostname or ''
    for domain, origin in (('instagram.com', 'www.instagram.com'),
                           ('kick.com', 'kick.com'), ('twitch.tv', 'www.twitch.tv'), ('tiktok.com', 'www.tiktok.com'),
                           ('x.com', 'x.com'), ('twitter.com', 'x.com'),
                           ('facebook.com', 'www.facebook.com'), ('pinterest.com', 'www.pinterest.com')):
        if host == domain or host.endswith('.' + domain):
            target = chrome_target()
            agent = std_headers['User-Agent']
            if target:
                agent = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                         f'(KHTML, like Gecko) Chrome/{target.version}.0.0.0 Safari/537.36')
            opts = {'http_headers': {'User-Agent': agent, 'Referer': f'https://{origin}/',
                                     **(headers or {})}}
            if target:
                opts['impersonate'] = target
            return opts
    headers = headers or HEADER_ROTATOR.get_profile()
    if url.startswith("https://www.youtube.com/"):
        return {"proxy": proxy, "http_headers": {"Referer": "https://www.youtube.com/", **headers}}
    return {"http_headers": headers}
