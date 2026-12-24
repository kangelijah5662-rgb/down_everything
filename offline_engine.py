"""Save a public document with a fresh, offline Chromium renderer."""
import asyncio
import sys
import ipaddress
from pathlib import Path
import re
import socket
from urllib.parse import urldefrag, urljoin

import httpx
from playwright.async_api import Error, async_playwright

import resources as web
from resources import Problem


_FORMATS = {"pdf": "PDF", "png": "网页长截图", "mhtml": "离线网页", "md": "Markdown 正文"}
_MB = 1024 * 1024
_MAX_BYTES = 32 * _MB
_MAX_REQUESTS = 160
_MAX_PIXELS = 36_000_000
_MAX_SECONDS = 35
_PRIVATE = "网页导出仅支持公开网站，不访问本机或内网地址。"
# The site keeps its own CSP. Impose extra restrictions even for inline data URLs.
_POLICY = ("default-src 'none'; img-src https: http: data:; font-src https: http: data:; "
           "style-src https: http: 'unsafe-inline'; form-action 'none'; frame-src 'none'; "
           "object-src 'none'; media-src 'none'; script-src 'none'")
_ASSETS = {"image", "stylesheet", "font"}


def _target(link):
    if not isinstance(link, str):
        raise Problem(_PRIVATE)
    parts = web.parsed(link)
    if parts.port not in (None, 80, 443):
        raise Problem(_PRIVATE)
    url = httpx.URL(urldefrag(link)[0])
    host = url.raw_host.decode().lower().rstrip(".")
    if not host or host.endswith((".local", ".localdomain", ".localhost", ".internal", ".home.arpa")):
        raise Problem(_PRIVATE)
    try:
        _public_address(ipaddress.ip_address(host))
    except ValueError:
        if "." not in host:
            raise Problem(_PRIVATE)
    return url


def _public_address(address):
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped:
            return _public_address(address.ipv4_mapped)
        if address.sixtofour or address.teredo or address in ipaddress.ip_network("64:ff9b::/96"):
            raise Problem(_PRIVATE)
    if (not address.is_global or address.is_multicast or address.is_reserved
            or address.is_link_local or address.is_loopback or address.is_unspecified):
        raise Problem(_PRIVATE)
    return address


def _resolve(host):
    # allowed_target permits the original origin. For exports every destination,
    # including the original one, must have public DNS answers exclusively.
    records = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    addresses = [_public_address(ipaddress.ip_address(r[4][0])) for r in records]
    if not addresses:
        raise Problem(_PRIVATE)
    return str(min(addresses, key=lambda ip: ip.version))


def _client():
    # Disable socket reuse across sites sharing one public IP. TLS still verifies
    # the original hostname, and the connection is pinned to a checked address.
    return httpx.AsyncClient(trust_env=False, timeout=7, follow_redirects=False,
                             limits=httpx.Limits(max_connections=10, max_keepalive_connections=0))


def _allowed_type(kind, mime):
    if kind == "document":
        return mime in web.HTML_TYPES
    if kind == "stylesheet":
        return mime == "text/css"
    if kind == "image":
        return mime.startswith("image/")
    return kind == "font" and (mime.startswith("font/") or mime in {
        "application/font-woff", "application/x-font-ttf", "application/vnd.ms-fontobject",
        "application/octet-stream"})


class _Page:
    def __init__(self, client):
        self.client = client
        self.remaining = _MAX_BYTES
        self.requests = 0
        self.skipped = 0
        self.slots = asyncio.Semaphore(10)
        self.origin = None
        self.document = None

    async def fetch(self, link, kind):
        for _ in range(6):
            url = _target(link)
            self.requests += 1
            if self.requests > _MAX_REQUESTS or self.remaining <= 0:
                raise Problem("网页资源超过导出大小或数量限制。")
            if self.origin and not await asyncio.to_thread(web.allowed_target, str(url), self.origin):
                raise Problem(_PRIVATE)
            host = url.raw_host.decode()
            address = await asyncio.to_thread(_resolve, host)
            # A fresh request, not one built from any browser or cookie store.
            request = httpx.Request("GET", url.copy_with(host=address),
                                    headers={**web.HEADER, "Host": url.netloc.decode()},
                                    extensions={"sni_hostname": host})
            response = await self.client.send(request, stream=True)
            try:
                if response.is_redirect and response.headers.get("location"):
                    link = urljoin(str(url), response.headers["location"])
                    continue
                if response.status_code != 200:
                    raise Problem("无法访问该公开网页，网站返回 " + str(response.status_code) + "。")
                if ("attachment" in response.headers.get("content-disposition", "").lower()
                        or not _allowed_type(kind, web.head_type(response))):
                    raise Problem("网址没有返回可以导出的网页，请使用普通下载。")
                limit = min(self.remaining, web.MAX_HTML if kind == "document" else 6 * _MB)
                if web.size_of(response) > limit:
                    raise Problem("网页内容过大，无法完整导出。")
                body = bytearray()
                async for chunk in response.aiter_bytes(65536):
                    self.remaining -= len(chunk)
                    if self.remaining < 0 or len(body) + len(chunk) > limit:
                        raise Problem("网页内容过大，无法完整导出。")
                    body.extend(chunk)
                if not body:
                    raise Problem("网站返回了空页面。")
                headers = {k: v for k, v in response.headers.items() if k in {
                    "content-type", "content-security-policy", "access-control-allow-origin",
                    "x-content-type-options", "cross-origin-resource-policy"}}
                if kind == "document":
                    policy = headers.get("content-security-policy")
                    headers["content-security-policy"] = (policy + ", " if policy else "") + _POLICY
                return str(url), dict(body=bytes(body), headers=headers)
            finally:
                await response.aclose()
        raise Problem("网页跳转过多，导出已停止。")

    async def route(self, route):
        req = route.request
        try:
            if req.method == "GET":
                if req.resource_type == "document" and self.document is not None:
                    body, self.document = self.document, None
                    return await route.fulfill(**body)
                if req.resource_type in _ASSETS:
                    async with self.slots:
                        _, body = await self.fetch(req.url, req.resource_type)
                    return await route.fulfill(**body)
        except (Problem, httpx.HTTPError, httpx.InvalidURL, OSError, ValueError, Error):
            self.skipped += 1
        try:
            await route.abort()
        except Error:
            pass


_INSPECT = """() => {
    const b=document.body, root=document.documentElement;
    if (!b) return null;
    const hasText=!!b.innerText.trim(), hasImage=[...document.images].some(i => i.naturalWidth>8);
    const hasPassword=!!b.querySelector('input[type=password]');
    const challenge=/^(?:Just a moment|Access denied|Sign in|Log in|登录|安全验证|人机验证)(?:[ .…|\u2013-]|$)/i;
    return {title:document.title.slice(0,512),
            blocked:(hasPassword && b.innerText.length<1000) || challenge.test(document.title.trim()),
            visible:hasText || hasImage || !!b.querySelector('svg'),
            width:Math.max(root.scrollWidth,b.scrollWidth,innerWidth),
            height:Math.max(root.scrollHeight,b.scrollHeight,innerHeight)};
}"""

# Emit text only. Avoid raw HTML, embedded remote images and active link schemes.
_MARKDOWN = r"""() => {
    const skip='script,style,noscript,nav,aside,footer,form,button,iframe,template,svg,video,audio,[hidden],[aria-hidden=true],[role=navigation]';
    const main = [...document.querySelectorAll('article,main,[role=main]')]
        .filter(el=>el.innerText.trim()).sort((a,b)=>b.innerText.length-a.innerText.length)[0] || document.body;
    const esc=s=>s.replace(/([\\`*_\[\]<>~|])/g,'\\$1');
    const clean=s=>s.replace(/\s+/g,' ').trim();
    const block=s=>s.trim()?'\n\n'+s.trim()+'\n\n':'';
    let count=0, hasTitle=false;
    function convert(el,depth) {
        if (++count>80000 || depth>100) throw Error('Document too large');
        if(el.nodeType===3) return esc(el.textContent.replace(/\s+/g,' '));
        if(el.nodeType!==1 || el.matches(skip) || getComputedStyle(el).display==='none' ||
           getComputedStyle(el).visibility==='hidden') return '';
        const tag=el.tagName;
        if(tag==='BR')return '\n';
        if(tag==='PRE')return block(el.innerText.split('\n').map(l=>'    '+l).join('\n').trimEnd().replace(/^    /,'')).replace(/^\n\n/,'\n\n    ');
        if(tag==='IMG')return el.alt?' '+esc(clean(el.alt))+' ':'';
        const value=[...el.childNodes].map(c=>convert(c,depth+1)).join(''), txt=value.trim();
        if(!txt)return value;
        if(/^H[1-6]$/.test(tag)) {
            if(tag==='H1')hasTitle=true;
            return block('#'.repeat(Number(tag[1]))+' '+clean(txt));
        }
        if(tag==='A') {
            try {
                const url=new URL(el.href);
                if(['http:','https:'].includes(url.protocol) && !url.username && !url.password)
                    return '['+clean(txt)+'](<'+url.href+'>)';
            } catch {}
        }
        if(tag==='STRONG'||tag==='B')return '**'+txt+'**';
        if(tag==='EM'||tag==='I')return '*'+txt+'*';
        if(tag==='LI')return '\n'+(el.parentElement.tagName==='OL'?'1. ':'- ')+clean(txt);
        if(tag==='BLOCKQUOTE')return block(txt.split('\n').map(l=>'> '+l).join('\n'));
        if(tag==='TD'||tag==='TH')return clean(txt)+' | ';
        if(tag==='TR')return '\n| '+txt+'\n';
        return /^(P|DIV|UL|OL|SECTION|ARTICLE|MAIN|FIGURE|FIGCAPTION|TABLE|DL|DT|DD)$/.test(tag)?block(txt):value;
    }
    const body=convert(main,0).trim().replace(/\n{3,}/g,'\n\n');
    if(!body || body.length>1500000)return null;
    return ((!hasTitle && document.title)?'# '+esc(clean(document.title))+'\n\n':'')+body+'\n';
}"""


async def _render(browser, source, fmt, emit):
    context = await browser.new_context(
        accept_downloads=False, permissions=[], service_workers="block", offline=True,
        java_script_enabled=False, viewport={"width": 1280, "height": 840}, device_scale_factor=1)
    try:
        await context.route("**/*", source.route)
        page = await context.new_page()
        page.set_default_timeout(14000)
        await page.goto(source.origin, wait_until="load")
        info = await page.evaluate(_INSPECT)
        if not info or not info["visible"] or info["blocked"]:
            raise Problem("未读取到公开正文。需要登录、验证或运行脚本的网页无法完整导出。")
        emit("正在生成" + _FORMATS[fmt] + "…")
        if fmt == "md":
            text = await page.evaluate(_MARKDOWN)
            if not text:
                raise Problem("没有可提取的正文或正文过长。")
            data = text.encode("utf-8")
        elif fmt == "mhtml":
            session = await context.new_cdp_session(page)
            snapshot = await session.send("Page.captureSnapshot", {"format": "mhtml"})
            data = snapshot["data"].encode("utf-8")
        elif fmt == "pdf":
            if info["height"] > 160000:
                raise Problem("网页过长，无法完整生成 PDF。")
            await page.emulate_media(media="screen")
            data = await page.pdf(format="A4", print_background=True, tagged=True,
                                  margin={edge:"10mm" for edge in ("top","left","bottom","right")})
        else:
            w, h = info["width"], info["height"]
            if w > 8192 or h > 28000 or w*h > _MAX_PIXELS:
                raise Problem("长截图超过像素限制，请改用 PDF 或离线网页。")
            data = await page.screenshot(type="png", full_page=True, animations="disabled", scale="css")
        return info["title"], data
    finally:
        await context.close()


async def _make(link, fmt, emit):
    async with _client() as client:
        source = _Page(client)
        source.origin, source.document = await source.fetch(link, "document")
        emit("正在加载公开网页的排版和图片…")
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(channel="msedge" if sys.platform=="win32" else "chrome", headless=True, chromium_sandbox=True,
                                               timeout=8000, args=["--mute-audio","--disable-background-networking"])
            try:
                result = await _render(browser, source, fmt, emit)
                if source.skipped:
                    emit("部分外部资源未加载，页面外观可能有差异。")
                return result
            finally:
                await browser.close()


def export(link: str, stage: Path, format: str, emit) -> Path:
    """Create one file inside the caller's private staging directory."""
    if format not in _FORMATS:
        raise Problem("请选择 PDF、PNG、MHTML 或 Markdown。")
    try:
        url = _target(link)
        emit("正在读取公开网页…")
        title, data = asyncio.run(asyncio.wait_for(_make(str(url), format, emit), timeout=_MAX_SECONDS))
        if not data or len(data) > 48 * _MB:
            raise Problem("导出文件为空或超过 48 MB 限制。")
        if ((format == "pdf" and not data.startswith(b"%PDF-")) or
                (format == "png" and not data.startswith(b"\x89PNG\r\n\x1a\n")) or
                (format == "mhtml" and b"multipart/related" not in data[:8192].lower())):
            raise Problem("未生成有效的导出文件。")
        stem = web.safe_name(re.sub(r"[/\\]+", "／", title or url.host))
        path = Path(stage) / (stem.encode("utf-8")[:155].decode("utf-8","ignore") + "." + format)
        with path.open("xb") as f:
            f.write(data)
        return path
    except TimeoutError:
        raise Problem("导出网页超时，请稍后再试。") from None
    except (httpx.HTTPError, httpx.InvalidURL, socket.gaierror):
        raise Problem("暂时无法连接公开网页，请检查网址和网络。") from None
    except Error:
        if sys.platform == "win32": raise Problem("Edge 未能完成网页导出，请检查浏览器安装。") from None
        raise Problem("Chrome 未能完成网页导出，请检查浏览器安装或尝试其他格式。") from None
    except (OSError, ValueError, KeyError):
        raise Problem("无法写入导出文件，请检查可用空间或换用其他格式。") from None
