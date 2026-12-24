#!/bin/zsh
set -eu
umask 077
cd -- "${0:A:h}/.."
temp=$(mktemp -d)
trap 'if [[ -d "$temp" ]];then /bin/rm -rf -- "$temp";fi' EXIT
swiftc -warnings-as-errors YouTube.swift Tests/YouTubeTests.swift -o "$temp/URLs"
"$temp/URLs" "$@"
swiftc -DVIDEO_SAVE_TESTS -parse-as-library -swift-version 5 -warnings-as-errors VideoSave.swift YouTube.swift Workspace.swift Localization.swift BackendEnglish.swift Tests/ModelTests.swift -o "$temp/Model"
"$temp/Model"
