"""Single, public posts. No account/session data is passed to these adapters."""
from pathlib import Path
from urllib.parse import urlsplit,parse_qs,urljoin
import re
import httpx
import resources as web
from resources import Problem
import douyin_public
import ks_public
import xhs_public
import mini_public

_BV=re.compile(r"/video/(BV[0-9A-Za-z]{10}|av[1-9]\d{0,17})/?")
_SHORT=re.compile(r"/[a-zA-Z0-9_-]{4,32}/?")
_BHOST={"www.bilibili.com","m.bilibili.com","bilibili.com"}
_KS_DESKTOP=re.compile(r"/short-video/([a-zA-Z0-9_-]{8,40})/?")
_LABELS={"bili":"B站","douyin":"抖音","ks":"快手","xhs":"小红书","mini":"小程序"}

def _desktop_ks(u):
    if u.scheme=="https" and u.netloc in ("www.kuaishou.com","kuaishou.com"):
        return _KS_DESKTOP.fullmatch(u.path)

def site(url):
    if mini_public.kind(url):return "mini"
    if douyin_public.match(url):return "douyin"
    if ks_public.match(url):return "ks"
    if xhs_public.match(url):return "xhs"
    u=urlsplit(url)
    if _desktop_ks(u):return "ks"
    if u.scheme=="https" and ((u.netloc in _BHOST and _BV.fullmatch(u.path))
                              or (u.netloc=="b23.tv" and _SHORT.fullmatch(u.path))):return "bili"
    return ""

def bili_url(url):
    for _ in range(4):
        u=web.parsed(url)
        if u.scheme!="https":break
        m=_BV.fullmatch(u.path)
        if u.netloc in _BHOST and m:
            parts=parse_qs(u.query,keep_blank_values=True).get("p",["1"])
            if len(parts)!=1 or not re.fullmatch(r"[1-9][0-9]{0,3}",parts[0]):
                raise Problem("B站分集编号不正确，请重新复制该集的链接。")
            return "https://www.bilibili.com/video/"+m[1]+"/"+("?p="+parts[0] if parts!=["1"] else "")
        if u.netloc!="b23.tv" or not _SHORT.fullmatch(u.path):break
        with httpx.stream("GET","https://b23.tv"+u.path,timeout=10,follow_redirects=False) as r:
            if not r.is_redirect or not r.headers.get("location"):break
            url=urljoin(url,r.headers["location"])
    raise Problem("这条 B站短链没有指向普通单条视频，请复制视频页面的网址。")

def _album(site_id,src):
    u=web.parsed(src)
    return u.scheme=="https" and u.port is None and u.hostname.endswith(
        {"douyin":(".douyinpic.com",),"ks":(".kwimgs.com",".yximgs.com"),"xhs":(".xhscdn.com",)}.get(site_id,()))

def album_file(source,src,stage,emit,name):
    if not _album(site(source),src) or not web._public(urlsplit(src).hostname):
        raise Problem("图集地址不属于该平台，请重新识别。")
    typ,_,item=web.receive(src,source,name,stage,emit,True)
    if typ!="file":raise Problem("来源未返回图片。")
    f=item[0]
    with f.open("rb") as data:prefix=data.read(32)
    if prefix.startswith(b"\xff\xd8\xff"):ext=".jpg"
    elif prefix.startswith(b"\x89PNG\r\n\x1a\n"):ext=".png"
    elif prefix.startswith(b"RIFF") and prefix[8:12]==b"WEBP":ext=".webp"
    elif prefix[4:12] in (b"ftypavif",b"ftypavis"):ext=".avif"
    elif prefix.startswith((b"GIF87a",b"GIF89a")):ext=".gif"
    else:raise Problem("图集未返回有效图片，请重新粘贴分享链接。")
    if f.suffix.lower()!=ext:f=f.rename(f.with_suffix(ext))
    return f

def parse(provider,link,emit):
    emit(f"正在识别{_LABELS[provider]}分享内容…")
    if provider=="bili":return bili_url(link),[]
    if provider=="ks":
        m=_desktop_ks(urlsplit(link))
        if m:link="https://v.m.chenzhongtech.com/fw/photo/"+m[1]
        items=ks_public.rows(link)
    elif provider=="douyin":items=douyin_public.rows(link)
    elif provider=="xhs":items=xhs_public.rows(link)
    elif provider=="mini":items=mini_public.rows(link)
    else:raise Problem("不支持的分享类型。")
    return link,items

def image_rows(provider,items):
    if not items or not all(i.get("kind")=="image" for i in items):
        return []
    if not all(_album(provider,i["url"]) for i in items):raise Problem("图片来源无效。")
    return [dict(i,route="album-image") for i in items]

def video(provider,target,items,stage,emit):
    if provider=="douyin":return douyin_public.fetch(target,stage,emit)
    if provider=="ks":return ks_public.fetch(target,stage,emit,items=items)
    if provider=="xhs" and len(items)==1 and items[0].get("kind")=="video":
        item=items[0]
        if not _album("xhs",item["url"]) or not web._public(urlsplit(item["url"]).hostname):
            raise Problem("小红书视频地址无效，请重新复制完整分享链接。")
        emit("正在保存小红书视频…")
        what,_,data=web.receive(item["url"],target,item["name"],stage,emit,True)
        if what!="file" or data[1]!="video":
            raise Problem("小红书未返回视频文件，请重新复制分享链接。")
        if item.get("size") and item["size"]!=data[0].stat().st_size:
            raise Problem("文件长度与小红书页面不一致，未保存。请重新复制分享链接。")
        return data[0]
    if provider=="mini" and len(items)==1:return mini_public.download(items[0]["url"],stage,emit)
    raise Problem("该分享未提供可保存的单条视频。")
