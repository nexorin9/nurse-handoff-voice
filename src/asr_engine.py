# -*- coding: utf-8 -*-
"""语音识别引擎抽象模块

提供 ASR 引擎抽象接口，支持切换 Whisper/其他 ASR 后端
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, List
import time


@dataclass
class ASRResult:
    """语音识别结果"""
    text: str
    language: Optional[str] = None
    confidence: float = 1.0
    duration: float = 0.0
    timestamp: float = 0.0

    def __post_init__(self):
        if self.timestamp == 0.0:
            self.timestamp = time.time()


class ASREngine(ABC):
    """ASR 引擎抽象基类"""

    @abstractmethod
    def transcribe(self, audio_path: Path) -> ASRResult:
        """将音频文件转为文本

        Args:
            audio_path: 音频文件路径

        Returns:
            ASRResult: 识别结果
        """
        pass

    @abstractmethod
    def transcribe_stream(self, audio_chunks: List[bytes]) -> ASRResult:
        """流式语音识别

        Args:
            audio_chunks: 音频数据块列表

        Returns:
            ASRResult: 识别结果
        """
        pass

    @abstractmethod
    def is_available(self) -> bool:
        """检查引擎是否可用（模型存在、依赖满足等）"""
        pass

    @abstractmethod
    def get_engine_name(self) -> str:
        """获取引擎名称"""
        pass


class MockASREngine(ASREngine):
    """Mock ASR 引擎，用于测试或无真实 API 场景"""

    def __init__(
        self,
        preset_text: str = "这是预设的交班文本：患者张三，床位12，术后恢复良好，注意监测血压。",
        model_name: str = "mock",  # 兼容参数，但不使用
        language: str = "zh",       # 兼容参数，但不使用
        device: str = "cpu",         # 兼容参数，但不使用
        **kwargs                      # 吸收额外参数
    ):
        self.preset_text = preset_text
        self.call_count = 0

    def transcribe(self, audio_path: Path) -> ASRResult:
        """返回预设文本"""
        self.call_count += 1
        return ASRResult(
            text=self.preset_text,
            language="zh",
            confidence=0.95,
            duration=0.5,
        )

    def transcribe_stream(self, audio_chunks: List[bytes]) -> ASRResult:
        """返回预设文本"""
        self.call_count += 1
        return ASRResult(
            text=self.preset_text,
            language="zh",
            confidence=0.95,
            duration=0.5,
        )

    def is_available(self) -> bool:
        """Mock 引擎始终可用"""
        return True

    def get_engine_name(self) -> str:
        return "mock"


class WhisperASREngine(ASREngine):
    """Whisper ASR 引擎，调用本地 Whisper 模型"""

    def __init__(
        self,
        model_name: str = "base",
        model_dir: Optional[Path] = None,
        language: str = "zh",
        device: str = "cpu",
    ):
        self.model_name = model_name
        self.model_dir = model_dir or Path.home() / ".cache" / "whisper"
        self.language = language
        self.device = device
        self._model = None

    def _load_model(self):
        """延迟加载 Whisper 模型"""
        if self._model is not None:
            return self._model

        try:
            import whisper
            model_path = self.model_dir / f"{self.model_name}.pt"
            if model_path.exists():
                self._model = whisper.load_model(str(model_path), device=self.device)
            else:
                self._model = whisper.load_model(self.model_name, device=self.device)
            return self._model
        except ImportError:
            raise RuntimeError(
                "Whisper 未安装，请运行: pip install openai-whisper"
            )

    def transcribe(self, audio_path: Path) -> ASRResult:
        """转写音频文件"""
        model = self._load_model()
        start_time = time.time()

        result = model.transcribe(
            str(audio_path),
            language=self.language,
            fp16=self.device == "cuda",
        )

        return ASRResult(
            text=result["text"].strip(),
            language=result.get("language", self.language),
            confidence=result.get("confidence", 0.9),
            duration=result.get("duration", 0.0),
            timestamp=start_time,
        )

    def transcribe_stream(self, audio_chunks: List[bytes]) -> ASRResult:
        """流式转写（合并所有块后转写）"""
        # 对于流式处理，简化为合并后转写
        # 实际实现中可以使用更复杂的流式处理
        import tempfile
        import wave

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp_path = Path(tmp.name)
            try:
                # 写入 WAV 头
                with wave.open(str(tmp_path), "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(16000)
                    for chunk in audio_chunks:
                        wf.writeframes(chunk)

                result = self.transcribe(tmp_path)
                return result
            finally:
                if tmp_path.exists():
                    tmp_path.unlink()

    def is_available(self) -> bool:
        """检查 Whisper 是否可用"""
        try:
            import whisper
            return True
        except ImportError:
            return False

    def get_engine_name(self) -> str:
        return f"whisper-{self.model_name}"


# 引擎注册表
_ENGINE_REGISTRY: dict[str, type[ASREngine]] = {
    "mock": MockASREngine,
    "whisper": WhisperASREngine,
}


def create_asr_engine(
    engine_type: str = "mock",
    **kwargs,
) -> ASREngine:
    """创建 ASR 引擎实例

    Args:
        engine_type: 引擎类型 (mock / whisper)
        **kwargs: 引擎特定参数

    Returns:
        ASREngine: ASR 引擎实例
    """
    engine_cls = _ENGINE_REGISTRY.get(engine_type)
    if engine_cls is None:
        available = list(_ENGINE_REGISTRY.keys())
        raise ValueError(
            f"未知的引擎类型: {engine_type}，可用引擎: {available}"
        )

    return engine_cls(**kwargs)


def list_available_engines() -> List[str]:
    """列出所有注册的引擎类型"""
    return list(_ENGINE_REGISTRY.keys())