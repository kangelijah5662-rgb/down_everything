"""Public media only. Sign-in and authenticated downloads stay in Video Grabber."""
from pathlib import Path
import json
import sys
import re
from urllib.parse import parse_qs,urlsplit
import resources as web
from resources import Problem

BIN=Path.home()/".local/share/down-everything/5.2/bin"
YTDLP=BIN/"yt-dlp"
NODE=Path("/opt/homebrew/bin/node")
WINDOWS = sys.platform == "win32"
FFDIR = Path(__file__).resolve().parent.parent / "media" if WINDOWS else Path("/opt/homebrew/bin")
PYTHON = Path(sys.executable) if WINDOWS else BIN / "python"
if WINDOWS:
    NODE = PYTHON.parent / "Lib/site-packages/playwright/driver/node.exe"
_YT=("youtube.com","youtu.be","youtube-nocookie.com")

def youtube(link):
    host=urlsplit(link).hostname or ""
    return any(host==s or host.endswith("."+s) for s in _YT)

def video_id(link):
    u=urlsplit(link)
    if not youtube(link):return ""
    if (u.hostname or "").endswith("youtu.be"):
        ident=u.path.strip("/")
    elif u.path.rstrip("/")=="/watch":
        ident=parse_qs(u.query).get("v",[""])[0]
    else:
        m=re.fullmatch(r"/(?:shorts|live|embed|v)/([a-zA-Z0-9_-]{11})/?",u.path)
        ident=m[1] if m else ""
    return ident if re.fullmatch(r"[a-zA-Z0-9_-]{11}",ident) else ""

# Query the installed extractor registry without requesting any remote content.
_LOOKUP="""import sys
from yt_dlp.extractor import gen_extractor_classes
url=sys.stdin.read()
print(next((cls.ie_key() for cls in gen_extractor_classes() if cls.suitable(url)), 'Generic'))
"""
def match(link,execute):
    if youtube(link):
        return "Youtube" if video_id(link) else ""
    try:
        code,out,_=execute([PYTHON,"-I","-X","utf8","-B","-c",_LOOKUP],timeout=6,payload=link)
        name=out.strip()
        if (code or name in ("Generic","UnsupportedURL","CommonMistakes","Piracy","Wikimedia")
            or re.search("playlist|user|channel|search|profile|catalog|favorites|collection|series|tab$",name,re.I)):
            return ""
        return name
    except (Problem,OSError):
        return ""

def args():
    if not WINDOWS and not YTDLP.is_file():
        raise Problem("未找到音视频下载组件，请检查应用安装。")
    cmd = [PYTHON,"-I","-X","utf8","-B","-m","yt_dlp","--windows-filenames"] if WINDOWS else [YTDLP]
    cmd+=["--ignore-config","--no-plugin-dirs","--no-remote-components",
         "--no-playlist","--playlist-end","1","--no-cache-dir","--no-progress",
         "--socket-timeout","12","--match-filters","!is_live","--ffmpeg-location",str(FFDIR)]
    if NODE.is_file():
        cmd.extend(["--js-runtimes","node:"+str(NODE)])
    return cmd

def reason(link, err):
    site="YouTube" if youtube(link) else "来源网站"
    err=err.lower()
    if "drm" in err or "protected by" in err:
        return "这条内容有播放保护，无法下载。"
    if "private video" in err or "members-only" in err or "only available to subscribers" in err:
        return site+" 将这条内容设为私密或仅限会员观看，无法公开下载。"
    if any(word in err for word in ("sign in","log in","login required","logged-in","not a bot","captcha","confirm your age","requires authentication","age-restricted","http error 401")):
        if youtube(link):
            if WINDOWS: return "YouTube 要求登录或验证。Windows 版仅支持公开链接。"
            return "YouTube 要求登录或验证。请使用上方的 Video Grabber 入口登录并下载。"
        return site+" 要求登录或人机验证，当前无法免登录下载音视频。"
    if "http error 429" in err or "too many requests" in err:
        return site+" 暂时限制了请求次数，请稍后重试。"
    if "http error 403" in err or "forbidden" in err:
        return site+" 拒绝了公开下载请求，地址可能已过期。"
    if "not available in your country" in err or "geo-restricted" in err:
        return "这条内容在当前地区不可用。"
    if "not available" in err or "video unavailable" in err or "video is unavailable" in err or "http error 404" in err:
        return site+" 提示该资源不可用，请检查网址。"
    if any(w in err for w in ("timed out","timeout","connection","network","ssl","temporary failure","http error 50")):
        return "连接"+site+"时出现问题，请稍后重试。"
    return "没有识别到可公开下载的音视频。"

def _number(n):
    return int(n) if isinstance(n,(int,float)) and 0<n<2**62 else 0

def probe(link,execute):
    cmd=args()+["--simulate","--retries","0","--print",
                "%(.{id,title,ext,vcodec,acodec,width,height,filesize,duration,availability,thumbnail})j","--",link]
    try:
        rc,out,err=execute(cmd,timeout=38)
    except Problem:
        raise Problem("检查音视频超时，请稍后再试。")
    except OSError:
        raise Problem("无法启动音视频下载组件。")
    if rc or not out.strip():
        raise Problem(reason(link,err))
    try:
        info=json.loads(out.strip().splitlines()[0])
        if not isinstance(info,dict) or not info.get("title"):raise ValueError
    except (ValueError,IndexError):
        raise Problem("音视频解析结果不完整。")
    if info.get("availability") in {"needs_auth","private","premium_only","subscriber_only"}:
        raise Problem(reason(link,"login required"))
    ext=info.get("ext") or ""
    if not re.fullmatch("[a-zA-Z0-9]{1,10}",ext):ext=""
    is_audio=(info.get("vcodec")=="none" or
              (not info.get("vcodec") and web.guess_kind("track."+ext)=="audio"))
    ext=ext or ("m4a" if is_audio else "mp4")
    seconds=_number(info.get("duration"))
    duration=(f"  ·  {seconds//60}:{seconds%60:02d}" if seconds else "")
    stem=web.safe_name(str(info["title"]).replace("/","／"))
    row=dict(url=link,name=web.safe_name(stem+"."+ext),label=("原音频" if is_audio else "视频")+duration,
             kind="audio" if is_audio else "video",route="media",size=_number(info.get("filesize")),
             width=_number(info.get("width")),height=_number(info.get("height")))
    if not is_audio and info.get("acodec")!="none":
        row["audio_option"]=True
    if isinstance(info.get("thumbnail"),str):
        row["cover"]=info["thumbnail"]
    return row

def choices(row):
    if not row:return []
    row=dict(row)
    add_audio=row.pop("audio_option",False)
    row.pop("cover",None)
    rows=[row]
    if add_audio:
        rows.append(dict(url=row["url"],name=web.safe_name(Path(row["name"]).stem+" · 音频.m4a"),
                         label="仅音频",kind="audio",route="audio",size=0))
    return rows

def fetch(link,folder,execute,audio=False):
    cmd=args()+["--no-simulate","--no-overwrites","--retries","1","--fragment-retries","2",
                "--abort-on-unavailable-fragments","--print","after_move:filepath"]
    if audio:
        cmd+=["-f","ba[ext=m4a]/ba/b","-x","--audio-format","m4a","--audio-quality","0"]
    else:
        cmd+=["--merge-output-format","mp4/mkv"]
    cmd+=["-o",str(folder/"%(title).100B [%(id).32B].%(ext)s"),"--",link]
    rc,out,err=execute(cmd)
    if rc or not out.strip():
        raise Problem(reason(link,err))
    path=Path(out.strip().splitlines()[-1])
    if path.resolve().parent!=folder.resolve() or path.is_symlink() or not path.is_file():
        raise Problem("没有生成完整的媒体文件。")
    if audio and path.suffix.lower()!=".m4a":
        raise Problem("未能生成可用的音轨。")
    return path
