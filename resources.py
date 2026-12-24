"""Web page inspection and streaming downloads for down_everything."""
from __future__ import annotations

import contextlib
import email.message
import functools
import ipaddress
import mimetypes
import os
from pathlib import Path
import re
import socket
import unicodedata
from urllib.parse import urljoin, urlsplit, unquote, urldefrag

import httpx

from page_items import collect, guess_kind

KINDS = ["video", "audio", "image", "document", "other"]
HTML_TYPES = {"text/html", "application/xhtml+xml"}
MANIFEST = {"application/x-mpegurl", "application/vnd.apple.mpegurl", "audio/mpegurl",
            "audio/x-mpegurl", "application/dash+xml"}
TYPES = {
    "image/jpeg": ".jpg", "image/svg+xml": ".svg", "image/avif": ".avif",
    "audio/mp4": ".m4a", "audio/mpeg": ".mp3", "audio/x-wav": ".wav",
    "audio/wav": ".wav", "audio/ogg": ".ogg", "audio/flac": ".flac",
    "video/quicktime": ".mov", "video/mp4": ".mp4", "video/webm": ".webm",
    "application/gzip": ".gz", "application/x-zip-compressed": ".zip", "text/plain": ".txt",
    "application/octet-stream": "", "binary/octet-stream": "", "application/zip": ".zip",
}
HEADER = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36",
          "Accept": "*/*", "Accept-Encoding": "identity"}
MAX_HTML = 5 * 1024 * 1024
MAX_ITEMS = 400

class Problem(Exception):
    pass

def parsed(url):
    try:
        u = urlsplit(url)
        if (u.scheme in ("http", "https") and u.hostname and u.username is None and
            u.port != 0 and len(url) <= 16384 and not re.search(r'[\s%\\]', u.netloc)
            and not re.search(r'[\x00-\x1f\x7f]', url)):
            return u
    except (ValueError, UnicodeError):
        pass
    raise Problem("请检查网址，仅支持不带账号和密码的 HTTP 或 HTTPS 链接。")

@functools.lru_cache(maxsize=256)
def _public(host):
    try:
        records = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        return bool(records) and all(ipaddress.ip_address(r[4][0]).is_global for r in records)
    except (OSError, ValueError, UnicodeError):
        return False

def authority(u):
    return (u.hostname, u.port or (443 if u.scheme == "https" else 80))

def allowed_target(url, origin_url):
    try:
        u, origin = parsed(url), parsed(origin_url)
        return authority(u) == authority(origin) or _public(u.hostname)
    except Problem:
        return False

def head_type(resp):
    return resp.headers.get("content-type", "").partition(";")[0].strip().lower()

def disposition(resp):
    raw = resp.headers.get("content-disposition", "")
    if not raw:
        return ""
    named = re.search(r"(?:^|;)\s*filename\*\s*=\s*\"?([^']*)'[^']*'([^\";]*)", raw, re.I)
    if named:
        try:
            return unquote(named.group(2), encoding=named.group(1) or "utf-8")
        except (UnicodeError, LookupError):
            pass
    try:
        m = email.message.Message()
        m["Content-Disposition"] = raw
        return m.get_filename() or ""
    except (ValueError, TypeError, UnicodeError):
        return ""

def clean_text(text):
    return " ".join("".join(c for c in (text or "") if unicodedata.category(c)[0] != "C").split())

def safe_name(name):
    name = clean_text(re.split(r"[/\\]", name)[-1]).strip(" .")
    name = re.sub(r'[:<>|?*"]', "_", name)
    # Reject Windows device names even with an extension or spaces before a dot.
    if os.name == "nt" and os.path.isreserved(name):
        name = "_" + name
    if len(name.encode()) > 200:
        ext = Path(name).suffix[:20]
        name = Path(name).stem.encode()[:120].decode("utf-8", "ignore") + ext
    return name or "下载文件"

def url_name(url):
    return unquote(urlsplit(url).path.rsplit("/", 1)[-1])

def extension(mime):
    if mime in TYPES:
        return TYPES[mime]
    return mimetypes.guess_extension(mime, strict=False) or ""

def infer_kind(mime, name, fallback=""):
    family = mime.partition("/")[0]
    if mime in ("application/ogg","audio/ogg","video/ogg") and fallback in ("audio","video"):
        return fallback
    if family in KINDS[:3]:
        return family
    by_name = guess_kind(name)
    if by_name:
        return by_name
    return guess_kind("x" + extension(mime)) or fallback or "other"

def filename(url, header="", suggested="", mime="", fallback=""):
    name = safe_name(header or suggested or url_name(url) or fallback or "下载文件")
    ext = extension(mime)
    if not Path(name).suffix or (ext and not guess_kind(name) and guess_kind("x"+ext)):
        name += ext or Path(url_name(url)).suffix[:14]
    elif ext and mime.startswith(("audio/", "image/", "video/")) and infer_kind(mime, name) != guess_kind(name):
        name = Path(name).stem + ext
    return safe_name(name)

def is_web(data, mime):
    start = data[:4096].lstrip(b"\xef\xbb\xbf \t\r\n")
    return mime in HTML_TYPES or bool(re.match(
        br"(?is)^(?:(?:<\?xml.*?\?>|<!--.*?-->)\s*)*<(?:!doctype\s+html|html|head|body|script|title|meta|frameset)(?:\s|/?>)", start))

def size_of(resp):
    n = resp.headers.get("content-length", "")
    return int(n) if (n.isdigit() and len(n) < 19 and resp.headers.get("content-encoding", "identity") == "identity") else 0

@contextlib.contextmanager
def opened(url, source="", method="GET", timeout=22, *, transfer=None):
    ref = parsed(source) if source else None
    with httpx.Client(headers=HEADER, timeout=timeout, follow_redirects=False) as client:
        for _ in range(9):
            u = parsed(url)
            if source and not allowed_target(url, source):
                raise Problem("网页中的地址指向了其他本地服务，已跳过。")
            headers = {}
            if transfer:
                headers.update(transfer.headers(url))
            if ref and (u.scheme == "https" or ref.scheme == "http"):
                headers["Referer"] = f"{ref.scheme}://{ref.netloc}/"
            with client.stream(method, url, headers=headers) as resp:
                if resp.is_redirect and resp.headers.get("location"):
                    source = source or str(resp.url)
                    url = urljoin(str(resp.url), resp.headers["location"])
                    if transfer and u.scheme == "https" and parsed(url).scheme != "https":
                        raise Problem("下载地址跳转到了不安全的连接，已停止。")
                    continue
                if transfer:
                    transfer.check_status(resp, "Range" in headers)
                if resp.status_code==429:
                    raise Problem("来源网站暂时限制了请求次数，请稍后重试。")
                if resp.status_code in (401, 403):
                    raise Problem("网站拒绝访问，请确认链接有效且允许下载。")
                if resp.status_code >= 400 or resp.status_code not in (200,206):
                    raise Problem(f"网站返回 {resp.status_code}，请检查链接是否失效或需要登录。")
                if resp.status_code == 206 and not transfer:
                    cr = re.fullmatch(r"bytes 0-(\d+)/(\d+)",resp.headers.get("content-range",""))
                    if not cr or int(cr[1])+1 != int(cr[2]):
                        raise Problem("网站只返回了部分文件，请换用完整的下载链接。")
                yield resp
                return
        raise Problem("网页跳转次数过多，请检查网址。")

def inspect_headers(row, source):
    # Only ask for metadata on ambiguous links. Never pre-download the linked files.
    try:
        with opened(row["url"], source, "HEAD", 2.5) as resp:
            mime = head_type(resp)
            if mime in HTML_TYPES and row["kind"]=="other" and not guess_kind(row["name"]):
                row["_skip"] = True
            if mime in HTML_TYPES or mime in MANIFEST:
                return
            row["size"] = size_of(resp) or row.get("size", 0)
            if mime in ("video/ogg","audio/ogg","application/ogg") and row.get("kind") in ("video","audio"):
                mime=row["kind"]+"/ogg"
            row["name"] = filename(str(resp.url), disposition(resp), row.get("name"), mime)
            row["kind"] = infer_kind(mime, row["name"], row["kind"])
    except Exception:
        pass

def decode_page(data, resp):
    encoding = resp.charset_encoding
    if not encoding:
        match = re.search(br'''(?i)charset\s*=\s*["']?([a-z0-9._-]+)''', data[:8192])
        encoding = match.group(1).decode("ascii") if match else "utf-8"
    try:
        if encoding.lower() in ("gb2312", "gbk"):
            encoding = "gb18030"
        return data.decode(encoding, "replace")
    except (ValueError, LookupError, UnicodeError):
        return data.decode("utf-8","replace")

def combine(candidates, source, metadata=True):
    from concurrent.futures import ThreadPoolExecutor
    rows = {}
    for item in candidates:
        try:
            url = urldefrag(item["url"])[0]
            parsed(url)
            if url == urldefrag(source)[0] or len(url) > 12000:
                continue
        except (ValueError, KeyError, Problem):
            continue
        if url not in rows and len(rows) >= 1500:
            continue
        row = rows.setdefault(url, {"url":url})
        for key in ("name", "label", "kind", "width", "height", "thumb", "size"):
            if item.get(key) and not row.get(key):
                row[key] = item[key]
    ambiguous = []
    for row in rows.values():
        row["name"] = safe_name(row.get("name") or url_name(row["url"]) or row.get("label") or "下载文件")
        row["label"] = clean_text(row.get("label"))[:120]
        row["kind"] = row.get("kind") or guess_kind(row["url"]) or guess_kind(row["name"]) or "other"
        if row["kind"] not in KINDS:
            row["kind"] = "other"
        if len(ambiguous)<10 and not row.get("size") and (not guess_kind(row["name"]) or len(rows)<=16):
            ambiguous.append(row)
    if metadata and ambiguous:
        with ThreadPoolExecutor(max_workers=10) as pool:
            list(pool.map(lambda r: inspect_headers(r,source), ambiguous))
    order = ["video", "audio", "document", "other", "image"]
    return sorted((r for r in rows.values() if not r.get("_skip")),key=lambda x: order.index(x["kind"]))

def receive(url, source, suggested, stage, emit, force=False):
    """Keep the first GET for page detection and for the initial file bytes."""
    from resume_engine import Transfer
    parsed(url)
    transfer=Transfer(url,stage,emit)
    return transfer.run(source,lambda resp:_consume(resp,source,suggested,stage,force,transfer))

def _consume(resp, source, suggested, stage, force, transfer):
    url = str(resp.url)
    mime = head_type(resp)
    chunks = resp.iter_bytes()
    prefix = bytearray()
    if transfer.offset:
        # The new response starts in the middle of a file, never sniff its tail
        # as if it were the beginning of a page or a media manifest.
        prefix.extend(transfer.prefix())
    else:
        try:
            for chunk in chunks:
                prefix.extend(chunk)
                if len(prefix) >= 4096:
                    break
        except (httpx.TransportError, SystemExit):
            if (prefix and not is_web(prefix,mime) and mime not in MANIFEST
                    and mime not in ("application/rss+xml","application/atom+xml","application/json","text/json")
                    and not prefix.lstrip().startswith((b"#EXTM3U",b"<"))):
                transfer.keep_prefix(prefix)
            raise
    if not prefix:
        raise Problem("网站返回了空文件，未保存。")
    if (not transfer.offset and not source and not force and not disposition(resp)
        and (mime in ("application/rss+xml","application/atom+xml") or
             re.search(br"(?i)<(?:rss|feed|rdf:rdf)(?:\s|>)",prefix[:4096]))
        and mime not in HTML_TYPES):
        import feed_engine
        for chunk in chunks:
            prefix.extend(chunk)
            if len(prefix)>feed_engine.MAX_BYTES:
                break
        if len(prefix)<=feed_engine.MAX_BYTES:
            attachments=feed_engine.collect(url,bytes(prefix))
            if attachments:return "feed",url,attachments
    if is_web(prefix, mime):
        if transfer.offset or source or force:
            raise Problem("链接返回了网页，可能需要登录或已过期。请选择其他文件。")
        for chunk in chunks:
            if len(prefix) >= MAX_HTML:
                break
            prefix.extend(chunk)
        return "page", url, decode_page(prefix[:MAX_HTML],resp)
    if (mime in MANIFEST or prefix.lstrip().startswith(b"#EXTM3U") or
        re.search(br"<MPD(?:\s|>)",prefix[:512]) and mime in ("text/xml","application/xml")):
        return "stream", url, None
    if prefix.startswith(b"OggS"):
        if b"theora" in prefix:
            mime="video/ogg"
        elif any(mark in prefix for mark in (b"vorbis",b"OpusHead",b"FLAC",b"Speex   ")):
            mime="audio/ogg"
    elif prefix.startswith(b"%PDF-"):
        mime = "application/pdf"
    elif prefix.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    elif prefix.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    elif prefix.startswith(b"ID3"):
        mime = "audio/mpeg"
    elif prefix[4:8] == b"ftyp" and not mime.startswith(("video/", "audio/", "image/")):
        mime = "audio/mp4" if prefix[8:11] == b"M4A" else "video/mp4"
    if mime in ("application/json", "text/json") and not disposition(resp) and guess_kind(suggested or url) in KINDS[:4]:
        raise Problem("服务器只返回了提示信息，请检查下载权限或链接有效期。")
    name = filename(url, disposition(resp), suggested, mime)
    path = stage / name
    transfer.write(path,prefix,chunks)
    return "file", url, (path, infer_kind(mime,name))
