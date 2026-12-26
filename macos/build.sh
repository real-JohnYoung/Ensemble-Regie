#!/bin/zsh
set -eu
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
cd "${0:A:h:h}"
tmp=$(mktemp -d)
target="$tmp/Ensemble Régie.app/Contents"
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$target/MacOS" "$target/Resources" "$tmp/Room.iconset"
export CLANG_MODULE_CACHE_PATH="${TMPDIR:-/tmp}/airoom-swift-modules"
swiftc -target arm64-apple-macosx13.0 -Osize macos/main.swift -o "$tmp/EnsembleRegie"
strip -x "$tmp/EnsembleRegie"
cp "$tmp/EnsembleRegie" "$target/MacOS/"
cp macos/Info.plist "$target/"
swift macos/icon.swift "$tmp/Room.iconset"
cp "$tmp/Room.iconset/Room.icns" "$target/Resources/"
cp app.py engine.py storage.py mobile.py "$target/Resources/"
mkdir -p "$target/Resources/web" "$target/Resources/skills/ai-room/scripts" "$target/Resources/skills/ai-room/agents"
cp web/{index.html,qr.js,receipts.js,mobile.html,mobile.js,mobile.css,app.js,style.css,themes.css,roles.json,locales.json,stone.svg,iris.svg} "$target/Resources/web/"
cp skills/ai-room/SKILL.md "$target/Resources/skills/ai-room/"
cp skills/ai-room/scripts/bridge.py "$target/Resources/skills/ai-room/scripts/"
cp skills/ai-room/agents/openai.yaml "$target/Resources/skills/ai-room/agents/"
codesign --force --sign - "$tmp/Ensemble Régie.app"
codesign --verify --strict --deep "$tmp/Ensemble Régie.app"
/usr/bin/rsync -a "$tmp/Ensemble Régie.app/" "Ensemble Régie.app/"
# Finder may attach metadata shortly after copying a bundle into a synced folder.
for delay in 0 0.2 0.5 1; do
    sleep "$delay"
    xattr -d com.apple.FinderInfo "Ensemble Régie.app" 2>/dev/null || true
    if codesign --verify --strict --deep "Ensemble Régie.app" 2>/dev/null; then
        du -sh "Ensemble Régie.app"
        exit 0
    fi
done
codesign --verify --strict --deep "Ensemble Régie.app"
du -sh "Ensemble Régie.app"
