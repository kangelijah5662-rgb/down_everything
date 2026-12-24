"""Read the displayed files of one public Xiaohongshu note, in a fresh Chrome context."""
import re
from urllib.parse import urlsplit

from playwright.sync_api import Error, sync_playwright

import resources as web
from resources import Problem

_HOSTS = {"xiaohongshu.com", "www.xiaohongshu.com"}
_NOTE = re.compile(r"/(?:explore|discovery/item)/([0-9a-f]{24})/?")
_SHORT = re.compile(r"/(?:(?:a|o|n|B|C)/)?[A-Za-z0-9_-]{5,32}/?")
_IMAGES = """() => Array.from(document.querySelectorAll('.note-slider-img img')).slice(0, 96)
.map(im=>[im.closest('[data-swiper-slide-index]')?.getAttribute('data-swiper-slide-index'),
          im.currentSrc || im.src])"""
_VIDEO = """id => {
    const note = window.__INITIAL_STATE__?.note?.noteDetailMap?.[id]?.note;
    const media = note?.video?.media;
    const player = document.querySelector('video');
    const share = document.querySelector('meta[property="og:video"]');
    if (!player && !share && note?.type !== 'video') return null;
    return {
        id: note?.noteId, type: note?.type, unshare: note?.shareInfo?.unShare,
        drm: media?.video?.drmType, url: share?.content, player: player?.currentSrc || player?.src,
        streams: Object.values(media?.stream || {}).flat().slice(0, 24)
            .map(s => ({url: s?.masterUrl, size: s?.size, format: s?.format}))
    };
}"""


def _page(link):
    if not isinstance(link, str) or not link or len(link) > 12000 or re.search(r"[\s\\\x00-\x1f\x7f]", link):
        return None
    try:
        url = urlsplit(link)
        if url.scheme not in ("http", "https"):
            return None
        if url.netloc.lower() == "xhslink.com" and _SHORT.fullmatch(url.path):
            return url._replace(scheme="https", fragment="").geturl(), ""
        note = _NOTE.fullmatch(url.path)
        if url.netloc.lower() in _HOSTS and note:
            return url._replace(scheme="https", fragment="").geturl(), note[1]
    except (ValueError, UnicodeError):
        pass
    return None


def match(link):
    return _page(link) is not None


def _asset(link, kind, schemes=("https",)):
    if not isinstance(link, str) or len(link) > 12000 or re.search(r"[\s\\\x00-\x1f\x7f]", link):
        return False
    try:
        url = urlsplit(link)
        return (url.scheme in schemes and len(url.path) > 1
                and re.fullmatch(kind + r"[\w-]*\.xhscdn\.com", url.netloc, re.ASCII) is not None)
    except (ValueError, UnicodeError):
        return False


def _route(route):
    req = route.request
    try:
        u = urlsplit(req.url)
        allowed = u.netloc in _HOSTS or u.netloc == "xhslink.com" or (
            req.resource_type in {"script", "stylesheet"}
            and re.fullmatch(r"[a-z0-9.-]+\.xhscdn\.com", u.netloc))
        if (allowed and u.scheme == "https" and req.method == "GET"
                and req.resource_type in {"document", "script", "stylesheet", "xhr", "fetch"}
                and web._public(u.hostname)):
            return route.continue_()
    except (ValueError, UnicodeError, Error):
        pass
    try:
        route.abort()
    except Error:
        pass


def _read(link):
    """Use normal page navigation. No private profile, stored session or network sniffing."""
    target = _page(link)
    if not target:
        raise Problem("请粘贴单条小红书笔记的完整分享链接。")
    address, requested = target
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True, timeout=9000)
            try:
                ctx = browser.new_context(accept_downloads=False, service_workers="block", permissions=[])
                ctx.route("**/*", _route)
                ctx.route_web_socket("**/*", lambda socket: socket.close())
                page = ctx.new_page()
                page.set_default_timeout(8000)
                page.on("popup", lambda popup: popup.close())
                page.goto(address, wait_until="domcontentloaded", timeout=13500)
                for _ in range(26):
                    page.wait_for_timeout(240)
                    if page.locator("video,.note-slider-img img").count():
                        page.wait_for_timeout(500)
                        break
                    if urlsplit(page.url).path.startswith("/404"):
                        break
                result = _page(page.url)
                if not result or not result[1]:
                    if urlsplit(page.url).path.startswith("/login"):
                        raise Problem("小红书要求登录，请确认笔记能在网页上公开打开。")
                    raise Problem("笔记暂不可浏览，可能限 App 内查看或链接已过期。请重新复制完整分享链接。")
                if requested and result[1] != requested:
                    raise Problem("小红书跳转到其他笔记，已停止。")
                title = web.safe_name(page.title().removesuffix(" - 小红书").strip())[:36]
                video = page.evaluate(_VIDEO, result[1])
                if video is not None:
                    return result[1], title, video
                return result[1], title, page.evaluate(_IMAGES)
            finally:
                browser.close()
    except Error:
        raise Problem("无法加载小红书公开页面，请检查 Chrome 与网络后重试。") from None


def _images(note, title, slides):
    indexed = {}
    for ix, pair in enumerate(slides):
        if not isinstance(pair, list) or len(pair) != 2:
            continue
        index, url = pair
        if not _asset(url, "sns-webpic"):
            continue
        if index is None:
            num = ix
        elif isinstance(index, str) and re.fullmatch(r"[0-9]{1,2}", index):
            num = int(index)
        else:
            continue
        if num < 40:
            indexed[num] = url
    out = []
    for num, url in sorted(indexed.items()):
        if any(item["url"] == url for item in out):
            continue
        name = web.safe_name(f"{title} [{note}] · {num+1:02d}")
        out.append(dict(url=url, kind="image", name=name, label=f"小红书正文图 {num+1}", size=0, route="file"))
    if not out:
        raise Problem("小红书没有显示可保存的正文图片，请检查分享链接是否完整。")
    return out


def _video(note, title, data):
    if data.get("id") != note or data.get("type") != "video":
        raise Problem("无法核实小红书视频所属的笔记，已停止。")
    if data.get("drm") != 0 or data.get("unshare") is not False:
        raise Problem("无法确认这是可公开分享的未加密视频，已停止。")
    url, player = data.get("url"), data.get("player")
    # The page and the player can use different CDN hosts and expiring queries.
    # Return the page's exact link only if all three refer to the same MP4.
    if (_asset(url, "sns-video-") and _asset(player, "(?:sns-video-|sns-bak-)")
            and urlsplit(url).path == urlsplit(player).path):
        for stream in data.get("streams") or []:
            src = stream.get("url")
            size = stream.get("size")
            # The note metadata sometimes names the source using http. This
            # is only a path comparison. Fetch only the HTTPS share URL above.
            if (stream.get("format") == "mp4" and _asset(src, "sns-video-", ("https", "http"))
                    and urlsplit(src).path == urlsplit(url).path and type(size) is int and size > 0):
                name = web.safe_name(f"{title} [{note}].mp4")
                return [dict(url=url, kind="video", name=name, label="小红书视频", size=size, route="file")]
    raise Problem("未找到和当前笔记播放器一致的公开 MP4，未保存封面。")


def rows(url):
    note, title, content = _read(url)
    if isinstance(content, dict):
        return _video(note, title, content)
    return _images(note, title, content)
