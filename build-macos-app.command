#!/bin/zsh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
APP_SOURCE="$SCRIPT_DIR/macos/Logic Podcast Automation.js"
APP_TARGET="$SCRIPT_DIR/Logic Podcast Automation.app"
APP_ICON="$SCRIPT_DIR/macos/assets/LPA.icns"

if [[ "${1:-}" == "--standalone" ]]; then
  cd "$SCRIPT_DIR"
  export PYINSTALLER_CONFIG_DIR="$SCRIPT_DIR/build/cache"
  .venv/bin/python -m PyInstaller --windowed --onedir --name "Logic Podcast Automation" \
    --distpath "${LPA_DIST_DIR:-dist}" \
    --specpath build --paths src --icon "$APP_ICON" --osx-bundle-identifier com.lpa.podcast \
    --add-data "$SCRIPT_DIR/src/daw_podcast_automation/gui_assets:daw_podcast_automation/gui_assets" \
    --collect-all librosa --collect-data webview --hidden-import webview.platforms.cocoa \
    --exclude-module tkinter --exclude-module matplotlib --exclude-module pytest \
    --log-level WARN macos/desktop.py
  exit
fi

/usr/bin/osacompile -l JavaScript -o "$APP_TARGET" "$APP_SOURCE"

if [[ -f "$APP_ICON" ]]; then
  cp "$APP_ICON" "$APP_TARGET/Contents/Resources/LPA.icns"
  /usr/libexec/PlistBuddy -c "Set :CFBundleIconFile LPA" "$APP_TARGET/Contents/Info.plist" >/dev/null
  /usr/libexec/PlistBuddy -c "Set :CFBundleIconName LPA" "$APP_TARGET/Contents/Info.plist" >/dev/null
fi

echo "App generada en: $APP_TARGET"
