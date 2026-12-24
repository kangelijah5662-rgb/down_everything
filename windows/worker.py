"""One isolated worker per task. The parent owns and removes its temporary directory."""
import ctypes
import io
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE if (HERE / "save.py").is_file() else HERE.parent))
import save
import resume_engine


def contain_children():
    # Keep the only handle in this worker. Windows closes it on exit, including cancellation.
    from ctypes import wintypes as wt
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wt.HANDLE
    kernel.SetInformationJobObject.argtypes = [wt.HANDLE, wt.INT, wt.LPVOID, wt.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wt.HANDLE, wt.HANDLE]
    job = kernel.CreateJobObjectW(None, None)
    # JOBOBJECT_EXTENDED_LIMIT_INFORMATION on x64. LimitFlags is the third member.
    info = ctypes.create_string_buffer(144)
    ctypes.c_uint32.from_buffer(info, 16).value = 0x2000  # KILL_ON_JOB_CLOSE
    if (not job or not kernel.SetInformationJobObject(job, 9, info, len(info))
            or not kernel.AssignProcessToJobObject(job, wt.HANDLE(-1))):
        raise save.Problem("无法启动独立任务，请检查系统限制。")


def run():
    if os.name == "nt":
        contain_children()
    job = json.load(sys.stdin)
    root = Path(sys.argv[1]).resolve(strict=True)
    if not root.is_dir() or not root.name.startswith(".partial-"):
        raise save.Problem("临时目录无效。")
    save.OUTPUT = root.parent
    save.STAGE_ROOT = root
    resume_engine.CACHE = root.parent / resume_engine.CACHE
    if job.get("action") not in {"download", "direct", "item", "single-video", "single-audio",
                                 "batch", "local-media", "archive"}:
        raise save.Problem("请选择受支持的下载方式。")
    if job["action"] not in {"local-media", "item"}:
        url, wx = save.normalize(job.get("link"))
        if wx:
            raise save.Problem("Windows 版暂不支持微信视频号。")
        if (job["action"] in ("download", "batch") and job.get("choice") != "pick"
                and save.media_engine.video_id(url)):
            job["action"] = "single-video"
            job["link"] = "https://www.youtube.com/watch?v=" + save.media_engine.video_id(url)
    sys.stdin = io.StringIO(json.dumps(job))
    save.main()


if __name__ == "__main__":
    try:
        run()
    except save.Problem as exc:
        save.emit(str(exc), "error")
    except (save.httpx.HTTPError, save.httpx.InvalidURL):
        save.emit("连接失败，请检查网址和网络。", "error")
    except PermissionError:
        save.emit("文件被占用或没有写入权限，请更换保存位置。", "error")
    except OSError as exc:
        save.emit("磁盘空间不足。" if exc.errno == 28 else "无法读写文件，请检查路径长度和解压是否完整。", "error")
    except Exception:
        save.emit("任务未完成，请确认链接和文件格式。", "error")
