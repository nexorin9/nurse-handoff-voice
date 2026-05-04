# -*- coding: utf-8 -*-
"""集成测试：完整流程

测试完整流程（录制→识别→确认→发送/撤销），使用 MockASREngine
"""

import sys
import os
import time
import json
import tempfile
from pathlib import Path
from datetime import datetime
from unittest.mock import Mock, patch, MagicMock
from http.server import HTTPServer, BaseHTTPRequestHandler
import threading

# 添加项目根目录到 sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from src.state_machine import StateMachine, State
from src.asr_engine import MockASREngine, ASRResult
from src.text_structurer import TextStructurer, Shift
from src.wechat_bot import WeChatBot, HandoffRecord, SendStatus
from src.audio_storage import AudioStorageManager, Shift as StorageShift
from src.exporter import ExportManager, JSONExporter, TextExporter


class MockWeChatHandler(BaseHTTPRequestHandler):
    """Mock 企业微信 Webhook 请求处理器"""

    received_messages = []
    should_fail = False
    response_errcode = 0

    def do_POST(self):
        """处理 POST 请求"""
        if self.should_fail:
            self.send_response(500)
            self.end_headers()
            self.wfile.write(b"Internal Server Error")
            return

        content_length = int(self.headers.get('Content-Length', 0))
        post_data = self.rfile.read(content_length)

        MockWeChatHandler.received_messages.append(post_data)

        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()

        response = {"errcode": self.response_errcode, "errmsg": "ok"}
        self.wfile.write(json.dumps(response).encode())

    def log_message(self, format, *args):
        """抑制日志输出"""
        pass


class TestCompleteSuccessFlow:
    """测试完整成功流程"""

    def setup_method(self):
        """每个测试方法前的设置"""
        self.mock_asr = MockASREngine(
            preset_text="床12床号，患者张三，术后恢复良好，注意监测血压，早班交班"
        )
        self.structurer = TextStructurer()
        self.storage = AudioStorageManager(
            base_dir=tempfile.mkdtemp(),
            retention_days=7
        )

    def test_complete_flow_recording_to_confirmation(self):
        """测试完整流程：录音 → 识别 → 确认"""
        # 1. 状态机从 Idle 开始
        sm = StateMachine(timeout_seconds=30)

        assert sm.is_idle
        assert not sm.can_confirm
        assert not sm.can_cancel

        # 2. 开始录音 Idle → Listening
        sm.start_listening()
        assert sm.is_listening
        assert sm.previous_state == State.IDLE

        # 3. 停止录音 Listening → Confirming
        sm.stop_listening()
        assert sm.is_confirming
        assert sm.previous_state == State.LISTENING

        # 4. 此时可以确认或撤销
        assert sm.can_confirm
        assert sm.can_cancel

        # 5. 使用 MockASR 进行语音识别
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            audio_path = Path(f.name)
            f.write(b"RIFF" + b"\x00" * 100)  # 模拟 WAV 文件头

        try:
            asr_result = self.mock_asr.transcribe(audio_path)
            assert asr_result is not None
            assert len(asr_result.text) > 0
        finally:
            audio_path.unlink()

        # 6. 文本结构化
        record = self.structurer.parse(asr_result.text)
        assert record.raw_text == asr_result.text
        assert record.patient_bed == "12"

        # 7. 确认交班记录 Confirming → Confirmed
        sm.confirm()
        assert sm.is_confirmed
        assert sm.previous_state == State.CONFIRMING

        # 8. 重置到空闲状态
        sm.reset()
        assert sm.is_idle

    def test_complete_flow_with_storage(self):
        """测试完整流程带存储：录音 → 存储 → 识别 → 确认 → 发送"""
        # 1. 模拟录音数据
        audio_data = b"RIFF" + b"\x00" * 1000
        shift = StorageShift.MORNING
        date = datetime.now()

        # 2. 保存录音
        file_path, file_info = self.storage.save_audio(
            audio_data=audio_data,
            shift=shift,
            date=date,
            duration=5.0
        )

        assert file_path.exists()
        assert file_info.shift == shift

        # 3. 从存储读取并识别
        asr_result = self.mock_asr.transcribe(file_path)
        assert asr_result is not None

        # 4. 结构化
        record = self.structurer.parse(asr_result.text)
        assert record.patient_bed == "12"

        # 5. 状态机流程
        sm = StateMachine()
        sm.start_listening()
        sm.stop_listening()
        sm.confirm()

        assert sm.is_confirmed

        # 6. 重置
        sm.reset()
        assert sm.is_idle

    def test_complete_flow_save_multiple_records(self):
        """测试保存多条记录"""
        records = []

        for i in range(3):
            audio_data = f"RIFF_RECORD_{i}".encode() + b"\x00" * 100
            file_path, file_info = self.storage.save_audio(
                audio_data=audio_data,
                shift=StorageShift.MORNING if i % 3 == 0 else StorageShift.AFTERNOON,
                date=datetime.now()
            )

            asr_result = self.mock_asr.transcribe(file_path)
            record = self.structurer.parse(asr_result.text)
            records.append(record.to_dict())

        assert len(records) == 3
        assert all(r.get("raw_text") for r in records)


class TestUndoRerecordFlow:
    """测试撤销重录流程"""

    def setup_method(self):
        self.mock_asr = MockASREngine(
            preset_text="床15床号，患者李四，夜间注意观察，早班交班"
        )
        self.structurer = TextStructurer()
        self.storage = AudioStorageManager(
            base_dir=tempfile.mkdtemp(),
            retention_days=7
        )

    def test_undo_and_rerecord(self):
        """测试撤销后重新录音"""
        # 1. 初始录音流程
        sm = StateMachine(timeout_seconds=30)
        sm.start_listening()
        sm.stop_listening()

        assert sm.is_confirming
        assert sm.can_undo

        # 2. 撤销 Confirming → Listening
        sm.undo()
        assert sm.is_listening
        assert sm.previous_state == State.CONFIRMING

        # 3. 重新停止录音
        sm.stop_listening()
        assert sm.is_confirming

        # 4. 确认
        sm.confirm()
        assert sm.is_confirmed

    def test_undo_multiple_times_prevented(self):
        """测试多次撤销被阻止"""
        sm = StateMachine()
        sm.start_listening()
        sm.stop_listening()

        # 第一次撤销
        sm.undo()
        assert sm.is_listening

        # 无法再次撤销（状态不是 Confirming）
        assert not sm.can_undo

        with pytest.raises(Exception):  # InvalidTransitionError
            sm.undo()

    def test_cancel_during_confirming(self):
        """测试确认阶段取消"""
        sm = StateMachine()
        sm.start_listening()
        sm.stop_listening()

        assert sm.is_confirming

        # 取消
        sm.cancel()
        assert sm.is_cancelled

        # 可以重置
        sm.reset()
        assert sm.is_idle

    def test_cancel_during_listening(self):
        """测试录音阶段取消"""
        sm = StateMachine()
        sm.start_listening()

        assert sm.is_listening

        # 录音阶段直接取消
        sm.cancel()
        assert sm.is_cancelled

        # 重置
        sm.reset()
        assert sm.is_idle

    def test_rerecord_after_cancel(self):
        """测试取消后重新录音"""
        sm = StateMachine()

        # 第一次录音并取消
        sm.start_listening()
        sm.cancel()
        sm.reset()

        # 第二次录音
        sm.start_listening()
        sm.stop_listening()
        sm.confirm()

        assert sm.is_confirmed


class TestTimeoutCancelFlow:
    """测试超时取消流程"""

    def test_timeout_auto_cancel(self):
        """测试超时自动取消"""
        sm = StateMachine(timeout_seconds=1)

        sm.start_listening()
        sm.stop_listening()

        assert sm.is_confirming
        assert not sm.is_timed_out

        # 等待超时
        time.sleep(1.1)

        assert sm.is_timed_out

        # check_timeout 触发取消
        result = sm.check_timeout()
        assert result is True
        assert sm.is_cancelled

    def test_timeout_in_confirming_only(self):
        """测试只有确认状态会超时"""
        sm = StateMachine(timeout_seconds=1)

        # Idle 状态不计时
        time.sleep(1.5)
        assert not sm.is_timed_out

        # Listening 状态不计时
        sm.start_listening()
        time.sleep(1.5)
        assert not sm.is_timed_out

        # Confirming 状态才计时
        sm.stop_listening()
        assert sm.is_confirming

        time.sleep(1.1)
        assert sm.is_timed_out

    def test_reset_after_timeout(self):
        """测试超时后重置"""
        sm = StateMachine(timeout_seconds=1)

        sm.start_listening()
        sm.stop_listening()

        time.sleep(1.1)
        sm.check_timeout()

        assert sm.is_cancelled

        # 超时后可以重置
        sm.reset()
        assert sm.is_idle

        # 重新开始流程
        sm.start_listening()
        sm.stop_listening()
        sm.confirm()

        assert sm.is_confirmed

    def test_no_timeout_within_window(self):
        """测试在超时窗口内确认不会取消"""
        sm = StateMachine(timeout_seconds=30)

        sm.start_listening()
        sm.stop_listening()

        # 短暂等待
        time.sleep(0.5)

        assert not sm.is_timed_out

        # 确认
        sm.confirm()
        assert sm.is_confirmed

        # 超时检查不应改变状态
        result = sm.check_timeout()
        assert result is False
        assert sm.is_confirmed


class TestExportFlow:
    """测试导出功能"""

    def setup_method(self):
        self.storage = AudioStorageManager(
            base_dir=tempfile.mkdtemp(),
            retention_days=7
        )

    def test_export_single_record_json(self):
        """测试导出单条记录为 JSON"""
        record = {
            "patient_bed": "12",
            "patient_name": "张三",
            "shift": "morning",
            "nursing_focus": "术后恢复良好",
            "precautions": "注意监测血压",
            "raw_text": "床12床号，患者张三，术后恢复良好，注意监测血压，早班交班",
            "created_at": time.time()
        }

        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "test.json"

            exporter = JSONExporter()
            exporter.export([record], output_path)

            assert output_path.exists()

            with open(output_path, 'r', encoding='utf-8') as f:
                data = json.load(f)

            assert data["record_count"] == 1
            assert data["records"][0]["patient_bed"] == "12"

    def test_export_single_record_text(self):
        """测试导出单条记录为文本"""
        record = {
            "patient_bed": "15",
            "patient_name": "李四",
            "shift": "afternoon",
            "nursing_focus": "夜间注意观察",
            "precautions": "防止跌倒",
            "raw_text": "床15床号，患者李四，夜间注意观察，防止跌倒",
            "created_at": time.time()
        }

        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "test.txt"

            exporter = TextExporter()
            exporter.export([record], output_path)

            assert output_path.exists()

            content = output_path.read_text(encoding='utf-8')
            assert "床号：15" in content
            assert "李四" in content
            assert "夜间注意观察" in content

    def test_export_multiple_formats(self):
        """测试批量导出多种格式"""
        records = [
            {
                "patient_bed": f"{10+i}",
                "shift": "morning",
                "nursing_focus": f"护理重点{i}",
                "precautions": f"注意事项{i}",
                "raw_text": f"原始文本{i}",
                "created_at": time.time()
            }
            for i in range(3)
        ]

        with tempfile.TemporaryDirectory() as tmpdir:
            batch_exporter = ExportManager(output_dir=Path(tmpdir))

            results = batch_exporter.export_all(records, formats=["json", "txt"])

            assert "json" in results
            assert "txt" in results

            assert results["json"].exists()
            assert results["txt"].exists()

    def test_export_with_structured_records(self):
        """测试导出从结构化器生成的记录"""
        structurer = TextStructurer()
        raw_text = "床18床号，患者王五，病情稳定，注意按时翻身，早班交班"

        record = structurer.parse(raw_text)
        record_dict = record.to_dict()

        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "structured.json"

            exporter = JSONExporter()
            exporter.export([record_dict], output_path)

            assert output_path.exists()

            with open(output_path, 'r', encoding='utf-8') as f:
                data = json.load(f)

            assert data["records"][0]["patient_bed"] == "18"
            assert data["records"][0]["nursing_focus"] != ""


class TestMockWeChatBot:
    """测试企业微信机器人（使用 unittest.mock）"""

    def setup_method(self):
        """每个测试方法前的设置"""
        self.mock_asr = MockASREngine()
        self.structurer = TextStructurer()
        from src.config import WeChatConfig
        self.config = WeChatConfig(
            webhook_url="https://mock.wechat.bot/webhook",
            timeout=5,
            max_retry=1
        )

    def test_send_message_success(self):
        """测试发送消息成功（使用 mock）"""
        from unittest.mock import patch, MagicMock
        import requests

        # Mock requests.post 返回成功响应
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"errcode": 0, "errmsg": "ok"}

        with patch.object(requests, 'post', return_value=mock_response) as mock_post:
            bot = WeChatBot(config=self.config)

            record = HandoffRecord(
                shift="morning",
                shift_label="早班",
                timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                bed_number="12",
                patient_focus="术后恢复良好",
                attention="注意监测血压",
                nurse="张三",
                raw_text="床12床号..."
            )

            result = bot.send_text(record)

            assert result.status == SendStatus.SUCCESS
            assert mock_post.called
            assert mock_post.call_count == 1

    def test_send_message_failure(self):
        """测试发送消息失败（使用 mock）"""
        from unittest.mock import patch, MagicMock
        import requests

        # Mock requests.post 返回失败响应
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"errcode": 40003, "errmsg": "invalid webhook url"}

        with patch.object(requests, 'post', return_value=mock_response) as mock_post:
            bot = WeChatBot(config=self.config)

            record = HandoffRecord(
                shift="morning",
                shift_label="早班",
                timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                bed_number="12",
                patient_focus="术后恢复良好",
                attention="注意监测血压",
                nurse="张三",
                raw_text="床12床号..."
            )

            result = bot.send_text(record)

            assert result.status == SendStatus.FAILED
            assert "invalid webhook url" in result.error_msg

    def test_send_message_timeout(self):
        """测试发送消息超时（使用 mock）"""
        from unittest.mock import patch, MagicMock
        import requests

        # Mock requests.post 抛出超时异常
        with patch.object(requests, 'post', side_effect=requests.Timeout("Connection timeout")):
            bot = WeChatBot(config=self.config)

            record = HandoffRecord(
                shift="morning",
                shift_label="早班",
                timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                bed_number="12",
                patient_focus="术后恢复良好",
                attention="注意监测血压",
                nurse="张三",
                raw_text="床12床号..."
            )

            result = bot.send_text(record)

            # 注意：wechat_bot 在重试结束后会将 TIMEOUT 覆盖为 FAILED
            assert result.status == SendStatus.FAILED
            assert "超时" in result.error_msg

    def test_batch_send(self):
        """测试批量发送（使用 mock）"""
        from unittest.mock import patch, MagicMock
        import requests

        # Mock requests.post 返回成功响应
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"errcode": 0, "errmsg": "ok"}

        with patch.object(requests, 'post', return_value=mock_response) as mock_post:
            bot = WeChatBot(config=self.config)

            records = [
                HandoffRecord(
                    shift="morning",
                    shift_label="早班",
                    timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    bed_number=f"{10+i}",
                    patient_focus=f"护理重点{i}",
                    attention="注意",
                    nurse="张三",
                    raw_text=f"原始文本{i}"
                )
                for i in range(2)
            ]

            # 使用 self.config 重新创建 bot
            bot = WeChatBot(config=self.config)
            results = bot.send_batch(records)

            assert len(results) == 2
            assert all(r.status == SendStatus.SUCCESS for r in results)
            assert mock_post.call_count == 2

    def test_webhook_not_configured(self):
        """测试 webhook 未配置"""
        from src.config import WeChatConfig
        from src.wechat_bot import HandoffRecord

        config = WeChatConfig(
            webhook_url="",  # 空 URL
            timeout=5,
            max_retry=1
        )

        bot = WeChatBot(config=config)

        record = HandoffRecord(
            shift="morning",
            shift_label="早班",
            timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            bed_number="12",
            patient_focus="术后恢复良好",
            attention="注意监测血压",
            nurse="张三",
            raw_text="床12床号..."
        )

        result = bot.send_text(record)

        assert result.status == SendStatus.FAILED
        assert "未配置" in result.error_msg


class TestEndToEndIntegration:
    """端到端集成测试"""

    def setup_method(self):
        """每个测试方法前的设置"""
        self.mock_asr = MockASREngine(
            preset_text="床20床号，患者赵六，病情稳定，注意观察生命体征，早班交班"
        )
        self.structurer = TextStructurer()
        self.storage = AudioStorageManager(
            base_dir=tempfile.mkdtemp(),
            retention_days=7
        )

    def test_full_workflow_record_to_export(self):
        """完整工作流：录音 → 识别 → 结构化 → 确认 → 导出"""
        # 1. 模拟录音
        audio_data = b"RIFF" + b"\x00" * 1000
        file_path, file_info = self.storage.save_audio(
            audio_data=audio_data,
            shift=StorageShift.MORNING,
            date=datetime.now(),
            duration=5.0
        )

        # 2. 语音识别
        asr_result = self.mock_asr.transcribe(file_path)
        assert asr_result is not None
        assert len(asr_result.text) > 0

        # 3. 文本结构化
        record = self.structurer.parse(asr_result.text)
        assert record.patient_bed == "20"
        assert record.nursing_focus != ""

        # 4. 状态机流程
        sm = StateMachine()
        sm.start_listening()
        sm.stop_listening()
        sm.confirm()

        assert sm.is_confirmed

        # 5. 重置
        sm.reset()

        # 6. 导出
        record_dict = record.to_dict()

        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "handoff.json"

            exporter = JSONExporter()
            exporter.export([record_dict], output_path)

            assert output_path.exists()

            with open(output_path, 'r', encoding='utf-8') as f:
                data = json.load(f)

            assert data["record_count"] == 1
            assert data["records"][0]["patient_bed"] == "20"

    def test_workflow_with_undo_and_rerecord(self):
        """带撤销的工作流"""
        # 第一次录音识别
        audio_data1 = b"RIFF" + b"\x00" * 500
        file_path1, _ = self.storage.save_audio(
            audio_data=audio_data1,
            shift=StorageShift.MORNING,
            date=datetime.now()
        )

        asr_result1 = self.mock_asr.transcribe(file_path1)
        record1 = self.structurer.parse(asr_result1.text)

        # 状态机流程
        sm = StateMachine(timeout_seconds=30)
        sm.start_listening()
        sm.stop_listening()

        # 撤销
        sm.undo()
        assert sm.is_listening

        # 重新录音
        sm.stop_listening()

        # 确认
        sm.confirm()
        assert sm.is_confirmed

    def test_workflow_export_multiple_shifts(self):
        """多班次工作流导出"""
        shifts_data = [
            ("morning", "早班", "床10", "护理重点1"),
            ("afternoon", "中班", "床15", "护理重点2"),
            ("night", "夜班", "床20", "护理重点3"),
        ]

        all_records = []

        for shift, label, bed, focus in shifts_data:
            audio_data = f"RIFF_{shift}".encode() + b"\x00" * 500
            file_path, _ = self.storage.save_audio(
                audio_data=audio_data,
                shift=shift,
                date=datetime.now()
            )

            asr_result = self.mock_asr.transcribe(file_path)
            record = self.structurer.parse(
                f"床{bed.replace('床','')}床号，{focus}，{label}交班"
            )
            all_records.append(record.to_dict())

        # 导出全部
        with tempfile.TemporaryDirectory() as tmpdir:
            batch_exporter = ExportManager(output_dir=Path(tmpdir))
            results = batch_exporter.export_all(all_records)

            assert "json" in results
            assert "txt" in results
            assert "csv" in results

    def test_concurrent_recordings_not_interfere(self):
        """测试并发录音不互相干扰"""
        # 创建两个独立的状态机
        sm1 = StateMachine()
        sm2 = StateMachine()

        # 独立流程
        sm1.start_listening()
        sm1.stop_listening()
        sm1.confirm()

        sm2.start_listening()
        sm2.stop_listening()
        sm2.confirm()

        # 互相独立
        assert sm1.is_confirmed
        assert sm2.is_confirmed

        # 重置一个，不影响另一个
        sm1.reset()
        assert sm1.is_idle
        assert sm2.is_confirmed


if __name__ == "__main__":
    pytest.main([__file__, "-v"])