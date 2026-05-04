# -*- coding: utf-8 -*-
"""统一日志模块

实现日志配置和轮转，记录语音识别结果、状态转换、发送记录等到 logs/handoff.log
"""

import logging
import logging.handlers
import sys
from pathlib import Path
from datetime import datetime
from typing import Optional
from enum import Enum


class LogLevel(Enum):
    """日志级别"""
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class LogCategory(Enum):
    """日志分类"""
    STATE_MACHINE = "STATE_MACHINE"        # 状态转换日志
    ASR_RESULT = "ASR_RESULT"              # 语音识别结果
    SEND_RECORD = "SEND_RECORD"            # 发送记录
    USER_ACTION = "USER_ACTION"            # 用户操作
    SYSTEM = "SYSTEM"                      # 系统日志
    OFFLINE_MODE = "OFFLINE_MODE"          # 离线模式日志


class HandoffLogger:
    """护理交班日志器"""

    _instance: Optional['HandoffLogger'] = None

    def __init__(
        self,
        log_dir: Optional[Path] = None,
        max_bytes: int = 10 * 1024 * 1024,  # 10MB
        backup_count: int = 5
    ):
        if log_dir is None:
            log_dir = Path(__file__).parent.parent / "logs"
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)

        self.max_bytes = max_bytes
        self.backup_count = backup_count

        # 主日志文件
        self.main_log_file = self.log_dir / "handoff.log"

        # 各类别日志文件
        self.category_files = {
            LogCategory.STATE_MACHINE: self.log_dir / "state_machine.log",
            LogCategory.ASR_RESULT: self.log_dir / "asr_results.log",
            LogCategory.SEND_RECORD: self.log_dir / "send_records.log",
            LogCategory.USER_ACTION: self.log_dir / "user_actions.log",
            LogCategory.SYSTEM: self.log_dir / "system.log",
            LogCategory.OFFLINE_MODE: self.log_dir / "offline_mode.log",
        }

        # 初始化日志器
        self._init_loggers()

    def _init_loggers(self):
        """初始化所有日志器"""
        # 主日志器
        self.main_logger = logging.getLogger("handoff.main")
        self.main_logger.setLevel(logging.DEBUG)
        self.main_logger.handlers.clear()

        # 文件处理器（轮转）
        main_handler = logging.handlers.RotatingFileHandler(
            self.main_log_file,
            maxBytes=self.max_bytes,
            backupCount=self.backup_count,
            encoding='utf-8'
        )
        main_handler.setLevel(logging.DEBUG)
        main_formatter = logging.Formatter(
            '%(asctime)s [%(levelname)s] %(name)s: %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        main_handler.setFormatter(main_formatter)
        self.main_logger.addHandler(main_handler)

        # 控制台处理器
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.INFO)
        console_formatter = logging.Formatter(
            '%(asctime)s [%(levelname)s] %(message)s',
            datefmt='%H:%M:%S'
        )
        console_handler.setFormatter(console_formatter)
        self.main_logger.addHandler(console_handler)

        # 分类日志器
        for category, log_file in self.category_files.items():
            logger = logging.getLogger(f"handoff.{category.value}")
            logger.setLevel(logging.DEBUG)
            logger.handlers.clear()

            handler = logging.handlers.RotatingFileHandler(
                log_file,
                maxBytes=self.max_bytes,
                backupCount=self.backup_count,
                encoding='utf-8'
            )
            handler.setLevel(logging.DEBUG)
            formatter = logging.Formatter(
                '%(asctime)s [%(levelname)s] %(message)s',
                datefmt='%Y-%m-%d %H:%M:%S'
            )
            handler.setFormatter(formatter)
            logger.addHandler(handler)

    @classmethod
    def get_instance(cls, **kwargs) -> 'HandoffLogger':
        """获取单例实例"""
        if cls._instance is None:
            cls._instance = cls(**kwargs)
        return cls._instance

    def _get_category_logger(self, category: LogCategory) -> logging.Logger:
        """获取分类日志器"""
        return logging.getLogger(f"handoff.{category.value}")

    def log_state_transition(
        self,
        from_state: str,
        to_state: str,
        reason: str = "",
        **extra
    ):
        """记录状态转换

        Args:
            from_state: 原状态
            to_state: 目标状态
            reason: 转换原因
            **extra: 额外数据
        """
        logger = self._get_category_logger(LogCategory.STATE_MACHINE)
        msg = f"状态转换: {from_state} → {to_state}"
        if reason:
            msg += f" | 原因: {reason}"
        if extra:
            extra_str = " | ".join(f"{k}={v}" for k, v in extra.items())
            msg += f" | {extra_str}"
        logger.info(msg)
        self.main_logger.info(f"[状态机] {msg}")

    def log_asr_result(
        self,
        text: str,
        confidence: float = 0.0,
        duration: float = 0.0,
        audio_file: Optional[str] = None,
        offline_mode: bool = False,
        engine_name: str = "",
        **extra
    ):
        """记录语音识别结果

        Args:
            text: 识别文本
            confidence: 置信度
            duration: 识别时长
            audio_file: 音频文件路径
            offline_mode: 是否在离线模式下运行
            engine_name: ASR 引擎名称
            **extra: 额外数据
        """
        logger = self._get_category_logger(LogCategory.ASR_RESULT)
        text_preview = text[:50] + "..." if len(text) > 50 else text
        msg = f"ASR结果: {text_preview} | 置信度: {confidence:.2f} | 耗时: {duration:.2f}s"
        if audio_file:
            msg += f" | 音频: {audio_file}"
        if offline_mode:
            msg += " | [离线模式]"
        if engine_name:
            msg += f" | 引擎: {engine_name}"
        if extra:
            extra_str = " | ".join(f"{k}={v}" for k, v in extra.items())
            msg += f" | {extra_str}"
        logger.info(msg)
        self.main_logger.info(f"[ASR] {msg}")

    def log_send_record(
        self,
        status: str,  # success / failed / cancelled
        content: str = "",
        recipient: str = "",
        error: str = "",
        **extra
    ):
        """记录发送记录

        Args:
            status: 发送状态
            content: 发送内容摘要
            recipient: 接收者
            error: 错误信息
            **extra: 额外数据
        """
        logger = self._get_category_logger(LogCategory.SEND_RECORD)
        msg = f"发送: {status}"
        if recipient:
            msg += f" | 接收: {recipient}"
        if content:
            content_preview = content[:30] + "..." if len(content) > 30 else content
            msg += f" | 内容: {content_preview}"
        if error:
            msg += f" | 错误: {error}"
        if extra:
            extra_str = " | ".join(f"{k}={v}" for k, v in extra.items())
            msg += f" | {extra_str}"
        logger.info(msg)
        self.main_logger.info(f"[发送] {msg}")

    def log_user_action(
        self,
        action: str,
        detail: str = "",
        **extra
    ):
        """记录用户操作

        Args:
            action: 操作类型
            detail: 操作详情
            **extra: 额外数据
        """
        logger = self._get_category_logger(LogCategory.USER_ACTION)
        msg = f"用户操作: {action}"
        if detail:
            msg += f" | 详情: {detail}"
        if extra:
            extra_str = " | ".join(f"{k}={v}" for k, v in extra.items())
            msg += f" | {extra_str}"
        logger.info(msg)
        self.main_logger.debug(f"[用户] {msg}")

    def log_system(
        self,
        level: LogLevel,
        message: str,
        **extra
    ):
        """记录系统日志

        Args:
            level: 日志级别
            message: 日志消息
            **extra: 额外数据
        """
        logger = self._get_category_logger(LogCategory.SYSTEM)
        if extra:
            extra_str = " | ".join(f"{k}={v}" for k, v in extra.items())
            message = f"{message} | {extra_str}"
        logger.log(getattr(logging, level.value), message)
        self.main_logger.log(getattr(logging, level.value), f"[系统] {message}")

    def debug(self, message: str, **extra):
        """调试日志"""
        self.log_system(LogLevel.DEBUG, message, **extra)

    def info(self, message: str, **extra):
        """信息日志"""
        self.log_system(LogLevel.INFO, message, **extra)

    def warning(self, message: str, **extra):
        """警告日志"""
        self.log_system(LogLevel.WARNING, message, **extra)

    def error(self, message: str, **extra):
        """错误日志"""
        self.log_system(LogLevel.ERROR, message, **extra)

    def critical(self, message: str, **extra):
        """严重错误日志"""
        self.log_system(LogLevel.CRITICAL, message, **extra)

    def log_offline_mode(
        self,
        enabled: bool,
        reason: str = "",
        model_name: str = "",
        **extra
    ):
        """记录离线模式事件

        Args:
            enabled: 是否启用离线模式
            reason: 启用/禁用原因
            model_name: 使用的模型名称
            **extra: 额外数据
        """
        logger = self._get_category_logger(LogCategory.OFFLINE_MODE)
        if enabled:
            msg = "离线模式已启用"
        else:
            msg = "离线模式已禁用"
        if reason:
            msg += f" | 原因: {reason}"
        if model_name:
            msg += f" | 模型: {model_name}"
        if extra:
            extra_str = " | ".join(f"{k}={v}" for k, v in extra.items())
            msg += f" | {extra_str}"
        logger.info(msg)
        self.main_logger.info(f"[离线模式] {msg}")

    def get_log_file_path(self, category: Optional[LogCategory] = None) -> Path:
        """获取日志文件路径"""
        if category:
            return self.category_files.get(category, self.main_log_file)
        return self.main_log_file

    def read_recent_logs(self, lines: int = 100, category: Optional[LogCategory] = None) -> list:
        """读取最近日志

        Args:
            lines: 行数
            category: 日志分类

        Returns:
            日志行列表
        """
        log_file = self.get_log_file_path(category)
        if not log_file.exists():
            return []

        try:
            with open(log_file, 'r', encoding='utf-8') as f:
                all_lines = f.readlines()
                return all_lines[-lines:]
        except Exception:
            return []

    def clean_old_logs(self, days: int = 30):
        """清理旧日志

        Args:
            days: 保留天数
        """
        from datetime import timedelta
        cutoff = datetime.now() - timedelta(days=days)

        for log_file in list(self.category_files.values()) + [self.main_log_file]:
            if not log_file.exists():
                continue

            try:
                mtime = datetime.fromtimestamp(log_file.stat().st_mtime)
                if mtime < cutoff:
                    log_file.unlink()
                    self.main_logger.info(f"已删除过期日志: {log_file}")
            except Exception as e:
                self.main_logger.error(f"删除日志失败 {log_file}: {e}")


# 全局日志器实例
def get_logger() -> HandoffLogger:
    """获取全局日志器"""
    return HandoffLogger.get_instance()


def setup_logging(config) -> HandoffLogger:
    """初始化日志系统

    Args:
        config: 应用配置对象

    Returns:
        HandoffLogger 实例
    """
    log_dir = getattr(config.storage, 'log_dir', None)
    if log_dir:
        # 初始化日志器单例
        HandoffLogger.get_instance(log_dir=log_dir)
    else:
        HandoffLogger.get_instance()
    return HandoffLogger.get_instance()


# 便捷函数
def log_state(from_state: str, to_state: str, reason: str = ""):
    """记录状态转换"""
    get_logger().log_state_transition(from_state, to_state, reason)


def log_asr(text: str, confidence: float = 0.0, duration: float = 0.0, offline_mode: bool = False, engine_name: str = ""):
    """记录ASR结果

    Args:
        text: 识别文本
        confidence: 置信度
        duration: 识别时长
        offline_mode: 是否在离线模式下运行
        engine_name: ASR 引擎名称
    """
    get_logger().log_asr_result(text, confidence, duration, offline_mode=offline_mode, engine_name=engine_name)


def log_send(status: str, content: str = "", error: str = ""):
    """记录发送"""
    get_logger().log_send_record(status, content, error=error)


def log_action(action: str, detail: str = ""):
    """记录用户操作"""
    get_logger().log_user_action(action, detail)