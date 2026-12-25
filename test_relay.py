import unittest
from unittest.mock import patch, MagicMock
import io
from yt_dlp.networking import Response
from yt_dlp import YoutubeDL
import app

class RelayTests(unittest.TestCase):
    def setUp(self):
        # Resolve synthetic offline media fixtures without querying public DNS.
        self.enterContext(patch('media_guard.addresses',return_value={'8.8.8.8'}))
        self.client = app.app.test_client()
        self.url = 'https://www.youtube.com/watch?v=abcdefghijk'
        self.media = 'https://rr1.googlevideo.com/videoplayback?s=old'
        self.fmt = dict(url=self.media, protocol='https', ext='mp4', vcodec='avc1', acodec='mp4a',
                        http_headers={'User-Agent':'ClipTest','Referer':'https://www.youtube.com/'})
        self.extract = self.enterContext(patch.object(YoutubeDL,'extract_info',return_value=dict(formats=[self.fmt])))
        self.get = self.enterContext(patch('requests.Session.get'))
        self.open = self.enterContext(patch.object(YoutubeDL,'urlopen'))
        self.path = self.client.post('/api/youtube-preview',json=dict(url=self.url,code=101)).json['url']

    def test_denied(self):
        self.get.return_value.status_code=403
        self.open.return_value=Response(io.BytesIO(b'234'),self.media,
            {'Content-Type':'video/mp4','Content-Range':'bytes 2-4/10'},status=206)
        with self.client.get(self.path,headers={'Range':'bytes=2-4'}) as res:
            self.assertEqual(res.status_code,206)
            self.assertEqual(res.headers['Accept-Ranges'],'bytes')
            self.assertEqual(res.data,b'234')
            req=self.open.call_args.args[0]
            self.assertEqual(req.headers['User-Agent'],'ClipTest')
            self.assertEqual(req.headers['Range'],'bytes=2-4')

    def test_ignored_range(self):
        for value,span,expected in [('0-1','0-1',b'01'),('4-6','4-6',b'456'),('-2','8-9',b'89'),('7-','7-9',b'789')]:
            upstream=self.get.return_value=MagicMock(status_code=200)
            upstream.headers={'Content-Type':'video/mp4','Content-Length':'10'}
            upstream.iter_content.return_value=iter([b'012',b'3456',b'789'])
            with self.client.get(self.path,headers={'Range':'bytes='+value}) as res:
                self.assertEqual(res.status_code,206)
                self.assertEqual(res.headers['Content-Range'],'bytes '+span+'/10')
                self.assertEqual(res.content_length,len(expected))
                self.assertEqual(res.data,expected)
            upstream.close.assert_called_once()

    def test_wrong_offset(self):
        up=self.get.return_value
        up.status_code=206
        up.headers={'Content-Type':'video/mp4','Content-Range':'bytes 0-2/10'}
        with self.client.get(self.path,headers={'Range':'bytes=3-5'}) as res:
            self.assertEqual(res.status_code,502)
            self.assertIn('Medya kaynağı',res.json['error'])
            self.assertEqual(self.get.call_args.kwargs['timeout'],(5,15))

    def test_social_proxy_headers_and_ranges(self):
        for link,host in [('https://kick.com/test/clips/clip_abc','cdn.kick.com'),
                          ('https://www.instagram.com/reel/abcdef/','s.cdninstagram.com'),
                          ('https://www.facebook.com/reel/123456789','s.fbcdn.net'),
                          ('https://www.tiktok.com/@example/video/7151234567891234567','v.tiktokcdn.com'),
                          ('https://www.pinterest.com/pin/123456789/','v.pinimg.com')]:
            with self.subTest(link=link), patch('pin_proxy.requests.get') as fetch:
                address='https://'+host+'/stream.mp4?sig=updated'
                fmt=dict(self.fmt,url=address,http_headers={'User-Agent':'ClipTest','Cookie':'secret'})
                self.extract.return_value={'id':'12345','formats':[fmt]}
                response=self.client.post('/api/preview',json={'url':link,'retry':True})
                self.assertEqual(response.status_code,200)
                path=response.json['url']
                self.assertTrue(path.startswith('/api/pin-media/'))
                up=fetch.return_value
                up.status_code=206
                up.headers={'Content-Type':'application/octet-stream','Content-Range':'bytes 0-1/99'}
                up.iter_content.return_value=iter([b'xx'])
                with self.client.get(path,headers={'Range':'bytes=0-1'}) as res:
                    self.assertEqual(res.data,b'xx')
                    self.assertEqual(res.status_code,206)
                    self.assertEqual(res.content_type,'video/mp4')
                    self.assertEqual(res.headers['Accept-Ranges'],'bytes')
                self.assertEqual(fetch.call_args.args[0],address)
                fields=fetch.call_args.kwargs['headers']
                self.assertEqual(fields['User-Agent'],'ClipTest')
                self.assertNotIn('Cookie',fields)
                self.assertIn('Referer',fields)
