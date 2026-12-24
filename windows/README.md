# 下载万物 · Windows 便携版 5.2.1

适用于 Windows 10 22H2 / Windows 11，Intel 或 AMD 64 位电脑。无需另装 Python、Node.js、FFmpeg 或运行命令。使用系统自带的 .NET Framework 4.8。公开网页存档和动态内容识别需要 Microsoft Edge。

## 第一次打开

1. 从 https://github.com/kangelijah5662-rgb/down_everything/releases/tag/v5.2.1 下载 DownEverything-5.2.1-Windows-x64.zip。FFmpeg-8.1-sources.zip 仅供查阅源码。
2. 右键 ZIP，选「全部解压」。建议使用较短的本机路径，如 D:\Apps。保留 app、media 和 runtime 三个文件夹。
3. 打开 DownEverything 文件夹，双击 DownEverything.exe。不要直接在压缩包内运行或单独移动 EXE。
4. 粘贴网页或文件链接，选择模式，点「开始下载」。首次试用可以选「直链」并输入下面的地址。

https://raw.githubusercontent.com/kangelijah5662-rgb/down_everything/v5.2.1/docs/zh.png

默认位置为用户目录下的 Downloads\下载万物。可点「更改目录」选择本机 NTFS 文件夹，点「打开目录」查看文件。保存位置仅在本次运行中有效。

## 下载、选择和转换

- 自动模式会直接保存文件或显示候选项。想先查看清单时选「选文件」。直接文件地址仍会直接保存。支持普通网页、部分公开图集、公开发布附件、RSS / Atom、部分在线文档与作品页。网站规则、地区和页面变动可能影响结果。
- 输入框每行一个链接，每批最多 100 个不同地址。Ctrl + Enter 开始。暂停在当前任务结束后生效。停止会中断当前任务并清空未开始的队列。退出前自行保留所需链接。
- 在列表中用 Ctrl 或 Shift 多选，或先按文件名、类型或来源筛选，再点「全选当前」和「下载所选」。切换筛选会重置选择。清空列表不删除下载文件。失败后可点「重试失败」。
- 「视频」「音频」适用于获准下载的单条公开作品。Windows 版不使用登录 Cookie，不支持微信视频号、Video Grabber 登录复用和受保护内容。网站如果要求验证，请使用原站允许的下载方式。
- 「PDF」「长图」「MHTML」「正文」分别导出 PDF、PNG、离线网页和 Markdown。受保护内容或动态页面可能不完整。请勿提交不可信链接。
- 转换时把音视频放在当前保存目录，选择 MP3、WAV、MP4 或 JPG，再点「转换目录内文件」。保留原文件。MP4 使用 MPEG-4 Part 2 和 AAC，JPG 需要视频画面。
- 直链遇到网络中断时，只有来源支持范围请求和可靠版本标识才有机会续传。强制停止可能丢失进度。重名会加序号。来自公开目录的 SHA-256 如有提供会在保存前验证。

## 验证范围

在 GitHub 的 Windows Server 2025 x64 环境里，从 ZIP 解压并启动程序，用本地测试网页检查了批量下载、动态图片、7 个文件逐字节比对、4 种格式转换、重名保护、错误拦截、取消清理、断点续传和下载来源标记。没有逐台测试 Windows 10 和 11 实机，也没有逐一验证所有在线网站。

## 安全和排错

这是未购买商业签名的便携版，Windows 可能提示未知发布者。下载前确认仓库名称和版本，核验 SHA256SUMS.txt。可用 PowerShell 的 Get-FileHash 命令核对 ZIP。不要关闭 Defender、SmartScreen 或组织安全策略。无法确认来源时停止运行。

若启动失败请重新完整解压至本机短路径，检查系统版本和文件是否完整。动态页面缺项时检查 Edge。无法写入时检查权限、磁盘空间和路径长度。文件必须能写入 Windows 网络来源标记。禁止在不信任的共享目录中使用。程序不会自动打开下载的文件。只下载你有权保存的内容，遵守来源网站规则。网络请求会暴露来源地址和 IP 给相关服务器，避免输入私人链接。

卸载时退出程序并移除解压得到的 DownEverything 目录，保留已下载的文件。下载目录的 .videosave-resume-v1 中可能有续传信息，清理会丢失进度。授权见 LICENSE 和 NOTICES.md。问题反馈请访问 https://github.com/kangelijah5662-rgb/down_everything/issues ，请勿提交身份资料或私密链接。

## English

Windows x64 portable build with a Chinese interface. Extract the entire application ZIP to a short local folder, then open DownEverything.exe. Keep all subfolders together. No separate Python, Node or FFmpeg install is needed. Web rendering uses Microsoft Edge. The executable is unsigned. Verify the digest and keep Windows security protections enabled.
