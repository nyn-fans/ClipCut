"""Validation shared by media fetchers. No global resolver or socket changes."""
import ipaddress
import re
import socket
from urllib.parse import urlsplit
import yt_dlp


class UnsafeMedia(ValueError):
    def __init__(self):
        super().__init__('Medya adresi güvenli değil veya doğrulanamadı.')


def public_ip(value):
    address=ipaddress.ip_address(value)
    if address.version==6:
        address=address.ipv4_mapped or address
    return (address.is_global and not address.is_multicast and not address.is_reserved
            and not address.is_loopback and not address.is_link_local and not address.is_unspecified)


def endpoint(value):
    if not isinstance(value,str) or len(value)>32768 or re.search(r'[\s\\\x00-\x1f\x7f]',value):
        raise UnsafeMedia()
    try:
        parsed=urlsplit(value)
        host=parsed.hostname
        port=parsed.port
    except ValueError:
        raise UnsafeMedia() from None
    if (not host or len(host)>253 or not host.isascii() or '%' in host
            or parsed.scheme not in ('http','https') or parsed.username is not None
            or parsed.netloc.endswith(':') or port not in (None,443 if parsed.scheme=='https' else 80)):
        raise UnsafeMedia()
    try:
        literal=ipaddress.ip_address(host)
    except ValueError:
        labels=host.split('.')
        if (len(labels)<2 or labels[-1] in ('local','localhost','internal','lan','home','arpa')
                or not re.search('[a-z]',labels[-1]) or re.fullmatch('0x[0-9a-f]+',labels[-1])
                or not all(re.fullmatch('[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?',x) for x in labels)):
            raise UnsafeMedia()
    else:
        if not public_ip(literal):
            raise UnsafeMedia()
    return parsed


def addresses(host):
    return {entry[4][0] for entry in socket.getaddrinfo(host,None,type=socket.SOCK_STREAM)}


def check(url):
    parts=endpoint(url)
    try:
        answers=addresses(parts.hostname)
        ok=answers and all(public_ip(ip) for ip in answers)
    except (OSError,ValueError):
        ok=False
    if not ok:
        raise UnsafeMedia()
    return parts


class MediaDL(yt_dlp.YoutubeDL):
    """Apply the same boundary to extractor requests and selected downloader inputs."""
    def urlopen(self,req):
        address=req if isinstance(req,str) else req.url
        check(address)
        response=super().urlopen(req)
        if response.url!=address:
            try:
                check(response.url)
            except UnsafeMedia:
                response.close()
                raise
        return response

    def process_info(self,info_dict):
        if not self.params.get('skip_download'):
            for track in info_dict.get('requested_formats') or [info_dict]:
                check(track.get('url'))
            if not re.fullmatch('[A-Za-z0-9]{1,12}',info_dict.get('ext') or ''):
                raise UnsafeMedia()
        return super().process_info(info_dict)
