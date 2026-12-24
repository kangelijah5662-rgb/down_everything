#!/bin/zsh
# Build from the unpacked and dependency-checked 4.0.0-beta.8 source tree.
# The input tree needs a built frontend/dist. There is no plugin bundle step.
set -eu
umask 077
base="${0:A:h}"
up="$1"
dest="$2"
[[ ! -e "$dest" && -d "$up/frontend/dist" ]]
tmp=$(mktemp -d "$TMPDIR/resbuild.XXXXXXXX")
trap '/bin/rm -rf -- "$tmp"' EXIT
cd -P "$up"
python3 - "$tmp" "$base" <<'PY'
import sys,json,pathlib
p=pathlib.Path
d=p(sys.argv[1]).resolve()
s=p("main.go").read_text()
assert s.count('func main() {')==1
(d/'entry.go').write_text(s.replace('func main() {','''// Locally extended for the VideoSave direct file command.
func main() {
    if len(os.Args)>1 && os.Args[1]=="direct" {
        os.Exit(videoSaveDirect())
    }'''))
(d/'build.json').write_text(json.dumps({'Replace':{str(p("main.go").resolve()):str(d/'entry.go'),str(p("videosave.go").resolve()):str((p(sys.argv[2])/'direct.go').resolve())}}))
PY
CGO_ENABLED=1 CGO_CFLAGS="-mmacosx-version-min=12.0" CGO_LDFLAGS="-mmacosx-version-min=12.0" MACOSX_DEPLOYMENT_TARGET=12.0 go build -mod=readonly -overlay="$tmp/build.json" -buildvcs=false -trimpath -tags production -ldflags="-w -s -X res-downloader/internal/app.ReleaseVersion=4.0.0-beta.8" -o "$tmp/res-downloader" .
strings -a "$tmp/res-downloader" | grep -q "main.videoSaveDirect" || exit 5
mkdir -p "$dest/Contents/MacOS" "$dest/Contents/Resources"
cp "$tmp/res-downloader" "$dest/Contents/MacOS/"
cp build/darwin/Info.plist "$dest/Contents/"
cp LICENSE NOTICE "$dest/Contents/Resources/"
printf '%s\n' 'Local build of putyy/res-downloader 4.0.0-beta.8 with an additional direct URL command and no bundled interception plugins. This is not an official build.' >> "$dest/Contents/Resources/NOTICE"
mkdir -p "$tmp/icons.iconset"
for size in 16 32 128 256 512; do
  sips -z "$size" "$size" build/appicon.png --out "$tmp/icons.iconset/icon_${size}x${size}.png" > /dev/null
  sips -z "$((size*2))" "$((size*2))" build/appicon.png --out "$tmp/icons.iconset/icon_${size}x${size}@2x.png" > /dev/null
done
iconutil -c icns "$tmp/icons.iconset" -o "$dest/Contents/Resources/icons.icns"
codesign --force --sign - "$dest"
codesign --verify --strict --deep "$dest"
"$dest/Contents/MacOS/res-downloader" cli --help | head -2

