"""Douyin single public shares. Keep original URLs and watermarks. No account store."""
from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import re
import time
from urllib.parse import parse_qs, urljoin

import httpx

import resources as web
from resources import Problem

_PAGES = {"www.douyin.com", "douyin.com", "m.douyin.com", "www.iesdouyin.com",
          "iesdouyin.com", "v.douyin.com"}
_PATH = re.compile(r"/(?:share/)?(video|note|slides)/([0-9]{15,20})/?")
_SHORT = re.compile(r"/[a-zA-Z0-9_-]{4,64}/?")
_MOBILE = {"User-Agent": "VideoSave/5.0 (Mobile)", "Accept": "text/html"}
_UNAVAILABLE = "这条抖音作品未提供公开的下载文件，可能需要登录、验证或已失效。"


def _https(url):
    if not isinstance(url, str):
        raise Problem("请使用完整的抖音链接。")
    u = web.parsed(url)
    if u.scheme != "https" or u.port is not None or u.netloc.lower() != u.hostname:
        raise Problem("请使用完整的抖音 HTTPS 分享链接。")
    return u


def _target(url):
    u = _https(url)
    if u.hostname not in _PAGES:
        return None
    if u.hostname == "v.douyin.com":
        return ("short", u.path) if _SHORT.fullmatch(u.path) else None
    m = _PATH.fullmatch(u.path)
    if m:
        return ("note" if m[1] == "slides" else m[1], m[2])
    if u.hostname in ("www.douyin.com", "douyin.com") and u.path in ("", "/"):
        ids = parse_qs(u.query, keep_blank_values=True).get("modal_id", [])
        if len(ids) == 1 and re.fullmatch(r"[0-9]{15,20}", ids[0]):
            return "video", ids[0]
    return None


def match(url):
    try:
        return bool(_target(url))
    except (Problem, TypeError, ValueError):
        return False


def _share(client, url):
    for _ in range(4):
        target = _target(url)
        if not target:
            break
        kind, ident = target
        if kind != "short":
            return kind, ident
        # Strip tracking queries. Never follow a redirect to an unrelated host.
        short = "https://v.douyin.com" + ident
        with client.stream("GET", short) as resp:
            if not resp.is_redirect or not resp.headers.get("location"):
                break
            url = urljoin(short, resp.headers["location"])
    raise Problem("抖音短链接已失效或不是单条作品。请复制作品页网址。")


def _decode(html, ident):
    marker = re.search(r"window\._ROUTER_DATA\s*=\s*", html)
    if not marker:
        raise Problem(_UNAVAILABLE)
    try:
        data, _ = json.JSONDecoder().raw_decode(html, marker.end())
        for section in data["loaderData"].values():
            if not isinstance(section, dict):
                continue
            response = section.get("videoInfoRes") or {}
            if response.get("status_code", 0) != 0:
                continue
            for item in response.get("item_list") or []:
                if str(item.get("aweme_id")) != ident:
                    continue
                if (item.get("is_private") or item.get("prevent_download")
                        or item.get("allow_download", True) in (False, 0, "0")
                        or (item.get("video_control") or {}).get("allow_download", True) in (False, 0, "0")
                        or (item.get("status") or {}).get("is_delete")):
                    raise Problem(_UNAVAILABLE)
                return item
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        pass
    raise Problem(_UNAVAILABLE)


@lru_cache(maxsize=1)
def _page(url):
    # The helper is short lived. rows() and fetch() reuse a single public page.
    try:
        with httpx.Client(timeout=13, follow_redirects=False) as client:
            kind, ident = _share(client, url)
            share = f"https://www.iesdouyin.com/share/{kind}/{ident}/"
            with client.stream("GET", share, headers=_MOBILE) as resp:
                if resp.status_code != 200 or web.head_type(resp) not in web.HTML_TYPES:
                    raise Problem(_UNAVAILABLE)
                body = bytearray()
                for chunk in resp.iter_bytes(64 * 1024):
                    body.extend(chunk)
                    if len(body) > web.MAX_HTML:
                        raise Problem(_UNAVAILABLE)
                return _decode(body.decode("utf-8", "replace"), ident)
    except httpx.HTTPError as exc:
        raise Problem("连接抖音分享页失败，请稍后重试。") from exc


def _title(item):
    desc = str(item.get("desc") or "").split("#", 1)[0]
    return web.safe_name(desc.replace("/", "／").replace("\\", "／")).encode()[:110].decode("utf8", "ignore") or "抖音"


def _allowed(url, image=False):
    try:
        u = _https(url)
        if image:
            return u.hostname.endswith(".douyinpic.com")
        return (u.hostname == "aweme.snssdk.com" and u.path in ("/aweme/v1/playwm/", "/aweme/v1/play/")) or u.hostname.endswith(".douyinvod.com")
    except (Problem, ValueError, TypeError):
        return False


def rows(url):
    """Only the images in the matching note, no cover, avatar or background music."""
    item = _page(url)
    pics = item.get("images") or []
    if not pics:
        return []
    if not isinstance(pics, list):
        raise Problem(_UNAVAILABLE)
    out = []
    for number, pic in enumerate(pics[:web.MAX_ITEMS], 1):
        if not isinstance(pic, dict):
            continue
        urls = pic.get("download_url_list") or pic.get("url_list") or []
        source = next((u for u in urls if isinstance(u, str) and _allowed(u, True)), None)
        if not source:
            continue
        ext = Path(_https(source).path).suffix.lower()
        if ext not in (".jpeg", ".jpg", ".webp", ".png", ".avif"):
            continue
        def dimension(key):
            n = pic.get(key)
            return n if type(n) is int and 0 < n <= 100000 else None
        out.append(dict(url=source, kind="image", label="抖音图集",
                        name=f"{_title(item)} [{item['aweme_id']}] {number:02d}{ext}",
                        size=0, width=dimension("width"), height=dimension("height")))
    if not out:
        raise Problem(_UNAVAILABLE)
    return out


def fetch(url, stage: Path, emit) -> Path:
    emit("正在核对抖音公开作品…")
    item = _page(url)
    if item.get("images"):
        raise Problem("这是抖音图集，请在自动模式中选择图片。")
    video = item.get("video") or {}
    if not isinstance(video, dict) or not isinstance(video.get("play_addr"), dict):
        raise Problem(_UNAVAILABLE)
    sources = video["play_addr"].get("url_list") or []
    if not isinstance(sources, list):
        raise Problem(_UNAVAILABLE)
    media = next((u for u in sources if isinstance(u, str) and _allowed(u)), "")
    if not media:
        raise Problem(_UNAVAILABLE)
    target = stage / f"{_title(item)} [{item['aweme_id']}].mp4"
    try:
        with httpx.Client(timeout=25, follow_redirects=False, headers={"Accept-Encoding": "identity"}) as client:
            for _ in range(5):
                if not _allowed(media) or not web._public(_https(media).hostname):
                    raise Problem(_UNAVAILABLE)
                with client.stream("GET", media) as resp:
                    if resp.is_redirect and resp.headers.get("location"):
                        media = urljoin(media, resp.headers["location"])
                        continue
                    if resp.status_code != 200 or web.head_type(resp) not in ("video/mp4", "application/octet-stream"):
                        raise Problem(_UNAVAILABLE)
                    length = web.size_of(resp)
                    emit("正在下载抖音视频…")
                    last = 0
                    with target.open("xb") as output:
                        for chunk in resp.iter_bytes(128 * 1024):
                            output.write(chunk)
                            if time.monotonic() - last >= 0.5:
                                last = time.monotonic()
                                progress = f"  ·  {output.tell() * 100 / length:.1f}%" if length else ""
                                emit(f"正在下载抖音视频  {output.tell()/1e6:.1f} MB{progress}")
                        if output.tell() < 16 or (length and output.tell() != length):
                            raise Problem("抖音视频未完整下载，请重试。")
                    with target.open("rb") as f:
                        if f.read(8)[4:] != b"ftyp":
                            raise Problem("抖音没有返回 MP4 视频文件。")
                    return target
    except httpx.HTTPError as exc:
        raise Problem("下载抖音视频时连接中断，请重试。") from exc
    raise Problem(_UNAVAILABLE)
