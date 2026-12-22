#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
app="local-data/CytotoxicVision.app"
if [[ -L local-data || -L "$app" ]]; then
    echo "Choose a local checkout without symbolic links in the launcher path." >&2
    exit 1
fi
release=$(awk -F'"' '/^version = / {print $2; exit}' pyproject.toml)
version=$(echo "$release" | sed -E 's/^([0-9]+\.[0-9]+\.[0-9]+).*/\1/')
mkdir -p local-data
scratch=$(mktemp -d "$PWD/local-data/.cv-launcher.XXXXXXXX")
trap 'rm -rf "$scratch"' EXIT
contents="$scratch/CytotoxicVision.app/Contents"
icons="$scratch/AppIcon.iconset"
mkdir -p "$contents/MacOS" "$contents/Resources" "$icons"
swiftc -parse-as-library -module-cache-path /tmp/cv-swift-cache \
    -target "$(uname -m)-apple-macosx13.0" macos/Launcher.swift macos/Workspace.swift \
    -o "$contents/MacOS/CytotoxicVision"
for size in 16 32 128 256 512; do
    sips -z "$size" "$size" src/cytotoxicvision/icon.png --out "$icons/icon_${size}x${size}.png" >/dev/null
    sips -z "$((2 * size))" "$((2 * size))" src/cytotoxicvision/icon.png --out "$icons/icon_${size}x${size}@2x.png" >/dev/null
done
swift -module-cache-path /tmp/cv-swift-cache - "$icons" "$contents/Resources/AppIcon.icns" <<'SWIFT'
import Foundation
func chunk(_ type: String, _ bytes: Data) -> Data {
    var size = UInt32(bytes.count + 8).bigEndian
    return Data(type.utf8) + Data(bytes: &size, count: 4) + bytes
}
let icons = URL(fileURLWithPath: CommandLine.arguments[1])
let sizes = [16, 32, 128, 256, 512]
var payload = Data()
for (suffix, codes) in [("", ["icp4", "icp5", "ic07", "ic08", "ic09"]),
                        ("@2x", ["ic11", "ic12", "ic13", "ic14", "ic10"])] {
    for (size, code) in zip(sizes, codes) {
        let png = icons.appendingPathComponent("icon_\(size)x\(size)\(suffix).png")
        payload += chunk(code, try Data(contentsOf: png))
    }
}
try chunk("icns", payload).write(to: URL(fileURLWithPath: CommandLine.arguments[2]))
SWIFT
cat > "$contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key><string>CytotoxicVision</string>
    <key>CFBundleIdentifier</key><string>io.github.sthsci.CytotoxicVision</string>
    <key>CFBundleExecutable</key><string>CytotoxicVision</string>
    <key>CFBundlePackageType</key><string>APPL</string>
    <key>CFBundleIconFile</key><string>AppIcon.icns</string>
    <key>CFBundleShortVersionString</key><string>$version</string>
    <key>CFBundleVersion</key><string>$version</string>
    <key>CVPackageVersion</key><string>$release</string>
    <key>LSMinimumSystemVersion</key><string>13.0</string>
    <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
PLIST
plutil -lint "$contents/Info.plist"
codesign --force --sign - "$scratch/CytotoxicVision.app"
codesign --verify --strict "$scratch/CytotoxicVision.app"
if [[ -e "$app" ]]; then
    [[ $(plutil -extract CFBundleIdentifier raw "$app/Contents/Info.plist") == "io.github.sthsci.CytotoxicVision" ]]
    # Swap bundles without modifying the executable of a running session.
    swift -module-cache-path /tmp/cv-swift-cache - "$scratch/CytotoxicVision.app" "$app" <<'SWIFT'
import Darwin
if renamex_np(CommandLine.arguments[1], CommandLine.arguments[2], UInt32(RENAME_SWAP)) != 0 {
    perror("Replacing CytotoxicVision.app")
    exit(1)
}
SWIFT
else
    mv "$scratch/CytotoxicVision.app" "$app"
fi
codesign --verify --strict "$app"
mkdir "$scratch/editor"
touch "$scratch/editor/project.json"
"$app/Contents/MacOS/CytotoxicVision" --self-test "$scratch/editor"
echo "Built $PWD/$app"
