# 下载万物 · down_everything

**把网页里的文件挑出来，批量存到 Mac。** 粘贴一个网址，可以直接保存文件，也可以先看清单、筛选再下载。还支持网页存档和本地音视频转换。

[**下载 5.2.0 · macOS arm64 ZIP**](https://github.com/kangelijah5662-rgb/down_everything/releases/download/v5.2.0/down_everything-5.2.0-macOS-arm64.zip) · [校验值与发布说明](https://github.com/kangelijah5662-rgb/down_everything/releases/tag/v5.2.0) · [完整使用手册](docs/GUIDE.zh-CN.md) · [English](README.en.md)

> **Apple 芯片 Mac · macOS 15 或更高版本。** 首次使用需要联网安装组件。应用采用本地临时签名，未经 Apple 公证，系统可能阻止首次启动。无 Intel、Windows 或手机版。

![下载万物中文界面](docs/zh.png)

## 第一次安装

1. 下载上面的应用 ZIP 和同一发布页的 `SHA256SUMS.txt`，都放在「下载」目录。在终端运行 `cd ~/Downloads && shasum -a 256 -c SHA256SUMS.txt`，确认显示 `OK` 后解压应用 ZIP。GitHub 的 Source code 压缩包用于自行编译。
2. 安装 [Homebrew](https://brew.sh/zh-cn/)（默认位置 `/opt/homebrew`）。如要扫描动态页面或存档网页，请安装 [Google Chrome](https://www.google.com/chrome/) 到「应用程序」。
3. 打开「终端」逐行运行以下命令。若解压目录不同，请把第二行改为实际目录。

```sh
/opt/homebrew/bin/brew install uv ffmpeg node
cd ~/Downloads/down_everything-5.2.0
zsh setup.command
```

4. 看到「组件已就绪」后，把「下载万物.app」拖到「应用程序」并打开。安装脚本、两个依赖清单在安装时须放在一起。系统拦截、组件缺失或需要微信视频号时，请看[安装与排错](docs/GUIDE.zh-CN.md)。

## 用本项目的截图试一次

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

## 开发和验证

SwiftUI 提供界面和任务状态，Python 组件负责页面识别、下载和校验。默认构建不包含可选的 res-downloader。请安装 Xcode 命令行工具和上面的 Homebrew 依赖，在源码根目录运行以下命令。

```sh
zsh setup.command
zsh build.sh
zsh 验收/check_swift.sh
~/.local/share/down-everything/5.2/bin/python -B -m unittest discover -s .
```

产物位于 `dist/下载万物.app`。更多信息见[开发与验收](docs/DEVELOPMENT.md)、[第三方组件](THIRD_PARTY.md)和[安全反馈](SECURITY.md)。自有代码与说明采用 [MIT](LICENSE) 许可证。下载内容的权利由各自权利人保留。
