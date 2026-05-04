# -*- coding: utf-8 -*-
"""CLI 主交互界面模块

实现主 CLI 交互流程：启动监听 → 语音输入 → 确认条 → 发送/撤销
使用简单文本界面，兼容 Windows
"""

import sys
import time
import threading
from pathlib import Path
from typing import Optional, Callable

# 添加项目根目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.state_machine import StateMachine, State
from src.audio_input import AudioRecorder, RecordingResult
from src.asr_engine import create_asr_engine, ASRResult
from src.text_structurer import TextStructurer, HandoffRecord, Shift
from src.wechat_bot import WeChatBot, HandoffRecord as WeChatRecord
from src.config import get_config
from src.audio_visualizer import CLIVolumeVisualizer, NoiseLevel
from src.audio_player import create_audio_player, PlaybackResult


class CLIConfirmBar:
    """确认条界面

    显示识别结果，提供确认/撤销/取消/回放选项
    支持超时自动取消和录音回放
    """

    def __init__(self, timeout_seconds: int = 30, audio_player=None, max_playback: int = 3):
        self.timeout_seconds = timeout_seconds
        self._start_time: Optional[float] = None
        self._cancelled = False
        self.audio_player = audio_player
        self.max_playback = max_playback
        self._playback_count = 0

    def set_audio_player(self, audio_player):
        """设置音频播放器"""
        self.audio_player = audio_player

    def display(self, text: str, asr_result: Optional[ASRResult] = None,
                audio_data: Optional[bytes] = None) -> str:
        """显示确认条界面

        Args:
            text: 识别结果的文本
            asr_result: ASR 结果（可选）
            audio_data: 音频数据（可选，用于回放）

        Returns:
            用户选择的操作: 'confirm' / 'undo' / 'cancel' / 'playback'
        """
        self._cancelled = False
        self._start_time = time.time()
        self._playback_count = 0
        if self.audio_player:
            self.audio_player.reset_count()

        # 显示识别结果
        self._print_header()
        print(f"\n  📝 识别结果：")
        print(f"  {'─' * 40}")

        # 格式化显示识别文本
        lines = text.split('\n')
        for line in lines:
            if len(line) > 38:
                # 自动换行
                for i in range(0, len(line), 38):
                    print(f"  │ {line[i:i+38]}")
            else:
                print(f"  │ {line}")

        print(f"  {'─' * 40}")

        if asr_result:
            confidence = asr_result.confidence * 100
            duration = asr_result.duration
            print(f"  │ 置信度: {confidence:.1f}%  |  时长: {duration:.1f}秒")
            print(f"  {'─' * 40}")

        # 显示倒计时
        remaining = self._get_remaining_time()
        print(f"\n  ⏱️  确认超时: {remaining}秒")
        print()

        # 显示选项（根据是否有音频数据）
        if audio_data and self.audio_player:
            print("  [Enter] 确认 ✓    [P] 回放录音    [U] 重新录音 ✗    [Q] 取消")
        else:
            print("  [Enter] 确认 ✓    [U] 重新录音 ✗    [Q] 取消")
        print()

        # 启动超时检测线程
        timeout_thread = threading.Thread(target=self._timeout_check, daemon=True)
        timeout_thread.start()

        # 读取用户输入
        try:
            choice = input("  请输入或按 Enter 确认: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            choice = 'q'

        if self._cancelled:
            return 'cancel'

        if choice == '':
            return 'confirm'
        elif choice == 'p':
            # 回放录音
            if audio_data and self.audio_player:
                return self._do_playback(audio_data, text, asr_result)
            else:
                print("\n  ⚠️  暂无录音可回放")
                return self.display(text, asr_result, audio_data)
        elif choice == 'u':
            return 'undo'
        elif choice == 'q':
            return 'cancel'
        else:
            # 无效输入，重新显示
            print("\n  ⚠️  无效输入，请重试")
            return self.display(text, asr_result, audio_data)

    def _do_playback(self, audio_data: bytes, text: str, asr_result: Optional[ASRResult]) -> str:
        """执行录音回放"""
        if not self.audio_player:
            print("\n  ⚠️  音频播放器不可用")
            return self.display(text, asr_result, audio_data)

        if self._playback_count >= self.max_playback:
            print(f"\n  ⚠️  已达最大回放次数 ({self.max_playback}次)")
            return self.display(text, asr_result, audio_data)

        print("\n  🔊 正在回放录音...")
        result = self.audio_player.play_bytes(audio_data)

        if result.success:
            self._playback_count += 1
            print(f"  ✅ 回放完成 ({self._playback_count}/{self.max_playback})")
        else:
            print(f"\n  ⚠️  回放失败: {result.error_msg}")

        # 重新显示确认条
        return self.display(text, asr_result, audio_data)

    def _print_header(self):
        """打印确认条头部"""
        print()
        print("  ┌" + "─" * 42 + "┐")
        print("  │" + " 确认交班记录 ".center(42) + "│")
        print("  └" + "─" * 42 + "┘")

    def _get_remaining_time(self) -> int:
        """获取剩余超时时间"""
        if self._start_time is None:
            return self.timeout_seconds
        elapsed = time.time() - self._start_time
        remaining = max(0, int(self.timeout_seconds - elapsed))
        return remaining

    def _timeout_check(self):
        """超时检测线程"""
        while not self._cancelled:
            time.sleep(0.5)
            if self._get_remaining_time() <= 0:
                self._cancelled = True
                print("\n\n  ⏰ 确认超时，交班记录已自动取消")
                break


class CLIVolumeIndicator:
    """终端音量指示器（ASCII）

    集成 CLIVolumeVisualizer 的功能，提供带颜色反馈的音量条显示
    """

    _visualizer: Optional[CLIVolumeVisualizer] = None

    @classmethod
    def _get_visualizer(cls) -> CLIVolumeVisualizer:
        """获取或创建可视化器实例"""
        if cls._visualizer is None:
            cls._visualizer = CLIVolumeVisualizer()
        return cls._visualizer

    @staticmethod
    def display(level: float):
        """显示音量条

        Args:
            level: 音量级别 0.0 - 1.0
        """
        visualizer = CLIVolumeIndicator._get_visualizer()
        output = visualizer.display(level, use_color=False)
        if output:
            sys.stdout.write(output)
            sys.stdout.flush()

    @staticmethod
    def clear():
        """清除音量条"""
        if CLIVolumeIndicator._visualizer:
            CLIVolumeIndicator._visualizer.clear()
        else:
            sys.stdout.write("\r" + " " * 80 + "\r")
            sys.stdout.flush()

    @staticmethod
    def get_noise_level(level: float) -> NoiseLevel:
        """获取噪声级别

        Args:
            level: 音量级别 0.0 - 1.0

        Returns:
            NoiseLevel 枚举
        """
        return CLIVolumeIndicator._get_visualizer().get_noise_level(level)


class CLIMainInterface:
    """CLI 主交互界面"""

    def __init__(self):
        self.config = get_config()
        self.offline_mode = False  # 默认非离线模式
        self.state_machine = StateMachine(
            timeout_seconds=self.config.wechat.timeout
        )
        self.recorder = AudioRecorder(
            sample_rate=self.config.audio.sample_rate,
            channels=self.config.audio.channels,
            max_duration=self.config.audio.max_duration,
            noise_threshold=self.config.audio.noise_threshold
        )
        # 初始化 ASR 引擎（根据配置）
        self.asr_engine = create_asr_engine(
            engine_type=self.config.asr.engine,
            model_name=self.config.asr.model_name,
            language=self.config.asr.language
        )
        self.structurer = TextStructurer()
        self.wechat_bot = WeChatBot()
        # 创建音频播放器（最多回放3次）
        self.audio_player = create_audio_player(max_playback_count=3)
        self.confirm_bar = CLIConfirmBar(
            timeout_seconds=self.config.wechat.timeout,
            audio_player=self.audio_player
        )
        self.current_record: Optional[HandoffRecord] = None
        self.current_audio_path: Optional[Path] = None
        self.current_audio_data: Optional[bytes] = None

    def set_offline_mode(self, offline_mode: bool):
        """设置离线模式，切换 ASR 引擎为本地模型

        Args:
            offline_mode: 是否启用离线模式
        """
        self.offline_mode = offline_mode
        if offline_mode:
            # 离线模式下强制使用 Whisper 本地模型
            if self.config.asr.engine != "whisper":
                print("  📴 离线模式：切换到本地 Whisper 模型")
            self.asr_engine = create_asr_engine(
                engine_type="whisper",
                model_name=self.config.asr.model_name,
                language=self.config.asr.language
            )

    def run(self):
        """运行主交互流程"""
        self._print_welcome()

        while True:
            self._print_main_menu()

            try:
                choice = input("\n  请选择操作: ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\n\n  👋 再见！")
                break

            if choice == '1':
                self._start_handoff()
            elif choice == '2':
                self._test_connection()
            elif choice == '3':
                self._show_status()
            elif choice == 'q':
                print("\n  👋 再见！")
                break
            else:
                print("\n  ⚠️  无效选择，请重试")

    def _print_welcome(self):
        """打印欢迎信息"""
        print()
        print("  ╔══════════════════════════════════════════╗")
        print("  ║                                          ║")
        print("  ║    🏥 护理交班语音记录器                  ║")
        print("  ║    Nurse Handoff Voice Recorder         ║")
        if self.offline_mode:
            print("  ║    📴 离线模式                            ║")
        print("  ║                                          ║")
        print("  ╚══════════════════════════════════════════╝")
        print()

    def _print_main_menu(self):
        """打印主菜单"""
        print()
        print("  ┌─────────────────────────────┐")
        print("  │       主菜单                 │")
        print("  ├─────────────────────────────┤")
        print("  │  1. 📋 新建交班记录          │")
        print("  │  2. 🔔 测试企业微信          │")
        print("  │  3. 📊 查看状态              │")
        print("  │  q. 🚪 退出                  │")
        print("  └─────────────────────────────┘")

    def _start_handoff(self):
        """开始交班记录流程"""
        print("\n" + "─" * 50)
        print("  📋 新建交班记录")
        print("─" * 50)

        # 1. 选择班次
        shift = self._select_shift()
        if shift is None:
            print("  ⚠️  班次选择已取消")
            return

        # 2. 开始录音
        print("\n  🎤 准备开始录音...")
        print(f"  （最长 {self.config.audio.max_duration} 秒，说完后会自动停止）")
        print()

        try:
            input("  按 Enter 键开始录音...")
        except (EOFError, KeyboardInterrupt):
            print("\n  ⚠️  录音已取消")
            return

        # 开始录音状态
        self.state_machine.start_listening()
        print("\n  🔴 录音中，请开始说话...")

        # 显示音量指示器
        volume_thread = threading.Thread(target=self._show_volume_indicator, daemon=True)
        volume_thread.start()

        # 开始录制
        self.recorder.start_recording()

        # 等待录制完成或超时
        time.sleep(self.config.audio.max_duration)

        # 停止录制
        result = self.recorder.stop_recording()
        self.state_machine.stop_listening()

        # 清除音量指示器
        CLIVolumeIndicator.clear()
        print("\n  ✅ 录音完成！")

        if result is None:
            print("  ⚠️  录音失败，请重试")
            self.state_machine.reset()
            return

        # 3. 语音识别
        print("\n  🔄正在进行语音识别...")
        asr_result = self._do_asr(result)

        if asr_result is None:
            print("  ⚠️  语音识别失败，请重试")
            self.state_machine.reset()
            return

        print(f"\n  ✅ 识别完成：{asr_result.text[:50]}{'...' if len(asr_result.text) > 50 else ''}")

        # 4. 文本结构化
        record = self.structurer.parse(asr_result.text)
        record.shift = shift
        record.created_at = time.time()
        self.current_record = record

        # 保存当前音频数据用于回放
        self.current_audio_data = result.audio_data if result else None

        # 5. 确认条交互
        self._show_confirm_flow(record, asr_result)

    def _select_shift(self) -> Optional[Shift]:
        """选择班次"""
        print("\n  请选择班次：")
        print("  1. 🌅 早班")
        print("  2. 🌞 中班")
        print("  3. 🌙 夜班")
        print("  0. 取消")

        try:
            choice = input("\n  请选择 (1/2/3/0): ").strip()
        except (EOFError, KeyboardInterrupt):
            return None

        shift_map = {
            '1': Shift.MORNING,
            '2': Shift.AFTERNOON,
            '3': Shift.NIGHT,
        }

        return shift_map.get(choice)

    def _show_volume_indicator(self):
        """显示音量指示器（后台线程）"""
        while self.recorder.is_recording():
            level = self.recorder.get_noise_level()
            CLIVolumeIndicator.display(level)
            time.sleep(0.1)
        CLIVolumeIndicator.clear()

    def _do_asr(self, recording_result: RecordingResult) -> Optional[ASRResult]:
        """执行语音识别"""
        try:
            # 将录制结果传给 ASR 引擎
            result = self.asr_engine.transcribe_stream([recording_result.audio_data])
            return result
        except Exception as e:
            print(f"\n  ⚠️  ASR 识别异常: {e}")
            return None

    def _show_confirm_flow(self, record: HandoffRecord, asr_result: ASRResult):
        """确认条交互流程"""
        # 显示结构化后的记录
        print("\n" + "─" * 50)
        print("  📋 结构化交班记录预览")
        print("─" * 50)

        shift_names = {
            Shift.MORNING: "早班 🌅",
            Shift.AFTERNOON: "中班 🌞",
            Shift.NIGHT: "夜班 🌙"
        }

        print(f"  床号: {record.patient_bed or '未识别'}")
        print(f"  班次: {shift_names.get(record.shift, '未知')}")
        print(f"  护理重点: {record.nursing_focus or '未识别'}")
        print(f"  注意事项: {record.precautions or '无'}")
        print("─" * 50)

        # 调用确认条界面（带音频回放支持）
        action = self.confirm_bar.display(
            text=record.raw_text or "",
            asr_result=asr_result,
            audio_data=self.current_audio_data
        )

        if action == 'confirm':
            # 确认发送
            self._send_to_wechat(record)
        elif action == 'undo':
            # 重新录音
            print("\n  🔄 重新录音...")
            self.state_machine.reset()
            self.current_audio_data = None
            self._start_handoff()
        else:
            # 取消
            self.state_machine.cancel()
            print("\n  ⚠️  交班记录已取消")
            self.state_machine.reset()
            self.current_audio_data = None

    def _send_to_wechat(self, record: HandoffRecord):
        """发送到企业微信"""
        print("\n  🔄 正在发送...")

        # 转换记录格式
        wechat_record = WeChatRecord(
            shift=record.shift.value if record.shift else "unknown",
            shift_label={
                Shift.MORNING: "早班",
                Shift.AFTERNOON: "中班",
                Shift.NIGHT: "夜班"
            }.get(record.shift, "未知"),
            timestamp=time.strftime("%Y-%m-%d %H:%M:%S"),
            bed_number=record.patient_bed or "未识别",
            patient_focus=record.nursing_focus or "未识别",
            attention=record.precautions or "无",
            nurse="护士",
            raw_text=record.raw_text
        )

        result = self.wechat_bot.send_rich_text(wechat_record)

        # 导入历史存储
        from src.history_store import create_history_store

        if result.status.value == "success":
            print("\n  ✅ 发送成功！")
            self.state_machine.confirm()
            # 保存到历史记录
            try:
                history_store = create_history_store()
                history_store.save_record(record, sent=True)
                print("  📝 已保存到历史记录")
            except Exception as e:
                print(f"  ⚠️  保存历史记录失败: {e}")
        else:
            print(f"\n  ⚠️  发送失败: {result.error_msg}")
            self.state_machine.cancel()

        self.state_machine.reset()

    def _test_connection(self):
        """测试企业微信连接"""
        print("\n  🔔 测试企业微信连接...")

        result = self.wechat_bot.test_connection()

        if result.status.value == "success":
            print("\n  ✅ 企业微信连接正常！")
        else:
            print(f"\n  ⚠️  连接失败: {result.error_msg}")
            print("  请检查 webhook 配置是否正确")

    def _show_status(self):
        """显示系统状态"""
        print("\n" + "─" * 50)
        print("  📊 系统状态")
        print("─" * 50)

        # 离线模式状态
        if self.offline_mode:
            print(f"  📴 离线模式: ✅ 启用（使用本地模型）")
        else:
            print(f"  📶 在线模式: 默认配置")

        # ASR 引擎状态
        asr_available = self.asr_engine.is_available()
        print(f"  ASR 引擎: {self.asr_engine.get_engine_name()}")
        print(f"    └── 状态: {'✅ 可用' if asr_available else '❌ 不可用'}")

        # 音频设备状态
        try:
            import pyaudio
            print(f"  音频设备: ✅ PyAudio 可用")
        except ImportError:
            print(f"  音频设备: ⚠️  PyAudio 未安装（使用 Mock）")

        # 企业微信状态
        if self.config.wechat.webhook_url:
            print(f"  企业微信: ✅ 已配置")
        else:
            print(f"  企业微信: ⚠️  未配置 (请设置 WECHAT_WEBHOOK_URL)")

        # 状态机状态
        print(f"\n  状态机: {self.state_machine.current_state.value}")

        print("─" * 50)


def run_cli(offline_mode: bool = False):
    """CLI 入口函数

    Args:
        offline_mode: 是否启用离线模式
    """
    cli = CLIMainInterface()
    if offline_mode:
        cli.set_offline_mode(offline_mode)
    cli.run()


def run_history_query(
    date_str: Optional[str] = None,
    shift: Optional[str] = None,
    limit: int = 20,
    export_format: Optional[str] = None
):
    """历史记录查询入口

    Args:
        date_str: 日期字符串 (YYYYMMDD 或 YYYY-MM-DD)
        shift: 班次过滤
        limit: 返回数量限制
        export_format: 导出格式 (txt/json/csv/all)
    """
    from datetime import datetime
    from src.history_store import create_history_store, HistoryStore
    from src.exporter import ExportManager

    print()
    print("  ┌" + "─" * 42 + "┐")
    print("  │" + " 历史交班记录查询 ".center(42) + "│")
    print("  └" + "─" * 42 + "┘")

    # 解析日期
    query_date = None
    if date_str:
        # 兼容 YYYYMMDD 和 YYYY-MM-DD 格式
        date_str_clean = date_str.replace("-", "")
        try:
            query_date = datetime.strptime(date_str_clean, "%Y%m%d")
        except ValueError:
            print(f"\n  ⚠️  日期格式错误: {date_str}")
            print("  支持格式: YYYYMMDD 或 YYYY-MM-DD")
            return

    # 创建历史存储器
    history_store = create_history_store()

    # 班次显示名映射
    shift_display = {
        "morning": "早班",
        "afternoon": "中班",
        "night": "夜班"
    }

    # 如果是导出模式
    if export_format:
        print(f"\n  📤 正在导出历史记录...")
        records = history_store.list_records(
            date=query_date,
            shift=shift,
            limit=limit
        )

        if not records:
            print("\n  ⚠️  没有找到历史记录")
            return

        # 转换为导出格式
        export_data = history_store.export_to_dict(records)

        # 创建导出管理器
        export_manager = ExportManager()

        # 确定导出格式
        formats_map = {
            "txt": ["txt"],
            "json": ["json"],
            "csv": ["csv"],
            "all": ["txt", "json", "csv"]
        }

        formats = formats_map.get(export_format, ["json"])

        try:
            results = export_manager.export_multiple(export_data, formats=formats)
            print("\n  ✅ 导出成功:")
            for fmt, path in results.items():
                print(f"     {fmt.upper()}: {path}")
        except Exception as e:
            print(f"\n  ⚠️  导出失败: {e}")
        return

    # 列出记录模式
    print(f"\n  🔍 查询条件:")
    print(f"     日期: {query_date.strftime('%Y-%m-%d') if query_date else '今天'}")
    if shift:
        print(f"     班次: {shift_display.get(shift, shift)}")
    print(f"     限制: {limit} 条")
    print()

    records = history_store.list_records(
        date=query_date,
        shift=shift,
        limit=limit
    )

    if not records:
        print("  ⚠️  没有找到历史记录")
        print()
        return

    # 显示统计信息
    stats = history_store.get_statistics()
    print(f"  📊 共 {stats['total']} 条记录", end="")
    if query_date:
        date_str_query = query_date.strftime("%Y%m%d")
        if date_str_query in stats['by_date']:
            print(f"（当日 {stats['by_date'][date_str_query]} 条）")
        else:
            print()
    else:
        print()

    print()
    print("  ┌" + "─" * 60 + "┐")
    print("  │" + " 记录列表 ".center(60) + "│")
    print("  ├" + "─" * 60 + "┤")

    for i, record in enumerate(records, 1):
        created_dt = datetime.fromtimestamp(record.created_at)
        shift_name = shift_display.get(record.shift, record.shift)
        sent_status = "✓" if record.sent else "○"

        # 单行显示
        date_time = created_dt.strftime("%m-%d %H:%M")
        bed_info = f"床{record.patient_bed}" if record.patient_bed else "—"
        focus_info = record.nursing_focus[:25] if record.nursing_focus else "—"

        print(f"  │ {i:2}. [{date_time}] {shift_name} {bed_info:6} {focus_info:25} {sent_status}")
        if i < len(records):
            print("  │" + " " * 60 + "│")

    print("  └" + "─" * 60 + "┘")
    print()

    # 显示详细信息选项
    print("  💡 提示: 使用以下命令查看详细信息或导出")
    print(f"     查看详细: python -m src.main --list-history --history-date {query_date.strftime('%Y%m%d') if query_date else ''} --history-limit 5")
    print(f"     导出 JSON: python -m src.main --list-history --history-date {query_date.strftime('%Y%m%d') if query_date else ''} --export-history json")
    print()


if __name__ == "__main__":
    run_cli()