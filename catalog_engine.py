"""Small, anonymous public file listings. No asset downloads, credentials or redirects."""
from __future__ import annotations

import json
import re
import time
from urllib.parse import quote, unquote, urlsplit

import httpx

from resources import clean_text, guess_kind, safe_name

MAX_ITEMS = 120
MAX_BYTES = 3 * 1024 * 1024
_HOSTS = {"github.com", "huggingface.co", "archive.org", "zenodo.org"}
_PART = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}")
_REV = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.+@/-]{0,179}")
_BAD = re.compile(r"[\x00-\x1f\x7f\\%\u202a-\u202e\u2066-\u2069\ud800-\udfff]")


def _path(value):
    """Check a decoded filename or a repo-relative path before encoding segments."""
    return (isinstance(value, str) and 0 < len(value) <= 1024 and not _BAD.search(value)
            and all(s.strip(" .") for s in value.split("/")))


def _route(url):
    # Never send the original URL, parameters, fragments or authority to an API.
    if not isinstance(url, str) or len(url) > 8192 or re.search(r"[\x00-\x20\x7f\\]", url):
        return None
    try:
        u = urlsplit(url)
        host = u.netloc.lower()
        if host not in _HOSTS or u.scheme != "https":
            return None
        path = u.path.removesuffix("/")
        if not path.startswith("/") or not _path(unquote(path[1:], errors="strict")):
            return None
        parts = path[1:].split("/")
        if host == "github.com" and len(parts) >= 2:
            owner, repo, *rest = parts
            if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,38}", owner) or not _PART.fullmatch(repo):
                return None
            if rest in ([], ["releases"], ["releases", "latest"]):
                return _github, (owner + "/" + repo, "", not rest)
            if rest[:2] == ["releases","tag"]:
                tag = unquote("/".join(rest[2:]), errors="strict")
                if _REV.fullmatch(tag) and _path(tag):
                    return _github, (owner + "/" + repo, tag, False)
        elif host == "zenodo.org" and re.fullmatch(r"/records?/[1-9][0-9]{0,17}", path):
            return _zenodo, (parts[-1],)
        elif host == "archive.org" and re.fullmatch(r"/details/[A-Za-z0-9_-][A-Za-z0-9_.-]{0,99}", path):
            return _archive, (parts[-1],)
        elif host == "huggingface.co":
            dataset = parts[0] == "datasets"
            if dataset:
                parts = parts[1:]
            if len(parts)<2 or not all(_PART.fullmatch(s) for s in parts[:2]):
                return None
            if not dataset and parts[0] in ("api","docs","spaces","models","blog","collections",
                                            "settings","organizations","learn","posts","papers"):
                return None
            owner, repo, *rest = parts
            revision = prefix = ""
            if rest:
                if len(rest) < 2 or rest[0] != "tree":
                    return None
                revision = unquote(rest[1], errors="strict")
                if not _REV.fullmatch(revision) or not _path(revision):
                    return None
                if len(rest)>2:
                    prefix = unquote("/".join(rest[2:]), errors="strict")
                    if not _path(prefix):
                        return None
                    prefix += "/"
            return _huggingface, (owner + "/" + repo, dataset, revision, prefix)
    except (ValueError, UnicodeError):
        pass
    return None


def match(url: str) -> bool:
    return _route(url) is not None


def _get(url: str):
    """One bounded JSON request to a fixed HTTPS endpoint. No remote Link traversal."""
    deadline = time.monotonic()+9
    headers = {"User-Agent":"VideoSave-Catalog/1", "Accept":"application/json",
               "Accept-Encoding":"identity"}
    with httpx.stream("GET", url, headers=headers, timeout=5.0, trust_env=False,
                      follow_redirects=False) as r:
        if r.status_code == 404:
            return None
        if (r.status_code != 200 or r.headers.get("content-encoding","identity") != "identity"
                or "json" not in r.headers.get("content-type","").lower()):
            return {}
        length = r.headers.get("content-length")
        if length and not 0 < int(length) <= MAX_BYTES:
            return {}
        payload = bytearray()
        for block in r.iter_raw():
            if time.monotonic() > deadline or len(payload)+len(block)>MAX_BYTES:
                return {}
            payload.extend(block)
        data = json.loads(payload)
        return data if isinstance(data,dict) else {}


def _size(n):
    if isinstance(n,str) and re.fullmatch(r"[0-9]{1,18}",n):
        n = int(n)
    return n if type(n) is int and 0 < n < 2**62 else 0


def _digest(value):
    # Generic digest fields must explicitly name the algorithm.
    if isinstance(value, str) and value[:7].lower() == "sha256:":
        return value[7:]
    return None


def _row(url, name, label, size=0, *, sha256=None):
    row = {"url":url, "name":safe_name(name), "label":clean_text(label)[:120],
           "kind":guess_kind(quote(name)) or "other", "size":_size(size)}
    if isinstance(sha256,str) and re.fullmatch(r"[0-9a-fA-F]{64}",sha256):
        row["sha256"] = sha256.lower()
    return row


def _entries(data,key):
    files = data.get(key)
    if isinstance(files,list):
        for entry in files:
            if isinstance(entry,dict) and not entry.get("private") and not entry.get("restricted"):
                yield entry


def _github(repo, tag, home):
    api = "https://api.github.com/repos/" + repo
    release = _get(api + "/releases/" + ("tags/" + quote(tag,safe="") if tag else "latest"))
    ref_type = "tags"
    if release is None and home:
        # Repositories without releases may still publish source on a default branch.
        info = _get(api) or {}
        if (info.get("private") is not False or info.get("disabled") or
                str(info.get("full_name","")).lower()!=repo.lower() or info.get("size")==0):
            return
        ref_type, ref = "heads", info.get("default_branch")
    elif release and release.get("draft") is False:
        ref = release.get("tag_name")
        if tag and tag != ref:
            return
    else:
        return
    if not _path(ref) or not _REV.fullmatch(ref):
        return
    base = "https://github.com/" + repo
    if ref_type=="tags":
        seen=set()
        for asset in _entries(release,"assets"):
            name = asset.get("name")
            if asset.get("state")!="uploaded" or not _path(name) or "/" in name or name in seen:
                continue
            # A download URL in metadata must refer to this exact release and asset.
            expected = f"releases/download/{ref}/{name}"
            link = asset.get("browser_download_url")
            if not isinstance(link,str) or len(link)>8192:
                continue
            try:
                parsed = urlsplit(link)
                parts = unquote(parsed.path,errors="strict").split("/",3)
                if (parsed.scheme!="https" or parsed.netloc!="github.com" or parsed.query or
                        parsed.fragment or len(parts)!=4 or parts[0] or parts[3]!=expected or
                        "/".join(parts[1:3]).lower()!=repo.lower()):
                    continue
            except ValueError:
                continue
            seen.add(name)
            yield _row(base+"/releases/download/"+quote(ref,safe="")+"/"+quote(name),
                       name, "GitHub · "+ref+" · 发布附件", asset.get("size"),
                       sha256=_digest(asset.get("digest")))
            if len(seen)>=MAX_ITEMS-2:
                break
    for extension in (".zip",".tar.gz"):
        url = base+"/archive/refs/"+ref_type+"/"+quote(ref)+extension
        name = repo.split("/")[1]+"-"+ref.replace("/","-")+extension
        yield _row(url,name,"GitHub · "+ref+" · 源码")


def _huggingface(repo, dataset, revision, prefix):
    section = "datasets" if dataset else "models"
    suffix = "/revision/"+quote(revision,safe="") if revision else ""
    info = _get(f"https://huggingface.co/api/{section}/{repo}{suffix}?blobs=true") or {}
    sha = info.get("sha")
    if (info.get("id")!=repo or info.get("private") is not False or info.get("gated")
            or info.get("disabled") or not isinstance(sha,str) or not re.fullmatch(r"[0-9a-f]{40}",sha)):
        return
    base = "https://huggingface.co/"+("datasets/" if dataset else "")+repo+"/resolve/"+sha+"/"
    label = "Hugging Face · "+("数据集" if dataset else "模型")
    for entry in _entries(info,"siblings"):
        name = entry.get("rfilename")
        if not _path(name) or not name.startswith(prefix) or any(p.startswith(".") for p in name.split("/")):
            continue
        lfs = entry.get("lfs")
        if not isinstance(lfs,dict):
            lfs = {}
        folder,_,basename = name.rpartition("/")
        yield _row(base+quote(name)+"?download=true",basename,
                   label+(" · "+folder if folder else ""),_size(lfs.get("size")) or entry.get("size"),
                   sha256=lfs.get("sha256"))


def _zenodo(ident):
    base = "https://zenodo.org/api/records/"+ident
    info = _get(base) or {}
    metadata = info.get("metadata")
    access = info.get("access",{})
    if (str(info.get("id"))!=ident or not isinstance(metadata,dict)
            or not isinstance(access,dict) or access.get("files","public")!="public"
            or metadata.get("access_right")!="open" or info.get("is_published") is False):
        return
    for item in _entries(info,"files"):
        name = item.get("key")
        if not _path(name) or "/" in name:
            continue
        yield _row(base+"/files/"+quote(name)+"/content",name,"Zenodo · "+ident,item.get("size"),
                   sha256=_digest(item.get("checksum")))


def _archive(ident):
    info = _get("https://archive.org/metadata/"+ident) or {}
    meta = info.get("metadata")
    if (not isinstance(meta,dict) or meta.get("identifier")!=ident
            or meta.get("mediatype") in ("collection","account","web")):
        return
    for obj in (meta,info):
        if any(obj.get(k) not in (None,False,0,"0","false","") for k in
               ("access-restricted-item","private","is_dark","dark","nodownload","no-download","restricted")):
            return
    base = "https://archive.org/download/"+ident+"/"
    for source in ("original","derivative"):
        for item in _entries(info,"files"):
            name = item.get("name")
            if (not _path(name) or item.get("source")!=source or item.get("hidden")
                    or name.startswith(("__ia_",".")) or name.endswith(("_thumb.jpg","_spectrogram.png"))
                    or name.lower().endswith((".torrent",".sqlite",".xml",".m3u",".m3u8",".mpd"))
                    or item.get("format") in ("Metadata","Thumbnail","Item Tile","Spectrogram")):
                continue
            if source=="derivative" and guess_kind(quote(name)) not in ("video","audio","image","document"):
                continue
            label="Internet Archive · "+("原文件" if source=="original" else "转换版")
            yield _row(base+quote(name),name,label,item.get("size"),sha256=item.get("sha256"))


def scan(url: str) -> list[dict]:
    """List a bounded set of files; callers can fall back to public HTML on failure."""
    route = _route(url)
    if not route:
        return []
    loader, arguments = route
    rows = {}
    try:
        for row in loader(*arguments):
            rows.setdefault(row["url"], row)
            if len(rows)>=MAX_ITEMS:
                break
    except (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError, RecursionError, OverflowError):
        return []
    return list(rows.values())
