"""Portable desktop UI. The queue and URLs live only in memory."""
import ctypes
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
WIN = os.name == "nt"
PY = Path(sys.executable).with_name("python.exe") if WIN else Path(sys.executable)
MODES = ("download", "pick", "direct", "single-video", "single-audio", "pdf", "png", "mhtml", "md")
MINT, NAVY, BG, INK, MUTED = "#006e62", "#112f3b", "#f2f6f7", "#18343f", "#48636d"


def requests(raw, mode):
    urls = list(dict.fromkeys(s.strip() for s in raw.splitlines() if s.strip()))
    if not 1 <= len(urls) <= 100:
        raise ValueError("请每行填写一个链接，每批 1–100 条。")
    if any(len(u) > 12000 for u in urls):
        raise ValueError("链接过长，请检查输入。")
    if mode not in MODES:
        raise ValueError("请选择下载方式。")
    def make(link):
        if mode == "pick":
            return dict(action="download", choice="pick", link=link)
        if mode in ("pdf", "png", "mhtml", "md"):
            return dict(action="archive", format=mode, link=link)
        return dict(action=mode, link=link)
    return [make(u) for u in urls]


def selected(source, row):
    msg = dict(action="item", link=row["url"], source=source, suggested=row["name"],
               route=row.get("route") or "file")
    if row.get("sha256"):
        msg["sha256"] = row["sha256"]
    return msg


def transfer(out, job, stop, send):
    """No shell, no user URLs on the command line. Stop kills only this task."""
    try:
        out.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".partial-", dir=out) as tmp:
            flags = subprocess.CREATE_NO_WINDOW if WIN else 0
            with subprocess.Popen([PY, "-I", "-X", "utf8", "-B", "-u", HERE/"worker.py", tmp],
                    cwd=PY.parent, creationflags=flags, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace") as p:
                finished = threading.Event()
                def watch():
                    while not finished.wait(.12):
                        if stop.is_set():
                            if p.poll() is None:
                                p.kill()
                            return
                threading.Thread(target=watch, daemon=True).start()
                result = None
                try:
                    p.stdin.write(json.dumps(job))
                    p.stdin.close()
                    for line in p.stdout:
                        event = json.loads(line)
                        if event["kind"] in ("ok","error","items","album"):
                            result = event
                        elif event["kind"] != "partial":
                            send(event)
                    p.wait()
                finally:
                    finished.set()
                    if p.poll() is None:
                        p.kill()
        if result and (not p.returncode or result["kind"] == "ok"):
            return result
        if stop.is_set():
            return dict(kind="stopped", text="已停止")
    except (OSError, ValueError, KeyError):
        pass
    return dict(kind="error", text="无法完成任务，请检查保存目录、磁盘空间和解压文件。")


class Window:
    def __init__(self, root):
        self.root = root
        root.title("下载万物   ·   Down Everything   5.2.1")
        if WIN and (HERE / "download.ico").is_file():
            root.iconbitmap(str(HERE / "download.ico"))
        # Keep the input controls available on smaller displays.
        root.geometry(f"950x{min(704,max(600,root.winfo_screenheight()-96))}")
        root.minsize(810, 600)
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.dest = Path.home() / "Downloads" / "下载万物"
        self.todo, self.failed, self.rows = [], [], {}
        self.messages = queue.Queue()
        self.job = None
        self.closing = False
        self.success = 0
        self.paused = False
        self.stop = threading.Event()
        self.mode = tk.StringVar(value="download")
        self.path = tk.StringVar(value=str(self.dest))
        self.status = tk.StringVar(value="就绪   ·   只保存你有权下载的内容")
        self.filter = tk.StringVar()
        self.filter.trace_add("write", lambda *_: self.render())
        font = "Microsoft YaHei UI" if WIN else "Helvetica"
        if WIN:
            # A compact control row at 125% and 150% display scaling.
            root.tk.call("tk","scaling",min(float(root.tk.call("tk","scaling")),1.53))
        root.option_add("*Font", (font, 10))
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(".", font=(font, 10))
        style.configure("Treeview", background="white", rowheight=31, fieldbackground="white",
                        foreground=INK, borderwidth=0)
        style.map("Treeview", background=[("selected", "#c8ece5")], foreground=[("selected", NAVY)])
        style.configure("Treeview.Heading", background="#e5edef", foreground=INK, borderwidth=0)
        style.configure("TButton", background="#e2edef", foreground=INK, padding=(11,7), borderwidth=0)
        style.map("TButton", background=[("active","#d4e5e9")],foreground=[("disabled","#8299a2")])
        style.configure("Go.TButton", foreground="white", background=MINT, padding=(17,9))
        style.map("Go.TButton", background=[("disabled","#789596"),("active","#00574e")])
        style.configure("TRadiobutton", background=BG, foreground=INK)
        style.configure("Horizontal.TProgressbar", background=MINT, troughcolor="#dbe7eb", borderwidth=0)
        def line(bg=BG, pad=22, gap=0):
            bar=tk.Frame(root,bg=bg)
            bar.pack(fill="x",ipady=0,padx=pad,pady=gap)
            return bar
        def button(bar,text,fn,side="left",go=False):
            b=ttk.Button(bar,text=text,command=fn,style="Go.TButton" if go else "TButton")
            b.pack(side=side,padx=3)
            return b
        head=line(NAVY,0)
        tk.Label(head,text="↓  下载万物",font=(font,18,"bold"),fg="white",bg=NAVY).pack(side="left",padx=22,pady=14)
        tk.Label(head,text="DOWN EVERYTHING     /     WINDOWS   5.2.1",font=("Segoe UI",10,"bold"),
                 fg="#95ddd0",bg=NAVY).pack(side="right",padx=24)
        bar=line(gap=(14,6))
        tk.Label(bar,text="粘贴网址   ·   每行一条，最多 100 条",bg=BG,fg=INK,font=(font,11,"bold")).pack(side="left")
        button(bar,"清空输入",lambda:self.entry.delete("1.0","end"),"right")
        button(bar,"粘贴",self.paste,"right")
        self.entry=tk.Text(root,height=3,wrap="none",bg="white",fg=INK,relief="flat",padx=10,pady=8,
                           highlightthickness=1,highlightbackground="#d3e1e5",highlightcolor=MINT,undo=True)
        self.entry.pack(fill="x",padx=24)
        self.entry.bind("<Control-Return>",lambda e:self.start())
        self.entry.focus_set()
        modes=line(gap=(10,5))
        for i,label in enumerate(["自动","选文件","直链","视频","音频","PDF","长图","MHTML","正文"]):
            ttk.Radiobutton(modes,text=label,variable=self.mode,value=MODES[i]).pack(side="left",padx=5)
        bar=line(gap=6)
        self.start_btn=button(bar,"开始下载",self.start,go=True)
        self.pause_btn=button(bar,"暂停队列",self.toggle)
        self.stop_btn=button(bar,"停止",self.cancel)
        self.retry_btn=button(bar,"重试失败",self.retry)
        self.change_btn=button(bar,"更改目录",self.choose,"right")
        button(bar,"打开目录",self.open_dir,"right")
        tk.Label(root,textvariable=self.path,anchor="w",bg=BG,fg=MUTED).pack(fill="x",padx=25,pady=3)
        self.progress=ttk.Progressbar(root,maximum=100)
        self.progress.pack(fill="x",padx=24,pady=(6,3))
        tk.Label(root,textvariable=self.status,anchor="w",bg=BG,fg=MINT).pack(fill="x",padx=24,pady=(0,7))
        row=line(gap=3)
        self.count=tk.StringVar()
        tk.Label(row,textvariable=self.count,bg=BG,fg=INK,font=(font,10,"bold")).pack(side="left")
        self.get_btn=button(row,"下载所选",self.take,"right",True)
        button(row,"全选当前",lambda:self.tree.selection_set(self.tree.get_children()),"right")
        ttk.Entry(row,textvariable=self.filter,width=18).pack(side="right",padx=6)
        tk.Label(row,text="筛选",bg=BG,fg=MUTED).pack(side="right")
        bottom=tk.Frame(root,bg=BG)
        bottom.pack(side="bottom",padx=22,pady=10,fill="x")
        self.fmt=ttk.Combobox(bottom,values=["MP3","WAV","MP4","JPG"],state="readonly",width=7)
        self.fmt.current(0)
        self.fmt.pack(side="left")
        self.convert_btn=button(bottom,"转换目录内文件",self.convert)
        button(bottom,"使用说明",self.help,"right")
        button(bottom,"清空列表",self.clear,"right")
        area=tk.Frame(root,bg="white")
        area.pack(fill="both",expand=True,padx=24,pady=(4,0))
        cols=("name","kind","size","site")
        self.tree=ttk.Treeview(area,columns=cols,show="headings",selectmode="extended")
        for k,label,w in zip(cols,["文件名或任务","类型","大小","来源 / 结果"],[330,80,100,212]):
            self.tree.heading(k,text=label,anchor="w")
            self.tree.column(k,anchor="w",width=w,stretch=k in ("name","site"))
        scroll=ttk.Scrollbar(area,command=self.tree.yview)
        scroll.pack(side="right",fill="y")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(fill="both",expand=True)
        self.tree.tag_configure("error",foreground="#ad3535")
        self.tree.tag_configure("ok",foreground=MINT)
        self.tree.bind("<Double-1>",lambda e:self.take())
        self.render()
        self.update()
        root.after(80,self.poll)

    def help(self):
        messagebox.showinfo("使用说明","每行一个网址，Ctrl + Enter 开始。自动模式会直接保存文件或列出候选。"
            "按 Ctrl 或 Shift 多选，再点下载所选。\n\nPDF、长图、MHTML、正文用于公开网页存档，"
            "存档和动态识别需要系统 Edge。暂停在当前任务完成后生效，停止会清空未开始的队列。"
            "\n\n转换时先将媒体放入当前保存目录。不会自动打开下载文件。"
            "不支持微信视频号、私人登录或受保护内容。完整说明见 ZIP 内的使用说明。")

    def paste(self):
        try:
            value=self.root.clipboard_get()
        except tk.TclError:
            return
        self.entry.delete("1.0","end")
        self.entry.insert("1.0",value)

    def choose(self):
        name=filedialog.askdirectory(title="选择本机 NTFS 文件夹")
        if name:
            self.dest=Path(name)
            self.path.set(name)

    def open_dir(self):
        try:
            self.dest.mkdir(parents=True,exist_ok=True)
            os.startfile(self.dest)
        except OSError:
            self.status.set("无法打开文件夹")

    def convert(self):
        try:
            self.dest.mkdir(parents=True, exist_ok=True)
        except OSError:
            return self.status.set("当前目录无法写入，请更改目录。")
        path=filedialog.askopenfilename(initialdir=self.dest,title="请选择当前保存目录中的音视频文件")
        if not path: return
        if Path(path).parent.resolve()!=self.dest.resolve():
            return self.status.set("请先把音视频放进当前保存目录，或切换保存目录。")
        fmt=self.fmt.get().lower()
        self.add([dict(action="local-media",name=Path(path).name,format="cover" if fmt=="jpg" else fmt)])

    def start(self):
        try:
            batch=requests(self.entry.get("1.0","end"),self.mode.get())
        except ValueError as exc:
            self.status.set(str(exc))
            return "break"
        if not self.job and not self.todo:
            self.clear()
        self.add(batch)
        return "break"

    def take(self):
        if self.job or self.todo: return
        picked=[self.rows[i][1] for i in self.tree.selection() if self.rows[i][1]]
        if picked:
            self.add(picked)
        else:
            self.status.set("请先选择待下载的文件。")

    def add(self, jobs):
        if self.job or self.todo: return
        if not jobs: return
        self.todo.extend(jobs)
        self.paused=False
        self.filter.set("")
        self.next()

    def retry(self):
        jobs,self.failed=self.failed,[]
        self.add(jobs)

    def toggle(self):
        self.paused=not self.paused
        if not self.paused: self.next()
        self.update()

    def cancel(self):
        self.todo.clear()
        self.stop.set()
        self.paused=False
        self.status.set("正在停止…" if self.job else "已停止")
        self.update()

    def close(self):
        self.closing=True
        self.cancel()
        if self.job is None: self.root.destroy()

    def clear(self):
        if self.job or self.todo: return
        self.rows.clear()
        self.failed.clear()
        self.success=0
        self.filter.set("")
        self.progress["value"]=0
        self.status.set("就绪   ·   只保存你有权下载的内容")
        self.update()

    def render(self):
        needle=self.filter.get().casefold()
        self.tree.delete(*self.tree.get_children())
        for i,(values,msg,kind) in self.rows.items():
            if needle in " ".join(values).casefold():
                self.tree.insert("","end",iid=i,values=values,tags=(kind,))
        self.count.set(f"列表  {len(self.tree.get_children())} / {len(self.rows)}")

    def update(self):
        busy=bool(self.job or self.todo)
        for b in (self.start_btn,self.change_btn,self.convert_btn,self.get_btn):
            b.configure(state="disabled" if busy else "normal")
        self.retry_btn.configure(state="normal" if self.failed and not busy else "disabled")
        self.pause_btn.configure(text="继续队列" if self.paused else "暂停队列",
                                 state="normal" if self.todo else "disabled")
        self.stop_btn.configure(state="normal" if busy else "disabled")

    def next(self):
        if self.job or self.paused or not self.todo:
            self.update()
            return
        self.job=self.todo.pop(0)
        self.stop.clear()
        self.progress["value"]=0
        self.status.set(f"正在准备   ·   后续任务 {len(self.todo)}")
        self.update()
        def run():
            result=transfer(self.dest,self.job,self.stop,self.messages.put)
            self.messages.put(result)
        threading.Thread(target=run,daemon=True).start()

    def poll(self):
        while not self.messages.empty():
            e=self.messages.get()
            kind=e["kind"]
            text=e.get("text","")
            self.status.set(text)
            if kind not in ("ok","error","stopped","items","album"):
                import re
                percent=re.search(r"(\d{1,3})%",text)
                if percent: self.progress["value"]=min(100,int(percent[1]))
                continue
            if kind in ("items","album"):
                for row in e["items"]:
                    size=row.get("size") or 0
                    vals=(row["name"],row.get("kind",""),f"{size/1048576:.2f} MB" if size else "—",
                          urlsplit(e["source"]).hostname or "")
                    self.rows[str(len(self.rows))]=(vals,selected(e["source"],row),"pick")
                self.status.set("请选择列表中的文件，再点「下载所选」。")
            elif kind=="ok":
                self.success+=1
                path=Path(e["file"])
                self.rows[str(len(self.rows))]=((path.name,"已保存","—",text),None,kind)
                self.progress["value"]=100
            elif kind=="error":
                self.failed.append(self.job)
                label=self.job.get("name") or self.job.get("suggested") or "任务 "+str(len(self.rows)+1)
                self.rows[str(len(self.rows))]=((label,"失败","—",text),None,kind)
            self.job=None
            if self.closing:
                self.root.destroy()
                return
            self.render()
            if kind in ("ok","error") and self.tree.get_children():
                self.tree.see(self.tree.get_children()[-1])
            if not self.todo and kind=="ok":
                self.status.set(f"已保存 {self.success} 项   ·   失败 {len(self.failed)} 项   ·   {text}")
            self.next()
        self.root.after(80,self.poll)


if __name__=="__main__":
    if WIN:
        ctypes.windll.user32.SetProcessDPIAware()
    app=tk.Tk()
    Window(app)
    app.mainloop()
