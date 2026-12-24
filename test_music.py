"""Offline checks for the music-page path and mixed pages with artwork."""
import contextlib
import io
import json
import unittest
from unittest.mock import patch

import rendered
import save

PAGE = 'https://5sing.kugou.com/bz/3510042.html'
ART = ''.join(f'<img src="art{i}.jpg">' for i in range(9))
ALLOW = '<li><em>下载设置：</em>允许下载</li>'
SONG = dict(kind='audio',url='https://example.org/a.mp3',name='伴奏.mp3',label='曲目',size=150)
def listing(link, html, track=None):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf),patch('resources.inspect_headers'):
        save.scan(link, html, track)
    return json.loads(buf.getvalue().splitlines()[-1])

class MusicTests(unittest.TestCase):
    def test_song_first(self):
        out=listing(PAGE,ART+ALLOW,SONG)
        self.assertEqual(len(out['items']),10)
        self.assertEqual(out['items'][0]['name'],'伴奏.mp3')
        self.assertIn("首位",out['text'])

    def test_explicit_permission(self):
        with patch('save.extra_media') as other:
            for setting in ('不允许下载','禁止下载','仅限试听',''):
                out=listing(PAGE,ART+ALLOW.replace('允许下载',setting),SONG)
                self.assertEqual([row['kind'] for row in out['items']],['image']*9)
                self.assertIn('未标明允许下载',out['text'])
            other.assert_not_called()

    def test_absent_player(self):
        event=listing(PAGE,ART+ALLOW)
        self.assertIn('未加载成功',event['text'])

    def test_song_origins(self):
        self.assertEqual(rendered.song_id(PAGE+'?from=share'),'3510042')
        self.assertEqual(rendered.song_id(PAGE.replace('bz','yc')),'3510042')
        for url in [PAGE.replace('.com/','.com.example.org/'),PAGE.replace('/bz/','/user/'),PAGE+'/track']:
            self.assertFalse(rendered.song_id(url))

    def test_music_with_images_still_tries_audio(self):
        with patch('rendered.discover',return_value=[]),patch('save.extra_media',return_value=SONG) as attempt:
            event=listing('https://example.org/','<title>原创音乐</title>'+ART)
            attempt.assert_called_once()
            self.assertEqual(event['items'][0]['kind'],'audio')
    def test_mp3_without_video_metadata(self):
        with patch('save.execute',return_value=(0,'{"title":"Song","ext":"mp3","acodec":"mp3"}','')):
            self.assertEqual(save.extra_media('https://example.org/')['kind'],'audio')

if __name__=='__main__':
    unittest.main()
