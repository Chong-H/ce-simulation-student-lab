#!/bin/bash
# 教师/个人环境准备：安装 ns-3.43 源码，并启用本实验需要的模块。
# 用法：bash ns3/install_ns3.sh
# 可选：NS3_WORK、NS3_DIR、NS3_PYTHON、JOBS、NS3_SHA256。
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
NS3_VER="3.43"
CMAKE_VER="3.30.5"
APT_COMMAND="sudo apt install -y g++ make cmake ninja-build pkg-config python3 curl tar bzip2 git ca-certificates"

fail() { printf '%s\n' "$*" >&2; exit 1; }
[ "$(uname -s)" = "Linux" ] || fail "本安装脚本用于 Linux。Windows 学生请使用教师的 Ubuntu 虚拟机。"
for tool in g++ make curl tar bzip2 sha256sum; do
  command -v "$tool" >/dev/null 2>&1 || fail "缺少 $tool。请由环境管理员执行：$APT_COMMAND"
done
NS3_PYTHON="${NS3_PYTHON:-/usr/bin/python3}"
[ -x "$NS3_PYTHON" ] || fail "找不到系统 Python 3。请执行：$APT_COMMAND"
"$NS3_PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 8))' || fail "ns-3.43 需要 Python 3.8 或更新版本。"
export NS3_PYTHON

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
export NS3_WORK NS3_DIR
mkdir -p "$NS3_WORK"

cmake_ok() {
  local candidate="$1" version
  [ -x "$candidate" ] || return 1
  version="$("$candidate" --version | awk 'NR == 1 {print $3}')" || return 1
  "$NS3_PYTHON" -c 'import re,sys; v=tuple(map(int,re.findall(r"\d+",sys.argv[1])[:2])); sys.exit(v < (3,13))' "$version"
}

download() {
  curl -fL --retry 3 --connect-timeout 20 --speed-time 60 --speed-limit 1024 "$1" -o "$2"
}

# 保持原 PATH；只有现有 CMake 不合用时才添加官方后备工具。
current_cmake="$(command -v cmake || true)"
if ! cmake_ok "$current_cmake"; then
  case "$(uname -m)" in
    x86_64|amd64) cmake_arch="x86_64" ;;
    aarch64|arm64) cmake_arch="aarch64" ;;
    *) fail "该 CPU 架构没有本脚本的 CMake 后备包。请安装 CMake >= 3.13：$APT_COMMAND" ;;
  esac
  tools_dir="$HOME/tools"
  cmake_name="cmake-$CMAKE_VER-linux-$cmake_arch"
  cmake_binary="$tools_dir/$cmake_name/bin/cmake"
  if ! cmake_ok "$cmake_binary"; then
    mkdir -p "$tools_dir"
    archive="$tools_dir/$cmake_name.tar.gz"
    checksum_list="$tools_dir/cmake-$CMAKE_VER-SHA-256.txt"
    release_url="https://github.com/Kitware/CMake/releases/download/v$CMAKE_VER"
    printf '下载官方 CMake %s，并核对发布清单中的 SHA256。\n' "$CMAKE_VER"
    download "$release_url/cmake-$CMAKE_VER-SHA-256.txt" "$checksum_list.part"
    mv "$checksum_list.part" "$checksum_list"
    checksum="$(awk -v name="$cmake_name.tar.gz" '$2 == name {print $1}' "$checksum_list")"
    [[ "$checksum" =~ ^[0-9a-fA-F]{64}$ ]] || fail "官方 CMake SHA256 清单未包含当前架构的归档。"
    if [ ! -f "$archive" ]; then
      download "$release_url/$cmake_name.tar.gz" "$archive.part"
      printf '%s  %s\n' "$checksum" "$archive.part" | sha256sum --check --status || fail "CMake 下载包 SHA256 不匹配。"
      mv "$archive.part" "$archive"
    else
      printf '%s  %s\n' "$checksum" "$archive" | sha256sum --check --status || fail "缓存的 CMake 包校验失败，请移走 $archive 后重试。"
    fi
    tar -tzf "$archive" >/dev/null
    tar -xzf "$archive" -C "$tools_dir"
    cmake_ok "$cmake_binary" || fail "CMake 后备工具无法运行，请通过系统包管理器安装。"
  fi
  export PATH="$tools_dir/$cmake_name/bin:$PATH"
fi

source_ready() {
  [ -f "$NS3_DIR/ns3" ] && [ -f "$NS3_DIR/CMakeLists.txt" ] && [ -f "$NS3_DIR/VERSION" ] || return 1
  [ "$(tr -d '[:space:]' < "$NS3_DIR/VERSION")" = "$NS3_VER" ] || return 1
  (cd "$NS3_DIR" && "$NS3_PYTHON" ./ns3 --help >/dev/null 2>&1)
}

if ! source_ready; then
  if [ -e "$NS3_DIR" ]; then
    [ -d "$NS3_DIR" ] || fail "NS3_DIR 不是目录：$NS3_DIR"
    [ -z "$(find "$NS3_DIR" -mindepth 1 -maxdepth 1 -print -quit)" ] || fail "该目录不是可运行的 ns-3.43 源码：$NS3_DIR。请检查路径，或另设一个空的 NS3_DIR。"
  fi
  archive="$NS3_WORK/ns-allinone-$NS3_VER.tar.bz2"
  source_prefix="ns-allinone-$NS3_VER/ns-$NS3_VER"
  if [ ! -f "$archive" ]; then
    printf '下载官方 ns-%s 源码。\n' "$NS3_VER"
    download "https://www.nsnam.org/releases/ns-allinone-$NS3_VER.tar.bz2" "$archive.part"
    archive_candidate="$archive.part"
  else
    archive_candidate="$archive"
  fi
  if [ -n "${NS3_SHA256:-}" ]; then
    [[ "$NS3_SHA256" =~ ^[0-9a-fA-F]{64}$ ]] || fail "NS3_SHA256 必须为 64 位十六进制摘要。"
    printf '%s  %s\n' "$NS3_SHA256" "$archive_candidate" | sha256sum --check --status || fail "ns-3 归档 SHA256 不匹配。"
  fi
  tar -tjf "$archive_candidate" > "$NS3_WORK/archive-list.log"
  grep -Fxq "$source_prefix/ns3" "$NS3_WORK/archive-list.log" || fail "下载内容不含预期的 ns-3.43 目录。"
  archive_version="$(tar -xOf "$archive_candidate" "$source_prefix/VERSION" | tr -d '[:space:]')"
  [ "$archive_version" = "$NS3_VER" ] || fail "下载归档中的 ns-3 版本不符。"
  if [ "$archive_candidate" != "$archive" ]; then
    mv "$archive_candidate" "$archive"
  fi
  mkdir -p "$NS3_DIR"
  tar -xjf "$archive" --strip-components=2 -C "$NS3_DIR" "$source_prefix"
  source_ready || fail "ns-3 源码解压后未通过运行检查，请查看 $NS3_DIR。"
  printf 'ns-3 归档结构和版本已检查；需要固定发行包摘要时可设置 NS3_SHA256。\n'
fi

printf '配置并编译场景，日志位于 %s；可用 JOBS 调整编译并发。\n' "$NS3_WORK"
bash "$HERE/build_ce4.sh" full
