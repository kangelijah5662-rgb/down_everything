# Build and verify 5.2.0

Use an Apple silicon Mac running macOS 15+, Xcode Command Line Tools with a recent Swift compiler and macOS SDK, [Homebrew](https://brew.sh/) in `/opt/homebrew`, and Chrome in Applications. Run these commands from the source root.

```sh
/opt/homebrew/bin/brew install uv ffmpeg node
zsh setup.command
zsh build.sh
codesign --verify --deep --strict dist/下载万物.app
zsh 验收/check_swift.sh
~/.local/share/down-everything/5.2/bin/python -B -m unittest discover -s .
```

The builder refuses to overwrite an existing app. Choose a new output path with `zsh build.sh "$PWD/dist/second/下载万物.app"`. The builder compiles for arm64, generates the icon, copies workers and localizations, then signs locally. Verification checks bundle integrity. It does not provide a Developer ID or notarization.

## Local integration test

Use two terminals at the project root. Keep the first running while the second checks the packaged workers. Stop the first with Ctrl+C afterwards. Use the same available port in both and ensure `ffmpeg` is on PATH.

```sh
# Terminal 1
~/.local/share/down-everything/5.2/bin/python -B 验收/fixture.py --port 19736
```

```sh
# Terminal 2
~/.local/share/down-everything/5.2/bin/python -B 验收/check_download.py dist/下载万物.app --port 19736
```

The fixture serves synthetic local files including silent media on loopback. The checker imports the app's Python worker and points it at a temporary directory. It does not automate the graphical interface.

| Public build verification on the build Mac | Outcome |
| --- | --- |
| Python 3.14.3, 19 installed packages, dependency check | Passed |
| Python tests | 157 passed |
| Swift model checks | 231 passed |
| URL and identity tests | 9 valid, 17 invalid, 4 input checks and identity checks passed |
| Local web page | 7 distinct files across 5 categories including a rendered image matched byte for byte |
| Direct links | Redirect, extensionless response, Chinese filename, collision protection and download quarantine checked |
| Failure paths | Rejected HTML disguised as MP4/PDF and HTTP 404. Cancelling a slow ZIP left no output in this fixture |
| Public bundle | Ad hoc signature verified. Optional res-downloader test skipped |

This run does not cover a clean second Mac, every live service, real account logins, the optional WeChat installation, or Gatekeeper approval after download.

## Code map

- `VideoSave.swift` handles state, job lifetime and private process pipes. `Workspace.swift` presents views. `YouTube.swift` handles recognized URLs and identity checks. `Localization.swift` and `BackendEnglish.swift` handle translations.
- `save.py` dispatches JSON requests. `resources.py`, `resume_engine.py` and `page_items.py` handle file discovery and transfers. The catalog, feed, document and gallery engines specialize in public pages. `rendered.py` and `offline_engine.py` cover browser work and archives.
- `media_engine.py`, `youtube_direct.py` and site adapters handle media. Keep credentials out of tests and use only synthetic fixtures.

## Optional extension

The public archive omits res-downloader. Standard direct downloads work independently. `direct.go` and `build-res.sh` describe a separate extension for putyy/res-downloader 4.0.0-beta.8. It uses the upstream FileDownloader with a direct URL command. Building the extension requires reviewed upstream sources including a built frontend/dist, checked Go dependencies, Go, Python and the macOS toolchain. The script applies a Go overlay and preserves upstream LICENSE and NOTICE. The main builder accepts a compatible helper app as a second argument. Audit upstream embedded assets and third-party licenses before any redistribution. No upstream binaries are included here.
