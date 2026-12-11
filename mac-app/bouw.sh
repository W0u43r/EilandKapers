#!/bin/bash
# Bouwt Eilandkapers.app uit mac-app/main.swift. Nodig: de Xcode Command Line Tools (swiftc).
set -e
cd "$(dirname "$0")/.."
APP=Eilandkapers.app
TMP=$(mktemp -d)
swiftc -O -target arm64-apple-macos12 mac-app/main.swift -o "$TMP/arm64" -framework Cocoa -framework WebKit
swiftc -O -target x86_64-apple-macos12 mac-app/main.swift -o "$TMP/x86_64" -framework Cocoa -framework WebKit
lipo -create "$TMP/arm64" "$TMP/x86_64" -output "$TMP/Eilandkapers"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp icoon/Eilandkapers.icns "$APP/Contents/Resources/Eilandkapers.icns"
cat > "$APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>Eilandkapers</string>
  <key>CFBundleDisplayName</key><string>Eilandkapers</string>
  <key>CFBundleIdentifier</key><string>nl.eilandkapers.tv</string>
  <key>CFBundleExecutable</key><string>Eilandkapers</string>
  <key>CFBundleIconFile</key><string>Eilandkapers</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>2.0</string>
  <key>CFBundleVersion</key><string>2</string>
  <key>LSMinimumSystemVersion</key><string>12.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSPrincipalClass</key><string>NSApplication</string>
  <key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
  <key>NSHumanReadableCopyright</key><string>Eilandkapers, een zelfbedacht piratenbordspel</string>
</dict>
</plist>
PLIST
# Nieuw bestand ernaast en dan verplaatsen, zodat een draaiende oude versie niet stukgaat.
mv -f "$TMP/Eilandkapers" "$APP/Contents/MacOS/Eilandkapers"
xattr -cr "$APP"
codesign --force --deep -s - "$APP"
touch "$APP"
rm -rf "$TMP"
echo "Klaar: $APP"
