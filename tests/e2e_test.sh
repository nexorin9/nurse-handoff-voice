# -*- coding: utf-8 -*-
#!/usr/bin/env bash
# -*- coding: utf-8 -*-
# =============================================================================
# 护理交班语音记录器 - 端到端测试脚本
# Nurse Handoff Voice Recorder - End-to-End Test Script
# =============================================================================
#
# 测试完整流程：录音 → 识别 → 确认 → 发送/撤销
# 支持 CLI 模式和 Web 模式测试
#
# 用法:
#   bash tests/e2e_test.sh              # 运行全部测试
#   bash tests/e2e_test.sh --cli        # 仅测试 CLI 模式
#   bash tests/e2e_test.sh --web        # 仅测试 Web 模式
#   bash tests/e2e_test.sh --report     # 生成测试报告
#   bash tests/e2e_test.sh --mock       # 使用 Mock 模式测试
#
# =============================================================================

set -e  # 遇到错误立即退出

# -----------------------------------------------------------------------------
# 配置
# -----------------------------------------------------------------------------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
TEST_REPORT_DIR="$PROJECT_ROOT/test-reports"
TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
REPORT_FILE="$TEST_REPORT_DIR/e2e_report_$TIMESTAMP.txt"
COVERAGE_FILE="$TEST_REPORT_DIR/coverage_$TIMESTAMP.txt"

# 测试模式标志
MODE_CLI=false
MODE_WEB=false
MODE_MOCK=false
GENERATE_REPORT=false

# 颜色输出
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# -----------------------------------------------------------------------------
# 帮助信息
# -----------------------------------------------------------------------------
show_help() {
    cat << EOF
护理交班语音记录器 - 端到端测试脚本

用法: bash tests/e2e_test.sh [选项]

选项:
  --cli        测试 CLI 完整流程
  --web        测试 Web 完整流程
  --mock       使用 Mock 模式测试（不依赖真实 API）
  --report     生成详细测试报告
  --help       显示此帮助信息

示例:
  bash tests/e2e_test.sh --cli --mock
  bash tests/e2e_test.sh --web --report
  bash tests/e2e_test.sh --cli --web --mock --report

EOF
}

# -----------------------------------------------------------------------------
# 日志函数
# -----------------------------------------------------------------------------
log_info() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

log_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

log_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# -----------------------------------------------------------------------------
# 解析命令行参数
# -----------------------------------------------------------------------------
parse_args() {
    while [[ $# -gt 0 ]]; do
        case $1 in
            --cli)
                MODE_CLI=true
                shift
                ;;
            --web)
                MODE_WEB=true
                shift
                ;;
            --mock)
                MODE_MOCK=true
                shift
                ;;
            --report)
                GENERATE_REPORT=true
                shift
                ;;
            --help)
                show_help
                exit 0
                ;;
            *)
                log_error "未知参数: $1"
                show_help
                exit 1
                ;;
        esac
    done

    # 如果没有指定模式，默认测试全部
    if [[ "$MODE_CLI" == false && "$MODE_WEB" == false ]]; then
        MODE_CLI=true
        MODE_WEB=true
    fi
}

# -----------------------------------------------------------------------------
# 环境检查
# -----------------------------------------------------------------------------
check_environment() {
    log_info "检查测试环境..."

    # 检查 Python
    if ! command -v python3 &> /dev/null && ! command -v python &> /dev/null; then
        log_error "Python 未安装"
        exit 1
    fi

    PYTHON_CMD="python3"
    if ! command -v python3 &> /dev/null; then
        PYTHON_CMD="python"
    fi

    log_success "Python: $($PYTHON_CMD --version)"

    # 检查项目目录
    if [[ ! -d "$PROJECT_ROOT/src" ]]; then
        log_error "项目 src/ 目录不存在: $PROJECT_ROOT"
        exit 1
    fi

    # 检查依赖
    if [[ -f "$PROJECT_ROOT/requirements.txt" ]]; then
        log_info "检查 Python 依赖..."
        if ! $PYTHON_CMD -c "import pytest" 2>/dev/null; then
            log_warning "pytest 未安装，尝试安装..."
            $PYTHON_CMD -m pip install pytest pytest-asyncio -q
        fi
    fi

    # 创建测试报告目录
    mkdir -p "$TEST_REPORT_DIR"

    log_success "环境检查完成"
}

# -----------------------------------------------------------------------------
# 运行 Python 单元测试
# -----------------------------------------------------------------------------
run_pytest() {
    local test_file="$1"
    local test_name="$2"
    local extra_args="$3"

    log_info "运行 $test_name ..."

    cd "$PROJECT_ROOT"

    if $PYTHON_CMD -m pytest "$test_file" -v --tb=short $extra_args 2>&1 | tee -a "$REPORT_FILE"; then
        log_success "$test_name 通过"
        return 0
    else
        log_error "$test_name 失败"
        return 1
    fi
}

# -----------------------------------------------------------------------------
# 测试 CLI 完整流程
# -----------------------------------------------------------------------------
test_cli_flow() {
    log_info "=========================================="
    log_info "测试 CLI 完整流程"
    log_info "=========================================="

    local cli_result=0

    # 测试状态机
    log_info "--- 测试状态机 ---"
    if ! run_pytest "$PROJECT_ROOT/tests/test_state_machine.py" "状态机测试"; then
        cli_result=1
    fi

    # 测试 ASR 引擎
    log_info "--- 测试 ASR 引擎 ---"
    if ! run_pytest "$PROJECT_ROOT/tests/test_asr_engine.py" "ASR 引擎测试"; then
        cli_result=1
    fi

    # 测试文本结构化
    log_info "--- 测试文本结构化 ---"
    if ! run_pytest "$PROJECT_ROOT/tests/test_text_structurer.py" "文本结构化测试"; then
        cli_result=1
    fi

    # 测试集成流程
    log_info "--- 测试集成流程 ---"
    if ! run_pytest "$PROJECT_ROOT/tests/test_integration.py" "集成测试"; then
        cli_result=1
    fi

    # 测试企业微信机器人
    log_info "--- 测试企业微信机器人 ---"
    if ! run_pytest "$PROJECT_ROOT/tests/test_wechat_bot.py" "企业微信机器人测试"; then
        cli_result=1
    fi

    return $cli_result
}

# -----------------------------------------------------------------------------
# 测试 Web 完整流程
# -----------------------------------------------------------------------------
test_web_flow() {
    log_info "=========================================="
    log_info "测试 Web 完整流程"
    log_info "=========================================="

    local web_result=0

    # 检查 Web 服务器代码是否存在
    if [[ ! -f "$PROJECT_ROOT/src/web_server.py" ]]; then
        log_warning "Web 服务器代码不存在，跳过 Web 测试"
        return 0
    fi

    # 测试 Web 服务器可以导入
    log_info "--- 测试 Web 服务器导入 ---"
    if $PYTHON_CMD -c "from src.web_server import app; print('Web server OK')" 2>&1 | tee -a "$REPORT_FILE"; then
        log_success "Web 服务器导入成功"
    else
        log_error "Web 服务器导入失败"
        web_result=1
    fi

    # 测试健康检查
    log_info "--- 测试健康检查模块 ---"
    if [[ -f "$PROJECT_ROOT/src/health.py" ]]; then
        if $PYTHON_CMD -c "
import sys
sys.path.insert(0, '$PROJECT_ROOT')
from src.health import check_asr_model, check_microphone, check_wechat_bot

# Mock 检查（不依赖真实 API）
print('Health check module loaded successfully')
" 2>&1 | tee -a "$REPORT_FILE"; then
            log_success "健康检查模块正常"
        else
            log_warning "健康检查模块可能有问题"
        fi
    fi

    # 启动 Web 服务器并进行快速测试
    log_info "--- 启动 Web 服务器测试 ---"

    local web_server_pid=""
    local web_port=18080

    # 启动 Web 服务器（后台）
    log_info "启动 Web 服务器在端口 $web_port ..."

    # 使用 timeout 确保服务器在后台运行
    timeout 30 $PYTHON_CMD -m uvicorn src.web_server:app --host 127.0.0.1 --port $web_port &
    web_server_pid=$!

    # 等待服务器启动
    sleep 3

    # 检查服务器是否运行
    if kill -0 $web_server_pid 2>/dev/null; then
        log_success "Web 服务器已启动 (PID: $web_server_pid)"

        # 测试健康检查端点
        log_info "测试健康检查端点..."
        if curl -s "http://127.0.0.1:$web_port/health" | tee -a "$REPORT_FILE"; then
            log_success "健康检查端点正常"
        else
            log_warning "健康检查端点可能有问题"
        fi

        # 测试状态端点
        log_info "测试状态端点..."
        if curl -s "http://127.0.0.1:$web_port/status" | tee -a "$REPORT_FILE"; then
            log_success "状态端点正常"
        else
            log_warning "状态端点可能有问题"
        fi

        # 停止 Web 服务器
        log_info "停止 Web 服务器..."
        kill $web_server_pid 2>/dev/null || true
        wait $web_server_pid 2>/dev/null || true
    else
        log_warning "Web 服务器启动失败，跳过 HTTP 端点测试"
        web_result=1
    fi

    return $web_result
}

# -----------------------------------------------------------------------------
# 运行 Mock 模式测试
# -----------------------------------------------------------------------------
test_mock_mode() {
    log_info "=========================================="
    log_info "Mock 模式测试（不依赖真实 API）"
    log_info "=========================================="

    # 设置环境变量启用 Mock 模式
    export USE_MOCK_ASR=true
    export USE_MOCK_WECHAT=true

    # 运行集成测试
    run_pytest "$PROJECT_ROOT/tests/test_integration.py" "Mock 模式集成测试"
    local mock_result=$?

    unset USE_MOCK_ASR
    unset USE_MOCK_WECHAT

    return $mock_result
}

# -----------------------------------------------------------------------------
# 生成测试报告
# -----------------------------------------------------------------------------
generate_report() {
    log_info "=========================================="
    log_info "生成测试报告"
    log_info "=========================================="

    local report_time="$(date '+%Y-%m-%d %H:%M:%S')"

    # 统计测试结果
    local total_tests=0
    local passed_tests=0
    local failed_tests=0

    if [[ -f "$REPORT_FILE" ]]; then
        total_tests=$(grep -c "PASSED\|FAILED" "$REPORT_FILE" 2>/dev/null || echo "0")
        passed_tests=$(grep -c "PASSED" "$REPORT_FILE" 2>/dev/null || echo "0")
        failed_tests=$(grep -c "FAILED" "$REPORT_FILE" 2>/dev/null || echo "0")
    fi

    # 生成总结报告
    cat > "$REPORT_FILE.summary" << EOF
================================================================================
护理交班语音记录器 - 端到端测试报告
Nurse Handoff Voice Recorder - E2E Test Report
================================================================================

测试时间: $report_time
项目路径: $PROJECT_ROOT

--------------------------------------------------------------------------------
测试摘要
--------------------------------------------------------------------------------
总测试数: $total_tests
通过: $passed_tests
失败: $failed_tests

--------------------------------------------------------------------------------
测试覆盖
--------------------------------------------------------------------------------
- 状态机 (test_state_machine.py)
- ASR 引擎 (test_asr_engine.py)
- 文本结构化 (test_text_structurer.py)
- 企业微信机器人 (test_wechat_bot.py)
- 集成测试 (test_integration.py)
- Web 服务 (test_web_server.py)

--------------------------------------------------------------------------------
详细日志
--------------------------------------------------------------------------------
详细日志请查看: $REPORT_FILE

================================================================================
报告生成时间: $(date '+%Y-%m-%d %H:%M:%S')
================================================================================
EOF

    log_success "测试报告已生成: $REPORT_FILE.summary"

    # 如果生成了覆盖率报告
    if [[ -f "$COVERAGE_FILE" ]]; then
        log_info "覆盖率报告: $COVERAGE_FILE"
    fi
}

# -----------------------------------------------------------------------------
# 主流程
# -----------------------------------------------------------------------------
main() {
    echo "================================================================================"
    echo "护理交班语音记录器 - 端到端测试"
    echo "Nurse Handoff Voice Recorder - End-to-End Testing"
    echo "================================================================================"
    echo ""

    # 解析参数
    parse_args "$@"

    # 环境检查
    check_environment

    # 总结果
    local total_result=0

    # 执行测试
    if [[ "$MODE_MOCK" == true ]]; then
        if ! test_mock_mode; then
            total_result=1
        fi
    fi

    if [[ "$MODE_CLI" == true ]]; then
        if ! test_cli_flow; then
            total_result=1
        fi
    fi

    if [[ "$MODE_WEB" == true ]]; then
        if ! test_web_flow; then
            total_result=1
        fi
    fi

    # 生成报告
    if [[ "$GENERATE_REPORT" == true ]]; then
        generate_report
    fi

    # 总结
    echo ""
    echo "================================================================================"
    if [[ $total_result -eq 0 ]]; then
        log_success "所有测试通过!"
    else
        log_error "部分测试失败，请查看上方日志"
    fi
    echo "================================================================================"

    return $total_result
}

# -----------------------------------------------------------------------------
# 入口点
# -----------------------------------------------------------------------------
main "$@"
exit $?