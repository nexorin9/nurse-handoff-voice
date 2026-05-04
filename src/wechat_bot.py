# -*- coding: utf-8 -*-
"""企业微信机器人模块

通过 webhook 发送交班记录消息，支持文本和富文本格式
"""

import json
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional

import requests

from src.config import get_config, WeChatConfig


class SendStatus(Enum):
    """发送状态"""
    PENDING = "pending"
    SUCCESS = "success"
    FAILED = "failed"
    TIMEOUT = "timeout"


@dataclass
class MessageResult:
    """消息发送结果"""
    status: SendStatus
    message_id: str = ""
    error_msg: str = ""
    response_data: Dict[str, Any] = field(default_factory=dict)
    elapsed_ms: float = 0.0


@dataclass
class HandoffRecord:
    """交班记录数据结构"""
    shift: str = ""  # 班次：morning/afternoon/night
    shift_label: str = ""  # 班次标签：早班/中班/夜班
    timestamp: str = ""  # 交班时间
    bed_number: str = ""  # 床号
    patient_focus: str = ""  # 护理重点
    attention: str = ""  # 注意事项
    nurse: str = ""  # 交班护士
    raw_text: str = ""  # 原始语音识别文本


class WeChatBot:
    """企业微信机器人

    通过 webhook 向企业微信群发送交班记录消息
    """

    def __init__(self, config: Optional[WeChatConfig] = None):
        if config is None:
            app_config = get_config()
            config = app_config.wechat
        self.webhook_url = config.webhook_url
        self.timeout = config.timeout
        self.max_retry = config.max_retry

    def _generate_message_id(self) -> str:
        """生成消息唯一ID"""
        return f"handoff_{int(time.time())}_{uuid.uuid4().hex[:8]}"

    def _build_text_message(self, record: HandoffRecord) -> Dict[str, Any]:
        """构建文本消息"""
        lines = [
            f"【交班记录】{record.shift_label} ({record.timestamp})",
            f"床号：{record.bed_number}",
            f"护理重点：{record.patient_focus}",
            f"注意事项：{record.attention}",
            f"交班护士：{record.nurse}",
        ]
        if record.raw_text:
            lines.append(f"原始记录：{record.raw_text}")

        return {
            "msgtype": "text",
            "text": {
                "content": "\n".join(lines)
            }
        }

    def _build_rich_text_message(self, record: HandoffRecord) -> Dict[str, Any]:
        """构建富文本消息（支持 markdown）"""
        content_parts = [
            f"## 📋 交班记录",
            f"**班次**：{record.shift_label}",
            f"**时间**：{record.timestamp}",
            f"---",
            f"**床号**：{record.bed_number}",
            f"**护理重点**：{record.patient_focus}",
            f"**注意事项**：{record.attention}",
            f"**交班护士**：{record.nurse}",
        ]

        return {
            "msgtype": "markdown",
            "markdown": {
                "content": "\n".join(content_parts)
            }
        }

    def send_text(
        self,
        record: HandoffRecord,
        on_progress: Optional[Callable[[str, float], None]] = None
    ) -> MessageResult:
        """发送文本消息

        Args:
            record: 交班记录
            on_progress: 进度回调 (stage, progress 0-1)

        Returns:
            MessageResult: 发送结果
        """
        return self._send(self._build_text_message(record), record, on_progress)

    def send_rich_text(
        self,
        record: HandoffRecord,
        on_progress: Optional[Callable[[str, float], None]] = None
    ) -> MessageResult:
        """发送富文本消息

        Args:
            record: 交班记录
            on_progress: 进度回调

        Returns:
            MessageResult: 发送结果
        """
        return self._send(self._build_rich_text_message(record), record, on_progress)

    def _send(
        self,
        payload: Dict[str, Any],
        record: HandoffRecord,
        on_progress: Optional[Callable[[str, float], None]] = None
    ) -> MessageResult:
        """实际发送逻辑"""
        message_id = self._generate_message_id()
        result = MessageResult(status=SendStatus.PENDING, message_id=message_id)

        if not self.webhook_url:
            result.status = SendStatus.FAILED
            result.error_msg = "Webhook URL 未配置"
            return result

        on_progress and on_progress("preparing", 0.1)

        headers = {"Content-Type": "application/json"}
        payload_str = json.dumps(payload, ensure_ascii=False)

        on_progress and on_progress("sending", 0.3)

        start_time = time.time()
        last_error = None

        for attempt in range(self.max_retry):
            try:
                response = requests.post(
                    self.webhook_url,
                    data=payload_str,
                    headers=headers,
                    timeout=self.timeout
                )
                result.elapsed_ms = (time.time() - start_time) * 1000

                if response.status_code == 200:
                    resp_json = response.json()
                    result.response_data = resp_json

                    # 企业微信返回 errcode=0 表示成功
                    if resp_json.get("errcode") == 0:
                        result.status = SendStatus.SUCCESS
                        on_progress and on_progress("completed", 1.0)
                        return result
                    else:
                        last_error = resp_json.get("errmsg", "未知错误")
                        result.error_msg = last_error

                # 4xx 错误不重试
                if 400 <= response.status_code < 500:
                    result.status = SendStatus.FAILED
                    result.error_msg = f"HTTP {response.status_code}: {response.text[:200]}"
                    return result

            except requests.Timeout:
                last_error = f"请求超时 (attempt {attempt + 1}/{self.max_retry})"
                result.status = SendStatus.TIMEOUT
            except requests.RequestException as e:
                last_error = str(e)

            if attempt < self.max_retry - 1:
                on_progress and on_progress("retrying", 0.5 + 0.2 * attempt)
                time.sleep(1)  # 重试前等待

        # 所有重试均失败
        result.status = SendStatus.FAILED
        result.error_msg = last_error or "发送失败"
        on_progress and on_progress("failed", 1.0)
        return result

    def send_batch(
        self,
        records: List[HandoffRecord],
        use_rich_text: bool = True,
        on_progress: Optional[Callable[[int, int, str], None]] = None
    ) -> List[MessageResult]:
        """批量发送多条交班记录

        Args:
            records: 交班记录列表
            use_rich_text: 是否使用富文本
            on_progress: 进度回调 (current, total, status)

        Returns:
            List[MessageResult]: 每条记录对应的发送结果
        """
        results = []
        total = len(records)

        for i, record in enumerate(records):
            if use_rich_text:
                result = self.send_rich_text(record)
            else:
                result = self.send_text(record)

            results.append(result)
            on_progress and on_progress(i + 1, total, result.status.value)

            # 批次间隔，避免频率限制
            if i < total - 1:
                time.sleep(0.5)

        return results

    def test_connection(self) -> MessageResult:
        """测试 webhook 连通性（发送一条测试消息）"""
        test_record = HandoffRecord(
            shift="test",
            shift_label="测试",
            timestamp=time.strftime("%Y-%m-%d %H:%M:%S"),
            bed_number="N/A",
            patient_focus="这是企业微信机器人连接测试",
            attention="若无收到请检查 webhook 配置",
            nurse="系统自动",
        )
        return self.send_text(test_record)


# 便捷函数
def send_handoff(
    record: HandoffRecord,
    use_rich_text: bool = True
) -> MessageResult:
    """快捷发送函数"""
    bot = WeChatBot()
    if use_rich_text:
        return bot.send_rich_text(record)
    return bot.send_text(record)


def send_batch_handoffs(
    records: List[HandoffRecord],
    use_rich_text: bool = True
) -> List[MessageResult]:
    """快捷批量发送函数"""
    bot = WeChatBot()
    return bot.send_batch(records, use_rich_text)
