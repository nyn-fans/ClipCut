"""Offline regression tests. No external requests or cookies."""
import gzip
import io
import os
import subprocess
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import MagicMock, patch

import static_ffmpeg
from yt_dlp import YoutubeDL
from yt_dlp.extractor.pinterest import PinterestIE
from yt_dlp.networking import Response
from yt_dlp.utils import DownloadError

import app
import clients
import engine
import media_metadata

URL = 'https://www.youtube.com/watch?v=abcdefghijk'
CANONICAL = 'https://www.youtube.com/watch?v=3DcoC8p9az8'
RADIO = CANONICAL + '&list=RDMM3DcoC8p9az8&start_radio=1'
META = {'url': URL, 'title': 'Test', 'duration': 40, 'heights': [720, 1080]}
INFO = {'title': 'Test', 'duration': 40, 'id': 'abcdefghijk', 'extractor': 'youtube',
        'extractor_key': 'Youtube', 'webpage_url': URL,
        'formats': [{'height': 720, 'vcodec': 'avc1', 'acodec': 'mp4a', 'ext': 'mp4',
                     'url': 'https://example.org/stream.mp4', 'protocol': 'https', 'format_id': '22'}]}
RANGE = {'url': URL, 'start': 4, 'end': 12, 'height': 720}
REEL = 'https://www.instagram.com/reel/abcdef/'
VOD = 'https://kick.com/test/videos/12345678-abcd-1234-abcd-123456789abc'
CLIP = 'https://kick.com/test/clips/clip_abc'
XPOST = 'https://x.com/i/status/1851234567891234567'
TIKTOK = 'https://tiktok.com/@example/video/7151234567891234567'
FACEBOOK = 'https://www.facebook.com/watch/?v=123456789'
PIN = 'https://www.pinterest.com/pin/123456789/'


TWITCH = 'https://clips.twitch.tv/CrispFriendlyExample'
TWITCH_CHANNEL = 'https://www.twitch.tv/example/clip/CrispFriendlyExample'
TWITCH_VOD = 'https://www.twitch.tv/videos/1234567890'


class ClipTests(unittest.TestCase):
    def setUp(self):
        # Resolve synthetic offline media fixtures without querying public DNS.
        self.enterContext(patch('media_guard.addresses',return_value={'8.8.8.8'}))
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.client = app.app.test_client()
        # Media unit tests isolate permission checks, covered separately by test_accounts.
        self.enterContext(patch.object(app.accounts, 'authorize_media'))
        self.enterContext(patch.object(app, 'runtime', self.root))
        self.enterContext(patch.object(engine, 'metadata', engine.MetadataCache()))

    @patch('media_metadata.probe', side_effect=AssertionError('unexpected probe'))
    def test_all_platforms_report_real_heights_in_order(self, _):
        tracks = [{'height': h} for h in (2160, '144', 240, 720, 1080, 720, 4320, 360)]
        tracks += [{'resolution': '854x480'}, {'format_note': '1440p60 HDR'},
                   {'format_id': 'V_540P'}, {'format': 'stream - 1080×1920'},
                   {'height': 888, 'has_drm': True}, {'height': 999, 'vcodec': 'none'},
                   {'height': 777, 'protocol': 'mhtml'}, {'height': 555, 'ext': 'webp'},
                   {'height': -1}, {'height': None}]
        info = dict(INFO, formats=tracks, requested_downloads=[{'requested_formats': [
            {'height': 900, 'acodec': 'none'}, {'height': 333, 'vcodec': 'none'}]}])
        for link in (URL, VOD, REEL, TIKTOK, XPOST, TWITCH, TWITCH_CHANNEL, TWITCH_VOD, FACEBOOK, PIN):
            with self.subTest(link=link), patch.object(YoutubeDL, 'extract_info', return_value=info) as extract:
                response = self.client.post('/api/resolve', json={'url': link})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json['heights'],
                                 [144, 240, 360, 480, 540, 720, 900, 1080, 1440, 1920, 2160, 4320])
                self.assertEqual(extract.call_count, 1)

    def test_x_posts(self):
        from yt_dlp.extractor.twitter import TwitterIE
        for url, suffix in [('https://mobile.twitter.com/user/status/1851234567891234567?s=20',''),
                            ('https://x.com/i/web/status/1851234567891234567/gif/1',''),
                            ('https://twitter.com/user/status/1851234567891234567/video/2','/video/2')]:
            self.assertEqual(engine.source_url(url),(XPOST+suffix,'X'))
            self.assertTrue(TwitterIE.suitable(XPOST+suffix))
        for url in ('https://x.com/home','https://x.com.evil.org/i/status/123',
                    'https://fake.x.com/i/status/123','https://twitter.com/u/status/123/photo/1'):
            with self.assertRaises(engine.ClipError):
                engine.source_url(url)

    def test_supplemental_uhd_tracks_and_cache(self):
        low = dict(INFO, formats=[dict(INFO['formats'][0], height=1080)])
        high = dict(INFO, duration=41, formats=[
            dict(height=2160, vcodec='av01', ext='mp4', acodec='none'),
            dict(height=1440, vcodec='vp9', ext='webm', acodec='none'),
            dict(height=1080, vcodec='vp9'), dict(height=4320, vcodec='none')])
        with patch.object(YoutubeDL, 'extract_info', side_effect=[low, high]) as extract:
            for _ in range(2):
                data = self.client.post('/api/resolve', json={'url': URL}).json
                self.assertEqual(data['heights'], [1080, 1440, 2160])
                self.assertEqual(data['duration'], 40)
            self.assertEqual(extract.call_count, 2)

    def test_supplemental_lookup_preserves_first_result(self):
        first = dict(INFO, formats=[dict(INFO['formats'][0], height=1440)])
        for other in (RuntimeError('offline'), dict(INFO, id='different01')):
            with patch.object(YoutubeDL, 'extract_info', side_effect=[first, other, other]) as extract:
                self.assertEqual(engine.resolve_retry(URL)['heights'], [1440])
                self.assertEqual(extract.call_count, 3)

    def test_adaptive_codecs_on_eight_platforms(self):
        tracks = [dict(height=h, vcodec=c, ext=e, acodec='none')
                  for h, c, e in [(2160, 'av01', 'mp4'), (1440, 'vp9', 'webm')]]
        for link in (URL, VOD, REEL, TIKTOK, XPOST, TWITCH, TWITCH_CHANNEL, TWITCH_VOD, FACEBOOK, PIN):
            with self.subTest(link=link):
                data = engine.describe(dict(INFO, formats=tracks), link)
                self.assertEqual(data['heights'], [1440, 2160])

    def test_default_player_and_legacy_union(self):
        calls = []
        def extract(ydl, url, download):
            group = ydl.params['extractor_args']['youtube']['player_client']
            calls.append(group)
            h = 1080 if group == ['android_vr'] else 2160 if group == ['default'] else 1440
            return dict(INFO, formats=[dict(INFO['formats'][0], height=h)])
        with patch.object(YoutubeDL, 'extract_info', extract):
            self.assertEqual(engine.metadata.resolve(URL)['heights'], [1080,1440,2160])
            self.assertEqual(calls, [['android_vr'], ['default'], list(engine.YOUTUBE_CLIENTS[1:])])

    def test_incomplete_cache_retries_and_keeps_first(self):
        hd = dict(INFO, formats=[dict(INFO['formats'][0],height=1080)])
        uhd = dict(INFO, formats=[dict(height=1440),dict(height=2160)])
        with patch('engine.time.monotonic',return_value=100) as clock, patch.object(
                YoutubeDL, 'extract_info', side_effect=[hd,TimeoutError(),hd,hd,uhd]) as extract:
            self.assertEqual(engine.metadata.resolve(URL)['heights'], [1080])
            self.assertEqual(engine.metadata.resolve(URL)['heights'], [1080])
            clock.return_value = 191
            self.assertEqual(engine.metadata.resolve(URL)['heights'], [1080,1440,2160])
            self.assertEqual(extract.call_count, 5)

    def test_active_live_heights(self):
        live = dict(INFO, is_live=True, duration=None, release_timestamp=1000,
                    formats=[dict(height=h) for h in (2160,1440,720)])
        with patch('engine.time.time',return_value=1060), patch.object(YoutubeDL,'extract_info',return_value=live):
            data=self.client.post('/api/resolve',json={'url':URL}).json
            self.assertTrue(data['isLive'])
            self.assertEqual(data['duration'],60)
            self.assertEqual(data['heights'],[720,1440,2160])
            with self.assertRaises(engine.ClipError):
                engine.describe(live, VOD)

    def test_dvr_window(self):
        from youtube_dvr import snapshot, WindowUnavailable
        body=chr(10).join(['#EXTM3U','#EXT-X-PROGRAM-DATE-TIME:2020-01-01T00:00:00Z',
            '#EXTINF:2,','a.ts','#EXTINF:2,','b.ts','#EXTINF:2,','c.ts'])
        url='https://example.googlevideo.com/playlist.m3u8'
        epoch=1577836800
        playlist,offset=snapshot(body,url,epoch+2.5,epoch+4)
        self.assertEqual(offset,.5)
        self.assertIn('b.ts',playlist)
        self.assertNotIn('a.ts',playlist)
        self.assertNotIn('c.ts',playlist)
        with self.assertRaises(WindowUnavailable):
            snapshot(body,url,epoch+4,epoch+7)
        with self.assertRaises(WindowUnavailable):
            snapshot(body.replace('b.ts','https://invalid.example/b.ts'),url,epoch+2,epoch+4)

    def test_uhd_export_uses_native_player(self):
        for height,codec,ext in [(1440,'vp9','webm'),(2160,'av01','mp4')]:
            def extract(ydl,url,download):
                self.assertEqual(ydl.params['extractor_args']['youtube']['player_client'],['default'])
                base = INFO['formats'][0]
                tracks = [base, dict(base, height=height,vcodec=codec,ext=ext,acodec='none',
                           format_id='video',url='https://example.org/uhd.'+ext),
                           dict(base,height=None,vcodec='none',format_id='audio',ext='m4a',
                                url='https://example.org/audio.m4a')]
                return ydl.process_ie_result(dict(INFO,formats=tracks), download=False)
            def copy(args):
                self.assertIn('https://example.org/uhd.'+ext,args)
                self.assertIn('https://example.org/audio.m4a',args)
                self.assertEqual(args[args.index('-c')+1],'copy')
                Path(args[-1]).write_bytes(b'uhd')
            with patch.object(YoutubeDL,'extract_info',extract), patch.object(engine,'run_copy',copy):
                self.assertEqual(engine.fetch_range(URL,height,1,5,self.root).read_bytes(),b'uhd')

    def test_native_dimensions_across_platforms(self):
        tracks = [dict(width=3840,height=2160,vcodec='none'),
                  dict(width=1280,height=720,protocol='mhtml'),
                  dict(width=540,height=960),dict(resolution='1080x1920',vcodec='vp9')]
        for url in (URL,VOD,REEL,TIKTOK,XPOST,TWITCH,TWITCH_CHANNEL,TWITCH_VOD,FACEBOOK,PIN):
            data = engine.describe(dict(INFO,formats=tracks),url)
            self.assertEqual((data['width'],data['height']),(1080,1920))
        self.assertEqual(media_metadata.dimensions(dict(formats=[dict(height=1080)])),{})

    def test_incomplete_social_formats(self):
        base = INFO['formats'][0]
        unknown = dict(base, height=None, url='https://example.org/unknown.mp4')
        formats = [base, unknown, dict(unknown), dict(unknown, vcodec='none', url='https://example.org/a')]
        with patch('media_metadata.probe', return_value=(39, 1080)) as probe:
            result = engine.describe(dict(INFO, formats=formats), FACEBOOK)
            self.assertEqual(result['heights'], [720, 1080])
            self.assertEqual(result['duration'], 40)
            probe.assert_called_once()

    def test_label_only_exact_export(self):
        def extract(ydl, url, download):
            base = INFO['formats'][0]
            formats = [dict(base, height=360), dict(base, height=None, format_id='high',
                       format_note='1080p60', url='https://example.org/high.mp4')]
            return ydl.process_ie_result(dict(INFO, formats=formats), download=False)
        def copy(cmd):
            self.assertIn('https://example.org/high.mp4', cmd)
            self.assertEqual(cmd[cmd.index('-c')+1], 'copy')
            Path(cmd[-1]).write_bytes(b'1080')
        with patch.object(YoutubeDL, 'extract_info', extract), patch.object(engine, 'run_copy', copy):
            for link in (URL, VOD, REEL, TIKTOK, XPOST, TWITCH, TWITCH_CHANNEL, TWITCH_VOD, FACEBOOK, PIN):
                with self.subTest(link=link):
                    self.assertEqual(engine.fetch_range(link,1080,1,4,self.root).read_bytes(), b'1080')

    def test_initial_asset_budget_and_cache(self):
        total = 0
        for file in Path(app.app.static_folder).iterdir():
            if file.name in ('encoder.js', 'CLIPCUTLOGO.png'):  # Deferred worker and full-size source artwork
                continue
            url = '/' if file.name == 'index.html' else '/static/' + file.name
            with self.subTest(url=url), self.client.get(url, headers={'Accept-Encoding':'gzip'}) as response:
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers['Cache-Control'], 'no-cache' if url == '/' else 'public, max-age=604800')
                # Check caching for all assets, count only those loaded on the studio page.
                if file.name not in ('dashboard.css','panel.js'):
                    total += len(response.data)
                else:
                    self.assertNotIn(('/static/'+file.name).encode(), self.client.get('/').data)
                if file.suffix in ('.webp', '.png'):
                    self.assertEqual(response.mimetype, 'image/' + file.suffix[1:])
                    self.assertNotIn('Content-Encoding', response.headers)
                    self.assertEqual(response.data, file.read_bytes())
                else:
                    self.assertEqual(response.headers['Content-Encoding'], 'gzip')
                    self.assertIn('Accept-Encoding', response.vary)
                    expected = file.read_bytes()
                    if url == '/' and app.snow_available():
                        expected = expected.replace(b'</body>', app.SNOW_TAG.encode()+b'</body>')
                    self.assertEqual(gzip.decompress(response.data), expected)
                with self.client.get(url, headers={'If-None-Match':response.headers['ETag'],
                                                   'Accept-Encoding':'gzip'}) as cached:
                    self.assertEqual(cached.status_code, 304)
                    self.assertEqual(cached.data, b'')
        if app.snow_available():
            with self.client.get('/snow/snow.js',headers={'Accept-Encoding':'gzip'}) as snow:
                self.assertEqual(snow.status_code,200)
                total += len(snow.data)
        self.assertLess(total, 200000)

    def test_gzip_negotiation(self):
        url = '/static/studio.js?v=1.1.1'
        with self.client.get(url, headers={'Accept-Encoding':'gzip;q=0, identity'}) as raw:
            self.assertNotIn('Content-Encoding', raw.headers)
            self.assertEqual(raw.data, (Path(app.app.static_folder)/'studio.js').read_bytes())
        with self.client.get(url, headers={'Accept-Encoding':'gzip','Range':'bytes=0-19'}) as partial:
            self.assertEqual(partial.status_code, 206)
            self.assertNotIn('Content-Encoding', partial.headers)
            self.assertEqual(len(partial.data), 20)
        with self.client.post('/api/resolve', json={}, headers={'Accept-Encoding':'gzip'}) as reply:
            self.assertEqual(reply.headers['Cache-Control'], 'no-store')
            self.assertIn(b'error', gzip.decompress(reply.data))

    def test_twitch_routes_and_preview(self):
        from yt_dlp.extractor.twitch import TwitchClipsIE,TwitchVodIE
        from pin_proxy import _signer
        for link in (TWITCH,TWITCH_CHANNEL,TWITCH_VOD):
            vod = link == TWITCH_VOD
            self.assertEqual(engine.source_url(link+'?t=10s'),(link,'Twitch'))
            self.assertTrue((TwitchVodIE if vod else TwitchClipsIE).suitable(link))
            opts=engine.options(link)
            self.assertEqual(opts['http_headers']['Referer'],'https://www.twitch.tv/')
            if clients.chrome_target():
                self.assertEqual(opts['impersonate'],clients.chrome_target())
            track=dict(INFO['formats'][0],url='https://usher.ttvnw.net/vod/123.m3u8' if vod
                       else 'https://clips-media-assets2.twitch.tv/demo.mp4',
                       protocol='m3u8_native' if vod else 'https')
            with patch.object(YoutubeDL,'extract_info',return_value=dict(INFO,formats=[track])):
                data=self.client.post('/api/preview',json={'url':link,'platform':'Twitch'}).json
                self.assertEqual(data['kind'],'hls' if vod else 'video')
                self.assertEqual(data['url'],track['url'])
                data=self.client.post('/api/preview',json={'url':link,'retry':True}).json
                token=_signer.loads(data['url'].split('/')[-1])
                self.assertEqual(token[:3],[track['url'],vod,'Twitch'])
                self.assertEqual(token[3]['Referer'],'https://www.twitch.tv/')
        for invalid in ('https://twitch.tv/example','https://x.twitch.tv/videos/123',
                        'https://clips.twitch.tv.evil.example/test','https://twitch.tv/videos/foo'):
            with self.assertRaises(engine.ClipError):
                engine.source_url(invalid)

    def test_twitch_ranges(self):
        for link in (TWITCH,TWITCH_CHANNEL,TWITCH_VOD):
            vod=link==TWITCH_VOD
            def extract(ydl,url,download):
                self.assertEqual(url,link)
                track=dict(INFO['formats'][0],protocol='m3u8_native' if vod else 'https',
                           url='https://video.ttvnw.net/clip.'+('m3u8' if vod else 'mp4'))
                return ydl.process_ie_result(dict(INFO,formats=[track]),download=False)
            def copy(args):
                self.assertEqual(args[args.index('-c')+1],'copy')
                self.assertEqual(float(args[args.index('-ss')+1]),3)
                self.assertEqual(float(args[args.index('-t')+1]),5)
                Path(args[-1]).write_bytes(b'clip')
            with patch.object(YoutubeDL,'extract_info',extract), patch.object(engine,'run_copy',copy):
                self.assertEqual(engine.fetch_range(link,720,3,8,self.root).read_bytes(),b'clip')

    def test_direct_media(self):
        for link in (URL,VOD,REEL,TIKTOK,XPOST,TWITCH,FACEBOOK,PIN):
            with self.subTest(link=link), patch.object(YoutubeDL,'extract_info',return_value=INFO['formats'][0]):
                data=self.client.post('/api/direct',json=dict(url=link,height=720))
                self.assertEqual(data.json['tracks'],[dict(url=INFO['formats'][0]['url'],hls=False)])
                self.assertEqual(data.headers['Cache-Control'],'no-store')
                self.assertFalse(self.client.post('/api/direct',json=dict(url=link,height=1440)).json['tracks'])
        for changes in (dict(url='https://rr.googlevideo.com/videoplayback?ip=192.0.2.1'),
                        dict(url='file:///offline'),dict(has_drm=True),dict(http_headers={'Cookie':'secret'})):
            with patch.object(YoutubeDL,'extract_info',return_value=dict(INFO['formats'][0],**changes)):
                self.assertEqual(engine.direct_sources(URL,720,False),[])
        sound={'url':'https://cdn.example.org/audio.m4a','protocol':'https','vcodec':'none'}
        with patch.object(YoutubeDL,'extract_info',return_value=sound):
            self.assertEqual(engine.direct_sources(REEL,0,True),[dict(url=sound['url'],hls=False)])

    def test_audio_transport(self):
        def extract(ydl,url,download):
            base=INFO['formats'][0]
            tracks=[dict(base)]
            if url==URL:
                tracks.append(dict(base,vcodec='none',height=None,ext='m4a',format_id='140',
                                   url='https://example.org/sound.m4a'))
            return ydl.process_ie_result(dict(INFO,formats=tracks),download=False)
        def copy(args):
            self.assertEqual(args[args.index('-map')+1],'0:a:0')
            self.assertIn('-vn',args)
            self.assertEqual(args[args.index('-c')+1],'copy')
            self.assertEqual(float(args[args.index('-ss')+1]),2)
            self.assertEqual(float(args[args.index('-t')+1]),3)
            if link==URL:
                self.assertIn('https://example.org/sound.m4a',args)
            Path(args[-1]).write_bytes(b'audio')
        for link in (URL,VOD,REEL,TIKTOK,XPOST,TWITCH,FACEBOOK,PIN):
            with patch.object(engine.metadata,'resolve',return_value=META), patch.object(
                    YoutubeDL,'extract_info',extract),patch.object(engine,'run_copy',copy):
                for fmt in ('mp3','m4a'):
                    with self.client.post('/api/range',json=dict(url=link,start=2,end=5,format=fmt)) as response:
                        self.assertEqual(response.mimetype,'audio/mp4')
                        self.assertEqual(response.headers['Content-Disposition'],f'attachment; filename="ClipCut.{fmt}"')
                        self.assertEqual(response.data,b'audio')
        self.assertEqual(self.client.post('/api/range',json=dict(RANGE,format='invalid')).status_code,400)

    def test_platforms(self):
        with YoutubeDL(engine.options()) as ydl:
            for url in (URL, 'https://youtu.be/abcdefghijk', 'https://kick.com/test/clips/clip_abc',
                        'https://www.instagram.com/reel/abcdef/', 'https://vm.tiktok.com/abc/',
                        'https://www.tiktok.com/@example/video/7151234567891234567'):
                normalized, platform = engine.source_url(url)
                self.assertEqual(normalized, URL if platform == 'YouTube' else url)
                self.assertTrue(any(ie.suitable(normalized) for name,ie in ydl._ies.items() if name != 'Generic'), url)
        for url in ['file:///test', 'https://localhost/', 'https://youtube.com.evil.invalid/',
                    'https://youtube.com@localhost/', 'https://youtube.com:8080/', 'http://kick.com/']:
            self.assertEqual(self.client.post('/api/resolve', json={'url': url}).status_code, 400)

    def test_social_clients_and_extractors(self):
        for link, ref in [(REEL,'www.instagram.com'), (REEL.replace('/reel/', '/p/'),'www.instagram.com'),
                          (REEL.replace('/reel/', '/tv/'),'www.instagram.com'), (VOD,'kick.com'),
                          (CLIP,'kick.com'), (TIKTOK,'www.tiktok.com'), ('https://vm.tiktok.com/abc/','www.tiktok.com'),
                          ('https://vt.tiktok.com/abc/','www.tiktok.com')]:
            url, _ = engine.source_url(link)
            with self.subTest(link=link), YoutubeDL(engine.options(url)) as ydl:
                self.assertTrue(any(ie.suitable(url) for k,ie in ydl._ies.items() if k != 'Generic'))
                self.assertFalse(ydl.params.get('cookiefile') or ydl.params.get('cookiesfrombrowser'))
                self.assertEqual(ydl.params['http_headers']['Referer'], 'https://' + ref + '/')
                if clients.chrome_target():
                    self.assertEqual(ydl.params['impersonate'], clients.chrome_target())
                    self.assertIn('Chrome/'+clients.chrome_target().version, ydl.params['http_headers']['User-Agent'])
        with patch.object(clients, 'chrome_target', return_value=None):
            self.assertNotIn('impersonate', engine.options(REEL))
        self.assertNotIn('impersonate',engine.options(URL))

    def test_facebook_pinterest_formats(self):
        cases = [
            ('https://facebook.com/watch?v=123456789&ref=share', FACEBOOK, 'Facebook'),
            ('https://m.facebook.com/page/videos/123456789/', FACEBOOK, 'Facebook'),
            ('https://www.facebook.com/user/videos/title/123456789/', FACEBOOK, 'Facebook'),
            ('https://facebook.com/reel/123456789/?ref=x', 'https://www.facebook.com/reel/123456789', 'FacebookReel'),
            ('https://tr.pinterest.com/pin/123456789/?x=1', PIN, 'Pinterest'),
            ('https://az.pinterest.com/pin/123456789/?x=1', PIN, 'Pinterest'),
            ('https://pinterest.com/pin/title--123456789/sent/', PIN, 'Pinterest'),
            ('https://www.pinterest.co.uk/pin/123456789/', PIN, 'Pinterest')]
        for link, canonical, key in cases:
            url, platform = engine.source_url(link)
            with self.subTest(link=link), YoutubeDL(engine.options(url)) as ydl:
                self.assertEqual(url, canonical)
                self.assertEqual(platform, 'Pinterest' if key=='Pinterest' else 'Facebook')
                self.assertEqual(next(k for k,ie in ydl._ies.items() if ie.suitable(url)),key)
                self.assertEqual(ydl.params['http_headers']['Referer'], 'https://www.'+platform.lower()+'.com/')
                self.assertEqual(ydl.params['impersonate'], clients.chrome_target())
                self.assertFalse(ydl.params.get('cookiefile'))

    def test_short_video_links(self):
        for link, platform, redirects, expected in [
                ('https://fb.watch/Ab_-23/', 'Facebook', ['https://m.facebook.com/user/videos/123456789/'], FACEBOOK),
                ('https://pin.it/abc123', 'Pinterest', ['https://api.pinterest.com/url_shortener/abc123/redirect/?x=1',
                 'https://tr.pinterest.com/pin/123456789/sent/?invite=x'], PIN)]:
            with self.subTest(link=link), patch('curl_cffi.requests.Session') as session, \
                    patch.object(YoutubeDL, 'extract_info', return_value=INFO) as extract:
                stream = session.return_value.__enter__.return_value.stream
                stream.side_effect = [nullcontext(MagicMock(status_code=302,headers={'Location':target})) for target in redirects]
                result = self.client.post('/api/resolve',json={'url':link,'platform':platform})
                self.assertEqual(result.json['url'],expected)
                extract.assert_called_once_with(expected,download=False)
                self.assertEqual(stream.call_count,len(redirects))
                session.assert_called_once_with(impersonate='chrome',trust_env=False)
                for call in stream.call_args_list:
                    self.assertFalse(call.kwargs['allow_redirects'])
                    self.assertEqual(call.kwargs['timeout'],(5,15))

    def test_short_links_reject_unsafe_or_unrelated_destinations(self):
        for target in ['https://127.0.0.1/pin/123/', 'https://pinterest.com.invalid/pin/123/',
                       'https://pin.it/loop', 'http://pinterest.com/pin/123/', 'https://user@pinterest.com/pin/123/',
                       'https://www.facebook.com/reel/123', 'https://www.pinterest.com/board/photos/']:
            with self.subTest(target=target), patch('curl_cffi.requests.Session.stream') as stream, \
                    patch.object(YoutubeDL,'extract_info') as extract:
                stream.return_value=nullcontext(MagicMock(status_code=302,headers={'Location':target}))
                result=self.client.post('/api/resolve',json={'url':'https://pin.it/loop'})
                self.assertEqual(result.status_code,422)
                self.assertEqual(stream.call_count,1)
                extract.assert_not_called()

    @patch.object(YoutubeDL, 'urlopen', side_effect=AssertionError('unexpected network request'))
    def test_pin_extractor_and_preview_choices(self, _):
        # Use real yt-dlp parsing and format selection, replacing just the HTTP responses.
        mp4 = 'https://v1.pinimg.com/videos/mc/720p/clip.mp4'
        hls = 'https://v1.pinimg.com/videos/mc/hls/clip.m3u8'
        manifest = (b'#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=640x360,'
                    b'CODECS="avc1.42E01E,mp4a.40.2"\n360.m3u8\n')
        formats = {'V_720P':{'url':mp4,'height':720,'width':1280,'duration':12900},
                   'V_HLSV4':{'url':hls,'duration':12900}}
        pin = {'id':'123456789','title':'Video','domain':None,'videos':{'video_list':formats}}
        for data in (pin, dict(pin,domain='example.org',embed={'src':'https://example.org/post'}),
                     dict(pin,videos=None,story_pin_data={'pages':[{'blocks':[{'video':pin['videos']}]}]})):
            with patch.object(PinterestIE,'_download_json',return_value={'resource_response':{'data':data}}), \
                    patch.object(PinterestIE,'_request_webpage',
                                 side_effect=lambda *a,**k:Response(io.BytesIO(manifest),hls,{})):
                info = engine.resolve_retry(PIN)
                self.assertEqual((info['duration'],info['heights']),(12.9,[360,720]))
                result = self.client.post('/api/preview',json={'url':PIN})
                self.assertEqual(result.json['url'],mp4)
                self.assertEqual(result.json['alternatives'][0]['url'],hls)
                result = self.client.post('/api/preview',json={'url':PIN,'retry':True})
                self.assertEqual(result.json['kind'], 'video')
                self.assertEqual(result.json['alternatives'][0]['kind'], 'hls')
                for item, expected in zip([result.json, *result.json['alternatives']], [mp4, hls]):
                    self.assertTrue(item['url'].startswith('/api/pin-media/'))
                    with patch('pin_proxy.requests.get') as get:
                        upstream = get.return_value
                        upstream.status_code = 200 if expected == hls else 206
                        upstream.headers = {} if expected == hls else {'Content-Range':'bytes 0-2/3','Content-Length':'3'}
                        upstream.raw.read.return_value = manifest
                        upstream.iter_content.return_value = [b'mp4']
                        res = self.client.get(item['url'], headers={'Range':'bytes=0-'})
                        self.assertEqual(get.call_args.args[0], expected)
                        headers = get.call_args.kwargs['headers']
                        self.assertEqual(headers['Referer'], 'https://www.pinterest.com/')
                        if expected == hls:
                            self.assertNotIn('Range', headers)
                            self.assertIn(b'/api/pin-media/', res.data)
                        else:
                            self.assertEqual(headers['Range'], 'bytes=0-')
                            self.assertEqual(res.status_code, 206)
                            self.assertEqual(res.headers['Content-Range'], 'bytes 0-2/3')
                            self.assertEqual(res.data, b'mp4')
                self.assertEqual(result.headers['Cache-Control'],'no-store')
                with engine.open_ydl(PIN, engine.range_options(PIN,'best',1,4)) as ydl:
                    self.assertEqual(ydl.extract_info(PIN,download=False)['url'],mp4)

    def test_preview_prefers_highest_progressive_mp4(self):
        streams = [
            dict(url='https://v.pinimg.com/main.m3u8', protocol='m3u8_native',
                 ext='mp4', height=2160, vcodec='avc1'),
            dict(url='https://v.pinimg.com/480.mp4', protocol='https', ext='mp4', height=480),
            dict(url='https://v.pinimg.com/1080.mp4', protocol='https', ext='mp4', height=1080)]
        with patch.object(YoutubeDL, 'extract_info', return_value={'formats': streams}), \
                patch('preview.media_url', side_effect=lambda url, *args: url):
            for link in (PIN, CLIP):
                item = self.client.post('/api/preview', json={'url':link}).json
                self.assertEqual(item['url'], streams[2]['url'])
                self.assertEqual(item['alternatives'][0]['url'], streams[1]['url'])
                self.assertEqual(item['alternatives'][1]['kind'], 'hls')

    def test_pin_hls_only(self):
        playlist = 'https://v.pinimg.com/clip.m3u8?token=example'
        with patch.object(YoutubeDL, 'extract_info', return_value={
                'url':playlist, 'protocol':'m3u8_native', 'ext':'mp4'}):
            self.assertEqual(self.client.post('/api/preview', json={'url':PIN}).json['url'],playlist)
            item = self.client.post('/api/preview', json={'url':PIN,'retry':True}).json
        self.assertEqual(item['kind'], 'hls')
        with patch('pin_proxy.requests.get') as get:
            self.assertEqual(self.client.get('/api/pin-media/invalid').status_code,403)
            get.assert_not_called()
            upstream = get.return_value
            upstream.status_code = 200
            upstream.headers = {'Content-Type':'application/vnd.apple.mpegurl'}
            upstream.raw.read.return_value = b'#EXTM3U\n#EXTINF:3,\npart.ts\n#EXT-X-ENDLIST'
            response = self.client.get(item['url'])
            segment = response.data.decode().splitlines()[2]
            self.assertTrue(segment.startswith('/api/pin-media/'))
            upstream.headers = {}
            upstream.iter_content.return_value = [b'data']
            self.assertEqual(self.client.get(segment).data, b'data')
            self.assertEqual(get.call_args.args[0], 'https://v.pinimg.com/part.ts')
            self.assertFalse(get.call_args.kwargs['allow_redirects'])
            upstream.raw.read.return_value = b'#EXTM3U\nhttps://example.org/outside.ts'
            self.assertEqual(self.client.get(item['url']).status_code,502)

    def test_pin_export_prefers_exact_height_then_progressive(self):
        mp4 = 'https://v.pinimg.com/video.mp4?token=example'
        hls = 'https://v.pinimg.com/main.m3u8'
        data = {'id':'123456789', 'videos':{'video_list':{
            'V_480P':{'url':mp4, 'height':480, 'duration':12000},
            'V_HLS':{'url':hls, 'duration':12000}}}}
        manifest = b'#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1200000,RESOLUTION=1280x720\n720.m3u8\n'
        def copy(cmd):
            self.assertEqual(cmd[cmd.index('-i')+1], expected)
            Path(cmd[-1]).write_bytes(b'copied')
        with patch.object(PinterestIE, '_download_json', return_value={'resource_response':{'data':data}}), \
                patch.object(PinterestIE, '_request_webpage', side_effect=lambda *a, **k: Response(io.BytesIO(manifest),hls,{})), \
                patch.object(engine, 'run_copy', copy), patch.object(engine, 'download_fallback', side_effect=AssertionError):
            expected = 'https://v.pinimg.com/720.m3u8'
            self.assertEqual(engine.fetch_range(PIN,720,1,4,self.root).read_bytes(),b'copied')
            expected = mp4
            data['videos']['video_list']['V_480P']['height'] = 720
            self.assertEqual(engine.fetch_range(PIN,720,1,4,self.root).read_bytes(),b'copied')

    def test_pin_empty_api_public_metadata(self):
        page = ('<meta property="og:url" content="'+PIN+'">'
                '<meta property="og:video" content="https://v.pinimg.com/video.mp4">'
                '<meta property="og:video:height" content="480">')
        with patch.object(PinterestIE,'_download_json',return_value={'resource_response':{'data':None}}), \
                patch.object(PinterestIE,'_download_webpage',return_value=page), \
                patch('engine.media.probe',return_value=(19.5,480)):
            response=self.client.post('/api/resolve',json={'url':PIN})
            self.assertEqual(response.json['duration'],19.5)
            self.assertEqual(response.json['heights'],[480])
            self.assertEqual(self.client.post('/api/preview',json={'url':PIN}).json['url'],'https://v.pinimg.com/video.mp4')

    def test_photo_pin(self):
        image='https://i.pinimg.com/736x/ab/cd/test.png'
        pin={'id':PIN.rstrip('/').split('/')[-1],'images':{'736x':{'url':image,'width':736}}}
        with patch.object(PinterestIE,'_download_json',return_value={'resource_response':{'data':pin}}), patch.object(PinterestIE,'_download_webpage',return_value=''):
            result=self.client.post('/api/resolve',json={'url':PIN})
            self.assertEqual(result.status_code,200,result.json)
            self.assertEqual(result.json['kind'],'image')
            self.assertTrue(all('/originals/' in opt['url'] for opt in result.json['images']))
            self.assertEqual(result.json['images'][0]['url'],image.replace('/736x/','/originals/'))
            self.assertTrue(result.json['images'][0]['fallback'].startswith('/api/pin-media/'))

    def test_pin_no_video_or_unrelated_media(self):
        empty={'id':'123456789','images':{}}
        with patch.object(PinterestIE,'_download_json',return_value={'resource_response':{'data':empty}}), \
                patch.object(PinterestIE,'_download_webpage') as get_page, \
                patch.object(YoutubeDL,'urlopen',side_effect=AssertionError('unexpected request')):
            for address in ('https://i.pinimg.com/pin.jpg','https://pinimg.com.invalid/test.mp4',
                            'https://127.0.0.1/test.mp4','https://v.pinimg.com@localhost/test.mp4'):
                get_page.return_value='<meta property="og:video" content="'+address+'">'
                result=self.client.post('/api/resolve',json={'url':PIN})
                self.assertEqual(result.status_code,422)
                self.assertIn('Pinterest',result.json['error'])
            get_page.return_value=('<meta property="og:url" content="https://www.pinterest.com/pin/987/">'
                                   '<meta property="og:video" content="https://v.pinimg.com/wrong.mp4">')
            self.assertEqual(self.client.post('/api/resolve',json={'url':PIN}).status_code,422)

    def test_new_platform_duration_and_preview(self):
        for link in (FACEBOOK,PIN):
            with self.subTest(link=link), patch('media_metadata.probe',return_value=(14.25,720)) as probe:
                info=dict(INFO,duration=0,formats=[dict(INFO['formats'][0],duration=12)])
                self.assertEqual(engine.describe(info,link)['duration'],12)
                probe.assert_not_called()
                info['formats'][0].pop('duration')
                self.assertEqual(engine.describe(info,link)['duration'],14.25)
                probe.assert_called_once()
                with patch.object(YoutubeDL,'extract_info',return_value=info) as extract:
                    preview=self.client.post('/api/preview',json={'url':link})
                    self.assertEqual(preview.json,{'kind':'video','url':INFO['formats'][0]['url']})
                    extract.assert_called_once_with(link,download=False)

    @patch('media_metadata.probe')
    def test_social_alternative_durations(self, probe):
        fmt = INFO['formats'][0]
        cases = [
            (REEL, {'duration':None,'duration_string':'01:02:03.5'}, 3723.5),
            (REEL, {'formats':[dict(fmt, duration=12.25)]}, 12.25),
            (VOD, {'manifest':{'duration':'PT1H3M2S'}}, 3782),
            (VOD, {'formats':[dict(fmt, fragments=[{}, {'duration':6},{'duration':'3.5'}])]}, 9.5),
            (CLIP, {'manifest':'#EXTM3U\n#EXTINF:4.25,\nf.ts\n#EXTINF:5,\ng.ts\n#EXT-X-ENDLIST'}, 9.25),
            (CLIP, {'manifest':'<MPD mediaPresentationDuration="PT35.75S"/>'},35.75),
            (TIKTOK, {'duration':float('nan'), 'formats':[], 'requested_formats':[
                {'vcodec':'none','duration':100}, dict(fmt, duration_string='00:21')]},21),
            (TIKTOK, {'requested_downloads':[{'requested_formats':[dict(fmt, duration=9)]}]},9),
        ]
        for url, values, expected in cases:
            with self.subTest(url=url,expected=expected):
                result = engine.describe({**INFO, 'duration':0, **values}, url)
                self.assertAlmostEqual(result['duration'],expected)
                self.assertEqual(result['heights'],[720])
        probe.assert_not_called()

    @patch('media_metadata.subprocess.run')
    def test_probe_headers_and_fallback(self, run):
        run.return_value.stdout = b'{"format":{"duration":"N/A"},"streams":[{"duration":"17.25","height":480}]}'
        fmt = {'url':'https://cdn.example.org/short.mp4', 'http_headers':{
            'User-Agent':'extractor-agent','Range':'bytes=0-','Cookie':'abc','X-Bad':'x\nY: z'}}
        info = {'duration':None, 'formats':[{'vcodec':'none','url':'https://example.org/audio'},fmt]}
        result = engine.describe(info, CLIP)
        self.assertEqual((result['duration'],result['heights']),(17.25,[480]))
        cmd=run.call_args.args[0]
        self.assertEqual(cmd[0],'ffprobe')
        self.assertEqual(run.call_args.kwargs['timeout'],5)
        self.assertEqual(cmd[-1],fmt['url'])
        self.assertEqual(cmd[cmd.index('-user_agent')+1],'extractor-agent')
        self.assertEqual(cmd[cmd.index('-headers')+1],'Referer: https://kick.com/\r\n')
        self.assertNotIn('example.org',str(result))
        run.return_value.stdout = b'{"format":{"duration":"11.25"}}'
        self.assertEqual(engine.describe(dict(INFO,duration=0),REEL)['duration'],11.25)
        for value in ('file:///secret','http://localhost/test','http://127.0.0.1/a','http://[::1]/video'):
            self.assertIsNone(media_metadata.media_address({'url':value}))

    @patch('media_metadata.subprocess.run', side_effect=subprocess.TimeoutExpired('ffprobe',5))
    @patch.object(YoutubeDL, 'extract_info', return_value=dict(INFO,duration=0))
    def test_browser_duration_after_timeout(self, extract, run):
        result=self.client.post('/api/resolve',json={'url':REEL})
        self.assertEqual(result.status_code,200)
        self.assertIsNone(result.json['duration'])
        body=dict(RANGE,url=REEL)
        def fake(*args):
            path=args[-1] / 'clip.mp4'
            path.write_bytes(b'video')
            return path
        with patch.object(engine,'fetch_range',side_effect=fake) as fetch:
            for duration in (None,False,'15',11,0,-1,float('inf'),float('nan')):
                self.assertEqual(self.client.post('/api/range',json=dict(body,previewDuration=duration)).status_code,400)
            fetch.assert_not_called()
            with self.client.post('/api/range',json=dict(body,previewDuration=12.2)) as response:
                self.assertEqual(response.data,b'video')
            self.assertIsNone(engine.metadata.resolve(REEL)['duration'])
            self.assertEqual(run.call_count,1)
            with patch.object(engine.metadata,'resolve',return_value=META):
                self.assertEqual(self.client.post('/api/range',json=dict(body,end=41,previewDuration=120)).status_code,400)

    @patch.object(YoutubeDL, 'extract_info', return_value=dict(INFO, duration=5.04))
    def test_fractional_end_boundary(self, extract):
        body = dict(RANGE, url=PIN, start=0, end=5.04)
        self.assertEqual(self.client.post('/api/resolve', json={'url':PIN}).json['duration'], 5.04)
        def copy(url, height, start, end, directory):
            self.assertEqual((start, end), (0, 5.04))
            path = directory / 'clip.mp4'
            path.write_bytes(b'video')
            return path
        with patch.object(engine, 'fetch_range', side_effect=copy) as fetch:
            with self.client.post('/api/range', json=body) as response:
                self.assertEqual(response.data, b'video')
            self.assertEqual(self.client.post('/api/range', json=dict(body, end=6)).status_code, 400)
            fetch.assert_called_once()

    def test_social_range_copy(self):
        for link in (REEL,VOD,CLIP,TIKTOK,FACEBOOK,PIN):
            def extract(ydl,url,download):
                self.assertFalse(download)
                self.assertFalse(ydl.params.get('cookiefile'))
                self.assertEqual(list(ydl.params['download_ranges']({'duration':0},ydl)),
                                 [{'start_time':4,'end_time':12}])
                return dict(INFO['formats'][0],duration=0)
            def copy(cmd):
                self.assertEqual(cmd[cmd.index('-c')+1],'copy')
                self.assertEqual(cmd[cmd.index('-ss')+1],'4.000')
                self.assertEqual(cmd[cmd.index('-t')+1],'8.000')
                self.assertIn('Referer:',cmd[cmd.index('-headers')+1])
                Path(cmd[-1]).write_bytes(b'copied')
            with self.subTest(link=link), patch.object(YoutubeDL,'extract_info',extract), patch.object(engine,'run_copy',copy):
                self.assertEqual(engine.fetch_range(link,720,4,12,self.root).read_bytes(),b'copied')

    @patch.object(engine, 'fetch_range', side_effect=AssertionError('unexpected range request'))
    @patch.object(YoutubeDL, 'download', side_effect=AssertionError('unexpected download'))
    @patch.object(YoutubeDL, 'extract_info')
    def test_preview_metadata_only(self, extract, download, fetch_range):
        instagram = 'https://www.instagram.com/reel/abcdef/'
        extract.return_value = dict(INFO, formats=[
            dict(INFO['formats'][0], url='https://example.org/audio.mp4', vcodec='none'),
            dict(INFO['formats'][0], url='https://example.org/hd.mp4', acodec='none'),
            dict(INFO['formats'][0], http_headers={'Cookie':'private'})])
        result = self.client.post('/api/preview', json={'url':instagram})
        self.assertEqual(result.json, {'kind':'video', 'url':'https://example.org/stream.mp4'})
        self.assertEqual(result.headers['Cache-Control'], 'no-store')
        extract.assert_called_once_with(instagram, download=False)
        extract.return_value = dict(INFO, formats=[dict(INFO['formats'][0], protocol='m3u8_native',
                                                        manifest_url='https://example.org/main.m3u8')])
        result = self.client.post('/api/preview', json={'url':'https://kick.com/test/clips/clip_abc'})
        self.assertEqual(result.json, {'kind':'hls', 'url':'https://example.org/main.m3u8'})
        extract.return_value = {'id':'7151234567891234567'}
        result = self.client.post('/api/preview', json={'url':'https://vm.tiktok.com/abc/'})
        self.assertEqual(result.json, {'kind':'tiktok', 'id':'7151234567891234567'})
        extract.return_value = dict(INFO, formats=[dict(INFO['formats'][0],url='file:///private.mp4')])
        self.assertEqual(self.client.post('/api/preview', json={'url':instagram}).status_code,422)
        extract.reset_mock()
        for link in [URL, 'https://example.org/unsupported', 'file:///secret']:
            self.assertEqual(self.client.post('/api/preview', json={'url':link}).status_code,400)
        extract.assert_not_called()
        download.assert_not_called()
        fetch_range.assert_not_called()
        self.assertFalse(list(self.root.iterdir()))

    def test_youtube_radio_extractor_and_variants(self):
        with YoutubeDL(engine.options()) as ydl:
            self.assertIn('YoutubeTab', ydl._ies)
            self.assertIn('Youtube', ydl._ies)
            for link in [RADIO, CANONICAL, 'https://youtu.be/3DcoC8p9az8?si=tracking',
                         'youtu.be/3DcoC8p9az8?si=tracking', 'youtube.com/shorts/3DcoC8p9az8',
                         'm.youtube.com/watch?v=3DcoC8p9az8', 'http://www.youtube.com/watch?v=3DcoC8p9az8',
                         'https://youtube.com/shorts/3DcoC8p9az8',
                         'https://m.youtube.com/watch?v=3DcoC8p9az8&si=test',
                         'https://m.youtube.com/shorts/3DcoC8p9az8#t=12',
                         'https://music.youtube.com/watch?list=RDMM&v=3DcoC8p9az8',
                         'https://www.youtube-nocookie.com/embed/3DcoC8p9az8?start=10',
                         'https://youtube.com/live/3DcoC8p9az8']:
                url, platform = engine.source_url(link)
                self.assertEqual((url, platform), (CANONICAL, 'YouTube'))
                first = next(k for k, ie in ydl._ies.items() if ie.suitable(url))
                self.assertEqual(first, 'Youtube')
        for invalid in ['https://youtube.com/playlist?list=RDMM', CANONICAL+'0',
                        'https://youtube.com/watch?v=123', 'https://youtu.be/3DcoC8p9az!']:
            response = self.client.post('/api/resolve', json={'url':invalid})
            self.assertEqual(response.status_code, 400)
            self.assertIn('Geçerli', response.json['error'])

    def test_canonical_metadata_cache_and_download(self):
        with patch.object(YoutubeDL, 'extract_info', return_value=INFO) as extract:
            for link in (RADIO, CANONICAL, 'https://youtu.be/3DcoC8p9az8'):
                response = self.client.post('/api/resolve', json={'url': link})
                self.assertEqual(response.json['url'], CANONICAL)
                self.assertEqual(response.json['version'], '1.5.5')
            self.assertEqual(extract.call_count, 3)
            self.assertTrue(all(c.args == (CANONICAL,) and c.kwargs == {'download': False} for c in extract.call_args_list))
        def download(ydl, urls):
            self.assertEqual(urls, [CANONICAL])
            Path(ydl.prepare_filename(dict(INFO, ext='mp4'))).write_bytes(b'video')
            return 0
        with patch.object(YoutubeDL, 'extract_info', side_effect=engine.RangeFailure('m3u8_native')) as extract, \
                patch.object(YoutubeDL, 'download', download):
            response = self.client.post('/api/range', json={**RANGE,'url': RADIO})
            self.assertEqual(response.data, b'video')
            response.close()
            extract.assert_called_once_with(CANONICAL, download=False)
            self.assertFalse(list(self.root.iterdir()))

    def test_youtube_isolated_options(self):
        foreign = {'User-Agent': 'Foreign Mobile', 'Referer': 'https://www.instagram.com/'}
        with patch('engine.network_options', side_effect=AssertionError('shared request profile')):
            for url in (URL, 'https://youtu.be/abcdefghijk?si=test', 'https://m.youtube.com/watch?v=abcdefghijk'):
                opts = engine.options(url, headers=foreign, http_headers=foreign, impersonate='chrome',
                                      cookiefile='cookies.txt', cookiesfrombrowser=('chrome',))
                self.assertFalse({'http_headers','impersonate','cookiefile','cookiesfrombrowser'} & opts.keys())
                with YoutubeDL(opts) as ydl:
                    self.assertNotIn('Referer', ydl.params['http_headers'])
                    self.assertNotIn('Mobile', ydl.params['http_headers']['User-Agent'])
                    self.assertEqual(ydl.params['extractor_args']['youtube']['player_client'], ['android_vr'])

    @patch('engine.time.sleep')
    def test_youtube_partial_then_adaptive(self, _):
        low = dict(INFO['formats'][0], height=360, format_id='18')
        tracks = [dict(low, height=h, acodec='none', format_id=str(h))
                  for h in (144,240,480,720,1080,1440,2160)]
        tracks.extend([dict(low, height=999, vcodec='none'),
                       dict(low, height=888, has_drm=True)])
        responses = [DownloadError("Video unavailable. Sign in to confirm you're not a bot"),
                     dict(INFO, formats=[low]), dict(INFO, formats=[]),
                     dict(INFO, formats=tracks)]
        with patch.object(YoutubeDL, 'extract_info', side_effect=responses) as extract:
            for _ in range(2):
                result = self.client.post('/api/resolve', json={'url':URL})
                self.assertEqual(result.json['heights'], [144,240,360,480,720,1080,1440,2160])
            self.assertEqual(extract.call_count, 4)

    def test_youtube_low_result_not_cached(self):
        low = dict(INFO, formats=[dict(INFO['formats'][0], height=360, format_id='18')])
        with patch.object(YoutubeDL, 'extract_info', return_value=low) as extract:
            self.assertEqual(engine.metadata.resolve(URL)['heights'], [360])
            self.assertEqual(extract.call_count, len(engine.YOUTUBE_CLIENTS) + 1)
            self.assertIsNone(engine.metadata.get(URL))
            extract.return_value = INFO
            self.assertEqual(engine.metadata.resolve(URL)['heights'], [720])

    def test_youtube_hd_export_rotates_past_itag18(self):
        clients_used = []
        def extract(ydl, url, download):
            client, = ydl.params['extractor_args']['youtube']['player_client']
            clients_used.append(client)
            low = dict(INFO['formats'][0], height=360, format_id='18')
            formats = [low]
            if client == 'web_safari':
                formats.extend([dict(low, height=1080, format_id='137', acodec='none',
                                     url='https://example.org/1080.mp4'),
                                dict(low, height=None, format_id='140', vcodec='none',
                                     url='https://example.org/audio.m4a', ext='m4a')])
            return ydl.process_ie_result(dict(INFO, formats=formats), download=False)
        def copy(args):
            self.assertIn('https://example.org/1080.mp4', args)
            self.assertIn('https://example.org/audio.m4a', args)
            self.assertEqual(args[args.index('-c')+1], 'copy')
            Path(args[-1]).write_bytes(b'HD')
        with patch.object(YoutubeDL, 'extract_info', extract), patch.object(engine,'run_copy',copy), \
                patch.object(YoutubeDL,'urlopen',side_effect=AssertionError('unexpected request')):
            self.assertEqual(engine.fetch_range(URL,1080,1,5,self.root).read_bytes(), b'HD')
        self.assertEqual(clients_used,['android_vr','web_safari'])

    def test_retries_and_cache(self):
        logs = self.enterContext(self.assertLogs('clipcut', level='INFO'))
        attempts = []
        def fake(ydl, url, download):
            self.assertFalse(download)
            self.assertNotIn('Referer', ydl.params['http_headers'])
            self.assertNotIn('impersonate', ydl.params)
            client = ydl.params['extractor_args']['youtube']['player_client']
            self.assertTrue(ydl.params['noplaylist'])
            self.assertFalse(ydl.params['extract_flat'])
            self.assertFalse(ydl.params.get('cookiefile') or ydl.params.get('cookiesfrombrowser'))
            attempts.append((client, ydl.params['socket_timeout']))
            if len(attempts) < 4:
                raise DownloadError("Video unavailable. Sign in to confirm you're not a bot")
            return INFO
        with patch.object(YoutubeDL, 'extract_info', fake), patch('engine.time.sleep') as sleep:
            for _ in range(2):
                response = self.client.post('/api/resolve', json={'url': URL})
                self.assertEqual(response.json['heights'], [720])
                self.assertNotIn('example.org', response.text)
            self.assertEqual(attempts, [(['android_vr'],12), (['web_safari'],15), (['mweb'],15), (['tv'],15), (['default'],8), (['web_embedded'],8)])
            self.assertIn("Video unavailable. Sign in to confirm you're not a bot", '\n'.join(logs.output))
            self.assertEqual([c.args[0] for c in sleep.call_args_list], [1, 1.5, 2.25])
            self.assertEqual([m.split('Attempt ')[1][:3] for m in logs.output if 'Attempt ' in m],
                             ['1/5', '2/5', '3/5', '4/5'])

    def test_terminal_errors(self):
        for text, code in [('HTTP Error 429',429), ('Sign in to confirm your age',403), ('Private video',403)]:
            with patch.object(YoutubeDL, 'extract_info', side_effect=RuntimeError(text)) as extract:
                self.assertEqual(self.client.post('/api/resolve', json={'url': URL}).status_code, code)
                self.assertEqual(extract.call_count, 1)

    @patch('engine.time.sleep')
    def test_youtube_error_in_console_only(self, _):
        detail = "ERROR: [youtube] abcdefghijk: Sign in to confirm you're not a bot"
        with patch.object(YoutubeDL, 'extract_info', side_effect=RuntimeError(detail)) as extract, \
                self.assertLogs('clipcut', level='ERROR') as logs:
            response = self.client.post('/api/resolve', json={'url': URL})
        self.assertEqual(extract.call_count, 5)
        self.assertEqual(response.status_code, 403)
        self.assertNotIn(detail, response.text)
        self.assertEqual(sum(detail in line for line in logs.output), 5)

    def test_direct_copy_only(self):
        target = self.root / 'video.mp4'
        def run(args, **kwargs):
            self.assertEqual(args[args.index('-c')+1], 'copy')
            self.assertEqual(args[args.index('-ss')+1], '4.000')
            self.assertEqual(args[args.index('-t')+1], '8.000')
            self.assertNotIn('-vf', args)
            target.write_bytes(b'mp4')
        with patch.object(YoutubeDL, 'extract_info', return_value=INFO['formats'][0]), patch('engine.run_copy', run):
            engine.direct(URL, 'best', 4, 12, target)
        self.assertTrue(target.exists())

    def test_bot_fallback(self):
        clients_used = []
        def extract(ydl, url, download):
            self.assertEqual(url, URL)
            clients_used.extend(ydl.params['extractor_args']['youtube']['player_client'])
            self.assertNotIn('Referer', ydl.params['http_headers'])
            self.assertNotIn('impersonate', ydl.params)
            raise DownloadError("Sign in to confirm you're not a bot")
        def download(ydl, urls):
            self.assertEqual(urls, [URL])
            config = ydl.params
            self.assertFalse(config['force_keyframes_at_cuts'])
            ranges = list(config['download_ranges'](INFO, ydl))
            self.assertEqual([(r['start_time'],r['end_time']) for r in ranges], [(4,12)])
            self.assertEqual(config['extractor_args']['youtube']['player_client'], ['web_embedded'])
            self.assertNotIn('impersonate', config)
            self.assertNotIn('Referer', config['http_headers'])
            Path(ydl.prepare_filename(dict(INFO, ext='webm'))).write_bytes(b'mp4')
            return 0
        with patch.object(YoutubeDL, 'extract_info', extract), \
                patch.object(YoutubeDL, 'download', download):
            result = engine.fetch_range('https://youtu.be/abcdefghijk?si=test', 720, 4, 12, self.root)
            self.assertEqual(result.read_bytes(), b'mp4')
            self.assertEqual(clients_used, ['android_vr','web_safari','mweb','tv','web_embedded'])

    def test_youtube_range_retry_isolates_partial_files(self):
        attempts = []
        def download(ydl, urls):
            client, = ydl.params['extractor_args']['youtube']['player_client']
            attempts.append(client)
            output = Path(ydl.prepare_filename(dict(INFO, ext='mp4')))
            self.assertFalse(output.exists())
            if client == 'android_vr':
                output.write_bytes(b'partial')
                raise DownloadError("Sign in to confirm you're not a bot")
            output.write_bytes(b'complete')
            return 0
        with patch.object(engine, 'direct', side_effect=engine.RangeFailure('unsupported transport')), \
                patch.object(YoutubeDL, 'download', download), self.assertLogs('clipcut'):
            result = engine.fetch_range(URL, 720, 4, 12, self.root)
        self.assertEqual(attempts, ['android_vr','web_safari'])
        self.assertEqual(result.read_bytes(), b'complete')

    def test_youtube_range_rate_limit_stops_immediately(self):
        with patch.object(YoutubeDL, 'extract_info', side_effect=DownloadError('HTTP Error 429')) as extract, \
                patch.object(YoutubeDL, 'download') as download, self.assertLogs('clipcut'), \
                self.assertRaises(engine.ClipError) as error:
            engine.fetch_range(URL, 720, 4, 12, self.root)
        self.assertEqual(error.exception.status, 429)
        self.assertEqual(extract.call_count, 1)
        download.assert_not_called()

    def test_manifest_real_yt_dlp_command(self):
        static_ffmpeg.add_paths(weak=True)
        def extract(ydl, url, download=True, **kwargs):
            if not download:
                return {'protocol': 'm3u8_native', 'url': 'https://example.org/manifest.m3u8'}
            info = dict(INFO, formats=[dict(INFO['formats'][0], protocol='m3u8_native',
                                           url='https://example.org/manifest.m3u8')])
            return ydl.process_ie_result(info, download=True)
        class Process:
            def __init__(self, args, **kwargs):
                commands.append(args)
                Path(args[-1].removeprefix('file:')).write_bytes(b'test')
            def __enter__(self):
                return self
            def __exit__(self, *args):
                pass
            def wait(self):
                return 0
        commands = []
        with patch.object(YoutubeDL, 'extract_info', extract), patch('yt_dlp.downloader.external.Popen', Process), \
                patch.object(engine, 'run_copy', side_effect=engine.RangeFailure("test fallback")):
            self.assertTrue(engine.fetch_range(URL,720,4,12,self.root).is_file())
        self.assertEqual(len(commands),1)
        args=commands[0]
        for key, expected in [('-c','copy'),('-f','mp4'),('-ss','4'),('-t','8')]:
            self.assertEqual(args[args.index(key)+1],expected)

    def test_mixed_hls_70_130(self):
        def extract(ydl, url, download):
            self.assertFalse(download)
            self.assertTrue(ydl.params['skip_download'])
            self.assertEqual(ydl.params['proxy'], clients.WARP_SOCKS)
            self.assertEqual(ydl.params['retries'], 3)
            self.assertEqual(ydl.params['socket_timeout'], 15)
            self.assertEqual(list(ydl.params['download_ranges']({}, ydl)), [{'start_time':70,'end_time':130}])
            clients.proxy = ''  # A monitor refresh must not change the route mid-job.
            return {'duration':180, 'http_headers':{'Range':'bytes=0-', 'If-Range':'bad'},
                    'requested_formats':[
                        {'protocol':'https', 'url':'https://example.org/video',
                         'http_headers':{'User-Agent':'test-agent','X-Invalid':'a\r\nb'}},
                        {'protocol':'m3u8_native','url':'https://example.org/audio.m3u8'}]}
        def copy(cmd):
            self.assertEqual(cmd.count('-ss'), 2)
            self.assertEqual(cmd.count('70.000'), 2)
            self.assertEqual(cmd.count('60.000'), 3)
            self.assertEqual(cmd.count(clients.WARP_HTTP), 2)
            self.assertNotIn(clients.WARP_SOCKS, cmd)
            self.assertIn('test-agent',cmd)
            self.assertIn('1:a:0',cmd)
            self.assertEqual(cmd[cmd.index('-c')+1], 'copy')
            for idx, arg in enumerate(cmd):
                if arg == '-headers':
                    value = cmd[idx+1].lower()
                    self.assertNotIn('referer:',value)
                    for bad in ('range:', 'user-agent:', 'x-invalid:'):
                        self.assertNotIn(bad,value)
            Path(cmd[-1]).write_bytes(b'copied')
        with patch.object(clients,'proxy',clients.WARP_SOCKS), patch.object(YoutubeDL,'extract_info',extract), \
                patch.object(engine,'run_copy',copy), patch.object(YoutubeDL,'download') as fallback:
            result = engine.fetch_range(URL,1080,70,130,self.root)
            self.assertEqual(result.read_bytes(), b'copied')
            fallback.assert_not_called()

    def test_range_stderr_and_failure_cleanup(self):
        def fail(ydl, urls):
            self.assertFalse(ydl.params['skip_download'])
            self.assertFalse(ydl.params['quiet'])
            self.assertFalse(ydl.params['force_keyframes_at_cuts'])
            self.assertEqual(ydl.params['proxy'],clients.WARP_HTTP)
            self.assertEqual(list(ydl.params['download_ranges']({},ydl)),[{'start_time':70,'end_time':130}])
            Path(ydl.prepare_filename(dict(INFO,ext='mp4'))+'.part').write_bytes(b'partial')
            ydl.params['logger'].error('stderr first line\nstderr last line')
            raise DownloadError('HTTP Error 403: test detail\nfinal transport detail')
        with patch.object(clients,'proxy',clients.WARP_SOCKS), \
                patch.object(engine,'resolve_retry',return_value=dict(META,duration=180)), \
                patch.object(YoutubeDL,'extract_info',side_effect=DownloadError("direct detail")), \
                patch.object(YoutubeDL,'download',fail), self.assertLogs('clipcut',level='ERROR') as logs:
            response=self.client.post('/api/range',json=dict(RANGE,start=70,end=130))
        self.assertEqual(response.status_code,502)
        for detail in ('direct detail','stderr first line\nstderr last line','HTTP Error 403: test detail\nfinal transport detail'):
            self.assertIn(detail, '\n'.join(logs.output))
            self.assertNotIn(detail, response.json['error'])
        self.assertFalse(list(self.root.iterdir()))

    def test_failed_seek_stops_reading(self):
        child = MagicMock(stderr=io.StringIO("could not seek to position 70\n"))
        child.__enter__.return_value = child
        with patch.dict(os.environ, {'HTTP_PROXY':clients.WARP_SOCKS}), \
                patch('engine.subprocess.Popen',return_value=child) as popen, \
                self.assertRaisesRegex(engine.ClipError, 'atlanamadı'):
            engine.run_copy(['ffmpeg'])
        child.kill.assert_called_once()
        self.assertNotIn('HTTP_PROXY',popen.call_args.kwargs['env'])

    @patch.object(engine, 'resolve_retry', return_value=META)
    def test_validation(self, _):
        with patch.object(engine, 'fetch_range') as fetch:
            for change in [dict(start=-1),dict(end=41),dict(start=12),dict(height=2160),dict(end=None)]:
                self.assertEqual(self.client.post('/api/range', json={**RANGE, **change}).status_code, 400)
            fetch.assert_not_called()

    @patch.object(engine, 'resolve_retry', return_value=META)
    def test_cleanup(self, _):
        def get(*args):
            path=args[-1] / 'stream.mp4'
            (args[-1] / 'file.part').write_bytes(b'part')
            path.write_bytes(b'x'*600000)
            return path
        with patch.object(engine, 'fetch_range', get):
            for complete in (False,True):
                response=self.client.post('/api/range',json=RANGE,buffered=False,headers={'Accept-Encoding':'gzip'})
                self.assertNotIn('Content-Encoding', response.headers)
                self.assertEqual(response.headers['Cache-Control'], 'no-store')
                self.assertEqual(response.status_code,200)
                self.assertTrue(list(self.root.iterdir()))
                if complete:
                    self.assertEqual(len(response.data),600000)
                response.close()
                self.assertFalse(list(self.root.iterdir()))
        def fail(*args):
            get(*args)
            raise engine.ClipError('test failure',502)
        with patch.object(engine, 'fetch_range', fail):
            self.assertEqual(self.client.post('/api/range', json=RANGE).status_code,502)
            self.assertFalse(list(self.root.iterdir()))


if __name__ == '__main__':
    unittest.main()
