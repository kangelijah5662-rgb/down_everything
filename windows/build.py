"""Build a portable x64 folder with a private CPython, Tcl/Tk and shared FFmpeg."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
WIN = ROOT/"windows"
DIST = ROOT/"dist"
NAME = "DownEverything-5.2.1-Windows-x64"
FF = ("https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/"
      "autobuild-2026-12-24-14-01/ffmpeg-n8.1.4-45-gf8dfad3613-win64-lgpl-shared-8.1.zip")
DIGEST = "728142245d1275ef2276c6dbc4274a163590655610c3d432adad2837a775bca9"
SOURCES = {
    "FFmpeg.zip": "FFmpeg/FFmpeg/f8dfad36134d31b03ddeeae99437f158578bb4bd",
    "FFmpeg-Builds.zip": "FFmpeg-Builds/FFmpeg-Builds/a205323295fe2ab7b3b7c459c73cd5b025fdce48"
}


def sha(file):
    with file.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def get(url, path):
    print("Fetching", path.name, flush=True)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=100) as response, path.open("wb") as f:
                shutil.copyfileobj(response,f)
            with zipfile.ZipFile(path) as z:
                if z.testzip(): raise ValueError("Invalid archive")
            return
        except (OSError,zipfile.BadZipFile):
            if attempt==2: raise
            time.sleep(3)


def runtime(target):
    base=Path(sys.base_prefix)
    for name in ("python.exe","pythonw.exe","python3.dll","python314.dll","vcruntime140.dll","LICENSE.txt"):
        shutil.copy2(base/name,target/name)
    if (base/"vcruntime140_1.dll").exists():
        shutil.copy2(base/"vcruntime140_1.dll",target)
    for d in ("Lib","DLLs","tcl"):
        shutil.copytree(base/d,target/d,ignore=shutil.ignore_patterns(
            "__pycache__", "*.pyc", "*.pdb", "site-packages","idlelib","ensurepip","tkinter.test","test"))
    site=target/"Lib/site-packages"
    subprocess.run([sys.executable,"-m","pip","install","--disable-pip-version-check","--no-compile",
                    "--only-binary=:all:","--target",site,"-r",ROOT/"requirements.txt"],check=True)
    for d in ("bin","Scripts"):
        if (site/d).is_dir(): shutil.rmtree(site/d)
    (target/"python314._pth").write_text(".\nLib\nDLLs\nLib/site-packages\n", encoding="ascii")
    print("Packed Python",sys.version,flush=True)


def media(temp,folder):
    binary=temp/"media.zip"
    get(FF,binary)
    if sha(binary)!=DIGEST: raise RuntimeError("FFmpeg digest mismatch")
    with zipfile.ZipFile(binary) as z:
        for member in z.namelist():
            name=Path(member)
            if name.parent.name=="bin" and name.suffix.lower() in (".dll",".exe"):
                if name.name.lower()=="ffplay.exe": continue
            elif len(name.parts)!=2 or not name.name.lower().startswith(("license","copying","readme")):
                continue
            with z.open(member) as f,(folder/name.name).open("xb") as out:
                shutil.copyfileobj(f,out)
    for name in ("ffmpeg","ffprobe"):
        result=subprocess.check_output([folder/(name+".exe"),"-version"],encoding="utf-8")
        assert "--enable-gpl" not in result and "--enable-nonfree" not in result
        (folder/(name+"-version.txt")).write_text(result, encoding="utf-8")
        print(result.splitlines()[0],flush=True)
    with zipfile.ZipFile(DIST/"FFmpeg-8.1-sources.zip","x",compression=zipfile.ZIP_STORED) as z:
        for name,ref in SOURCES.items():
            project,commit=ref.rsplit("/",1)
            get(f"https://codeload.github.com/{project}/zip/{commit}",temp/name)
            z.write(temp/name,name)
            if name=="FFmpeg.zip":
                with zipfile.ZipFile(temp/name) as src:
                    for lic in ["COPYING.LGPLv2.1","COPYING.LGPLv3","LICENSE.md"]:
                        candidate=next((n for n in src.namelist() if n.endswith("/"+lic)),None)
                        if candidate: (folder/lic).write_bytes(src.read(candidate))
        z.write(WIN/"NOTICES.md","NOTICES.md")
        z.write(folder/"ffmpeg-version.txt","ffmpeg-version.txt")


def build(tmp):
    product=tmp/"DownEverything"
    for folder in ["runtime","media","app"]:
        (product/folder).mkdir(parents=True)
    runtime(product/"runtime")
    media(tmp,product/"media")
    modules=("save public_shares douyin_public ks_public xhs_public mini_public offline_engine "
             "catalog_engine resume_engine resources page_items rendered media_engine feed_engine "
             "document_engine gallery_engine").split()
    for module in modules:
        shutil.copy2(ROOT/(module+".py"),product/"app")
    for f in ("desktop.py","worker.py","download.ico"):
        shutil.copy2(WIN/f,product/"app")
    for f in ("LICENSE","requirements.txt","engines-v4.txt"):
        shutil.copy2(ROOT/f,product)
    shutil.copy2(WIN/"NOTICES.md",product)
    (product/"使用说明.txt").write_text((WIN/"README.md").read_text(encoding="utf-8"),encoding="utf-8-sig")
    compiler=Path(os.environ["SystemRoot"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    subprocess.run([compiler,"/nologo","/platform:x64","/target:winexe","/optimize+","/codepage:65001",
                    "/reference:System.Windows.Forms.dll","/win32icon:"+str(WIN/"download.ico"),"/out:"+str(product/"DownEverything.exe"),
                    WIN/"Launcher.cs"],check=True)
    archive=DIST/(NAME+".zip")
    with zipfile.ZipFile(archive,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=5) as z:
        for p in product.rglob("*"):
            if p.is_file():
                if p.name.lower() in {".env","auth.json","cookies.txt","credentials.json"}:
                    raise RuntimeError("Unexpected private file")
                z.write(p,p.relative_to(tmp))
    shutil.rmtree(product)
    with zipfile.ZipFile(archive) as z:
        where=tmp/"解压 test"
        z.extractall(where)
    app=where/product.name
    env=dict(os.environ,PATH=str(Path(os.environ["SystemRoot"])/"System32")+";"+os.environ["SystemRoot"],
             NO_PROXY="*",no_proxy="*")
    for k in ("PYTHONHOME","PYTHONPATH","TCL_LIBRARY","TK_LIBRARY","NODE_PATH","NODE_OPTIONS",
              "PLAYWRIGHT_NODEJS_PATH","pythonLocation"):
        env.pop(k,None)
    subprocess.run([app/"runtime/python.exe","-I","-X","utf8","-B","-u",WIN/"smoke.py",app/"app"],
                   check=True,env=env,cwd=where,timeout=240)
    entries=[f"{sha(f)}  {f.name}\n" for f in sorted(DIST.glob("*.zip"))]
    (DIST/"SHA256SUMS.txt").write_bytes("".join(entries).encode("ascii"))
    print("".join(entries))


if __name__=="__main__":
    if sys.platform!="win32" or sys.version_info[:2]!=(3,14) or sys.maxsize<2**32:
        raise SystemExit("Use 64-bit CPython 3.14 on Windows with Tcl/Tk")
    DIST.mkdir(exist_ok=True)
    if any(DIST.iterdir()): raise SystemExit("Choose a clean checkout with an empty dist folder")
    with tempfile.TemporaryDirectory() as tmp:
        build(Path(tmp))
