"""Run with python3 验收/fixture.py [--port 18763]. Requires ffmpeg on PATH.

The index has six unique static files and a seventh image added by JavaScript.
Extra direct links: /redirect, /fake.mp4, /fake.pdf, /slow.zip and /empty.
"""
import argparse
import signal
import subprocess
import tempfile
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, urlsplit
from zipfile import ZipFile


INDEX = """<!doctype html>
<html lang="zh-CN"><meta charset="utf-8">
<title>色彩与声音 · 练习素材</title>
<style>
body{max-width:680px;margin:4em auto;padding:0 1em;font:16px/1.6 system-ui;color:#124045}
video,img{width:300px;border-radius:12px;vertical-align:middle}a{color:#07746c}
</style>
<body>
<h1>色彩与声音</h1>
<p>先播放短片，听一听静音测试文件，再对比两张色卡。</p>
<video controls preload="metadata" poster="cover.jpg" title="色彩变化短片">
<source src="./clip.mp4" type="video/mp4"></video>
<audio controls preload="metadata" src="tone.mp3" title="静音测试"></audio>
<p><a href="/clip.mp4" download>短片原文件</a> · <a href="/tone.mp3">静音测试文件</a></p>
<div id="cards"><img src="/cover.jpg" alt="标准彩条色卡"> </div>
<p><a href="guide.pdf">练习指南</a> · <a download="素材清单.csv" href="/download">素材清单</a>
 · <a href="bundle.zip">练习资料包</a></p>
<script>
setTimeout(() => {
    const card = new Image();
    card.alt = "彩色测试图";
    card.src = ["dynamic","png"].join(".");
    document.querySelector("#cards").appendChild(card);
}, 250);
</script></body></html>""".encode()


def guide():
    """One-page PDF, with actual cross-reference offsets."""
    stream = b"BT /F1 18 Tf 25 90 Td (Color and sound) Tj 0 -33 Td /F1 12 Tf (A4 = 440 Hz) Tj ET\n"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 150] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"endstream",
    ]
    data = b"%PDF-1.4\n"
    offsets = []
    for index, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data += b"%d 0 obj\n" % index + obj + b"\nendobj\n"
    start = len(data)
    count = len(offsets) + 1
    data += b"xref\n0 %d\n0000000000 65535 f \n" % count
    data += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    return data + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (count, start)


def samples(root):
    def render(*args):
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", *args],
                       cwd=root, check=True, timeout=20)

    tone = "anullsrc=r=44100:cl=stereo:d=1.5"
    render("testsrc2=size=320x180:rate=12:duration=1.5", "-f", "lavfi", "-i", tone,
           "-c:v", "libx264", "-crf", "28", "-c:a", "aac", "-movflags", "+faststart", "clip.mp4")
    render(tone, "-c:a", "libmp3lame", "tone.mp3")
    render("smptebars=size=320x180", "-frames:v", "1", "cover.jpg")
    render("testsrc=size=320x180", "-frames:v", "1", "dynamic.png")
    csv = "文件,说明\r\nclip.mp4,短片\r\ntone.mp3,静音测试\r\n".encode("utf-8-sig")
    pdf = guide()
    with ZipFile(root / "bundle.zip", "w") as archive:
        archive.writestr("练习指南.pdf", pdf)
        archive.writestr("素材清单.csv", csv)
    with ZipFile(root / "slow.zip", "w") as archive:
        archive.writestr("data.bin", bytes(2 * 1024 * 1024))
    html = "text/html; charset=utf-8"
    error = '<!doctype html><meta charset="utf-8"><h1>文件已过期</h1>'.encode()
    return {
        "/": (html, INDEX),
        "/clip.mp4": ("video/mp4", (root / "clip.mp4").read_bytes()),
        "/tone.mp3": ("audio/mpeg", (root / "tone.mp3").read_bytes()),
        "/cover.jpg": ("image/jpeg", (root / "cover.jpg").read_bytes()),
        "/dynamic.png": ("image/png", (root / "dynamic.png").read_bytes()),
        "/guide.pdf": ("application/pdf", pdf),
        "/download": ("text/csv; charset=utf-8", csv),
        "/bundle.zip": ("application/zip", (root / "bundle.zip").read_bytes()),
        "/slow.zip": ("application/zip", (root / "slow.zip").read_bytes()),
        "/fake.mp4": (html, error),
        "/fake.pdf": ("application/pdf", error),
        "/empty": (html, '<!doctype html><meta charset="utf-8"><p>暂无资料</p>'.encode()),
    }


class Handler(BaseHTTPRequestHandler):
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/download")
            self.end_headers()
            return
        if path not in self.server.files:
            self.send_error(404)
            return
        mime, data = self.server.files[path]
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if path == "/download":
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote("素材清单.csv"))
        self.end_headers()
        if self.command == "HEAD":
            return
        try:
            if path == "/slow.zip":
                for i in range(0, len(data), 8192):
                    self.wfile.write(data[i:i + 8192])
                    time.sleep(0.125)
            else:
                self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass  # The client may be sniffing the file or cancelling a transfer.


def main():
    parser = argparse.ArgumentParser(description="本机多文件下载测试页")
    parser.add_argument("--port", type=int, default=18763)
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        with tempfile.TemporaryDirectory(prefix="download-fixture-") as tmp:
            server.files = samples(Path(tmp))
        print(f"http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
