// swiftc YouTube.swift Tests/YouTubeTests.swift -o /tmp/VideoSaveTests
import Foundation

@main
struct TransferTests {
    static func main() throws {
        let id="jwzSmRUxcBA"
        let watch="https://www.youtube.com/watch?v="+id
        let valid = [watch, "https://youtu.be/"+id+"?si=private",
                     "https://m.youtube.com/shorts/"+id+"/?feature=share",
                     "youtube.com/live/"+id, "https://www.youtube-nocookie.com/embed/"+id,
                     "https://music.youtube.com/watch?v="+id+"&list=playlist&index=2",
                     "从这里打开 "+watch+"#extras","  www.youtube.com/watch?feature=x&v="+id+"  ",
                     "http://www.youtube.com/v/"+id]
        for input in valid {
            guard let video=YouTubeVideo(input) else { fatalError(input) }
            precondition(video.id==id && video.watchURL==watch)
        }
        let rejected = ["","https://youtube.com/", "https://youtube.com/playlist?list=123",
            watch+"&v="+id,watch+"0","https://other.example/?link="+watch,
            "https://www.youtube.com.bad.example/watch?v="+id,"https://evil.youtube.com/watch?v="+id,
            "https://youtube.com@other.example/watch?v="+id,"https://me@youtube.com/watch?v="+id,
            "https://youtube.com:1234/watch?v="+id, "https://www.youtube.com/redirect?q="+watch,
            "file://youtube.com/watch?v="+id,"https://www.youtube.com/watch?v=123%2F4567890",
            "https://youtu.be//"+id,watch+" "+watch,"https://youtu.be/"+id+"/extra"]
        for input in rejected { precondition(YouTubeVideo(input)==nil,input) }
        let list=Entry.batch(valid[1]+"\n"+watch+"\nhttps://example.org/song.mp3")
        precondition(list == [watch,"https://example.org/song.mp3"])
        precondition(!Entry.isWeb("https://name@youtube.com/watch?v="+id))
        precondition(!Entry.isWeb("file:///tmp/file"))
        precondition(Entry.isWeb("www.example.org/music"))
        precondition(!GrabberApp.verified(URL(fileURLWithPath:"/System/Applications/Calculator.app",isDirectory:true)))
        if CommandLine.arguments.contains("--verify-install") { precondition(GrabberApp.verified()) }
        print("Passed \(valid.count) valid, \(rejected.count) invalid, 4 input checks and identity checks.")
    }
}
