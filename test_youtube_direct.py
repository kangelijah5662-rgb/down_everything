"""Offline checks for one-video requests, media validation and local reuse."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import resources as web
import save


ID = "abcdefghijk"
URL = "https://www.youtube.com/watch?v=" + ID
VIDEO = {"codec_type": "video", "width": 640, "height": 360,
         "disposition": {"attached_pic": 0}}
AUDIO = {"codec_type": "audio"}
COVER = dict(VIDEO, disposition={"attached_pic": 1})


def probe_result(streams, duration="215.314"):
    return 0, json.dumps({"streams": streams, "format": {"duration": duration}}), ""


class DirectYouTubeTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(save, "OUTPUT", self.folder))
        self.execute = self.enterContext(patch.object(save, "execute"))
        self.enterContext(patch("resources.receive", side_effect=AssertionError("unexpected URL")))
        self.enterContext(patch("resources.opened", side_effect=AssertionError("unexpected request")))

    def test_only_the_same_canonical_video_may_reach_io(self):
        bad = ("https://example.org/watch?v=" + ID,
               "https://www.youtube.com.evil.test/watch?v=" + ID,
               "http://www.youtube.com/watch?v=" + ID,
               "https://youtu.be/" + ID, URL + "&si=share", URL + "&list=PL123",
               "https://www.youtube.com/playlist?list=PL123",
               URL + "&v=" + ID, URL + "#fragment", URL[:-1], URL + "x")
        cases = [(link, link, {}) for link in bad]
        cases.extend([(URL, URL[:-1] + "Z", {}), (URL, URL + "&si=share", {}),
                      (URL + "&si=share", URL, {}), (URL, URL, {"route": "media"}),
                      (URL, URL, {"source": URL})])
        with patch.object(save, "existing_youtube") as lookup, \
                patch("save.tempfile.TemporaryDirectory") as stage, \
                patch("save.media_engine.fetch") as fetch:
            for link, original, extra in cases:
                msg = dict(action="youtube-download", link=original, **extra)
                with self.subTest(link=link, msg=msg), self.assertRaises(web.Problem):
                    save.generic(link, msg)
            lookup.assert_not_called()
            stage.assert_not_called()
            fetch.assert_not_called()
            self.execute.assert_not_called()

    def test_real_audio_and_video_may_have_an_additional_cover(self):
        path = self.folder / "video.mp4"
        path.write_bytes(b"sample" * 512)
        self.execute.return_value = probe_result([COVER, AUDIO, VIDEO])
        save.youtube_streams(path)
        self.execute.assert_called_once()
        self.assertIn(str(path), [str(arg) for arg in self.execute.call_args.args[0]])

    def test_incomplete_media_and_failed_probes_are_rejected(self):
        path = self.folder / "video.mp4"
        path.write_bytes(b"sample" * 512)
        invalid = [probe_result([]), probe_result([VIDEO]), probe_result([AUDIO]),
                   probe_result([AUDIO, COVER]), probe_result([VIDEO, AUDIO], "0"),
                   probe_result([VIDEO, AUDIO], "-1"), probe_result([VIDEO, AUDIO], "N/A"),
                   (0, json.dumps({"streams": [VIDEO, AUDIO]}), ""),
                   (0, "not JSON", ""), (1, probe_result([VIDEO, AUDIO])[1], "probe failed")]
        for result in invalid:
            self.execute.return_value = result
            with self.subTest(result=result), self.assertRaises(web.Problem):
                save.youtube_streams(path)

    def test_existing_video_must_have_the_exact_id_and_pass_validation(self):
        for name in (f"foo [{ID}].mp4", f"foo [{ID}] (2).webm"):
            with self.subTest(name=name):
                path = self.folder / name
                path.write_bytes(b"sample" * 512)
                self.execute.return_value = probe_result([VIDEO, AUDIO])
                with patch.object(save, "youtube_streams", wraps=save.youtube_streams) as verify:
                    self.assertEqual(save.existing_youtube(ID), path)
                    verify.assert_called_once_with(path)
                path.unlink()

    def test_newest_valid_copy_wins_independent_of_listing_order(self):
        old = self.folder / f"older [{ID}].mp4"
        recent = self.folder / f"newer [{ID}] (2).mp4"
        for stamp, path in enumerate([old, recent], 1):
            path.write_bytes(b"sample" * 512)
            os.utime(path, (stamp, stamp))
        for order in ([old, recent], [recent, old]):
            with patch.object(Path, "iterdir", return_value=iter(order)):
                self.execute.return_value = probe_result([VIDEO, AUDIO])
                self.assertEqual(save.existing_youtube(ID), recent)
        self.execute.side_effect = [probe_result([AUDIO, COVER]), probe_result([VIDEO, AUDIO])]
        self.assertEqual(save.existing_youtube(ID), old)

    def test_incomplete_unrelated_or_linked_files_are_never_reused(self):
        for suffix in (".mp4.part", ".f99.mp4", ".mp3", ".m4a", ".opus"):
            (self.folder / f"foo [{ID}]{suffix}").write_bytes(b"sample" * 512)
        other = self.folder / "foo [abcdefghijZ].mp4"
        other.write_bytes(b"sample" * 512)
        (self.folder / f"empty [{ID}].mp4").touch()
        (self.folder / f"link [{ID}].mp4").symlink_to(other)
        with patch.object(save, "youtube_streams") as verify:
            self.assertIsNone(save.existing_youtube(ID))
            verify.assert_not_called()

    def test_only_audio_inside_mp4_does_not_block_a_video_download(self):
        (self.folder / f"audio [{ID}].mp4").write_bytes(b"sample" * 512)
        self.execute.return_value = probe_result([AUDIO, COVER])
        self.assertIsNone(save.existing_youtube(ID))
        self.execute.assert_called_once()
