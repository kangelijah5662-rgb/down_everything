# down_everything · 下载万物

**Need just the PDFs from a page full of attachments?** Paste a supported page URL, filter by name or type, then save your selection in one batch. You can also queue up to 100 distinct URLs, archive public pages and convert local media.

[**Windows x64 portable**](https://github.com/kangelijah5662-rgb/down_everything/releases/download/v5.2.1/DownEverything-5.2.1-Windows-x64.zip) · [**Mac Apple silicon**](https://github.com/kangelijah5662-rgb/down_everything/releases/download/v5.2.0/down_everything-5.2.0-macOS-arm64.zip) · [中文首页](README.md)

The Windows ZIP runs after extraction and has a Chinese interface. The Mac app supports English and Chinese and needs a one-time online setup on macOS 15+.

## Try the picker on a GitHub release

![Mac file picker showing five release files, then a search for x64 and the selected Windows ZIP](docs/pick-en.gif)

- Choose **Pick files** (选文件) and paste this release URL. On Windows, click **开始下载**. The Mac app scans on paste by default.

```text
https://github.com/kangelijah5662-rgb/down_everything/releases/tag/v5.2.1
```

- Type `x64` into **Search files** (筛选 on Windows). Of the five entries on this release, only `DownEverything-5.2.1-Windows-x64.zip` matches.
- Stop here to try the filter without downloading. To save the ZIP, select the row and click **Download selected** (下载所选).

The walkthrough uses the Mac interface and the actual release listing. Results on other pages depend on layout and access. Save only content you have permission to download.

If this saved you time, **Star** the repo to find it again. [Report a problem or suggest a feature](https://github.com/kangelijah5662-rgb/down_everything/issues) with your OS version and steps. Remove private links and credentials first.

## Windows 10 22H2 / 11 x64 · 5.2.1

[Check the SHA-256](https://github.com/kangelijah5662-rgb/down_everything/releases/tag/v5.2.1), extract the **entire** portable ZIP and double-click `DownEverything.exe`. Keep the app, runtime and media folders together. No separate Python, FFmpeg or Node install. Dynamic pages and archives use Microsoft Edge. The executable is unsigned. Keep Windows security protections enabled.

The Windows interface is in Chinese. Paste one URL per line, click **开始下载** to start and **打开目录** to show saved files. Use **选文件** for web selection and **下载所选** to download selected rows. No account session reuse or WeChat Channels support in this version. [Windows guide](windows/README.md) · [Build and licenses](windows/NOTICES.md)

## macOS · 5.2.0

[Mac release & SHA-256](https://github.com/kangelijah5662-rgb/down_everything/releases/tag/v5.2.0) · [中文手册](docs/GUIDE.zh-CN.md) · [Build & tests](docs/DEVELOPMENT.md)

![Mac English interface](docs/en.png)

Use the globe control to switch the Mac app to English.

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
