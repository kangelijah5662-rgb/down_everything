"""Exercise the app's share decisions with mocked platform responses and local output only."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import public_shares as shares
import save

DY = "https://www.douyin.com/note/1234567890123456789"
KS = "https://v.kuaishou.com/Example"
WX = "https://weixin.qq.com/sph/Example"
MINI = "pages/video/index?videoUrl=https%3A%2F%2Fmedia.example%2Fv.mp4"
IMAGE = dict(kind="image", url="https://img.douyinpic.com/one.webp", name="one.webp",
             route="file", label="作品图片", size=0)
VIDEO = dict(kind="video", url="https://video.example/one.mp4", route="file", name="one.mp4",
             label="单条视频", size=0)


class ShareDispatch(unittest.TestCase):
    def setUp(self):
        out = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(save, "OUTPUT", Path(out)))
        self.enterContext(patch.object(save.signal, "signal"))

    def events(self, link, action="download", **kwargs):
        result = io.StringIO()
        data = json.dumps(dict(link=link, action=action, **kwargs))
        with redirect_stdout(result), patch.object(sys, "stdin", io.StringIO(data)):
            save.main()
        return [json.loads(s) for s in result.getvalue().splitlines()]

    def test_pasted_small_album(self):
        with patch.object(shares.douyin_public, "rows", return_value=[IMAGE]):
            event = self.events(DY)[-1]
        self.assertEqual((event["kind"], event["source"]), ("album", DY))
        self.assertEqual(event["items"], [dict(IMAGE, route="album-image")])

    def test_picker_and_batch_do_not_start_albums(self):
        with patch.object(shares.douyin_public, "rows", return_value=[IMAGE]):
            self.assertEqual(self.events(DY, choice="pick")[-1]["kind"], "items")
            self.assertEqual(self.events(DY, "batch")[-1]["kind"], "items")
            with self.assertRaises(save.Problem):
                self.events(DY, "single-video")

    def test_large_set_goes_to_picker(self):
        rows = [dict(IMAGE, url=f"https://img.douyinpic.com/{i}.webp") for i in range(41)]
        with patch.object(shares.douyin_public, "rows", return_value=rows):
            self.assertEqual(self.events(DY)[-1]["kind"], "items")

    def test_video_picker_refetches_the_share_on_selection(self):
        with patch.object(shares.ks_public, "rows", return_value=[VIDEO]), patch.object(shares, "video") as get:
            row = self.events(KS, choice="pick")[-1]["items"][0]
            self.assertEqual((row["url"], row["route"]), (KS, "single-share"))
            get.assert_not_called()
            get.side_effect = save.Problem("已到下载步骤")
            with self.assertRaisesRegex(save.Problem, "已到下载步骤"):
                self.events(KS, "item", route=row["route"], source=KS)
            get.assert_called_once()

    def test_unverified_file_cannot_be_published(self):
        def fake_file(provider, link, items, stage, emit):
            result = stage / "file.mp4"
            result.write_bytes(b"this is not a video")
            return result
        with patch.object(shares.ks_public, "rows", return_value=[VIDEO]), \
             patch.object(shares, "video", fake_file), patch.object(save, "publish_file") as publish:
            with self.assertRaises(save.Problem):
                self.events(KS)
            publish.assert_not_called()
            self.assertEqual(list(save.OUTPUT.iterdir()), [])

    def test_wechat_trusted_action_only(self):
        with patch.object(save, "wechat") as get:
            with self.assertRaises(save.Problem):
                self.events(WX)
            get.assert_not_called()
            self.events(WX + "?from=sample", "wechat")
            get.assert_called_once_with(WX, "Example", False)

    def test_opaque_mini_card_has_no_fetch(self):
        with patch.object(shares.mini_public, "download") as get:
            with self.assertRaisesRegex(save.Problem, "小程序口令"):
                self.events("#小程序://示例/Example", "mini-share")
            get.assert_not_called()

    def test_mini_path_pick_masks_raw_path(self):
        with patch.object(shares.mini_public, "rows", return_value=[dict(VIDEO, route="mini-file")]):
            event = self.events(MINI, "mini-share", choice="pick")[-1]
            self.assertEqual(event["source"], "https://mp.weixin.qq.com/")
            self.assertEqual(event["items"][0]["route"], "mini-file")

if __name__ == "__main__":
    unittest.main()
