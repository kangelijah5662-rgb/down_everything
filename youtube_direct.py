"""Isolated yt-dlp worker. Only YouTube video IDs enter, only progress and a media file leave."""
import json
import os
from pathlib import Path
import re
import stat
import sys
import time

SESSION = Path.home() / "Library/Application Support/VideoGrabber/cookies.txt"


def download_session(path):
    """Use the existing dedicated download file only. No browser profile access."""
    try:
        parent, info = path.parent.lstat(), path.lstat()
        if (stat.S_ISDIR(parent.st_mode) and stat.S_ISREG(info.st_mode)
                and parent.st_uid == info.st_uid == os.getuid() and info.st_nlink == 1
                and not (parent.st_mode | info.st_mode) & 0o022
                and path.resolve() == path and 0 < info.st_size <= 4*1024*1024):
            return str(path)
    except (OSError, RuntimeError):
        pass
    return None


def send(text):
    print(json.dumps({"kind":"status","text":text}),flush=True)


class Silent:
    def debug(self,*_):pass
    def warning(self,*_):pass
    def error(self,*_):pass


def classify(error):
    msg=str(error).lower()
    for code, hints in [
        (13, ("drm","members-only","private video","protected by","not available in your country")),
        (14, ("http error 429","too many requests","rate-limit")),
        (15, ("timeout","timed out","network","connection","name resolution")),
        (11, ("sign in","log in","not a bot","confirm your age","reload","requires authentication","login","cookies")),
        (16, ("not available","format","no video","unavailable")),
        (17, ("no space left",))
    ]:
        if any(s in msg for s in hints):return code
    return 12


def main(ident,stage,mode,kind):
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}",ident) or mode not in ("public","signed") or kind not in ("video","audio"):
        return 12
    os.umask(0o077)
    os.environ["YTDLP_NO_PLUGINS"]="1"
    import yt_dlp

    class LocalDownload(yt_dlp.YoutubeDL):
        # The exported session belongs to Video Grabber. Never write it back.
        def save_cookies(self):
            pass

    def check(info, *, incomplete=False):
        if info.get("id") != ident or info.get("is_live") or info.get("live_status") in ("is_upcoming","is_live"):
            return "Unsupported or different video"

    last=0.0
    def progress(event):
        nonlocal last
        if event.get("status")!="downloading" or time.monotonic()-last < 0.35:return
        last=time.monotonic()
        count=event.get("downloaded_bytes") or 0
        total=event.get("total_bytes") or event.get("total_bytes_estimate") or 0
        speed=event.get("speed") or 0
        track = "音轨" if event.get("info_dict",{}).get("vcodec")=="none" else "视频"
        pct=f"  ·  {min(100,count*100/total):.1f}%" if total else ""
        rate=f"  ·  {speed/1e6:.2f} MB/s" if speed else ""
        send(f"正在下载{track}  {count/1e6:.1f} MB{pct}{rate}")

    session=download_session(SESSION) if mode=="signed" else None
    params=dict(quiet=True,no_warnings=True,logger=Silent(),cachedir=False,
                allowed_extractors=["youtube"],noplaylist=True,match_filter=check,
                socket_timeout=15,retries=2,fragment_retries=2,skip_unavailable_fragments=False,
                progress_hooks=[progress],noprogress=True,overwrites=False,
                ffmpeg_location="/opt/homebrew/bin",format="bv*+ba/b",merge_output_format="mp4",
                format_sort=["res","fps","vcodec:h264","acodec:aac"],
                paths={"home":str(stage)},outtmpl={"default":"media.%(ext)s"})
    if Path("/opt/homebrew/bin/node").is_file():
        params["js_runtimes"]={"node":{"path":"/opt/homebrew/bin/node"}}
    if kind=="audio":
        params.update(format="ba/b",postprocessors=[dict(key="FFmpegExtractAudio",preferredcodec="mp3",preferredquality="0")])
    if session:params["cookiefile"]=session
    send("正在获取 YouTube 视频和音轨…" if session else "正在尝试公开下载 YouTube 视频…")
    try:
        with LocalDownload(params) as engine:
            info=engine.extract_info("https://www.youtube.com/watch?v="+ident,download=True)
            if not info or info.get("id")!=ident or info.get("_type","video")!="video":return 12
            (stage/"media.json").write_text(json.dumps(dict(id=ident,title=str(info.get("title") or ident)[:180],
                duration=info.get("duration"))),encoding="utf-8")
    except Exception as e:
        return classify(e)
    return 0


if __name__=="__main__":
    raise SystemExit(main(sys.argv[1],Path(sys.argv[2]),sys.argv[3],sys.argv[4]))
