"""Build a nine-cell sampling plan. Never fetch or decode pixels on the server."""
import math
import re
from urllib.parse import urlsplit

import media_metadata as media
from media_relay import playback_headers
from pin_proxy import media_url


def sheet(url, platform):
    if not isinstance(url,str) or not url.startswith('https://') or len(url)>8192:
        return None
    parts = urlsplit(url)
    if not parts.hostname or parts.username is not None:
        return None
    # Use the CDN first, then a signed same-origin URL for hosts without CORS.
    return dict(url=url, proxy=media_url(url,False,platform,{},'image/jpeg'))


def storyboard(info, platform, duration):
    plans = []
    for f in info.get('formats') or ():
        if f.get('protocol')!='mhtml' and not re.fullmatch(r'sb[0-9]+',str(f.get('format_id'))):
            continue
        cols,rows = f.get('columns'),f.get('rows')
        if not all(type(n) is int and 0<n<=200 for n in (cols,rows)):
            continue
        fragments = f.get('fragments') or [f]
        capacity = rows*cols
        total = len(fragments)*capacity
        rate = media.positive(f.get('fps'))
        if duration and rate:
            total = min(total,round(duration*rate))
        elif len(fragments)>1:
            full,last = (media.positive(p.get('duration')) for p in (fragments[0],fragments[-1]))
            if full and last:
                total -= capacity - min(capacity, max(1,round(capacity*last/full)))
        if total<2:
            continue
        sheets,cells = {},[]
        for i in range(9):
            idx, cell = divmod(round(i*(total-1)/8), capacity)
            if idx not in sheets:
                item = sheet(fragments[idx].get('url'),platform)
                if not item:
                    break
                sheets[idx] = item
            cells.append([list(sheets).index(idx),cell%cols,cell//cols])
        if len(cells)==9:
            score = (min(total,9),-abs((media.positive(f.get('width')) or 0)-160),-len(sheets))
            plans.append((score,dict(cols=cols,rows=rows,sheets=list(sheets.values()),cells=cells)))
    if plans:
        return max(plans,key=lambda x:x[0])[1]
    # Different sizes of a single cover are not a scene sequence.
    timed = {}
    for thumb in info.get('thumbnails') or ():
        stamp = thumb.get('timestamp',thumb.get('time'))
        if type(stamp) in (float,int) and math.isfinite(stamp) and 0<=stamp<=(duration or 1e9):
            item=sheet(thumb.get('url'),platform)
            if item:
                timed[stamp]=item
    if len(timed)>1:
        times=sorted(timed)
        items=[timed[min(times,key=lambda t:abs(t-(duration or times[-1])*i/8))] for i in range(9)]
        return dict(cols=1,rows=1,sheets=items,cells=[[i,0,0] for i in range(9)])


def enrich(result,platform,info,url,opts,client):
    if result.get('isLive'):
        return
    if not result.get('storyboard'):
        plan=storyboard(info,platform,result['duration'])
        if plan:
            result['storyboard']=plan
    if result.get('frameUrl'):
        return
    if platform=='YouTube':
        from youtube_preview import frame_track
        link=frame_track(info,url,opts,client)
        if link:
            result['frameUrl']=link
        return
    import engine
    tracks=[t for t in media.streams(info) if media.video_track(t) and t.get('url')]
    tracks.sort(key=lambda t:(engine.is_hls(t),abs((media.video_height(t) or 0)-360)))
    for track in tracks:
        hls=engine.is_hls(track)
        ext=track.get('ext','mp4')
        if not hls and ext not in ('mp4','webm'):
            continue
        headers=playback_headers(opts.get('http_headers'),info.get('http_headers'),track.get('http_headers'))
        address=media_url(track['url'],hls,platform,headers,'video/webm' if ext=='webm' else 'video/mp4')
        if address:
            result.update(frameUrl=address,frameHls=hls)
            return
