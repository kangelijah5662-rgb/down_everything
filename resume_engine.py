"""Resumable public GETs. A completed file always goes through save.publish_file."""
from __future__ import annotations

from email.utils import format_datetime, parsedate_to_datetime

import hashlib
import itertools
import json
import os
from pathlib import Path
import re
import stat
import time
from urllib.parse import urldefrag

if os.name == "nt":
    import msvcrt
else:
    import fcntl

import httpx
import resources as web
from resources import Problem

CACHE = ".videosave-resume-v1"
RETRIES = 2
UNSAFE = "续传缓存目录或文件不安全，已停止下载。"
_PARTIAL = "文件传输中断，已保留进度。请重新提交同一链接继续下载。"


class _Restart(Exception):
    """Invalid range response. Keep the old bytes and request a fresh copy."""


class _Retry(Exception):
    """Temporary server error or short body."""


class _More(Exception):
    """The server returned a complete but capped range."""


def _key(url):
    return hashlib.sha256(urldefrag(str(httpx.URL(url)))[0].encode()).hexdigest()


def _date(value):
    try:
        parsed = parsedate_to_datetime(value)
        if format_datetime(parsed, usegmt=True) == value:
            return parsed
    except (TypeError, ValueError, OverflowError):
        pass
    return None


def _tag(value):
    # Only a bounded, opaque identifier. Never save arbitrary response headers.
    return bool(re.fullmatch(r'"[A-Za-z0-9_.+\-]{1,256}"', value))


def _validator(headers):
    # RFC 9110 section 8.8.2.2. An HTTP date qualifies only in the absence
    # of an entity tag, with a sufficient interval to the response Date.
    if "etag" in headers:
        tag = headers["etag"]
        return tag if _tag(tag) else ""
    value = headers.get("last-modified", "")
    modified, now = _date(value), _date(headers.get("date", ""))
    return value if modified and now and (now-modified).total_seconds() >= 60 else ""


def _private(path, folder=False):
    info = path.lstat()
    valid = stat.S_ISDIR(info.st_mode) if folder else (
        stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    if os.name == "nt":
        # Windows 3.14 uses a user-only ACL on mkdir(mode=0o700).
        valid = valid and not (info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    else:
        valid = valid and info.st_uid == os.getuid() and not (info.st_mode & 0o077)
    if not valid:
        raise Problem(UNSAFE)
    return info


def _size(n):
    if n < 1024:
        return f"{n:.0f} B"
    if n < 1048576:
        return f"{n/1024:.1f} KB"
    return f"{n/1048576:.1f} MB"


class Transfer:
    def __init__(self, url, stage, emit):
        self.url, self.emit = url, emit
        self.root = Path(stage).parent / CACHE
        self.directory = self.root / _key(url)
        self.part = self.directory / "content.part"
        self.meta = self.directory / "state.json"
        self.lock = None
        self.saved = None
        self.full = False
        self.offset = 0

    def _acquire(self):
        if self.lock is not None:
            return
        for folder in (self.root, self.directory):
            try:
                folder.mkdir(mode=0o700)
            except FileExistsError:
                pass
            _private(folder, True)
        if os.name == "nt":
            lock = self.directory / "transfer.lock"
            if os.path.lexists(lock):
                _private(lock)
            self.lock = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_BINARY, 0o600)
            try:
                _private(lock)
                msvcrt.locking(self.lock, msvcrt.LK_NBLCK, 1)
            except (OSError, Problem):
                os.close(self.lock)
                self.lock = None
                raise Problem("无法锁定续传缓存，请检查同一链接是否正在下载。")
            return
        self.lock = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(self.lock)
            self.lock = None
            raise Problem("同一链接正在下载，请等待当前任务完成。")

    def _load(self):
        self.saved = None
        if not os.path.lexists(self.root):
            return
        _private(self.root, True)
        if not os.path.lexists(self.directory):
            return
        self._acquire()
        try:
            count = _private(self.part).st_size
            if not count or _private(self.meta).st_size > 2048:
                return
            state = json.loads(self.meta.read_bytes())
            if not isinstance(state, dict):
                return
            tag, total = state.get("tag"), state.get("total")
            if (not isinstance(tag, str) or not (_tag(tag) or _date(tag))
                    or not re.fullmatch("[0-9a-f]{64}", str(state.get("target", "")))
                    or type(total) is not int or total < 0 or total and count >= total
                    or count != state.get("count") or state.get("key") != self.directory.name):
                return
            # An edited, truncated or stale local file must never be spliced in.
            with self.part.open("rb") as f:
                self.digest = hashlib.file_digest(f, "sha256")
            if self.digest.hexdigest() == state.get("digest"):
                self.saved = state
        except (FileNotFoundError, ValueError, RecursionError):
            return

    def headers(self, url):
        # Neither Range nor If-Range follows a redirect to a different object.
        if self.saved and not self.full and self.saved["target"] == _key(url):
            return {"Range": f"bytes={self.saved['count']}-", "If-Range": self.saved["tag"]}
        return {}

    def check_status(self, resp, ranged):
        if ranged and resp.status_code == 416:
            raise _Restart()
        if resp.status_code in (408, 500, 502, 503, 504) and "retry-after" not in resp.headers:
            raise _Retry()

    def _prepare(self, resp):
        self.started = time.monotonic()
        headers = resp.headers
        self.target = _key(resp.url)
        self.offset = 0
        plain = headers.get("content-encoding", "identity").lower() == "identity"
        self.tag = _validator(headers) if plain else ""
        length = headers.get("content-length")
        if length is not None and (not re.fullmatch(r"[0-9]{1,18}",length) or "transfer-encoding" in headers):
            raise Problem("网站返回的文件长度无效。")
        self.total = self.end = int(length) if plain and length is not None else 0
        if resp.status_code == 200:
            if "content-range" in headers:
                raise Problem("网站返回了无法验证的文件范围。")
            return
        match = re.fullmatch(r"bytes ([0-9]{1,18})-([0-9]{1,18})/([0-9]{1,18})",
                             headers.get("content-range", ""), re.I)
        ranged = bool(self.headers(resp.url))
        if not match or not plain:
            if ranged:
                raise _Restart()
            raise Problem("网站只返回了无法验证的部分文件。")
        start, end, total = map(int, match.groups())
        if (not start <= end < total or length is not None and self.end != end - start + 1
                or (ranged and (start != self.saved["count"] or self.tag != self.saved["tag"]
                                or self.saved["total"] not in (0, total)
                                or web.head_type(resp) in web.HTML_TYPES | web.MANIFEST))):
            if ranged:
                raise _Restart()
            raise Problem("网站返回的文件范围或长度不符。")
        if not ranged and (start or end+1 != total):
            raise Problem("网站只返回了部分文件，请换用完整的下载链接。")
        self.offset, self.end, self.total = start, end+1, total

    def prefix(self):
        with self.part.open("rb") as f:
            return f.read(4096)

    def _checkpoint(self, path, count, digest):
        if not self.tag or not count or self.total and count >= self.total:
            return
        # A server ignoring Range may fail early on its replacement transfer.
        # Keep the older recoverable copy until the new transfer has progressed.
        if (self.saved and not self.offset and count <= self.saved["count"]
                and self.saved["tag"] == self.tag and self.saved["target"] == self.target):
            return
        self._acquire()
        state = dict(key=self.directory.name, target=self.target, tag=self.tag,
                     total=self.total, count=count, digest=digest.hexdigest())
        tmp = self.directory / "state.tmp"
        tmp.unlink(missing_ok=True)
        with tmp.open("xb") as f:
            if os.name != "nt": os.fchmod(f.fileno(),0o600)
            f.write(json.dumps(state).encode())
        if path != self.part:
            os.replace(path,self.part)
        os.replace(tmp,self.meta)
        self.saved, self.digest = state, digest

    def keep_prefix(self, prefix):
        if self.tag:
            self._acquire()
            tmp = self.directory / "prefix.tmp"
            tmp.unlink(missing_ok=True)
            try:
                with tmp.open("xb") as f:
                    if os.name != "nt": os.fchmod(f.fileno(),0o600)
                    f.write(prefix)
                self._checkpoint(tmp,len(prefix),hashlib.sha256(prefix))
            finally:
                tmp.unlink(missing_ok=True)

    def write(self, dest, prefix, chunks):
        if self.tag:
            self._acquire()
        if self.offset:
            self.emit(f"从 {_size(self.offset)} 继续下载")
        else:
            self.emit("正在保存 "+dest.name)
        path = self.part if self.offset else dest
        digest = self.digest.copy() if self.offset else hashlib.sha256()
        count = self.offset
        last = self.started
        complete = False
        with path.open("ab" if self.offset else "xb") as out:
            if os.name != "nt": os.fchmod(out.fileno(),0o600)
            if self.offset and os.fstat(out.fileno()).st_size != count:
                raise Problem("本地续传文件已变化，请重新下载。")
            try:
                for data in chunks if self.offset else itertools.chain((prefix,), chunks):
                    if self.end and count + len(data) > self.end:
                        if self.offset:
                            out.truncate(self.offset)
                        count = self.offset
                        raise Problem("传输内容超过声明的文件长度，已停止。")
                    count += out.write(data)
                    if self.tag:
                        digest.update(data)
                    now = time.monotonic()
                    if now-last >= 0.35 and count != self.total:
                        self._report(count,now)
                        last = now
                if self.total and count != self.total:
                    if self.offset and count == self.end:
                        raise _More()
                    raise _Retry()
                complete = True
            finally:
                if not complete:
                    if count > self.offset:
                        out.flush()
                        # Windows cannot rename or unlink an open file.
                        out.close()
                        self._checkpoint(path,count,digest)
                    if not self.offset:
                        path.unlink(missing_ok=True)
        if self.offset:
            # Never clobber an existing output path, even inside the staging area.
            os.link(path,dest)
        if self.lock is not None:
            for name in (self.part,self.meta):
                name.unlink(missing_ok=True)
        self._report(count,time.monotonic())

    def _report(self, count, now):
        progress = _size(count)
        if self.total:
            progress += f" / {_size(self.total)}  ·  {count*100//self.total}%"
        speed = _size((count-self.offset)/max(0.001,now-self.started))
        self.emit(f"正在下载  {progress}  ·  {speed}/s")

    def run(self, source, consume):
        retries = segments = 0
        try:
            self._load()
            while True:
                try:
                    with web.opened(self.url, source, transfer=self) as resp:
                        self._prepare(resp)
                        return consume(resp)
                except _Restart:
                    self.full = True
                    self.emit("服务器无法确认续传位置，正在重新下载。")
                except _More:
                    segments += 1
                    if segments > 256:
                        raise Problem(_PARTIAL)
                except (_Retry, httpx.TransportError):
                    if retries >= RETRIES:
                        raise Problem(_PARTIAL if self.saved else "连接中断或文件不完整，请稍后重试。")
                    retries += 1
                    self.full = False
                    self.emit(f"连接中断，正在重试（{retries}/{RETRIES}）…")
                    time.sleep(0.5*2**(retries-1))
        finally:
            if self.lock is not None:
                try:
                    self.directory.rmdir()
                except OSError:
                    pass
                os.close(self.lock)
