"""Duration and stream metadata for single, recorded social videos."""
import media_guard
import ipaddress
import json
import logging
import math
import re
import subprocess
from urllib.parse import urlsplit

from yt_dlp.utils import parse_duration

log = logging.getLogger('clipcut')


def positive(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        seconds = float(value)
    except (TypeError, ValueError, OverflowError):
        try:
            seconds = parse_duration(value)
        except (ValueError, OverflowError):
            return None
    return seconds if seconds and math.isfinite(seconds) and seconds > 0 else None


def streams(info):
    """Include selected tracks and flat extractor results, without copying signed URLs."""
    yield info
    for key in ('requested_formats', 'formats', 'requested_downloads'):
        for item in info.get(key) or ():
            if isinstance(item, dict):
                yield item
                if key == 'requested_downloads':
                    yield from (f for f in item.get('requested_formats') or () if isinstance(f, dict))


def video_track(item):
    """Exclude non-video formats before looking at their dimensions or URLs."""
    return (item.get('vcodec') != 'none' and item.get('has_drm') not in (True, 'yes')
            and item.get('protocol') != 'mhtml'
            and item.get('ext') not in ('mhtml', 'jpg', 'jpeg', 'webp', 'png', 'gif', 'm4a', 'mp3', 'opus')
            and item.get('resolution') not in ('audio only', 'images'))


def video_height(item):
    """Prefer encoded height (including portrait video) to a nominal quality label."""
    if not video_track(item):
        return None
    value = str(item.get('height') or '').strip()
    if re.fullmatch(r'[0-9]{1,6}(?:\.0+)?', value) and float(value) > 0:
        return int(float(value))
    labels = [str(item.get(k) or '') for k in ('resolution', 'format_note', 'format_id', 'format')]
    for pattern in (r'(?<!\d)\d{1,6}\s*[x×]\s*(\d{1,6})(?!\d)',
                    r'(?<!\d)(\d{2,6})p(?:\d{1,3})?(?!\d)'):
        for label in [value, *labels]:
            match = re.search(pattern, label, re.I)
            if match and int(match[1]):
                return int(match[1])
    return None


def dimensions(info):
    """Use both dimensions from one real video track, never a poster or storyboard."""
    best = {}
    for track in streams(info):
        h = video_height(track)
        if not h:
            continue
        width = str(track.get('width') or '').strip()
        w = int(float(width)) if re.fullmatch(r'\d{1,6}(?:\.0+)?', width) else 0
        if not w:
            for key in ('resolution', 'format', 'format_note'):
                pair = re.search(r'(?<!\d)(\d{1,6})\s*[x×]\s*(\d{1,6})(?!\d)', str(track.get(key)), re.I)
                if pair and int(pair[2]) == h:
                    w = int(pair[1])
                    break
        aspect = track.get('aspect_ratio')
        if not w and isinstance(aspect, (int,float)) and .1 < aspect < 10:
            w = round(h*aspect)
        if w and h > best.get('height', 0):
            best = dict(width=w, height=h)
    return best


def manifest_duration(item):
    manifest = item.get('manifest')
    if isinstance(manifest, dict):
        duration = positive(manifest.get('duration')) or positive(manifest.get('duration_string'))
        if duration:
            return duration
    elif isinstance(manifest, str):
        if '#EXT-X-ENDLIST' in manifest:
            parts = re.findall(r'(?m)^#EXTINF:([\d.]+)', manifest)
            if parts:
                return positive(math.fsum(positive(p) or 0 for p in parts))
        match = re.search(r"""mediaPresentationDuration\s*=\s*["']([^"']+)""", manifest)
        if match:
            return positive(match[1])
    fragments = item.get('fragments')
    if isinstance(fragments, (list, tuple)) and fragments:
        durations = [positive(f.get('duration')) for f in fragments if isinstance(f, dict)]
        # DASH can include an initialization fragment with no duration.
        if durations and durations[0] is None:
            durations = durations[1:]
        if durations and all(durations):
            return positive(math.fsum(durations))
    return None


def duration_from_metadata(records):
    for item in records:
        for key in ('duration', 'duration_string', 'video_duration', 'manifest_duration'):
            duration = positive(item.get(key))
            if duration:
                return duration
    for item in records:
        duration = manifest_duration(item)
        if duration:
            return duration
    return None


def media_address(item):
    if item.get('vcodec') == 'none' or item.get('has_drm'):
        return None
    for address in (item.get('url'), item.get('manifest_url')):
        if not isinstance(address, str) or re.search(r'[\s\\\x00-\x1f]', address):
            continue
        try:
            parsed = urlsplit(address)
            host = (parsed.hostname or '').rstrip('.')
            if (parsed.scheme not in ('https', 'http') or parsed.username is not None
                    or not host or host == 'localhost' or host.endswith(('.localhost', '.local'))):
                continue
            try:
                if not ipaddress.ip_address(host).is_global:
                    continue
            except ValueError:
                if '.' not in host or re.fullmatch(r'[\d.]+', host):
                    continue
            return address
        except ValueError:
            continue
    return None


def probe(stream, address, agent, headers):
    """Read container metadata once, with a hard wall-clock deadline."""
    cmd = ['ffprobe', '-v', 'error', '-protocol_whitelist', 'https,http,tls,tcp,crypto',
           '-rw_timeout', '4500000', '-probesize', '1048576', '-analyzeduration', '1000000',
           '-user_agent', agent, '-headers', headers, '-select_streams', 'v:0',
           '-show_entries', 'format=duration:stream=duration,width,height', '-of', 'json', '-i', address]
    try:
        media_guard.check(address)
        result = subprocess.run(cmd, shell=False, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=5, check=True)
        data = json.loads(result.stdout)
        video = (data.get('streams') or [{}])[0]
        duration = positive((data.get('format') or {}).get('duration')) or positive(video.get('duration'))
        if video.get('width') and video.get('height') and not stream.get('width'):
            stream['width'] = video['width']
        return duration, positive(video.get('height'))
    except (OSError, subprocess.SubprocessError, ValueError, AttributeError, TypeError, KeyError) as exc:
        # Do not log the command, which contains a temporary signed media URL.
        log.info('ffprobe · %s · %s', stream.get('protocol') or 'media', type(exc).__name__)
        return None, None
