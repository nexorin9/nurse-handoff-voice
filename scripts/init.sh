#!/bin/bash
# 护理交班语音记录器 - 项目初始化脚本
# 用法: ./init.sh

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

cd "$PROJECT_DIR"

echo "========================================"
echo "护理交班语音记录器 - 项目初始化"
echo "========================================"
echo ""

# 检查 Python
echo "[1/5] 检查 Python 环境..."
if ! command -v python3 &> /dev/null; then
    echo "[错误] Python3 未安装"
    exit 1
fi
echo "[OK] Python 已就绪: $(python3 --version)"

# 创建虚拟环境
echo ""
echo "[2/5] 创建 Python 虚拟环境..."
if [ -d "venv" ]; then
    echo "[跳过] 虚拟环境已存在"
else
    python3 -m venv venv
    echo "[OK] 虚拟环境已创建"
fi

# 安装依赖
echo ""
echo "[3/5] 安装依赖包..."
source venv/bin/activate
pip install --quiet --upgrade pip
pip install --quiet -r requirements.txt
echo "[OK] 依赖包已安装"

# 复制 .env.example 为 .env
echo ""
echo "[4/5] 生成配置文件..."
if [ -f ".env" ]; then
    echo "[跳过] .env 已存在"
else
    cp .env.example .env
    echo "[OK] 配置文件已生成 (.env)"
    echo "     请编辑 .env 填入您的配置"
fi

# 确保必要目录存在
echo ""
echo "[5/5] 检查目录结构..."
mkdir -p data logs src templates
echo "[OK] 目录结构已就绪"

echo ""
echo "========================================"
echo "初始化完成!"
echo "========================================"
echo ""
echo "下一步:"
echo "  1. 编辑 .env 填入您的配置（企业微信 webhook 等）"
echo "  2. 运行以下命令启动:"
echo ""
echo "     CLI 模式: source venv/bin/activate && python -m src.cli"
echo "     Web 模式: source venv/bin/activate && python -m src.web_server"
echo ""
