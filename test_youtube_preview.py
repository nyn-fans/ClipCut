"""Offline checks for the YouTube-only byte-range endpoint."""
import unittest
from unittest.mock import patch, MagicMock

from yt_dlp import YoutubeDL

import app
import engine
import youtube_preview as proxy


class Preview(unittest.TestCase):
    def setUp(self):
        # Resolve synthetic offline media fixtures without querying public DNS.
        self.enterContext(patch('media_guard.addresses',return_value={'8.8.8.8'}))
        self.client = app.app.test_client()
        self.url = 'https://www.youtube.com/watch?v=abcdefghijk'
        self.info = dict(protocol='https', vcodec='avc1', acodec='mp4a', ext='mp4', height=360,
                         url='https://rr1.googlevideo.com/videoplayback?secret=value')
        self.extract = self.enterContext(patch.object(YoutubeDL, 'extract_info'))
        self.get = self.enterContext(patch('media_relay.requests.Session.get'))
        self.addCleanup(proxy._tickets.clear)

    def ticket(self, code, url=None):
        return self.client.post('/api/youtube-preview', json={'url':url or self.url, 'code':code})

    def test_guard(self):
        for code in (2,5,100,153,None):
            self.assertEqual(self.ticket(code).status_code,400)
        self.assertEqual(self.ticket(101,'https://www.instagram.com/reel/abcdef/').status_code,400)
        self.assertEqual(self.client.get('/api/youtube-media/bad').status_code,404)
        self.extract.assert_not_called()
        self.get.assert_not_called()

    def test_bad_media(self):
        self.extract.return_value = {'formats':[
            dict(self.info, url='https://rr.googlevideo.com.invalid/videoplayback'),
            dict(self.info, url='https://localhost/videoplayback'),
            dict(self.info, acodec='none'), dict(self.info,has_drm=True),
            dict(self.info, protocol='m3u8_native')]}
        self.assertEqual(self.ticket(150).status_code,422)
        self.get.assert_not_called()

    def test_seek(self):
        self.extract.return_value = {'formats':[self.info,dict(self.info,height=2160,acodec='none')]}
        for code in (101,150):
            with patch.object(engine,'fetch_range',side_effect=AssertionError):
                ticket = self.ticket(code)
                self.assertNotIn('googlevideo', ticket.text)
                path = ticket.json['url']
                self.assertEqual(self.client.get(path,headers={'Range':'bytes=0-2,6-8'}).status_code,416)
                for offset in (0,100,22):
                    span = f'{offset}-{offset+2}'
                    up = self.get.return_value = MagicMock(status_code=206)
                    up.headers = {'Content-Range':'bytes '+span+'/500','Content-Length':'3',
                                  'Content-Type':'video/mp4','Accept-Ranges':'bytes'}
                    up.iter_content.return_value = iter([b'xyz'])
                    with self.client.get(path,headers={'Range':'bytes='+span}) as result:
                        self.assertEqual(result.status_code,206)
                        self.assertEqual(result.headers['Content-Range'],up.headers['Content-Range'])
                        self.assertEqual(result.data,b'xyz')
                        self.assertEqual(result.headers['Cache-Control'],'no-store')
                    up.close.assert_called_once()
                    self.assertEqual(self.get.call_args.args[0],self.info['url'])
                    self.assertEqual(self.get.call_args.kwargs['headers']['Range'],'bytes='+span)
                    self.assertFalse(self.get.call_args.kwargs['allow_redirects'])
                    self.assertTrue(self.get.call_args.kwargs['stream'])
        self.assertEqual(self.extract.call_count,2)

    def test_cold_first_click(self):
        self.extract.side_effect = [RuntimeError('Video unavailable'), {'formats':[]}, {'formats':[self.info]}]
        ticket = self.ticket(101)
        self.assertEqual(ticket.status_code,200)
        self.assertEqual(self.extract.call_count,3)
        stream = proxy.lookup(ticket.json['url'].split('/')[-1])
        self.assertEqual(stream.client,'mweb')
        self.assertFalse(ticket.json['fragmented'])

    def test_unusable_direct_stream_rotates_on_same_get(self):
        from werkzeug.exceptions import BadGateway
        from flask import Response
        self.extract.side_effect = [{'formats':[dict(self.info,url=self.info['url']+str(n))]} for n in range(3)]
        path = self.ticket(150).json['url']
        with patch.object(proxy,'relay',side_effect=[BadGateway(),BadGateway(),Response(b'ok')]) as relay:
            with self.client.get(path, headers={'Range':'bytes=0-'}) as res:
                self.assertEqual(res.data,b'ok')
            self.assertEqual([c.args[0][-1] for c in relay.call_args_list],list('012'))
            self.assertEqual(proxy.lookup(path.split('/')[-1]).client,'mweb')

    def test_adaptive_mp4_real_pipe(self):
        import json
        import subprocess
        import tempfile
        from pathlib import Path
        import static_ffmpeg
        static_ffmpeg.add_paths(weak=True)
        video = dict(self.info, acodec='none', height=1080, url=self.info['url']+'v')
        audio = dict(self.info, vcodec='none', ext='m4a', url=self.info['url']+'a')
        self.extract.return_value = dict(duration=5,formats=[dict(video,height=480,url=video['url']+'low'),video,audio])
        ticket = self.ticket(101)
        self.assertTrue(ticket.json['fragmented'])
        self.assertEqual(self.extract.call_count,3)
        path = ticket.json['url']
        with tempfile.TemporaryDirectory() as folder:
            v, a = (str(Path(folder)/name) for name in ['sample.mp4','sample.m4a'])
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=160x90:rate=15',
                            '-f','lavfi','-i','sine','-t','5','-c:v','libx264','-g','15','-an',v,
                            '-t','5','-vn','-c:a','aac',a],check=True)
            real = subprocess.Popen
            processes = []
            def local(cmd, **kwargs):
                self.assertEqual([cmd[i+1] for i,x in enumerate(cmd) if x=='-i'],[video['url'],audio['url']])
                self.assertEqual(cmd[cmd.index('-c')+1],'copy')
                self.assertEqual(cmd[-1],'pipe:1')
                self.assertIn('frag_keyframe+empty_moov+default_base_moof',cmd)
                self.assertEqual(cmd.count('-ss'),2)
                proc = real(['ffmpeg','-v','error','-ss','2','-i',v,'-ss','2','-i',a]+cmd[cmd.index('-map'):],**kwargs)
                processes.append(proc)
                return proc
            with patch.object(proxy.subprocess,'Popen',local):
                with self.client.get(path+'?start=2') as res:
                    self.assertEqual(res.status_code,200)
                    self.assertEqual(res.mimetype,'video/mp4')
                    body = res.data
                with self.client.get(path+'?start=2',buffered=False) as res:
                    self.assertEqual(next(iter(res.response))[4:8],b'ftyp')
            self.assertTrue(all(proc.poll() is not None and proc.stdout.closed for proc in processes))
            self.assertIn(b'moof',body)
            tracks = json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json','pipe:0'],input=body))
            self.assertEqual(sorted(t['codec_name'] for t in tracks['streams']),['aac','h264'])
