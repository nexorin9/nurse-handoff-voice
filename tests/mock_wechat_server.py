# -*- coding: utf-8 -*-
"""Mock 企业微信 webhook 服务器

用于测试企业微信机器人功能，模拟真实企业微信 API 行为。
支持错误响应模拟、超时模拟、消息日志记录。
"""

import json
import logging
import threading
import time
from http.server import HTTPServer, BaseHTTPRequestHandler
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from enum import Enum

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


class MockServerMode(Enum):
    """Mock 服务器模式"""
    NORMAL = "normal"           # 正常返回成功
    ERROR = "error"             # 返回错误响应
    TIMEOUT = "timeout"         # 超时
    DELAY = "delay"             # 延迟响应


@dataclass
class ReceivedMessage:
    """接收到的消息"""
    timestamp: str
    msgtype: str
    content: str
    raw_payload: Dict[str, Any]


@dataclass
class MockServerConfig:
    """Mock 服务器配置"""
    host: str = "127.0.0.1"
    port: int = 8099
    mode: MockServerMode = MockServerMode.NORMAL
    error_code: int = 40003
    error_msg: str = "mock error"
    delay_seconds: float = 0.0
    max_requests: int = 0  # 0 表示不限制


class MockWeChatServer:
    """Mock 企业微信 webhook 服务器

    使用方式:
        # 启动服务器
        server = MockWeChatServer()
        server.start()

        # 在测试中使用
        bot = WeChatBot(config=WeChatConfig(webhook_url=server.get_webhook_url()))

        # 检查接收的消息
        messages = server.get_received_messages()

        # 停止服务器
        server.stop()
    """

    def __init__(self, config: Optional[MockServerConfig] = None):
        self.config = config or MockServerConfig()
        self._server: Optional[HTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._received_messages: List[ReceivedMessage] = []
        self._request_count = 0
        self._lock = threading.Lock()
        self._running = False

    def get_webhook_url(self) -> str:
        """获取 mock webhook URL"""
        return f"http://{self.config.host}:{self.config.port}/cgi-bin/webhook/send"

    def get_received_messages(self) -> List[ReceivedMessage]:
        """获取接收到的消息列表"""
        with self._lock:
            return list(self._received_messages)

    def get_request_count(self) -> int:
        """获取请求计数"""
        with self._lock:
            return self._request_count

    def clear_messages(self) -> None:
        """清空接收到的消息"""
        with self._lock:
            self._received_messages.clear()
            self._request_count = 0

    def set_mode(self, mode: MockServerMode) -> None:
        """设置服务器模式"""
        self.config.mode = mode
        logger.info(f"Mock server mode changed to: {mode.value}")

    def set_error_response(self, errcode: int, errmsg: str) -> None:
        """设置错误响应"""
        self.config.error_code = errcode
        self.config.error_msg = errmsg
        logger.info(f"Mock server error response: {errcode} - {errmsg}")

    def set_delay(self, seconds: float) -> None:
        """设置延迟响应时间"""
        self.config.delay_seconds = seconds
        logger.info(f"Mock server delay set to: {seconds}s")

    def _create_handler(self):
        """创建请求处理器"""
        config = self.config
        received_messages = self._received_messages
        request_count = self._request_count
        lock = self._lock
        # 使用引用包装器来追踪 running 状态（避免闭包问题）
        running_ref = {"running": False}
        self._running_ref = running_ref

        class WeChatWebhookHandler(BaseHTTPRequestHandler):
            """处理企业微信 webhook 请求"""

            def log_message(self, format, *args):
                """自定义日志格式"""
                logger.info(f"[MockWeChat] {format % args}")

            def do_POST(self):
                nonlocal request_count
                if not running_ref["running"]:
                    self.send_error(503, "Server not running")
                    return

                # 检查请求路径
                if self.path != "/cgi-bin/webhook/send":
                    self.send_error(404, "Not Found")
                    return

                # 检查请求计数限制
                with lock:
                    if config.max_requests > 0 and request_count >= config.max_requests:
                        self.send_error(429, "Too Many Requests")
                        return
                    request_count += 1

                # 读取请求体
                content_length = int(self.headers.get("Content-Length", 0))
                if content_length == 0:
                    self.send_error(400, "Empty request body")
                    return

                try:
                    body = self.rfile.read(content_length)
                    payload = json.loads(body.decode("utf-8"))
                except (json.JSONDecodeError, UnicodeDecodeError) as e:
                    logger.error(f"Failed to parse request body: {e}")
                    self.send_error(400, f"Invalid JSON: {e}")
                    return

                # 记录接收到的消息
                msgtype = payload.get("msgtype", "unknown")
                content = ""

                if msgtype == "text":
                    content = payload.get("text", {}).get("content", "")
                elif msgtype == "markdown":
                    content = payload.get("markdown", {}).get("content", "")

                with lock:
                    received_messages.append(ReceivedMessage(
                        timestamp=time.strftime("%Y-%m-%d %H:%M:%S"),
                        msgtype=msgtype,
                        content=content[:200],  # 截断保存
                        raw_payload=payload
                    ))

                logger.info(f"Received message: type={msgtype}, content_len={len(content)}")

                # 根据模式处理响应
                self._handle_response(payload)

            def _handle_response(self, payload: Dict[str, Any]):
                """根据模式返回响应"""
                # 延迟模式
                if config.delay_seconds > 0:
                    time.sleep(config.delay_seconds)

                # 超时模式 - 挂起直到客户端超时
                if config.mode == MockServerMode.TIMEOUT:
                    logger.info("Mock server entering TIMEOUT mode - hanging")
                    time.sleep(300)  # 等待5分钟，远超客户端超时设置
                    self.send_error(408, "Request Timeout")
                    return

                # 错误模式
                if config.mode == MockServerMode.ERROR:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    response = {
                        "errcode": config.error_code,
                        "errmsg": config.error_msg
                    }
                    self.wfile.write(json.dumps(response).encode("utf-8"))
                    logger.info(f"Sent error response: {config.error_code}")
                    return

                # 正常模式
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                response = {"errcode": 0, "errmsg": "ok"}
                self.wfile.write(json.dumps(response).encode("utf-8"))
                logger.info("Sent success response")

            def do_GET(self):
                """处理 GET 请求 - 返回服务器状态"""
                if self.path == "/status":
                    with lock:
                        msg_count = len(received_messages)
                        req_count = request_count
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    status = {
                        "status": "running" if running_ref["running"] else "stopped",
                        "mode": config.mode.value,
                        "received_messages": msg_count,
                        "request_count": req_count
                    }
                    self.wfile.write(json.dumps(status).encode("utf-8"))
                else:
                    self.send_error(404, "Not Found")

        return WeChatWebhookHandler

    def start(self) -> None:
        """启动 Mock 服务器"""
        if self._running:
            logger.warning("Mock server is already running")
            return

        handler_class = self._create_handler()
        self._server = HTTPServer(
            (self.config.host, self.config.port),
            handler_class
        )
        self._running_ref["running"] = True
        self._running = True
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        logger.info(f"Mock WeChat server started at {self.get_webhook_url()}")

    def stop(self) -> None:
        """停止 Mock 服务器"""
        if not self._running:
            logger.warning("Mock server is not running")
            return

        self._running_ref["running"] = False
        self._running = False
        if self._server:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread:
            self._thread.join(timeout=5)
            self._thread = None
        logger.info("Mock WeChat server stopped")

    def __enter__(self):
        """上下文管理器入口"""
        self.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """上下文管理器出口"""
        self.stop()
        return False


class MockWeChatServerContext:
    """Mock 服务器上下文管理器（兼容旧接口）"""

    def __init__(self, port: int = 8099):
        self.port = port
        self.server: Optional[MockWeChatServer] = None

    def __enter__(self) -> str:
        self.server = MockWeChatServer(MockServerConfig(port=self.port))
        self.server.start()
        return self.server.get_webhook_url()

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.server:
            self.server.stop()
        return False


# 便捷函数
def create_mock_server(
    host: str = "127.0.0.1",
    port: int = 8099,
    mode: MockServerMode = MockServerMode.NORMAL
) -> MockWeChatServer:
    """创建并启动 Mock 服务器"""
    config = MockServerConfig(host=host, port=port, mode=mode)
    server = MockWeChatServer(config)
    server.start()
    return server


if __name__ == "__main__":
    # 演示用法
    print("Starting Mock WeChat Server...")
    print("URL: http://127.0.0.1:8099/cgi-bin/webhook/send")

    with MockWeChatServer() as server:
        print("Server running. Press Ctrl+C to stop.")

        # 模拟接收消息
        import requests

        test_payload = {
            "msgtype": "text",
            "text": {
                "content": "【交班记录】早班 (2026-04-27 08:00:00)\n床号：001\n护理重点：发热"
            }
        }

        try:
            response = requests.post(
                server.get_webhook_url(),
                json=test_payload,
                timeout=5
            )
            print(f"Response: {response.status_code} - {response.text}")
            print(f"Received messages: {len(server.get_received_messages())}")
        except requests.exceptions.RequestException as e:
            print(f"Request failed: {e}")

        time.sleep(1)
