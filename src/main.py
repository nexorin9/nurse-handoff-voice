# -*- coding: utf-8 -*-
"""护理交班语音记录器 - 主入口模块

支持 CLI 和 Web 两种运行模式
支持命令行参数配置

Usage:
    python -m src.main --mode cli
    python -m src.main --mode web --debug
    python -m src.main --mode web --config config.json
    python -m src.main --mode web --host 0.0.0.0 --port 8080
"""

import argparse
import sys
import logging
from pathlib import Path
from typing import Optional

# 添加项目根目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.config import (
    load_config, get_config, reset_config, AppConfig,
    export_config, import_config, load_config_with_env,
    mask_sensitive
)
from src.logger import get_logger, setup_logging


def parse_args() -> argparse.Namespace:
    """解析命令行参数

    Returns:
        argparse.Namespace: 解析后的参数
    """
    parser = argparse.ArgumentParser(
        prog="nurse-handoff-voice",
        description="护理交班语音记录器 - 护士站口述交班记录，语音识别+确认条交互",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python -m src.main --mode cli              # 以 CLI 模式运行
  python -m src.main --mode web              # 以 Web 模式运行
  python -m src.main --mode web --debug      # 以调试模式运行 Web
  python -m src.main --config config.json     # 使用指定配置文件
  python -m src.main --mode web --port 9000  # 指定 Web 端口
  python -m src.main --export-config config.json  # 导出配置到 JSON
  python -m src.main --export-config config.json --encrypt-export  # 导出配置（加密敏感字段）
  python -m src.main --import-config config.json  # 从 JSON 导入配置
  python -m src.main --env prod              # 使用生产环境配置
  python -m src.main --env dev --mode web     # 使用开发环境配置并启动 Web

更多信息请访问项目仓库。
        """
    )

    # 运行模式
    parser.add_argument(
        "--mode", "-m",
        choices=["cli", "web"],
        default="cli",
        help="运行模式：cli 或 web (默认: cli)"
    )

    # 配置文件
    parser.add_argument(
        "--config", "-c",
        type=str,
        default=None,
        help="配置文件路径 (JSON 格式)"
    )

    # 调试模式
    parser.add_argument(
        "--debug", "-d",
        action="store_true",
        help="启用调试模式"
    )

    # Web 服务器配置
    parser.add_argument(
        "--host",
        type=str,
        default=None,
        help="Web 服务器监听地址 (默认: 0.0.0.0)"
    )

    parser.add_argument(
        "--port", "-p",
        type=int,
        default=None,
        help="Web 服务器监听端口 (默认: 8080)"
    )

    # 日志级别
    parser.add_argument(
        "--log-level",
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        default=None,
        help="日志级别 (默认: INFO)"
    )

    # 显示版本
    parser.add_argument(
        "--version", "-v",
        action="store_true",
        help="显示版本信息"
    )

    # 历史记录查询
    parser.add_argument(
        "--list-history",
        action="store_true",
        help="列出历史交班记录"
    )

    parser.add_argument(
        "--history-date",
        type=str,
        default=None,
        help="查询指定日期的记录 (格式: YYYYMMDD 或 YYYY-MM-DD)"
    )

    parser.add_argument(
        "--history-shift",
        type=str,
        choices=["morning", "afternoon", "night"],
        default=None,
        help="按班次过滤 (morning/afternoon/night)"
    )

    parser.add_argument(
        "--history-limit",
        type=int,
        default=20,
        help="返回记录数量限制 (默认: 20)"
    )

    parser.add_argument(
        "--export-history",
        type=str,
        default=None,
        help="导出历史记录到文件 (格式: txt/json/csv/all)"
    )

    # 配置导入
    parser.add_argument(
        "--import-config",
        type=str,
        default=None,
        help="从 JSON 文件导入配置 (会覆盖现有配置)"
    )

    # 配置导出
    parser.add_argument(
        "--export-config",
        type=str,
        default=None,
        help="导出当前配置到 JSON 文件"
    )

    # 导出时加密敏感字段
    parser.add_argument(
        "--encrypt-export",
        action="store_true",
        help="导出配置时加密敏感字段 (需要设置 CONFIG_ENCRYPTION_KEY 环境变量)"
    )

    # 环境配置
    parser.add_argument(
        "--env",
        type=str,
        choices=["dev", "prod"],
        default=None,
        help="加载环境配置 (dev/prod)，默认从 DEV_ENV 环境变量读取"
    )

    # 离线模式
    parser.add_argument(
        "--offline",
        action="store_true",
        help="启用离线模式，使用本地 Whisper 模型，不依赖网络 API"
    )

    return parser.parse_args()


def print_version():
    """打印版本信息"""
    print("""
  ╔══════════════════════════════════════════╗
  ║                                          ║
  ║    🏥 护理交班语音记录器                  ║
  ║    Nurse Handoff Voice Recorder         ║
  ║                                          ║
  ║    版本: 0.1.0                           ║
  ║                                          ║
  ╚══════════════════════════════════════════╝
    """)


def run_cli_mode(config: AppConfig, debug: bool = False, offline_mode: bool = False):
    """运行 CLI 模式

    Args:
        config: 应用配置
        debug: 是否启用调试模式
        offline_mode: 是否启用离线模式
    """
    if debug:
        logging.getLogger().setLevel(logging.DEBUG)

    from src.cli import run_cli

    print("  启动 CLI 模式...")
    if offline_mode:
        print("  📴 离线模式: 启用（使用本地 Whisper 模型）")
    run_cli(offline_mode=offline_mode)


def run_web_mode(
    config: AppConfig,
    debug: bool = False,
    host: Optional[str] = None,
    port: Optional[int] = None,
    offline_mode: bool = False
):
    """运行 Web 模式

    Args:
        config: 应用配置
        debug: 是否启用调试模式
        host: Web 服务器监听地址
        port: Web 服务器监听端口
        offline_mode: 是否启用离线模式
    """
    import uvicorn
    from src.web_server import app

    # 获取最终配置
    final_host = host if host is not None else config.host
    final_port = port if port is not None else config.port
    final_debug = debug or config.debug

    if final_debug:
        logging.getLogger().setLevel(logging.DEBUG)

    print(f"  启动 Web 模式...")
    print(f"  服务器地址: http://{final_host}:{final_port}")
    print(f"  调试模式: {'启用' if final_debug else '禁用'}")
    if offline_mode:
        print(f"  📴 离线模式: 启用（使用本地 Whisper 模型）")
    print()
    print("  按 Ctrl+C 停止服务器")
    print()

    uvicorn.run(
        app,
        host=final_host,
        port=final_port,
        reload=final_debug,
    )


def main():
    """主入口函数"""
    args = parse_args()

    # 显示版本信息
    if args.version:
        print_version()
        sys.exit(0)

    # 设置日志级别
    if args.log_level:
        numeric_level = getattr(logging, args.log_level)
        logging.getLogger().setLevel(numeric_level)

    # 加载配置
    config_path = Path(args.config) if args.config else None
    if config_path and not config_path.exists():
        print(f"  错误: 配置文件不存在: {config_path}")
        sys.exit(1)

    reset_config()  # 重置之前的配置

    # 处理环境配置
    if args.env:
        config = load_config_with_env(args.env)
    else:
        config = load_config(config_path)

    # 处理配置导入
    if args.import_config:
        import_path = Path(args.import_config)
        if not import_path.exists():
            print(f"  错误: 导入配置文件不存在: {import_path}")
            sys.exit(1)
        imported_config, warnings = import_config(import_path)
        if imported_config is None:
            print(f"  错误: 配置导入失败:")
            for err in warnings:
                print(f"    - {err}")
            sys.exit(1)
        config = imported_config
        if warnings:
            for w in warnings:
                print(f"  警告: {w}")

    # 处理配置导出
    if args.export_config:
        export_path = Path(args.export_config)
        try:
            export_config(config, export_path, encrypt=args.encrypt_export)
            print(f"  配置已导出到: {export_path}")
            if args.encrypt_export:
                print("  (敏感字段已加密)")
            print("  提示: 设置 CONFIG_ENCRYPTION_KEY 环境变量以解密导出的配置")
            sys.exit(0)
        except Exception as e:
            print(f"  错误: 配置导出失败: {e}")
            sys.exit(1)

    # 命令行参数覆盖配置
    if args.debug:
        config.debug = True
    if args.host:
        config.host = args.host
    if args.port:
        config.port = args.port
    if args.mode:
        config.mode = args.mode

    # 离线模式处理
    offline_mode = args.offline
    if offline_mode:
        # 自动检测网络状态，如果在线则提示可不用离线模式
        from src.network_detector import detect_network_status
        network_status = detect_network_status()
        logger = get_logger()
        if network_status.get("is_online", True):
            logger.info("离线模式已启用，但网络可用——将使用本地 Whisper 模型")
        else:
            logger.warning("离线模式已启用，网络不可达——使用本地 Whisper 模型")

    # 设置日志
    setup_logging(config)

    # 初始化日志
    logger = get_logger()
    logger.info(f"护理交班语音记录器启动，模式: {args.mode}")

    # 根据模式运行
    try:
        if args.mode == "cli":
            # 检查是否有历史查询命令
            if args.list_history or args.export_history:
                from src.cli import run_history_query
                run_history_query(
                    date_str=args.history_date,
                    shift=args.history_shift,
                    limit=args.history_limit,
                    export_format=args.export_history
                )
            else:
                run_cli_mode(config, args.debug, offline_mode)
        elif args.mode == "web":
            run_web_mode(config, args.debug, args.host, args.port, offline_mode)
        else:
            print(f"  错误: 不支持的运行模式: {args.mode}")
            sys.exit(1)
    except KeyboardInterrupt:
        print("\n\n  👋 服务器已停止")
        sys.exit(0)
    except Exception as e:
        logger.error(f"运行错误: {e}", exc_info=True)
        print(f"\n  错误: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()