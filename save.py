"""Local helper. All messages, including the resource list, use private pipes."""
import json, os, re, sys, signal, subprocess, tempfile
from pathlib import Path
from urllib.parse import urlsplit, parse_qs, unquote
import urllib.request as request

HOME = Path.home()
WX = HOME / ".local/share/down-everything/5.2/bin/wx-downloader"
WINDOWS = sys.platform == "win32"
FFDIR = Path(__file__).resolve().parent.parent / "media" if WINDOWS else Path("/opt/homebrew/bin")
PROBE = str(FFDIR / ("ffprobe.exe" if WINDOWS else "ffprobe"))
FFMPEG = str(FFDIR / ("ffmpeg.exe" if WINDOWS else "ffmpeg"))
# A Windows parent owns the per-task staging directory and cleans up on cancellation.
STAGE_ROOT = None
OUTPUT = HOME / "Downloads/视频保存"
origin = "https://channels.weixin.qq.com"
RES = Path(__file__).resolve().parents[1] / "Helpers/res-downloader.app/Contents/MacOS/res-downloader"
running = None

sys.path.insert(0,str(Path(__file__).resolve().parent))
import resources as web
import media_engine
from resources import Problem
import httpx, time


def emit(text, kind="status", file=None):
    print(json.dumps(dict(text=text, kind=kind, file=str(file) if file else None)), flush=True)

def normalize(value):
    if not isinstance(value, str) or len(value)>12000:
        raise Problem("请粘贴一条网页链接。")
    if re.match(r"^(?:[a-zA-Z0-9_-]+\.)+[a-zA-Z]{2,}(?:[:/?#]|$)",value.strip()): value = "https://" + value.strip()
    match = re.search(r'https?://[^\s<>"“”「」【】]+', value.strip(), re.I)
    if not match:
        if "小程序" in value or "weixin://" in value:
            raise Problem("小程序卡片没有提供文件地址。请粘贴可公开访问的网页或视频文件链接。")
        raise Problem("没有找到链接，请粘贴 HTTP 或 HTTPS 网址。")
    link = match[0] if match[0]==value.strip() else match[0].rstrip("，。；！、,;）】")
    u = urlsplit(link)
    if not u.hostname or u.username is not None or "\\" in u.netloc:
        raise Problem("请检查网址，链接不能包含用户名或密码。")
    if ((u.hostname=="weixin.qq.com" and u.path.startswith("/sph/")) or
        (u.hostname=="channels.weixin.qq.com" and u.path.rstrip("/")=="/finder-preview/pages/sph")):
        ident = ""
        if u.hostname == "weixin.qq.com" and u.path.startswith("/sph/"):
            ident = u.path[5:].rstrip("/")
        elif u.hostname=="channels.weixin.qq.com" and u.path.rstrip("/")=="/finder-preview/pages/sph":
            ident = parse_qs(u.query).get("id",[""])[0]
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}",ident):
            raise Problem("请在视频号中复制单条视频的分享链接，格式为 weixin.qq.com/sph/…")
        return "https://weixin.qq.com/sph/"+ident,ident
    return link,None

def public_preview(ident):
    # The public share page's anonymous preview, with no session or browser cookies.
    body=json.dumps({"baseReq":{"generalToken":""},"shortUri":ident}).encode()
    req=request.Request(origin+"/finder-preview/api/feed/get_feed_info",body,headers={
        "Content-Type":"application/json","Origin":origin,"Referer":origin+"/finder-preview/pages/sph?id="+ident,
        "User-Agent":"Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15"})
    try:
        with request.urlopen(req,timeout=8) as resp:
            feed=json.loads(resp.read(1024*1024))["data"]["feedInfo"]
        return " ".join(feed.get("description","").split())[:64]
    except Exception: return ""

def cancel(*_):
    if running is not None and running.poll() is None:
        try: running.terminate() if WINDOWS else os.killpg(running.pid,signal.SIGTERM)
        except ProcessLookupError: pass
    raise SystemExit(2)

def execute(args,timeout=3600,payload=None,*,live=False):
    global running
    running=subprocess.Popen([str(x) for x in args],stdin=subprocess.PIPE if payload is not None else subprocess.DEVNULL,stdout=None if live else subprocess.PIPE,
            stderr=subprocess.DEVNULL if live else subprocess.PIPE,start_new_session=not WINDOWS, text=True, encoding="utf-8", errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW if WINDOWS else 0)
    try:
        out,err=running.communicate(input=payload,timeout=timeout)
        return running.returncode,out,err
    except subprocess.TimeoutExpired:
        try: running.kill() if WINDOWS else os.killpg(running.pid,signal.SIGKILL)
        except ProcessLookupError: pass
        running.wait()
        raise Problem("等待超时，请稍后重试。")
    finally: running=None

def verify(path):
    if not path.is_file() or path.stat().st_size<16: raise Problem("没有找到完整的视频文件。")
    rc,out,_=execute([PROBE,"-v","error","-protocol_whitelist","file","-select_streams","V:0","-show_entries",
                      "stream=codec_name,width,height:format=duration","-of","json",path],30)
    if rc or not json.loads(out).get("streams"):
        raise Problem("未检测到有效视频轨，请检查链接。")
    item=json.loads(out)["streams"][0]
    return f"{item.get('width','?')} × {item.get('height','?')}  ·  {units(path.stat().st_size)}"

def wechat(link,ident,allow_login):
    if not WX.exists(): raise Problem("视频号需要可选组件，请先运行 zsh setup.command --wechat。")
    if allow_login:
        emit("请在新开的 Chrome 窗口中登录腾讯元宝。完成后会继续下载。")
        rc,_,_=execute([WX,"login","--browser","chrome"],380)
        if rc: raise Problem("未完成元宝登录。请检查网络，或重新打开登录窗口。")
    emit("正在通过 wx-downloader 检查视频号链接…")
    rc,out,err=execute([WX,"download",link,"--no-login","--output",OUTPUT,"--json"])
    if rc:
        if any(k in err+out for k in ["登录","凭据","HTTP 401","HTTP 403"]):
            title=public_preview(ident)
            if title: emit("视频预览  "+title,"preview")
            emit("需要腾讯元宝登录。请只在新开的腾讯页面中登录。工具会在本机保存登录状态。","login")
            return
        raise Problem("视频号下载未成功，请核对分享链接、登录状态和发布者的下载权限。")
    info=json.loads(out)["results"][0]
    p=Path(info["path"])
    emit(("已有文件  " if info["status"]=="skipped" else "视频号下载完成  ·  ")+verify(p),"ok",p)

VIDEO_TYPES={".mp4",".m4v",".webm",".mkv",".flv",".mov",".avi",".mpeg",".mpg",".wmv",".ts",".3gp"}

def file_suffix(link):
    return Path(unquote(urlsplit(link).path)).suffix.lower()

def save_direct(link,folder):
    if not RES.is_file():raise Problem("未找到内置的 res-downloader，请检查安装。")
    url=urlsplit(link)
    if url.scheme not in ("https","http") or not url.hostname or url.username is not None:
        raise Problem("请输入视频文件的 HTTP 或 HTTPS 地址。")
    base=Path(unquote(url.path)).name
    ext=file_suffix(link)
    ext=ext if ext in VIDEO_TYPES else ".mp4"
    stem=re.sub(r"[^\w.() -]+","_",Path(base).stem,flags=re.UNICODE).strip(" ._")[:54] or "视频"
    p=folder/(stem+ext)
    emit("res-downloader 正在下载源文件…")
    rc,out,_=execute([RES,"direct"],payload=json.dumps(dict(url=link,path=str(p))))
    if rc==4:raise Problem("来源网站拒绝访问，请确认链接仍有效并有下载权限。")
    if rc or not out.strip().isdigit() or not p.is_file() or p.stat().st_size!=int(out):
        raise Problem("res-downloader 无法下载该文件，请检查网址和网络连接。")
    with p.open("rb") as f:header=f.read(4096).lstrip().lower()
    if header.startswith((b"<",b"{",b"[",b"#extm3u")):
        raise Problem("返回的是网页或播放列表，请粘贴网页并点「开始」重试。")
    return p

def audio_info(path):
    rc, out, _ = execute([PROBE, "-v", "error", "-protocol_whitelist", "file", "-select_streams",
                          "a:0","-show_entries","stream=codec_name:format=duration","-of","json",path],30)
    if rc or not json.loads(out).get("streams"):
        raise Problem("未检测到有效音频，请检查文件是否完整。")
    info = json.loads(out)
    codec = info["streams"][0].get("codec_name","音频").upper()
    return codec + "  ·  " + units(path.stat().st_size)

def units(n):
    if n >= 1048576: return f"{n/1048576:.1f} MB"
    if n >= 1024: return f"{n/1024:.1f} KB"
    return f"{n} 字节"

def track_kind(p,kind):
    # Ogg, MP4 and WebM can carry audio only, even when labeled video/*.
    if p.suffix.lower() not in {".ogg",".ogv",".oga",".mp4",".m4a",".webm",".mkv",".mka",".weba"}:
        return p,kind
    rc,out,_=execute([PROBE,"-v","error","-protocol_whitelist","file","-show_entries",
                      "stream=codec_type:stream_disposition=attached_pic","-of","json",p],30)
    if rc:return p,kind
    streams=json.loads(out).get("streams",[])
    present={s.get("codec_type") for s in streams if not s.get("disposition",{}).get("attached_pic")}
    actual="video" if "video" in present else "audio" if "audio" in present else kind
    if kind!=actual:
        mapping={".ogv":".ogg",".mp4":".m4a",".mkv":".mka"} if actual=="audio" else {".ogg":".ogv",".oga":".ogv",".m4a":".mp4",".mka":".mkv"}
        ext=mapping.get(p.suffix.lower())
        if ext and not p.with_suffix(ext).exists():
            p=p.rename(p.with_suffix(ext))
    return p,actual

def check_digest(p,expected):
    import hashlib
    if not isinstance(expected,str) or not re.fullmatch(r"[0-9a-f]{64}",expected):
        raise Problem("文件校验信息不完整，请重新识别链接。")
    emit("正在对照来源提供的 SHA-256 校验文件…")
    with p.open("rb") as stream:
        digest=hashlib.file_digest(stream,"sha256").hexdigest()
    if digest != expected:
        raise Problem("与来源提供的 SHA-256 不匹配，已丢弃本次下载，请刷新网页后重试。")

def publish_file(p,kind,checksum=None):
    if not p.is_file() or p.is_symlink() or not p.stat().st_size:
        raise Problem("下载文件不完整。")
    if checksum is not None:check_digest(p,checksum)
    if kind in ("audio","video"):
        p,kind=track_kind(p,kind)
    detail = units(p.stat().st_size)
    if kind == "video":
        detail = verify(p)
    elif kind == "audio" and p.suffix.lower() not in (".mid",".midi"):
        detail = audio_info(p)
    elif p.suffix.lower() == ".pdf":
        with p.open("rb") as f:
            if b"%PDF-" not in f.read(1024): raise Problem("网站没有返回有效的 PDF 文件。")
    if WINDOWS:
        # Mark the staged file before publishing so the final link inherits MOTW.
        try:
            with open(str(p) + ":Zone.Identifier", "w", encoding="ascii") as zone:
                zone.write("[ZoneTransfer]\nZoneId=3\n")
        except OSError:
            raise Problem("无法添加 Windows 下载安全标记，请使用本机 NTFS 文件夹。")
    if sys.platform=="darwin":
        try:
            subprocess.run(["/usr/bin/xattr","-w","com.apple.quarantine",f"0081;{int(time.time()):x};down_everything;",str(p)],
                           check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        except (OSError,subprocess.CalledProcessError):
            raise Problem("无法设置下载文件的系统安全标记，请检查目录权限。")
    name = web.safe_name(p.name)
    for index in range(1,1001):
        dest=OUTPUT/(name if index==1 else f"{Path(name).stem} ({index}){Path(name).suffix}")
        try:
            os.link(p,dest)
        except FileExistsError:
            continue
        emit("已保存  ·  "+detail+("  ·  SHA-256 校验通过" if checksum is not None else ""),"ok",dest)
        return
    raise Problem("同名文件过多，请整理下载目录。")

def extra_media(link):
    return media_engine.probe(link,execute)

def results(source,rows,notice="",message=""):
    if not rows:
        raise Problem(notice or "没有找到可直接保存的公开文件，请尝试具体的作品页或文件直链。")
    text=message or notice or f"找到 {len(rows)} 个文件，勾选后下载。"
    if len(rows)>web.MAX_ITEMS:
        text=f"文件较多，已列出前 {web.MAX_ITEMS} 项。"
    print(json.dumps(dict(kind="items",text=text,notice=notice,source=source,
                          items=rows[:web.MAX_ITEMS]),ensure_ascii=False),flush=True)

def youtube_page(link):
    ident=media_engine.video_id(link)
    if not ident:
        raise Problem("请粘贴一条 YouTube 视频或 Shorts 链接，暂不处理频道和播放列表。")
    source="https://www.youtube.com/watch?v="+ident
    emit("正在检查 YouTube 公开视频和音轨…")
    notice=""
    try:
        rows=media_engine.choices(media_engine.probe(source,execute))
    except Problem as exc:
        rows=[]
        notice=str(exc)
    # Do not treat thumbnails or preview segments as a successful video download.
    cover="https://i.ytimg.com/vi/"+ident+"/hqdefault.jpg"
    try:
        with web.opened(cover,source,"HEAD",5) as response:
            if web.head_type(response)=="image/jpeg":
                rows.append(dict(url=cover,kind="image",name=ident+"-封面.jpg",label="YouTube 封面",
                                 size=web.size_of(response)))
    except (Problem,httpx.HTTPError,ValueError,OSError):
        pass
    results(source,rows,notice,"仅找到可公开保存的封面。" if notice and rows else "")

def scan(link,html,track=None):
    emit("正在检查网页文件…")
    import rendered,document_engine,gallery_engine
    song=bool(rendered.song_id(link))
    music=song or rendered.music_page(html)
    permitted=song and rendered.permits_song(html)
    ordinary=web.collect(html,link)
    if song:ordinary=[i for i in ordinary if i.get("kind")!="audio"]
    docs=document_engine.collect(link,html)
    items=docs+ordinary
    if items:
        initial=web.combine(items,link,metadata=False)[:web.MAX_ITEMS]
        if initial:
            print(json.dumps(dict(kind="partial",text="正在补充可下载的文件…",source=link,items=initial),
                             ensure_ascii=False),flush=True)
    note=""
    featured=docs[:]
    media_rows=[]
    if song:
        if permitted and track:
            items.insert(0,track)
            featured.insert(0,track)
        elif not permitted:
            note="5sing 页面未标明允许下载，未列出音频。"
        else:
            note="5sing 音频未加载成功，请点「重新识别」。"
    else:
        gallery=gallery_engine.supports(link)
        if gallery:
            emit("正在用 gallery-dl 查找图集中的原图…")
            pictures=gallery_engine.discover(link,execute)
            items=pictures+items
            featured.extend(pictures)
        if not featured:
            emit("正在查找动态加载的文件…")
            try:
                items.extend(rendered.discover(link))
            except Exception:
                note="动态页面检查未完成，仅列出已识别的文件。"
        missing_audio=music and not any(x.get("kind")=="audio" for x in items)
        missing_media=not any(x.get("kind") in ("video","audio") for x in items)
        video_hint=bool(re.search(r"(?i)(<video|<iframe|og:video|player\.js|videoobject)",html))
        specific="" if docs else media_engine.match(link,execute)
        if specific or missing_audio or (missing_media and (not items or video_hint)):
            emit("正在用 yt-dlp 查找音视频和独立音轨…")
            try:
                media_rows=media_engine.choices(extra_media(link))
            except Problem as exc:
                if missing_media and (not items or music or video_hint or specific and not gallery):
                    note=str(exc)
        if missing_audio and not any(x["kind"]=="audio" for x in media_rows) and not note:
            note="未发现可直接下载的音频。"
    emit("正在整理文件名、类型和大小…")
    rows=web.combine(items,link)
    featured_urls={item["url"] for item in featured}
    rows.sort(key=lambda row:row["url"] not in featured_urls)
    results(link,media_rows+rows,note,"已找到 5sing 音频，排在列表首位。" if track and permitted else "")

def media_download(link,folder,audio=False):
    emit("正在保存音频…" if audio else "正在下载音视频…")
    p=media_engine.fetch(link,folder,execute,audio)
    return p,"audio" if audio else (web.guess_kind(p.name) or "video")

def youtube_streams(path):
    import math
    rc,out,_=execute([PROBE,"-v","error","-protocol_whitelist","file","-show_entries",
                      "stream=codec_type,width,height:stream_disposition=attached_pic:format=duration",
                      "-of","json",path],30)
    try:
        obj=json.loads(out)
        duration=float(obj["format"]["duration"])
        streams=[s for s in obj["streams"] if not s.get("disposition",{}).get("attached_pic")]
        if rc or not math.isfinite(duration) or duration<=0:raise ValueError
        if not any(x.get("codec_type")=="video" and x.get("width",0)>0 and x.get("height",0)>0 for x in streams):raise ValueError
        if not any(x.get("codec_type")=="audio" for x in streams):raise ValueError
        return duration
    except (TypeError,ValueError,KeyError,AttributeError):
        raise Problem("未检测到完整的画面和音轨，请重试。")


def existing_youtube(ident):
    import stat
    endings=re.compile(r"\["+re.escape(ident)+r"\](?: \([0-9]+\))?\.(?i:mp4|mkv|webm|m4v|mov)\Z")
    candidates=[]
    for path in OUTPUT.iterdir():
        if path.name.startswith(".") or not endings.search(path.name):continue
        try:
            info=path.lstat()
        except OSError:
            continue
        if stat.S_ISREG(info.st_mode) and info.st_size:
            candidates.append((info.st_mtime_ns,path))
    # A fresh download should become the default, even when an older copy
    # occurs first in the directory. Leave all versions untouched.
    for _,path in sorted(candidates,reverse=True):
        try:
            if path.is_symlink() or not path.is_file() or not path.stat().st_size:continue
            youtube_streams(path)
            return path
        except (Problem,OSError):continue
    return None


def youtube_download(link,msg):
    match=re.fullmatch(r"https://www\.youtube\.com/watch\?v=([a-zA-Z0-9_-]{11})",link)
    if (not match or msg.get("link")!=link or set(msg)-{"action","link","again","mode"}
            or msg.get("mode","signed") not in ("signed","public")
            or msg.get("again","no") not in ("yes","no")):
        raise Problem("请输入单条 YouTube 视频网址。")
    ident=match[1]
    audio=msg["action"]=="youtube-audio"
    if not audio and msg.get("again")!="yes":
        saved=existing_youtube(ident)
        if saved:
            emit("已在下载目录找到完整视频，未重复下载。","ok",saved)
            return
    with tempfile.TemporaryDirectory(dir=STAGE_ROOT or OUTPUT,prefix=".partial-") as d:
        stage=Path(d)
        rc,_,_=execute([media_engine.BIN/"python","-I","-B","-u",Path(__file__).with_name("youtube_direct.py"),
                        ident,stage,msg.get("mode","signed"),"audio" if audio else "video"],timeout=21600,live=True)
        if rc:
            raise Problem({
                11:"YouTube 要求重新验证。请用「登录管理」在 Video Grabber 的 Browser 中确认登录，再重试。",
                13:"这个视频有权限、地区或播放保护限制。",
                14:"YouTube 暂时限制请求，请稍后再试。",
                15:"连接 YouTube 时中断，请检查网络后重试。",
                16:"YouTube 未提供可用的音视频格式，请检查播放权限或登录状态。",
                17:"磁盘空间不足。"
            }.get(rc,"本次 YouTube 下载未完成。请检查网络和视频权限后重试。"))
        exts=(".mp3",) if audio else (".webm",".mp4",".mkv",".mov",".m4v")
        files=[p for p in stage.iterdir() if p.stem=="media" and p.suffix in exts
               and p.is_file() and not p.is_symlink()]
        if len(files)!=1 or not (stage/"media.json").is_file():raise Problem("未生成完整视频。")
        data=json.loads((stage/"media.json").read_text())
        if data["id"]!=ident:raise Problem("下载文件与目标视频不匹配。")
        title=web.safe_name(data["title"].replace("/","／").replace(chr(92),"／")).encode()[:130].decode("utf8","ignore")
        if audio:
            publish_file(files[0].rename(stage/(title+" ["+ident+"].mp3")),"audio")
            return
        emit("正在核对画面、音轨和时长…")
        length=youtube_streams(files[0])
        if isinstance(data.get("duration"),(float,int)) and length+max(3,data["duration"]*0.01)<data["duration"]:
            raise Problem("视频时长不完整，未保存。")
        p=files[0].rename(stage/(title+" ["+ident+"]"+files[0].suffix))
        publish_file(p,"video")


def checked_action(msg,*,allow_cleanup=False):
    # Older clients may replay a queued task. Never reinterpret it as a public URL.
    action=msg.get("action","download")
    if ("use_youtube" in msg or str(msg.get("route","")).startswith("yt-")
            or (str(action).startswith("yt-") and not (allow_cleanup and action=="yt-clear"))):
        raise Problem("旧版 YouTube 登录方式已停用。可在「下载设置」中管理 Video Grabber 登录。")
    return action

def public_post(link,msg,provider):
    import public_shares as posts
    action=msg["action"] if "action" in msg else "download"
    if action=="mini-share" and msg.get("choice")=="audio":action="single-audio"
    target,items=posts.parse(provider,link,emit)
    pick=msg.get("choice")=="pick"
    images=posts.image_rows(provider,items)
    if images:
        if action in ("single-video","single-audio","item"):raise Problem("这是图集，请使用自动或选文件模式。")
        if action=="download" and not pick and len(images)<=40:
            print(json.dumps(dict(kind="album",source=link,items=images,
                    text=f"正在保存 {len(images)} 张正文图片…"),ensure_ascii=False),flush=True)
        else:results(link,images,message=f"已找到 {len(images)} 张图片，请选择保存。")
        return
    if provider=="mini" and (len(items)>1 or pick):
        results(link if link.startswith("https://") else "https://mp.weixin.qq.com/",items)
        return
    if pick:
        results(link,[dict(kind="video",url=link,name="保存作品视频.mp4",label="原页面视频",
                           route="single-share",size=0)])
        return
    with tempfile.TemporaryDirectory(dir=STAGE_ROOT or OUTPUT,prefix=".partial-") as d:
        stage=Path(d)
        if provider=="bili":
            path,kind=media_download(target,stage,action=="single-audio")
            if kind=="audio":return publish_file(path,"audio")
        else:
            path=posts.video(provider,target,items,stage,emit)
        if path.is_symlink() or path.resolve().parent!=stage.resolve() or not path.is_file():
            raise Problem("作品未生成有效文件。")
        verify(path)
        if action=="single-audio":
            out=path.with_suffix(".m4a")
            code,_,_=execute([FFMPEG,"-nostdin","-v","error","-n","-protocol_whitelist","file","-format_whitelist","mov,mp4,m4a,3gp,3g2,mj2,matroska,webm","-i",path,"-map","0:a:0","-vn","-map_metadata","-1","-c:a","aac","-b:a","192k",out])
            if code:raise Problem("该视频没有可供提取的音轨。")
            return publish_file(out,"audio")
        publish_file(path,"video")

def generic(link,msg):
    action=checked_action(msg)
    if action in ("youtube-download","youtube-audio"):
        return youtube_download(link,msg)
    source=msg.get("source","") if action=="item" else ""
    if action=="item" and (not source or not web.allowed_target(link,source)):
        raise Problem("无法访问网页提供的地址。")
    web.parsed(link)
    if action in ("download","batch","single-video","single-audio") or (
            action=="item" and msg.get("route")=="single-share" and source==link):
        import public_shares
        provider=public_shares.site(link)
        if provider:return public_post(link,msg,provider)
    if action=="item" and msg.get("route") in ("album-image","mini-file"):
        import public_shares
        with tempfile.TemporaryDirectory(dir=STAGE_ROOT or OUTPUT,prefix=".partial-") as d:
            if msg["route"]=="album-image":
                path=public_shares.album_file(source,link,Path(d),emit,msg.get("suggested",""))
                return publish_file(path,"image")
            path=public_shares.mini_public.download(link,Path(d),emit)
            verify(path)
            return publish_file(path,"video")
    if action=="archive":
        import offline_engine
        kind=msg.get("format")
        if kind not in ("pdf","png","mhtml","md"):raise Problem("请选择存档格式。")
        with tempfile.TemporaryDirectory(dir=STAGE_ROOT or OUTPUT,prefix=".partial-") as d:
            tmp=Path(d)
            result=offline_engine.export(link,tmp,kind,emit)
            if result.resolve().parent!=tmp.resolve() or result.suffix.lower()!="."+kind:raise Problem("网页导出失败。")
            publish_file(result,"image" if kind=="png" else "document")
        return
    if action in ("download","batch"):
        import catalog_engine
        if catalog_engine.match(link):
            emit("正在读取公开文件目录…")
            try: rows=catalog_engine.scan(link)
            except (Problem,ValueError,httpx.HTTPError,OSError):rows=[]
            if rows:
                results(link,rows,message=f"找到 {len(rows)} 个公开文件，请选择保存。")
                return
    if action in ("download","batch") and media_engine.youtube(link):
        youtube_page(link)
        return
    if action in ("download","batch") and urlsplit(link).hostname=="5sing.kugou.com":
        import rendered
        secure=urlsplit(link)._replace(scheme="https").geturl()
        if rendered.song_id(secure):
            emit("正在等待 5sing 播放器加载音频…")
            html,track=rendered.song_page(secure,emit)
            scan(secure,html,track)
            return
    with tempfile.TemporaryDirectory(dir=STAGE_ROOT or OUTPUT,prefix=".partial-") as d:
        stage=Path(d)
        if action in ("single-video","single-audio") or (action=="batch" and media_engine.match(link,execute)):
            file,kind=media_download(link,stage,action=="single-audio")
        elif action=="res":
            file,kind=save_direct(link,stage),"video"
        elif msg.get("route") in ("media","audio") and action=="item" and source==link:
            file,kind=media_download(link,stage,msg["route"]=="audio")
        else:
            emit("正在连接文件…" if source else "正在判断网址类型…")
            result,url,data=web.receive(link,source,msg.get("suggested",""),stage,emit,action=="direct")
            if result=="feed":
                results(url,web.combine(data,url,metadata=False),message=f"已列出 {len(data)} 个订阅附件。")
                return
            if result=="page":
                if media_engine.youtube(url):
                    youtube_page(url)
                    return
                if action in ("download","batch") and urlsplit(url).hostname=="5sing.kugou.com":
                    import rendered
                    if rendered.song_id(url):
                        html,track=rendered.song_page(url,emit)
                        scan(url,html,track)
                        return
                scan(url,data)
                return
            if result=="stream":
                file,kind=media_download(url,stage)
            else:
                file,kind=data
            if not file.suffix and kind=="other":
                # Keep a meaningful fallback for binary endpoints without a name.
                file=file.rename(file.with_suffix(".bin"))
        if action=="single-video":
            _,actual=track_kind(file,kind)
            if actual=="audio" or kind!="video":
                raise Problem("该链接只提供了音轨，请切换到音频模式。")
            rc,out,_=execute([PROBE,"-v","error","-protocol_whitelist","file","-select_streams","V:0",
                              "-show_entries","stream=width,height","-of","json",file],30)
            if rc or not json.loads(out).get("streams"):
                raise Problem("未检测到视频画面，请确认链接或切换到音频模式。")
        publish_file(file,kind,msg.get("sha256") if action=="item" else None)

def convert_local(name,mode):
    if (not isinstance(name,str) or not name or name!=Path(name).name or name.startswith(".")
            or mode not in ("mp3","mp4","cover","wav")):
        raise Problem("请从文件库选择音视频。")
    path=OUTPUT/name
    if path.is_symlink() or not path.is_file() or path.resolve().parent!=OUTPUT.resolve() or path.suffix.lower() not in {
        ".mp4",".m4v",".mkv",".mov",".webm",".mp3",".m4a",".wav",".flac",".opus",".ogg",".ts",".aac",".avi",".aiff",".weba",".mka"}:
        raise Problem("未找到可用的本地媒体文件。")
    options={
        "mp3":("audio"," · 音频.mp3",["-map","0:a:0","-vn","-c:a","libmp3lame","-q:a","0"]),
        "wav":("audio"," · 音频.wav",["-map","0:a:0","-vn","-c:a","pcm_s16le"]),
        "mp4":("video"," · 兼容版.mp4",["-map","0:V:0","-map","0:a:0?","-c:v",*([ "mpeg4","-q:v","3"] if WINDOWS else ["libx264","-crf","18","-preset","fast"]),"-pix_fmt","yuv420p","-vf","pad=ceil(iw/2)*2:ceil(ih/2)*2","-c:a","aac","-b:a","192k","-movflags","+faststart"]),
        "cover":("image"," · 截帧.jpg",["-map","0:V:0","-vf","thumbnail=25","-frames:v","1","-q:v","2"])}
    kind,suffix,args=options[mode]
    with tempfile.TemporaryDirectory(dir=STAGE_ROOT or OUTPUT,prefix=".partial-") as tmp:
        target=Path(tmp)/(web.safe_name(path.stem).encode()[:140].decode("utf8","ignore")+suffix)
        emit("正在本机处理媒体，原文件将保留…")
        rc,_,_=execute([FFMPEG,"-v","error","-nostdin","-n","-protocol_whitelist","file",
            "-format_whitelist","mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,mp3,ogg,flac,aac,avi,wav,aiff,mpegts,mpeg","-i",path,
            "-map_metadata","-1",*args,target],timeout=21600)
        if rc:raise Problem("没有找到所需音轨或画面，或当前格式不支持该转换。")
        publish_file(target,kind)


def main():
    os.umask(0o077)
    signal.signal(signal.SIGTERM,cancel)
    msg=json.load(sys.stdin)
    action=checked_action(msg,allow_cleanup=True)
    if action=="mini-share":
        import mini_public
        link=msg.get("link","")
        if not isinstance(link,str) or len(link)>12000 or mini_public.kind(link) not in ("card","path"):
            raise Problem("请复制可公开访问的小程序分享网址。")
        OUTPUT.mkdir(mode=0o700,parents=True,exist_ok=True)
        return public_post(link,msg,"mini")
    if action=="local-media":
        convert_local(msg.get("name"),msg.get("format"))
        return
    if action=="yt-clear":
        import youtube_session
        youtube_session.clear()
        emit("已清除旧版 YouTube 专用 Chrome 资料。Video Grabber 的登录状态不受影响。","ok")
        return
    if action=='logout':
        if not WX.is_file(): raise Problem('视频号需要可选组件，请先运行 zsh setup.command --wechat。')
        rc,_,_=execute([WX,'logout'],10)
        if rc: raise Problem("未能清除本机登录状态。")
        emit("已清除 wx-downloader 的本机登录状态。","ok")
        return
    if action=="item":
        link,ident=msg["link"],None
    else:
        link,ident=normalize(msg.get("link",""))
    OUTPUT.mkdir(mode=0o700,parents=True,exist_ok=True)
    if ident and action in ('wechat','login'):wechat(link,ident,action=='login')
    elif ident:raise Problem('此视频号分享链接需通过元宝解析。当前为免登录识别，仅支持公开网页和文件链接。')
    else:generic(link,msg)

if __name__=='__main__':
    try:main()
    except PermissionError:emit("无法写入下载目录，请在系统设置中允许「下载万物」访问下载文件夹。","error")
    except Problem as e:emit(str(e),"error")
    except (httpx.HTTPError, httpx.InvalidURL):emit("无法完成连接或传输中断，请检查网址和网络。","error")
    except OSError as e:
        emit("磁盘空间不足。" if e.errno==28 else "无法写入文件或启动组件，请检查目录和安装。","error")
    except Exception:emit("任务未完成，请检查网络、下载目录和链接格式。","error")
