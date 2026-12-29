#!/usr/bin/env bash
set -euo pipefail

# 双击即可在 macOS 启动 X_Cue（既支持在仓库目录内运行，也支持单文件独立下载后自举安装并打开浏览器）
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
export CUE_PORT="${CUE_PORT:-8767}"
MIRROR_BASE="${CUE_MIRROR_BASE:-https://raw.githubusercontent.com/zhangjunmiao123/X_Cue/main/scripts}"
MIRROR_BASE="${MIRROR_BASE%/}"

echo "=========================================="
echo "  X_Cue 正在启动..."
echo "=========================================="

run_cue() {
  if [[ -f "$SCRIPT_DIR/../pyproject.toml" && -f "$SCRIPT_DIR/install.sh" ]]; then
    cd "$SCRIPT_DIR/.."
    bash "$SCRIPT_DIR/install.sh" "$@"
  elif [[ -f "$SCRIPT_DIR/pyproject.toml" && -f "$SCRIPT_DIR/scripts/install.sh" ]]; then
    cd "$SCRIPT_DIR"
    bash "$SCRIPT_DIR/scripts/install.sh" "$@"
  elif [[ -f "$SCRIPT_DIR/install.sh" ]]; then
    bash "$SCRIPT_DIR/install.sh" "$@"
  else
    curl -fsSL --connect-timeout 8 --max-time 30 "${MIRROR_BASE}/install.sh" | bash -s -- "$@"
  fi
}

if ! run_cue "$@"; then
  echo ""
  echo "启动遇到问题，请查看上方提示或检查网络连接后重试。"
  read -r -p "按回车键退出..."
  exit 1
fi
