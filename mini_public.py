"""Publicly disclosed media in mini program share paths and public WXML documents."""
from html.parser import HTMLParser
from urllib.parse import urlsplit,parse_qsl,urlunsplit
import re
import httpx
import resources as web
from resources import Problem

OPAQUE="小程序口令只有应用入口，没有公开视频地址。可粘贴小程序内「复制链接」得到的公开网页，或带视频地址的页面路径。"
_URL_KEYS={"videourl","videourlhd","video_url","videosrc","video_src","video","src","mediaurl","media_url","videopath","url"}
_PAGE=re.compile(r"^/?(?:[A-Za-z0-9_-]+/)*pages/[a-zA-Z0-9_./-]{1,240}\?")
_CARDS=("#小程序://","weixin://dl/business/","weixin://dl/launch")
_SCHEME_HOSTS={"wxaurl.cn","www.wxaurl.cn","wxmpurl.cn","www.wxmpurl.cn"}

def target(link):
    """Only follow direct HTTPS video URLs explicitly supplied by the shared page."""
    try:
        u=web.parsed(link)
        return u.scheme=="https" and u.port is None and u.path.lower().endswith((".mp4",".m4v",".webm",".mov")) and web._public(u.hostname)
    except (Problem,TypeError,ValueError):
        return False

def kind(url):
    if url.startswith(_CARDS):return "card"
    if _PAGE.match(url):return "path"
    u=urlsplit(url)
    if u.scheme!="https" or not u.hostname or u.netloc.lower()!=u.hostname:return ""
    if u.hostname in _SCHEME_HOSTS or (u.hostname=="mp.weixin.qq.com" and u.path.startswith(("/a/","/wxopen/"))):
        return "wrapper"
    if u.path.lower().endswith(".wxml") and u.hostname in {"github.com","raw.githubusercontent.com"}:return "wxml"
    return ""

def public_url(link):
    if kind(link)!="wxml":raise Problem("请粘贴公开的 WXML 页面链接。")
    u=urlsplit(link)
    path=u.path
    if u.hostname=="github.com":
        match=re.fullmatch(r"(/[\w.-]+/[\w.-]+)/blob(/.+\.wxml)",path)
        if not match:raise Problem("请打开单个公开 WXML 文件。")
        path="".join(match.groups())
    if any(p in (".","..") for p in path.split("/")):raise Problem("文件路径无效。")
    return urlunsplit(("https","raw.githubusercontent.com",path,"",""))

class VideoTags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag in {"video","source"} or (tag=="xr-asset-load" and a.get("type")=="video-texture"):
            src=a.get("src") or ""
            if src.startswith("https://") and len(self.urls)<40:self.urls.append(src)

def _page(link):
    with httpx.stream("GET",link,follow_redirects=False,timeout=14) as r:
        if r.is_redirect:
            loc=r.headers.get("location","")
            return [loc] if loc.startswith("https://") else []
        if r.status_code!=200:raise Problem("无法读取小程序的公开页面。")
        buf=bytearray()
        for chunk in r.iter_bytes(65536):
            buf.extend(chunk)
            if len(buf)>web.MAX_HTML:raise Problem("页面太大，未解析。")
    p=VideoTags()
    p.feed(buf.decode("utf-8","replace"))
    p.close()
    return p.urls

def rows(url):
    source=kind(url)
    if not source or source=="card":raise Problem(OPAQUE)
    candidates=[]
    if source in {"wrapper","path"}:
        try:
            pairs=parse_qsl(urlsplit(url).query,max_num_fields=80)
        except ValueError: raise Problem(OPAQUE) from None
        candidates=[v for k,v in pairs if k.lower() in _URL_KEYS and v.startswith("https://")]
    if not candidates and source in ("wxml","wrapper"):
        candidates=_page(public_url(url) if source=="wxml" else url)
    items=[]
    if len(set(candidates))>40:raise Problem("此页面中的视频过多，请改用单个视频链接。")
    for src in dict.fromkeys(candidates):
        if target(src):
            items.append(dict(url=src,name=web.safe_name(web.url_name(src)),kind="video",
                              label="小程序公开地址",size=0,route="mini-file"))
    if not items:raise Problem(OPAQUE)
    return items

def download(src,stage,emit):
    if not target(src):raise Problem(OPAQUE)
    emit("正在保存小程序公开提供的视频…")
    what,_,data=web.receive(src,"https://mp.weixin.qq.com/","",stage,emit,True)
    if what!="file" or data[1]!="video":raise Problem("该地址没有返回视频文件。")
    return data[0]
