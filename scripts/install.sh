#!/usr/bin/env bash
set -euo pipefail
# X_Cue 一键启动与更新脚本（国内免代理直连 + 全新 Mac/Linux 免装 Docker/Git/Python 自动绿色引导）

export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$HOME/.local/bin:$HOME/.cargo/bin:$HOME/.local/share/cue/bin:$HOME/.local/share/mise/shims:${PATH:-}"

FORCE_UPDATE="${CUE_UPDATE:-0}"
for arg in "$@"; do
  case "$arg" in
    --update|-u) FORCE_UPDATE="1" ;;
  esac
done

PORT="${CUE_PORT:-${CINEBRIDGE_PORT:-8767}}"
if ! [[ "$PORT" =~ ^[0-9]+$ ]] || (( PORT < 1 || PORT > 65535 )); then
  echo "无效端口号：${PORT}（需为 1~65535 之间的整数）" >&2
  exit 1
fi

MIRROR_BASE="${CUE_MIRROR_BASE:-https://raw.githubusercontent.com/zhangjunmiao123/X_Cue/main}"
MIRROR_BASE="${MIRROR_BASE%/}"
MIRROR_HOST="${MIRROR_BASE#https://}"
MIRROR_HOST="${MIRROR_HOST#http://}"
MIRROR_HOST="${MIRROR_HOST%/}"
TARGET_VERSION="0.8.12"
url="http://127.0.0.1:${PORT}"

local_health_body() {
  curl --noproxy '*' -fsS --connect-timeout 2 --max-time 3 "${url}/healthz" 2>/dev/null || true
}

local_health_ok() {
  local body
  body="$(local_health_body)"
  [[ "$body" == *'"app"'* && "$body" == *'"X_Cue"'* ]]
}

local_version_current() {
  local body
  body="$(local_health_body)"
  [[ "$body" == *"\"version\":\"${TARGET_VERSION}\""* || "$body" == *"\"version\": \"${TARGET_VERSION}\""* ]]
}

port_in_use() {
  if command -v lsof >/dev/null 2>&1; then
    lsof -nP -iTCP:"${PORT}" -sTCP:LISTEN >/dev/null 2>&1 && return 0
  fi
  if command -v ss >/dev/null 2>&1; then
    ss -tln "sport = :${PORT}" 2>/dev/null | grep -Eq "[:.]${PORT}[[:space:]]" && return 0
  fi
  local rc=0
  curl --noproxy '*' -sS --connect-timeout 1 --max-time 2 "${url}/healthz" -o /dev/null 2>/dev/null || rc=$?
  [[ "$rc" -ne 7 ]]
}

detect_lan_ip() {
  local ip=""
  if [[ "$(uname -s)" == "Darwin" ]] && command -v ipconfig >/dev/null 2>&1; then
    ip="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || true)"
  elif command -v hostname >/dev/null 2>&1; then
    ip="$(hostname -I 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i !~ /^127\./ && $i !~ /^172\.(1[6-9]|2[0-9]|3[0-1])\./ && $i ~ /^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$/){print $i; exit}}' || true)"
  fi
  if [[ -z "$ip" ]] && command -v ifconfig >/dev/null 2>&1; then
    ip="$(ifconfig 2>/dev/null | awk '/inet / && $2 != "127.0.0.1" && $2 !~ /^169\.254\./ {print $2; exit}' || true)"
  fi
  printf '%s' "$ip"
}

if [[ "$FORCE_UPDATE" != "1" ]] && local_health_ok && ! local_version_current; then
  echo "检测到修复更新 X_Cue v${TARGET_VERSION}，正在自动热升级..."
  FORCE_UPDATE="1"
fi

if [[ "$FORCE_UPDATE" != "1" ]]; then
  if local_health_ok; then
    lan_ip="$(detect_lan_ip)"
    echo "X_Cue 已在运行：${url}（如需升级最新版可加 --update 参数）"
    if [[ -n "$lan_ip" ]]; then
      echo "同一 Wi-Fi 手机 / iPhone 侧键识屏地址：http://${lan_ip}:${PORT}"
    fi
    if command -v open >/dev/null 2>&1; then
      open "$url" >/dev/null 2>&1 || true
    elif command -v xdg-open >/dev/null 2>&1; then
      xdg-open "$url" >/dev/null 2>&1 || true
    fi
    exit 0
  elif port_in_use; then
    echo "错误：本机端口 ${PORT} 已被其他程序占用（非 X_Cue 服务）。" >&2
    echo "请先关闭占用端口 ${PORT} 的程序，或改用其他端口启动：CUE_PORT=8767 bash install.sh" >&2
    exit 1
  fi
else
  if port_in_use && ! local_health_ok; then
    echo "错误：本机端口 ${PORT} 已被其他无关程序占用，无法在此端口升级启动 X_Cue。" >&2
    echo "请先关闭占用端口 ${PORT} 的程序，或指定新端口：CUE_PORT=8767 bash install.sh --update" >&2
    exit 1
  fi
fi

sync_source_tree() {
  local src="$1"
  local dst="$2"
  [[ -f "$src/pyproject.toml" ]] || return 1
  mkdir -p "$dst"
  local item
  for item in cinebridge scripts pyproject.toml requirements.lock compose.yaml docker-compose.fnos.yml Dockerfile .dockerignore README.md LICENSE SECURITY.md CONTRIBUTING.md; do
    if [[ -e "$src/$item" ]]; then
      if [[ -d "$src/$item" ]]; then
        rm -rf "$dst/${item}.cue-new"
        cp -R "$src/$item" "$dst/${item}.cue-new"
        rm -rf "$dst/$item"
        mv "$dst/${item}.cue-new" "$dst/$item"
      else
        cp -f "$src/$item" "$dst/$item"
      fi
    fi
  done
  chmod 0755 "$dst/scripts/install.sh" "$dst/scripts/X_Cue-Mac.command" 2>/dev/null || true
  return 0
}

fetch_latest_source() {
  local dest="$1"
  local repo="${2:-zhangjunmiao123/X_Cue}"
  local tmp_dir
  tmp_dir="$(mktemp -d "${TMPDIR:-/tmp}/cue-src.XXXXXX")"
  local tmp_tgz="$tmp_dir/pkg.tar.gz"
  local tmp_ext="$tmp_dir/extracted"

  if curl -fsSL --connect-timeout 6 --max-time 45 "${MIRROR_BASE}/cue-latest.tar.gz" -o "$tmp_tgz" 2>/dev/null; then
    mkdir -p "$tmp_ext"
    if tar -xzf "$tmp_tgz" -C "$tmp_ext" --strip-components=1 2>/dev/null && sync_source_tree "$tmp_ext" "$dest"; then
      rm -rf "$tmp_dir"
      return 0
    fi
  fi

  if command -v git >/dev/null 2>&1 && git clone --depth 1 "https://github.com/$repo.git" "$tmp_dir/gitrepo" >/dev/null 2>&1; then
    if sync_source_tree "$tmp_dir/gitrepo" "$dest"; then
      rm -rf "$tmp_dir"
      return 0
    fi
  fi

  rm -rf "$tmp_ext" && mkdir -p "$tmp_ext"
  if curl -fsSL --connect-timeout 8 --max-time 60 "https://codeload.github.com/$repo/tar.gz/refs/heads/main" -o "$tmp_tgz" 2>/dev/null; then
    if tar -xzf "$tmp_tgz" -C "$tmp_ext" --strip-components=1 2>/dev/null && sync_source_tree "$tmp_ext" "$dest"; then
      rm -rf "$tmp_dir"
      return 0
    fi
  fi

  rm -rf "$tmp_dir"
  return 1
}

stop_existing_cue() {
  local stopped_any=0
  local pid_files=()
  [[ -n "${CINEBRIDGE_DATA:-}" ]] && pid_files+=("${CINEBRIDGE_DATA}/serve.pid")
  pid_files+=("$HOME/.cinebridge/serve.pid" "$HOME/.local/share/cinebridge/serve.pid")

  local pf pid cmdline
  for pf in "${pid_files[@]}"; do
    if [[ -f "$pf" ]]; then
      pid="$(tr -d '[:space:]' < "$pf" 2>/dev/null || true)"
      if [[ "$pid" =~ ^[0-9]+$ ]] && (( pid > 1 )) && [[ "$pid" != "$$" ]] && kill -0 "$pid" 2>/dev/null; then
        cmdline="$(ps -p "$pid" -o command= 2>/dev/null || true)"
        if [[ "$cmdline" == *"cinebridge"* || "$cmdline" == *"uvicorn"* || "$cmdline" == *".venv-cue"* ]]; then
          kill -TERM "$pid" 2>/dev/null || true
          stopped_any=1
        fi
      fi
      rm -f "$pf" 2>/dev/null || true
    fi
  done

  local matched_pids=()
  while IFS= read -r line; do
    [[ -z "$line" ]] && continue
    pid="${line%% *}"
    cmdline="${line#* }"
    if [[ "$pid" =~ ^[0-9]+$ ]] && (( pid > 1 )) && [[ "$pid" != "$$" ]]; then
      if [[ "$cmdline" == *".venv-cue"* && "$cmdline" == *"cinebridge"* ]] || [[ "$cmdline" == *"cinebridge"* && "$cmdline" == *"serve"* ]]; then
        kill -TERM "$pid" 2>/dev/null || true
        matched_pids+=("$pid")
        stopped_any=1
      fi
    fi
  done < <(ps -axo pid=,command= 2>/dev/null | awk '{$1=$1; print}' || true)

  if (( stopped_any == 1 )); then
    echo "正在平滑停止旧版 X_Cue 本机进程..."
    for _ in $(seq 1 10); do
      port_in_use || break
      sleep 0.4
    done
    if (( ${#matched_pids[@]} > 0 )); then
      for pid in "${matched_pids[@]}"; do
        kill -0 "$pid" 2>/dev/null && kill -KILL "$pid" 2>/dev/null || true
      done
    fi
  fi
}

if [[ -f ./compose.yaml && -f ./pyproject.toml ]] && grep -q 'name = "x-cue"' ./pyproject.toml; then
  install_dir="$PWD"
  if [[ "$FORCE_UPDATE" != "1" ]] && ! grep -q "version = \"${TARGET_VERSION}\"" ./pyproject.toml; then
    FORCE_UPDATE="1"
  fi
  if [[ "$FORCE_UPDATE" == "1" ]]; then
    echo "正在更新当前目录 X_Cue 至最新版本..."
    fetch_latest_source "$install_dir" || echo "提示：在线拉取更新未成功，将继续使用当前本地代码启动。"
  fi
else
  CUE_REPO="${CUE_REPO:-zhangjunmiao123/X_Cue}"
  [[ "$CUE_REPO" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || { echo '无效仓库名称' >&2; exit 1; }
  install_dir="${CUE_INSTALL_DIR:-$HOME/X_Cue}"
  if [[ -f "$install_dir/pyproject.toml" && "$FORCE_UPDATE" != "1" ]] && ! grep -q "version = \"${TARGET_VERSION}\"" "$install_dir/pyproject.toml"; then
    FORCE_UPDATE="1"
  fi
  if [[ ! -f "$install_dir/pyproject.toml" || "$FORCE_UPDATE" == "1" ]]; then
    echo "正在获取 X_Cue 最新正式版..."
    if ! fetch_latest_source "$install_dir" "$CUE_REPO"; then
      echo "下载 X_Cue 源码失败，请检查网络连接后重试。" >&2
      exit 1
    fi
  fi
fi

cd "$install_dir"

if [[ "$FORCE_UPDATE" == "1" ]]; then
  stop_existing_cue
fi

wait_and_open_browser() {
  local target_url="$1"
  for _ in $(seq 1 80); do
    if local_health_ok; then
      echo "X_Cue 服务已就绪：${target_url}"
      if command -v open >/dev/null 2>&1; then
        open "$target_url" >/dev/null 2>&1 || true
      elif command -v xdg-open >/dev/null 2>&1; then
        xdg-open "$target_url" >/dev/null 2>&1 || true
      fi
      return 0
    fi
    sleep 0.5
  done
  return 1
}

if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
  compose_file="compose.yaml"
  # On a Linux host (including fnOS), host networking is required to reach the
  # official Xunlei client on 127.0.0.1; that profile listens on 8767.
  if [[ "$(uname -s)" == "Linux" && -f docker-compose.fnos.yml && "$PORT" == "8767" ]]; then
    compose_file="docker-compose.fnos.yml"
  fi
  echo "检测到运行中的 Docker，正在构建并启动 X_Cue（首次构建可能需要几分钟）..."
  if CUE_PORT="$PORT" docker compose -f "$compose_file" up -d --build --force-recreate --wait --wait-timeout 300; then
    wait_and_open_browser "$url" || true
    lan_ip="$(detect_lan_ip)"
    printf '\nX_Cue 已在后台常驻启动：%s\n' "$url"
    if [[ -n "$lan_ip" ]]; then
      printf '同一 Wi-Fi 手机 / iPhone 侧键识屏地址：http://%s:%s\n' "$lan_ip" "$PORT"
    else
      printf '局域网其他设备访问：http://<本机局域网IP>:%s\n' "$PORT"
    fi
    exit 0
  fi
  if [[ "$FORCE_UPDATE" == "1" ]] && port_in_use && local_health_ok; then
    CUE_PORT="$PORT" docker compose -f "$compose_file" down >/dev/null 2>&1 || true
  fi
  echo "Docker 启动未成功，切换本机 Python 极速模式..."
elif [[ -d "$HOME/.docker" || -d "/Applications/Docker.app" || -d "/Applications/OrbStack.app" ]]; then
  echo "提示：检测到本机安装了 Docker 但当前未运行，将使用本机独立 Python 数据目录启动（若之前在 Docker 内绑定过账号，启动 Docker 后重跑即可恢复）。"
fi

if port_in_use; then
  if ! local_health_ok; then
    echo "错误：端口 ${PORT} 已被其他程序占用，请先释放端口或设置 CUE_PORT=8767 后重试。" >&2
    exit 1
  fi
  stop_existing_cue
  if port_in_use; then
    echo "提示：端口 ${PORT} 上已有运行中的 X_Cue 容器或守护实例，请停止旧容器后再切换到本机模式。" >&2
    exit 1
  fi
fi

find_python311() {
  for cand in python3.13 python3.12 python3.11 /opt/homebrew/bin/python3 /usr/local/bin/python3; do
    if command -v "$cand" >/dev/null 2>&1; then
      if "$cand" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
        echo "$cand"
        return 0
      fi
    fi
  done
  if [[ "$(uname -s)" != "Darwin" ]] || xcode-select -p >/dev/null 2>&1; then
    if command -v python3 >/dev/null 2>&1 && python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
      echo "python3"
      return 0
    fi
  fi
  return 1
}

VENV_DIR="$install_dir/.venv-cue"
PYPI_MIRRORS=(
  "https://pypi.tuna.tsinghua.edu.cn/simple"
  "https://mirrors.aliyun.com/pypi/simple/"
  "https://pypi.org/simple"
)

uv_fast_install() {
  local uv_bin="$1"
  local py_target="$VENV_DIR/bin/python"
  local lock_file="$install_dir/requirements.lock"
  local mirror

  if [[ -f "$lock_file" ]]; then
    for mirror in "${PYPI_MIRRORS[@]}"; do
      echo "  -> 正在连接软件源 (${mirror}) 安装锁定组件..."
      if "$uv_bin" pip install --python "$py_target" --only-binary=:all: --index-url "$mirror" "setuptools>=75" -r "$lock_file" \
        && "$uv_bin" pip install --python "$py_target" --no-build-isolation --no-deps -e "$install_dir"; then
        return 0
      fi
      echo "  -> 锁定二进制包在当前源未命中或网络超时，尝试下一方式..."
    done
  fi

  for mirror in "${PYPI_MIRRORS[@]}"; do
    echo "  -> 正在连接软件源 (${mirror}) 兼容安装组件..."
    if "$uv_bin" pip install --python "$py_target" --index-url "$mirror" -e "$install_dir"; then
      return 0
    fi
    echo "  -> 当前镜像响应异常，正在自动切换备用源..."
  done
  return 1
}

pip_fast_install() {
  local pip_bin="$1"
  local lock_file="$install_dir/requirements.lock"
  local mirror

  if [[ -f "$lock_file" ]]; then
    for mirror in "${PYPI_MIRRORS[@]}"; do
      echo "  -> 正在连接软件源 (${mirror}) 安装锁定组件..."
      if "$pip_bin" install --disable-pip-version-check --only-binary=:all: -i "$mirror" "setuptools>=75" -r "$lock_file" \
        && "$pip_bin" install --disable-pip-version-check --no-build-isolation --no-deps -e "$install_dir"; then
        return 0
      fi
      echo "  -> 锁定二进制包在当前源未命中或网络超时，尝试下一方式..."
    done
  fi

  for mirror in "${PYPI_MIRRORS[@]}"; do
    echo "  -> 正在连接软件源 (${mirror}) 兼容安装组件..."
    if "$pip_bin" install --disable-pip-version-check --progress-bar on -i "$mirror" -e "$install_dir"; then
      return 0
    fi
    echo "  -> 当前镜像响应异常，正在自动切换备用源..."
  done
  return 1
}

bootstrap_with_uv() {
  local uv_dir="$HOME/.local/share/cue/bin"
  local uv_bin=""
  if command -v uv >/dev/null 2>&1; then
    uv_bin="$(command -v uv)"
  elif [[ -x "$uv_dir/uv" ]]; then
    uv_bin="$uv_dir/uv"
  else
    echo "本机未检测到 Python 3.11+，正在自动下载轻量独立运行引擎（免装 Xcode 与 Homebrew）..."
    mkdir -p "$uv_dir"
    if ! (curl -LsSf --connect-timeout 6 --max-time 45 "${MIRROR_BASE}/uv-install.sh" | env UV_UNMANAGED_INSTALL="$uv_dir" sh >/dev/null 2>&1 \
      || curl -LsSf --connect-timeout 10 --max-time 60 "https://astral.sh/uv/install.sh" | env UV_UNMANAGED_INSTALL="$uv_dir" sh >/dev/null 2>&1); then
      return 1
    fi
    uv_bin="$uv_dir/uv"
  fi
  [[ -x "$uv_bin" ]] || return 1
  if [[ ! -x "$VENV_DIR/bin/python" ]]; then
    echo "[1/2] 正在通过高速镜像自动准备独立 Python 3.12 环境..."
    if ! env UV_PYTHON_INSTALL_MIRROR="https://mirror.nju.edu.cn/github-release/indygreg/python-build-standalone" "$uv_bin" venv --python 3.12 "$VENV_DIR" 2>/dev/null; then
      "$uv_bin" venv --python 3.12 "$VENV_DIR"
    fi
  fi
  echo "[2/2] 正在通过高速镜像安装 X_Cue 组件..."
  uv_fast_install "$uv_bin"
}

if [[ ! -x "$VENV_DIR/bin/cinebridge" || "$FORCE_UPDATE" == "1" ]]; then
  if PYTHON_BIN="$(find_python311)"; then
    if [[ ! -x "$VENV_DIR/bin/python" ]]; then
      echo "[1/3] 首次运行：正在创建本地独立运行环境..."
      "$PYTHON_BIN" -m venv "$VENV_DIR"
    fi
    echo "[2/3] 正在通过高速镜像安装依赖组件（约 15~30 秒）..."
    pip_fast_install "$VENV_DIR/bin/pip"
    echo "[3/3] 依赖安装完成！"
  else
    if ! bootstrap_with_uv; then
      echo "自动准备 Python 3.12 失败，请先安装 Python 3.11+（https://www.python.org/downloads/）后重试。" >&2
      exit 1
    fi
  fi
fi

lan_ip="$(detect_lan_ip)"
printf '\n正在启动 X_Cue 服务：%s（就绪后将自动打开浏览器）\n' "$url"
if [[ -n "$lan_ip" ]]; then
  printf '同一 Wi-Fi 手机 / iPhone 侧键识屏地址：http://%s:%s\n' "$lan_ip" "$PORT"
fi
printf '日常使用请将此窗口最小化（直接关闭此窗口将停止后台追更与侧键服务）。\n\n'

(wait_and_open_browser "$url" || true) &
exec "$VENV_DIR/bin/cinebridge" serve --host 0.0.0.0 --port "$PORT"
