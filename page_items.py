"""Discover file candidates from one HTML document, without network access.

Types and names are suggestions only. The downloader must validate the response
and choose a safe filename before writing anything.
"""
from html.parser import HTMLParser
import json
import re
from urllib.parse import parse_qsl, quote, unquote, urljoin, urlsplit, urlunsplit


_KINDS = {
    "video": "mp4 m4v mov mkv mpg mpeg webm flv avi wmv 3gp 3gpp ogv m2ts mts ts vob rm rmvb m3u8 mpd",
    "audio": "mp3 m4a m4b wav wave aac flac aiff aif ogg oga opus wma amr ape alac mid midi caf au ac3 mka",
    "image": "png apng jpg jpeg jpe jfif gif webp avif heic heif bmp svg svgz tiff tif jxl dng psd",
    "document": (
        "pdf doc docx dot dotx docm rtf odt ods odp xls xlsx xlsm xlsb ppt pptx pptm pps ppsx "
        "epub mobi azw3 djvu pages numbers key wps et dps md markdown csv tsv txt tex srt vtt ass"
    ),
    "other": "zip 7z rar tar gz tgz bz2 tbz2 xz txz zst cab iso json xml ics vcf torrent",
}
_EXT = {ext: kind for kind, group in _KINDS.items() for ext in group.split()}
_META = {
    "og:" + kind + suffix: kind
    for kind in ("video", "audio", "image")
    for suffix in ("", ":url", ":secure_url")
}
_META.update({"twitter:image": "image", "twitter:image:src": "image",
              "twitter:player:stream": "video", "thumbnailurl": "image", "image": "image"})
_IGNORED = re.compile(r"\.(?:html?|xhtml|m?js|css|woff2?|ttf|eot|ico)$", re.I)
_DOWNLOAD = re.compile(r"^(?:下载|免费下载|点击下载|立即下载|download\b|save file\b)", re.I)
_FILENAME = re.compile(r"(?:^|[;\s])filename\*?=(?:utf-8'')?\"?([^\";]+)", re.I)


def _file_kind(path):
    _, dot, ext = path.rsplit("/", 1)[-1].rpartition(".")
    return _EXT.get(ext.lower(), "") if dot else ""


def guess_kind(url: str) -> str:
    """Return a category for a known extension or an empty string."""
    try:
        parsed = urlsplit(url)
        kind = _file_kind(unquote(parsed.path))
        if kind or not parsed.query:
            return kind
        for key, val in parse_qsl(parsed.query, max_num_fields=128):
            key = key.lower()
            if key == "response-content-disposition":
                match = _FILENAME.search(val)
                if match:
                    val = unquote(match.group(1))
            elif key not in ("file", "filename", "name", "download", "attachment", "filepath"):
                continue
            kind = _file_kind(val)
            if kind:
                return kind
    except (ValueError, UnicodeError):
        pass
    return ""


def _absolute(base, raw):
    raw = raw.strip()
    if not raw or raw.startswith("#") or len(raw) > 12000 or re.search(r"[\x00-\x1f\\\x7f]", raw):
        return ""
    try:
        u = urlsplit(urljoin(base, raw))
        if (u.scheme not in ("http", "https") or not u.hostname or u.username is not None
                or u.port == 0 or re.search(r'[\s<>"%]', u.netloc)):
            return ""
        host = u.netloc
        if not host.isascii():
            host = u.hostname.encode("idna").decode("ascii")
            if u.port:
                host += f":{u.port}"
        safe = "/:@!$&'()*+,;=-._~%"
        return urlunsplit((u.scheme, host, quote(u.path, safe=safe), quote(u.query, safe=safe+"?"), ""))
    except (ValueError, UnicodeError):
        return ""


def _mime(value):
    mime = value.lower().split(";", 1)[0].strip()
    prefix = mime.partition("/")[0]
    if prefix in ("audio", "video", "image"):
        return prefix
    if mime in ("application/dash+xml", "application/vnd.apple.mpegurl", "application/x-mpegurl"):
        return "video"
    if mime in ("application/zip", "application/x-7z-compressed", "application/x-rar-compressed"):
        return "other"
    if (mime in ("text/plain", "text/csv", "application/pdf", "application/msword", "application/epub+zip")
            or mime.startswith(("application/vnd.ms-", "application/vnd.openxmlformats-", "application/vnd.oasis."))):
        return "document"
    return ""


def _srcset(value):
    # Commas can occur inside data URLs and image-CDN transformations.
    for match in re.finditer(r"[^,\s]\S*", value):
        token = match[0]
        if not re.fullmatch(r"(?:[0-9.]+[xwh]),?", token):
            yield token.rstrip(",")


class _Collector(HTMLParser):
    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.has_base = False
        self.entries = []
        self.anchor = None
        self.media = ""
        self.in_ld = False
        self.in_script = False

    def add(self, raw, kind="", label="", name="", explicit=False):
        if not isinstance(raw, str) or not raw or len(raw) > 12000 or len(self.entries) >= 4096:
            return
        row = dict(url=raw, kind=kind, name=name, label=label[:240])
        self.entries.append((row, explicit))
        return row

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        mime = _mime(a.get("type", ""))
        label = a.get("alt") or a.get("aria-label") or a.get("title", "")
        if tag == "script":
            self.in_script = True
            self.in_ld = a.get("type", "").lower().split(";", 1)[0].strip() == "application/ld+json"
        elif tag == "base" and not self.has_base and "href" in a:
            self.base = _absolute(self.base, a["href"]) or self.base
            self.has_base = True
        elif tag in ("a", "area"):
            name = a.get("download", "").replace("\\", "/").rsplit("/", 1)[-1].strip()
            row = self.add(a.get("href"), mime, label, name, "download" in a)
            if tag == "a":
                self.anchor = None if label else row
        elif tag in ("video", "audio", "picture", "source", "img"):
            if tag in ("video", "audio", "picture"):
                self.media = "image" if tag == "picture" else tag
            if tag == "video":
                self.add(a.get("poster"), "image", label)
            if tag == "img" and any(a.get(d, "").strip() in ("0", "1", "1px") for d in ("height", "width")):
                return
            hint = "image" if tag == "img" else (mime or self.media)
            for key in ("src", "data-src", "data-original", "data-lazy-src", "data-url", "data-actualsrc"):
                self.add(a.get(key), hint, label)
            for key in ("srcset", "data-srcset", "data-lazy-srcset"):
                for src in _srcset(a.get(key, "")):
                    self.add(src, "image", label)
        elif tag in ("track", "embed", "object", "iframe"):
            self.add(a.get("data" if tag == "object" else "src"), mime, a.get("label", label))
        elif tag == "meta":
            key = (a.get("property") or a.get("name") or a.get("itemprop", "")).lower()
            if key in _META or key == "contenturl":
                self.add(a.get("content"), _META.get(key, ""), label)
        elif tag == "link":
            rel = a.get("rel", "").lower().split()
            hint = a.get("as", "").lower()
            if "image_src" in rel:
                self.add(a.get("href"), "image")
            elif "preload" in rel and hint in ("image", "audio", "video"):
                self.add(a.get("href"), hint)
            elif "alternate" in rel and mime:
                self.add(a.get("href"), mime)
        if "style" in a:
            for m in re.finditer(r"""background(?:-image)?\s*:\s*url\(\s*["']?([^"')]+)""", a["style"], re.I):
                self.add(m.group(1), "image", label)

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_ld = self.in_script = False
        elif tag in ("video", "audio", "picture"):
            self.media = ""
        elif tag == "a":
            self.anchor = None

    def handle_data(self, text):
        if self.in_ld and len(text) <= 1_000_000:
            try:
                self._ld(json.loads(text), 0)
            except (ValueError, RecursionError):
                pass
        elif not self.in_script and self.anchor and len(self.anchor["label"]) < 240:
            self.anchor["label"] += " " + text[:240]

    def _ld(self, obj, depth):
        if depth > 24:
            return
        if isinstance(obj, list):
            for entry in obj:
                self._ld(entry, depth + 1)
        elif isinstance(obj, dict):
            title = obj.get("name")
            title = title.encode("utf-8", "replace").decode() if isinstance(title, str) else ""
            kind = {"videoobject": "video", "audioobject": "audio", "imageobject": "image"}.get(
                str(obj.get("@type", "")).rsplit("/", 1)[-1].lower(), "")
            for k in ("contentUrl", "thumbnailUrl", "image", "url"):
                val = obj.get(k)
                hint = "image" if k in ("image", "thumbnailUrl") else kind
                if k == "url" and not kind:
                    continue
                for item in (val if isinstance(val, list) else [val]):
                    if k != "url" or kind == "image" or (isinstance(item, str) and guess_kind(item)):
                        self.add(item, hint, title, explicit=(k == "contentUrl"))
            for val in obj.values():
                if isinstance(val, (list, dict)):
                    self._ld(val, depth + 1)


def collect(html: str, base: str) -> list[dict]:
    """Resolve, classify and deduplicate discoverable resources in document order."""
    parser = _Collector(base)
    try:
        parser.feed(html)
        parser.close()
    except (AssertionError, ValueError):
        # A malformed declaration should not discard earlier valid resources.
        pass
    found = {}
    for row, explicit in parser.entries:
        url = _absolute(parser.base, row["url"])
        if not url:
            continue
        path = unquote(urlsplit(url).path)
        if _IGNORED.search(path) and not explicit:
            continue
        row["url"] = url
        row["label"] = " ".join(row["label"].split())[:160]
        row["kind"] = guess_kind(row["name"]) or row["kind"] or guess_kind(url)
        if not row["kind"] and not explicit and not _DOWNLOAD.search(row["label"]):
            continue
        previous = found.setdefault(url, row)
        for key in ("kind", "label", "name"):
            if not previous[key]:
                previous[key] = row[key]
    return list(found.values())
