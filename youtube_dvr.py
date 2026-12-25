"""Freeze a time-addressable YouTube HLS window before copying. No live-edge guessing."""
from datetime import datetime
import math
import time
import re
from urllib.parse import urljoin, urlsplit

from yt_dlp.networking import Request


class WindowUnavailable(Exception):
    pass


def trusted(address):
    if '"' in address:
        raise WindowUnavailable('Invalid segment address')
    u = urlsplit(address)
    if (u.scheme != 'https' or not re.fullmatch(r'[a-z0-9.-]+[.]googlevideo[.]com', u.netloc)
            or any(ord(c) <= 32 or c == chr(92) for c in address)):
        raise WindowUnavailable('Unsupported HLS origin')
    return address


def snapshot(body, base, start, end):
    cursor = duration = init = None
    segments = []
    for line in map(str.strip, body.splitlines()):
        if line.startswith('#EXT-X-PROGRAM-DATE-TIME:'):
            stamp = datetime.fromisoformat(line.split(':', 1)[1].replace('Z', '+00:00'))
            if not stamp.tzinfo:
                raise WindowUnavailable('Missing timezone')
            cursor = stamp.timestamp()
        elif line.startswith('#EXTINF:'):
            duration = float(line.split(':', 1)[1].split(',')[0])
            if not 0 < duration <= 120:
                raise WindowUnavailable('Invalid segment duration')
        elif line.startswith('#EXT-X-MAP:'):
            match = re.fullmatch(r'#EXT-X-MAP:URI="([^"]+)"', line)
            if not match:
                raise WindowUnavailable('Unsupported initialization segment')
            init = trusted(urljoin(base, match[1]))
        elif line.startswith(('#EXT-X-KEY:', '#EXT-X-BYTERANGE:', '#EXT-X-GAP')):
            raise WindowUnavailable('Unsupported HLS segment')
        elif line == '#EXT-X-DISCONTINUITY':
            if segments and segments[-1][1] < end - .001:
                raise WindowUnavailable('Discontinuous timeline')
            cursor = None
        elif line and not line.startswith('#') and duration is not None:
            if cursor is not None:
                stop = cursor + duration
                if stop > start and cursor < end:
                    if segments and abs(segments[-1][1] - cursor) > .1:
                        raise WindowUnavailable('DVR gap')
                    segments.append((cursor, stop, init, trusted(urljoin(base, line))))
                cursor = stop
            duration = None
    if not segments or segments[0][0] > start + .001 or segments[-1][1] < end - .001:
        raise WindowUnavailable('Requested time outside timestamped DVR window')
    lines = ['#EXTM3U', '#EXT-X-VERSION:7', '#EXT-X-PLAYLIST-TYPE:VOD',
             '#EXT-X-TARGETDURATION:' + str(math.ceil(max(b-a for a,b,_,_ in segments)))]
    previous = None
    for a,b,init,address in segments:
        if init and init != previous:
            lines.append(f'#EXT-X-MAP:URI="{init}"')
            previous = init
        lines.extend([f'#EXTINF:{b-a:.6f},', address])
    return chr(10).join(lines + ['#EXT-X-ENDLIST', '']), max(0, start - segments[0][0])


def copy_window(ydl, info, start, end, output, run, *, audio_only=False):
    epoch = info.get('release_timestamp')
    if not isinstance(epoch, (float, int)) or not 0 < epoch < 1e11:
        raise WindowUnavailable('No broadcast start timestamp')
    tracks = info.get('requested_formats') or [info]
    args = ['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'warning', '-y',
            '-abort_on', 'empty_output+empty_output_stream']
    deadline = time.monotonic() + 300
    for number, track in enumerate(tracks):
        if track.get('protocol') not in ('m3u8', 'm3u8_native'):
            raise WindowUnavailable('No HLS playlist')
        address = trusted(track['url'])
        try:
            with ydl.urlopen(Request(address, headers=track.get('http_headers') or {})) as response:
                body = response.read(4194305)
            if len(body) > 4194304:
                raise WindowUnavailable('Playlist too large')
            frozen, offset = snapshot(body.decode(), address, epoch + start, epoch + end)
        except WindowUnavailable:
            raise
        except Exception as exc:
            raise WindowUnavailable(type(exc).__name__) from exc
        path = output.with_name(f'window-{number}.m3u8')
        # Fetch only selected segments with the same transport as the player.
        def local(match):
            ext = 'ts'
            if 'EXT-X-MAP' in frozen:
                ext = 'mp4' if frozen[match.start()-1] == chr(34) else 'm4s'
            target = output.with_name(f'dvr-{number}-{match.start()}.{ext}')
            try:
                with ydl.urlopen(Request(trusted(match[0]), headers=track.get('http_headers') or {})) as response, target.open('wb') as dest:
                    while block := response.read(262144):
                        if time.monotonic() > deadline or dest.tell() > 268435456:
                            raise WindowUnavailable('DVR segment too large or timed out')
                        dest.write(block)
            except Exception as exc:
                raise WindowUnavailable(type(exc).__name__) from exc
            return target.name
        # Local names are generated here. Never pass a remote playlist to FFmpeg.
        frozen = re.sub(r'https://[^"\s]+', local, frozen)
        path.write_text(frozen, encoding='utf-8')
        args += ['-protocol_whitelist', 'file']
        args += ['-itsoffset', f'{-offset:.6f}', '-i', str(path)]
    args += (['-map','0:a:0','-vn'] if audio_only else
             ['-map','0:v:0','-map','1:a:0' if len(tracks)>1 else '0:a:0?'])
    args += ['-t', f'{end-start:.6f}', '-c','copy','-use_editlist','1','-avoid_negative_ts','disabled',str(output)]
    run(args)
    if not output.is_file() or not output.stat().st_size:
        raise WindowUnavailable('Empty DVR export')
    return output
