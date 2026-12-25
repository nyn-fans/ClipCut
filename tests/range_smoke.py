"""Offline end-to-end range test. Supply a short MP4 with H.264 video and AAC audio."""
import json
import logging
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import static_ffmpeg
from yt_dlp import YoutubeDL
from yt_dlp.downloader import external

import app
import engine


def test_ranges(sample):
    static_ffmpeg.add_paths(weak=True)
    url = 'https://www.youtube.com/watch?v=3DcoC8p9az8'
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        jobs = root / 'jobs'

        def copy(*args):
            subprocess.run(['ffmpeg','-nostdin','-loglevel','error',*args],cwd=root,check=True)

        # Loop the two tracks separately because browser recordings can differ in length.
        copy('-i',sample,'-map','0:v','-c','copy','v.mp4','-map','0:a','-c','copy','a.m4a')
        copy('-stream_loop','-1','-i','v.mp4','-stream_loop','-1','-i','a.m4a',
             '-map','0:v','-map','1:a','-t','150','-c','copy','source.mp4')
        copy('-i','source.mp4','-map','0:v','-map','0:a','-c','copy','-hls_playlist_type','vod','av.m3u8',
             '-map','0:v','-c','copy','video.mp4','-map','0:a','-c','copy','-hls_playlist_type','vod','audio.m3u8')

        real_run = subprocess.run
        def local_probe(cmd, **kwargs):
            assert cmd[0] == 'ffprobe' and kwargs['timeout'] == 5
            assert '-user_agent' in cmd and 'Referer:' in cmd[cmd.index('-headers')+1]
            args = list(cmd)
            for option in ('-protocol_whitelist', '-rw_timeout', '-user_agent', '-headers'):
                i = args.index(option)
                del args[i:i+2]
            args[-1] = str(root / args[-1].rsplit('/',1)[1])
            return real_run(args, **kwargs)

        with patch.object(subprocess, 'run', local_probe):
            for name in ('source.mp4', 'av.m3u8'):
                info = {'duration':None, 'formats':[{'url':'https://example.invalid/'+name}]}
                metadata = engine.describe(info, 'https://kick.com/test/clips/clip_abc')
                assert abs(metadata['duration']-150) < 0.5, metadata
                assert metadata['heights'][0] > 0, metadata
                print('ffprobe',name,metadata['duration'],metadata['heights'])

        def local_inputs(cmd):
            # Replace HTTP inputs only at the test subprocess boundary. Production rejects file URLs.
            if case=='seek':
                assert '-ss' in cmd and '-t' in cmd and '-c:v' in cmd
                assert cmd[cmd.index('-c:v')+1]=='libx264'
            else:
                assert cmd[cmd.index('-c')+1] == 'copy'
            args = cmd[:1]
            i = 1
            while i < len(cmd):
                if cmd[i] in ('-protocol_whitelist','-user_agent','-headers','-reconnect','-reconnect_streamed',
                              '-reconnect_delay_max','-rw_timeout','-http_proxy'):
                    i += 2
                elif cmd[i] == '-i':
                    args.extend(['-i',str(root / cmd[i+1].rsplit('/',1)[1])])
                    i += 2
                else:
                    args.append(cmd[i])
                    i += 1
            return args

        direct_run = engine.run_copy
        ffmpeg_process = external.Popen

        def run(cmd):
            if case == 'seek':
                if '-ss' in cmd:
                    raise engine.SeekFailure('forced seek error', 502)
                assert '+faststart' in cmd
            if case == 'fallback':
                raise engine.RangeFailure('forced range fallback')
            direct_run(local_inputs(cmd))

        def download(cmd, **kwargs):
            return ffmpeg_process(local_inputs(cmd), **kwargs)

        def extract(ydl, target, download=True, **kwargs):
            assert target == url
            info = {'id':'3DcoC8p9az8','title':'Fixture','duration':150 if platform=='YouTube' else None,
                    'webpage_url':url,'extractor':platform.lower(),'extractor_key':platform}
            fmt = {'url':'https://example.invalid/av.m3u8','height':180,'ext':'mp4',
                   'protocol':'m3u8_native','vcodec':'avc1','acodec':'mp4a','format_id':'18'}
            if download:
                assert case in ('fallback','seek')
                return ydl.process_ie_result(dict(info,formats=[fmt]),download=True)
            if case == 'mixed':
                return dict(info,requested_formats=[
                    {'url':'https://example.invalid/video.mp4','protocol':'https'},
                    {'url':'https://example.invalid/audio.m3u8','protocol':'m3u8_native'}])
            return dict(info,**fmt)

        for case, link in [('seek',url),('hls',url),('mixed',url),('fallback',url),
                           ('hls','https://kick.com/test/videos/12345678-abcd-1234-abcd-123456789abc'),
                           ('fallback','https://kick.com/test/clips/clip_abc'),
                           ('fallback','https://www.instagram.com/reel/abcdef/'),
                           ('fallback','https://vt.tiktok.com/example/'),
                           ('seek','https://x.com/i/status/123456789'),
                           ('hls','https://www.twitch.tv/videos/123456789'),
                           ('mixed','https://www.facebook.com/watch/?v=123456789'),
                           ('fallback','https://www.facebook.com/reel/123456789'),
                           ('seek','https://kick.com/test/clips/clip_abc'),
                           ('seek','https://www.pinterest.com/pin/123456789/'),
                           ('hls','https://tr.pinterest.com/pin/123456789/'),
                           ('fallback','https://www.pinterest.com/pin/123456789/')]:
            url, platform = engine.source_url(link)
            with patch.object(app,'runtime',jobs), patch.object(engine.metadata,'resolve',return_value={'duration':150,'heights':[180]}), \
                    patch.object(YoutubeDL,'extract_info',extract), patch.object(engine,'run_copy',run), \
                    patch.object(external,'Popen',download):
                response = app.app.test_client().post('/api/range',json={'url':url,'height':180,'start':70,'end':130})
                with response:
                    assert response.status_code == 200, response.json
                    assert response.headers.get('X-ClipCut-Start') is None
                    result = root / (case+'.mp4')
                    result.write_bytes(response.data)
                assert not list(jobs.iterdir())
            streams = json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries',
                'stream=codec_name,start_time,duration','-of','json',result]))['streams']
            assert sorted(t['codec_name'] for t in streams) == ['aac','h264'], streams
            assert all(abs(float(t['duration'])-60)<0.25 and abs(float(t['start_time']))<0.25 for t in streams), streams
            print(platform,case,streams)


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)
    with patch('media_guard.addresses',return_value={'8.8.8.8'}), patch.object(app.accounts,'authorize_media'):
        test_ranges(Path(sys.argv[1]).resolve())
