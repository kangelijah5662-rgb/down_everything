"""File options for individual public document pages. No account state or directory listing."""
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
import re
from urllib.parse import quote, unquote, urljoin, urlsplit

from page_items import guess_kind


class _Head(HTMLParser):
    """Read page-level metadata only, never embedded descriptions or code samples."""
    def __init__(self):
        super().__init__()
        self.meta = {}
        self.done = False

    def handle_starttag(self, tag, attrs):
        if tag == "body":
            self.done = True
        if tag == "meta" and not self.done:
            d = dict(attrs)
            key = (d.get("name") or d.get("property") or "").lower()
            if d.get("content"):
                self.meta.setdefault(key, d["content"].strip())

    def handle_endtag(self, tag):
        if tag == "head":
            self.done = True


def _arxiv(path, meta):
    match = re.fullmatch(r"/abs/((?:[0-9]{4}\.[0-9]{4,5}|[a-zA-Z-]+(?:\.[A-Za-z]+)?/[0-9]{7})(?:v[1-9][0-9]*)?)/?", path)
    if not match:
        return []
    ident = match[1]
    expected = "https://arxiv.org/pdf/" + ident
    advertised = urljoin("https://arxiv.org/", meta.get("citation_pdf_url", ""))
    if advertised not in (expected, expected + ".pdf"):
        return []
    title = meta.get("citation_title") or meta.get("og:title") or ""
    return [dict(url=advertised, name=ident.replace("/", "-") + ".pdf",
                 kind="document", label=title[:110] or "arXiv · PDF")]


def _github(path, meta):
    if meta.get("octolytics-dimension-repository_public") != "true":
        return []
    match = re.fullmatch(r"/([a-zA-Z0-9][a-zA-Z0-9-]{0,38})/([a-zA-Z0-9_.-]{1,100})/blob/([^/]+/.+)", path)
    if not match:
        return []
    pieces = [match[1], match[2], *match[3].split("/")]
    decoded = [unquote(s, errors="strict") for s in pieces]
    if any(not s or s in (".", "..") or re.search(r"[/?#%\\\x00-\x1f\x7f]", s) for s in decoded):
        return []
    kind = guess_kind(quote(decoded[-1], safe="-._~"))
    if not kind:
        return []
    raw = "https://raw.githubusercontent.com/" + "/".join(quote(s, safe="-._~") for s in decoded)
    return [dict(url=raw, name=decoded[-1], kind=kind, label="GitHub · 原文件")]


_OFFICE = {"document": "docx", "spreadsheets": "xlsx", "presentation": "pptx"}
_MIME = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}


def _check_export(candidate):
    # Google Workspace's ordinary export must work without login or an access key.
    # Store the canonical export URL, never the temporary redirect destination.
    import resources
    link, ext, title = candidate
    try:
        with resources.opened(link, "https://docs.google.com/", method="HEAD", timeout=4) as resp:
            host = resp.url.host
            if not (resp.url.scheme == "https" and
                    (host == "docs.google.com" or host.endswith(".googleusercontent.com")) and
                    resources.head_type(resp) == _MIME[ext]):
                return None
            return dict(url=link, name=resources.safe_name(title + "." + ext), kind="document",
                        label="Google · " + ext.upper(), size=resources.size_of(resp))
    except (resources.Problem, resources.httpx.HTTPError, resources.httpx.InvalidURL, OSError, ValueError):
        return None


def _google(path, meta):
    match = re.fullmatch(r"/(document|spreadsheets|presentation)/d/([a-zA-Z0-9_-]{20,150})(?:/(?:edit|view|preview|htmlview|present))?/?", path)
    title = meta.get("og:title")
    if not match or not title:
        return []
    doc, ident = match.groups()
    base = f"https://docs.google.com/{doc}/d/{ident}/export"
    prefix = base + ("/" if doc == "presentation" else "?format=")
    candidates = [(prefix + ext, ext, title) for ext in (_OFFICE[doc], "pdf")]
    with ThreadPoolExecutor(max_workers=2) as pool:
        return [item for item in pool.map(_check_export, candidates) if item]


def collect(link: str, html: str) -> list[dict]:
    """Return a small set of public document options to prepend to ordinary results."""
    if not isinstance(link, str) or not isinstance(html, str) or re.search(r"[\x00-\x20\x7f\\]", link):
        return []
    try:
        u = urlsplit(link)
        handler = {"arxiv.org": _arxiv, "github.com": _github, "docs.google.com": _google}.get(u.netloc.lower())
        if not handler or u.scheme != "https":
            return []
        parser = _Head()
        parser.feed(html[:262144])
        return handler(u.path, parser.meta)
    except (AssertionError, ValueError, UnicodeError):
        return []
