"""Offline regression checks for public media and honest partial results."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock,patch

import httpx
import media_engine as media
import resources as web
import save

YT="https://www.youtube.com/watch?v=abcdefghijk"
def listing():
    output=io.StringIO()
    with contextlib.redirect_stdout(output):
        save.youtube_page(YT)
    return json.loads(output.getvalue().splitlines()[-1])

def jpg(*args):
    return contextlib.nullcontext(httpx.Response(200,headers={"Content-Type":"image/jpeg","Content-Length":"2401"}))

class MediaTests(unittest.TestCase):
    def test_anonymous_probe_and_download_never_use_browser(self):
        with tempfile.TemporaryDirectory() as t:
            folder=Path(t)
            for audio in (False,True):
                with self.subTest(audio=audio):
                    path=folder/("Test.m4a" if audio else "Test.mp4")
                    path.write_bytes(b"fake media")
                    execute=Mock(side_effect=[(0,json.dumps({"title":"Test","ext":"mp4"}),""),(0,str(path),"")])
                    media.probe(YT,execute)
                    self.assertEqual(media.fetch(YT,folder,execute,audio=audio),path)
                    self.assertEqual(execute.call_count,2)
                    for call in execute.call_args_list:
                        cmd=call.args[0]
                        self.assertEqual(cmd[-2:],["--",YT])
                        self.assertIn("--ignore-config",cmd)
                        self.assertIn("--no-plugin-dirs",cmd)
                        self.assertFalse(any("cookie" in str(x) or "chrome:" in str(x) for x in cmd))
                    self.assertEqual("--audio-format" in cmd,audio)

    def test_restricted_metadata_is_not_a_public_choice(self):
        for access in ("private","premium_only","subscriber_only","needs_auth"):
            payload=json.dumps({"title":"Test","availability":access})
            with self.subTest(access=access),self.assertRaisesRegex(web.Problem,"Video Grabber"):
                media.probe(YT,Mock(return_value=(0,payload,"")))

    def test_login_hint_only_for_youtube(self):
        for site in ("https://example.com/video", "https://youtube.com.evil.test/watch?v=abcdefghijk"):
            self.assertNotIn("Video Grabber",media.reason(site,"login required"))
        self.assertIn("Video Grabber",media.reason(YT,"HTTP Error 401"))
        self.assertNotIn("Video Grabber",media.reason(YT,"DRM protected"))

    def test_public_lookup_normalizes_short_link(self):
        with patch("save.execute",return_value=(0,'{"title":"Test","ext":"mp4"}',"")) as spy, \
             patch("resources.opened",jpg),contextlib.redirect_stdout(io.StringIO()) as output:
            save.youtube_page("https://youtu.be/abcdefghijk?si=share&list=discard")
        self.assertEqual(spy.call_args.args[0][-1],YT)
        result=json.loads(output.getvalue().splitlines()[-1])
        self.assertEqual(result["source"],YT)
        self.assertEqual([r.get("route") for r in result["items"]],["media","audio",None])
        self.assertNotIn("share",json.dumps(result))

    def test_youtube(self):
        for link in (YT+"&list=abc","https://youtu.be/abcdefghijk?t=5","https://youtube.com/shorts/abcdefghijk",
                     "https://www.youtube-nocookie.com/embed/abcdefghijk","https://music.youtube.com/watch?v=abcdefghijk"):
            self.assertEqual(media.video_id(link),"abcdefghijk")
        for link in ("https://youtube.com.evil.test/watch?v=abcdefghijk","https://youtube.com/@test",
                     "https://youtube.com/playlist?list=abc",YT+'x',"https://youtu.be/../abcdefghijk"):
            self.assertFalse(media.video_id(link))

    def test_verification_never_claims_video(self):
        with patch("save.execute",return_value=(1,"","Sign in to confirm you're not a bot")),patch("resources.opened",jpg):
            result=listing()
        self.assertIn("验证",result["notice"])
        self.assertIn("Video Grabber",result["notice"])
        self.assertIn("封面",result["text"])
        self.assertEqual([i["kind"] for i in result["items"]],["image"])
    def test_youtube_success_separate_choices(self):
        fake={"title":"Test","ext":"mp4","width":640,"height":360,"acodec":"aac","vcodec":"h264"}
        with patch("save.execute",return_value=(0,json.dumps(fake),"")) as spy,patch("resources.opened",jpg):
            result=listing()
            args=spy.call_args.args[0]
            self.assertIn("--ignore-config",args)
            self.assertIn("--no-remote-components",args)
            self.assertFalse(any("cookie" in str(x) for x in args))
        rows=result["items"]
        self.assertEqual([r["kind"] for r in rows],["video","audio","image"])
        self.assertEqual(len({(r.get("route","file"),r["url"]) for r in rows}),3)
        self.assertEqual(result["notice"],"")
    def test_audio_only_no_fake_video(self):
        f={"title":"A","ext":"m4a","vcodec":"none","acodec":"aac"}
        probe=media.probe(YT,lambda *a,**k:(0,json.dumps(f),""))
        self.assertEqual([i["kind"] for i in media.choices(probe)],["audio"])
    def test_partial_result_without_cover(self):
        with patch("save.execute",return_value=(1,"","private video")),patch("resources.opened",side_effect=web.Problem("404")):
            with self.assertRaisesRegex(web.Problem,"私密"):
                listing()
    def test_ogg_mistagged(self):
        response=httpx.Response(200,content=b'OggS'+bytes(31)+b'vorbis',headers={'Content-Type':'video/ogg'},request=httpx.Request('GET','https://example.org/test.ogg'))
        with tempfile.TemporaryDirectory() as t,patch("resources.opened",return_value=contextlib.nullcontext(response)):
            category,_,(p,kind)=web.receive(str(response.url),"","",Path(t),lambda *_:None)
            self.assertEqual((category,p.name,kind),("file","test.ogg","audio"))
    def test_feed_path_instead_of_xml_download(self):
        url="https://example.org/feed"
        response=httpx.Response(200,content=b'<rss><channel><item><title>Episode 1</title><enclosure url="a.mp3" type="audio/mpeg"/></item></channel></rss>',headers={'Content-Type':'application/rss+xml'},request=httpx.Request('GET',url))
        with tempfile.TemporaryDirectory() as t,patch("resources.opened",return_value=contextlib.nullcontext(response)):
            category,_,rows=web.receive(url,"","",Path(t),lambda *_:None)
            self.assertEqual((category,rows[0]["name"]),("feed","Episode 1.mp3"))
            self.assertEqual(list(Path(t).iterdir()),[])
    def test_plain_input_does_not_use_wechat_auth(self):
        with patch("save.OUTPUT"),patch("save.wechat") as w,patch("sys.stdin",io.StringIO('{"link":"https://weixin.qq.com/sph/xyz"}')):
            with self.assertRaisesRegex(web.Problem,"免登录识别"):
                save.main()
            w.assert_not_called()
