import AppKit
import SwiftUI
import UniformTypeIdentifiers

struct Job: Identifiable {
    var id=UUID()
    let link:String
    var status="等待", detail=""
    var file:URL?
    var review:Event?
    var saved=[String:URL]()
}

struct LocalItem:Identifiable {
    let url:URL, bytes:Int64, date:Date, kind:String
    var id:URL {url}
    var title:String {url.lastPathComponent}
    var convertible:Bool {
        ["mp4","m4v","mkv","mov","webm","mp3","m4a","wav","flac","opus","ogg","ts","aac","avi","aiff","weba","mka"].contains(url.pathExtension.lowercased())
    }
    static func list(in folder:URL)->[Self] {
        let fields:Set<URLResourceKey>=[.isRegularFileKey,.isSymbolicLinkKey,.fileSizeKey,.creationDateKey,.contentModificationDateKey]
        let files=(try? FileManager.default.contentsOfDirectory(at:folder,includingPropertiesForKeys:Array(fields),options:[.skipsHiddenFiles])) ?? []
        return files.compactMap { u -> Self? in
            guard let info=try? u.resourceValues(forKeys:fields),info.isRegularFile==true,info.isSymbolicLink==false else {return nil}
            let ext=u.pathExtension.lowercased()
            if ["part","download","crdownload","ytdl","tmp"].contains(ext) || u.lastPathComponent.range(of:#"\.f\d+\.\w+$"#,options:.regularExpression) != nil {return nil}
            let type=UTType(filenameExtension:ext)
            let k:String
            if type?.conforms(to:.audio)==true || ["mp3","flac","opus","wav","m4a","weba","ogg"].contains(ext) {k="audio"}
            else if type?.conforms(to:.movie)==true || ["mkv","mp4","webm","ts"].contains(ext) {k="video"}
            else if type?.conforms(to:.image)==true {k="image"}
            else if type?.conforms(to:.text)==true || ["pdf","doc","docx","ppt","pptx","xls","xlsx","mhtml","epub","md"].contains(ext) {k="document"}
            else {k="other"}
            return LocalItem(url:u,bytes:Int64(info.fileSize ?? 0),date:max(info.creationDate ?? .distantPast,info.contentModificationDate ?? .distantPast),kind:k)
        }.sorted {$0.date > $1.date}
    }
}

private let ocean=Color(red:0.02,green:0.43,blue:0.37)
private let secondaryInk=Color(nsColor:.secondaryLabelColor)
private let stroke=Color.primary.opacity(0.09)
private struct Surface:ViewModifier {
    func body(content:Content)->some View {
        content.background(Color(nsColor:.textBackgroundColor).opacity(0.8),in:RoundedRectangle(cornerRadius:15))
          .overlay(RoundedRectangle(cornerRadius:15).stroke(stroke,lineWidth:1))
    }
}
private extension View {
    func surface()->some View {modifier(Surface())}
    func primaryAction()->some View {buttonStyle(.borderedProminent).tint(ocean).controlSize(.large)}
}
private func folderOpen(){
    do {try FileManager.default.createDirectory(at:folder,withIntermediateDirectories:true);NSWorkspace.shared.open(folder)}
    catch {NSApp.presentError(error)}
}
private func reveal(_ file:URL) {NSWorkspace.shared.activateFileViewerSelecting([file])}

struct DownloadWorkspace: View {
    @ObservedObject var saver:Saver
    @State private var logout=false
    @State private var clearYouTube=false
    @State private var filter="all"
    @State private var query=""
    @State private var inputFocused=false
    @Environment(\.colorScheme) private var scheme
    private var busy:Bool {saver.busy || saver.handingOff}
    private var archive:Bool {saver.page=="archive"}
    private var dark:Bool {scheme == .dark}
    private var areas:[(String,String,String)] {[
        ("home",saver.l("新建下载","New download"),"arrow.down.circle"),
        ("batch",saver.l("批量队列","Queue"),"square.stack.3d.up"),
        ("archive",saver.l("网页存档","Web archive"),"doc.richtext"),
        ("library",saver.l("文件库","Library"),"folder")
    ]}
    private var formats:[(String,String,String,String)] {[
        ("pdf",saver.l("PDF 文档","PDF"),saver.l("适合阅读和打印","Read or print"),"doc.richtext"),
        ("png",saver.l("长截图","Screenshot"),saver.l("整页保存为 PNG","Full-page PNG"),"photo"),
        ("mhtml",saver.l("离线网页","Offline page"),saver.l("打包页面和图片","Include images"),"globe"),
        ("md","Markdown",saver.l("提取正文和链接","Text and links"),"text.alignleft")
    ]}
    private var modes:[(String,String)] {[
        ("auto",saver.l("自动","Auto")),("pick",saver.l("选文件","Pick files")),
        ("video",saver.l("视频","Video")),("audio",saver.l("音频","Audio")),
        ("direct",saver.l("文件直链","Direct"))
    ]}
    private var title:String {areas.first{$0.0==saver.page}?.1 ?? saver.l("新建下载","New download")}
    var layout:some View {
        HStack(spacing:0) {
            sidebar
            Divider()
            VStack(alignment:.leading,spacing:19) {
                top
                switch saver.page {
                case "batch":BatchView(saver:saver)
                case "library":library
                default: composer; detail
                }
                bottom
            }.padding(.horizontal,26).padding(.vertical,21)
             .background(dark ? Color(white:0.105) : Color(red:0.965,green:0.972,blue:0.978))
        }.frame(minWidth:940,idealWidth:1040,minHeight:650,idealHeight:730)
         .tint(teal)
    }
    var observing:some View {
        layout
         .onAppear {saver.refreshLibrary();inputFocused=true}
         .dropDestination(for:String.self) { values,_ in
             let text=values.joined(separator:"\n")
             guard !busy,!Entry.batch(text).isEmpty else {return false}
             saver.importEntries(text);return true
         }
         .onChange(of: busy) {
             // Re-arm the URL entry for the next paste, without focusing other pages.
             if busy {inputFocused=false}
             else if saver.page=="home" && (saver.items.isEmpty || saver.items.allSatisfy{$0.route=="album-image"}) {inputFocused=true}
         }
         .onChange(of: saver.page) { inputFocused = ["home", "archive"].contains(saver.page) }
         .onReceive(NotificationCenter.default.publisher(for:NSApplication.didBecomeActiveNotification)){_ in saver.refreshLibrary()}
    }
    var confirming:some View {
        observing
         .alert(saver.l("清除本机的元宝登录状态？","Sign out of Yuanbao on this Mac?"),isPresented:$logout) {
            Button(saver.l("取消","Cancel"),role:.cancel){}
            Button(saver.l("清除","Sign out"),role:.destructive){saver.navigate("home");saver.start("logout")}
         } message:{Text(saver.l("已保存的文件不受影响。","Your saved files will stay on this Mac."))}
    }
    var body:some View {
        confirming
         .alert(saver.l("清除旧版 YouTube 专用 Chrome 资料？","Delete the old YouTube Chrome profile?"),isPresented:$clearYouTube) {
            Button(saver.l("取消","Cancel"),role:.cancel){}
            Button(saver.l("清除旧资料","Delete profile"),role:.destructive){saver.navigate("home");saver.start("yt-clear")}
         } message:{Text(saver.l("只删除旧版专用窗口的历史记录、登录和设置。不会影响日常 Chrome 和 Video Grabber。","This removes history, sign-ins and settings from the old YouTube profile only. Your regular Chrome profile and Video Grabber are unaffected."))}
    }
    var sidebar:some View {
        VStack(alignment:.leading,spacing:7) {
            HStack(spacing:10) {
                Image(systemName:"arrow.down.to.line.compact").font(.system(size:19,weight:.bold)).foregroundStyle(.white)
                    .frame(width:36,height:36).background(LinearGradient(colors:[Color(red:0.02,green:0.66,blue:0.52),ocean],startPoint:.topLeading,endPoint:.bottomTrailing),in:RoundedRectangle(cornerRadius:11))
                Text(saver.appName).font(.system(size:saver.isEnglish ? 15:17,weight:.semibold)).fixedSize()
            }.padding(.leading,9).padding(.bottom,26)
            Text(saver.l("工作区","Workspace")).font(.caption.weight(.medium)).foregroundStyle(.secondary).padding(.leading,11).padding(.bottom,2)
            ForEach(areas,id:\.0) { id,text,icon in
                Button {
                    saver.navigate(id)
                    if id=="library" {filter="all";query=""}
                } label:{
                    HStack(spacing:10) {
                        Image(systemName:icon).frame(width:20).font(.system(size:15,weight:.medium))
                        Text(text).font(.system(size:14,weight:saver.page==id ? .semibold:.regular))
                        Spacer(minLength:2)
                        if id=="library" || (id=="batch" && !saver.jobs.isEmpty) {
                            Text(String(id=="library" ? saver.library.count : saver.jobs.count)).font(.caption.monospacedDigit()).foregroundStyle(.secondary)
                        }
                    }.padding(.horizontal,12).frame(height:39)
                        .background(saver.page==id ? teal.opacity(dark ? 0.16:0.115) : .clear,in:RoundedRectangle(cornerRadius:10))
                        .foregroundStyle(saver.page==id ? teal : Color.primary).contentShape(Rectangle())
                }.buttonStyle(.plain).disabled(busy && id != saver.page)
            }
            Divider().padding(.vertical,12).padding(.horizontal,10)
            Text(saver.l("工具","Tools")).font(.caption.weight(.medium)).foregroundStyle(.secondary).padding(.leading,11)
            Menu {
                Button(saver.l("接收下一条视频号链接（元宝）","Receive the next Channels link via Yuanbao")){saver.navigate("home");saver.beginWatch()}
                Button(saver.l("粘贴视频号链接并下载（元宝）","Paste and download a Channels link via Yuanbao")){saver.navigate("home");saver.acceptShare()}
                if saver.isWX {Button(saver.l("用元宝处理当前链接","Open current link with Yuanbao")){saver.navigate("home");saver.start("wechat")}}
                Divider()
                Button(saver.l("清除元宝登录状态…","Sign out of Yuanbao…")){logout=true}
            } label: {sideLabel(saver.l("微信视频号","WeChat Channels"),"bubble.left.and.bubble.right")}
                .menuStyle(.borderlessButton).menuIndicator(.hidden).disabled(busy)
            Menu {
                Toggle(saver.l("粘贴后自动开始","Start on paste"),isOn:$saver.pasteStarts)
                Toggle(saver.l("YouTube 使用已有下载登录","Use existing sign-in for YouTube downloads"),isOn:$saver.useLogin)
                Button(saver.l("管理 YouTube 登录…","Manage YouTube sign-in…")){saver.navigate("home");saver.openLogin()}
                if saver.hasYouTubeWindow {Button(saver.l("清除旧版 Chrome 专用资料…","Delete old Chrome profile…")){clearYouTube=true}}
                if FileManager.default.isExecutableFile(atPath: Bundle.main.bundleURL.appendingPathComponent("Contents/Helpers/res-downloader.app/Contents/MacOS/res-downloader").path) {
                    Divider()
                    Button(saver.l("用 res-downloader 下载直链","Download direct link with res-downloader")){saver.navigate("home");saver.start("res")}.disabled(saver.emptyLink || saver.isWX)
                }
            } label:{sideLabel(saver.l("下载设置","Settings"),"slider.horizontal.3")}
                .menuStyle(.borderlessButton).menuIndicator(.hidden).disabled(busy)
            Spacer()
            Button {folderOpen()} label: {
                HStack(spacing:8) {
                    Image(systemName:"folder.fill").font(.system(size:16)).foregroundStyle(teal)
                    VStack(alignment:.leading,spacing:4) {
                        Text(saver.l("下载目录","Downloads folder")).font(.callout.weight(.medium))
                        Text(saver.l("在访达中打开","Open in Finder")).font(.caption).foregroundStyle(.secondary)
                    }
                    Spacer(minLength:0)
                    Image(systemName:"arrow.up.right").font(.caption2).foregroundStyle(.secondary)
                }.padding(12).frame(maxWidth:.infinity).background(.primary.opacity(0.045),in:RoundedRectangle(cornerRadius:11))
            }.buttonStyle(.plain).help(saver.l("在访达中打开","Open in Finder"))
        }.padding(.horizontal,15).padding(.vertical,21).frame(width:224)
           .frame(maxHeight:.infinity).background(dark ? Color(white:0.135) : Color.white)
    }
    func sideLabel(_ text:String,_ icon:String)->some View {
        HStack(spacing:10) {
            Image(systemName:icon).frame(width:20).foregroundStyle(.secondary)
            Text(text).foregroundStyle(.primary)
            Spacer()
            Image(systemName:"chevron.down").font(.caption2).foregroundStyle(.secondary)
        }.padding(.horizontal,10).frame(height:34)
    }
    var top:some View {
        HStack(alignment:.center) {
            Text(title).font(.system(size:24,weight:.bold))
            Spacer()
            if saver.page=="home" {
                Toggle(saver.l("粘贴后自动开始","Start on paste"),isOn:$saver.pasteStarts).toggleStyle(.switch).controlSize(.small)
                    .help(saver.l("仅在此窗口粘贴单条链接时启动，不监控系统剪贴板。重新打开应用会重试未完成的单条 YouTube 下载。","Starts when you paste a single link here. The app does not monitor your clipboard. Reopening the app retries an interrupted YouTube download.")).disabled(busy)
            } else if saver.page=="library" {
                Button {saver.refreshLibrary()} label:{Label(saver.l("刷新","Refresh"),systemImage:"arrow.clockwise")}
            } else if archive {
                Label(saver.l("公开网页","Public pages"),systemImage:"globe").foregroundStyle(.secondary)
            } else {Text(saver.l("每批最多 100 条","Up to 100 links per batch")).foregroundStyle(.secondary)}
            Button {saver.toggleLanguage()} label:{
                Label(saver.l("English","简体中文"),systemImage:"globe")
            }.buttonStyle(.bordered).fixedSize().padding(.leading,6)
                .help(saver.l("切换到英文","Switch to Simplified Chinese"))
        }
    }
    var actionTitle:String {
        if saver.emptyLink {return archive ? saver.l("粘贴并存档","Paste and archive"):saver.l("粘贴并开始","Paste and start")}
        if archive {return saver.l("保存网页","Save page")}
        if saver.mode=="pick" {return saver.l("识别文件","Find files")}
        if saver.mode=="audio" {return saver.l("保存音频","Save audio")}
        if saver.singleVideo != nil && saver.file != nil {return saver.l("重新下载","Download again")}
        return saver.mode=="auto" && !saver.isYouTube ? saver.l("开始","Start"):saver.l("下载","Download")
    }
    var composer:some View {
        VStack(alignment:.leading,spacing:14) {
            HStack(spacing:10) {
                HStack(spacing:10) {
                    Image(systemName:"link").font(.system(size:16,weight:.medium)).foregroundStyle(inputFocused ? teal:secondaryInk)
                    LinkField(saver:saver,focused:$inputFocused,
                              hint:archive ? saver.l("输入需要存档的网页网址","Enter the address of a page to archive"):saver.l("在这里粘贴网页或文件链接","Paste a page or file link here"),
                              submit:submit)
                        .frame(maxWidth:.infinity,minHeight:22)
                    if !saver.link.isEmpty {
                        Button {saver.link="";inputFocused=true} label:{Image(systemName:"xmark.circle.fill").foregroundStyle(.secondary)}
                            .buttonStyle(.plain).accessibilityLabel(saver.l("清空网址","Clear link"))
                    }
                }.padding(.horizontal,13).frame(height:44)
                    .background(.primary.opacity(dark ? 0.065:0.033),in:RoundedRectangle(cornerRadius:10))
                    .overlay(RoundedRectangle(cornerRadius:10).stroke(inputFocused ? teal.opacity(0.8) : stroke,lineWidth:1.2))
                    .disabled(busy)
                if busy {
                    Button(saver.stopping ? saver.l("停止中","Stopping…") : saver.l("停止","Stop")){saver.cancel()}.controlSize(.large).keyboardShortcut(.cancelAction).disabled(saver.handingOff || saver.stopping)
                } else {
                    Button {submit()} label:{
                        Label(actionTitle,systemImage:saver.emptyLink ? "doc.on.clipboard":"arrow.down.to.line").font(.system(size:14,weight:.semibold)).frame(minWidth:97,minHeight:24)
                    }.primaryAction()
                }
            }
            if archive {
                HStack(spacing:8) {
                    ForEach(formats,id:\.0) {key,name,sub,icon in
                        Button {saver.exportFormat=key;saver.clear()} label:{
                            VStack(alignment:.leading,spacing:7) {
                                Label(name,systemImage:icon).font(.callout.weight(.semibold)).foregroundStyle(saver.exportFormat==key ? teal:Color.primary)
                                Text(sub).font(.caption).foregroundStyle(.secondary)
                            }.frame(maxWidth:.infinity,alignment:.leading).padding(10)
                             .background(saver.exportFormat==key ? teal.opacity(0.1) : .primary.opacity(0.028),in:RoundedRectangle(cornerRadius:10))
                             .overlay(RoundedRectangle(cornerRadius:10).stroke(saver.exportFormat==key ? teal.opacity(0.55):stroke))
                        }.buttonStyle(.plain).disabled(busy)
                    }
                }
            } else {
                HStack(spacing:8) {
                    Picker(saver.l("下载方式","Download mode"),selection:Binding(get:{saver.mode},set:{saver.mode=$0;saver.clear()})) {
                        ForEach(modes,id:\.0) { k,t in Text(t).tag(k) }
                    }.pickerStyle(.segmented).labelsHidden().fixedSize().disabled(busy)
                    Spacer(minLength:2)
                    if saver.isYouTube {
                        Label("YouTube",systemImage:"play.rectangle.fill").fixedSize().foregroundStyle(.red).font(.callout.weight(.medium))
                        Button(saver.l("登录管理","Sign-in")){saver.openLogin()}.disabled(busy).help(saver.l("仅在需要验证时打开 Video Grabber","Open Video Grabber if verification is needed"))
                    } else {
                        Text(saver.isWX ? saver.l("视频号 · 通过腾讯元宝解析","Channels via Yuanbao") : (Entry.site(saver.link).map { saver.t($0) } ?? saver.l("支持单条链接或分享文案","Link or share text"))).font(.callout).foregroundStyle(.secondary).lineLimit(1)
                    }
                }
            }
        }.padding(17).surface()
    }
    @ViewBuilder var detail:some View {
        if saver.waitingForWeChat {
            VStack(spacing:14) {
                ProgressView()
                Text(saver.l("请在微信分享菜单中点「复制链接」","Choose “Copy Link” in the WeChat share menu")).font(.headline)
                Text(saver.l("只接收下一条视频号链接，90 秒后停止。","Waiting up to 90 seconds for the next Channels link only.")).foregroundStyle(.secondary)
                Button(saver.l("停止接收","Stop waiting")){saver.endWatch()}
            }.frame(maxWidth:.infinity,maxHeight:.infinity).surface()
        } else if !saver.items.isEmpty {
            VStack(spacing:10) {
                if !saver.notice.isEmpty {
                    Label(saver.t(saver.notice),systemImage:"info.circle").frame(maxWidth:.infinity,alignment:.leading).font(.callout)
                       .padding(10).background(Color.orange.opacity(0.10),in:RoundedRectangle(cornerRadius:10))
                }
                Results(saver:saver)
            }
        } else if busy || saver.scheduled || !saver.message.isEmpty || saver.file != nil {
            result
        } else if archive {
            VStack(spacing:15) {
                Image(systemName:"doc.on.doc").font(.system(size:34)).foregroundStyle(teal)
                Text(saver.l("为页面留一份本地副本","Save a local copy of a webpage")).font(.title3.weight(.semibold))
                Text(saver.l("粘贴网址，选择格式，再点「保存网页」。\n需要登录或依赖脚本展示的内容可能无法完整保存。","Paste a link, choose a format and click “Save page”.\nSome content may be missing if the page requires sign-in or scripts."))
                    .foregroundStyle(.secondary).multilineTextAlignment(.center).lineSpacing(5)
            }.frame(maxWidth:.infinity,maxHeight:.infinity).surface()
        } else { startPanel }
    }
    var result:some View {
        VStack(spacing:16) {
            if busy || saver.scheduled {
                ProgressView().controlSize(.large)
                Text(saver.scheduled ? (saver.recovering ? saver.l("即将重试上次中断的 YouTube 下载…","Retrying the interrupted YouTube download…") : saver.l("即将开始…","Starting…")) : (saver.handingOff ? saver.l("正在打开登录窗口…","Opening sign-in window…") : saver.t(saver.message)))
                    .font(.headline.monospacedDigit()).lineLimit(3)
                if let ratio=percentage(saver.message) {ProgressView(value:ratio).frame(maxWidth:390)}
                if saver.scheduled {Button(saver.l("取消自动开始","Cancel auto-start")){saver.unschedule()}.keyboardShortcut(.cancelAction)}
            } else if let file=saver.file {
                Image(systemName:"checkmark.circle.fill").font(.system(size:42)).foregroundStyle(teal)
                Text(file.lastPathComponent).font(.title3.weight(.semibold)).lineLimit(2).truncationMode(.middle)
                Text(saver.t(saver.message)).font(.callout).foregroundStyle(.secondary)
                HStack(spacing:10) {
                    Button(saver.l("在访达中显示","Show in Finder")){reveal(file)}.primaryAction()
                    if let title=localItemTitle(file) {
                        Button(title){ NSWorkspace.shared.open(file) }.controlSize(.large)
                    }
                    Button(saver.l("继续添加","Add another")){saver.link="";saver.clear();inputFocused=true}.controlSize(.large)
                }
            } else {
                Image(systemName:saver.state=="error" ? "exclamationmark.circle":"info.circle")
                    .foregroundStyle(saver.state=="error" ? Color.orange:teal).font(.system(size:36))
                if !saver.preview.isEmpty {Text(saver.t(saver.preview)).font(.headline)}
                Text(saver.t(saver.message)).frame(maxWidth:520).lineSpacing(5).multilineTextAlignment(.center)
                HStack {
                    if saver.state=="login" {Button(saver.l("登录元宝并下载","Sign in to Yuanbao and download")){saver.start("login")}.primaryAction()}
                    if saver.canResume {Button(saver.l("继续任务","Resume")){saver.retryLast()}.primaryAction()}
                    if saver.state=="error" && saver.isYouTube && !archive {
                        Button(saver.l("管理登录","Manage sign-in")){saver.openLogin()}
                    }
                    Button(saver.l("清空输入","Clear")){saver.link="";saver.clear();inputFocused=true}
                }.controlSize(.large)
            }
        }.multilineTextAlignment(.center).padding(18).frame(maxWidth:.infinity,maxHeight:.infinity).surface()
    }
    func percentage(_ text:String)->Double? {
        guard let part=text.range(of:#"[0-9]+(?:\.[0-9]+)?%"#,options:.regularExpression),
            let percent=Double(text[part].dropLast()) else {return nil}
        return max(0,min(1,percent/100))
    }
    func localItemTitle(_ file:URL)->String? {
        ["mp4","m4a","mp3","wav","mov","mkv","webm","flac"].contains(file.pathExtension.lowercased()) ? saver.l("播放文件","Play file"):nil
    }
    func shortcut(_ symbol:String,_ title:String,_ subtitle:String,_ color:Color,_ action:@escaping ()->Void)->some View {
        Button(action:action) {
            HStack(spacing:11) {
                Image(systemName:symbol).font(.system(size:17,weight:.medium)).foregroundStyle(color)
                  .frame(width:35,height:35).background(color.opacity(0.12),in:RoundedRectangle(cornerRadius:10))
                VStack(alignment:.leading,spacing:4) {
                    Text(title).font(.body.weight(.semibold)).foregroundStyle(.primary)
                    Text(subtitle).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                }
                Spacer(minLength:1)
                Image(systemName:"chevron.right").font(.caption2.bold()).foregroundStyle(.tertiary)
            }.padding(.horizontal,13).frame(maxWidth:.infinity,minHeight:71).contentShape(Rectangle()).surface()
        }.buttonStyle(.plain)
    }
    var startPanel:some View {
        VStack(alignment:.leading,spacing:16) {
            HStack(spacing:11) {
                shortcut("rectangle.stack.badge.plus",saver.l("批量下载","Batch download"),saver.l("多条链接自动去重","Skip duplicate links"),.blue) {saver.navigate("batch")}
                shortcut("doc.viewfinder",saver.l("整页保存","Save a webpage"),saver.l("PDF、长图和正文","PDF, image or text"),.purple) {saver.navigate("archive")}
                shortcut("waveform",saver.l("提取音频","Extract audio"),saver.l("从本地视频转 MP3","Local video to MP3"),teal) {filter="video";query="";saver.navigate("library")}
            }
            HStack {
                Text(saver.l("最近保存","Recently saved")).font(.system(size:16,weight:.semibold))
                Spacer()
                Button(saver.l("查看全部  ›","View all  ›")){query="";filter="all";saver.navigate("library")}.buttonStyle(.plain).foregroundStyle(teal)
            }.padding(.top,4)
            if saver.library.isEmpty {
                VStack(spacing:11) {
                    Image(systemName:"tray").font(.title).foregroundStyle(teal)
                    Text(saver.l("保存的文件会显示在这里","Your saved files will appear here")).foregroundStyle(.secondary)
                }.frame(maxWidth:.infinity,maxHeight:.infinity).surface()
            } else {list(Array(saver.library.prefix(5)))}
        }
    }
    var library:some View {
        let data=saver.library.filter { (filter=="all" || $0.kind==filter) && (query.isEmpty || $0.title.localizedCaseInsensitiveContains(query)) }
        return VStack(alignment:.leading,spacing:14) {
            HStack(spacing:14) {
                Picker(saver.l("文件类型","File type"),selection:$filter) {
                    ForEach(groups,id:\.self) {key in Text(saver.category(key)).tag(key)}
                }.labelsHidden().pickerStyle(.segmented).fixedSize()
                Spacer(minLength:0)
                TextField(saver.l("搜索文件名或格式","Search by name or format"),text:$query).textFieldStyle(.roundedBorder).frame(maxWidth:215)
            }
            if data.isEmpty {
                VStack(spacing:10) {
                    Text(saver.l("没有匹配的文件","No matching files")).font(.headline)
                    Button(saver.l("查看全部","Show all")){query="";filter="all"}
                }.frame(maxWidth:.infinity,maxHeight:.infinity).surface()
            } else {list(data)}
        }
    }
    private func details(_ item:LocalItem)->String {
        let locale=Locale(identifier:saver.isEnglish ? "en_US":"zh_CN")
        let size=item.bytes.formatted(.byteCount(style:.file).locale(locale))
        let date=item.date.formatted(.dateTime.month().day().hour().minute().locale(locale))
        return [item.url.pathExtension.uppercased(),size,date].joined(separator:"   ·   ")
    }
    func list(_ rows:[LocalItem])->some View {
        ScrollView {
            LazyVStack(spacing:0) {
                ForEach(rows) { item in
                    HStack(spacing:12) {
                        ResourceIcon(kind:item.kind)
                        VStack(alignment:.leading,spacing:4) {
                            Text(item.title).font(.body.weight(.medium)).lineLimit(1).truncationMode(.middle).help(item.title)
                            Text(details(item)).lineLimit(1)
                                .font(.caption).foregroundStyle(.secondary)
                        }
                        Spacer(minLength:8)
                        if item.convertible {
                            Menu {
                                Button(saver.l("提取 MP3","Extract MP3")){saver.convert(item,"mp3")}
                                Button(saver.l("导出 WAV","Export WAV")){saver.convert(item,"wav")}
                                if item.kind=="video" {
                                    Button(saver.l("转为 Mac 兼容 MP4","Convert to Mac-compatible MP4")){saver.convert(item,"mp4")}
                                    Button(saver.l("保存一帧为 JPG","Save a frame as JPG")){saver.convert(item,"cover")}
                                }
                            } label:{Label(saver.l("转换","Convert"),systemImage:"wand.and.stars")}.fixedSize().disabled(busy)
                        }
                        Button {reveal(item.url)} label:{Image(systemName:"folder").frame(width:29,height:30).font(.system(size:15))}
                            .buttonStyle(.plain).foregroundStyle(teal).help(saver.l("在访达中显示","Show in Finder")).accessibilityLabel(saver.l("定位 "+item.title,"Show "+item.title+" in Finder"))
                    }.padding(.horizontal,15).frame(height:62)
                    if item.id != rows.last?.id {Divider().padding(.leading,62)}
                }
            }
        }.frame(maxWidth:.infinity,maxHeight:.infinity).surface()
    }
    private var libraryCount:String {
        let count=saver.library.count
        return saver.l("共 \(count) 个文件",count==1 ? "1 file":"\(count) files")
    }
    private var downloadHint:String {
        if saver.page=="home" && saver.emptyLink && !saver.isYouTube {
            return saver.l("抖音、快手、小红书、B站、视频号  ·  图集自动保存，选文件可逐张挑选",
                           "Douyin, Kuaishou, Xiaohongshu, Bilibili, WeChat Channels  ·  Auto-save albums or pick photos")
        }
        if saver.page=="home" && saver.isYouTube {
            return saver.useLogin
                ? saver.l("单条 YouTube 下载可使用本机已有登录","Single YouTube downloads can use your existing sign-in on this Mac")
                : saver.l("仅公开访问","Public access only")
        }
        return saver.l("仅保存你有权下载的内容","Only save content you have permission to download")
    }
    @ViewBuilder var bottom:some View {
        if !saver.items.isEmpty && saver.page=="home" {
            HStack(spacing:10) {
                if busy { ProgressView().controlSize(.small) }
                Text(saver.progressLabel+saver.t(saver.message)).foregroundStyle(saver.state=="error" ? Color.orange:secondaryInk)
                    .font(.callout).lineLimit(1).truncationMode(.middle).help(saver.t(saver.message))
                Spacer(minLength:0)
                Button {saver.download(saver.items.filter{saver.selection.contains($0.id)})} label:{
                    Label(saver.selection.isEmpty ? saver.l("下载所选","Download selected") : saver.l("下载所选 (\(saver.selection.count))","Download selected (\(saver.selection.count))"),systemImage:"arrow.down.to.line")
                }.primaryAction().fixedSize().disabled(saver.selection.isEmpty || busy)
            }.frame(height:34)
        } else {
            HStack(spacing:6) {
                Image(systemName:"lock.shield").foregroundStyle(teal)
                Text(downloadHint).lineLimit(1).minimumScaleFactor(0.92).help(downloadHint)
                Spacer()
                Text(saver.page=="library" ? libraryCount : saver.appName+"   5.2").monospacedDigit().fixedSize()
            }.font(.caption).foregroundStyle(.secondary).frame(height:19)
        }
    }
    func submit(){
        guard !busy else {return}
        inputFocused=false
        if saver.emptyLink {saver.pasteAndStart()}
        else if saver.state=="login" {saver.start("login")}
        else {saver.start(!archive && saver.singleVideo != nil && saver.file != nil ? "again":"download")}
    }
}

struct BatchView:View {
    @ObservedObject var saver:Saver
    var body:some View {
        VStack(alignment:.leading,spacing:14) {
            VStack(alignment:.leading,spacing:12) {
                ZStack(alignment:.topLeading) {
                    if saver.batchInput.isEmpty {
                        Text(saver.l("每行粘贴一个网址，重复的链接会自动合并","Paste one link per line. Duplicate links are merged automatically.")).foregroundStyle(.secondary).padding(.leading,5).allowsHitTesting(false)
                    }
                    TextEditor(text:$saver.batchInput).scrollContentBackground(.hidden).font(.body).disabled(saver.busy)
                        .accessibilityLabel(saver.l("批量网址","Batch links"))
                }.frame(height:87)
                Divider()
                HStack {
                    Button(saver.l("添加到队列","Add to queue")){saver.prepareBatch(saver.batchInput)}.disabled(saver.busy || saver.batchInput.isEmpty)
                    if !saver.jobs.isEmpty {
                        Button(saver.l("清空队列","Clear queue")){saver.jobs=[];saver.batchNote=""}.disabled(saver.busy).help(saver.l("只清除队列记录，保留所有文件","Remove queue entries and keep all saved files"))
                    }
                    Spacer()
                    if saver.activeJob != nil {
                        Button(saver.stopping ? saver.l("暂停中","Pausing…") : saver.l("暂停队列","Pause queue")){saver.cancel()}.controlSize(.large).disabled(saver.stopping)
                    } else {
                        Button {
                            if !saver.batchInput.isEmpty {saver.prepareBatch(saver.batchInput);if !saver.batchInput.isEmpty {return}}
                            saver.runBatch()
                        } label:{Label(saver.l("开始下载","Start downloads"),systemImage:"play.fill")}.primaryAction()
                            .disabled(saver.busy || (saver.batchInput.isEmpty && !saver.jobs.contains(where:{$0.status=="等待"})))
                    }
                }
            }.padding(16).surface()
            Text(saver.batchNote.isEmpty ? saver.l("按顺序下载视频和直链，包含多个文件的网页会留待挑选。","Videos and direct links download in order. Choose files separately for pages with multiple files.") : saver.t(saver.batchNote))
                .font(.callout).foregroundStyle(.secondary).lineLimit(2)
            if saver.jobs.isEmpty {
                VStack(spacing:12) {
                    Image(systemName:"square.stack.3d.up").font(.title).foregroundStyle(teal)
                    Text(saver.l("队列为空","Your queue is empty")).font(.headline)
                    Text(saver.l("网址只在本次运行中保留。","Links are kept until you quit the app.")).foregroundStyle(.secondary)
                }.frame(maxWidth:.infinity,maxHeight:.infinity).surface()
            } else {
                ScrollView {
                    LazyVStack(spacing:0) {
                        ForEach(saver.jobs.indices,id:\.self) {i in
                            let item=saver.jobs[i]
                            HStack(spacing:12) {
                                Text(String(i+1)).monospacedDigit().frame(width:25).foregroundStyle(.secondary)
                                VStack(alignment:.leading,spacing:4) {
                                    Text(item.file?.lastPathComponent ?? item.link).lineLimit(1).truncationMode(.middle)
                                    Text(i==saver.activeJob ? saver.t(saver.message) : (item.detail.isEmpty ? URL(string:item.link)?.host ?? "":saver.t(item.detail)))
                                        .font(.caption).foregroundStyle(.secondary).lineLimit(2).help(saver.t(item.detail))
                                }
                                Spacer(minLength:6)
                                Text(saver.t(item.status)).foregroundStyle(item.status=="失败" ? .orange : teal).fixedSize()
                                if let f=item.file {Button(saver.l("定位","Show in Finder")){reveal(f)}}
                                else if item.review != nil {Button(item.status=="完成" ? saver.l("查看","View"):saver.l("挑选","Choose files")){saver.reviewJob(item)}.disabled(saver.busy)}
                                else if item.status=="失败" {Button(saver.l("重试","Retry")){saver.retryJob(i)}.disabled(saver.busy)}
                                Button {saver.jobs.remove(at:i)} label:{Image(systemName:"xmark.circle")}.buttonStyle(.plain)
                                    .accessibilityLabel(saver.l("移除第 \(i+1) 项","Remove item \(i+1)")).disabled(saver.busy)
                            }.padding(.horizontal,12).frame(height:64)
                            Divider()
                        }
                    }
                }.surface()
            }
        }
    }
}

// Private field editor for the URL field only. Normal typing, undo, search,
// batch input, and paste outside this field use the standard AppKit behavior.
private final class LinkEditor:NSTextView {
    var onLink:((String)->Bool)?
    private func handlePaste()->Bool {
        guard let text=Saver.pasteText(.general) else {return false}
        return onLink?(text)==true
    }
    override func paste(_ sender:Any?) {
        if !handlePaste() {super.paste(sender)}
    }
    override func pasteAsPlainText(_ sender:Any?) {
        if !handlePaste() {super.pasteAsPlainText(sender)}
    }
}

private final class LinkCell:NSTextFieldCell {
    let editor=LinkEditor()
    override func fieldEditor(for controlView:NSView) -> NSTextView? {
        editor.isFieldEditor=true
        editor.isRichText=false
        return editor
    }
}

private struct LinkField:NSViewRepresentable {
    @ObservedObject var saver:Saver
    @Binding var focused:Bool
    let hint:String
    let submit:()->Void
    @Environment(\.isEnabled) private var enabled

    @MainActor final class Coordinator:NSObject,NSTextFieldDelegate {
        var field:LinkField
        init(_ field:LinkField) {self.field=field}
        func controlTextDidBeginEditing(_ notification:Notification) {field.focused=true}
        func controlTextDidEndEditing(_ notification:Notification) {field.focused=false}
        func controlTextDidChange(_ notification:Notification) {
            if let box=notification.object as? NSTextField {field.saver.typeLink(box.stringValue)}
        }
        func control(_ control:NSControl,textView:NSTextView,doCommandBy commandSelector:Selector) -> Bool {
            guard commandSelector == #selector(NSResponder.insertNewline(_:)) else {return false}
            field.submit()
            return true
        }
    }
    func makeCoordinator()->Coordinator {Coordinator(self)}
    func makeNSView(context:Context)->NSTextField {
        let box=NSTextField()
        let cell=LinkCell(textCell:"")
        cell.editor.onLink={ [weak owner=context.coordinator] text in
            owner?.field.saver.pasteLink(text) ?? false
        }
        box.cell=cell
        box.isBordered=false
        box.drawsBackground=false
        box.focusRingType = .none
        box.isEditable=true
        box.isSelectable=true
        box.usesSingleLineMode=true
        box.cell?.isScrollable=true
        box.font = .systemFont(ofSize:15)
        box.setContentCompressionResistancePriority(.defaultLow,for:.horizontal)
        box.delegate=context.coordinator
        return box
    }
    func updateNSView(_ box:NSTextField,context:Context) {
        context.coordinator.field=self
        box.placeholderString=hint
        box.isEnabled=enabled
        if box.stringValue != saver.link {box.stringValue=saver.link}
        if enabled && focused && box.currentEditor()==nil {
            DispatchQueue.main.async { [weak box,weak owner=context.coordinator] in
                guard let box,box.isEnabled,owner?.field.focused==true,
                      box.currentEditor()==nil else {return}
                box.window?.makeFirstResponder(box)
            }
        }
    }
}
