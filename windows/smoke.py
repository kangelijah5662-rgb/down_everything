"""Run the portable package from a new directory using its own interpreter."""
import ctypes
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[1]
APP = Path(sys.argv[1]).resolve() if len(sys.argv)>1 else ROOT/"windows"
WIN = os.name == "nt"
sys.path.insert(0, str(APP))
import desktop
import tkinter as tk


def module(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def launch():
    # Run the shipped executable, verify it actually opens a window, then close it.
    user = ctypes.windll.user32
    from ctypes import wintypes
    user.FindWindowW.restype = wintypes.HWND
    user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    p=subprocess.Popen([APP.parent/"DownEverything.exe"], cwd=APP.parent)
    try:
        for _ in range(160):
            h=user.FindWindowW(None,"下载万物   ·   Down Everything   5.2.1")
            if h:
                user.PostMessageW(h, 0x10, 0, 0)
                assert p.wait(timeout=15)==0
                print("PASS native EXE launched and closed", flush=True)
                return
            time.sleep(.15)
        raise RuntimeError("Launcher did not display the main window")
    finally:
        if p.poll() is None: p.kill()


def test(out, server):
    base = f"http://127.0.0.1:{server.server_port}"
    jobs=desktop.requests(base+"/download\n"+base+"/download\n"+base+"/guide.pdf","direct")
    assert len(jobs)==2
    try:
        desktop.requests("\n".join(str(i) for i in range(101)), "download")
        raise AssertionError("queue must reject oversized batches")
    except ValueError: pass

    def check(job, expected="ok", token=None):
        result=desktop.transfer(out,job,token or threading.Event(),lambda _:None)
        assert result.get("kind")==expected,(job,result)
        if expected=="ok":
            p=Path(result["file"])
            assert p.parent.resolve()==out.resolve() and p.stat().st_size
            if WIN:
                with open(str(p)+":Zone.Identifier") as f: assert "ZoneId=3" in f.read()
            return p
        return result

    first=check(jobs[0])
    assert first.name=="素材清单.csv"
    assert check(dict(link=base+"/redirect",action="direct"))!=first
    assert first.read_bytes()==server.files["/download"][1]
    print("PASS redirect, UTF-8 headers, collision handling and platform marking",flush=True)
    listing=check(desktop.requests(base+"/","pick")[0],"items")
    rows={row["url"]:row for row in listing["items"]}
    for path in ("/clip.mp4","/tone.mp3","/cover.jpg","/guide.pdf","/download","/bundle.zip","/dynamic.png"):
        row=rows[base+path]
        dest=check(desktop.selected(listing["source"],row))
        assert dest.read_bytes()==server.files[path][1],path
    print("PASS web selection, rendered image and 7 byte comparisons", flush=True)
    for fmt in ("mp3","wav","mp4","cover"):
        check(dict(action="local-media",name="clip.mp4",format=fmt))
    for path in ("/fake.pdf","/missing.zip","/fake.mp4"):
        check(dict(action="direct",link=base+path),"error")
    check(dict(action="item",link=base+"/guide.pdf",source=base+"/",sha256="0"*64),"error")
    token=threading.Event()
    threading.Timer(1.5,token.set).start()
    check(dict(action="direct",link=base+"/slow.zip"),"stopped",token)
    assert not (out/"slow.zip").exists() and not list(out.glob(".partial-*"))
    print("PASS four conversions, fake content, 404, checksum rejection, cancellation cleanup",flush=True)
    root=tk.Tk()
    w=desktop.Window(root)
    w.dest=out
    w.entry.insert("1.0",base+"/guide.pdf\n"+base+"/bundle.zip")
    w.mode.set("direct")
    root.update()
    assert w.entry.winfo_width()>500 and w.tree.winfo_height()>55
    w.start_btn.invoke()
    w.pause_btn.invoke()
    assert w.paused and w.job and len(w.todo)==1
    w.pause_btn.invoke()
    end=time.monotonic()+35
    while (w.job or w.todo) and time.monotonic()<end:
        root.update()
        time.sleep(.03)
    assert w.success==2 and not w.failed, w.status.get()
    w.filter.set("pdf")
    assert len(w.tree.get_children())==1
    w.clear()
    assert not w.rows
    w.close()
    print("PASS GUI startup, batch, pause, continue, filter, clear, exit",flush=True)


if __name__=="__main__":
    if WIN:
        assert Path(sys.executable).resolve().parent==APP.parent/"runtime"
        import resources, media_engine
        for s in ["NUL.pdf","aux", "LPT1 .txt", "CON", "name:stream"]:
            assert not os.path.isreserved(resources.safe_name(s))
        import httpx, playwright, gallery_dl, yt_dlp
        for m in [httpx,playwright,gallery_dl,yt_dlp]:
            assert Path(m.__file__).resolve().is_relative_to(APP.parent)
        for cmd in [media_engine.args(),[sys.executable,"-I","-m","gallery_dl"],[media_engine.NODE]]:
            subprocess.run(cmd+["--version"],check=True, timeout=30)
        launch()
        # These cases exercise range transfers and a separate, contending file handle.
        rt=module(ROOT/"test_resume_engine.py")
        suite=unittest.TestSuite(rt.ResumeTests("test_"+n) for n in (
            "retry_from_range_and_progress","capped_ranges_move_forward_without_retry_penalty",
            "live_transfer_has_exclusive_access","new_version_can_resume_its_own_shorter_partial",
            "local_file_was_edited","transient_status_retried_but_errors_stop"))
        assert unittest.TextTestRunner().run(suite).wasSuccessful()
        os.environ["PATH"]=str(APP.parent/"media")+os.pathsep+os.environ["PATH"]
    fixture=module(ROOT/"验收"/"fixture.py")
    with ThreadingHTTPServer(("127.0.0.1",0),fixture.Handler) as s, tempfile.TemporaryDirectory() as temp:
        s.files=fixture.samples(Path(temp))
        threading.Thread(target=s.serve_forever,daemon=True).start()
        try: test(Path(temp)/"中文 Downloads",s)
        finally: s.shutdown()
    print("PASS portable smoke tests")
