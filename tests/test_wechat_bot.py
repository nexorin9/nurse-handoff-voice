# -*- coding: utf-8 -*-
"""企业微信机器人单元测试"""

import sys
import os

# 添加项目根目录到 sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from unittest.mock import Mock, patch, MagicMock
import requests

from src.wechat_bot import (
    WeChatBot,
    HandoffRecord,
    MessageResult,
    SendStatus,
    send_handoff,
    send_batch_handoffs,
)
from src.config import WeChatConfig


def create_test_record(
    shift: str = "morning",
    shift_label: str = "早班",
    bed_number: str = "001",
    patient_focus: str = "发热",
    attention: str = "注意体温",
    nurse: str = "张三",
) -> HandoffRecord:
    """创建测试用交班记录"""
    return HandoffRecord(
        shift=shift,
        shift_label=shift_label,
        timestamp="2026-04-27 08:00:00",
        bed_number=bed_number,
        patient_focus=patient_focus,
        attention=attention,
        nurse=nurse,
        raw_text="",
    )


def create_test_config(
    webhook_url: str = "https://qyapi.weixin.qq.com/cgi-bin/webhook/send",
    timeout: int = 10,
    max_retry: int = 3,
) -> WeChatConfig:
    """创建测试用 WeChatConfig"""
    return WeChatConfig(
        webhook_url=webhook_url,
        timeout=timeout,
        max_retry=max_retry,
    )


class TestTextMessageFormatting:
    """测试文本消息格式化"""

    def test_text_message_format(self):
        """测试文本消息格式化"""
        record = create_test_record()
        bot = WeChatBot()
        message = bot._build_text_message(record)

        assert message["msgtype"] == "text"
        assert "【交班记录】早班" in message["text"]["content"]
        assert "床号：001" in message["text"]["content"]
        assert "护理重点：发热" in message["text"]["content"]
        assert "注意事项：注意体温" in message["text"]["content"]
        assert "交班护士：张三" in message["text"]["content"]

    def test_text_message_with_raw_text(self):
        """测试包含原始文本的消息"""
        record = create_test_record()
        record.raw_text = "患者自述昨晚发热"
        bot = WeChatBot()
        message = bot._build_text_message(record)

        assert "原始记录：患者自述昨晚发热" in message["text"]["content"]

    def test_text_message_without_raw_text(self):
        """测试不包含原始文本的消息"""
        record = create_test_record()
        record.raw_text = ""
        bot = WeChatBot()
        message = bot._build_text_message(record)

        # 原始文本为空时不应包含该行
        content = message["text"]["content"]
        assert "原始记录：" not in content or "原始记录：\n" not in content


class TestRichTextMessageFormatting:
    """测试富文本消息格式化"""

    def test_rich_text_message(self):
        """测试富文本消息"""
        record = create_test_record()
        bot = WeChatBot()
        message = bot._build_rich_text_message(record)

        assert message["msgtype"] == "markdown"
        content = message["markdown"]["content"]
        assert "## 📋 交班记录" in content
        assert "**班次**：早班" in content
        assert "**床号**：001" in content
        assert "**护理重点**：发热" in content
        assert "**注意事项**：注意体温" in content
        assert "**交班护士**：张三" in content

    def test_rich_text_message_different_shift(self):
        """测试不同班次的富文本消息"""
        record = create_test_record(shift="night", shift_label="夜班")
        bot = WeChatBot()
        message = bot._build_rich_text_message(record)

        assert "**班次**：夜班" in message["markdown"]["content"]


class TestSendSuccess:
    """测试发送成功"""

    @patch("src.wechat_bot.requests.post")
    def test_send_success(self, mock_post):
        """测试发送成功回调"""
        # 模拟企业微信返回成功响应
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"errcode": 0, "errmsg": "ok"}
        mock_post.return_value = mock_response

        record = create_test_record()
        bot = WeChatBot(config=create_test_config())
        result = bot.send_text(record)

        assert result.status == SendStatus.SUCCESS
        assert result.message_id.startswith("handoff_")
        assert result.error_msg == ""
        assert result.elapsed_ms >= 0

    @patch("src.wechat_bot.requests.post")
    def test_send_success_with_progress_callback(self, mock_post):
        """测试带进度回调的发送成功"""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"errcode": 0, "errmsg": "ok"}
        mock_post.return_value = mock_response

        progress_calls = []

        def on_progress(stage: str, progress: float):
            progress_calls.append((stage, progress))

        record = create_test_record()
        bot = WeChatBot(config=create_test_config())
        result = bot.send_text(record, on_progress=on_progress)

        assert result.status == SendStatus.SUCCESS
        assert len(progress_calls) > 0
        assert ("completed", 1.0) in progress_calls

    @patch("src.wechat_bot.requests.post")
    def test_send_rich_text_success(self, mock_post):
        """测试发送富文本成功"""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"errcode": 0, "errmsg": "ok"}
        mock_post.return_value = mock_response

        record = create_test_record()
        bot = WeChatBot(config=create_test_config())
        result = bot.send_rich_text(record)

        assert result.status == SendStatus.SUCCESS
        # 验证发送的是 markdown 类型
        call_args = mock_post.call_args
        payload = call_args[1]["data"]
        assert '"msgtype": "markdown"' in payload


class TestSendFailureRetry:
    """测试发送失败重试"""

    @patch("src.wechat_bot.requests.post")
    def test_send_failure_retry(self, mock_post):
        """测试发送失败重试"""
        # 前两次失败，第三次成功
        mock_fail_response = Mock()
        mock_fail_response.status_code = 500
        mock_fail_response.text = "Internal Server Error"

        mock_success_response = Mock()
        mock_success_response.status_code = 200
        mock_success_response.json.return_value = {"errcode": 0, "errmsg": "ok"}

        mock_post.side_effect = [
            mock_fail_response,
            mock_fail_response,
            mock_success_response,
        ]

        record = create_test_record()
        config = create_test_config(max_retry=3)
        bot = WeChatBot(config=config)

        result = bot._send(
            bot._build_text_message(record),
            record
        )

        # 验证重试了3次
        assert mock_post.call_count == 3
        assert result.status == SendStatus.SUCCESS

    @patch("src.wechat_bot.requests.post")
    def test_send_all_retries_fail(self, mock_post):
        """测试所有重试均失败"""
        mock_fail_response = Mock()
        mock_fail_response.status_code = 500
        mock_fail_response.text = "Internal Server Error"
        mock_post.return_value = mock_fail_response

        record = create_test_record()
        bot = WeChatBot(config=create_test_config(max_retry=3))

        result = bot._send(
            bot._build_text_message(record),
            record
        )

        assert mock_post.call_count == 3
        assert result.status == SendStatus.FAILED
        assert result.error_msg != ""

    @patch("src.wechat_bot.requests.post")
    def test_4xx_error_no_retry(self, mock_post):
        """测试 4xx 错误不重试"""
        mock_response = Mock()
        mock_response.status_code = 400
        mock_response.text = "Bad Request"
        mock_post.return_value = mock_response

        record = create_test_record()
        bot = WeChatBot(config=create_test_config(max_retry=3))

        result = bot._send(
            bot._build_text_message(record),
            record
        )

        # 只调用一次，不重试
        assert mock_post.call_count == 1
        assert result.status == SendStatus.FAILED
        assert "HTTP 400" in result.error_msg

    @patch("src.wechat_bot.requests.post")
    def test_timeout_retry(self, mock_post):
        """测试超时重试"""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"errcode": 0, "errmsg": "ok"}

        # 第一次超时，第二次成功
        mock_post.side_effect = [
            requests.Timeout("Connection timeout"),
            mock_response,
        ]

        record = create_test_record()
        bot = WeChatBot(config=create_test_config(max_retry=3))

        result = bot._send(
            bot._build_text_message(record),
            record
        )

        assert mock_post.call_count == 2
        assert result.status == SendStatus.SUCCESS

    @patch("src.wechat_bot.requests.post")
    def test_wechat_error_code_not_zero(self, mock_post):
        """测试企业微信返回 errcode 不为 0"""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"errcode": 40003, "errmsg": "invalid party id"}
        mock_post.return_value = mock_response

        record = create_test_record()
        bot = WeChatBot(config=create_test_config(max_retry=3))

        result = bot._send(
            bot._build_text_message(record),
            record
        )

        assert mock_post.call_count == 3  # 会重试
        assert result.status == SendStatus.FAILED
        assert "invalid party id" in result.error_msg


class TestWebhookUrlNotConfigured:
    """测试 Webhook URL 未配置"""

    def test_no_webhook_url(self):
        """测试未配置 webhook URL"""
        record = create_test_record()
        bot = WeChatBot(config=create_test_config(webhook_url=""))
        result = bot.send_text(record)

        assert result.status == SendStatus.FAILED
        assert "未配置" in result.error_msg


class TestMessageIdGeneration:
    """测试消息 ID 生成"""

    def test_message_id_format(self):
        """测试消息 ID 格式"""
        bot = WeChatBot()
        message_id = bot._generate_message_id()

        assert message_id.startswith("handoff_")
        parts = message_id.split("_")
        assert len(parts) >= 3  # handoff_timestamp_random

    def test_message_id_unique(self):
        """测试消息 ID 唯一性"""
        bot = WeChatBot()
        ids = [bot._generate_message_id() for _ in range(100)]

        assert len(ids) == len(set(ids))


class TestBatchSend:
    """测试批量发送"""

    @patch("src.wechat_bot.requests.post")
    def test_batch_send(self, mock_post):
        """测试批量发送"""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"errcode": 0, "errmsg": "ok"}
        mock_post.return_value = mock_response

        records = [
            create_test_record(bed_number="001"),
            create_test_record(bed_number="002"),
            create_test_record(bed_number="003"),
        ]

        bot = WeChatBot(config=create_test_config())
        results = bot.send_batch(records, use_rich_text=False)

        assert len(results) == 3
        assert all(r.status == SendStatus.SUCCESS for r in results)
        assert mock_post.call_count == 3

    @patch("src.wechat_bot.requests.post")
    def test_batch_send_with_progress(self, mock_post):
        """测试带进度的批量发送"""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"errcode": 0, "errmsg": "ok"}
        mock_post.return_value = mock_response

        records = [
            create_test_record(bed_number="001"),
            create_test_record(bed_number="002"),
        ]

        progress_calls = []

        def on_progress(current: int, total: int, status: str):
            progress_calls.append((current, total, status))

        bot = WeChatBot(config=create_test_config())
        results = bot.send_batch(records, use_rich_text=False, on_progress=on_progress)

        assert len(results) == 2
        assert len(progress_calls) == 2
        assert progress_calls[0] == (1, 2, "success")
        assert progress_calls[1] == (2, 2, "success")


class TestTestConnection:
    """测试连接测试"""

    @patch("src.wechat_bot.requests.post")
    def test_test_connection(self, mock_post):
        """测试连接测试功能"""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"errcode": 0, "errmsg": "ok"}
        mock_post.return_value = mock_response

        bot = WeChatBot(config=create_test_config())
        result = bot.test_connection()

        assert result.status == SendStatus.SUCCESS
        assert result.message_id.startswith("handoff_")
        # 验证发送的请求内容包含连接测试关键词
        call_args = mock_post.call_args
        payload = call_args[1]["data"]
        assert "连接测试" in payload


class TestConvenienceFunctions:
    """测试便捷函数"""

    @patch("src.wechat_bot.WeChatBot")
    def test_send_handoff_function(self, mock_bot_class):
        """测试 send_handoff 便捷函数"""
        mock_bot_instance = Mock()
        mock_bot_instance.send_rich_text.return_value = MessageResult(
            status=SendStatus.SUCCESS
        )
        mock_bot_class.return_value = mock_bot_instance

        record = create_test_record()
        result = send_handoff(record, use_rich_text=True)

        mock_bot_instance.send_rich_text.assert_called_once()
        assert result.status == SendStatus.SUCCESS

    @patch("src.wechat_bot.WeChatBot")
    def test_send_batch_handoffs_function(self, mock_bot_class):
        """测试 send_batch_handoffs 便捷函数"""
        mock_bot_instance = Mock()
        mock_bot_instance.send_batch.return_value = [
            MessageResult(status=SendStatus.SUCCESS)
        ]
        mock_bot_class.return_value = mock_bot_instance

        records = [create_test_record()]
        results = send_batch_handoffs(records, use_rich_text=False)

        mock_bot_instance.send_batch.assert_called_once()
        assert len(results) == 1
