// swiftc -DVIDEO_SAVE_TESTS -parse-as-library -swift-version 5 -warnings-as-errors VideoSave.swift YouTube.swift Workspace.swift Localization.swift BackendEnglish.swift Tests/ModelTests.swift -o /tmp/VideoSaveModelTests
import Foundation

/// Main-actor synchronous checks. No task can fire before it is unscheduled.
/// Never activate the app, read the clipboard, scan the library or launch a helper.
@main
@MainActor
struct ModelTests {
    static let media = "https://media.example/clip.mp4"
    static let paper = "https://docs.example/report.pdf"
    static let video = "https://www.youtube.com/watch?v=abcdefghijk"
    static let short = "https://youtu.be/abcdefghijk?si=discard"
    static var checks = 0

    static func check(_ ok: Bool, _ name: String, line: UInt = #line) {
        precondition(ok, "Line \(line): \(name)")
        checks += 1
    }

    static func scheduling() {
        let saver = Saver()
        defer { saver.unschedule() }
        check(!saver.scheduled && !saver.busy, "idle at launch")
        saver.link = paper
        check(!saver.scheduled, "programmatic assignment cannot auto-start")
        saver.pasteLink(media)
        check(saver.scheduled && !saver.busy, "one paste schedules without launching immediately")
        saver.unschedule()
        check(!saver.scheduled && saver.link == media, "cancel leaves the URL editable")
        saver.pasteLink(paper)
        check(saver.scheduled && saver.link == paper, "another complete URL replaces the old address")
        saver.typeLink(paper + "x")
        check(!saver.scheduled, "typing cancels pending paste")
        saver.pasteLink(short)
        check(saver.scheduled && saver.singleVideo?.watchURL == video, "single YouTube video schedules")
        saver.unschedule()
        saver.state="error";saver.message="上次下载失败"
        saver.pasteLink(short)
        check(saver.scheduled && saver.message.isEmpty && saver.state.isEmpty,"same URL paste retries")
        saver.pasteLink("https://youtu.be/abcdefghijk")
        check(saver.scheduled && saver.link=="https://youtu.be/abcdefghijk","shorter paste replaces old query")
        saver.typeLink("https://youtu.be/abcdefghijk")
        check(!saver.scheduled,"typing never arms auto-start")
        saver.pasteLink("分享视频 "+short)
        check(saver.scheduled && saver.link==video,"single shared video normalized")
        check(!saver.pasteLink("ordinary text"),"unhandled plain text left to field editor")
        saver.typeLink("ordinary text")
        check(!saver.scheduled,"plain typing cancels a pending paste")
        saver.pasteLink(short)
        saver.clear()
        check(!saver.scheduled && !saver.canResume, "clear cancels pending work")
        saver.pasteLink("https://youtube.com/playlist?list=test")
        check(!saver.scheduled, "playlist is not a single video")
        saver.page = "archive"
        saver.pasteLink(media)
        check(!saver.scheduled, "manual archive only")
        saver.page = "home"
        saver.busy = true
        saver.pasteLink(paper)
        check(saver.link == media && !saver.scheduled, "active task cannot be replaced")
    }

    static func requests() {
        let saver = Saver()
        let modes = ["auto":"download", "pick":"download", "direct":"direct", "batch":"batch",
                     "audio":"single-audio", "video":"single-video"]
        for (intent, action) in modes {
            check(saver.request(media,intent) == ["action":action,"link":media], "public mode \(intent)")
        }
        for intent in ["auto", "video", "batch", "audio"] {
            let req = saver.request(short, intent)
            check(req?["link"] == video, "canonical link \(intent)")
            check(req?["action"] == (intent == "audio" ? "youtube-audio" : "youtube-download"),
                  "requested YouTube media type \(intent)")
            check(req?["again"] == "no", "avoid duplicates by default")
            check(req?["mode"] == (saver.useLogin ? "signed" : "public"), "chosen access mode")
        }
        check(saver.request(short,"pick") == ["action":"download","link":video], "public choices")
        check(saver.request(short,"auto",again:true)?["again"] == "yes", "explicit redownload")
        for invalid in ["https://youtu.be/short", video+"&v=abcdefghijk", "https://youtube.com/@channel"] {
            check(saver.request(invalid,"batch") == nil, "unsupported YouTube link")
        }
        check(!saver.busy && !saver.scheduled, "building requests performs no work")
    }

    static func batches() {
        let saver = Saver()
        let bad = ["file:///tmp/no", "ftp://example.org/a", "https://user@example.org/a",
                   "http://127.0.0.1/a", "http://host.local/a", "hello", "https://a.example/"+String(repeating:"a",count:12000)]
        for value in bad { check(!Entry.isWeb(value), "invalid or unsafe URL") }
        saver.prepareBatch(bad.joined(separator:"\n"))
        check(saver.jobs.isEmpty && !saver.batchNote.isEmpty, "invalid batch rejected")
        saver.batchInput = [media, short, video, paper, "docs.example/report.pdf", media].joined(separator:"\n")
        saver.prepareBatch(saver.batchInput)
        check(saver.jobs.map(\.link) == [media,video,paper], "stable order, unique URLs and video IDs")
        let ids = saver.jobs.map(\.id)
        saver.prepareBatch(video+"\n"+paper)
        check(saver.jobs.map(\.id) == ids, "duplicates preserve existing jobs")
        check(saver.batchInput.isEmpty && saver.jobs.allSatisfy { $0.status == "等待" }, "queue stays idle")
        let links = (0...100).map { "https://example.org/file-\($0).pdf" }
        let other = Saver()
        other.batchInput = links.joined(separator:"\n")
        other.prepareBatch(other.batchInput)
        check(other.jobs.isEmpty && !other.batchInput.isEmpty, "over-limit input left intact")
        other.prepareBatch(links.prefix(100).joined(separator:"\n"))
        check(other.jobs.count == 100, "100 unique URLs allowed")
        other.prepareBatch(links[100])
        check(other.jobs.map(\.link) == Array(links.prefix(100)), "existing queue limit enforced")
        check(!other.busy && other.activeJob == nil, "adding jobs cannot start a transfer")
    }

    static func platformShares() {
        let saver = Saver()
        let douyin = "https://v.douyin.com/a_B-123/"
        let red = "http://xhslink.com/a/Ab12"
        let ks = "https://v.kuaishou.com/Wx89"
        let bili = "https://b23.tv/xyz123"
        let note = "https://www.xiaohongshu.com/explore/0123456789abcdef01234567?one=A%2FB&two=xyz"
        let shares = [
            (douyin, "抖音"), ("https://www.iesdouyin.com/share/video/1234567890123456789/", "抖音"),
            ("https://www.douyin.com/note/1234567890123456789", "抖音"),
            (red, "小红书"), (note, "小红书"),
            (ks, "快手"), ("https://www.kuaishou.com/short-video/3abc", "快手"),
            ("https://v.m.chenzhongtech.com/abcd", "快手"),
            (bili, "哔哩哔哩"), ("https://m.bilibili.com/video/BV1ab411c7xy?p=2", "哔哩哔哩")
        ]
        for (url, name) in shares {
            let caption = "📌 复制打开\(name)《\(url)》，查看详情！"
            check(Entry.site(url) == name, "recognize \(name) host")
            check(Entry.webLinks(caption) == [url], "extract \(name) URL without caption")
            check(saver.pasteLink(caption) && saver.link == url && saver.scheduled, "\(name) paste schedules")
            saver.unschedule()
            check(saver.request(saver.link,"auto") == ["action":"download","link":url], "send only \(name) URL")
            check(saver.request(url,"pick")?["choice"] == "pick", "manual choices for \(name)")
        }
        check(Entry.webLinks("收藏 (\(note)).") == [note], "trim closing punctuation, preserve encoded query")
        check(Entry.webLinks(String(repeating:"a",count:48000) + douyin).isEmpty, "bound share text length")
        let text = "抖音：\(douyin)，小红书：\(red)！\n\(ks)\n\(bili) \(douyin) \(short) \(video)"
        let expected = [douyin,red,ks,bili,video]
        check(Entry.batch(text) == expected, "multiple shares in one line and canonical duplicates")
        saver.prepareBatch(text)
        check(saver.jobs.map(\.link) == expected && !saver.scheduled && !saver.busy, "queue shares without starting")
    }

    static func wechatShares() {
        let saver = Saver()
        let channel = "https://weixin.qq.com/sph/AbC_12-3"
        let preview = "https://channels.weixin.qq.com/finder-preview/pages/sph?exportkey=test"
        for url in [channel, preview] {
            check(Entry.site(url) == "微信视频号", "Channels page type")
            check(saver.pasteLink("分享「\(url)」") && saver.link == url && saver.isWX && saver.scheduled,
                  "explicit Channels paste")
            saver.unschedule()
            for intent in ["auto","video","batch"] {
                check(saver.request(url,intent) == ["action":"wechat","link":url], "Channels route \(intent)")
            }
        }
        // The one-shot watcher accepts less input than an explicit paste.
        check(Saver.channelShare(" \n\(channel)/\t") == channel + "/", "bare share with optional trailing slash")
        for value in [preview, "标题 " + channel, channel + "?q=1", channel + "#extra", channel + "/more",
                      channel + "\n" + channel, "http://weixin.qq.com/sph/a", "https://weixin.qq.com/sph/",
                      "https://weixin.qq.com/sph/" + String(repeating:"x",count:101)] {
            check(Saver.channelShare(value) == nil, "watcher rejects noncanonical share")
        }
        for path in ["#小程序://示例/A1b2", "weixin://dl/business/?t=test", "weixin://dl/launch?x=test",
                     "pages/video/index?id=42", "/pkg/pages/video/view?url=" + media] {
            check(Entry.miniPath(path) && Entry.site(path) == "微信小程序", "native mini-program path")
            check(saver.pasteLink(path) && saver.link == path && !saver.isWX && saver.scheduled,
                  "preserve mini-program path even with embedded media URL")
            saver.unschedule()
            check(saver.request(path,"auto") == ["action":"mini-share","link":path,"choice":"auto"],
                  "native mini-program route")
        }
        for url in ["https://wxaurl.cn/demo", "https://www.wxmpurl.cn/123"] {
            check(!Entry.miniPath(url) && Entry.site(url) == "微信小程序", "mini-program web link")
            check(saver.pasteLink("打开小程序【\(url)】") && saver.link == url && saver.scheduled, "mini-program paste")
            saver.unschedule()
            check(saver.request(url,"auto") == ["action":"download","link":url], "web resolution route")
        }
        check(Entry.site("https://raw.githubusercontent.com/example/demo/main/pages/test.wxml") == "小程序模板",
              "mini-program template")
        for value in ["pages/index", "weixin://contacts", "#小程序://示例/" + String(repeating:"a",count:12000)] {
            check(!Entry.miniPath(value), "reject unknown or oversized mini-program input")
        }
    }

    static func spoofedShares() {
        let saver = Saver()
        for url in ["https://v.douyin.com.example/123", "https://fake-xhslink.com/a/123",
                    "https://v.kuaishou.com@other.example/123", "https://user@b23.tv/demo",
                    "https://www.bilibili.com:1234/video/demo", "https://weixin.qq.com.example/sph/demo",
                    "https://other.example/?next=https://weixin.qq.com/sph/demo", "https://weixin.qq.com/sphish/demo",
                    "https://channels.weixin.qq.com/other", "https://wxaurl.cn.example/123",
                    "https://other.example/pages/video.wxml", "file://www.douyin.com/video/123"] {
            check(Entry.site(url) == nil && Saver.channelShare(url) == nil, "no site identity from deceptive URL")
            let action = saver.request(url,"auto")?["action"]
            check(action != "wechat" && action != "mini-share", "no special WeChat handling")
        }
    }

    static func selection() {
        let saver = Saver()
        func item(_ url:String, _ name:String, _ kind:String, _ label:String, _ route:String?) -> Resource {
            Resource(url:url,kind:kind,name:name,label:label,size:nil,width:nil,height:nil,thumb:nil,route:route)
        }
        let movie = item(media,"Clip.mp4","video","视频","media")
        let sound = item(media,"Track.m4a","audio","原音轨","audio")
        let doc = item(paper,"Report.pdf","document","正文",nil)
        saver.items = [movie,sound,doc]
        check(saver.available.count == 3, "same URL with different media routes stays distinct")
        saver.search = "MEDIA.EXAMPLE"
        check(saver.visible.map(\.id) == [movie.id,sound.id], "case-insensitive host search")
        saver.filter = "audio"
        saver.search = "音轨"
        check(saver.visible.map(\.id) == [sound.id], "category and label intersect")
        saver.toggleVisible()
        check(saver.allSelected && saver.selection == [sound.id], "select visible only")
        saver.filter = "all"
        saver.search = "pdf"
        saver.toggleVisible()
        check(saver.selection == [sound.id,doc.id], "retain hidden selections")
        saver.search = "report"
        saver.toggleVisible()
        check(saver.selection == [sound.id], "deselect visible only")
        saver.saved[doc.id] = URL(fileURLWithPath:"/example/report.pdf")
        check(saver.available.isEmpty && !saver.allSelected, "exclude saved results")
        saver.search = ""
        saver.toggleVisible()
        check(saver.selection == [movie.id,sound.id] && saver.allSelected, "skip saved items on select all")
        saver.link = paper
        check(saver.items.isEmpty && saver.saved.isEmpty && saver.selection.isEmpty, "new link resets old choices")
    }

    static func recoveryAndSort() {
        let domain="local.VideoSave.TempModelTests."+UUID().uuidString
        let store=UserDefaults(suiteName:domain)!
        defer {store.removePersistentDomain(forName:domain)}
        let key="ActiveYouTubeTransferV1"
        for (id,type,valid) in [("abcdefghijk","video",true),("01234567890","audio",true),("https://example.org","video",false),("01234567890","item",false)] {
            store.set(["video":id,"format":type],forKey:key)
            let model=Saver()
            model.restoreDownload(from:store)
            check(model.recovering==valid && model.scheduled==valid, "only restore validated IDs and output types")
            check(store.object(forKey:key)==nil, "consume pending task once")
            if valid {
                check(model.link=="https://www.youtube.com/watch?v="+id, "canonical URL on recovery")
                check(model.mode==(type=="audio" ? "audio":"auto"), "recover output type")
            }
            model.unschedule()
            check(!model.recovering && !model.scheduled, "stop recovery before launch")
        }
        let json = #"[{"name":"2.png","label":"","url":"https://example.org/2.png","kind":"image","width":8,"height":8,"size":30},{"name":"10.png","label":"","url":"https://example.org/10.png","kind":"image","width":60,"height":10,"size":20,"sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"},{"name":"1.png","label":"","url":"https://example.org/1.png","kind":"image"}]"#
        let saver=Saver()
        saver.items=try! JSONDecoder().decode([Resource].self,from:Data(json.utf8))
        check(saver.items[1].sha256?.count==64 && saver.items[0].sha256==nil,"retain optional origin digest")
        saver.listingOrder="size"
        check(saver.visible.map(\.name)==["2.png","10.png","1.png"],"descending known size")
        saver.listingOrder="dimensions"
        check(saver.visible.map(\.name)==["10.png","2.png","1.png"],"descending pixel count")
        saver.listingOrder="name"
        check(saver.visible.map(\.name)==["1.png","2.png","10.png"],"natural filename order")
    }

    static func languageSwitch() {
        let domain="local.mac.videosave.language."+UUID().uuidString
        let prefs=UserDefaults(suiteName:domain)!
        defer {prefs.removePersistentDomain(forName:domain)}
        let m=Saver(languageDefaults:prefs)
        check(!m.isEnglish && m.appName=="下载万物","default Chinese brand")
        check(m.l("开始","Start")=="开始" && m.category("document")=="文档","Chinese UI")
        m.pasteLink(paper)
        m.toggleLanguage()
        check(m.scheduled && m.link==paper,"language switch keeps pending paste")
        m.unschedule()
        check(m.isEnglish && m.appName=="down_everything","exact English brand")
        check(Saver(languageDefaults:prefs).isEnglish, "restart in English")
        check(m.t("正在准备…")=="Preparing…" && m.category("document")=="Docs","English UI")
        check(m.t("微信小程序")=="WeChat Mini Program","English platform")
        check(m.t("已添加 2 项，相同视频或网址只保留一条。")=="Added 2. Duplicates were skipped.","queue message")
        check(m.t("已保存 3 / 8 个文件")=="Saved 3 of 8","download fraction")
        check(m.t("已保存 5 个文件，2 个未完成，可重新下载。")=="Saved 5. Retry the 2 unfinished downloads.","partial result")
        check(m.t("已保存  ·  640 × 360  ·  12.9 MB").hasPrefix("Saved"),"backend success")
        check(m.t("无法写入下载目录，请在系统设置中允许「下载万物」访问下载文件夹。").contains("down_everything"),"permission notice")
        check(m.t("已保存  我的文件.txt")=="Saved  我的文件.txt","preserve original filename")
        check(m.t("照片·原始.jpg")=="照片·原始.jpg","preserve user text")
        let it=Resource(url:paper,kind:"document",name:"我的文档",label:"公开资源",size:1024,width:nil,height:nil,thumb:nil,route:nil)
        m.items=[it];m.selection=[it.id];m.mode="pick";m.search="Public file"
        check(m.visible.count==1 && m.detail(for:it).hasPrefix("Docs"),"English search and format")
        m.page="batch";m.batchInput=paper;m.jobs=[Job(link:paper)];m.busy=true
        m.toggleLanguage()
        check(!m.isEnglish && m.busy && m.page=="batch" && m.jobs.first?.status=="等待" && m.batchInput==paper,"switch without resetting queue")
        check(m.selection==[it.id] && m.mode=="pick" && m.items.first?.name==it.name,"retain selected items")
        check(Saver(languageDefaults:prefs).appName=="下载万物","restart in Chinese")
        prefs.set("bogus",forKey:InterfaceLanguage.key)
        check(Saver(languageDefaults:prefs).appName=="下载万物","unsupported preference is safe")
    }

    static func main() {
        // Set defaults in this process only. Recovery tests use and clear a separate temporary suite.
        UserDefaults.standard.register(defaults: ["PasteStarts":true, "OptInDownloadSession52":false])
        scheduling()
        requests()
        batches()
        platformShares()
        wechatShares()
        spoofedShares()
        selection()
        recoveryAndSort()
        languageSwitch()
        print("Passed \(checks) offline model checks.")
    }
}
