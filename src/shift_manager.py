# -*- coding: utf-8 -*-
"""多班次管理器模块

实现多班次支持：班次内多条记录合并、班次汇总发送
扩展状态机支持多班次（早班/中班/夜班）
"""

import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Callable
from enum import Enum

from src.text_structurer import HandoffRecord, Shift, TextStructurer


class ShiftManagerState(Enum):
    """班次管理器状态"""
    IDLE = "idle"
    COLLECTING = "collecting"  # 收集记录中
    REVIEWING = "reviewing"    # 审核/预览中
    SENDING = "sending"        # 发送中


@dataclass
class ShiftSummary:
    """班次汇总数据结构"""
    shift: Shift
    records: List[HandoffRecord] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    sent: bool = False
    sent_at: Optional[float] = None

    @property
    def bed_count(self) -> int:
        """床位数量"""
        return len(set(r.patient_bed for r in self.records if r.patient_bed))

    @property
    def total_records(self) -> int:
        """记录总数"""
        return len(self.records)

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "shift": self.shift.value,
            "shift_label": self._get_shift_label(),
            "records": [r.to_dict() for r in self.records],
            "created_at": self.created_at,
            "sent": self.sent,
            "sent_at": self.sent_at,
            "bed_count": self.bed_count,
            "total_records": self.total_records,
        }

    def _get_shift_label(self) -> str:
        """获取班次中文标签"""
        labels = {
            Shift.MORNING: "早班",
            Shift.AFTERNOON: "中班",
            Shift.NIGHT: "夜班",
        }
        return labels.get(self.shift, "未知")

    def to_readable_text(self) -> str:
        """格式化为可读文本"""
        lines = []
        lines.append("=" * 50)
        lines.append(f"📋 {self._get_shift_label()}交班汇总")
        lines.append(f"生成时间：{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(self.created_at))}")
        lines.append("=" * 50)
        lines.append(f"床位数量：{self.bed_count}")
        lines.append(f"交班记录：{self.total_records}条")
        lines.append("-" * 50)
        lines.append("详细记录：")

        for i, record in enumerate(self.records, 1):
            lines.append(f"\n【{i}】床号：{record.patient_bed or '未识别'}")
            if record.nursing_focus:
                lines.append(f"    护理重点：{record.nursing_focus}")
            if record.precautions:
                lines.append(f"    注意事项：{record.precautions}")

        lines.append("-" * 50)
        if self.sent:
            lines.append(f"✅ 已发送：{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(self.sent_at))}")
        else:
            lines.append("⏳ 待发送")

        lines.append("=" * 50)
        return "\n".join(lines)

    def to_wechat_message(self) -> str:
        """格式化为企业微信消息"""
        parts = []
        parts.append(f"【{self._get_shift_label()}交班汇总】")
        parts.append(f"时间：{time.strftime('%Y-%m-%d %H:%M', time.localtime(self.created_at))}")
        parts.append(f"床位：{self.bed_count}个")
        parts.append(f"记录：{self.total_records}条")
        parts.append("")
        parts.append("详细：")

        for i, record in enumerate(self.records, 1):
            bed = record.patient_bed or '未识别'
            focus = record.nursing_focus or '无'
            precautions = record.precautions or '无'
            parts.append(f"{i}. 床{bed} | 重点: {focus} | 注意: {precautions}")

        return "\n".join(parts)


@dataclass
class ShiftMergedRecord:
    """合并后的班次记录"""
    shift: Shift
    merged_text: str = ""
    beds: List[str] = field(default_factory=list)
    focus_points: List[str] = field(default_factory=list)
    precautions: List[str] = field(default_factory=list)
    record_count: int = 0

    def to_handoff_record(self) -> HandoffRecord:
        """转换为标准交班记录"""
        record = HandoffRecord()
        record.shift = self.shift
        record.created_at = time.time()

        if self.beds:
            record.patient_bed = "、".join(self.beds[:5])  # 最多显示5个床位
            if len(self.beds) > 5:
                record.patient_bed += f"等{len(self.beds)}个"

        if self.focus_points:
            record.nursing_focus = "；".join(self.focus_points[:5])

        if self.precautions:
            record.precautions = "；".join(self.precautions[:5])

        record.raw_text = self.merged_text

        return record


class ShiftManagerError(Exception):
    """班次管理器异常"""
    pass


class ShiftManager:
    """多班次管理器

    管理班次内多条记录的收集、合并和汇总发送
    """

    def __init__(self, structurer: Optional[TextStructurer] = None):
        """初始化班次管理器

        Args:
            structurer: 文本结构化器（可选）
        """
        self._structurer = structurer or TextStructurer()
        self._shift_records: Dict[Shift, List[HandoffRecord]] = {
            Shift.MORNING: [],
            Shift.AFTERNOON: [],
            Shift.NIGHT: [],
        }
        self._current_shift: Optional[Shift] = None
        self._state = ShiftManagerState.IDLE
        self._pending_records: List[HandoffRecord] = []
        self._listeners: List[Callable[[ShiftManagerState, ShiftManagerState], None]] = []

    @property
    def state(self) -> ShiftManagerState:
        """获取当前状态"""
        return self._state

    @property
    def current_shift(self) -> Optional[Shift]:
        """获取当前班次"""
        return self._current_shift

    @property
    def is_collecting(self) -> bool:
        """是否处于收集状态"""
        return self._state == ShiftManagerState.COLLECTING

    @property
    def pending_record_count(self) -> int:
        """待发送记录数"""
        return len(self._pending_records)

    def get_shift_records(self, shift: Shift) -> List[HandoffRecord]:
        """获取指定班次的记录"""
        return list(self._shift_records.get(shift, []))

    def get_all_records(self) -> List[HandoffRecord]:
        """获取所有班次的记录"""
        records = []
        for shift_records in self._shift_records.values():
            records.extend(shift_records)
        return records

    def add_listener(self, listener: Callable[[ShiftManagerState, ShiftManagerState], None]) -> None:
        """添加状态转换监听器"""
        self._listeners.append(listener)

    def _notify_listeners(self, old_state: ShiftManagerState, new_state: ShiftManagerState) -> None:
        """通知所有监听器"""
        for listener in self._listeners:
            try:
                listener(old_state, new_state)
            except Exception:
                pass

    def _transition_to(self, new_state: ShiftManagerState) -> None:
        """执行状态转换"""
        old_state = self._state
        self._state = new_state
        self._notify_listeners(old_state, new_state)

    def start_shift(self, shift: Shift) -> None:
        """开始新班次

        Args:
            shift: 班次类型
        """
        self._current_shift = shift
        self._pending_records = []
        self._transition_to(ShiftManagerState.COLLECTING)

    def add_record(self, record: HandoffRecord) -> None:
        """添加交班记录到当前班次

        Args:
            record: 交班记录
        """
        if self._state != ShiftManagerState.COLLECTING:
            raise ShiftManagerError(f"当前状态不允许添加记录：{self._state}")

        if not self._current_shift:
            raise ShiftManagerError("未选择班次，请先调用 start_shift")

        # 确保记录的班次与当前班次一致
        if record.shift is None:
            record.shift = self._current_shift

        self._pending_records.append(record)

    def merge_records(self) -> ShiftMergedRecord:
        """合并当前班次的所有记录

        Returns:
            ShiftMergedRecord: 合并后的记录
        """
        if not self._current_shift:
            raise ShiftManagerError("未选择班次")

        merged = ShiftMergedRecord(shift=self._current_shift)
        merged.record_count = len(self._pending_records)

        # 收集所有床号
        beds = set()
        for record in self._pending_records:
            if record.patient_bed:
                beds.add(record.patient_bed)
        merged.beds = sorted(list(beds))

        # 收集所有护理重点
        focus_set = set()
        for record in self._pending_records:
            if record.nursing_focus:
                focus_set.add(record.nursing_focus)
        merged.focus_points = list(focus_set)

        # 收集所有注意事项
        precautions_set = set()
        for record in self._pending_records:
            if record.precautions:
                precautions_set.add(record.precautions)
        merged.precautions = list(precautions_set)

        # 合并原始文本
        raw_texts = [r.raw_text for r in self._pending_records if r.raw_text]
        merged.merged_text = "\n---\n".join(raw_texts)

        return merged

    def finalize_shift(self) -> ShiftSummary:
        """完成当前班次，生成汇总

        Returns:
            ShiftSummary: 班次汇总
        """
        if not self._current_shift:
            raise ShiftManagerError("未选择班次")

        # 将待发送记录移动到正式存储
        self._shift_records[self._current_shift].extend(self._pending_records)

        # 创建汇总
        summary = ShiftSummary(
            shift=self._current_shift,
            records=list(self._pending_records),
            created_at=time.time()
        )

        self._transition_to(ShiftManagerState.REVIEWING)

        return summary

    def send_summary(self, summary: ShiftSummary) -> bool:
        """发送班次汇总（实际发送由调用方执行）

        Args:
            summary: 班次汇总

        Returns:
            bool: 是否成功
        """
        if self._state != ShiftManagerState.REVIEWING:
            raise ShiftManagerError(f"当前状态不允许发送：{self._state}")

        self._transition_to(ShiftManagerState.SENDING)
        return True

    def confirm_sent(self, summary: ShiftSummary) -> None:
        """确认发送完成

        Args:
            summary: 班次汇总
        """
        summary.sent = True
        summary.sent_at = time.time()
        self._transition_to(ShiftManagerState.IDLE)
        self._current_shift = None
        self._pending_records = []

    def cancel_shift(self) -> None:
        """取消当前班次"""
        self._pending_records = []
        self._current_shift = None
        self._transition_to(ShiftManagerState.IDLE)

    def review_records(self) -> List[HandoffRecord]:
        """获取待审核的记录"""
        return list(self._pending_records)

    def get_shift_summary(self, shift: Optional[Shift] = None) -> Optional[ShiftSummary]:
        """获取班次汇总

        Args:
            shift: 班次（可选，默认当前班次）

        Returns:
            Optional[ShiftSummary]: 班次汇总
        """
        target_shift = shift or self._current_shift
        if not target_shift:
            return None

        records = self._shift_records.get(target_shift, [])
        if not records:
            return None

        return ShiftSummary(
            shift=target_shift,
            records=records,
            created_at=records[0].created_at if records else time.time()
        )

    def get_today_summary(self) -> Dict[Shift, ShiftSummary]:
        """获取今日所有班次的汇总

        Returns:
            Dict[Shift, ShiftSummary]: 各班次汇总
        """
        result = {}
        today_start = time.time() - (time.time() % 86400)  # 今天零点

        for shift in [Shift.MORNING, Shift.AFTERNOON, Shift.NIGHT]:
            records = [
                r for r in self._shift_records.get(shift, [])
                if r.created_at >= today_start
            ]
            if records:
                result[shift] = ShiftSummary(
                    shift=shift,
                    records=records,
                    created_at=records[0].created_at
                )

        return result

    def clear_sent_records(self, shift: Optional[Shift] = None) -> int:
        """清除已发送的记录

        Args:
            shift: 班次（可选，默认所有班次）

        Returns:
            int: 清除的记录数
        """
        cleared = 0
        shifts_to_clear = [shift] if shift else [Shift.MORNING, Shift.AFTERNOON, Shift.NIGHT]

        for s in shifts_to_clear:
            records = self._shift_records.get(s, [])
            unsent = [r for r in records if not getattr(r, 'sent', False)]
            cleared += len(records) - len(unsent)
            self._shift_records[s] = unsent

        return cleared

    def export_summary(self, shift: Optional[Shift] = None, format: str = "text") -> str:
        """导出班次汇总

        Args:
            shift: 班次（可选，默认当前班次）
            format: 导出格式（text/json）

        Returns:
            str: 导出的文本
        """
        if format == "json":
            summaries = self.get_today_summary()
            if not summaries:
                return "{}"

            data = {s.value: summary.to_dict() for s, summary in summaries.items()}
            import json
            return json.dumps(data, ensure_ascii=False, indent=2)
        else:
            summary = self.get_shift_summary(shift)
            if not summary:
                return "无汇总数据"
            return summary.to_readable_text()


def create_shift_manager(structurer: Optional[TextStructurer] = None) -> ShiftManager:
    """工厂函数：创建班次管理器"""
    return ShiftManager(structurer=structurer)