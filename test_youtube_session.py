"""Retired Chrome actions must stop before I/O. Cleanup uses fake profiles only."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import resources as web
import save
import youtube_session as ys

URL = "https://www.youtube.com/watch?v=abcdefghijk"


class SessionTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        self.root=self.base/"dedicated"
        self.enterContext(patch.object(ys,"ROOT",self.root))
        self.enterContext(patch.object(save,"OUTPUT",self.base/"out"))
        self.enterContext(patch("save.execute",side_effect=AssertionError("unexpected command")))
        self.enterContext(patch("resources.receive",side_effect=AssertionError("unexpected request")))
        self.enterContext(patch("resources.opened",side_effect=AssertionError("unexpected request")))

    def request(self,**req):
        buf=io.StringIO()
        with patch("sys.stdin",io.StringIO(json.dumps(req))),contextlib.redirect_stdout(buf):
            save.main()
        return json.loads(buf.getvalue().splitlines()[-1])

    def fake_profile(self):
        self.root.mkdir(mode=0o700)
        (self.root/ys.MARK).touch()
        (self.root/"Default").mkdir()

    def test_retired_actions_never_fall_back_to_public_parse(self):
        for action in ("yt-open","yt-save","yt-session"):
            for link in (URL,"https://example.org/file.mp4",""):
                for flags in ({},{"use_youtube":"yes"}):
                    with self.subTest(action=action,link=link,flags=flags):
                        with self.assertRaisesRegex(web.Problem,"Video Grabber"):
                            self.request(action=action,link=link,**flags)
                        with self.assertRaisesRegex(web.Problem,"Video Grabber"):
                            save.generic(link,dict(action=action,**flags))
        self.assertFalse(self.root.exists())
        self.assertFalse(save.OUTPUT.exists())

    def test_replayed_items_denied_with_or_without_opt_in(self):
        for route in ("yt-session-audio","yt-session-media","yt-session-unknown"):
            for flags in ({},{"use_youtube":"yes"}):
                with self.subTest(route=route,flags=flags),self.assertRaisesRegex(web.Problem,"已停用"):
                    self.request(action="item",link=URL,source=URL,route=route,**flags)
        self.assertFalse(save.OUTPUT.exists())

    def test_stale_flag_cannot_trigger_public_download_or_cleanup(self):
        self.fake_profile()
        for action in ("download","item","yt-clear"):
            with self.subTest(action=action),self.assertRaisesRegex(web.Problem,"已停用"):
                self.request(action=action,link=URL,source=URL,route="media",use_youtube="yes")
        self.assertTrue(self.root.is_dir())
        self.assertFalse(save.OUTPUT.exists())

    def test_cleanup_is_only_remaining_browser_operation(self):
        self.assertFalse(hasattr(ys,"open_window"))
        self.assertFalse(hasattr(ys,"browser_spec"))
        self.assertEqual(self.request(action="yt-clear")["kind"],"ok")
        self.assertFalse(self.root.exists())

    def test_symlink_and_unknown_directories_rejected(self):
        other=self.base/"regular"
        other.mkdir()
        self.root.symlink_to(other)
        with self.assertRaises(web.Problem):ys.clear()
        self.root.unlink()
        self.root.mkdir(mode=0o700)
        with self.assertRaises(web.Problem):ys.clear()
        (self.root/ys.MARK).touch()
        (self.root/"Default").symlink_to(other)
        with self.assertRaises(web.Problem):ys.clear()
        self.assertTrue(other.is_dir())
        self.assertTrue(self.root.is_dir())

    def test_unsafe_marker_and_permissions_rejected(self):
        self.fake_profile()
        marker=self.root/ys.MARK
        other=self.base/"regular"
        other.touch()
        marker.unlink()
        marker.symlink_to(other)
        with self.assertRaises(web.Problem):ys.clear()
        marker.unlink()
        marker.touch()
        self.root.chmod(0o755)
        with self.assertRaises(web.Problem):ys.clear()
        self.assertTrue(other.is_file())
        self.assertTrue(self.root.is_dir())

    def test_clear_requires_closed_instance(self):
        self.fake_profile()
        other=self.base/"regular"
        other.mkdir()
        lock=self.root/"SingletonLock"
        lock.symlink_to("test-process")
        with self.assertRaisesRegex(web.Problem,"退出"):ys.clear()
        lock.unlink()
        result=self.request(action="yt-clear")
        self.assertEqual(result["kind"],"ok")
        self.assertIn("旧版",result["text"])
        self.assertFalse(self.root.exists())
        self.assertTrue(other.exists())

    def test_clear_requires_safe_recursive_deletion(self):
        self.fake_profile()
        with patch.object(ys.shutil.rmtree,"avoids_symlink_attacks",False):
            with self.assertRaisesRegex(web.Problem,"安全"):ys.clear()
        self.assertTrue(self.root.is_dir())
