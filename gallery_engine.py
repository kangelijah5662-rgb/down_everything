"""Bounded public image discovery. Never start downloads or follow queued jobs."""
from pathlib import Path
import re
import sys
from urllib.parse import parse_qs, quote, unquote, urlsplit

from page_items import guess_kind
from resources import Problem, safe_name, url_name


GALLERY = Path.home() / ".local/share/down-everything/5.2/bin/gallery-dl"
MAX_IMAGES = 40

# Exact page hosts, complete single-item path patterns and first-party media CDNs.
# A site extractor may also support all works by a user. Never pass those URLs.
_SITES = (
    (("commons.wikimedia.org",), r"/wiki/File:[^/|#?]+", ("upload.wikimedia.org",)),
    (("imgur.com", "www.imgur.com", "m.imgur.com"),
     r"/(?!(?:about|gallery|privacy|terms|upload|search)$)(?:(?:a|gallery)/(?:[\w-]+-)?)?(?:[a-zA-Z0-9]{5}|[a-zA-Z0-9]{7})",
     ("i.imgur.com",)),
    (("www.flickr.com", "flickr.com", "m.flickr.com"),
     r"/photos/[\w@.-]+/(?:(?:albums|sets)/[0-9]+|[0-9]+(?:/in/[\w@-]+)?)", ("staticflickr.com",)),
    (("www.reddit.com", "reddit.com", "old.reddit.com"),
     r"/(?:gallery/[a-z0-9]{4,12}|(?:r/\w+/)?comments/[a-z0-9]{4,12}(?:/[\w-]+)?)",
     ("i.redd.it", "preview.redd.it", "i.imgur.com")),
    (("www.pixiv.net", "pixiv.net"), r"/(?:en/)?artworks/[0-9]+", ("i.pximg.net",)),
    (("www.artstation.com", "artstation.com"), r"/artwork/[a-zA-Z0-9]+", ("artstation.com",)),
    (("www.behance.net", "behance.net"), r"/gallery/[0-9]+(?:/[\w.-]+)?", ("behance.net",)),
    (("www.pexels.com", "pexels.com"), r"/photo/(?:[\w-]+-)?[0-9]+", ("images.pexels.com",)),
    (("unsplash.com",), r"/photos/[\w-]+", ("images.unsplash.com",)),
    (("500px.com",), r"/photo/[0-9]+(?:/[\w.-]+)?", ("500px.org", "500px.com")),
    (("www.pinterest.com", "pinterest.com"), r"/pin/(?:[\w-]+--)?[0-9]+", ("i.pinimg.com",)),
    (("www.instagram.com", "instagram.com"), r"/p/[a-zA-Z0-9_-]+", ("cdninstagram.com", "fbcdn.net")),
    (("www.weibo.com", "weibo.com"), r"/(?:[0-9]+/[a-zA-Z0-9]+|detail/[0-9]+)", ("sinaimg.cn",)),
    (("twitter.com", "www.twitter.com", "x.com", "www.x.com"),
     r"/[a-zA-Z0-9_]+/status/[0-9]+(?:/photo/[1-4])?", ("pbs.twimg.com",)),
)
_RULES = {host: (hosts[0], re.compile(path), cdns) for hosts, path, cdns in _SITES for host in hosts}


def _target(link):
    if not isinstance(link, str) or len(link) > 8192 or re.search(r"[\s\\\x00-\x1f\x7f]", link):
        return None
    try:
        u = urlsplit(link)
        rule = _RULES.get(u.netloc.lower())
        if not rule or u.scheme not in ("http", "https"):
            return None
        host, pattern, cdns = rule
        path = unquote(u.path.removesuffix("/"), errors="strict")
        if (not pattern.fullmatch(path) or re.search(r"[\\|?%#\x00-\x1f\x7f]", path)
                or any(part in (".", "..") for part in path.split("/"))):
            return None
        # Share tracking parameters, private access strings, etc. are not needed.
        url = "https://" + host + quote(path, safe="/:@-_.")
        return url, cdns, 1 if host == "commons.wikimedia.org" else MAX_IMAGES
    except (ValueError, UnicodeError):
        return None


def supports(link):
    return _target(link) is not None


def _image(url, cdns):
    if len(url) > 12000 or re.search(r"[\s\\\x00-\x1f\x7f]", url):
        return None
    try:
        u = urlsplit(url)
        if (u.scheme != "https" or not u.path or not re.fullmatch(r"[a-zA-Z0-9.-]+", u.netloc)
                or not any(u.hostname == h or u.hostname.endswith("." + h) for h in cdns)):
            return None
        name = safe_name(url_name(url))
        if guess_kind(name) != "image":
            # Some CDNs specify the format in the query or use a bare asset ID.
            fmt = parse_qs(u.query, max_num_fields=100)
            ext = (fmt.get("format") or fmt.get("fm") or [""])[0].lower()
            if ext in ("jpg", "jpeg", "gif", "png", "webp", "avif"):
                name = f"{name}.{ext}"
            elif not (u.hostname == "images.unsplash.com" and u.path.startswith("/photo-")):
                return None
        return dict(url=u._replace(fragment="").geturl(), kind="image", name=name, label="图集图片")
    except (ValueError, UnicodeError):
        return None


def discover(link, execute):
    target = _target(link)
    if not target:
        return []
    page, cdns, limit = target
    # -g lists links without resolving intermediary pages. Isolate the cache as
    # well as the config, since a normal gallery-dl cache can contain sessions.
    args = [sys.executable, "-I", "-X", "utf8", "-B", "-m", "gallery_dl"] if sys.platform == "win32" else [str(GALLERY)]
    args += ["--config-ignore", "--cache-file", ":memory:", "--no-input",
            "--get-urls", "--no-download", "--http-timeout", "6", "--retries", "0",
            "--range", f"1-{limit}", "--", page]
    try:
        rc, output, _ = execute(args, timeout=14)
    except (Problem, OSError, TimeoutError):
        return []
    if rc or not output:
        return []
    found = {}
    for line in output.splitlines():
        row = _image(line.strip(), cdns)
        if row:
            found.setdefault(row["url"], row)
            if len(found) >= limit:
                break
    return list(found.values())
