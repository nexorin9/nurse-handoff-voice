# -*- coding: utf-8 -*-
"""ASR引擎单元测试"""

import sys
import os

# 添加项目根目录到 sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from pathlib import Path
from src.asr_engine import (
    ASREngine,
    ASRResult,
    MockASREngine,
    WhisperASREngine,
    create_asr_engine,
    list_available_engines,
)


class TestASRResult:
    """测试 ASR 结果数据结构"""

    def test_asr_result_creation(self):
        """测试 ASRResult 创建"""
        result = ASRResult(
            text="测试文本",
            language="zh",
            confidence=0.95,
            duration=1.5,
        )
        assert result.text == "测试文本"
        assert result.language == "zh"
        assert result.confidence == 0.95
        assert result.duration == 1.5
        assert result.timestamp > 0

    def test_asr_result_default_values(self):
        """测试 ASRResult 默认值"""
        result = ASRResult(text="测试")
        assert result.text == "测试"
        assert result.language is None
        assert result.confidence == 1.0
        assert result.duration == 0.0
        assert result.timestamp > 0

    def test_asr_result_timestamp_auto_set(self):
        """测试时间戳自动设置"""
        import time
        before = time.time()
        result = ASRResult(text="测试")
        after = time.time()
        assert before <= result.timestamp <= after


class TestMockASREngine:
    """测试 Mock ASR 引擎"""

    def test_mock_engine_returns_preset_text(self):
        """测试 MockASREngine 返回预设文本"""
        engine = MockASREngine()
        result = engine.transcribe(Path("dummy.wav"))
        assert result.text == "这是预设的交班文本：患者张三，床位12，术后恢复良好，注意监测血压。"
        assert result.language == "zh"
        assert result.confidence == 0.95

    def test_mock_engine_custom_preset(self):
        """测试自定义预设文本"""
        custom_text = "患者李四，床位5号"
        engine = MockASREngine(preset_text=custom_text)
        result = engine.transcribe(Path("dummy.wav"))
        assert result.text == custom_text

    def test_mock_engine_call_count(self):
        """测试调用计数"""
        engine = MockASREngine()
        assert engine.call_count == 0

        engine.transcribe(Path("dummy1.wav"))
        assert engine.call_count == 1

        engine.transcribe(Path("dummy2.wav"))
        assert engine.call_count == 2

    def test_mock_engine_stream_transcribe(self):
        """测试流式识别"""
        engine = MockASREngine(preset_text="流式测试文本")
        result = engine.transcribe_stream([b"chunk1", b"chunk2", b"chunk3"])
        assert result.text == "流式测试文本"
        assert engine.call_count == 1

    def test_mock_engine_is_available(self):
        """测试 Mock 引擎可用性"""
        engine = MockASREngine()
        assert engine.is_available() is True

    def test_mock_engine_get_name(self):
        """测试获取引擎名称"""
        engine = MockASREngine()
        assert engine.get_engine_name() == "mock"

    def test_mock_engine_returns_asr_result_type(self):
        """测试返回类型是 ASRResult"""
        engine = MockASREngine()
        result = engine.transcribe(Path("test.wav"))
        assert isinstance(result, ASRResult)


class TestWhisperASREngine:
    """测试 Whisper ASR 引擎"""

    def test_whisper_engine_initialization(self):
        """测试 Whisper 引擎初始化"""
        engine = WhisperASREngine(
            model_name="base",
            language="zh",
            device="cpu"
        )
        assert engine.model_name == "base"
        assert engine.language == "zh"
        assert engine.device == "cpu"

    def test_whisper_engine_default_values(self):
        """测试 Whisper 引擎默认参数"""
        engine = WhisperASREngine()
        assert engine.model_name == "base"
        assert engine.language == "zh"
        assert engine.device == "cpu"
        assert engine.model_dir == Path.home() / ".cache" / "whisper"

    def test_whisper_engine_is_available_without_model(self):
        """测试 Whisper 可用性检查（不加载模型）"""
        engine = WhisperASREngine()
        # 应该返回 True（如果 whisper 已安装）
        # 或者返回 False（如果 whisper 未安装）
        result = engine.is_available()
        assert isinstance(result, bool)

    def test_whisper_engine_get_name(self):
        """测试获取引擎名称"""
        engine = WhisperASREngine(model_name="small")
        assert engine.get_engine_name() == "whisper-small"

    def test_whisper_engine_not_available_when_whisper_not_installed(self, monkeypatch):
        """测试 whisper 未安装时不可用"""
        import builtins
        original_import = builtins.__import__

        def mock_import(name, *args, **kwargs):
            if name == "whisper":
                raise ImportError("No module named 'whisper'")
            return original_import(name, *args, **kwargs)

        monkeypatch.setattr(builtins, "__import__", mock_import)
        engine = WhisperASREngine()
        assert engine.is_available() is False


class TestEngineSwitching:
    """测试引擎切换"""

    def test_create_mock_engine(self):
        """测试创建 Mock 引擎"""
        engine = create_asr_engine("mock")
        assert isinstance(engine, MockASREngine)
        assert engine.get_engine_name() == "mock"

    def test_create_whisper_engine(self):
        """测试创建 Whisper 引擎"""
        engine = create_asr_engine("whisper")
        assert isinstance(engine, WhisperASREngine)
        assert "whisper" in engine.get_engine_name()

    def test_create_mock_engine_with_kwargs(self):
        """测试使用参数创建 Mock 引擎"""
        engine = create_asr_engine("mock", preset_text="自定义文本")
        assert isinstance(engine, MockASREngine)
        result = engine.transcribe(Path("test.wav"))
        assert result.text == "自定义文本"

    def test_create_whisper_engine_with_kwargs(self):
        """测试使用参数创建 Whisper 引擎"""
        engine = create_asr_engine("whisper", model_name="tiny", language="en")
        assert isinstance(engine, WhisperASREngine)
        assert engine.model_name == "tiny"
        assert engine.language == "en"

    def test_create_unknown_engine_raises_error(self):
        """测试创建未知引擎抛出异常"""
        with pytest.raises(ValueError) as exc_info:
            create_asr_engine("unknown_engine")
        assert "未知的引擎类型" in str(exc_info.value)
        assert "unknown_engine" in str(exc_info.value)

    def test_list_available_engines(self):
        """测试列出可用引擎"""
        engines = list_available_engines()
        assert "mock" in engines
        assert "whisper" in engines
        assert len(engines) >= 2


class TestAudioFormatCompatibility:
    """测试音频格式兼容性"""

    def test_mock_transcribe_accepts_any_path(self):
        """测试 Mock 引擎接受任意路径"""
        engine = MockASREngine()

        # 各种路径格式
        paths = [
            Path("test.wav"),
            Path("recordings/20260427/morning/test.pcm"),
            Path("/absolute/path/to/audio.wav"),
        ]

        for path in paths:
            result = engine.transcribe(path)
            assert isinstance(result, ASRResult)
            assert result.text is not None

    def test_mock_transcribe_various_extensions(self):
        """测试各种音频扩展名"""
        engine = MockASREngine()
        extensions = [".wav", ".pcm", ".mp3", ".flac", ".m4a"]

        for ext in extensions:
            result = engine.transcribe(Path(f"audio{ext}"))
            assert isinstance(result, ASRResult)

    def test_mock_transcribe_stream_with_empty_chunks(self):
        """测试空音频块"""
        engine = MockASREngine()
        result = engine.transcribe_stream([])
        assert isinstance(result, ASRResult)
        assert result.text is not None

    def test_mock_transcribe_stream_with_large_chunks(self):
        """测试大音频块"""
        engine = MockASREngine()
        large_chunk = b'\x00' * 100000
        result = engine.transcribe_stream([large_chunk])
        assert isinstance(result, ASRResult)


class TestShortUtteranceTimeout:
    """测试短句超时处理"""

    def test_mock_engine_short_utterance(self):
        """测试短句识别"""
        engine = MockASREngine(preset_text="好")
        result = engine.transcribe(Path("short.wav"))
        assert isinstance(result, ASRResult)
        assert result.text == "好"

    def test_mock_engine_returns_quickly(self):
        """测试 Mock 引擎快速返回"""
        import time
        engine = MockASREngine()

        start = time.time()
        result = engine.transcribe(Path("test.wav"))
        elapsed = time.time() - start

        # Mock 引擎应该几乎立即返回
        assert elapsed < 0.1
        assert isinstance(result, ASRResult)

    def test_whisper_engine_timeout_not_implemented_in_mock(self):
        """测试 Mock 不实现真实超时（仅返回预设）"""
        engine = MockASREngine()
        # Mock 引擎不进行真实录音，不涉及超时问题
        result = engine.transcribe(Path("test.wav"))
        assert result.duration == 0.5  # 固定的预设 duration

    def test_asr_result_duration_field(self):
        """测试 ASRResult 的 duration 字段"""
        result = ASRResult(
            text="测试",
            duration=2.5
        )
        assert result.duration == 2.5


class TestMultipleEngines:
    """测试多引擎实例"""

    def test_multiple_mock_instances_independent(self):
        """测试多个 Mock 实例相互独立"""
        engine1 = MockASREngine(preset_text="引擎1文本")
        engine2 = MockASREngine(preset_text="引擎2文本")

        result1 = engine1.transcribe(Path("test.wav"))
        result2 = engine2.transcribe(Path("test.wav"))

        assert result1.text == "引擎1文本"
        assert result2.text == "引擎2文本"
        assert engine1.call_count == 1
        assert engine2.call_count == 1

    def test_engine_instances_are_independent(self):
        """测试引擎实例独立性"""
        engine1 = create_asr_engine("mock")
        engine2 = create_asr_engine("mock")

        # 两次调用 engine1
        engine1.transcribe(Path("test.wav"))
        engine1.transcribe(Path("test.wav"))

        # 一次调用 engine2
        engine2.transcribe(Path("test.wav"))

        assert engine1.call_count == 2
        assert engine2.call_count == 1
