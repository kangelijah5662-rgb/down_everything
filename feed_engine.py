"""Read public RSS, Atom and Media RSS enclosures from a single in-memory feed."""
from pathlib import PurePosixPath
import mimetypes
import re
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET

from page_items import _absolute, _mime, guess_kind

MAX_BYTES = 5 * 1024 * 1024
MAX_ITEMS = 60
_ATOM = "{http://www.w3.org/2005/Atom}"
_MEDIA = "{http://search.yahoo.com/mrss/}"
_BASE = "{http://www.w3.org/XML/1998/namespace}base"
_SUFFIX = {"audio/mpeg": ".mp3", "audio/mp4": ".m4a", "audio/ogg": ".ogg",
           "audio/x-m4a": ".m4a", "audio/x-wav": ".wav", "image/jpeg": ".jpg",
           "video/mp4": ".mp4", "video/quicktime": ".mov", "application/pdf": ".pdf"}


class _BoundedTree(ET.TreeBuilder):
    """Reject DTDs before parsing any declarations, including in UTF-16 feeds."""
    def __init__(self):
        super().__init__()
        self.depth = self.nodes = 0

    def doctype(self, name, pubid, system):
        raise ValueError("Unsupported DTD")

    def start(self, tag, attrs):
        self.depth += 1
        self.nodes += 1
        if self.depth > 64 or self.nodes > 60000:
            raise ValueError("XML too large")
        return super().start(tag, attrs)

    def end(self, tag):
        self.depth -= 1
        return super().end(tag)


def _base(parent, element):
    value = element.get(_BASE)
    return _absolute(parent, value) if value else parent


def _row(url, title, attrs):
    mime = attrs.get("type", "").split(";", 1)[0].strip().lower()
    if mime in ("text/html", "application/xhtml+xml", "application/x-shockwave-flash"):
        return None
    original = PurePosixPath(unquote(urlsplit(url).path))
    hint = attrs.get("medium", "")
    kind = _mime(mime) or guess_kind(url) or (hint if hint in ("audio", "video", "image") else "other")
    ext = original.suffix
    if not ext or guess_kind("x"+ext) != kind:
        ext = _SUFFIX.get(mime) or mimetypes.guess_extension(mime, strict=False) or ""
    if not re.fullmatch(r"\.[a-zA-Z0-9]{1,10}", ext):
        ext = ""
    stem = re.sub(r'[/\\:*?"<>|\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]+', "_",
                  title or original.name or "附件").strip(" ._") or "附件"
    if ext and stem.lower().endswith(ext.lower()):
        stem = stem[:-len(ext)]
    stem = stem.encode("utf-8")[:165].decode("utf-8", "ignore")
    length = attrs.get("length") or attrs.get("fileSize", "")
    size = int(length) if re.fullmatch("[0-9]{1,18}", length) else 0
    return dict(url=url, kind=kind, name=stem+ext, label=title[:120] or "订阅附件", size=size)


def _files(entry, parent):
    for child in entry:
        base = _base(parent, child)
        if not base:
            continue
        if child.tag == _MEDIA+"group":
            yield from _files(child, base)
        elif child.tag in ("enclosure", _MEDIA+"content"):
            yield _absolute(base, child.get("url", "")), child.attrib
        elif child.tag in (_ATOM+"link", "link") and child.get("rel") == "enclosure":
            yield _absolute(base, child.get("href", "")), child.attrib


def collect(url: str, data: bytes) -> list[dict]:
    """List at most 60 unique attachments. Never resolve entities or fetch content."""
    if not isinstance(data, (bytes, bytearray)) or not 0 < len(data) <= MAX_BYTES:
        return []
    if not isinstance(url, str) or not (url := _absolute("", url)):
        return []
    try:
        root = ET.fromstring(data, parser=ET.XMLParser(target=_BoundedTree()))
        base = _base(url, root)
        if root.tag == "rss" and (channel := root.find("channel")) is not None:
            entries = channel.findall("item")
            base = _base(base, channel)
        elif root.tag in ("feed", _ATOM+"feed"):
            entries = root.findall(root.tag[:-4]+"entry")
        else:
            return []
        if not base:
            return []
        rows = {}
        for entry in entries:
            entry_base = _base(base, entry)
            if not entry_base:
                continue
            title = next((" ".join("".join(t.itertext()).split())[:180] for t in entry
                          if t.tag in ("title", _ATOM+"title", _MEDIA+"title")), "")
            for src, attrs in _files(entry, entry_base):
                if src and src != url and src not in rows and len(src) <= 12000:
                    row = _row(src, title, attrs)
                    if row:
                        rows[src] = row
                        if len(rows) >= MAX_ITEMS:
                            return list(rows.values())
        return list(rows.values())
    except (ET.ParseError, ValueError, LookupError, UnicodeError, OverflowError):
        return []
