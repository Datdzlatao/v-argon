#!/usr/bin/env bash
set -euo pipefail

# Script chạy nhanh repo ECC (Everything Claude Code)
# Cách dùng:
#   ./run_ecc.sh                 # Chạy Web Dashboard tại http://127.0.0.1:3456 (mặc định)
#   ./run_ecc.sh web [port]      # Chạy Web Dashboard với port tùy chọn
#   ./run_ecc.sh gui             # Chạy giao diện Desktop Tkinter (ecc_dashboard.py)
#   ./run_ecc.sh install [args]  # Chạy bộ cài đặt ./install.sh của ECC
#   ./run_ecc.sh test            # Cài dependency (nếu thiếu) và chạy npm test

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ECC_DIR="$ROOT_DIR/ECC"
REPO_URL="https://github.com/affaan-m/ECC.git"

if [ ! -d "$ECC_DIR" ]; then
    echo "📥 Chưa thấy thư mục ECC, đang clone từ $REPO_URL..."
    git clone --depth 1 "$REPO_URL" "$ECC_DIR"
fi

cd "$ECC_DIR"

MODE="${1:-web}"
if [ $# -gt 0 ]; then
    shift
fi

case "$MODE" in
    web)
        PORT="${1:-3456}"
        if ! command -v node >/dev/null 2>&1; then
            echo "❌ Không tìm thấy Node.js. Vui lòng cài Node.js >= 18."
            exit 1
        fi
        echo "🚀 Đang khởi chạy ECC Web Dashboard tại http://127.0.0.1:$PORT ..."
        exec node scripts/dashboard-web.js "$PORT"
        ;;
    gui)
        if ! command -v python3 >/dev/null 2>&1; then
            echo "❌ Không tìm thấy python3."
            exit 1
        fi
        echo "🚀 Đang khởi chạy ECC Desktop Dashboard (Tkinter)..."
        exec python3 ./ecc_dashboard.py "$@"
        ;;
    install)
        chmod +x ./install.sh
        echo "🚀 Đang chạy trình cài đặt ECC (./install.sh)..."
        exec ./install.sh "$@"
        ;;
    test)
        if ! command -v npm >/dev/null 2>&1; then
            echo "❌ Không tìm thấy npm."
            exit 1
        fi
        if [ ! -d "$ECC_DIR/node_modules" ]; then
            echo "📦 Đang cài đặt npm dependencies..."
            npm install
        fi
        echo "🧪 Đang chạy bộ kiểm tra ECC (npm test)..."
        exec npm test
        ;;
    --help|-h|help)
        sed -n '4,10p' "$0"
        exit 0
        ;;
    *)
        echo "❌ Chế độ không hợp lệ: $MODE"
        sed -n '4,10p' "$0"
        exit 1
        ;;
esac
