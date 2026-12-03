#!/bin/zsh
# 构建 PresenceCalendar.app（读课表小助手）到 build/PresenceCalendar.app
# 签名：默认用临时签名（ad-hoc），重新构建后要再双击一次授权。
# 设置 PRESENCE_SIGN_IDENTITY 为钥匙串里的证书名可改用固定签名，重新构建后不用重新授权。
set -euo pipefail
cd "${0:A:h}/.."

app=build/PresenceCalendar.app
rm -rf "$app"
mkdir -p "$app/Contents/MacOS"
xcrun swiftc -O -swift-version 5 -target "$(uname -m)-apple-macos14.0" \
  -o "$app/Contents/MacOS/PresenceCalendar" Sources/main.swift
cp Resources/Info.plist "$app/Contents/Info.plist"
codesign --force --sign "${PRESENCE_SIGN_IDENTITY:--}" --identifier ai.ignat.presence.calendar "$app"
codesign --verify --strict "$app"
echo "已构建 $app"
