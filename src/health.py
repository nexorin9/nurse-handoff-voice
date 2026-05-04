# -*- coding: utf-8 -*-
"""健康检查模块

提供系统各组件的健康状态检查：
- ASR 引擎状态
- 麦克风可用性
- 企业微信机器人连接
- 存储状态
"""

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional

from src.config import get_config
from src.asr_engine import create_asr_engine, ASREngine
from src.wechat_bot import WeChatBot, SendStatus
from src.logger import get_logger

logger = get_logger()


class HealthStatus(Enum):
    """健康状态枚举"""
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"


@dataclass
class ComponentHealth:
    """单个组件的健康状态"""
    name: str
    status: str  # "ok" / "warning" / "error" / "unavailable"
    message: str = ""
    detail: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        result = {
            "name": self.name,
            "status": self.status,
            "message": self.message,
        }
        if self.detail is not None:
            result["detail"] = self.detail
        return result


@dataclass
class HealthReport:
    """整体健康报告"""
    status: HealthStatus
    timestamp: float = field(default_factory=time.time)
    components: List[ComponentHealth] = field(default_factory=list)
    version: str = "0.1.0"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": self.status.value,
            "timestamp": self.timestamp,
            "version": self.version,
            "components": [c.to_dict() for c in self.components],
        }


class HealthChecker:
    """健康检查器

    检查系统中各个组件的状态
    """

    def __init__(self):
        self._asr_engine: Optional[ASREngine] = None

    def _get_asr_engine(self) -> ASREngine:
        """延迟获取 ASR 引擎实例"""
        if self._asr_engine is None:
            config = get_config()
            self._asr_engine = create_asr_engine(engine_type=config.asr.engine)
        return self._asr_engine

    def check_asr_engine(self) -> ComponentHealth:
        """检查 ASR 引擎状态"""
        try:
            engine = self._get_asr_engine()
            available = engine.is_available()
            engine_name = engine.get_engine_name()

            if available:
                return ComponentHealth(
                    name="asr_engine",
                    status="ok",
                    message=f"ASR 引擎可用: {engine_name}",
                    detail={"engine": engine_name},
                )
            else:
                return ComponentHealth(
                    name="asr_engine",
                    status="error",
                    message="ASR 引擎不可用",
                    detail={"engine": engine_name},
                )
        except Exception as e:
            logger.error(f"ASR 引擎检查失败: {e}")
            return ComponentHealth(
                name="asr_engine",
                status="error",
                message=f"ASR 引擎检查失败: {str(e)}",
            )

    def check_microphone(self) -> ComponentHealth:
        """检查麦克风可用性"""
        try:
            from src.audio_input import get_available_audio_devices
            devices = get_available_audio_devices()

            if not devices:
                # pyaudio 未安装或无设备
                return ComponentHealth(
                    name="microphone",
                    status="warning",
                    message="未检测到麦克风设备（可能使用 Mock 录制）",
                    detail={"device_count": 0},
                )

            # 过滤输入设备
            input_devices = [d for d in devices if d.get("channels", 0) > 0]

            if not input_devices:
                return ComponentHealth(
                    name="microphone",
                    status="warning",
                    message="无可用音频输入设备",
                    detail={"device_count": len(devices)},
                )

            return ComponentHealth(
                name="microphone",
                status="ok",
                message=f"检测到 {len(input_devices)} 个可用麦克风设备",
                detail={
                    "device_count": len(input_devices),
                    "devices": [
                        {"index": d["index"], "name": d["name"]}
                        for d in input_devices[:3]  # 最多显示3个
                    ],
                },
            )
        except Exception as e:
            logger.error(f"麦克风检查失败: {e}")
            return ComponentHealth(
                name="microphone",
                status="error",
                message=f"麦克风检查失败: {str(e)}",
            )

    def check_wechat_bot(self) -> ComponentHealth:
        """检查企业微信机器人连接状态"""
        try:
            config = get_config()

            if not config.wechat.webhook_url:
                return ComponentHealth(
                    name="wechat_bot",
                    status="warning",
                    message="企业微信 Webhook URL 未配置",
                )

            bot = WeChatBot()
            result = bot.test_connection()

            if result.status == SendStatus.SUCCESS:
                return ComponentHealth(
                    name="wechat_bot",
                    status="ok",
                    message="企业微信机器人连接正常",
                    detail={
                        "response_time_ms": result.elapsed_ms,
                    },
                )
            elif result.status == SendStatus.TIMEOUT:
                return ComponentHealth(
                    name="wechat_bot",
                    status="warning",
                    message="企业微信机器人请求超时",
                    detail={
                        "error": result.error_msg,
                        "response_time_ms": result.elapsed_ms,
                    },
                )
            else:
                return ComponentHealth(
                    name="wechat_bot",
                    status="error",
                    message=f"企业微信机器人连接失败: {result.error_msg}",
                    detail={
                        "error": result.error_msg,
                        "response_time_ms": result.elapsed_ms,
                    },
                )
        except Exception as e:
            logger.error(f"企业微信机器人检查失败: {e}")
            return ComponentHealth(
                name="wechat_bot",
                status="error",
                message=f"企业微信机器人检查失败: {str(e)}",
            )

    def check_storage(self) -> ComponentHealth:
        """检查存储状态"""
        try:
            config = get_config()
            data_dir = config.storage.data_dir
            log_dir = config.storage.log_dir

            issues: List[str] = []

            # 检查数据目录
            if not data_dir.exists():
                try:
                    data_dir.mkdir(parents=True, exist_ok=True)
                except Exception as e:
                    issues.append(f"数据目录创建失败: {e}")

            # 检查日志目录
            if not log_dir.exists():
                try:
                    log_dir.mkdir(parents=True, exist_ok=True)
                except Exception as e:
                    issues.append(f"日志目录创建失败: {e}")

            # 检查目录可写性
            if data_dir.exists():
                try:
                    test_file = data_dir / ".health_check_test"
                    test_file.write_text("")
                    test_file.unlink()
                except Exception:
                    issues.append("数据目录不可写")

            if issues:
                return ComponentHealth(
                    name="storage",
                    status="error",
                    message="存储存在问题: " + "; ".join(issues),
                    detail={
                        "data_dir": str(data_dir),
                        "log_dir": str(log_dir),
                        "issues": issues,
                    },
                )

            return ComponentHealth(
                name="storage",
                status="ok",
                message="存储正常",
                detail={
                    "data_dir": str(data_dir),
                    "log_dir": str(log_dir),
                },
            )
        except Exception as e:
            logger.error(f"存储检查失败: {e}")
            return ComponentHealth(
                name="storage",
                status="error",
                message=f"存储检查失败: {str(e)}",
            )

    def check_all(self) -> HealthReport:
        """执行所有健康检查并返回报告"""
        components: List[ComponentHealth] = []

        # 执行各项检查
        components.append(self.check_asr_engine())
        components.append(self.check_microphone())
        components.append(self.check_wechat_bot())
        components.append(self.check_storage())

        # 判断整体状态
        statuses = [c.status for c in components]
        if "error" in statuses:
            overall = HealthStatus.UNHEALTHY
        elif "warning" in statuses:
            overall = HealthStatus.DEGRADED
        else:
            overall = HealthStatus.HEALTHY

        return HealthReport(
            status=overall,
            components=components,
        )


# 全局健康检查器实例
_health_checker: Optional[HealthChecker] = None


def get_health_checker() -> HealthChecker:
    """获取全局健康检查器实例"""
    global _health_checker
    if _health_checker is None:
        _health_checker = HealthChecker()
    return _health_checker


def run_health_check() -> HealthReport:
    """快捷函数：运行完整健康检查并返回报告"""
    checker = get_health_checker()
    return checker.check_all()
