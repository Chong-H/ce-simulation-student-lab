#!/bin/bash
# 已有 ns-3：bash ns3/build_ce4.sh full；仅更新场景：bash ns3/build_ce4.sh。
# JOBS 默认不超过 4；NS3_WORK/NS3_DIR 可指向教师已经安装的 ns-3.43。
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
NS3_VER="3.43"
NS3_PYTHON="${NS3_PYTHON:-/usr/bin/python3}"
[ -x "$NS3_PYTHON" ] || { echo "找不到系统 Python 3，请先安装 python3 或设置 NS3_PYTHON。" >&2; exit 1; }
if [ -z "${NS3_WORK:-}" ]; then
  if [ -f "$HOME/workCN/ns3work/ns-allinone-$NS3_VER/ns-$NS3_VER/ns3" ]; then
    NS3_WORK="$HOME/workCN/ns3work"
  else
    NS3_WORK="$HOME/ns3work"
  fi
fi
case "$NS3_WORK" in /*) ;; *) NS3_WORK="$PWD/$NS3_WORK" ;; esac
NS3_DIR="${NS3_DIR:-$NS3_WORK/ns-allinone-$NS3_VER/ns-$NS3_VER}"
case "$NS3_DIR" in /*) ;; *) NS3_DIR="$PWD/$NS3_DIR" ;; esac
export NS3_WORK NS3_DIR NS3_PYTHON
if [ ! -f "$NS3_DIR/ns3" ] || [ ! -f "$NS3_DIR/VERSION" ] ||
   [ "$(tr -d '[:space:]' < "$NS3_DIR/VERSION")" != "$NS3_VER" ]; then
  echo "找不到 ns-3.43 源码：$NS3_DIR。首次安装请运行 bash ns3/install_ns3.sh。" >&2
  exit 1
fi

cmake_ok() {
  local candidate="$1" version
  [ -x "$candidate" ] || return 1
  version="$("$candidate" --version | awk 'NR == 1 {print $3}')" || return 1
  "$NS3_PYTHON" -c 'import re,sys; v=tuple(map(int,re.findall(r"\d+",sys.argv[1])[:2])); sys.exit(v < (3,13))' "$version"
}
if ! cmake_ok "$(command -v cmake || true)"; then
  case "$(uname -m)" in
    x86_64|amd64) cmake_arch="x86_64" ;;
    aarch64|arm64) cmake_arch="aarch64" ;;
    *) cmake_arch="unsupported" ;;
  esac
  fallback="$HOME/tools/cmake-3.30.5-linux-$cmake_arch/bin/cmake"
  if ! cmake_ok "$fallback"; then
    echo "需要 CMake >= 3.13，请安装系统 cmake，或运行 bash ns3/install_ns3.sh。" >&2
    exit 1
  fi
  export PATH="$(dirname "$fallback"):$PATH"
fi

if [ -z "${JOBS:-}" ]; then
  JOBS="$(getconf _NPROCESSORS_ONLN 2>/dev/null || printf '1')"
  if [ "$JOBS" -gt 4 ]; then JOBS=4; fi
fi
if ! [[ "$JOBS" =~ ^[1-9][0-9]*$ ]]; then
  echo "JOBS 必须为正整数。" >&2
  exit 1
fi
mkdir -p "$NS3_WORK" "$NS3_DIR/scratch"
if ! cmp -s "$HERE/ce4.cc" "$NS3_DIR/scratch/ce4.cc"; then
  cp "$HERE/ce4.cc" "$NS3_DIR/scratch/ce4.cc"
fi
cd "$NS3_DIR"
case "${1:-}" in
  full)
    if ! "$NS3_PYTHON" ./ns3 configure -d optimized --disable-examples --disable-tests \
        --enable-modules='core;network;internet;point-to-point;csma;bridge;applications;traffic-control;flow-monitor;internet-apps' \
        > "$NS3_WORK/configure.log" 2>&1; then
      tail -n 40 "$NS3_WORK/configure.log" >&2
      echo "配置失败，完整日志：$NS3_WORK/configure.log" >&2
      exit 1
    fi
    ;;
  "") ;;
  *) echo "用法：bash ns3/build_ce4.sh [full]" >&2; exit 1 ;;
esac
if ! "$NS3_PYTHON" ./ns3 build -j"$JOBS" > "$NS3_WORK/build.log" 2>&1; then
  tail -n 40 "$NS3_WORK/build.log" >&2
  echo "编译失败，完整日志：$NS3_WORK/build.log" >&2
  exit 1
fi
binary="$NS3_DIR/build/scratch/ns3.43-ce4-optimized"
[ -x "$binary" ] || { echo "构建后未发现 $binary，请使用 full 配置 optimized 场景。" >&2; exit 1; }
printf '编译成功（%s 并发）：%s\n' "$JOBS" "$binary"
