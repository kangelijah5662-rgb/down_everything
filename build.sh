#!/bin/zsh
set -eu
umask 077
cd -- "${0:A:h}"
dest="${1:-$PWD/dist/下载万物.app}"
if [[ -e "$dest" ]]; then echo "目标已存在，未覆盖 $dest"; exit 1; fi
d=$(mktemp -d)
trap 'if [[ -d "$d" ]]; then /bin/rm -rf -- "$d"; fi' EXIT
app="$d/下载万物.app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
swiftc -parse-as-library -swift-version 5 -target arm64-apple-macos15.0 -warnings-as-errors -O VideoSave.swift YouTube.swift Workspace.swift Localization.swift BackendEnglish.swift -o "$app/Contents/MacOS/VideoSave"
cp save.py public_shares.py douyin_public.py ks_public.py xhs_public.py mini_public.py youtube_direct.py offline_engine.py catalog_engine.py resume_engine.py resources.py page_items.py rendered.py media_engine.py youtube_session.py feed_engine.py document_engine.py gallery_engine.py "$app/Contents/Resources/"
engine="${2:-}"
if [[ -n "$engine" ]]; then
test -x "$engine/Contents/MacOS/res-downloader"
codesign --verify --strict --deep "$engine"
strings -a "$engine/Contents/MacOS/res-downloader" | grep -q 'main.videoSaveDirect' || exit 5
mkdir -p "$app/Contents/Helpers"
ditto "$engine" "$app/Contents/Helpers/res-downloader.app"
fi
mkdir "$d/Icon.iconset"
swift Icon.swift "$d/Icon.iconset"
iconutil -c icns "$d/Icon.iconset" -o "$app/Contents/Resources/Icon.icns"
plutil -lint Info.plist
cp Info.plist "$app/Contents/"
for lang in zh-Hans en; do
  plutil -lint "$lang.lproj/InfoPlist.strings"
  mkdir -p "$app/Contents/Resources/$lang.lproj"
  cp "$lang.lproj/InfoPlist.strings" "$app/Contents/Resources/$lang.lproj/"
done
codesign --force --sign - "$app"
codesign --verify --deep --strict "$app"
mkdir -p "$(dirname "$dest")"
mv "$app" "$dest"
