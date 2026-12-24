# down_everything · 下载万物

Pick files from a webpage, download a list of URLs, archive a public page or convert local media on a Mac. Use the globe control to switch to English.

[Download 5.2.0 for Apple silicon](https://github.com/kangelijah5662-rgb/down_everything/releases/download/v5.2.0/down_everything-5.2.0-macOS-arm64.zip) · [Release & SHA-256](https://github.com/kangelijah5662-rgb/down_everything/releases/tag/v5.2.0) · [中文手册](docs/GUIDE.zh-CN.md) · [Build & tests](docs/DEVELOPMENT.md)

![English interface](docs/en.png)

## Install

Requires macOS 15+ on Apple silicon, [Homebrew](https://brew.sh) in `/opt/homebrew` and Internet access for setup. Install [Chrome](https://www.google.com/chrome/) in Applications for rendered pages and web archives. Download the application ZIP and SHA256SUMS.txt to Downloads. Run `cd ~/Downloads && shasum -a 256 -c SHA256SUMS.txt`. After an OK result, extract the ZIP and run the following in Terminal.

```sh
/opt/homebrew/bin/brew install uv ffmpeg node
cd ~/Downloads/down_everything-5.2.0
zsh setup.command
```

Keep both requirements files next to the script. Move 下载万物.app to Applications once setup reports Ready. The build is ad hoc signed and has no Apple notarization. If macOS blocks it, review the source and build locally with `zsh build.sh` and Xcode Command Line Tools. Keep system protections enabled.

## Use

- Choose Direct and paste `https://raw.githubusercontent.com/kangelijah5662-rgb/down_everything/v5.2.0/docs/en.png` to test. Files go to `~/Downloads/视频保存`. Turn off Start on paste in Settings to review URLs first.
- Auto detects direct links and supported public pages. Use the file picker for attachments, galleries and feeds. Select Video or Audio for a supported individual work. Batch accepts up to 100 distinct links, one per line. Review pages awaiting selection before quitting. The batch queue is temporary.
- Archive a public page as PDF, long PNG, MHTML or Markdown. Dynamic sections may be missing. Use Library to find saved items and make MP3, WAV, MP4 or JPG copies where supported.
- Use only content you have permission to save. Sites may restrict access. YouTube sign-in reuse is opt-in via an external Video Grabber session. An interrupted single YouTube request can restart after three seconds on relaunch. Stop it before quitting to prevent this.
- Optional WeChat Channels support requires `zsh setup.command --wechat`. Resolving these links sends them to Tencent Yuanbao, including in Auto and batch mode. Only sign in on Tencent's own page. The optional 90-second clipboard listener checks new copies for matching links.
- Setup installs a per-user environment at `~/.local/share/down-everything/5.2`. To uninstall, quit, remove the app and this environment. Keep wanted downloads and shared login data. Never post cookies, private URLs or unredacted logs.

[MIT for original work](LICENSE) · [Third-party terms](THIRD_PARTY.md) · [Security](SECURITY.md) · [中文首页](README.md)
