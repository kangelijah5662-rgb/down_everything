"""Start fixture.py separately, then run check_download.py [source-dir|app|Resources]."""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from http.client import HTTPConnection
from pathlib import Path


PYTHON = Path.home() / ".local/share/down-everything/5.2/bin/python"
BACKEND = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import save
save.OUTPUT = Path(sys.argv[2])
try:
    save.main()
except save.Problem as e:
    save.emit(str(e), "error")
"""
TYPES = {
    "clip.mp4": "video", "tone.mp3": "audio",
    "cover.jpg": "image", "dynamic.png": "image",
    "guide.pdf": "document", "download": "document", "bundle.zip": "other",
}


def fetch(port, path):
    conn = HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request("GET", "/" + path)
        resp = conn.getresponse()
        assert resp.status == 200, (path, resp.status)
        return resp.read()
    finally:
        conn.close()


def cancel_slow(command, env, root, url):
    before = set(root.iterdir())
    with subprocess.Popen(command, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True) as process:
        try:
            process.stdin.write(json.dumps({"link": url, "action": "download"}))
            process.stdin.close()
            deadline = time.monotonic() + 8
            while not any(p.stat().st_size for p in root.glob(".partial-*/*") if p.is_file()):
                if process.poll() is not None or time.monotonic() > deadline:
                    raise AssertionError("慢速下载未写入临时文件")
                time.sleep(0.05)
            process.terminate()
            assert process.wait(timeout=5) == 2, process.returncode
            assert not any(json.loads(s)["kind"] == "ok" for s in process.stdout)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
    assert before == set(root.iterdir()), "取消后留下了临时文件或部分下载"
    print("慢速文件开始写入后取消，未留下文件")


def check(src, port, root):
    base = f"http://127.0.0.1:{port}/"
    command = [str(PYTHON), "-I", "-B", "-u", "-c", BACKEND, str(src), str(root)]
    env = dict(os.environ, NO_PROXY="*", no_proxy="*")
    expected = {base + path: kind for path, kind in TYPES.items()}
    files = {url: fetch(port, url[len(base):]) for url in expected}

    def run(path, action="download", result="ok", **params):
        before = set(root.iterdir())
        data = json.dumps(dict(link=base + path, action=action, **params))
        proc = subprocess.run(command, input=data, env=env, text=True,
                              capture_output=True, timeout=45)
        assert proc.returncode == 0, proc.stderr
        events = [json.loads(s) for s in proc.stdout.splitlines()]
        assert events and events[-1]["kind"] == result, (path, action, proc.stdout[:500])
        event = events[-1]
        if result == "ok":
            dest = Path(event["file"])
            assert dest.parent == root and dest.is_file() and not dest.is_symlink()
            assert dest not in before
            if sys.platform == "darwin":
                mark = subprocess.check_output(
                    ["/usr/bin/xattr", "-p", "com.apple.quarantine", str(dest)])
                assert mark.strip(), f"{dest.name} 缺少系统下载标记"
            before.add(dest)
        else:
            assert all(not e.get("file") and e["kind"] != "ok" for e in events)
        assert before == set(root.iterdir()), (path, list(root.iterdir()))
        return event

    page = run("", result="items")
    assert page["source"] == base, page["source"]
    rows = page["items"]
    actual = {row["url"]: row["kind"] for row in rows}
    assert actual == expected and len(rows) == len(expected), (actual, len(rows))
    print("网页去重后 7 项，含动态图片，分类全部正确")
    for row in rows:
        url = row["url"]
        event = run(url[len(base):], "item", source=base,
                    suggested=row["name"], route=row.get("route", ""))
        path = Path(event["file"])
        assert files[url] == path.read_bytes(), url
        assert not row.get("size") or row["size"] == len(files[url]), url
        if url == base + "download":
            assert path.name == "素材清单.csv", path
        print(f"  {path.name}  {path.stat().st_size} 字节，与源文件一致")

    existing = root / "素材清单.csv"
    existing.write_bytes(b"keep me")
    copy = Path(run("redirect")["file"])
    assert copy.name == "素材清单 (2).csv" and copy.read_bytes() == files[base + "download"]
    assert existing.read_bytes() == b"keep me"
    print("自动识别重定向、无后缀直链、中文文件名和同名保护均通过")
    for path in ("clip.mp4", "tone.mp3", "guide.pdf", "cover.jpg", "bundle.zip"):
        direct = Path(run(path)["file"])
        assert direct.read_bytes() == files[base + path], path
    print("视频、音频、文档、图片、压缩包直链均自动保存并通过字节比对")

    for path in ("fake.mp4", "fake.pdf", "missing.zip"):
        error = run(path, "direct", "error")
        assert ("404" if path == "missing.zip" else "网页") in error["text"], error
    run("fake.pdf", "item", "error", source=base, suggested="guide.pdf")
    print("拦截伪装网页和 404 响应，未写出无效文件")
    cancel_slow(command, env, root, base + "slow.zip")
    if src.name == "Resources" and (src.parent / "Helpers/res-downloader.app").is_dir():
        res = Path(run("clip.mp4", "res")["file"])
        assert res.read_bytes() == files[base + "clip.mp4"]
        print("内置 res-downloader 视频直链下载通过字节比对")
    else:
        print("未打包时跳过可选的 res-downloader")


def main():
    parser = argparse.ArgumentParser(description="验证本机测试页的下载结果")
    parser.add_argument("source", nargs="?", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--port", type=int, default=18763)
    args = parser.parse_args()
    src = args.source.expanduser().resolve()
    if src.suffix == ".app":
        src /= "Contents/Resources"
    if not (src / "save.py").is_file():
        parser.error(f"未找到 {src / 'save.py'}")
    if not __debug__:
        parser.error("请关闭 Python 优化模式，以启用断言")
    with tempfile.TemporaryDirectory(prefix="download-check-") as tmp:
        check(src, args.port, Path(tmp).resolve())
    print("验收通过，临时下载目录已清理")


if __name__ == "__main__":
    main()
