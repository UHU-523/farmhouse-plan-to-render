#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -x ".venv/bin/python" ]; then
  echo "[1/3] 正在创建独立 Python 环境 .venv ..."
  python3 -m venv .venv
fi

if ! .venv/bin/python -c "import flask, pymupdf, shapely, pypdf, ezdxf" >/dev/null 2>&1; then
  echo "[2/3] 正在安装依赖（首次运行需要联网）..."
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -r requirements.txt
fi

echo "[3/3] 启动本地服务 ..."
exec .venv/bin/python -X utf8 app.py --open "$@"
