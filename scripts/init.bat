@echo off
REM 护理交班语音记录器 - 项目初始化脚本
REM 用法: init.bat

echo ========================================
echo 护理交班语音记录器 - 项目初始化
echo ========================================
echo.

REM 获取脚本所在目录
set SCRIPT_DIR=%~dp0
cd /d "%SCRIPT_DIR%\.."

REM 检查 Python 是否安装
echo [1/5] 检查 Python 环境...
python --version >nul 2>&1
if errorlevel 1 (
    echo [错误] Python 未安装或未添加到 PATH
    echo 请从 https://www.python.org/downloads/ 安装 Python
    pause
    exit /b 1
)
echo [OK] Python 已就绪

REM 创建虚拟环境
echo.
echo [2/5] 创建 Python 虚拟环境...
if exist venv (
    echo [跳过] 虚拟环境已存在
) else (
    python -m venv venv
    if errorlevel 1 (
        echo [错误] 创建虚拟环境失败
        pause
        exit /b 1
    )
    echo [OK] 虚拟环境已创建
)

REM 激活虚拟环境
echo.
echo [3/5] 安装依赖包...
call venv\Scripts\activate.bat
if errorlevel 1 (
    echo [错误] 激活虚拟环境失败
    pause
    exit /b 1
)
echo [OK] 虚拟环境已激活

REM 升级 pip
python -m pip --quiet --upgrade pip

REM 安装依赖
pip install --quiet -r requirements.txt
if errorlevel 1 (
    echo [错误] 安装依赖失败
    pause
    exit /b 1
)
echo [OK] 依赖包已安装

REM 复制 .env.example 为 .env
echo.
echo [4/5] 生成配置文件...
if exist .env (
    echo [跳过] .env 已存在
) else (
    copy .env.example .env >nul
    if errorlevel 1 (
        echo [错误] 复制配置文件失败
        pause
        exit /b 1
    )
    echo [OK] 配置文件已生成 (.env)
    echo      请编辑 .env 填入您的配置
)

REM 确保必要目录存在
echo.
echo [5/5] 检查目录结构...
if not exist data mkdir data
if not exist logs mkdir logs
if not exist src mkdir src
if not exist templates mkdir templates
echo [OK] 目录结构已就绪

echo.
echo ========================================
echo 初始化完成!
echo ========================================
echo.
echo 下一步:
echo   1. 编辑 .env 填入您的配置（企业微信 webhook 等）
echo   2. 运行以下命令启动:
echo.
echo      CLI 模式: venv\Scripts\activate.bat ^&^& python -m src.cli
echo      Web 模式: venv\Scripts\activate.bat ^&^& python -m src.web_server
echo.
echo   或直接运行: init.bat && python src/main.py --mode cli
echo.
pause
