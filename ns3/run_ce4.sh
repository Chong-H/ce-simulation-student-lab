#!/bin/bash
# 教师接口调用的场景入口，所有参数原样传给已编译的 ns-3.43 程序。
set -euo pipefail
if [ -z "${NS3_WORK:-}" ]; then
  if [ -f "$HOME/workCN/ns3work/ns-allinone-3.43/ns-3.43/ns3" ]; then
    NS3_WORK="$HOME/workCN/ns3work"
  else
    NS3_WORK="$HOME/ns3work"
  fi
fi
NS3_DIR="${NS3_DIR:-$NS3_WORK/ns-allinone-3.43/ns-3.43}"
binary="$NS3_DIR/build/scratch/ns3.43-ce4-optimized"
if [ ! -x "$binary" ]; then
  echo "找不到本实验场景：$binary" >&2
  echo "首次安装请运行 bash ns3/install_ns3.sh；已有源码请运行 bash ns3/build_ce4.sh full。" >&2
  exit 1
fi
export LD_LIBRARY_PATH="$NS3_DIR/build/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
exec "$binary" "$@"
