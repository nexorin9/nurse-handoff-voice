# -*- coding: utf-8 -*-
"""音频输入模块

实现麦克风音频采集、格式转换、噪声检测、短句录制超时控制
"""

import io
import wave
import struct
import time
import threading
from pathlib import Path
from typing import Optional, Callable, Tuple
from dataclasses import dataclass
import logging

logger = logging.getLogger(__name__)


@dataclass
class AudioChunk:
    """音频数据块"""
    data: bytes
    sample_rate: int
    channels: int
    width: int = 2  # 采样宽度（字节）


@dataclass
class RecordingResult:
    """录制结果"""
    audio_data: bytes
    duration: float  # 实际录制时长（秒）
    sample_rate: int
    channels: int
    format: str  # wav / pcm / mp3
    noise_level: float  # 平均噪声级别
    file_path: Optional[Path] = None


class NoiseDetector:
    """噪声级别检测器"""

    def __init__(self, threshold: float = 0.3):
        self.threshold = threshold
        self._energy_history: list = []
        self._max_history = 10

    def calculate_energy(self, audio_data: bytes, sample_width: int = 2) -> float:
        """计算音频能量（归一化到 0-1）"""
        if not audio_data:
            return 0.0

        # 将 bytes 转换为数值
        num_samples = len(audio_data) // sample_width
        if num_samples == 0:
            return 0.0

        try:
            fmt = {1: 'b', 2: 'h', 4: 'i'}[sample_width]
            samples = struct.unpack(f'<{num_samples}{fmt}', audio_data)
        except struct.error:
            return 0.0

        # 计算 RMS
        sum_sq = sum(s * s for s in samples)
        rms = (sum_sq / num_samples) ** 0.5
        # 归一化（假设 16 位采样）
        return min(1.0, rms / 16384)

    def update(self, audio_data: bytes, sample_width: int = 2) -> float:
        """更新噪声级别并返回当前级别"""
        energy = self.calculate_energy(audio_data, sample_width)
        self._energy_history.append(energy)
        if len(self._energy_history) > self._max_history:
            self._energy_history.pop(0)
        return energy

    def get_average_noise(self) -> float:
        """获取平均噪声级别"""
        if not self._energy_history:
            return 0.0
        return sum(self._energy_history) / len(self._energy_history)

    def is_too_noisy(self) -> bool:
        """判断是否噪声过大"""
        return self.get_average_noise() > self.threshold

    def reset(self):
        """重置检测器"""
        self._energy_history.clear()


class AudioFormatConverter:
    """音频格式转换器"""

    @staticmethod
    def pcm_to_wav(pcm_data: bytes, sample_rate: int = 16000, channels: int = 1, sample_width: int = 2) -> bytes:
        """PCM 数据转换为 WAV 格式"""
        buffer = io.BytesIO()
        with wave.open(buffer, 'wb') as wf:
            wf.setnchannels(channels)
            wf.setsampwidth(sample_width)
            wf.setframerate(sample_rate)
            wf.writeframes(pcm_data)
        return buffer.getvalue()

    @staticmethod
    def convert_wav_to_pcm(wav_data: bytes) -> Tuple[bytes, int, int]:
        """WAV 数据转换为 PCM"""
        buffer = io.BytesIO(wav_data)
        with wave.open(buffer, 'rb') as wf:
            sample_rate = wf.getframerate()
            channels = wf.getnchannels()
            sample_width = wf.getsampwidth()
            pcm_data = wf.readframes(wf.getnframes())
        return pcm_data, sample_rate, channels

    @staticmethod
    def get_wav_info(wav_data: bytes) -> Tuple[int, int, int]:
        """获取 WAV 文件信息（采样率、通道数、采样宽度）"""
        buffer = io.BytesIO(wav_data)
        with wave.open(buffer, 'rb') as wf:
            return wf.getframerate(), wf.getnchannels(), wf.getsampwidth()


class AudioRecorder:
    """音频录制器（支持短句录制和超时控制）"""

    def __init__(
        self,
        sample_rate: int = 16000,
        channels: int = 1,
        sample_width: int = 2,
        max_duration: int = 10,
        noise_threshold: float = 0.3
    ):
        self.sample_rate = sample_rate
        self.channels = channels
        self.sample_width = sample_width
        self.max_duration = max_duration
        self.noise_threshold = noise_threshold
        self._noise_detector = NoiseDetector(threshold=noise_threshold)
        self._recording = False
        self._recording_thread: Optional[threading.Thread] = None
        self._audio_buffer = io.BytesIO()
        self._start_time: Optional[float] = None
        self._stop_event = threading.Event()

    def start_recording(self) -> bool:
        """开始录制（使用 pyaudio 或 speech_recognition 的 audio2 模块）"""
        try:
            import pyaudio
            pyaudio_available = True
        except ImportError:
            pyaudio_available = False
            logger.warning("pyaudio 未安装，将使用 Mock 录制")

        if not pyaudio_available:
            # 使用 Mock 录制（返回静音数据）
            self._start_mock_recording()
            return True

        self._recording = True
        self._audio_buffer = io.BytesIO()
        self._stop_event.clear()
        self._noise_detector.reset()

        # 创建 WAV 文件头
        with wave.open(self._audio_buffer, 'wb') as wf:
            wf.setnchannels(self.channels)
            wf.setsampwidth(self.sample_width)
            wf.setframerate(self.sample_rate)

        self._start_time = time.time()

        def _record_thread():
            p = pyaudio.PyAudio()
            try:
                stream = p.open(
                    format=p.get_format_from_width(self.sample_width),
                    channels=self.channels,
                    rate=self.sample_rate,
                    input=True,
                    frames_per_buffer=1024
                )

                while self._recording and not self._stop_event.is_set():
                    elapsed = time.time() - self._start_time
                    if elapsed >= self.max_duration:
                        logger.info(f"达到最大录制时长 {self.max_duration} 秒，自动停止")
                        break

                    try:
                        data = stream.read(1024, exception_on_overflow=False)
                    except Exception:
                        break

                    # 检测噪声
                    self._noise_detector.update(data, self.sample_width)

                    # 写入缓冲区
                    with wave.open(self._audio_buffer, 'ab') as wf:
                        wf.writeframes(data)

                    # 检查噪声状态
                    if self._noise_detector.is_too_noisy():
                        logger.debug("检测到高噪声环境")

            finally:
                stream.stop_stream()
                stream.close()
                p.terminate()

        self._recording_thread = threading.Thread(target=_record_thread, daemon=True)
        self._recording_thread.start()
        return True

    def _start_mock_recording(self):
        """启动 Mock 录制（用于测试）"""
        self._recording = True
        self._audio_buffer = io.BytesIO()
        self._stop_event.clear()
        self._noise_detector.reset()
        self._start_time = time.time()

        # 生成静音 WAV 数据
        with wave.open(self._audio_buffer, 'wb') as wf:
            wf.setnchannels(self.channels)
            wf.setsampwidth(self.sample_width)
            wf.setframerate(self.sample_rate)

            # 生成 max_duration 秒的静音数据
            silent_frames = self.sample_rate * self.max_duration
            silent_data = b'\x00\x00' * silent_frames  # 16-bit silence
            wf.writeframes(silent_data)

        self._recording = False

    def stop_recording(self) -> Optional[RecordingResult]:
        """停止录制并返回结果"""
        self._recording = False

        if self._recording_thread and self._recording_thread.is_alive():
            self._recording_thread.join(timeout=1.0)

        duration = time.time() - self._start_time if self._start_time else 0.0

        # 获取音频数据
        audio_data = self._audio_buffer.getvalue()

        # 如果是有效的 WAV 数据，去掉 WAV 头获取原始 PCM
        if audio_data[:4] == b'RIFF':
            pcm_data, sr, ch = AudioFormatConverter.convert_wav_to_pcm(audio_data)
            wav_data = audio_data
        else:
            pcm_data = audio_data
            sr = self.sample_rate
            ch = self.channels
            wav_data = AudioFormatConverter.pcm_to_wav(pcm_data, sr, ch, self.sample_width)

        return RecordingResult(
            audio_data=wav_data,
            duration=min(duration, self.max_duration),
            sample_rate=sr,
            channels=ch,
            format="wav",
            noise_level=self._noise_detector.get_average_noise()
        )

    def is_recording(self) -> bool:
        """检查是否正在录制"""
        return self._recording

    def cancel(self):
        """取消录制"""
        self._stop_event.set()
        self._recording = False

    def get_noise_level(self) -> float:
        """获取当前噪声级别"""
        return self._noise_detector.get_average_noise()


def record_audio(
    sample_rate: int = 16000,
    channels: int = 1,
    max_duration: int = 10,
    noise_threshold: float = 0.3,
    format: str = "wav"
) -> Optional[RecordingResult]:
    """便捷函数：录制一段音频

    Args:
        sample_rate: 采样率
        channels: 通道数
        max_duration: 最大录制时长（秒）
        noise_threshold: 噪声阈值
        format: 输出格式 (wav/pcm)

    Returns:
        RecordingResult 或 None（如果录制失败）
    """
    recorder = AudioRecorder(
        sample_rate=sample_rate,
        channels=channels,
        max_duration=max_duration,
        noise_threshold=noise_threshold
    )

    if not recorder.start_recording():
        return None

    # 等待录制完成（可以在这里添加用户交互）
    time.sleep(max_duration)

    result = recorder.stop_recording()
    if result and format == "pcm":
        pcm_data, sr, ch = AudioFormatConverter.convert_wav_to_pcm(result.audio_data)
        result.audio_data = pcm_data
        result.format = "pcm"

    return result


def save_audio(audio_data: bytes, file_path: Path, format: str = "wav") -> bool:
    """保存音频数据到文件

    Args:
        audio_data: 音频数据（WAV 格式）
        file_path: 保存路径
        format: 音频格式

    Returns:
        是否保存成功
    """
    try:
        if format == "wav":
            # audio_data 已经是 WAV 格式，直接写入
            with open(file_path, 'wb') as f:
                f.write(audio_data)
        elif format == "pcm":
            # 需要添加 WAV 头
            wav_data = AudioFormatConverter.pcm_to_wav(audio_data)
            with open(file_path, 'wb') as f:
                f.write(wav_data)
        else:
            logger.error(f"不支持的音频格式: {format}")
            return False
        return True
    except Exception as e:
        logger.error(f"保存音频失败: {e}")
        return False


def load_audio(file_path: Path) -> Tuple[Optional[bytes], int, int]:
    """从文件加载音频数据

    Returns:
        (audio_data, sample_rate, channels) 或 (None, 0, 0)
    """
    try:
        with open(file_path, 'rb') as f:
            data = f.read()

        if data[:4] == b'RIFF':
            sr, ch, _ = AudioFormatConverter.get_wav_info(data)
            return data, sr, ch
        else:
            # 假设是 PCM，添加 WAV 头
            wav_data = AudioFormatConverter.pcm_to_wav(data)
            return wav_data, 16000, 1
    except Exception as e:
        logger.error(f"加载音频失败: {e}")
        return None, 0, 0


def get_available_audio_devices() -> list:
    """获取可用的音频输入设备列表"""
    try:
        import pyaudio
        p = pyaudio.PyAudio()
        devices = []
        for i in range(p.get_device_count()):
            info = p.get_device_info_by_index(i)
            if info['maxInputChannels'] > 0:
                devices.append({
                    'index': i,
                    'name': info['name'],
                    'channels': info['maxInputChannels'],
                    'sample_rate': int(info['defaultSampleRate'])
                })
        p.terminate()
        return devices
    except ImportError:
        logger.warning("pyaudio 未安装，无法枚举设备")
        return []
