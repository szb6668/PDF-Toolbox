#!/bin/bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

DATA_ROOT="$HOME/Documents/LocalOCRStudio"
mkdir -p "$DATA_ROOT/input" "$DATA_ROOT/output"

if ! command -v docker >/dev/null 2>&1; then
  echo "未找到 Docker。请先安装并启动 Docker Desktop for Mac。"
  exit 1
fi

if ! docker info >/dev/null 2>&1; then
  echo "Docker Desktop 尚未启动。请启动后重新运行。"
  exit 1
fi

echo "正在构建并启动 LocalOCR Studio（Mac 版，不含 PaddleOCR-VL）..."
docker compose -f docker-compose.mac.yml up -d --build

echo "正在等待服务就绪..."
for _ in $(seq 1 90); do
  if curl -fsS http://127.0.0.1:8502/api/health >/dev/null 2>&1; then
    echo "LocalOCR Studio 已启动：http://127.0.0.1:8502"
    open http://127.0.0.1:8502
    exit 0
  fi
  sleep 2
done

echo "服务未能及时就绪，以下是容器日志："
docker compose -f docker-compose.mac.yml logs --tail=100
exit 1
