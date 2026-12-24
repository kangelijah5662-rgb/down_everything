"""Cleanup only for a legacy application-owned YouTube profile."""
import os
from pathlib import Path
import shutil
import stat

from resources import Problem

ROOT = Path.home()/".local/share/video-save/youtube-chrome"
MARK = ".videosave-youtube-v1"
UNSAFE = "无法确认这是本应用的专用浏览器目录，已停止操作。"


def _own_directory(path):
    if path.is_symlink() or not path.is_dir() or path.stat().st_uid != os.getuid():
        raise Problem(UNSAFE)


def _checked():
    _own_directory(ROOT.parent)
    marker = ROOT/MARK
    _own_directory(ROOT)
    if (stat.S_IMODE(ROOT.stat().st_mode) & 0o077 or marker.is_symlink()
            or not marker.is_file() or marker.stat().st_uid != os.getuid()):
        raise Problem(UNSAFE)
    profile = ROOT/"Default"
    if profile.is_symlink():
        raise Problem(UNSAFE)
    if profile.exists():
        _own_directory(profile)


def clear():
    if not ROOT.exists() and not ROOT.is_symlink():
        return
    _checked()
    if os.path.lexists(ROOT/"SingletonLock"):
        raise Problem("请在专用 Chrome 窗口按 ⌘Q 退出该实例，然后再清除。")
    # Called only after the dedicated deletion alert. Never follow links.
    if not shutil.rmtree.avoids_symlink_attacks:
        raise Problem("当前系统无法安全地清除专用登录资料。")
    shutil.rmtree(ROOT)
