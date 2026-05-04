# -*- coding: utf-8 -*-
"""网络状态检测模块

检测网络连接状态，用于判断是否需要切换到离线模式
"""

import socket
from typing import Dict, Any
from dataclasses import dataclass
from enum import Enum


class NetworkStatus(Enum):
    """网络状态枚举"""
    ONLINE = "online"
    OFFLINE = "offline"
    UNKNOWN = "unknown"


@dataclass
class NetworkCheckResult:
    """网络检测结果"""
    is_online: bool
    status: NetworkStatus
    dns_reachable: bool = False
    api_reachable: bool = False
    latency_ms: float = 0.0
    details: str = ""


def check_dns_reachability(hosts: list = None, port: int = 53, timeout: float = 3.0) -> bool:
    """检查 DNS 是否可达

    Args:
        hosts: DNS 服务器列表，默认使用公共 DNS
        port: 端口号
        timeout: 超时时间（秒）

    Returns:
        bool: 是否可达
    """
    if hosts is None:
        hosts = ["8.8.8.8", "114.114.114.114"]  # Google DNS 和阿里 DNS

    for host in hosts:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(timeout)
            result = sock.connect_ex((host, port))
            sock.close()
            if result == 0:
                return True
        except (socket.timeout, socket.error, OSError):
            continue
    return False


def check_api_reachability(url: str = "https://qyapi.weixin.qq.com", timeout: float = 3.0) -> bool:
    """检查特定 API 是否可达

    Args:
        url: API URL
        timeout: 超时时间（秒）

    Returns:
        bool: 是否可达
    """
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        # 提取主机名和端口
        if url.startswith("https://"):
            host = url.replace("https://", "").split("/")[0]
            port = 443
        else:
            host = url.replace("http://", "").split("/")[0]
            port = 80
        result = sock.connect_ex((host, port))
        sock.close()
        return result == 0
    except (socket.timeout, socket.error, OSError):
        return False


def check_socket_port(host: str, port: int, timeout: float = 3.0) -> bool:
    """检查指定主机端口是否可达

    Args:
        host: 主机地址
        port: 端口号
        timeout: 超时时间

    Returns:
        bool: 是否可达
    """
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        result = sock.connect_ex((host, port))
        sock.close()
        return result == 0
    except (socket.timeout, socket.error, OSError):
        return False


def detect_network_status(quick: bool = True) -> Dict[str, Any]:
    """检测网络状态

    Args:
        quick: 是否快速检测（仅检测 DNS，不检测 API）

    Returns:
        Dict: 包含网络状态的字典
    """
    result = {
        "is_online": False,
        "status": NetworkStatus.OFFLINE.value,
        "details": ""
    }

    # 快速检测：仅检查 DNS (基础网络连通性)
    dns_ok = check_dns_reachability()
    if dns_ok:
        result["is_online"] = True
        result["status"] = NetworkStatus.ONLINE.value
        result["details"] = "DNS 解析正常"

    # 非快速检测：检查企业微信 API 连通性
    if not quick:
        api_ok = check_api_reachability()
        if api_ok:
            result["is_online"] = True
            result["status"] = NetworkStatus.ONLINE.value
            result["details"] = "企业微信 API 可达"
        else:
            if not dns_ok:
                result["is_online"] = False
                result["status"] = NetworkStatus.OFFLINE.value
                result["details"] = "DNS 和 API 均不可达，可能完全离线"
            else:
                # DNS 可达但 API 不可达，提示可能需要代理
                result["is_online"] = False
                result["status"] = NetworkStatus.OFFLINE.value
                result["details"] = "DNS 正常但 API 不可达，可能需要网络代理或 VPN"

    return result


def is_network_available() -> bool:
    """快速判断网络是否可用（仅检测 DNS）

    Returns:
        bool: 网络是否可用
    """
    return check_dns_reachability()


def get_network_status_enum() -> NetworkStatus:
    """获取网络状态枚举

    Returns:
        NetworkStatus: 网络状态枚举值
    """
    if is_network_available():
        return NetworkStatus.ONLINE
    return NetworkStatus.OFFLINE


# 全局网络状态缓存（避免频繁检测）
_cached_status: NetworkCheckResult = None
_cache_time: float = 0
_cache_ttl: float = 30.0  # 缓存 30 秒


def get_cached_network_status() -> NetworkCheckResult:
    """获取缓存的网络状态（30 秒内不重复检测）

    Returns:
        NetworkCheckResult: 网络检测结果
    """
    import time

    global _cached_status, _cache_time

    current_time = time.time()
    if _cached_status is None or (current_time - _cache_time) > _cache_ttl:
        _cached_status = _do_network_check()
        _cache_time = current_time

    return _cached_status


def _do_network_check() -> NetworkCheckResult:
    """执行网络检测

    Returns:
        NetworkCheckResult: 网络检测结果
    """
    import time

    start_time = time.time()

    # 检测 DNS
    dns_ok = check_dns_reachability()

    # 检测 API
    api_ok = check_api_reachability()

    elapsed = (time.time() - start_time) * 1000  # 转换为毫秒

    is_online = dns_ok and api_ok
    if dns_ok and not api_ok:
        status = NetworkStatus.ONLINE  # 有网络但 API 可能需要特殊配置
        details = "网络正常，但企业微信 API 不可达"
    elif dns_ok and api_ok:
        status = NetworkStatus.ONLINE
        details = "网络正常"
    else:
        status = NetworkStatus.OFFLINE
        details = "网络不可达"

    return NetworkCheckResult(
        is_online=is_online,
        status=status,
        dns_reachable=dns_ok,
        api_reachable=api_ok,
        latency_ms=elapsed,
        details=details
    )


def force_refresh_network_status() -> NetworkCheckResult:
    """强制刷新网络状态（忽略缓存）

    Returns:
        NetworkCheckResult: 网络检测结果
    """
    global _cached_status, _cache_time
    import time

    _cached_status = _do_network_check()
    _cache_time = time.time()
    return _cached_status