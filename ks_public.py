"""Anonymous single-work Kuaishou share pages. No account, player emulation or API calls."""
from __future__ import annotations

import json
from pathlib import Path
import re
import time
from urllib.parse import parse_qs, urljoin, urlsplit

import httpx

from resources import Problem, MAX_HTML, clean_text, head_type, safe_name, _public

_SHORT = re.compile(r"/[A-Za-z0-9_-]{4,32}/?")
_PAGE = re.compile(r"/fw/(?:photo|long-video)/([a-zA-Z0-9_-]{8,40})/?")
_MOBILE = re.compile(r"(?:v|kph[a-z0-9]{5})\.m\.chenzhongtech\.com")
_CDN = re.compile(r"[a-z0-9-]{1,48}\.a\.(?:kwimgs|yximgs)\.com")
_ATLAS = re.compile(r"/ufile/atlas/[A-Za-z0-9_=-]{1,240}\.(?:jpg|png|webp)")
_MOVIE = re.compile(r"/upic/(?:[0-9]{1,4}/){4}[a-zA-Z0-9_=-]{1,450}\.mp4")
_BAD = re.compile(r"[\x00-\x20\x7f\\]")
_NO_WORK = "快手分享页没有提供可保存的公开作品，请从快手重新复制分享链接。"


def _route(url):
    if not isinstance(url, str) or len(url) > 8192 or _BAD.search(url):
        return None
    try:
        u = urlsplit(url)
    except ValueError:
        return None
    if u.scheme != "https":
        return None
    host = u.netloc.lower()
    if host == "v.kuaishou.com" and _SHORT.fullmatch(u.path):
        return ""
    hit = _PAGE.fullmatch(u.path)
    if hit and _MOBILE.fullmatch(host):
        return hit[1]
    return None


def match(url):
    return _route(url) is not None


def _read(url):
    # Follow only normal redirects to a matching first-party share route.
    with httpx.Client(timeout=10, follow_redirects=False) as client:
        for _ in range(4):
            ident = _route(url)
            if ident is None or not _public(urlsplit(url).hostname):
                raise Problem("快手分享地址无效或跳转到其他网站。")
            with client.stream("GET", url) as response:
                if response.is_redirect and response.headers.get("location"):
                    url = urljoin(url, response.headers["location"])
                    continue
                if (response.status_code != 200 or not ident
                        or head_type(response) not in ("text/html", "application/xhtml+xml")):
                    raise Problem(_NO_WORK)
                data = bytearray()
                for chunk in response.iter_bytes(chunk_size=32768):
                    data.extend(chunk)
                    if len(data) > MAX_HTML:
                        raise Problem("快手分享页过大，已停止处理。")
                return data.decode("utf-8", "replace"), ident
    raise Problem(_NO_WORK)


def _video(url):
    if not isinstance(url, str) or len(url) > 4096 or _BAD.search(url):
        return False
    try:
        u = urlsplit(url)
    except ValueError:
        return False
    return bool(u.scheme == "https" and not u.fragment and _CDN.fullmatch(u.netloc.lower())
                and _MOVIE.fullmatch(u.path))


def _number(value):
    return value if type(value) is int and 0 < value < 100000 else 0


def _parse(html, ident):
    hit = re.search(r"<script(?:\s[^>]*)?>\s*window\.INIT_STATE\s*=\s*", html)
    if not hit:
        raise Problem(_NO_WORK)
    state = json.JSONDecoder().raw_decode(html, hit.end())[0]
    if not isinstance(state, dict):
        raise Problem(_NO_WORK)
    for entry in state.values():
        if not isinstance(entry, dict) or entry.get("result") != 1:
            continue
        photo = entry.get("photo")
        if not isinstance(photo, dict) or photo.get("photoStatus") != 0:
            continue
        share = photo.get("share_info")
        if not isinstance(share, str) or parse_qs(share).get("photoId") != [ident]:
            continue
        if any(photo.get(flag) in (True, "1", "true") for flag in ("private", "isPrivate", "disableDownload",
                                                    "downloadDisabled", "paid", "isPay")) or any(
                photo.get(flag) in (False, "0", "false") for flag in ("allowDownload", "canDownload")):
            raise Problem("此快手作品不允许公开下载。")
        caption = photo.get("caption")
        title = clean_text(caption).replace("#", "＃")[:40] if isinstance(caption, str) else ""
        name = safe_name((title or "快手作品").replace("/", "／").replace("\\", "＼"))
        if photo.get("photoType") == "VIDEO":
            streams = photo.get("mainMvUrls")
            if not isinstance(streams, list):
                break
            for item in streams:
                if isinstance(item, dict) and _video(item.get("url")):
                    return [dict(url=item["url"], kind="video", route="file", size=0,
                                 name=safe_name(f"{name} [{ident}].mp4"), label="快手 · 公开作品",
                                 width=_number(photo.get("width")), height=_number(photo.get("height")))]
        elif photo.get("photoType") == "HORIZONTAL_ATLAS":
            atlas = entry.get("atlas")
            if not isinstance(atlas, dict):
                break
            hosts, paths, sizes = (atlas.get(k) for k in ("cdn", "list", "size"))
            if not isinstance(hosts, list) or not isinstance(paths, list):
                break
            host = next((v for v in hosts if isinstance(v, str) and _CDN.fullmatch(v)), None)
            if not host:
                break
            result, seen = [], set()
            for i, path in enumerate(paths[:120]):
                if not isinstance(path, str) or not _ATLAS.fullmatch(path) or path in seen:
                    continue
                seen.add(path)
                size = sizes[i] if isinstance(sizes, list) and i < len(sizes) and isinstance(sizes[i], dict) else {}
                result.append(dict(url=f"https://{host}{path}", kind="image", route="file", size=0,
                                   name=safe_name(f"{name} [{ident}] {i+1:02}{Path(path).suffix}"),
                                   label=f"快手图集 · 第 {i+1} 张",
                                   width=_number(size.get("w")), height=_number(size.get("h"))))
            if result:
                return result
        break
    raise Problem(_NO_WORK)


def rows(url):
    try:
        return _parse(*_read(url))
    except (ValueError, RecursionError, UnicodeError):
        raise Problem(_NO_WORK) from None
    except httpx.HTTPError:
        raise Problem("连接快手分享页失败，请稍后重试。") from None


def fetch(url, stage: Path, emit, *, items=None):
    if not match(url):
        raise Problem(_NO_WORK)
    found = rows(url) if items is None else items
    if len(found) != 1 or found[0]["kind"] != "video":
        raise Problem("这是快手图集，请使用自动模式选择图片。")
    row = found[0]
    target = row["url"]
    if not _video(target) or not _public(urlsplit(target).hostname):
        raise Problem(_NO_WORK)
    out = Path(stage) / safe_name(row["name"])
    emit("正在下载快手视频…")
    try:
        with httpx.stream("GET", target, timeout=20, follow_redirects=False,
                          headers={"Accept-Encoding":"identity"}) as response:
            if response.status_code != 200 or head_type(response) not in ("video/mp4", "application/octet-stream"):
                raise Problem("快手未提供可用的 MP4，请重新复制分享链接。")
            expected = response.headers.get("content-length", "")
            total = int(expected) if expected.isdigit() and len(expected) < 19 else 0
            count, updated = 0, 0.0
            with out.open("xb") as stream:
                for chunk in response.iter_bytes(chunk_size=65536):
                    if count == 0 and chunk[4:8] != b"ftyp":
                        raise Problem("快手返回了无效的视频文件。")
                    stream.write(chunk)
                    count += len(chunk)
                    if time.monotonic() - updated > 0.4:
                        updated = time.monotonic()
                        rate = f"  ·  {count*100/total:.1f}%" if total else ""
                        emit(f"正在下载快手视频  {count/1e6:.1f} MB{rate}")
            if not count or total and total != count:
                raise Problem("快手视频不完整，请重试。")
    except httpx.HTTPError:
        raise Problem("快手视频下载中断，请稍后重试。") from None
    # Caller validates the resulting file with ffprobe before publication.
    return out
