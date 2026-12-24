from pathlib import Path
import hashlib
import tempfile
from unittest import TestCase
from unittest.mock import patch
import save


class VerifyTest(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.payload = (b"file contents\n" * 100_000)
        self.sha = hashlib.sha256(self.payload).hexdigest()
        self.msg = dict(action="item", link="https://github.com/owner/repo/releases/download/v1/sample.bin",
                        source="https://github.com/owner/repo", suggested="sample.bin", route="file",sha256=self.sha)

    def simulate(self, received, msg):
        def receive(link, source, name, stage, *args):
            path = stage/name
            path.write_bytes(received)
            return "file", link, (path,"other")
        with patch.object(save,"OUTPUT",self.root), patch.object(save.web,"receive",side_effect=receive), patch.object(save,"emit") as emit:
            save.generic(msg["link"],msg)
            return emit.call_args.args[0]

    def test_matching_release_file(self):
        self.assertIn("校验通过",self.simulate(self.payload,self.msg))
        self.assertEqual((self.root/"sample.bin").read_bytes(),self.payload)

    def test_bad_release_does_not_replace_existing(self):
        previous = self.root/"sample.bin"
        previous.write_bytes(b"original")
        with self.assertRaisesRegex(save.Problem,"不匹配"):
            self.simulate(self.payload[:-1]+b"x",self.msg)
        self.assertEqual(list(self.root.iterdir()),[previous])
        self.assertEqual(previous.read_bytes(),b"original")

    def test_missing_digest_no_claim(self):
        msg = self.msg.copy()
        del msg["sha256"]
        self.assertNotIn("校验通过",self.simulate(self.payload,msg))

    def test_malformed_digest_rejected(self):
        with self.assertRaises(save.Problem):
            self.simulate(self.payload,dict(self.msg,sha256="oops"))
        self.assertEqual(list(self.root.iterdir()),[])
