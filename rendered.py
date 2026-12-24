"""Optional, bounded discovery of resources added by public web pages."""
import asyncio
import sys
import re
from urllib.parse import urldefrag, urljoin, urlsplit

import httpx
from playwright.async_api import Error, async_playwright

from page_items import collect, guess_kind
from resources import allowed_target

_NOISE = re.compile(r"(?:\.(?:ts|m4s|cmfa|cmfv|ico)$|/(?:favicon|apple-touch-icon|pixel|spacer|beacon|transparent|tracking|1x1)(?:[._-]|$))", re.I)
_STREAM = {"application/dash+xml", "application/vnd.apple.mpegurl", "application/x-mpegurl"}
_IMAGES = """limit => {
    const previews = [];
    for (const im of Array.from(document.images).slice(0, 400)) {
        try {
            const url = new URL(im.currentSrc || im.src);
            if (!im.complete || !im.naturalWidth || url.protocol !== 'https:' && url.protocol !== 'http:') continue;
            const width = im.naturalWidth, height = im.naturalHeight;
            const row = {url: url.href, width, height};
            previews.push(row);
            if (!limit || url.origin !== location.origin || Math.min(width, height) < 20) continue;
            const c = document.createElement('canvas'), scale = Math.min(1, 72/width, 72/height);
            c.width = Math.round(width*scale);
            c.height = Math.round(height*scale);
            const ctx = c.getContext('2d');
            ctx.fillStyle = 'white';
            ctx.fillRect(0, 0, c.width, c.height);
            ctx.drawImage(im, 0, 0, c.width, c.height);
            const jpeg = c.toDataURL('image/jpeg', .56).split(',')[1];
            if (jpeg && jpeg.length <= 3400) { row.thumb = jpeg; limit--; }
        } catch {}
    }
    return previews;
}"""


async def _scan(browser, client, origin, found):
    context = await browser.new_context(accept_downloads=False, service_workers="block", permissions=[])
    page = await context.new_page()
    page.on("popup", lambda popup: popup.close())
    await context.route_web_socket("**/*", lambda ws: ws.close())
    remaining = 20 * 1024 * 1024
    requests = 0

    def remember(url, kind, size=0):
        row = found.setdefault(url, dict(url=url, kind=kind, name="", label=""))
        if size and 0 < size < 2**63:
            row["size"] = size

    async def route_request(route):
        # Never forward browser cookies or credentials. Validate every hop, even
        # redirects that browser request handlers otherwise may not see.
        nonlocal requests, remaining
        req = route.request
        link, category = req.url, req.resource_type
        hint = guess_kind(link)
        requests += 1
        try:
            if (requests > 240 or req.method != "GET" or category in {"font", "ping", "eventsource"}
                    or _NOISE.search(urlsplit(link).path) or not await asyncio.to_thread(allowed_target, link, origin)):
                return await route.abort()
            if category == "media" or hint in {"audio", "video"} or urlsplit(link).path.lower().endswith(".pdf"):
                remember(link, hint or "video")
                return await route.abort()
            headers = {k: v for k, v in req.headers.items() if k in ("user-agent", "accept", "origin", "accept-language")}
            target = link
            for _ in range(3):
                async with client.stream("GET", target, headers=headers) as response:
                    if response.is_redirect:
                        target = urljoin(target, response.headers.get("location", ""))
                        if (urlsplit(target)[:2] != urlsplit(link)[:2]
                                or not await asyncio.to_thread(allowed_target, target, origin)):
                            break
                        continue
                    if not response.is_success:
                        break
                    mime = response.headers.get("content-type", "").partition(";")[0].lower().strip()
                    kind = mime.partition("/")[0]
                    if mime in _STREAM:
                        kind = "video"
                    elif mime == "application/pdf":
                        kind = "document"
                    if kind in {"audio", "video", "document", "image"}:
                        size = response.headers.get("content-length", "")
                        remember(link, kind, int(size) if size.isdecimal() and len(size) < 19 else 0)
                        if kind != "image":
                            break
                    if mime in {"application/octet-stream", "application/zip"} or remaining <= 0:
                        break
                    body = bytearray()
                    async for chunk in response.aiter_bytes(65536):
                        remaining -= len(chunk)
                        if remaining < 0 or len(body) + len(chunk) > 4 * 1024 * 1024:
                            return await route.abort()
                        body.extend(chunk)
                    filtered = {k: v for k, v in response.headers.items() if k not in
                                {"transfer-encoding", "content-length", "content-encoding", "set-cookie", "connection"}}
                    return await route.fulfill(status=response.status_code, body=bytes(body), headers=filtered)
        except (Error, httpx.HTTPError, RuntimeError, ValueError):
            pass
        try:
            await route.abort()
        except Error:
            pass

    await context.route("**/*", route_request)
    try:
        await page.goto(origin, wait_until="domcontentloaded", timeout=4600)
    except Error:
        pass
    # Audio widgets can initialize much later than covers and other page art.
    if not any(row["kind"]=="audio" for row in found.values()) and music_page(await page.evaluate("() => document.documentElement.outerHTML.slice(0, 250000)")):
        for _ in range(15):
            await page.wait_for_timeout(300)
            if any(row["kind"]=="audio" for row in found.values()):
                break
    else:
        await page.wait_for_timeout(1350)
    thumbs = 40
    for frame in page.frames[:8]:
        if not frame.url.startswith(("http://", "https://")):
            continue
        try:
            html = await frame.evaluate("() => document.documentElement.outerHTML.slice(0, 3000000)")
            for item in collect(html, frame.url):
                if not _NOISE.search(urlsplit(item["url"]).path):
                    row = found.setdefault(item["url"], item)
                    row.update({k: v for k, v in item.items() if v})
            for image in await frame.evaluate(_IMAGES, thumbs):
                url = urldefrag(image["url"]).url
                row = found.get(url)
                if row is None:
                    continue
                if min(image["width"], image["height"]) < 10:
                    found.pop(url, None)
                    continue
                row.update(width=image["width"], height=image["height"])
                if thumbs and re.fullmatch(r"/9j/[A-Za-z0-9+/=]{1,3396}", image.get("thumb", "")):
                    row["thumb"] = image["thumb"]
                    thumbs -= 1
        except (Error, ValueError, TypeError, KeyError):
            continue


async def _discover(origin, found):
    async with async_playwright() as pw, httpx.AsyncClient(
        trust_env=False, timeout=3.8, headers={"cookie": ""}, limits=httpx.Limits(max_connections=16)
    ) as client:
        browser = await pw.chromium.launch(channel="msedge" if sys.platform=="win32" else "chrome", headless=True, chromium_sandbox=True, timeout=3500)
        try:
            await _scan(browser, client, origin, found)
        finally:
            await browser.close()


def discover(url: str) -> list[dict]:
    """Return dynamic candidates. The caller validates every candidate before use."""
    found = {}
    try:
        asyncio.run(asyncio.wait_for(_discover(url, found), timeout=9))
    except (Error, OSError, asyncio.TimeoutError):
        pass
    return list(found.values())

# A 5sing song page renders an empty player before its audio source is ready.
# Keep the platform-specific loader separate from general page inspection.
def song_id(url):
    u = urlsplit(url)
    if u.scheme != "https" or u.netloc.lower() != "5sing.kugou.com":
        return ""
    match = re.fullmatch(r"/(?:bz|yc|fc)/(\d+)\.html", u.path, re.I)
    return match[1] if match else ""

def music_page(html):
    return bool(re.search(
        r"(?i)musicrecording|music:song|og:audio|<audio\b|audioobject|(?:class|id)=[\"'][^\"']*(?:music[-_]?player|audio[-_]?player|playerwidget_play|playbtn)|<title\b[^>]*>[^<]*(?:歌曲|音乐|伴奏|有声|播客|podcast|music)",
        html))

def permits_song(html):
    return bool(re.search(r"<em[^>]*>\s*下载设置\s*[：:]\s*</em>\s*允许下载\s*</li>", html, re.I))

async def _public_song(browser, url, result):
    """Read the anonymous page's regular audio element only for an allowed song."""
    from resources import safe_name, extension
    ctx=await browser.new_context(accept_downloads=False, service_workers="block", permissions=[])
    tab=await ctx.new_page()
    tab.on("popup", lambda other:other.close())
    await ctx.route_web_socket("**/*", lambda ws:ws.close())
    def site(link):
        u=urlsplit(link)
        return (u.scheme=="https" and (u.hostname or "").endswith(".kugou.com")
                and not u.username and u.port in (None,443))
    # Use the site's normal anonymous session and load its player dependencies.
    # No stored profile, cookies or browser state are imported or exported.
    media={}
    def seen(response):
        if response.request.resource_type=="media" and response.ok and site(response.url):
            media[response.url]=response.headers
    tab.on("response",seen)
    response=await tab.goto(url,wait_until="domcontentloaded",timeout=12000)
    if not response or not response.ok:
        if response and response.status not in (502,503,504):
            result["retry"]=False
        return None
    if not song_id(url) or song_id(tab.url)!=song_id(url) or urlsplit(tab.url).path!=urlsplit(url).path:
        result["retry"]=False
        return None
    result["html"]=(await response.text())[:5000000]
    ok=await tab.evaluate("""id => Array.from(document.querySelectorAll('li')).some(
        li => li.innerText.replace(/\\s/g, '') === '下载设置：允许下载')
        && document.querySelector('#func_Down')?.dataset.songid === id""",song_id(url))
    if not ok or not permits_song(result["html"]):
        result["retry"]=False
        return None
    await tab.wait_for_function("""() => [...document.querySelectorAll('audio')].some(
        a => a.readyState >= 1 && a.currentSrc.startsWith('http') && Number.isFinite(a.duration) && a.duration>0)""",timeout=8500)
    details=await tab.evaluate("""() => {
        const a = [...document.querySelectorAll('audio')].find(node =>
            node.readyState>=1 && node.currentSrc.startsWith('http') && Number.isFinite(node.duration) && node.duration>0)
        if(!a) return null
        return [a.currentSrc, Math.round(a.duration),document.querySelector('.view_tit h1')?.textContent || document.title]
    }""")
    if not details:
        return None
    src,seconds,title=details
    # Legacy markup may still point to HTTP. Only check the secure CDN URL.
    if src.startswith("http://"):
        src=urlsplit(src)._replace(scheme="https").geturl()
    if not site(src) or not await asyncio.to_thread(allowed_target,src,url):
        return None
    # Prefer the actual media response to sending another GET just to learn its size.
    headers=media.get(src) or media.get(details[0]) or {}
    mime=headers.get("content-type","").split(";")[0].lower().strip()
    size=headers.get("content-range","").rsplit("/",1)[-1] or headers.get("content-length","0")
    if not mime:
        def metadata():
            from resources import opened,head_type,size_of
            with opened(src,url,timeout=7) as resp:
                return head_type(resp),str(size_of(resp))
        mime,size=await asyncio.to_thread(metadata)
    if not mime.startswith("audio/") or "mpegurl" in mime:
        return None
    ext=extension(mime)
    if not ext or guess_kind("song"+ext)!="audio":
        return None
    label=f"5sing  ·  {seconds//60}:{seconds%60:02d}"
    return dict(url=src,kind="audio",name=safe_name(title)+ext,label=label,
                size=int(size) if size.isdigit() and len(size)<19 else 0)

def song_page(url, notify):
    """Use one fresh public page for both the artwork and the player."""
    if not song_id(url):
        raise ValueError("Invalid song page")
    from resources import Problem
    result={"html":"","retry":True}
    async def load():
        async with async_playwright() as pw:
            browser=await pw.chromium.launch(channel="msedge" if sys.platform=="win32" else "chrome",headless=True,chromium_sandbox=True,timeout=5000)
            try:
                for attempt in range(2):
                    if attempt:
                        notify("5sing 播放器未加载完成，正在重试…")
                        await asyncio.sleep(0.7)
                    try:
                        track=await _public_song(browser,url,result)
                        if track or not result["retry"]:
                            return track
                    except (Error,httpx.TransportError,Problem,asyncio.TimeoutError):
                        pass
                    finally:
                        for context in browser.contexts:
                            await context.close()
            finally:
                await browser.close()
    try:
        track=asyncio.run(asyncio.wait_for(load(),timeout=32))
    except (Error,OSError,asyncio.TimeoutError):
        track=None
    if not result["html"]:
        raise Problem("未能打开 5sing 歌曲页，请检查链接或稍后重试。")
    return result["html"],track
