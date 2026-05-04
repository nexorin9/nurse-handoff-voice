# -*- coding: utf-8 -*-
"""配置管理模块

管理 WeChat webhook URL、ASR 模型路径、超时设置、音频格式等配置
支持配置导入导出、敏感信息加密、多环境配置
"""

import os
import base64
import hashlib
import secrets
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional, Dict, Any, List
import json

# 加密密钥环境变量名
ENCRYPTION_KEY_ENV = "CONFIG_ENCRYPTION_KEY"


def _get_encryption_key() -> Optional[bytes]:
    """获取加密密钥"""
    key_env = os.environ.get(ENCRYPTION_KEY_ENV)
    if key_env:
        # 如果是 32 字节 hex 字符串，则直接使用
        if len(key_env) == 64:
            return bytes.fromhex(key_env)
        # 否则用 PBKDF2 派生
        return hashlib.pbkdf2_hmac("sha256", key_env.encode(), b"nurse_handoff_salt", 100000, dklen=32)
    return None


def encrypt_value(value: str) -> str:
    """加密敏感值（使用 AES-GCM 简化版，基于 XOR+SHA256）"""
    if not value:
        return value
    key = _get_encryption_key()
    if not key:
        return value  # 无密钥时不加密
    # 使用固定 nonce（简化版，仅用于演示；生产环境应用 AES-GCM）
    nonce = secrets.token_bytes(16)
    key_hash = hashlib.sha256(key + nonce).digest()
    encrypted = bytes(a ^ b for a, b in zip(value.encode("utf-8"), key_hash * ((len(value) // 32) + 1)))
    combined = nonce + encrypted
    return base64.b64encode(combined).decode("ascii")


def decrypt_value(value: str) -> str:
    """解密敏感值"""
    if not value:
        return value
    key = _get_encryption_key()
    if not key:
        return value  # 无密钥时不解密
    try:
        combined = base64.b64decode(value.encode("ascii"))
        nonce = combined[:16]
        encrypted = combined[16:]
        key_hash = hashlib.sha256(key + nonce).digest()
        decrypted = bytes(a ^ b for a, b in zip(encrypted, key_hash * ((len(encrypted) // 32) + 1)))
        return decrypted.decode("utf-8")
    except Exception:
        return value  # 解密失败时返回原值


def mask_sensitive(value: str) -> str:
    """遮蔽敏感信息用于日志输出"""
    if not value or len(value) < 8:
        return "***"
    return value[:4] + "***" + value[-4:]


def load_env_file(env_path: Optional[Path] = None) -> dict:
    """加载 .env 文件，解析为字典"""
    if env_path is None:
        env_path = Path(__file__).parent.parent / ".env"
    env_config = {}
    if env_path.exists():
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#"):
                    if "=" in line:
                        key, value = line.split("=", 1)
                        env_config[key.strip()] = value.strip().strip('"').strip("'")
    return env_config


@dataclass
class WeChatConfig:
    """企业微信配置"""
    webhook_url: str = ""
    timeout: int = 10
    max_retry: int = 3


@dataclass
class ASRConfig:
    """语音识别配置"""
    engine: str = "mock"  # mock / whisper
    model_path: str = ""  # 本地 Whisper 模型路径
    model_name: str = "base"  # whisper 模型名
    language: str = "zh"  # 识别语言
    timeout: int = 30


@dataclass
class AudioConfig:
    """音频配置"""
    format: str = "wav"  # wav / pcm / mp3
    sample_rate: int = 16000
    channels: int = 1
    chunk_size: int = 1024
    max_duration: int = 10  # 最大录制时长（秒）
    noise_threshold: float = 0.3  # 噪声阈值


@dataclass
class StorageConfig:
    """存储配置"""
    data_dir: Path = field(default_factory=lambda: Path(__file__).parent.parent / "data")
    log_dir: Path = field(default_factory=lambda: Path(__file__).parent.parent / "logs")
    retention_days: int = 7  # 录音保留天数


@dataclass
class AppConfig:
    """应用配置"""
    mode: str = "cli"  # cli / web
    debug: bool = False
    host: str = "0.0.0.0"
    port: int = 8080
    wechat: WeChatConfig = field(default_factory=WeChatConfig)
    asr: ASRConfig = field(default_factory=ASRConfig)
    audio: AudioConfig = field(default_factory=AudioConfig)
    storage: StorageConfig = field(default_factory=StorageConfig)


def _get_env_or_default(key: str, default: str) -> str:
    """从环境变量或 .env 文件获取配置"""
    value = os.environ.get(key)
    if value:
        return value
    # 尝试从 .env 文件加载
    env_config = load_env_file()
    return env_config.get(key, default)


def _get_int_env_or_default(key: str, default: int) -> int:
    """从环境变量或 .env 文件获取整型配置"""
    value = _get_env_or_default(key, str(default))
    try:
        return int(value)
    except ValueError:
        return default


def _get_bool_env_or_default(key: str, default: bool) -> bool:
    """从环境变量或 .env 文件获取布尔配置"""
    value = _get_env_or_default(key, str(default)).lower()
    return value in ("true", "1", "yes", "on")


def load_config(config_path: Optional[Path] = None) -> AppConfig:
    """加载完整配置"""
    app_config = AppConfig()

    # WeChat 配置
    app_config.wechat.webhook_url = _get_env_or_default(
        "WECHAT_WEBHOOK_URL", app_config.wechat.webhook_url
    )
    app_config.wechat.timeout = _get_int_env_or_default(
        "WECHAT_TIMEOUT", app_config.wechat.timeout
    )
    app_config.wechat.max_retry = _get_int_env_or_default(
        "WECHAT_MAX_RETRY", app_config.wechat.max_retry
    )

    # ASR 配置
    app_config.asr.engine = _get_env_or_default("ASR_ENGINE", app_config.asr.engine)
    app_config.asr.model_path = _get_env_or_default("ASR_MODEL_PATH", app_config.asr.model_path)
    app_config.asr.model_name = _get_env_or_default("ASR_MODEL_NAME", app_config.asr.model_name)
    app_config.asr.language = _get_env_or_default("ASR_LANGUAGE", app_config.asr.language)
    app_config.asr.timeout = _get_int_env_or_default("ASR_TIMEOUT", app_config.asr.timeout)

    # 音频配置
    app_config.audio.format = _get_env_or_default("AUDIO_FORMAT", app_config.audio.format)
    app_config.audio.sample_rate = _get_int_env_or_default(
        "AUDIO_SAMPLE_RATE", app_config.audio.sample_rate
    )
    app_config.audio.channels = _get_int_env_or_default(
        "AUDIO_CHANNELS", app_config.audio.channels
    )
    app_config.audio.chunk_size = _get_int_env_or_default(
        "AUDIO_CHUNK_SIZE", app_config.audio.chunk_size
    )
    app_config.audio.max_duration = _get_int_env_or_default(
        "AUDIO_MAX_DURATION", app_config.audio.max_duration
    )
    app_config.audio.noise_threshold = float(
        _get_env_or_default("AUDIO_NOISE_THRESHOLD", str(app_config.audio.noise_threshold))
    )

    # 存储配置
    data_dir = _get_env_or_default("DATA_DIR", str(app_config.storage.data_dir))
    app_config.storage.data_dir = Path(data_dir)
    log_dir = _get_env_or_default("LOG_DIR", str(app_config.storage.log_dir))
    app_config.storage.log_dir = Path(log_dir)
    app_config.storage.retention_days = _get_int_env_or_default(
        "RETENTION_DAYS", app_config.storage.retention_days
    )

    # 应用配置
    app_config.mode = _get_env_or_default("APP_MODE", app_config.mode)
    app_config.debug = _get_bool_env_or_default("DEBUG", app_config.debug)
    app_config.host = _get_env_or_default("APP_HOST", app_config.host)
    app_config.port = _get_int_env_or_default("APP_PORT", app_config.port)

    # 如果指定了配置文件，加载 JSON 配置覆盖
    if config_path and config_path.exists():
        with open(config_path, "r", encoding="utf-8") as f:
            json_config = json.load(f)
            # 简化覆盖逻辑
            if "wechat" in json_config:
                for k, v in json_config["wechat"].items():
                    setattr(app_config.wechat, k, v)
            if "asr" in json_config:
                for k, v in json_config["asr"].items():
                    setattr(app_config.asr, k, v)
            if "audio" in json_config:
                for k, v in json_config["audio"].items():
                    setattr(app_config.audio, k, v)
            if "storage" in json_config:
                for k, v in json_config["storage"].items():
                    if k == "data_dir" or k == "log_dir":
                        setattr(app_config.storage, k, Path(v))
                    else:
                        setattr(app_config.storage, k, v)
            if "app" in json_config:
                for k, v in json_config["app"].items():
                    setattr(app_config, k, v)

    return app_config


def _encrypt_sensitive_fields(config_dict: Dict[str, Any], fields: List[str] = None) -> Dict[str, Any]:
    """加密配置中的敏感字段"""
    if fields is None:
        fields = ["webhook_url"]  # 默认加密 webhook_url

    sensitive_patterns = {
        "webhook_url": True,
        "model_path": True,
    }

    result = {}
    for section, values in config_dict.items():
        if isinstance(values, dict):
            result[section] = {}
            for key, val in values.items():
                if key in sensitive_patterns and isinstance(val, str) and val:
                    result[section][key] = encrypt_value(val)
                else:
                    result[section][key] = val
        else:
            result[section] = values
    return result


def validate_config_dict(config_dict: Dict[str, Any]) -> tuple[bool, List[str]]:
    """验证配置字典的有效性

    Returns:
        (is_valid, error_messages): 配置是否有效及错误信息列表
    """
    errors = []

    # 验证 wechat 配置
    if "wechat" in config_dict:
        wechat = config_dict["wechat"]
        if "timeout" in wechat and (not isinstance(wechat["timeout"], int) or wechat["timeout"] <= 0):
            errors.append("wechat.timeout 必须是正整数")
        if "max_retry" in wechat and (not isinstance(wechat["max_retry"], int) or wechat["max_retry"] < 0):
            errors.append("wechat.max_retry 必须是非负整数")
        if "webhook_url" in wechat and wechat["webhook_url"]:
            if not wechat["webhook_url"].startswith("http"):
                errors.append("wechat.webhook_url 必须是有效的 URL")

    # 验证 asr 配置
    if "asr" in config_dict:
        asr = config_dict["asr"]
        if "engine" in asr and asr["engine"] not in ("mock", "whisper"):
            errors.append("asr.engine 必须是 'mock' 或 'whisper'")
        if "language" in asr and asr["language"] not in ("zh", "en", "auto"):
            errors.append("asr.language 必须是 'zh'、'en' 或 'auto'")
        if "timeout" in asr and (not isinstance(asr["timeout"], int) or asr["timeout"] <= 0):
            errors.append("asr.timeout 必须是正整数")

    # 验证 audio 配置
    if "audio" in config_dict:
        audio = config_dict["audio"]
        if "format" in audio and audio["format"] not in ("wav", "pcm", "mp3"):
            errors.append("audio.format 必须是 'wav'、'pcm' 或 'mp3'")
        if "sample_rate" in audio and audio["sample_rate"] not in (8000, 16000, 44100):
            errors.append("audio.sample_rate 必须是 8000、16000 或 44100")
        if "channels" in audio and audio["channels"] not in (1, 2):
            errors.append("audio.channels 必须是 1 或 2")
        if "max_duration" in audio and (not isinstance(audio["max_duration"], int) or audio["max_duration"] <= 0):
            errors.append("audio.max_duration 必须是正整数")

    # 验证 app 配置
    if "app" in config_dict:
        app = config_dict["app"]
        if "mode" in app and app["mode"] not in ("cli", "web"):
            errors.append("app.mode 必须是 'cli' 或 'web'")
        if "port" in app and (not isinstance(app["port"], int) or app["port"] <= 0 or app["port"] > 65535):
            errors.append("app.port 必须是 1-65535 之间的整数")

    # 验证 storage 配置
    if "storage" in config_dict:
        storage = config_dict["storage"]
        if "retention_days" in storage and (not isinstance(storage["retention_days"], int) or storage["retention_days"] <= 0):
            errors.append("storage.retention_days 必须是正整数")

    return len(errors) == 0, errors


def export_config(config: AppConfig, output_path: Path, encrypt: bool = False) -> None:
    """导出配置到 JSON 文件

    Args:
        config: 应用配置对象
        output_path: 输出文件路径
        encrypt: 是否加密敏感字段
    """
    config_dict = {
        "wechat": {
            "webhook_url": config.wechat.webhook_url,
            "timeout": config.wechat.timeout,
            "max_retry": config.wechat.max_retry,
        },
        "asr": {
            "engine": config.asr.engine,
            "model_path": config.asr.model_path,
            "model_name": config.asr.model_name,
            "language": config.asr.language,
            "timeout": config.asr.timeout,
        },
        "audio": {
            "format": config.audio.format,
            "sample_rate": config.audio.sample_rate,
            "channels": config.audio.channels,
            "chunk_size": config.audio.chunk_size,
            "max_duration": config.audio.max_duration,
            "noise_threshold": config.audio.noise_threshold,
        },
        "storage": {
            "data_dir": str(config.storage.data_dir),
            "log_dir": str(config.storage.log_dir),
            "retention_days": config.storage.retention_days,
        },
        "app": {
            "mode": config.mode,
            "debug": config.debug,
            "host": config.host,
            "port": config.port,
        },
    }

    # 加密敏感字段
    if encrypt:
        config_dict = _encrypt_sensitive_fields(config_dict)
        # 添加元数据标记
        config_dict["_meta"] = {"encrypted": True}

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(config_dict, f, ensure_ascii=False, indent=2)


def import_config(input_path: Path) -> tuple[Optional[AppConfig], List[str]]:
    """从 JSON 文件导入配置

    Args:
        input_path: 输入文件路径

    Returns:
        (config, warnings): 解析后的配置对象及警告信息列表
    """
    warnings = []
    config_dict = {}

    # 读取文件
    try:
        with open(input_path, "r", encoding="utf-8") as f:
            config_dict = json.load(f)
    except json.JSONDecodeError as e:
        return None, [f"JSON 解析错误: {e}"]
    except Exception as e:
        return None, [f"读取文件错误: {e}"]

    # 检查加密标记
    is_encrypted = config_dict.get("_meta", {}).get("encrypted", False)
    if is_encrypted:
        # 解密敏感字段
        config_dict = _decrypt_sensitive_fields(config_dict)
        warnings.append("已解密敏感配置字段")

    # 验证配置
    is_valid, errors = validate_config_dict(config_dict)
    if not is_valid:
        return None, errors

    # 构建 AppConfig 对象
    try:
        app_config = AppConfig()

        # 应用 wechat 配置
        if "wechat" in config_dict:
            for k, v in config_dict["wechat"].items():
                if hasattr(app_config.wechat, k):
                    setattr(app_config.wechat, k, v)

        # 应用 asr 配置
        if "asr" in config_dict:
            for k, v in config_dict["asr"].items():
                if hasattr(app_config.asr, k):
                    setattr(app_config.asr, k, v)

        # 应用 audio 配置
        if "audio" in config_dict:
            for k, v in config_dict["audio"].items():
                if hasattr(app_config.audio, k):
                    setattr(app_config.audio, k, v)

        # 应用 storage 配置
        if "storage" in config_dict:
            for k, v in config_dict["storage"].items():
                if hasattr(app_config.storage, k):
                    if k in ("data_dir", "log_dir"):
                        setattr(app_config.storage, k, Path(v))
                    else:
                        setattr(app_config.storage, k, v)

        # 应用 app 配置
        if "app" in config_dict:
            for k, v in config_dict["app"].items():
                if hasattr(app_config, k):
                    setattr(app_config, k, v)

        return app_config, warnings

    except Exception as e:
        return None, [f"配置转换错误: {e}"]


def _decrypt_sensitive_fields(config_dict: Dict[str, Any]) -> Dict[str, Any]:
    """解密配置中的敏感字段"""
    sensitive_patterns = {
        "webhook_url": True,
        "model_path": True,
    }

    result = {}
    for section, values in config_dict.items():
        if isinstance(values, dict):
            result[section] = {}
            for key, val in values.items():
                if key in sensitive_patterns and isinstance(val, str) and val and not val.startswith("http"):
                    result[section][key] = decrypt_value(val)
                else:
                    result[section][key] = val
        else:
            result[section] = values
    return result


def load_config_with_env(env: str = None) -> AppConfig:
    """加载配置，支持多环境

    Args:
        env: 环境名称 (dev/prod)，默认为 DEV_ENV 环境变量或 'dev'
    """
    if env is None:
        env = os.environ.get("DEV_ENV", "dev")

    # 加载基础配置
    base_config = load_config()

    # 环境特定配置路径
    env_config_path = Path(__file__).parent.parent / f".env.{env}"
    if env_config_path.exists():
        env_config = load_env_file(env_config_path)
        # 应用环境特定配置
        _apply_env_config(base_config, env_config)

    return base_config


def _apply_env_config(config: AppConfig, env_config: Dict[str, str]) -> None:
    """应用环境特定配置到基础配置"""
    # WeChat
    if "WECHAT_WEBHOOK_URL" in env_config:
        config.wechat.webhook_url = env_config["WECHAT_WEBHOOK_URL"]
    if "WECHAT_TIMEOUT" in env_config:
        config.wechat.timeout = int(env_config["WECHAT_TIMEOUT"])
    if "WECHAT_MAX_RETRY" in env_config:
        config.wechat.max_retry = int(env_config["WECHAT_MAX_RETRY"])

    # ASR
    if "ASR_ENGINE" in env_config:
        config.asr.engine = env_config["ASR_ENGINE"]
    if "ASR_MODEL_PATH" in env_config:
        config.asr.model_path = env_config["ASR_MODEL_PATH"]
    if "ASR_MODEL_NAME" in env_config:
        config.asr.model_name = env_config["ASR_MODEL_NAME"]
    if "ASR_LANGUAGE" in env_config:
        config.asr.language = env_config["ASR_LANGUAGE"]
    if "ASR_TIMEOUT" in env_config:
        config.asr.timeout = int(env_config["ASR_TIMEOUT"])

    # Audio
    if "AUDIO_FORMAT" in env_config:
        config.audio.format = env_config["AUDIO_FORMAT"]
    if "AUDIO_SAMPLE_RATE" in env_config:
        config.audio.sample_rate = int(env_config["AUDIO_SAMPLE_RATE"])
    if "AUDIO_CHANNELS" in env_config:
        config.audio.channels = int(env_config["AUDIO_CHANNELS"])
    if "AUDIO_CHUNK_SIZE" in env_config:
        config.audio.chunk_size = int(env_config["AUDIO_CHUNK_SIZE"])
    if "AUDIO_MAX_DURATION" in env_config:
        config.audio.max_duration = int(env_config["AUDIO_MAX_DURATION"])
    if "AUDIO_NOISE_THRESHOLD" in env_config:
        config.audio.noise_threshold = float(env_config["AUDIO_NOISE_THRESHOLD"])

    # Storage
    if "DATA_DIR" in env_config:
        config.storage.data_dir = Path(env_config["DATA_DIR"])
    if "LOG_DIR" in env_config:
        config.storage.log_dir = Path(env_config["LOG_DIR"])
    if "RETENTION_DAYS" in env_config:
        config.storage.retention_days = int(env_config["RETENTION_DAYS"])

    # App
    if "APP_MODE" in env_config:
        config.mode = env_config["APP_MODE"]
    if "DEBUG" in env_config:
        config.debug = env_config["DEBUG"].lower() in ("true", "1", "yes", "on")
    if "APP_HOST" in env_config:
        config.host = env_config["APP_HOST"]
    if "APP_PORT" in env_config:
        config.port = int(env_config["APP_PORT"])


# 全局配置实例（延迟加载）
_config: Optional[AppConfig] = None


def get_config() -> AppConfig:
    """获取全局配置单例"""
    global _config
    if _config is None:
        _config = load_config()
    return _config


def reset_config() -> None:
    """重置配置（用于测试或重新加载）"""
    global _config
    _config = None