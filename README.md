# 下载万物 · down_everything

**一个网页有几十个附件，只想下载其中的 PDF？** 把页面链接粘贴到「选文件」，按名称或类型筛选，选中需要的文件，一次保存。也能批量处理最多 100 个不同的链接、存档网页、转换本地音视频。

[**下载 Windows 便携版**](https://github.com/kangelijah5662-rgb/down_everything/releases/download/v5.2.1/DownEverything-5.2.1-Windows-x64.zip)　·　[**下载 Mac 版**](https://github.com/kangelijah5662-rgb/down_everything/releases/download/v5.2.0/down_everything-5.2.0-macOS-arm64.zip)　·　[English](README.en.md)

| 平台 | 怎么开始 | 说明 |
| --- | --- | --- |
| Windows 10 22H2 / 11 x64 · 5.2.1 | 解压整个 ZIP，双击 `DownEverything.exe` | [使用手册](windows/README.md) · [校验文件](https://github.com/kangelijah5662-rgb/down_everything/releases/download/v5.2.1/SHA256SUMS.txt) |
| Apple 芯片 Mac · macOS 15+ · 5.2.0 | 先按下方步骤安装组件 | [使用手册](docs/GUIDE.zh-CN.md) · [校验文件](https://github.com/kangelijah5662-rgb/down_everything/releases/download/v5.2.0/SHA256SUMS.txt) |

## 试一试 · 从 5 个文件中找出 Windows 便携包

![Mac 版操作图解：列出发布页的 5 个文件，搜索 x64，选中唯一匹配的 Windows ZIP](docs/pick-zh.gif)

1. 选择「选文件」，粘贴下面的 GitHub 发布页地址。Windows 点「开始下载」，Mac 默认粘贴后自动识别。
2. 在「筛选」或「搜索文件」中输入 `x64`。列表里只剩 `DownEverything-5.2.1-Windows-x64.zip`，可以先核对文件名和大小。
3. 需要这个包时，再选中它并点「下载所选」。**只想试筛选，到第二步就可以停。**

```text
https://github.com/kangelijah5662-rgb/down_everything/releases/tag/v5.2.1
```

上图是 Mac 版界面，展示的是该发布页的实际文件清单。其他网站能否列出附件取决于页面结构和访问权限。请只保存你有权下载的内容。

如果它帮你省下了逐个点链接的时间，欢迎在页面顶部点 **Star** 收藏。[反馈问题或建议](https://github.com/kangelijah5662-rgb/down_everything/issues)时，请附上系统版本和操作步骤，并去掉私人链接、账号和密钥。

## Windows 快速上手

1. 下载上面的 Windows 便携版，对压缩包点右键，选择「全部解压」。打开 `DownEverything` 文件夹，双击绿色箭头图标的 `DownEverything.exe`。请保留同目录的 app、media 和 runtime 文件夹。
2. 在上方输入框粘贴链接，每行一个，点「开始下载」。从网页挑选文件时选择「选文件」，按 Ctrl 或 Shift 多选，再点「下载所选」。
3. 点「打开目录」查看结果。默认保存在 `%USERPROFILE%\Downloads\下载万物`。

无需安装 Python、FFmpeg 或 Node。网页存档和动态内容识别使用系统 Edge。Windows 首版界面为中文，暂不支持微信视频号或登录复用。EXE 未做商业代码签名，SmartScreen 可能提示未知发布者，请核验来源并保持安全防护开启。[构建和第三方许可](windows/NOTICES.md)

## Mac 安装和使用

首次使用需要联网安装组件。应用采用本地临时签名，未经 Apple 公证，系统可能阻止首次启动。

![下载万物 Mac 中文界面](docs/zh.png)

1. 下载上面的 Mac ZIP 和 [Mac 发布页](https://github.com/kangelijah5662-rgb/down_everything/releases/tag/v5.2.0) 的 `SHA256SUMS.txt`，都放在「下载」目录。在终端运行 `cd ~/Downloads && shasum -a 256 -c SHA256SUMS.txt`，确认显示 `OK` 后解压应用 ZIP。GitHub 的 Source code 压缩包用于自行编译。
2. 安装 [Homebrew](https://brew.sh/zh-cn/)（默认位置 `/opt/homebrew`）。如要扫描动态页面或存档网页，请安装 [Google Chrome](https://www.google.com/chrome/) 到「应用程序」。
3. 打开「终端」逐行运行以下命令。若解压目录不同，请把第二行改为实际目录。

```sh
/opt/homebrew/bin/brew install uv ffmpeg node
cd ~/Downloads/down_everything-5.2.0
zsh setup.command
```

4. 看到「组件已就绪」后，把「下载万物.app」拖到「应用程序」并打开。安装脚本、两个依赖清单在安装时须放在一起。系统拦截、组件缺失或需要微信视频号时，请看[安装与排错](docs/GUIDE.zh-CN.md)。

### Mac 直链示例

选择「文件直链」，粘贴下方地址。默认自动开始，也可按回车。完成后点文件夹按钮，在 `~/Downloads/视频保存` 找到图片。

```text
https://raw.githubusercontent.com/kangelijah5662-rgb/down_everything/v5.2.0/docs/zh.png
```

| 想做的事 | 从这里开始 |
| --- | --- |
| 保存单个文件或公开作品 | 「自动」识别链接，或指定「视频」「音频」「文件直链」 |
| 从页面选多个附件 | 「选文件」按名称、类型、来源过滤，勾选后点「下载所选」 |
| 下载软件发布附件、论文、数据、播客 | 粘贴支持的目录、文档页面或 RSS/Atom 链接，核对文件大小再选 |
| 分批处理网址 | 「批量队列」每行一个，单批最多 100 个不同地址，可暂停、挑选、重试 |
| 保存网页 | 「网页存档」可选 PDF、PNG 长图、MHTML、Markdown |
| 转换已保存的文件 | 「文件库」搜索并点「转换」，按来源选择 MP3、WAV、MP4 或 JPG |

网站支持取决于页面结构、地区、权限和链接有效期。仅处理自己拥有或获准保存的内容。请遵守来源站点的规则。微信视频号需要另装可选组件，并会将分享链接交给腾讯元宝。YouTube 登录复用默认关闭。详见[支持范围、隐私和卸载](docs/GUIDE.zh-CN.md)。

## Mac 开发和验证

SwiftUI 提供界面和任务状态，Python 组件负责页面识别、下载和校验。默认构建不包含可选的 res-downloader。请安装 Xcode 命令行工具和上面的 Homebrew 依赖，在源码根目录运行以下命令。

```sh
zsh setup.command
zsh build.sh
zsh 验收/check_swift.sh
~/.local/share/down-everything/5.2/bin/python -B -m unittest discover -s .
```

产物位于 `dist/下载万物.app`。更多信息见[开发与验收](docs/DEVELOPMENT.md)、[第三方组件](THIRD_PARTY.md)和[安全反馈](SECURITY.md)。自有代码与说明采用 [MIT](LICENSE) 许可证。下载内容的权利由各自权利人保留。
