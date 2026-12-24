import SwiftUI
import AppKit

let folder = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Downloads/视频保存",isDirectory:true)
let teal = Color(nsColor:NSColor(name:nil) { a in
    a.bestMatch(from:[.darkAqua,.aqua]) == .darkAqua ? NSColor(srgbRed:0.34,green:0.88,blue:0.76,alpha:1) : NSColor(srgbRed:0.015,green:0.44,blue:0.38,alpha:1)
})
let groups = ["all","video","audio","image","document","other"]
let names = ["all":"全部","video":"视频","audio":"音频","image":"图片","document":"文档","other":"其他"]
let symbols = ["video":"play.rectangle.fill","audio":"waveform","image":"photo.fill","document":"doc.text.fill","other":"archivebox.fill"]
let colors: [String:Color] = ["video":.indigo, "audio":.pink, "image":teal, "document":.blue, "other":.orange]

struct Resource: Identifiable, Decodable {
    let url, kind, name, label: String
    let size, width, height: Int?
    let thumb, route: String?
    var sha256:String? = nil
    var id:String { (route ?? "file")+"|"+url }
    var host: String { URL(string:url)?.host ?? "" }
    var format:String {
        let ext = (name as NSString).pathExtension.uppercased()
        return ext.isEmpty || ext.count>9 ? (names[kind] ?? "文件") : ext
    }
    func matches(_ text:String)->Bool {
        text.isEmpty || [name,label,format,host].contains { $0.localizedCaseInsensitiveContains(text) }
    }
}
struct Event: Decodable {
    let kind, text: String
    let file, source, notice: String?
    let items: [Resource]?
}

@MainActor
final class Saver: ObservableObject {
    private let languageDefaults: UserDefaults
    @Published private(set) var language: InterfaceLanguage
    init(languageDefaults: UserDefaults = .standard) {
        self.languageDefaults=languageDefaults
        self.language=InterfaceLanguage.current(in:languageDefaults)
    }
    func toggleLanguage() {
        language = isEnglish ? .chinese : .english
        languageDefaults.set(language.rawValue, forKey:InterfaceLanguage.key)
    }

    @Published var link = "" { didSet { if link != oldValue && !busy { endWatch(); clear() } } }
    @Published var busy = false
    @Published var preview = ""
    @Published var notice = ""
    @Published var message = ""
    @Published var file: URL?
    @Published var state = ""
    @Published var items = [Resource]()
    @Published var filter = "all"
    @Published var search = ""
    @Published var listingOrder = "default"
    @Published var selection = Set<String>()
    @Published var saved = [String:URL]()
    @Published var errors = [String:String]()
    @Published var current: Resource?
    @Published private(set) var handingOff = false
    private var source = ""
    private var queue = [Resource]()
    private var total = 0, failures = 0
    private var process: Process?
    @Published private(set) var waitingForWeChat = false
    private var shareTask: Task<Void, Never>?
    private var lastChange = 0
    private var watchEnd = Date.distantPast

    // Accept one public Channels share, never an arbitrary URL, page text or an
    // old clipboard item. Only the matched share is sent to Tencent for resolution.
    nonisolated static func channelShare(_ text: String) -> String? {
        guard text.utf8.count <= 500 else { return nil }
        let value = text.trimmingCharacters(in:.whitespacesAndNewlines)
        guard value.range(of: #"\Ahttps://weixin\.qq\.com/sph/[a-zA-Z0-9_-]{1,100}/?\z"#,
                          options:.regularExpression) != nil else { return nil }
        return value
    }

    func endWatch() {
        shareTask?.cancel()
        shareTask=nil
        waitingForWeChat=false
    }
    func beginWatch(_ board: NSPasteboard = .general) {
        guard !busy else { return }
        endWatch();unschedule()
        lastChange=board.changeCount
        watchEnd=Date().addingTimeInterval(90)
        waitingForWeChat=true
        shareTask=Task { @MainActor [weak self] in
            while !Task.isCancelled {
                do { try await Task.sleep(nanoseconds:300_000_000) } catch { return }
                guard let self, self.waitingForWeChat else { return }
                await self.pollShare(board)
            }
        }
    }
    private func pollShare(_ pb: NSPasteboard) async {
        guard Date()<watchEnd && !busy else { endWatch();return }
        // Only the first change after the user presses the one-shot button.
        guard pb.changeCount != lastChange else {return}
        do { try await Task.sleep(nanoseconds:120_000_000) } catch {return}
        let serial=pb.changeCount
        var possibleURL=true
        if #available(macOS 15.4, *) {
            do {
                let flags=try await pb.detectedPatterns(for: [\NSPasteboard.DetectedValues.probableWebURL])
                possibleURL = !flags.isEmpty
            } catch { possibleURL=false }
        }
        guard !Task.isCancelled, waitingForWeChat, !busy else {return}
        endWatch()
        guard possibleURL, serial==pb.changeCount else {
            clear(); state="error"; message="未识别到网址，已停止接收。可直接粘贴视频号链接。"; return
        }
        acceptShare(pb)
    }
    func acceptShare(_ pb: NSPasteboard = .general) {
        guard !busy else {return}
        endWatch()
        let serial=pb.changeCount
        guard let items=pb.pasteboardItems,items.count==1,let item=items.first,
              !item.types.contains(where: { ["org.nspasteboard.ConcealedType",
                "org.nspasteboard.TransientType"].contains($0.rawValue) }),
              let text=item.string(forType:.string) ?? item.string(forType:.URL),
              let value=Self.channelShare(text), serial==pb.changeCount else {
            clear();state="error";message="没有读到单条视频号链接。请在微信分享菜单中点「复制链接」。";return
        }
        link=value
        start("wechat")
    }
    var isWX: Bool {Entry.site(link)=="微信视频号"}
    var isYouTube: Bool { Entry.looksYouTube(link) }
    // Start only after an explicit edit in this app. Do not monitor the system clipboard.
    @Published var page = "home"
    @Published var mode = "auto"
    @Published var exportFormat = "pdf"
    @Published var pasteStarts = UserDefaults.standard.object(forKey:"PasteStarts") as? Bool ?? true {
        didSet { UserDefaults.standard.set(pasteStarts,forKey:"PasteStarts"); if !pasteStarts {unschedule()} }
    }
    @Published var useLogin = UserDefaults.standard.object(forKey:"OptInDownloadSession52") as? Bool ?? false {
        didSet {UserDefaults.standard.set(useLogin,forKey:"OptInDownloadSession52")}
    }
    @Published var batchInput = ""
    @Published var jobs:[Job] = []
    @Published var batchNote = ""
    @Published var activeJob:Int?
    @Published var library:[LocalItem]=[]
    // Only persist the ID and output type of a single active YouTube task.
    // Never retain arbitrary URLs, query parameters, or an authentication choice.
    private var recoveryStore:UserDefaults?
    private let recoveryKey="ActiveYouTubeTransferV1"
    private var terminating=false
    @Published private(set) var recovering=false
    func restoreDownload(from prefs:UserDefaults = .standard) {
        guard !busy, recoveryStore==nil else {return}
        recoveryStore=prefs
        guard let item=prefs.dictionary(forKey:recoveryKey) as? [String:String] else {return}
        prefs.removeObject(forKey:recoveryKey)
        guard pasteStarts,link.isEmpty,page=="home",let id=item["video"],let type=item["format"],
              ["audio","video"].contains(type),let video=YouTubeVideo("https://youtu.be/"+id),video.id==id else {return}
        link=video.watchURL
        mode=type=="audio" ? "audio":"auto"
        schedule(link,restoring:true)
    }
    func prepareForExit(){
        terminating=true
        endWatch();unschedule()
        if busy {cancel()}
    }
    private var pending:Task<Void,Never>?
    private var scanTask:Task<Void,Never>?
    @Published private(set) var scheduled=false
    private var lastRequest=[String:String]()
    private var reviewing:UUID?
    private var retryIndex:Int?
    @Published private(set) var stopping=false
    var hasYouTubeWindow: Bool {
        FileManager.default.fileExists(atPath:FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent(".local/share/video-save/youtube-chrome/.videosave-youtube-v1").path)
    }
    var singleVideo: YouTubeVideo? { YouTubeVideo(link) }
    func refreshLibrary() {
        scanTask?.cancel()
        scanTask=Task { @MainActor [weak self] in
            let found=await Task.detached(priority:.utility) {LocalItem.list(in:folder)}.value
            if !Task.isCancelled {self?.library=found}
        }
    }
    func openLogin() {
        guard !busy, !handingOff else {return}
        endWatch();unschedule()
        handingOff=true
        Task { @MainActor in
            defer {handingOff=false}
            guard await Task.detached(priority:.userInitiated,operation:{GrabberApp.verified()}).value else {
                clear();state="error";message="没有找到签名匹配的 Video Grabber。仍可使用公开下载。";return
            }
            do {
                _ = try await NSWorkspace.shared.openApplication(at:GrabberApp.location,configuration:NSWorkspace.OpenConfiguration())
            } catch {
                clear();state="error";message="无法打开 Video Grabber，请检查安装。"
            }
        }
    }
    func unschedule() {
        pending?.cancel();pending=nil;scheduled=false;recovering=false
    }
    // Keyboard edits and paste commands have different semantics. In particular,
    // replacing a selection with the same URL need not change the string at all.
    func typeLink(_ text:String) {
        guard !busy else {return}
        unschedule()
        link=text
    }
    @discardableResult
    func pasteLink(_ text:String,submit:Bool=false) -> Bool {
        guard !busy,!handingOff,["home","archive"].contains(page),text.utf8.count<=48000 else {return false}
        let value=text.trimmingCharacters(in:.whitespacesAndNewlines)
        let next:String
        let explicit=Entry.webLinks(value)
        if page=="home",Entry.miniPath(value) {
            next=value
        } else if page=="home",explicit.count>1 || (value.contains(where:{$0.isWhitespace}) && Entry.batch(value).count>1) {
            navigate("batch")
            batchInput+=(batchInput.isEmpty ? "" : "\n")+value
            batchNote="已识别多条链接。请确认后开始下载。"
            return true
        } else if page=="home",explicit.count==1,let address=explicit.first,Entry.site(address) != nil {
            next=address
        } else if Entry.isWeb(value) {
            next=value
        } else if page=="home",let video=YouTubeVideo(value) {
            next=video.watchURL
        } else {return false}
        endWatch()
        if link==next {clear()} else {link=next}
        if submit {start()}
        else if pasteStarts && page=="home" && (!isYouTube || singleVideo != nil) {schedule(next)}
        return true
    }
    static func pasteText(_ pb:NSPasteboard) -> String? {
        guard let items=pb.pasteboardItems,items.count==1,let item=items.first,
              !item.types.contains(where:{["org.nspasteboard.ConcealedType","org.nspasteboard.TransientType"].contains($0.rawValue)}),
              let value=item.string(forType:.URL) ?? item.string(forType:.string),value.utf8.count<=48000 else {return nil}
        return value
    }
    private func schedule(_ next:String,restoring:Bool=false){
        recovering=restoring
        scheduled=true
        pending=Task { @MainActor [weak self] in
            do {try await Task.sleep(nanoseconds:restoring ? 3_000_000_000 : 560_000_000)} catch {return}
            guard let self, !Task.isCancelled,self.scheduled,self.page=="home",self.link==next else {return}
            self.pending=nil;self.scheduled=false;self.recovering=false
            self.start()
        }
    }
    func importEntries(_ text:String) {
        guard !busy else {return}
        let links=Entry.batch(text)
        guard !links.isEmpty else {return}
        if links.count>1 || page=="batch" {
            navigate("batch")
            batchInput+=(batchInput.isEmpty ? "" : "\n")+text
            batchNote="请确认网址后开始下载。"
        } else {
            if page != "archive" {navigate("home")}
            pasteLink(links[0])
        }
    }
    func navigate(_ next:String) {
        guard !busy else {return}
        endWatch();unschedule()
        if page != next {
            if page=="archive" || next=="archive" {clear()}
            page=next
        }
        refreshLibrary()
    }
    func request(_ input:String,_ intent:String,again:Bool=false) -> [String:String]? {
        if Entry.miniPath(input) {return ["action":"mini-share","link":input,"choice":intent]}
        if let video=YouTubeVideo(input) {
            if intent=="pick" {return ["action":"download","link":video.watchURL]}
            if intent != "direct" {
                return ["action":intent=="audio" ? "youtube-audio" : "youtube-download","link":video.watchURL,
                        "mode":useLogin ? "signed" : "public","again":again ? "yes":"no"]
            }
        }
        if Entry.looksYouTube(input) {return nil}
        if let site=Entry.site(input) {
            if site=="微信视频号",["auto","video","batch"].contains(intent) {
                return ["action":"wechat","link":input]
            }
            if intent=="pick" {return ["action":"download","link":input,"choice":"pick"]}
        }
        let action=["video":"single-video","audio":"single-audio","direct":"direct","batch":"batch"][intent] ?? "download"
        return ["action":action,"link":input]
    }
    func convert(_ entry:LocalItem, _ kind:String) {
        guard !busy else {return}
        navigate("home");link="";clear()
        run(["action":"local-media","name":entry.url.lastPathComponent,"format":kind])
    }
    func prepareBatch(_ text:String) {
        guard !busy else {return}
        let result=Entry.batch(text)
        guard !result.isEmpty else {batchNote="请粘贴有效的 HTTP 或 HTTPS 网址，每行一条。";return}
        guard result.count<=100 else {batchNote="每批最多 100 个不同网址，请分批添加。";return}
        var known=Set(jobs.map{$0.link})
        let fresh=result.filter{known.insert($0).inserted}
        guard known.count<=100 else {batchNote="队列最多 100 项，请先移除不再需要的任务。";return}
        jobs.append(contentsOf:fresh.map{Job(link:$0)})
        batchInput="";batchNote=fresh.isEmpty ? "网址已在队列中。" : "已添加 \(fresh.count) 项，相同视频或网址只保留一条。"
    }
    func retryJob(_ index:Int) {
        guard !busy,jobs.indices.contains(index),jobs[index].status=="失败" else {return}
        jobs[index].status="等待";retryIndex=index;runBatch()
    }
    func runBatch() {
        guard !busy,activeJob==nil else {return}
        unschedule();endWatch();clear()
        advanceJobs()
    }
    private func advanceJobs() {
        activeJob=nil;busy=false
        while let i=retryIndex ?? jobs.firstIndex(where:{$0.status=="等待"}) {
            if jobs[i].status != "等待" {break}
            guard let req=request(jobs[i].link,"batch") else {
                jobs[i].status="失败";jobs[i].detail="请使用单条视频或文件链接。";continue
            }
            clear();activeJob=i;jobs[i].status="下载中";jobs[i].detail=""
            batchNote="正在处理第 \(i+1) 项，共 \(jobs.count) 项"
            run(req)
            if !busy {jobs[i].status="失败";jobs[i].detail=message;activeJob=nil;continue}
            return
        }
        retryIndex=nil
        summarizeJobs()
        clear();refreshLibrary()
    }
    private func summarizeJobs() {
        batchNote="已完成 \(jobs.filter{$0.status=="完成"}.count) 项   ·   待挑选 \(jobs.filter{$0.status=="待挑选"}.count) 项   ·   失败 \(jobs.filter{$0.status=="失败"}.count) 项"
    }
    func reviewJob(_ job:Job) {
        guard !busy else {return}
        navigate("home");link=job.link;clear()
        if let event=job.review {
            reviewing=job.id
            saved=job.saved.filter{FileManager.default.fileExists(atPath:$0.value.path)}
            items=event.items ?? [];notice=event.notice ?? "";source=event.source ?? link;state="items";message=event.text
        } else if let path=job.file {file=path;state="ok";message=job.detail}
        else {state="error";message=job.detail}
    }
    func retryLast() {
        guard !busy,canResume else {return}
        var req=lastRequest
        if req["mode"] != nil {req["mode"]=useLogin ? "signed":"public"}
        clear();run(req)
    }
    var canResume:Bool {
        state=="stopped" && ["direct","download","mini-share","wechat","single-audio","single-video","youtube-download",
                              "youtube-audio","archive","local-media","res"].contains(lastRequest["action"] ?? "")
    }
    var visible: [Resource] {
        let matches=items.filter{ (filter=="all" || $0.kind==filter) && ($0.matches(search) || (isEnglish && (t($0.label).localizedCaseInsensitiveContains(search) || category($0.kind).localizedCaseInsensitiveContains(search)))) }
        switch listingOrder {
        case "size": return matches.sorted{($0.size ?? -1)>($1.size ?? -1)}
        case "dimensions": return matches.sorted{
            Double($0.width ?? 0)*Double($0.height ?? 0) > Double($1.width ?? 0)*Double($1.height ?? 0)
        }
        case "name": return matches.sorted{$0.name.localizedStandardCompare($1.name) == .orderedAscending}
        default: return matches
        }
    }
    var available:Set<String> { Set(visible.map(\.id)).subtracting(saved.keys) }
    var allSelected:Bool { !available.isEmpty && available.isSubset(of:selection) }
    func toggleVisible() {
        let ids=available
        if ids.isSubset(of:selection) {selection.subtract(ids)} else {selection.formUnion(ids)}
    }
    func clear() {
        state="";preview="";message="";notice="";file=nil
        unschedule()
        reviewing=nil;items=[];selection=[];source="";filter="all";search="";listingOrder="default"
        saved=[:];errors=[:];current=nil;queue=[]
    }
    var emptyLink: Bool { link.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty }
    func pasteAndStart() {
        guard !busy else {return}
        endWatch()
        guard let value=Self.pasteText(.general) else {
            message="剪贴板里没有可用的网址。";state="error";return
        }
        if !pasteLink(value,submit:true) {
            guard value.range(of:#"(?i)https?://"#,options:.regularExpression) != nil else {
                message="剪贴板里没有可用的网址。";state="error";return
            }
            link=value.trimmingCharacters(in:.whitespacesAndNewlines)
            start()
        }
    }
    func start(_ action: String = "download") {
        guard !busy, !handingOff else{return}
        endWatch();clear()
        if action=="download" && page=="archive" {
            run(["link":link,"action":"archive","format":exportFormat]);return
        }
        if action=="download" || action=="again" {
            guard let req=request(link,mode,again:action=="again") else {
                state="error";message=mode=="direct" ? "YouTube 播放页请切换到自动、视频或音频。" : "请粘贴单条 YouTube 视频、短链接或 Shorts 地址。";return
            }
            run(req)
        } else {run(["link":link,"action":action])}
    }
    func download(_ batch:[Resource]) {
        guard !busy, !batch.isEmpty else {return}
        endWatch()
        queue=batch; total=batch.count;failures=0;file=nil
        advance()
    }
    func advance() {
        guard !queue.isEmpty else {
            current=nil
            busy=false
            state=failures==0 ? "ok":"error"
            refreshLibrary()
            if total>1 {
                message = "已保存 \(total-failures) 个文件" + (failures>0 ? "，\(failures) 个未完成，可重新下载。":"。")
            } else if failures==0, let file {
                message="已保存  "+file.lastPathComponent
            }
            return
        }
        let r=queue.removeFirst()
        current=r
        errors[r.id]=nil
        var req=["link":r.url,"action":"item","source":source,"suggested":r.name,"route":r.route ?? "file"]
        if let checksum=r.sha256 {req["sha256"]=checksum}
        run(req)
    }
    var progressLabel: String {
        guard current != nil && total>1 else {return ""}
        return "\(total-queue.count)/\(total)  ·  "
    }
    private func run(_ request:[String:String]) {
        lastRequest=request
        let task=Process(), input=Pipe(), output=Pipe()
        task.executableURL=FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".local/share/down-everything/5.2/bin/python")
        task.arguments=["-I","-B","-u",Bundle.main.url(forResource:"save",withExtension:"py")!.path]
        var env=ProcessInfo.processInfo.environment
        env["PATH"]="/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"
        task.environment=env
        task.standardInput=input;task.standardOutput=output;task.standardError=FileHandle.nullDevice
        state="status";message="正在准备…";busy=true
        do {
            let body=try JSONEncoder().encode(request)
            guard body.count < 160000 else {
                busy=false; state="error"; message="链接过长，请只保留一条网址。";current=nil;queue=[];return
            }
            try task.run()
            process=task
            if pasteStarts,activeJob==nil,let action=request["action"],
               ["youtube-download","youtube-audio"].contains(action),
               let id=YouTubeVideo(request["link"] ?? "")?.id {
                recoveryStore?.set(["video":id,"format":action=="youtube-audio" ? "audio":"video"],forKey:recoveryKey)
            }
            DispatchQueue.global(qos:.userInitiated).async {
                let writer=input.fileHandleForWriting
                try? writer.write(contentsOf:body)
                try? writer.close()
                let reader=output.fileHandleForReading
                var buffer=Data()
                while true {
                    let chunk=reader.availableData
                    if chunk.isEmpty {break}
                    buffer.append(chunk)
                    while let end=buffer.firstIndex(of:10) {
                        let line=buffer[..<end]
                        if let event=try? JSONDecoder().decode(Event.self,from:line) {
                            DispatchQueue.main.async { [weak self] in self?.receive(event,task) }
                        }
                        buffer.removeSubrange(...end)
                    }
                }
                DispatchQueue.main.async { [weak self] in self?.finished(task) }
            }
        } catch {
            if task.isRunning { task.terminate() }
            process=nil;current=nil;queue=[];busy=false
            state="error";message=l("请先运行安装包中的 setup.command，再重试。","Run setup.command from the release folder, then retry.")
        }
    }
    private func receive(_ event:Event,_ task:Process) {
        guard task === process else{return}
        if stopping && event.kind != "ok" {return}
        if event.kind=="preview" { preview=event.text;return }
        if event.kind=="items",let i=activeJob {jobs[i].review=event}
        if ["items","partial","album"].contains(event.kind), let rows=event.items {
            selection.formIntersection(rows.map(\.id))
            if !rows.contains(where:{$0.kind==filter}) {filter="all"}
            notice=event.notice ?? ""
            items=rows;source=event.source ?? link
        }
        message=event.kind=="items" && event.text==notice ? "已列出其他公开文件。" : event.text
        state=event.kind
        if let path=event.file {
            file=URL(fileURLWithPath:path)
            if activeJob==nil && current==nil {refreshLibrary()}
            if let r=current {
                saved[r.id]=file;selection.remove(r.id)
                if let id=reviewing, let i=jobs.firstIndex(where:{$0.id==id}) {
                    jobs[i].saved=saved
                    jobs[i].detail="已保存 \(saved.count) / \(items.count) 个文件"
                    jobs[i].status = saved.count==items.count ? "完成":"待挑选"
                    summarizeJobs()
                }
            }
        }
    }
    private func finished(_ task:Process) {
        guard task === process else{return}
        process=nil
        if terminating {return}
        recoveryStore?.removeObject(forKey:recoveryKey)
        if stopping {
            stopping=false;busy=false;queue=[];current=nil;refreshLibrary()
            if let i=activeJob {
                let done=state=="ok" && file != nil
                jobs[i].status=done ? "完成":"等待"
                if done {jobs[i].file=file;jobs[i].detail=message}
                activeJob=nil;retryIndex=nil;lastRequest=[:]
                clear();batchNote="队列已暂停。未完成的任务可继续下载。"
            } else if state != "ok" {
                state="stopped";message="已停止。支持续传的文件直链会保留进度。"
            }
            return
        }
        // Only explicit auto mode can start a small, validated album.
        if state=="album",activeJob==nil,current==nil,mode=="auto",page=="home",
           lastRequest["action"]=="download",!items.isEmpty,items.count<=40,
           items.allSatisfy({$0.kind=="image" && $0.route=="album-image"}) {
            busy=false;download(items);return
        }
        if !["login","ok","error","items"].contains(state) {
            state="error";message="任务中断，请重新尝试。"
        }
        if let i=activeJob {
            jobs[i].status = state=="items" ? "待挑选" : (file != nil && state=="ok" ? "完成" : "失败")
            jobs[i].detail=message;jobs[i].file=file
            advanceJobs();return
        }
        if let r=current {
            if saved[r.id]==nil { failures+=1;errors[r.id]=message }
            advance()
        } else { busy=false }
    }
    func cancel() {
        unschedule()
        guard !stopping, let task=process else {return}
        if !terminating {recoveryStore?.removeObject(forKey:recoveryKey)}
        stopping=true
        if state != "ok" { message="正在停止…" }
        if task.isRunning { task.terminate() }
    }
}

@MainActor
final class Life: NSObject, NSApplicationDelegate {
    let saver = Saver()
    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.activate(ignoringOtherApps:true)
        saver.restoreDownload()
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender:NSApplication)->Bool { true }
    func applicationShouldTerminate(_ sender:NSApplication)->NSApplication.TerminateReply {
        saver.prepareForExit()
        return .terminateNow
    }
}

struct ResourceIcon: View {
    let kind: String
    var thumb: String? = nil
    var body: some View {
        let color=colors[kind] ?? teal
        ZStack {
            RoundedRectangle(cornerRadius:8).fill(color.opacity(0.11))
            if let thumb, let data=Data(base64Encoded:thumb), let image=NSImage(data:data) {
                Image(nsImage:image).resizable().scaledToFill().frame(width:36,height:36).clipShape(RoundedRectangle(cornerRadius:7))
            } else {
                Image(systemName:symbols[kind] ?? "doc").font(.system(size:17,weight:.medium)).foregroundStyle(color)
            }
        }.frame(width:36,height:36)
    }
}

struct ResourceRow: View {
    let item: Resource
    @ObservedObject var saver:Saver
    var body: some View {
        let id=item.id, file=saver.saved[id], error=saver.errors[id]
        HStack(spacing:13) {
            Toggle(isOn: Binding(get:{saver.selection.contains(id)},set:{ on in
                if on { saver.selection.insert(id) } else { saver.selection.remove(id) }
            })) {
                HStack(spacing:12) {
                    ResourceIcon(kind:item.kind,thumb:item.thumb)
                    VStack(alignment:.leading,spacing:3) {
                        HStack(spacing:9) {
                            Text(item.name).font(.system(size:13,weight:.medium)).lineLimit(1).truncationMode(.middle).layoutPriority(1)
                            if !item.label.isEmpty && item.name != item.label {
                                Text(saver.t(item.label)).font(.callout).foregroundStyle(.secondary).lineLimit(1)
                            }
                        }
                        if let error {
                            Text(saver.t(error)).foregroundStyle(.orange).font(.caption).lineLimit(1).help(saver.t(error))
                        } else {
                            Text(saver.detail(for:item)).foregroundStyle(.secondary).font(.caption).lineLimit(1)
                        }
                    }
                    Spacer(minLength:0)
                }.padding(.leading,6).contentShape(Rectangle())
            }
            .toggleStyle(.checkbox).disabled(saver.current != nil || file != nil)
            if let file {
                Button { NSWorkspace.shared.activateFileViewerSelecting([file]) } label:{
                    Label(saver.l("已保存","Saved"),systemImage:"checkmark.circle.fill").font(.callout).foregroundStyle(teal)
                }.buttonStyle(.plain).help(saver.l("在访达中显示","Show in Finder"))
            } else if saver.current?.id==id {
                ProgressView().controlSize(.small).padding(.trailing,8)
            } else {
                Button {saver.download([item])} label:{
                    Image(systemName:error==nil ? "arrow.down.circle":"arrow.clockwise.circle").font(.system(size:19)).frame(width:30,height:30)
                }.buttonStyle(.plain).foregroundStyle(teal).disabled(saver.busy)
                    .accessibilityLabel(saver.l("下载 ","Download ")+item.name).help(saver.l("下载 ","Download ")+item.name)
            }
        }.padding(.horizontal,15).frame(height:54)
    }
}

struct Results:View {
    @ObservedObject var saver:Saver
    var body:some View {
        let rows=saver.visible
        VStack(alignment:.leading,spacing:10) {
            HStack(spacing:8) {
                Picker(saver.l("文件类型","File type"),selection:$saver.filter) {
                    ForEach(groups,id:\.self) { key in
                        let n=key=="all" ? saver.items.count : saver.items.filter{$0.kind==key}.count
                        if n>0 { Text(saver.category(key)+" "+String(n)).tag(key) }
                    }
                }.labelsHidden().pickerStyle(.segmented).fixedSize()
                Spacer(minLength:0)
                HStack(spacing:5) {
                    Image(systemName:"magnifyingglass").foregroundStyle(.secondary)
                    TextField(saver.l("搜索文件","Search files"),text:$saver.search).textFieldStyle(.plain)
                    if !saver.search.isEmpty {
                        Button { saver.search="" } label:{Image(systemName:"xmark.circle.fill").foregroundStyle(.secondary)}.buttonStyle(.plain).accessibilityLabel(saver.l("清空搜索","Clear search"))
                    }
                }.padding(.horizontal,8).frame(minWidth:95,maxWidth:172,minHeight:25)
                    .background(.primary.opacity(0.055),in:RoundedRectangle(cornerRadius:7))
            }
            VStack(spacing:0) {
                HStack(spacing:12) {
                    Toggle(saver.l("全选当前列表","Select all shown"),isOn:Binding(get:{saver.allSelected},set:{_ in saver.toggleVisible()}))
                        .toggleStyle(.checkbox).disabled(saver.current != nil || saver.available.isEmpty)
                    Text(saver.l("共 \(rows.count) 项",rows.count==1 ? "1 item":"\(rows.count) items")).foregroundStyle(.secondary)
                    Picker(saver.l("排序","Sort"),selection:$saver.listingOrder) {
                        Text(saver.l("推荐顺序","Recommended")).tag("default")
                        Text(saver.l("大文件优先","Largest first")).tag("size")
                        Text(saver.l("高分辨率优先","Highest resolution")).tag("dimensions")
                        Text(saver.l("文件名","Filename")).tag("name")
                    }.pickerStyle(.menu).labelsHidden().fixedSize().help(saver.l("按可获取的文件信息排序","Sort by available file details"))
                    Spacer()
                    if !saver.selection.isEmpty {
                        Button(saver.l("清空选择","Deselect all")) {saver.selection=[]}.buttonStyle(.plain).foregroundStyle(teal).disabled(saver.current != nil)
                    }
                }.font(.callout).padding(.horizontal,15).frame(height:35).background(.primary.opacity(0.035))
                Divider()
                if rows.isEmpty {
                    VStack(spacing:10) {
                        Text(saver.l("没有匹配的文件","No matching files")).foregroundStyle(.secondary)
                        Button(saver.l("清空搜索","Clear search")) {saver.search=""}
                    }.frame(maxWidth:.infinity,maxHeight:.infinity)
                } else {
                    ScrollView {
                        LazyVStack(spacing:0) {
                            ForEach(rows) { item in
                                ResourceRow(item:item,saver:saver)
                                if item.id != rows.last?.id {Divider().padding(.leading,45)}
                            }
                        }
                    }.id(saver.filter+saver.search+saver.listingOrder)
                }
            }.background(Color(nsColor:.textBackgroundColor),in:RoundedRectangle(cornerRadius:12))
                .clipShape(RoundedRectangle(cornerRadius:12))
                .overlay(RoundedRectangle(cornerRadius:12).stroke(.secondary.opacity(0.18)))
        }
    }
}

#if !VIDEO_SAVE_TESTS
@main
struct DownloadEverythingApp: App {
    @NSApplicationDelegateAdaptor(Life.self) var life
    var body: some Scene {
        Window(Text(InterfaceLanguage.current(in:.standard).appName), id:"main") {
            LocalizedWorkspace(saver:life.saver)
        }.windowResizability(.contentMinSize).defaultSize(width:1040,height:730)
        .windowToolbarStyle(.unifiedCompact)
        .commands {CommandGroup(replacing:.newItem){}}
    }
}
#endif
