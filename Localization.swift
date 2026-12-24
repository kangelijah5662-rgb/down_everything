import Foundation
import SwiftUI

/// Keep internal job status, item URLs and file names independent of presentation.
enum InterfaceLanguage: String {
    case chinese = "zh-Hans"
    case english = "en"
    static let key = "InterfaceLanguage"
    static func current(in defaults: UserDefaults) -> Self {
        Self(rawValue: defaults.string(forKey:key) ?? "") ?? .chinese
    }
    var appName: String { self == .english ? "down_everything" : "下载万物" }
    var locale: Locale { Locale(identifier: self == .english ? "en_US" : "zh_CN") }
}

extension Saver {
    var isEnglish: Bool { language == .english }
    var appName: String { language.appName }
    func l(_ zh: String, _ en: String) -> String { isEnglish ? en : zh }
    func category(_ key: String) -> String { t(names[key] ?? key) }
    func t(_ value: String) -> String {
        guard isEnglish, !value.isEmpty else { return value }
        return EnglishUI.translate(value) ?? BackendEnglish.translate(value) ?? value
    }
    func detail(for item: Resource) -> String {
        let ext=(item.name as NSString).pathExtension.uppercased()
        var parts=[ext.isEmpty || ext.count>9 ? t(names[item.kind] ?? "文件") : ext]
        if let w=item.width, let h=item.height, w>0 && h>0 { parts.append("\(w) × \(h)") }
        if let n=item.size, n>0 {
            parts.append(Int64(n).formatted(.byteCount(style:.file).locale(language.locale)))
        }
        if item.sha256 != nil { parts.append(l("下载后校验 SHA-256","Verify SHA-256 after download")) }
        if !item.host.isEmpty { parts.append(item.host) }
        return parts.joined(separator:"  ·  ")
    }
}

private enum EnglishUI {
    static let fixed: [String:String] = [
        "等待":"Waiting","失败":"Failed","待挑选":"Choose files","完成":"Done","下载中":"Downloading",
        "微信小程序":"WeChat Mini Program","小程序模板":"Mini Program template","微信视频号":"WeChat Channels",
        "抖音":"Douyin","小红书":"Xiaohongshu","快手":"Kuaishou","哔哩哔哩":"Bilibili",
        "全部":"All","视频":"Video","音频":"Audio","图片":"Images","文档":"Docs","其他":"Other","文件":"File",
        "公开资源":"Public file","请挑选需要保存的内容":"Choose what to save.",
        "未识别到网址，已停止接收。可直接粘贴视频号链接。":"No link received. You can paste a Channels link directly.",
        "没有读到单条视频号链接。请在微信分享菜单中点「复制链接」。":"Choose Copy Link in the WeChat share menu for a single Channels video.",
        "没有找到签名匹配的 Video Grabber。仍可使用公开下载。":"Could not verify Video Grabber. Public downloads are still available.",
        "无法打开 Video Grabber，请检查安装。":"Could not open Video Grabber. Check its installation.",
        "已识别多条链接。请确认后开始下载。":"Multiple links found. Review them before starting.",
        "请确认网址后开始下载。":"Review the links before starting.",
        "请粘贴有效的 HTTP 或 HTTPS 网址，每行一条。":"Paste valid HTTP or HTTPS links, one per line.",
        "每批最多 100 个不同网址，请分批添加。":"Add up to 100 unique links at a time.",
        "队列最多 100 项，请先移除不再需要的任务。":"The queue holds up to 100 items. Remove unused items first.",
        "网址已在队列中。":"This link is already in the queue.",
        "请使用单条视频或文件链接。":"Use a link to a single video or file.",
        "剪贴板里没有可用的网址。":"No usable link on the clipboard.",
        "YouTube 播放页请切换到自动、视频或音频。":"For YouTube, choose Auto, Video or Audio.",
        "请粘贴单条 YouTube 视频、短链接或 Shorts 地址。":"Paste a YouTube video link, a short link or a Shorts link.",
        "正在准备…":"Preparing…",
        "链接过长，请只保留一条网址。":"Link too long. Paste just one URL.",
        "无法启动下载组件，请检查本机安装。":"Could not start the downloader. Check the installation.",
        "已列出其他公开文件。":"Other public files are listed below.",
        "队列已暂停。未完成的任务可继续下载。":"Queue paused. You can resume unfinished downloads.",
        "已停止。支持续传的文件直链会保留进度。":"Stopped. Progress is kept for direct links that support resuming.",
        "任务中断，请重新尝试。":"Download interrupted. Please try again.",
        "正在停止…":"Stopping…"
    ]
    static let patterns: [(NSRegularExpression,String)] = [
        (#"已添加 (\d+) 项，相同视频或网址只保留一条。"#,"Added $1. Duplicates were skipped."),
        (#"正在处理第 (\d+) 项，共 (\d+) 项"#,"Processing $1 of $2"),
        (#"已完成 (\d+) 项\s*·\s*待挑选 (\d+) 项\s*·\s*失败 (\d+) 项"#,"Done $1   ·   Choose files $2   ·   Failed $3"),
        (#"已保存 (\d+) 个文件，(\d+) 个未完成，可重新下载。"#,"Saved $1. Retry the $2 unfinished downloads."),
        (#"已保存 (\d+) 个文件。"#,"Files saved: $1"),
        (#"已保存 (\d+) / (\d+) 个文件"#,"Saved $1 of $2")
    ].map { (try! NSRegularExpression(pattern:"\\A"+$0.0+"\\z"),$0.1) }

    static func translate(_ value:String) -> String? {
        if let s=fixed[value] {return s}
        if value.hasPrefix("已保存  ") && !value.hasPrefix("已保存  ·") {
            return "Saved  "+String(value.dropFirst("已保存  ".count))
        }
        guard value.hasPrefix("已") || value.hasPrefix("正在处理") else {return nil}
        let range=NSRange(value.startIndex...,in:value)
        for (pattern,template) in patterns {
            if let match=pattern.firstMatch(in:value,range:range) {
                return pattern.replacementString(for:match,in:value,offset:0,template:template)
            }
        }
        return nil
    }
}

/// Re-render the existing window in place. In particular, don't recreate the
/// URL field, pending paste, batch queue or running download when switching.
struct LocalizedWorkspace: View {
    @ObservedObject var saver:Saver
    var body: some View {
        DownloadWorkspace(saver:saver)
            .environment(\.locale,saver.language.locale)
            .navigationTitle(saver.appName)
    }
}
