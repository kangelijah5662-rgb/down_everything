#!/bin/zsh
set -eu
umask 077
cd -- "${0:A:h}"
export PATH=/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin
[[ "$(uname -m)" == arm64 && "$(sw_vers -productVersion | cut -d. -f1)" -ge 15 ]] || { echo "需要 Apple 芯片及 macOS 15+ / Apple silicon and macOS 15+ required"; exit 1; }
for cmd in uv ffmpeg ffprobe node; do
  [[ -x "/opt/homebrew/bin/$cmd" ]] || { echo "缺少 / Missing $cmd. 先安装 Homebrew，再运行 / Run: brew install uv ffmpeg node"; exit 1; }
done
[[ -x "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" ]] || echo "部分功能需要 Google Chrome / Install Chrome for rendered pages and archives."
base="$HOME/.local/share/down-everything"
envdir="$base/5.2"
[[ ! -L "$base" && ! -L "$envdir" ]] || { echo "Refusing symbolic link"; exit 1; }
mkdir -p "$base"
if [[ ! -e "$envdir" ]]; then
  uv venv --python 3.14 "$envdir"
elif [[ ! -f "$envdir/pyvenv.cfg" || ! -x "$envdir/bin/python" ]]; then
  echo "请先检查已有目录 / Unexpected directory: $envdir"; exit 1
fi
py="$envdir/bin/python"
extra=()
case "${1:-}" in
  --wechat) extra+=(wx-downloader==0.1.2) ;;
  "") ;;
  *) echo "Usage: zsh setup.command [--wechat]"; exit 2 ;;
esac
uv pip install --python "$py" --only-binary :all: -r requirements.txt "${extra[@]}"
uv pip check --python "$py"
"$py" -I -B -c 'import httpx, playwright.sync_api, yt_dlp, gallery_dl'
"$envdir/bin/yt-dlp" --ignore-config --version
"$envdir/bin/gallery-dl" --version
if [[ "${1:-}" == --wechat ]]; then test -x "$envdir/bin/wx-downloader"; fi
echo "组件已就绪。请打开「下载万物」。 / Ready. Open down_everything."
