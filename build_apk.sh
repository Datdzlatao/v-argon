#!/usr/bin/env bash
set -euo pipefail

# Script tự động build APK cho ứng dụng Android SmartFarm
# Cách dùng:
#   ./build_apk.sh              # Build bản debug (mặc định, cài đặt được ngay lên máy)
#   ./build_apk.sh release      # Build bản release (unsigned nếu chưa cấu hình keystore)
#   ./build_apk.sh --clean      # Clean trước khi build debug
#   ./build_apk.sh --install    # Build debug và tự động cài qua adb nếu có thiết bị kết nối

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ANDROID_DIR="$ROOT_DIR/android"
DIST_DIR="$ANDROID_DIR/dist"

BUILD_TYPE="debug"
DO_CLEAN=false
DO_INSTALL=false

for arg in "$@"; do
    case "$arg" in
        debug|Debug)
            BUILD_TYPE="debug"
            ;;
        release|Release)
            BUILD_TYPE="release"
            ;;
        --clean|-c)
            DO_CLEAN=true
            ;;
        --install|-i)
            DO_INSTALL=true
            ;;
        --help|-h)
            sed -n '3,9p' "$0"
            exit 0
            ;;
        *)
            echo "❌ Tham số không hợp lệ: $arg"
            echo "Dùng: ./build_apk.sh [debug|release] [--clean] [--install]"
            exit 1
            ;;
    esac
done

if [ ! -d "$ANDROID_DIR" ] || [ ! -f "$ANDROID_DIR/gradlew" ]; then
    echo "❌ Không tìm thấy thư mục Android hoặc gradlew tại: $ANDROID_DIR"
    exit 1
fi

chmod +x "$ANDROID_DIR/gradlew"
mkdir -p "$DIST_DIR"

cd "$ANDROID_DIR"

if [ "$BUILD_TYPE" = "release" ]; then
    GRADLE_TASK="assembleRelease"
    APK_SRC="$ANDROID_DIR/app/build/outputs/apk/release/app-release-unsigned.apk"
    APK_ALT="$ANDROID_DIR/app/build/outputs/apk/release/app-release.apk"
else
    GRADLE_TASK="assembleDebug"
    APK_SRC="$ANDROID_DIR/app/build/outputs/apk/debug/app-debug.apk"
    APK_ALT=""
fi

echo "🚀 Bắt đầu build APK ($BUILD_TYPE)..."
if [ "$DO_CLEAN" = true ]; then
    echo "🧹 Đang dọn dẹp build cũ (clean)..."
    ./gradlew clean "$GRADLE_TASK"
else
    ./gradlew "$GRADLE_TASK"
fi

if [ -f "$APK_SRC" ]; then
    BUILT_APK="$APK_SRC"
elif [ -n "$APK_ALT" ] && [ -f "$APK_ALT" ]; then
    BUILT_APK="$APK_ALT"
else
    echo "❌ Build xong nhưng không tìm thấy file APK đầu ra."
    exit 1
fi

TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
OUT_APK="$DIST_DIR/smartfarm-${BUILD_TYPE}-${TIMESTAMP}.apk"
LATEST_APK="$DIST_DIR/smartfarm-${BUILD_TYPE}-latest.apk"

cp "$BUILT_APK" "$OUT_APK"
cp "$BUILT_APK" "$LATEST_APK"

APK_SIZE="$(du -h "$OUT_APK" | cut -f1)"
echo "✅ Build APK thành công!"
echo "📦 File gốc   : $BUILT_APK"
echo "📦 Bản lưu    : $OUT_APK ($APK_SIZE)"
echo "📦 Bản mới nhất: $LATEST_APK"

if [ "$DO_INSTALL" = true ]; then
    if ! command -v adb >/dev/null 2>&1; then
        echo "⚠️ Không tìm thấy lệnh 'adb' để cài đặt tự động."
        exit 0
    fi
    if adb get-state >/dev/null 2>&1; then
        echo "📲 Đang cài đặt APK lên thiết bị Android qua adb..."
        adb install -r "$LATEST_APK"
        echo "✅ Đã cài đặt xong!"
    else
        echo "⚠️ Không có thiết bị Android nào đang kết nối qua adb."
    fi
fi
