"""HTTP tests use only a loopback server and a newly created downloads folder."""
import contextlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import httpx
import resources as web
import resume_engine as resume

DATA = bytes(range(256))*100
TAG = '"v1"'
DATE = 'Thu, 12 Dec 2019 01:00:00 GMT'


def whole(data=DATA, tag=TAG, **headers):
    h = {"Content-Length":str(len(data)), "Content-Type":"application/octet-stream"}
    if tag:
        h["ETag"]=tag
    h.update(headers)
    return 200,h,data


def cut(n, tag=TAG, **headers):
    status,h,body=whole(tag=tag, **headers)
    return status,h,body[:n]


def piece(n, end=len(DATA), tag=TAG, **headers):
    _,h,body=whole(DATA[n:end], tag)
    h.update({"Content-Range":f"bytes {n}-{end-1}/{len(DATA)}"})
    h.update(headers)
    return 206,h,body


def chunked(reply, complete=True):
    status,h,body=reply
    h.pop("Content-Length")
    h["Transfer-Encoding"]="chunked"
    return status,h,(f"{len(body):X}\r\n".encode()+body+b"\r\n"+(b"0\r\n\r\n" if complete else b""))


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_GET(self):
        self.server.seen.append((self.path, self.headers))
        if not self.server.replies:
            self.send_error(404)
            return
        code,h,body=self.server.replies.pop(0)
        self.send_response(code)
        for name,value in h.items():
            self.send_header(name,value)
        self.end_headers()
        if body:
            try:
                self.wfile.write(body)
            except (BrokenPipeError,ConnectionResetError):
                pass


class ResumeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
        cls.base=f"http://127.0.0.1:{cls.server.server_port}"
        thread=threading.Thread(target=cls.server.serve_forever,daemon=True)
        thread.start()
        cls.addClassCleanup(cls.server.server_close)
        cls.addClassCleanup(cls.server.shutdown)

    def setUp(self):
        self.folder=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root=self.folder/resume.CACHE
        self.url=self.base+"/a.bin?signature=private-value"
        self.events=[]
        self.server.seen=[]
        self.server.replies=[]
        self.enterContext(patch.dict(os.environ,{"NO_PROXY":"127.0.0.1","no_proxy":"127.0.0.1"}))
        self.clock=Mock()
        self.clock.monotonic.side_effect=iter(range(1000))
        self.enterContext(patch.object(resume,"time",self.clock))

    def get(self,*replies, emit=None, source="", force=False, url=None):
        self.server.replies.extend(replies)
        with tempfile.TemporaryDirectory(prefix=".partial-",dir=self.folder) as t:
            result,final,data=web.receive(url or self.url,source,"",Path(t),emit or self.events.append,force)
            if result=="file":
                self.assertEqual(data[0].parent,Path(t))
                return data[0].read_bytes()
            return result,data

    def interrupt(self,*replies):
        def emit(msg):
            if "正在重试" in msg:
                raise SystemExit(2)
        with self.assertRaises(SystemExit):
            self.get(*replies,emit=emit)

    def ranges(self):
        return [h.get("Range") for _,h in self.server.seen]

    def test_retry_from_range_and_progress(self):
        self.assertEqual(self.get(cut(8192),piece(8192)),DATA)
        self.assertEqual(self.ranges(),[None,"bytes=8192-"])
        self.assertEqual(self.server.seen[1][1]["If-Range"],TAG)
        self.assertTrue(any("继续下载" in e for e in self.events))
        self.assertTrue(any("100%" in e and "/s" in e for e in self.events))
        self.assertFalse(list(self.root.rglob("*.part")))

    def test_cancel_then_paste_same_url_after_stage_cleanup(self):
        def emit(msg):
            if "正在下载" in msg:
                raise SystemExit(2)
        with self.assertRaises(SystemExit):
            self.get(cut(12288),emit=emit)
        partial=next(self.root.rglob("*.part"))
        state=next(self.root.rglob("*.json"))
        self.assertEqual(partial.read_bytes(),DATA[:12288])
        self.assertEqual(partial.stat().st_mode&0o077,0)
        self.assertEqual(state.stat().st_mode&0o077,0)
        self.assertNotIn("private-value",state.read_text())
        self.assertNotIn(self.base,state.read_text())
        self.assertEqual(self.get(piece(12288),url=self.url+"#fragment"),DATA)
        self.assertFalse(partial.exists())
        self.assertFalse(state.exists())

    def test_small_prefix_and_multiple_interruptions(self):
        first=piece(512)
        self.assertEqual(self.get(cut(512),(206,first[1],first[2][:2000]),piece(2512)),DATA)
        self.assertEqual(self.ranges(),[None,"bytes=512-","bytes=2512-"])

    def test_real_sigterm_in_isolated_process(self):
        self.server.replies.append(cut(8192))
        child = """
import signal,sys,tempfile
from pathlib import Path
from unittest.mock import Mock
import save,resources,resume_engine
signal.signal(signal.SIGTERM,save.cancel)
resume_engine.time=Mock()
resume_engine.time.monotonic.side_effect=iter(range(1000))
def progress(text):
    if text.startswith("正在下载"):
        signal.raise_signal(signal.SIGTERM)
with tempfile.TemporaryDirectory(prefix='.partial-',dir=sys.argv[1]) as tmp:
    resources.receive(sys.argv[2],"","",Path(tmp),progress)
"""
        result=subprocess.run([sys.executable,"-B","-c",child,str(self.folder),self.url],
                              cwd=Path(__file__).resolve().parent,timeout=12,capture_output=True)
        self.assertEqual(result.returncode,2,result.stderr)
        self.assertEqual(self.get(piece(8192)),DATA)
        self.assertEqual(self.ranges(),[None,"bytes=8192-"])

    def test_capped_ranges_move_forward_without_retry_penalty(self):
        self.assertEqual(self.get(cut(4096),piece(4096,8000),piece(8000,12000),
                                  piece(12000,16000),piece(16000)),DATA)
        self.assertEqual(self.ranges(),[None,"bytes=4096-","bytes=8000-","bytes=12000-","bytes=16000-"])
        self.clock.sleep.assert_called_once()

    def test_live_transfer_has_exclusive_access(self):
        def emit(text):
            if text.startswith("正在保存"):
                with self.assertRaisesRegex(web.Problem,"正在下载"):
                    self.get()
        self.assertEqual(self.get(whole(),emit=emit),DATA)
        self.assertEqual(len(self.server.seen),1)

    def test_progress_for_unknown_length_and_distinct_query(self):
        self.interrupt(cut(8192))
        self.assertEqual(self.get(chunked(whole()),url=self.url+"-changed"),DATA)
        self.assertTrue(any("/s" in e and "%" not in e for e in self.events))
        self.assertEqual(self.get(piece(8192)),DATA)
        self.assertEqual(self.ranges(),[None,None,"bytes=8192-"])

    def test_new_version_can_resume_its_own_shorter_partial(self):
        self.interrupt(cut(12288))
        self.assertEqual(self.get(cut(4096,'"v2"'),piece(4096,tag='"v2"')),DATA)
        self.assertEqual(self.ranges(),[None,"bytes=12288-","bytes=4096-"])
        self.assertEqual(self.server.seen[-1][1]["If-Range"],'"v2"')

    def test_server_ignores_range_or_changed_object(self):
        self.interrupt(cut(4096))
        new=b"new object"*1200
        self.assertEqual(self.get(whole(new,'"v2"')),new)
        self.assertEqual(self.ranges(),[None,"bytes=4096-"])

    def test_inconsistent_range_metadata_requires_fresh_request(self):
        cases=[piece(4095),piece(4096,tag='"v2"'),piece(4096,tag=None),
               piece(4096,**{"Content-Range":"bytes 4096-25599/99999"}),
               piece(4096,**{"Content-Length":"1"}), (416,{},b"")]
        for reply in cases:
            with self.subTest(headers=reply[1]):
                self.interrupt(cut(4096))
                self.assertEqual(self.get(reply,whole()),DATA)
                self.assertEqual(self.ranges()[-2:],["bytes=4096-",None])

    def test_no_validator_and_weak_tag_restart(self):
        for tag in (None,'W/"v1"','"https://secret.example/path"'):
            with self.subTest(tag=tag):
                self.assertEqual(self.get(cut(8192,tag),whole(tag=tag)),DATA)
                self.assertEqual(self.ranges()[-2:],[None,None])

    def test_last_modified_only_when_strong(self):
        h={"Last-Modified":DATE}
        self.assertEqual(self.get(cut(4096,None,**h),piece(4096,tag=None,**h)),DATA)
        self.assertEqual(self.server.seen[1][1]["If-Range"],DATE)
        self.assertEqual(resume._validator({"last-modified":DATE,"date":DATE}),"")

    def test_chunked_transfer_without_length(self):
        self.assertEqual(self.get(chunked(cut(8192),False),chunked(piece(8192))),DATA)
        self.assertEqual(self.ranges(),[None,"bytes=8192-"])
        self.assertEqual(self.get(chunked(whole(tag=None))),DATA)

    def test_no_false_success_after_retry_limit(self):
        with self.assertRaisesRegex(web.Problem,"已保留"):
            self.get(cut(12288),cut(4096),cut(256))
        self.assertEqual(len(self.server.seen),3)
        self.assertEqual(next(self.root.rglob("*.part")).read_bytes(),DATA[:12288])
        self.assertEqual(self.get(piece(12288)),DATA)
        with self.assertRaisesRegex(web.Problem,"不完整"):
            self.get(*[cut(6000,None)]*3)

    def test_transient_status_retried_but_errors_stop(self):
        self.assertEqual(self.get((503,{},b""),whole()),DATA)
        for status in (401,403,404,429):
            with self.assertRaises(web.Problem):
                self.get((status,{},b""))
        self.assertEqual(len(self.server.seen),6)

    def test_changed_redirect_target_does_not_receive_validator(self):
        redir=(302,{"Location":"/final?private=one"},b"")
        self.interrupt(redir,cut(9000))
        self.assertEqual(self.get(redir,piece(9000)),DATA)
        self.assertEqual(self.ranges(),[None,None,None,"bytes=9000-"])
        self.interrupt(redir,cut(9000))
        self.assertEqual(self.get((302,{"Location":"/different"},b""),whole(b"new")),b"new")
        self.assertEqual(self.ranges()[-2:],[None,None])

    def test_redirect_to_another_local_service_rejected(self):
        with patch("resources._public",return_value=False),self.assertRaisesRegex(web.Problem,"本地服务"):
            self.get((302,{"Location":"http://127.0.0.1:1/x"},b""))
        self.assertEqual(len(self.server.seen),1)

    def test_local_file_was_edited(self):
        self.interrupt(cut(8192))
        next(self.root.rglob("*.part")).write_bytes(b"!"*8192)
        self.assertEqual(self.get(whole()),DATA)
        self.assertEqual(self.ranges(),[None,None])

    def test_unsafe_cache_rejected(self):
        self.root.symlink_to(self.folder)
        with self.assertRaisesRegex(web.Problem,"不安全"):
            self.get(whole())
        self.assertFalse(self.server.seen)

    def test_pages_and_playlists_still_use_first_response(self):
        self.assertEqual(self.get(whole(b"<html>hello</html>")),("page","<html>hello</html>"))
        self.assertEqual(self.get(whole(b"#EXTM3U\n")),("stream",None))
        with self.assertRaisesRegex(web.Problem,"网页"):
            self.get(whole(b"<html>login</html>"),force=True)
        self.assertEqual(len(self.server.seen),3)
        self.assertFalse(self.root.exists())

    def test_unrequested_partial_and_unverifiable_short_body(self):
        with self.assertRaisesRegex(web.Problem,"部分文件"):
            self.get(piece(1234))
        req=httpx.Request("GET",self.url)
        def stream(*args,**kwargs):
            return contextlib.nullcontext(httpx.Response(200,headers={"Content-Length":"12000"},
                                                        content=b"too short", request=req))
        with patch("resources.opened",side_effect=stream),self.assertRaisesRegex(web.Problem,"不完整"):
            self.get()
