# -*- coding: utf-8 -*-
"""音频回放模块

实现录音回放功能，支持CLI和Web界面
"""

import io
import wave
import time
import logging
from pathlib import Path
from typing import Optional
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class PlaybackResult:
    """回放结果"""
    success: bool
    duration: float = 0.0
    error_msg: str = ""


class AudioPlayer:
    """音频回放器

    支持 WAV 格式音频回放，使用 pygame 或 winsound
    """

    def __init__(self, max_playback_count: int = 3):
        """
        Args:
            max_playback_count: 最大回放次数限制
        """
        self.max_playback_count = max_playback_count
        self._playback_count = 0
        self._is_playing = False
        self._pygame_available = False
        self._winsound_available = False

        # 检测可用的播放库
        self._check_availability()

    def _check_availability(self):
        """检测可用的音频播放库"""
        try:
            import pygame
            pygame.mixer.init()
            self._pygame_available = True
            logger.info("使用 pygame 进行音频回放")
        except ImportError:
            self._pygame_available = False
            logger.warning("pygame 未安装")

        try:
            import winsound
            self._winsound_available = True
            logger.info("winsound 可用")
        except ImportError:
            self._winsound_available = False

    @property
    def is_playing(self) -> bool:
        """是否正在播放"""
        return self._is_playing

    @property
    def playback_count(self) -> int:
        """当前回放次数"""
        return self._playback_count

    @property
    def can_play(self) -> bool:
        """是否可以继续回放"""
        return self._playback_count < self.max_playback_count

    def reset_count(self):
        """重置回放计数"""
        self._playback_count = 0

    def get_wav_duration(self, wav_data: bytes) -> float:
        """获取 WAV 文件时长（秒）"""
        try:
            buffer = io.BytesIO(wav_data)
            with wave.open(buffer, 'rb') as wf:
                frames = wf.getnframes()
                rate = wf.getframerate()
                return frames / float(rate)
        except Exception as e:
            logger.error(f"获取音频时长失败: {e}")
            return 0.0

    def play_bytes(self, wav_data: bytes) -> PlaybackResult:
        """播放字节数据

        Args:
            wav_data: WAV 格式音频数据

        Returns:
            PlaybackResult
        """
        if self._is_playing:
            return PlaybackResult(success=False, error_msg="正在播放中")

        if not self.can_play:
            return PlaybackResult(
                success=False,
                error_msg=f"已达最大回放次数 ({self.max_playback_count}次)"
            )

        duration = self.get_wav_duration(wav_data)

        try:
            self._is_playing = True
            self._playback_count += 1

            if self._pygame_available:
                return self._play_with_pygame(wav_data, duration)
            elif self._winsound_available:
                return self._play_with_winsound(wav_data, duration)
            else:
                # 无可用库时，静默成功（不阻塞流程）
                logger.warning("无可用音频播放库，跳过回放")
                time.sleep(min(duration, 0.5))  # 模拟等待
                return PlaybackResult(success=True, duration=duration)

        except Exception as e:
            logger.error(f"音频回放失败: {e}")
            return PlaybackResult(success=False, error_msg=str(e))
        finally:
            self._is_playing = False

    def _play_with_pygame(self, wav_data: bytes, duration: float) -> PlaybackResult:
        """使用 pygame 播放音频"""
        import pygame

        try:
            # 将 WAV 数据加载到 pygame
            buffer = io.BytesIO(wav_data)
            pygame.mixer.init(frequency=16000, size=-16, channels=1)
            sound = pygame.mixer.Sound(buffer=buffer)
            sound.play()

            # 等待播放完成
            clock = pygame.time.Clock()
            while sound.get_num_channels() > 0:
                clock.tick(30)

            return PlaybackResult(success=True, duration=duration)
        except Exception as e:
            logger.error(f"pygame 播放失败: {e}")
            return PlaybackResult(success=False, error_msg=str(e))

    def _play_with_winsound(self, wav_data: bytes, duration: float) -> PlaybackResult:
        """使用 winsound 播放音频（仅支持 WAV）"""
        import winsound
        import tempfile
        import os

        try:
            # winsound 需要文件路径，创建临时文件
            with tempfile.NamedTemporaryFile(delete=False, suffix='.wav') as tmp:
                tmp.write(wav_data)
                tmp_path = tmp.name

            try:
                winsound.PlaySound(tmp_path, winsound.SND_FILENAME)
                # winsound 是同步的，播放完成后才返回
                return PlaybackResult(success=True, duration=duration)
            finally:
                # 清理临时文件
                try:
                    os.unlink(tmp_path)
                except Exception:
                    pass

        except Exception as e:
            logger.error(f"winsound 播放失败: {e}")
            return PlaybackResult(success=False, error_msg=str(e))

    def play_file(self, file_path: Path) -> PlaybackResult:
        """播放音频文件

        Args:
            file_path: 音频文件路径

        Returns:
            PlaybackResult
        """
        try:
            with open(file_path, 'rb') as f:
                wav_data = f.read()
            return self.play_bytes(wav_data)
        except Exception as e:
            logger.error(f"读取音频文件失败: {e}")
            return PlaybackResult(success=False, error_msg=str(e))

    def stop(self):
        """停止播放"""
        if self._pygame_available:
            import pygame
            pygame.mixer.stop()
        self._is_playing = False


class MockAudioPlayer:
    """Mock 音频播放器（用于测试）"""

    def __init__(self, max_playback_count: int = 3):
        self.max_playback_count = max_playback_count
        self._playback_count = 0
        self._is_playing = False

    @property
    def is_playing(self) -> bool:
        return self._is_playing

    @property
    def playback_count(self) -> int:
        return self._playback_count

    @property
    def can_play(self) -> bool:
        return self._playback_count < self.max_playback_count

    def reset_count(self):
        self._playback_count = 0

    def play_bytes(self, wav_data: bytes) -> PlaybackResult:
        if not self.can_play:
            return PlaybackResult(
                success=False,
                error_msg=f"已达最大回放次数 ({self.max_playback_count}次)"
            )

        self._playback_count += 1
        self._is_playing = True
        time.sleep(0.1)  # 模拟播放
        self._is_playing = False

        duration = self.get_wav_duration(wav_data) if wav_data else 0.5
        return PlaybackResult(success=True, duration=duration)

    def play_file(self, file_path: Path) -> PlaybackResult:
        return self.play_bytes(b'')

    def get_wav_duration(self, wav_data: bytes) -> float:
        try:
            buffer = io.BytesIO(wav_data)
            with wave.open(buffer, 'rb') as wf:
                frames = wf.getnframes()
                rate = wf.getframerate()
                return frames / float(rate)
        except Exception:
            return 1.0

    def stop(self):
        self._is_playing = False


def create_audio_player(use_mock: bool = False, max_playback_count: int = 3) -> AudioPlayer:
    """创建音频播放器

    Args:
        use_mock: 是否使用 Mock 播放器
        max_playback_count: 最大回放次数

    Returns:
        AudioPlayer 或 MockAudioPlayer
    """
    if use_mock:
        return MockAudioPlayer(max_playback_count=max_playback_count)
    return AudioPlayer(max_playback_count=max_playback_count)