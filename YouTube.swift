import Foundation
import Security

/// Create a single canonical watch URL without forwarding unrelated link parameters.
struct YouTubeVideo {
    let id: String
    var watchURL: String { "https://www.youtube.com/watch?v=" + id }

    init?(_ input:String) {
        guard input.utf8.count <= 48000 else { return nil }
        let text = input.trimmingCharacters(in:.whitespacesAndNewlines)
        let tokens = text.split(whereSeparator: { $0.isWhitespace })
        let urls = tokens.filter {
            let token = $0.lowercased()
            return token.contains("://") || token.hasPrefix("www.") ||
                token.hasPrefix("youtube.com/") || token.hasPrefix("youtu.be/")
        }
        guard urls.count <= 1, let token = urls.first ?? (tokens.count==1 ? tokens.first : nil) else {return nil}
        let raw = String(token)
        guard !raw.contains("\\"), !raw.hasPrefix("//"),
              let u = URLComponents(string:raw.contains("://") ? raw : "https://"+raw),
              ["https","http"].contains(u.scheme?.lowercased() ?? ""),
              u.port == nil, u.user == nil, u.password == nil,
              let host = u.host?.lowercased(), host == u.percentEncodedHost?.lowercased()
        else { return nil }
        let path = u.percentEncodedPath
        let candidate: String
        if ["youtu.be","www.youtu.be"].contains(host) {
            guard path.hasPrefix("/"), !path.hasPrefix("//") else { return nil }
            candidate = String(path.dropFirst().dropLast(path.hasSuffix("/") ? 1 : 0))
        } else {
            let embedded = ["youtube-nocookie.com","www.youtube-nocookie.com"].contains(host)
            guard ["youtube.com","www.youtube.com","m.youtube.com","music.youtube.com"].contains(host)
                    || (embedded && path.hasPrefix("/embed/")) else { return nil }
            if path=="/watch" || path=="/watch/" {
                let values = (u.queryItems ?? []).filter { $0.name == "v" }
                guard values.count==1, let value=values[0].value else {return nil}
                candidate = value
            } else {
                let parts = path.dropLast(path.hasSuffix("/") ? 1 : 0).split(separator:"/",omittingEmptySubsequences:false)
                guard parts.count==3, parts[0].isEmpty, ["shorts","embed","live","v"].contains(parts[1]) else {return nil}
                candidate = String(parts[2])
            }
        }
        guard candidate.utf8.count==11, candidate.range(of:#"^[a-zA-Z0-9_-]{11}$"#,options:.regularExpression) != nil else {return nil}
        id = candidate
    }


}

enum GrabberApp {
    static let location = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent("Applications/Video grabber.app",isDirectory:true)

    // Open login management in the notarized publisher's app directly, not an arbitrary URL handler.
    static func verified(_ url:URL = location) -> Bool {
        var app:SecStaticCode?
        var requirement:SecRequirement?
        let rule = #"anchor apple generic and identifier "charlysole.Video-grabber" and certificate leaf[subject.OU] = "GW4669YPUH""#
        guard url.resolvingSymlinksInPath().standardizedFileURL == url.standardizedFileURL,
              SecStaticCodeCreateWithPath(url as CFURL, [], &app)==errSecSuccess, let app,
              SecRequirementCreateWithString(rule as CFString, [], &requirement)==errSecSuccess, let requirement
        else {return false}
        return SecStaticCodeCheckValidity(app,[],requirement)==errSecSuccess
    }
}

enum Entry {
    static func looksYouTube(_ link:String)->Bool {
        link.range(of:#"(?i)(?:^|\s|https?://)(?:[a-z0-9-]+\.)*(?:youtube\.com|youtu\.be|youtube-nocookie\.com)/"#,
                   options:.regularExpression) != nil
    }
    static func isWeb(_ value:String)->Bool {
        let t=value.trimmingCharacters(in:.whitespacesAndNewlines)
        guard t.utf8.count<=12000, !t.contains(where:{$0.isWhitespace}), !t.contains("\\"),
              let u=URLComponents(string:t.contains("://") ? t : "https://"+t),
              ["http","https"].contains(u.scheme?.lowercased() ?? ""),u.user==nil,u.password==nil,
              let h=u.host,h.contains("."),!h.hasSuffix(".local"),!h.hasPrefix("127."),!h.hasPrefix("0.") else {return false}
        return t.contains("://") || (h.split(separator:".").last?.allSatisfy({$0.isLetter}) == true)
    }
    static func miniPath(_ value:String) -> Bool {
        value.utf8.count<=12000 && (value.hasPrefix("#小程序://") || value.hasPrefix("weixin://dl/business/") ||
            value.hasPrefix("weixin://dl/launch") ||
            value.range(of:#"^/?(?:[A-Za-z0-9_-]+/)*pages/[a-zA-Z0-9_./-]{1,240}\?"#,options:.regularExpression) != nil)
    }
    static func site(_ value:String)->String? {
        if miniPath(value) {return "微信小程序"}
        guard isWeb(value),let u=URLComponents(string:value.contains("://") ? value:"https://"+value),
              let h=u.host?.lowercased(),h==u.percentEncodedHost?.lowercased(),u.port==nil else {return nil}
        switch h {
        case "weixin.qq.com" where u.path.hasPrefix("/sph/"),
             "channels.weixin.qq.com" where ["/finder-preview/pages/sph","/finder-preview/pages/sph/"].contains(u.path):return "微信视频号"
        case "mp.weixin.qq.com" where u.path.hasPrefix("/a/") || u.path.hasPrefix("/wxopen/"):return "微信小程序"
        case "wxaurl.cn","www.wxaurl.cn","wxmpurl.cn","www.wxmpurl.cn":return "微信小程序"
        case "github.com","raw.githubusercontent.com":return u.path.hasSuffix(".wxml") ? "小程序模板":nil
        case "douyin.com","www.douyin.com","m.douyin.com","www.iesdouyin.com","iesdouyin.com","v.douyin.com":return "抖音"
        case "xiaohongshu.com","www.xiaohongshu.com","xhslink.com":return "小红书"
        case "kuaishou.com","www.kuaishou.com","v.kuaishou.com","v.m.chenzhongtech.com":return "快手"
        case "www.bilibili.com","bilibili.com","m.bilibili.com","b23.tv":return "哔哩哔哩"
        default:return nil
        }
    }
    // Match a URL embedded in the platform's share text without forwarding the
    // user's caption, invitation code or instructions to the website.
    static func webLinks(_ text:String)->[String] {
        guard text.utf8.count<=48000 else {return []}
        let regex=try! NSRegularExpression(pattern:#"(?i)https?://[^\s<>"“”【】《》「」，。；！、（）]+"#)
        return regex.matches(in:text,range:NSRange(text.startIndex...,in:text)).compactMap { match in
            guard let r=Range(match.range,in:text) else {return nil}
            var raw=String(text[r])
            while let c=raw.last,",.;!)]}".contains(c){raw.removeLast()}
            return isWeb(raw) ? raw:nil
        }
    }
    static func batch(_ text:String)->[String] {
        var seen=Set<String>(),list=[String]()
        for raw in text.split(whereSeparator:{$0.isWhitespace}) {
            let value=String(raw).trimmingCharacters(in:CharacterSet(charactersIn:"<>《》「」，。；"))
            let matches=value.contains("://") ? webLinks(value) : (isWeb(value) ? [value]:[])
            for hit in matches {
                let url=YouTubeVideo(hit)?.watchURL ?? (hit.contains("://") ? hit : "https://"+hit)
                if seen.insert(url).inserted {list.append(url)}
                if list.count>100 {return list}
            }
        }
        return list
    }
}
