# Third-party components

For the portable Windows distribution see [Windows notices](windows/NOTICES.md). The separately installed dependencies below describe the macOS build.

The [MIT license](LICENSE) applies to original project materials. External components keep their own terms. The standard release ships a Swift app, original Python workers, setup scripts and documentation. It installs the following dependencies separately. See [requirements.txt](requirements.txt) and [engines-v4.txt](engines-v4.txt) for versions.

| Component | License reported by the installed Python distribution |
| --- | --- |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) | Unlicense |
| [yt-dlp-ejs](https://github.com/yt-dlp/ejs) | Unlicense AND MIT AND ISC |
| [gallery-dl](https://github.com/mikf/gallery-dl) | GPL-2.0-only |
| [Mutagen](https://github.com/quodlibet/mutagen) | GPL-2.0-or-later |
| [Playwright](https://github.com/microsoft/playwright-python), requests | Apache-2.0 |
| httpx, httpcore, websockets, idna | BSD-3-Clause |
| anyio, h11, brotli, charset-normalizer, urllib3 | MIT |
| certifi | MPL-2.0 |
| greenlet | MIT AND PSF-2.0 |
| typing_extensions | PSF-2.0 |
| pycryptodomex | BSD and public domain components |

For exact notices see the licenses installed in each distribution. Review the installed build of [FFmpeg](https://ffmpeg.org/legal.html) before redistribution. Its license depends on build options. Python, uv, Homebrew, Node.js, Google Chrome, macOS and Apple development tools are supplied separately.

- Optional [wx-downloader](https://github.com/QinGeneral/wx-downloader) 0.1.2 uses MIT terms with Commons Clause v1.0 restrictions including on selling the software. Review upstream terms before enabling or redistributing it. It is excluded from default setup.
- [Video Grabber](https://github.com/charlysole/video-grabber) is an optional, separately installed login provider.
- [res-downloader](https://github.com/putyy/res-downloader) 4.0.0-beta.8 is Apache-2.0 upstream. This repository contains local build tooling and a direct-command extension. The release omits the helper binary and upstream plugins.
- Research references for public share page handling include [douyin-parser](https://github.com/bitabc/douyin-parser), [KS2Downloader](https://github.com/siuchoi/KS2Downloader), [XHS-Downloader](https://github.com/JoeanAmier/XHS-Downloader) and [xiaohongshu-importer](https://github.com/bonchiang96/xiaohongshu-importer).

Names and marks belong to their respective owners. No affiliation or endorsement is implied. Website access and rights to downloaded materials are governed separately.
